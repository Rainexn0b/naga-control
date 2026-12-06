#!/usr/bin/env python3
"""Apply already-staged v0.6.x OpenRazer packages after explicit consent."""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import os
import pwd
import re
import stat
import subprocess
import sys
import time
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast

_VERSIONS = re.compile(r"v0\.6\.(?:[1-9][0-9]*)")
_BASE_SOURCE = "6af8abdce9fae433e53ac187615263b43a54e525"
_OLD_SOURCES = {"571c9ae3544e411dcdc9bab6a2780b1c66e4f5b3", _BASE_SOURCE}
_STAGE_NAME = "stage_openrazer_local.py"
_WORKSPACE_NAME = "openrazer-workspace"
_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
_RUNNER: Callable[..., subprocess.CompletedProcess[bytes]] = subprocess.run
_ARCHIVE_READER: Callable[[Path, str | None], bytes] | None = None
_HOST_CONFIGURE: Callable[[Any], None] | None = None


def _need(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def _env(home: str, *, session: bool = False) -> dict[str, str]:
    value = {"PATH": _PATH, "HOME": home, "LC_ALL": "C", "LANG": "C"}
    if session:
        value["XDG_RUNTIME_DIR"] = f"/run/user/{os.geteuid()}"
    return value


def _run(command: list[str], *, env: dict[str, str], cwd: Path | str = "/", timeout: int | None = 60, interactive: bool = False) -> subprocess.CompletedProcess[bytes]:  # fmt: skip
    options: dict[str, Any] = {"check": False, "close_fds": True, "cwd": cwd, "env": env, "timeout": timeout}  # fmt: skip
    if interactive:
        options.update(stdin=None, stdout=None, stderr=None)
    else:
        options.update(capture_output=True, stdin=subprocess.DEVNULL)
    return _RUNNER(command, **options)


def _absolute(value: str, label: str) -> Path:
    path = Path(value)
    valid = path.is_absolute() and ".." not in path.parts and str(path) == os.path.normpath(value) and len(value) <= 4096 and not any(ord(c) < 32 or ord(c) == 127 for c in value)  # fmt: skip
    _need(valid, f"{label} must be an absolute canonical path")
    return path


def _private_file(path: Path, owner: int, limit: int = 2 * 1024**2) -> bytes:
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        info = os.fstat(fd)
        safe = stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == owner and not stat.S_IMODE(info.st_mode) & 0o077 and info.st_size <= limit  # fmt: skip
        _need(safe, f"unsafe private file: {path.name}")
        data = os.read(fd, limit + 1)
        _need(len(data) == info.st_size, f"private file changed: {path.name}")
        return data
    finally:
        os.close(fd)


def _write_fd(fd: int, data: bytes) -> None:
    os.ftruncate(fd, 0)
    os.lseek(fd, 0, os.SEEK_SET)
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view) :]
    os.fsync(fd)


def _json(record: dict[str, Any]) -> bytes:
    return (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def _read_json(path: Path, owner: int) -> dict[str, Any]:
    raw = _private_file(path, owner, 32_768)
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("local OpenRazer receipt is invalid") from None
    if not isinstance(value, dict):
        raise ValueError("local OpenRazer receipt is invalid")
    record = cast(dict[str, Any], value)
    _need(raw == _json(record), "local OpenRazer receipt is not canonical")
    return record


def _runtime_paths(args: argparse.Namespace, host: Any) -> tuple[Path, Path, Path, int, str | None]:
    _need(
        _VERSIONS.fullmatch(args.version) is not None, "version must be a canonical v0.6.[1+] tag"
    )
    old = args.installed_commit
    _need(old is None or re.fullmatch(r"[0-9a-f]{40}", old) is not None, "installed commit must be a lowercase SHA")  # fmt: skip
    state = _absolute(args.state_dir, "state directory")
    workspace = _absolute(args.workspace, "workspace")
    uid, home = host.verify_user_state(state)
    _need(
        workspace.name == _WORKSPACE_NAME and workspace.parent == Path(__file__).parent,
        "workspace must be openrazer-workspace beside the private staged helpers",
    )
    _need(
        os.path.realpath(sys.executable) == os.path.realpath("/usr/bin/python3"),
        "run with /usr/bin/python3 -I -B",
    )
    return workspace, state, home, uid, old


@contextmanager
def _trusted(
    workspace: Path, version: str, owner: int, *, built: bool = True
) -> Generator[tuple[Any, ...], None, None]:
    helper = Path(__file__)
    folder = helper.parent
    _need(
        helper.is_absolute() and helper.name == "apply_openrazer_local.py",
        "unexpected apply-helper path",
    )
    info = folder.lstat()
    _need(
        stat.S_ISDIR(info.st_mode)
        and info.st_uid == owner
        and not stat.S_IMODE(info.st_mode) & 0o077,
        "private stage directory is unsafe",
    )
    _private_file(helper, owner)
    sibling = folder / _STAGE_NAME
    _private_file(sibling, owner)
    spec = importlib.util.spec_from_file_location("_naga_exact_openrazer_stage", sibling)
    if spec is None or spec.loader is None:
        raise ValueError("exact staged validator is unavailable")
    stage = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = stage
    try:
        spec.loader.exec_module(stage)
        code, recipe, source = stage.verify_staged_payload(version, workspace, built=built)
        with stage.staged_package(code, recipe) as namespace:
            pin = importlib.import_module(namespace + ".openrazer_packages.pin")
            validation = importlib.import_module(namespace + ".openrazer_packages.validation")
            host: Any = importlib.import_module(namespace + ".openrazer_packages.local_host")
            host.RUNNER = _RUNNER
            if _HOST_CONFIGURE is not None:
                _HOST_CONFIGURE(host)
            yield stage, code, recipe, source, pin, validation, host
    finally:
        sys.modules.pop(spec.name, None)


def _kernel_source(code: Path, build: Path, source: str) -> Path:
    tree = build / "build/openrazer-local/src/openrazer"
    for relative in ("", "build", "build/openrazer-local", "build/openrazer-local/src", "build/openrazer-local/src/openrazer"):  # fmt: skip
        path = build / relative
        info = path.lstat()
        _need(
            stat.S_ISDIR(info.st_mode)
            and info.st_uid == os.geteuid()
            and not stat.S_IMODE(info.st_mode) & 0o022,
            "unsafe staged OpenRazer source tree",
        )
    command = ["/usr/bin/git", "-C", str(tree), "rev-parse", "--verify", "HEAD"]  # fmt: skip
    result = _run(
        command, env={"PATH": _PATH, "HOME": str(build / "home"), "LC_ALL": "C", "LANG": "C"}
    )
    _need(
        result.returncode == 0 and result.stdout == (source + "\n").encode(),
        "built OpenRazer source HEAD differs from the verified receipt",
    )
    _private_file(code / "buildpython/openrazer_packages/dkms-make", os.geteuid())
    return tree


def _package_set(code: Path, source: str, pin: Any, validation: Any, workspace: Path, owner: int, host: Any = None) -> tuple[tuple[Path, ...], dict[str, str]]:  # fmt: skip
    adapter = host or importlib.import_module("buildpython.openrazer_packages.local_host")
    return adapter.package_set(code, source, pin, validation, workspace, owner, _build_env(workspace / "build-stage"), _ARCHIVE_READER)  # fmt: skip


def _host_snapshot(
    host: Any, installed: str | None, repair_source: str | None = None
) -> tuple[str, dict[str, Any], bool]:
    kernel = host.kernel()
    clang_kernel = host.verify_headers(kernel)
    expected = repair_source if repair_source is not None else installed
    cohort = host.inventory(expected, require_managed=repair_source is not None)
    snapshot = host.probe_snapshot if repair_source is not None else host.snapshot
    return kernel, snapshot(kernel, cohort), clang_kernel


def _repair_mode(version: str, installed: str | None, source: str) -> bool:
    repair = version != "v0.6.1" and installed == source
    _need(
        installed is None or installed in _OLD_SOURCES or repair,
        "installed commit is not a known compatible cohort",
    )
    return repair


def _probe(args: argparse.Namespace) -> int:
    _need(args.version != "v0.6.1", "repair probe requires v0.6.2 or newer")
    with _trusted(
        _absolute(args.workspace, "workspace"), args.version, os.geteuid(), built=False
    ) as ctx:
        _stage, _code, _recipe, source, _pin, _validation, host = ctx
        _workspace, state, _home, uid, installed = _runtime_paths(args, host)
        _need(installed == source, "installed commit does not match the resolved target")
        _repair_mode(args.version, installed, source)
        host.verify_installer_lock(state, uid)
        cohort = host.inventory(source, require_managed=True)
        snapshot = host.probe_snapshot(host.kernel(), cohort)
        _need(snapshot["inventory"] == {"source": source, "state": "managed"}, "installed cohort differs from resolved target")  # fmt: skip
        print(snapshot["state"])
    return 0


def _build_env(build: Path) -> dict[str, str]:
    env = _env(str(build / "home"))
    env.update(
        {f"XDG_{name.upper()}_HOME": str(build / name) for name in ("config", "cache", "data")}
    )
    env["XDG_RUNTIME_DIR"] = str(build / "runtime")
    env.update(TMPDIR=str(build / "tmp"), PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1", PYTHONSAFEPATH="1")  # fmt: skip
    return env


def _preflight(args: argparse.Namespace) -> int:
    with _trusted(_absolute(args.workspace, "workspace"), args.version, os.geteuid()) as ctx:
        _stage, code, recipe, source, pin, validation, host = ctx
        workspace, state, _home, uid, installed = _runtime_paths(args, host)
        repair = _repair_mode(args.version, installed, source)
        host.verify_installer_lock(state, uid)
        _, hashes = _package_set(code, source, pin, validation, workspace, uid, host)
        kernel, before, clang_kernel = _host_snapshot(host, installed, source if repair else None)
        _need(not repair or before["state"] == "missing", "repair preflight requires a missing active-kernel installation")  # fmt: skip
        build = workspace / "build-stage"
        tree = _kernel_source(code, build, source)
        record: dict[str, Any] = {"archives": hashes, "compile": "pending", "dkms": before, "kernel": kernel, "recipe": recipe, "repair": repair, "schema": 1, "source": source, "version": args.version}  # fmt: skip
        path = build / "naga-dkms-preflight.json"
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)  # fmt: skip
        try:
            _write_fd(fd, _json(record))
            try:
                command = ["/bin/sh", str(code / "buildpython/openrazer_packages/dkms-make"), kernel]  # fmt: skip
                if clang_kernel:
                    command.append("LLVM=1")
                result = _run(command, env=_build_env(build), cwd=tree, timeout=900)
                _need(
                    result.returncode == 0,
                    f"running-kernel DKMS compile failed ({result.returncode})",
                )
                record["compile"] = "passed"
            except Exception as error:
                record.update(compile="failed", failure=type(error).__name__)
                _write_fd(fd, _json(record))
                raise
            record["completed_ns"] = time.time_ns()
            _write_fd(fd, _json(record))
        finally:
            os.close(fd)
    print(
        "OpenRazer package and running-kernel compile preflight passed; host state was not mutated."
    )
    return 0


def _transaction_file(state: Path, record: dict[str, Any]) -> tuple[Path, int]:
    path = state / f"openrazer-local-{record['started_ns']}-{os.getpid()}.json"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        _write_fd(fd, _json(record))
        directory = os.open(state, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    except BaseException:
        os.close(fd)
        raise
    return path, fd


def _finish_backend(host: Any, home: Path, fd: int, record: dict[str, Any]) -> None:
    if host.user_in_openrazer_group(home):
        record["group"] = "already present"
    else:
        answer = input("Separately add this user to the openrazer group? [y/N] ").strip()
        if answer in ("y", "Y", "yes", "YES", "Yes"):
            host.add_openrazer_group(home, pwd.getpwuid(os.geteuid()).pw_name)
            record["group"] = "added; re-login required"
        else:
            record["group"] = "unchanged; add manually if required"
    _write_fd(fd, _json(record))
    host.enable_daemon_without_start(home)
    record.update(backend="enabled without start", result="verified")
    _write_fd(fd, _json(record))


def _apply(args: argparse.Namespace) -> int:
    _need(sys.stdin.isatty() and sys.stdout.isatty(), "apply requires an interactive terminal")
    with _trusted(_absolute(args.workspace, "workspace"), args.version, os.geteuid()) as ctx:
        _stage, code, recipe, source, pin, validation, host = ctx
        workspace, state, home, uid, installed = _runtime_paths(args, host)
        repair = _repair_mode(args.version, installed, source)
        host.verify_installer_lock(state, uid)
        host.naga_inactive(home)
        files, hashes = _package_set(code, source, pin, validation, workspace, uid, host)
        build = workspace / "build-stage"
        receipt = _read_json(build / "naga-dkms-preflight.json", uid)
        receipt_ok = receipt.get("schema") == 1 and receipt.get("version") == args.version and receipt.get("recipe") == recipe and receipt.get("source") == source and receipt.get("archives") == hashes and receipt.get("compile") == "passed" and receipt.get("repair") is repair  # fmt: skip
        _need(receipt_ok, "running-kernel build receipt is missing, failed, stale, or changed")
        _kernel_source(code, build, source)
        kernel, current, _clang_kernel = _host_snapshot(host, installed, source if repair else None)
        _need(not repair or current["state"] == "missing", "repair state became ready or unknown after preflight")  # fmt: skip
        _need(
            kernel == receipt.get("kernel") and current == receipt.get("dkms"),
            "kernel or installed OpenRazer/DKMS/module state drifted after preflight",
        )
        host.naga_inactive(home)
        started = time.time_ns()
        record: dict[str, Any] = {"attempted": True, "archives": hashes, "dkms_before": current, "kernel": kernel, "new_source": source, "old_source": current["inventory"]["source"], "result": "pending", "schema": 1, "started_ns": started, "version": args.version}  # fmt: skip
        transaction_path, fd = _transaction_file(state, record)
        try:
            command = ["/usr/bin/sudo", "/usr/bin/pacman", "-U", "--", *(str(path.absolute()) for path in files[:3])]  # fmt: skip
            try:
                result = _run(command, env=_env(str(home)), timeout=None, interactive=True)
                record["pacman_returncode"] = result.returncode
            except BaseException as error:
                record.update(result="interrupted-or-failed", failure=type(error).__name__)
                _write_fd(fd, _json(record))
                raise
            try:
                host.verify_kernel(kernel)
                after_inventory = host.inventory(source, require_managed=True)
                after = host.snapshot(kernel, after_inventory)
                record["post"] = after
                passed = result.returncode == 0 and after_inventory == {"source": source, "state": "managed"} and after["dkms"] is not None and host.modules_fresh(current, after, started)  # fmt: skip
                record["result"] = "verified-packages" if passed else "failed-verification"
            except Exception as error:
                passed = False
                record.update(result="failed-postcheck", post_error=type(error).__name__)
            _write_fd(fd, _json(record))
            _need(
                passed,
                "package transaction failed verification; no retry or rollback was attempted",
            )
            try:
                _finish_backend(host, home, fd, record)
            except Exception as error:
                record.update(
                    result="verified-backend-incomplete", backend_error=type(error).__name__
                )
                _write_fd(fd, _json(record))
                raise
        except BaseException:
            print(f"transaction receipt: {transaction_path}", file=sys.stderr)
            raise
        finally:
            os.close(fd)
    print(f"OpenRazer package cohort verified for {kernel}; daemon enabled without start.")
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for action in ("probe", "preflight", "apply"):
        command = commands.add_parser(action)
        command.add_argument("--version", required=True)
        command.add_argument("--workspace", required=True)
        command.add_argument("--state-dir", required=True)
        command.add_argument("--installed-commit", required=action == "probe")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "probe":
            return _probe(args)
        return _preflight(args) if args.command == "preflight" else _apply(args)
    except Exception as error:
        print(f"error: {type(error).__name__}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
