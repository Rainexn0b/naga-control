#!/usr/bin/env python3
"""Prepare a pinned, private local OpenRazer Arch build stage; never install it."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import cast

_REPO = "Rainexn0b/naga-control"
_API = f"https://api.github.com/repos/{_REPO}/commits/refs%2Ftags%2F"
_RAW = f"https://raw.githubusercontent.com/{_REPO}/"
_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
_SHA = re.compile(r"[0-9a-f]{40}")
_HASH = re.compile(r"[0-9a-f]{64}")
_VERSION = re.compile(r"v0\.6\.(?:[1-9][0-9]*)")
_MAX_FILE, _MAX_TOTAL = 2 * 1024**2, 10 * 1024**2
_FILES = (
    "buildpython/__init__.py",
    "buildpython/openrazer_packages/PKGBUILD",
    "buildpython/openrazer_packages/pin.py",
    "buildpython/openrazer_packages/pin.conf",
    "buildpython/openrazer_packages/check_tests.py",
    "buildpython/openrazer_packages/dkms-make",
    "buildpython/openrazer_packages/openrazer.conf",
    "buildpython/openrazer_packages/validation.py",
    "buildpython/openrazer_packages/local_source.py",
    "buildpython/openrazer_packages/local_build.py",
    "buildpython/openrazer_packages/local_host.py",
    "buildpython/openrazer_packages/local_dkms.py",
)
_ROLES = ("openrazer-driver-dkms-local-", "openrazer-daemon-local-", "python-openrazer-local-")
_RECEIPT, _RECEIPT_HASH = "receipt.json", "receipt.sha256"
_SIDECAR = "openrazer-arch-packages.sha256"
_RUNNER: Callable[..., subprocess.CompletedProcess[bytes]] = subprocess.run


def _need(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def _sha(value: object, label: str) -> str:
    if not isinstance(value, str) or _SHA.fullmatch(value) is None:
        raise ValueError(f"{label} must be a lowercase 40-hex SHA")
    return value


def _workspace_arg(value: str) -> Path:
    path = Path(value)
    _need(
        path.is_absolute()
        and ".." not in path.parts
        and len(value) <= 4096
        and not any(ord(c) < 32 or ord(c) == 127 for c in value),
        "workspace must be a safe absolute path",
    )
    return path


def _directory(path: Path, owner: int, *, private: bool = True) -> os.stat_result:
    info = path.lstat()
    mode = stat.S_IMODE(info.st_mode)
    _need(stat.S_ISDIR(info.st_mode), "workspace has a symlink or non-directory path")
    _need(
        not private or (info.st_uid == owner and not mode & 0o077),
        "workspace directories must be user-owned and private",
    )
    _need(private or info.st_uid in (owner, 0), "workspace ancestor has unsafe ownership")
    return info


def _ancestors(path: Path, owner: int) -> None:
    for parent in path.parents:
        info = _directory(parent, owner, private=False)
        mode = stat.S_IMODE(info.st_mode)
        if parent == Path("/"):
            break
        if info.st_uid == 0 and (mode & 0o1000 or not mode & 0o022):
            continue
        _need(
            info.st_uid == owner and not mode & 0o022,
            "workspace ancestor has unsafe ownership or permissions",
        )


def _names(path: Path, limit: int) -> set[str]:
    with os.scandir(path) as entries:
        names: set[str] = set()
        for entry in entries:
            names.add(entry.name)
            _need(len(names) <= limit, "workspace contains too many entries")
        return names


def _workspace(path: Path, owner: int, *, empty: bool = False) -> Path:
    _directory(path, owner)
    _ancestors(path, owner)
    _need(not empty or not _names(path, 1), "resolve workspace must be empty")
    return path


def _mkdir(path: Path) -> None:
    path.mkdir(mode=0o700)
    os.chmod(path, 0o700)


def _write(path: Path, data: bytes) -> None:
    _need(len(data) <= _MAX_FILE, f"staged file exceeds size limit: {path.name}")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
        os.fchmod(stream.fileno(), 0o600)


def _read(path: Path, owner: int, limit: int) -> bytes:
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        info = os.fstat(fd)
        _need(
            stat.S_ISREG(info.st_mode)
            and info.st_nlink == 1
            and info.st_uid == owner
            and not stat.S_IMODE(info.st_mode) & 0o077
            and info.st_size <= limit,
            f"unsafe staged file: {path.name}",
        )
        with os.fdopen(fd, "rb") as stream:
            fd = -1
            data = stream.read(limit + 1)
        _need(
            len(data) == info.st_size and len(data) <= limit,
            f"staged file changed or exceeds size limit: {path.name}",
        )
        return data
    finally:
        if fd >= 0:
            os.close(fd)


def _curl(url: str, accept: str, limit: int) -> bytes:
    command = shlex.split(
        f"/usr/bin/curl --disable --silent --show-error --fail --connect-timeout 5 "
        f"--max-time 15 --max-filesize {limit} --max-redirs 0 --proto =https --output - "
        f"--write-out '\\n%{{http_code}}' --header {shlex.quote('Accept: ' + accept)} "
        f"--user-agent naga-control-arch-local-stage/0.6.1 --url {shlex.quote(url)}"
    )
    result = _RUNNER(
        command,
        check=False,
        capture_output=True,
        text=False,
        timeout=17,
        stdin=subprocess.DEVNULL,
        cwd="/",
        env={"PATH": _PATH, "HOME": "/nonexistent", "LC_ALL": "C", "LANG": "C"},
    )
    _need(result.returncode == 0, "public GitHub request failed")
    body, status = result.stdout.rsplit(b"\n", 1)
    _need(status == b"200" and len(body) <= limit, "public GitHub response was not HTTP 200")
    return body


def _tag_sha(version: str) -> str:
    raw = _curl(_API + version, "application/vnd.github.sha", 65_536)
    try:
        value = raw.decode("ascii").removesuffix("\n")
    except UnicodeDecodeError:
        raise ValueError("GitHub returned a non-ASCII release SHA") from None
    return _sha(value, "Naga release commit")


def _receipt(version: str, recipe: str, source: str, hashes: dict[str, str]) -> bytes:
    record = dict(
        files=hashes, recipe_commit=recipe, schema=1, source_commit=source, version=version
    )
    return (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


@contextmanager
def staged_package(code: Path, recipe: str) -> Generator[str, None, None]:
    """Load verified build modules in a private import namespace, without bytecode writes."""
    name, root = f"_naga_staged_{os.getpid()}_{recipe}", code / "buildpython"
    spec = importlib.util.spec_from_file_location(
        name, root / "__init__.py", submodule_search_locations=[str(root)]
    )
    _need(spec is not None and spec.loader is not None, "unable to load staged build package")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    no_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
        yield name
    finally:
        for key in tuple(sys.modules):
            if key == name or key.startswith(name + "."):
                del sys.modules[key]
        sys.dont_write_bytecode = no_bytecode


def _resolve(version: str, workspace: Path, installed: str | None) -> str:
    _need(_VERSION.fullmatch(version) is not None, "version must be a canonical v0.6.[1+] tag")
    if installed is not None:
        installed = _sha(installed, "installed OpenRazer commit")
    owner = os.geteuid()
    _need(owner != 0, "run this helper as the desktop user, not root")
    workspace = _workspace(workspace, owner, empty=True)
    recipe, code = _tag_sha(version), workspace / "code"
    complete = False
    try:
        for path in (code, code / "buildpython", code / "buildpython/openrazer_packages"):
            _mkdir(path)
        hashes: dict[str, str] = {}
        total = 0
        for relative in _FILES:
            data = _curl(_RAW + recipe + "/" + relative, "application/octet-stream", _MAX_FILE)
            total += len(data)
            _need(total <= _MAX_TOTAL, "staged source set exceeds total size limit")
            _write(code / relative, data)
            hashes[relative] = hashlib.sha256(data).hexdigest()
        with staged_package(code, recipe) as package:
            module = importlib.import_module(package + ".openrazer_packages.local_source")
            resolver = getattr(module, "resolve_compat_target", None)
            if not callable(resolver):
                raise ValueError("staged resolver has an incompatible interface")
            try:
                source = resolver(installed_commit=installed)
            except Exception as error:
                raise ValueError(
                    f"OpenRazer source resolution failed ({type(error).__name__})"
                ) from None
        source = _sha(source, "resolved OpenRazer source")
        data = _receipt(version, recipe, source, hashes)
        _write(workspace / _RECEIPT, data)
        _write(workspace / _RECEIPT_HASH, (hashlib.sha256(data).hexdigest() + "\n").encode())
        complete = True
        return source
    finally:
        if not complete:
            shutil.rmtree(code, ignore_errors=True)


def verify_staged_payload(
    version: str, workspace: Path, *, built: bool = False
) -> tuple[Path, str, str]:
    """Validate the resolved receipt and staged code before transaction imports."""
    _need(_VERSION.fullmatch(version) is not None, "version must be a canonical v0.6.[1+] tag")
    owner = os.geteuid()
    _need(owner != 0, "run this helper as the desktop user, not root")
    workspace = _workspace(_workspace_arg(str(workspace)), owner)
    expected: set[str] = {"code", _RECEIPT, _RECEIPT_HASH} | ({"build-stage"} if built else set())
    if built:
        _directory(workspace / "build-stage", owner)
    _need(_names(workspace, 4) == expected, "workspace is not the exact resolved/build stage")
    code, root = workspace / "code", workspace / "code/buildpython"
    recipes = root / "openrazer_packages"
    for path in (code, root, recipes):
        _directory(path, owner)
    _need(_names(code, 2) == {"buildpython"} and _names(root, 3) == {"__init__.py", "openrazer_packages"}, "staged code has unexpected entries")  # fmt: skip
    _need(
        _names(recipes, len(_FILES)) == {Path(path).name for path in _FILES[1:]},
        "staged recipe has missing or unexpected files",
    )
    raw = _read(workspace / _RECEIPT, owner, 16_384)
    digest = _read(workspace / _RECEIPT_HASH, owner, 65).decode("ascii")
    _need(
        digest.count("\n") == 1
        and digest.endswith("\n")
        and _HASH.fullmatch(digest[:-1]) is not None
        and hashlib.sha256(raw).hexdigest() == digest[:-1],
        "receipt checksum does not match",
    )
    try:
        parsed = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("receipt is not valid JSON") from None
    _need(isinstance(parsed, dict), "receipt must be a JSON object")
    data = cast(dict[str, object], parsed)
    fields = {"files", "recipe_commit", "schema", "source_commit", "version"}
    if set(data) != fields or type(data["schema"]) is not int:
        raise ValueError("receipt fields or schema do not match")
    if data["schema"] != 1 or data["version"] != version:
        raise ValueError("receipt tag or schema does not match")
    recipe, source, hashes = (
        _sha(data["recipe_commit"], "receipt recipe commit"),
        _sha(data["source_commit"], "receipt source commit"),
        data["files"],
    )
    if not isinstance(hashes, dict):
        raise ValueError("receipt manifest does not match the allowlist")
    hashes = cast(dict[str, object], hashes)
    if set(hashes) != set(_FILES):
        raise ValueError("receipt manifest does not match the allowlist")
    checked: dict[str, str] = {}
    for key, value in hashes.items():
        if not isinstance(value, str) or _HASH.fullmatch(value) is None:
            raise ValueError("receipt manifest contains an invalid checksum")
        checked[key] = value
    _need(raw == _receipt(version, recipe, source, checked), "receipt encoding is not canonical")
    total = 0
    for relative in _FILES:
        data = _read(code / relative, owner, _MAX_FILE)
        total += len(data)
        _need(
            total <= _MAX_TOTAL and hashlib.sha256(data).hexdigest() == checked[relative],
            f"staged source checksum changed: {Path(relative).name}",
        )
    return code, recipe, source


def _artifacts(result: object, stage: Path) -> Path:
    packages = stage / "packages"
    _directory(packages, os.geteuid())
    if not isinstance(result, tuple):
        raise ValueError("builder returned an unexpected package set")
    paths = cast(tuple[Path, ...], result)
    if len(paths) != 4:
        raise ValueError("builder returned an unexpected package set")
    names = tuple(path.name for path in paths)
    _need(
        paths[-1] == packages / _SIDECAR and all(p.parent == packages for p in paths),
        "builder returned noncanonical artifact paths",
    )
    _need(
        all(
            n.startswith(role) and n.endswith("-any.pkg.tar.zst")
            for n, role in zip(names[:3], _ROLES, strict=True)
        ),
        "builder returned noncanonical package names",
    )
    _need(_names(packages, 4) == set(names), "builder package set is inconsistent")
    return packages


def _build(version: str, workspace: Path) -> Path:
    code, recipe, source = verify_staged_payload(version, workspace)
    stage = workspace / "build-stage"
    _mkdir(stage)
    with staged_package(code, recipe) as package:
        try:
            builder = importlib.import_module(package + ".openrazer_packages.local_build")
            function = getattr(builder, "stage_local_packages", None)
            if not callable(function):
                raise ValueError("staged builder has an incompatible interface")
            result = function(stage, source)
        except Exception as error:
            raise ValueError(f"local Arch package build failed ({type(error).__name__})") from None
    return _artifacts(result, stage)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("resolve", "build"):
        command = commands.add_parser(name)
        command.add_argument("--version", required=True)
        command.add_argument("--workspace", required=True)
        if name == "resolve":
            command.add_argument("--installed-commit")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        workspace = _workspace_arg(args.workspace)
        result = (
            _resolve(args.version, workspace, args.installed_commit)
            if args.command == "resolve"
            else _build(args.version, workspace)
        )
        print(result)
        return 0
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
    except Exception as error:
        print(f"error: local preparation failed ({type(error).__name__})", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
