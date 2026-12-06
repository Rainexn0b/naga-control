"""Build the pinned Arch OpenRazer package cohort in a private local stage."""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
from collections.abc import Callable
from contextlib import suppress
from functools import partial
from pathlib import Path

from . import validation
from .pin import package_filenames, read_pin

_RECIPE_DIR = Path(__file__).parent
_RECIPE_FILES = ("PKGBUILD", "pin.py", "check_tests.py", "dkms-make", "openrazer.conf")
_SYSTEM_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
_ARCHIVE_READER: validation.ArchiveReader | None = None
_RUNNER: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run


def _inspect_directory(path: Path, *, owner: int, private: bool = False) -> os.stat_result:
    try:
        info = path.lstat()
    except OSError as error:
        raise ValueError(f"Unable to inspect directory: {path.name}") from error
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError(f"Directory must be a real directory: {path.name}")
    mode = stat.S_IMODE(info.st_mode)
    if private:
        if info.st_uid != owner or mode & 0o077:
            raise ValueError("Stage directory must be current-user-owned and private")
    elif info.st_uid not in (owner, 0) or mode & 0o022:
        raise ValueError("Recipe path has unsafe ownership or permissions")
    return info


def _verify_path_ancestors(path: Path, *, owner: int, private_root: bool = False) -> None:
    for parent in path.parents:
        try:
            info = parent.lstat()
        except OSError as error:
            raise ValueError("Unable to inspect path ancestors") from error
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("Path has a symlink or non-directory ancestor")
        mode = stat.S_IMODE(info.st_mode)
        if parent == Path("/"):
            break
        if private_root and info.st_uid == 0 and (mode & 0o1000 or not mode & 0o022):
            continue
        if info.st_uid not in (owner, 0) or mode & 0o022:
            raise ValueError("Path ancestor has unsafe ownership or permissions")


def _read_recipe_file(directory: Path, name: str, owner: int) -> bytes:
    path = directory / name
    try:
        descriptor = os.open(
            path,
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0),
        )
    except OSError as error:
        raise ValueError(f"Unable to open trusted recipe file: {name}") from error
    try:
        info = os.fstat(descriptor)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_uid not in (owner, 0)
            or stat.S_IMODE(info.st_mode) & 0o022
        ):
            raise ValueError(f"Unsafe trusted recipe file: {name}")
        with os.fdopen(descriptor, "rb") as source:
            descriptor = -1
            return source.read()
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def _write_private_file(path: Path, contents: bytes) -> None:
    descriptor = os.open(
        path,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
        0o600,
    )
    with os.fdopen(descriptor, "wb") as output:
        output.write(contents)


def _make_private_directory(path: Path) -> None:
    path.mkdir(mode=0o700)
    path.chmod(0o700)


def _verify_workspace(workspace: Path, owner: int) -> Path:
    stage = workspace.absolute()
    _inspect_directory(stage, owner=owner, private=True)
    _verify_path_ancestors(stage, owner=owner, private_root=True)
    try:
        if next(stage.iterdir(), None) is not None:
            raise ValueError("Stage directory must be empty")
    except OSError as error:
        raise ValueError("Unable to inspect empty stage directory") from error
    return stage


def _trusted_recipe_files(recipe_dir: Path, owner: int) -> dict[str, bytes]:
    directory = recipe_dir.absolute()
    _inspect_directory(directory, owner=owner)
    _verify_path_ancestors(directory, owner=owner, private_root=True)
    files = {name: _read_recipe_file(directory, name, owner) for name in _RECIPE_FILES}
    files["pin.conf"] = _read_recipe_file(directory, "pin.conf", owner)
    return files


def _derive_pin_text(pin_text: bytes, source_commit: str) -> bytes:
    try:
        text = pin_text.decode("ascii")
    except UnicodeDecodeError as error:
        raise ValueError("Canonical pin must be ASCII data") from error
    changed, replacements = re.subn(
        r'(?m)^(OPENRAZER_COMMIT=")[0-9a-f]{40}("$)',
        rf"\g<1>{source_commit}\g<2>",
        text,
    )
    if replacements != 1:
        raise ValueError("Canonical pin must contain exactly one commit assignment")
    return changed.encode("ascii")


def _build_environment(directories: dict[str, Path]) -> dict[str, str]:
    return {
        "PATH": _SYSTEM_PATH,
        "HOME": str(directories["home"]),
        "XDG_RUNTIME_DIR": str(directories["runtime"]),
        "XDG_CONFIG_HOME": str(directories["config"]),
        "XDG_CACHE_HOME": str(directories["cache"]),
        "XDG_DATA_HOME": str(directories["data"]),
        "TMPDIR": str(directories["tmp"]),
        "PKGDEST": str(directories["packages"]),
        "SRCDEST": str(directories["sources"]),
        "BUILDDIR": str(directories["build"]),
        "LOGDEST": str(directories["logs"]),
        "LC_ALL": "C",
        "LANG": "C",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONNOUSERSITE": "1",
        "PYTHONSAFEPATH": "1",
    }


def _staged_archive_reader(environment: dict[str, str]) -> validation.ArchiveReader:
    if _ARCHIVE_READER is not None:
        return _ARCHIVE_READER
    return partial(
        validation.read_archive,
        environment=environment,
        cwd=Path(environment["TMPDIR"]),
    )


def _require_build_tools() -> None:
    for tool in ("makepkg", "pacman", "git", "make", "python", "bsdtar", "cc", "clang"):
        if shutil.which(tool, path=_SYSTEM_PATH) is None:
            raise RuntimeError(f"Required Arch package build command is missing: {tool}")


def _assert_regular_archive(path: Path) -> None:
    try:
        info = path.lstat()
    except OSError as error:
        raise ValueError(f"Missing built package archive: {path.name}") from error
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(f"Built package must be a single-link regular file: {path.name}")


def _write_checksum_sidecar(directory: Path, archives: tuple[Path, ...]) -> Path:
    lines = [f"{validation.sha256(path)}  {path.name}" for path in archives]
    sidecar = directory / validation.SIDECAR
    _write_private_file(sidecar, ("\n".join(lines) + "\n").encode("ascii"))
    return sidecar


def stage_local_packages(workspace: Path, source_commit: str) -> tuple[Path, ...]:
    """Build and validate the exact Arch package set under an empty private stage."""
    if re.fullmatch(r"[0-9a-f]{40}", source_commit) is None:
        raise ValueError("Source commit must be an exact lowercase 40-hex SHA")
    owner = os.geteuid()
    if owner == 0:
        raise ValueError("Local Arch package builds must run as a non-root user")
    stage = _verify_workspace(workspace, owner)
    recipe_files = _trusted_recipe_files(_RECIPE_DIR, owner)
    derived_pin_text = _derive_pin_text(recipe_files["pin.conf"], source_commit)

    directories = {
        name: stage / name
        for name in (
            "home",
            "runtime",
            "config",
            "cache",
            "data",
            "tmp",
            "packages",
            "sources",
            "build",
            "logs",
            "recipe",
        )
    }
    for path in directories.values():
        _make_private_directory(path)
    for name, contents in recipe_files.items():
        if name != "pin.conf":
            _write_private_file(directories["recipe"] / name, contents)
    canonical_pin_file = directories["tmp"] / "canonical-pin.conf"
    _write_private_file(canonical_pin_file, recipe_files["pin.conf"])
    canonical_pin = read_pin(canonical_pin_file)
    canonical_pin_file.unlink()
    _write_private_file(directories["recipe"] / "pin.conf", derived_pin_text)
    derived_pin = read_pin(directories["recipe"] / "pin.conf")
    if derived_pin["OPENRAZER_COMMIT"] != source_commit or any(
        canonical_pin[key] != derived_pin[key] for key in canonical_pin if key != "OPENRAZER_COMMIT"
    ):
        raise ValueError("Private derived pin did not preserve canonical data")

    _require_build_tools()
    environment = _build_environment(directories)
    commands = (
        ["makepkg", "--verifysource"],
        ["makepkg", "--cleanbuild", "--log", "--check"],
    )
    for command in commands:
        _RUNNER(
            command,
            cwd=directories["recipe"],
            env=environment,
            check=True,
            capture_output=True,
            text=True,
        )

    expected = package_filenames(derived_pin)
    package_dir = directories["packages"]
    _inspect_directory(package_dir, owner=owner, private=True)
    try:
        actual = tuple(sorted(path.name for path in package_dir.iterdir()))
    except OSError as error:
        raise ValueError("Unable to inspect built package directory") from error
    if set(actual) != set(expected) or len(actual) != len(expected):
        raise ValueError("Build must produce exactly the three canonical package archives")
    archives = tuple(package_dir / name for name in expected)
    for archive in archives:
        _assert_regular_archive(archive)

    sidecar: Path | None = None
    try:
        sidecar = _write_checksum_sidecar(package_dir, archives)
        verified = validation.validate_packages(
            package_dir,
            derived_pin,
            imports=True,
            reader=_staged_archive_reader(environment),
            environment=environment,
        )
        if verified != (*archives, sidecar):
            raise ValueError("Canonical package validator returned an unexpected file set")
        return verified
    except BaseException:
        if sidecar is not None:
            with suppress(OSError):
                sidecar.unlink()
        raise
