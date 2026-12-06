"""Read-only Arch host gates and post-transaction OpenRazer verification."""

from __future__ import annotations

import fcntl
import hashlib
import os
import pwd
import re
import shutil
import stat
import subprocess
from functools import partial
from pathlib import Path
from typing import Any, cast

ROLES = ("openrazer-driver-dkms-local", "openrazer-daemon-local", "python-openrazer-local")
MODULES = ("razerkbd", "razermouse", "razerkraken", "razeraccessory")
PACKAGE_VERSION = "3.12.1.pr2904.fix3-1"
OLD_SOURCES = frozenset(
    ("571c9ae3544e411dcdc9bab6a2780b1c66e4f5b3", "6af8abdce9fae433e53ac187615263b43a54e525")
)
PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
STAMP_ROOT = Path("/usr/share/doc")
STAMP_OWNER = 0
MODULE_ROOT = Path("/usr/lib/modules")
MODULE_OWNER = 0
KERNEL_BUILD_ROOT = Path("/lib/modules")
RUNNER = subprocess.run


def _need(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def _env(home: str, *, session: bool = False) -> dict[str, str]:
    value = {"PATH": PATH, "HOME": home, "LC_ALL": "C", "LANG": "C"}
    if session:
        value["XDG_RUNTIME_DIR"] = f"/run/user/{os.geteuid()}"
    return value


def _run(
    command: list[str],
    *,
    home: str = "/nonexistent",
    cwd: Path | str = "/",
    timeout: int | None = 60,
    interactive: bool = False,
    session: bool = False,
) -> subprocess.CompletedProcess[bytes]:
    options: dict[str, Any] = {
        "check": False,
        "close_fds": True,
        "cwd": cwd,
        "env": _env(home, session=session),
        "timeout": timeout,
    }
    if interactive:
        options.update(stdin=None, stdout=None, stderr=None)
    else:
        options.update(capture_output=True, stdin=subprocess.DEVNULL)
    return cast(subprocess.CompletedProcess[bytes], RUNNER(command, **options))


def _file(path: Path, owner: int, limit: int) -> bytes:
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        info = os.fstat(fd)
        _need(
            stat.S_ISREG(info.st_mode)
            and info.st_nlink == 1
            and info.st_uid == owner
            and not stat.S_IMODE(info.st_mode) & 0o022
            and info.st_size <= limit,
            f"unsafe host file: {path.name}",
        )
        value = os.read(fd, limit + 1)
        _need(len(value) == info.st_size, f"host file changed while reading: {path.name}")
        return value
    finally:
        os.close(fd)


def verify_user_state(state: Path) -> tuple[int, Path]:
    uid = os.geteuid()
    _need(uid != 0 and uid == os.getuid(), "run as the actual desktop user, not root")
    home = Path(pwd.getpwuid(uid).pw_dir)
    _need(
        state == home / ".local/share/naga-control",
        "state directory must be HOME/.local/share/naga-control",
    )
    for path in (home, home / ".local", home / ".local/share", state):
        info = path.lstat()
        mode = stat.S_IMODE(info.st_mode)
        _need(
            stat.S_ISDIR(info.st_mode) and info.st_uid == uid and not mode & 0o022,
            f"unsafe user state directory: {path.name}",
        )
    return uid, home


def verify_installer_lock(state: Path, uid: int) -> None:
    lock = state / "install.lock"
    fd = os.open(lock, os.O_RDWR | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        opened, inherited = os.fstat(fd), os.fstat(9)
        _need(
            stat.S_ISREG(opened.st_mode)
            and opened.st_uid == uid
            and opened.st_nlink == 1
            and not stat.S_IMODE(opened.st_mode) & 0o022,
            "unsafe installer lock",
        )
        _need(
            (opened.st_dev, opened.st_ino) == (inherited.st_dev, inherited.st_ino),
            "FD9 is not the exact installer lock",
        )
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            fcntl.flock(fd, fcntl.LOCK_UN)
            raise ValueError("installer lock is not held by inherited FD9")
        try:
            fcntl.flock(9, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("FD9 does not hold the installer lock") from None
    finally:
        os.close(fd)


def kernel() -> str:
    result = _run(["/usr/bin/uname", "-r"])
    value = result.stdout.decode("ascii", "strict").removesuffix("\n")
    _need(
        result.returncode == 0
        and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,127}", value) is not None,
        "unable to identify the running kernel",
    )
    return value


def verify_kernel(current: str) -> None:
    _need(kernel() == current, "running kernel changed during the transaction")


def _which(tool: str) -> bool:
    return shutil.which(tool, path=PATH) is not None


def verify_headers(current: str) -> bool:
    tree = (KERNEL_BUILD_ROOT / current / "build").resolve(strict=True)
    config = _file(tree / ".config", 0, 4 * 1024**2)
    _file(tree / "Makefile", 0, 4 * 1024**2)
    clang_kernel = b"CONFIG_CC_IS_CLANG=y" in config.splitlines()
    tools = ["make", "cc", "dkms", "git", "grep"]
    if clang_kernel:
        tools += [
            "clang",
            "ld.lld",
            "llvm-ar",
            "llvm-nm",
            "llvm-objcopy",
            "llvm-objdump",
            "llvm-readelf",
            "llvm-strip",
        ]
    _need(
        all(_which(tool) for tool in tools),
        "kernel headers, DKMS, compiler, or required tools are missing",
    )
    return clang_kernel


def package_set(
    code: Path,
    source: str,
    pin_module: Any,
    validation: Any,
    workspace: Path,
    owner: int,
    environment: dict[str, str],
    archive_reader: Any,
) -> tuple[tuple[Path, ...], dict[str, str]]:
    base = pin_module.read_pin(code / "buildpython/openrazer_packages/pin.conf")
    pin_ok = base["OPENRAZER_FORK_REPO"] == "Rainexn0b/openrazer" and base["OPENRAZER_COMMIT"] == "6af8abdce9fae433e53ac187615263b43a54e525" and base["OPENRAZER_PKGVER"] + "-" + base["OPENRAZER_PKGREL"] == PACKAGE_VERSION  # fmt: skip
    _need(pin_ok, "staged package pin is not the authorized local cohort")
    pin = dict(base)
    pin["OPENRAZER_COMMIT"] = source
    names = pin_module.package_filenames(pin)
    packages = workspace / "build-stage/packages"
    info = packages.lstat()
    _need(
        stat.S_ISDIR(info.st_mode)
        and info.st_uid == owner
        and not stat.S_IMODE(info.st_mode) & 0o077,
        "package directory is not private",
    )
    sidecar = "openrazer-arch-packages.sha256"
    _need(
        set(os.listdir(packages)) == {*names, sidecar},
        "package directory is not exactly the staged cohort",
    )
    hashes: dict[str, str] = {}
    for name in names:
        path, fileinfo = packages / name, (packages / name).lstat()
        archive_ok = stat.S_ISREG(fileinfo.st_mode) and fileinfo.st_nlink == 1 and fileinfo.st_uid == owner and not stat.S_IMODE(fileinfo.st_mode) & 0o022  # fmt: skip
        _need(archive_ok, f"unsafe package archive: {name}")
        with path.open("rb") as stream:
            hashes[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    side = (packages / sidecar).lstat()
    sidecar_ok = stat.S_ISREG(side.st_mode) and side.st_nlink == 1 and side.st_uid == owner and not stat.S_IMODE(side.st_mode) & 0o022  # fmt: skip
    _need(sidecar_ok, "unsafe package checksum sidecar")
    reader = archive_reader or partial(
        validation.read_archive, environment=environment, cwd=packages
    )
    checked = validation.validate_packages(packages, pin, imports=True, reader=reader, environment=environment)  # fmt: skip
    expected = (*(packages / name for name in names), packages / sidecar)
    _need(checked == expected, "canonical package validator returned unexpected paths")
    return checked, hashes


def _imports() -> tuple[bool, bool]:
    result = _run(
        [
            "/usr/bin/python3",
            "-I",
            "-B",
            "-c",
            "from importlib.machinery import PathFinder as F; p=F.find_spec('openrazer'); "
            "c=F.find_spec('openrazer.client',p.submodule_search_locations) if p else None; "
            "d=F.find_spec('openrazer_daemon'); print(bool(c),bool(d))",
        ],
    )
    _need(
        result.returncode == 0 and result.stdout in (b"False False\n", b"True True\n"),
        "host OpenRazer imports are unknown",
    )
    return result.stdout == b"True True\n", result.stdout == b"True True\n"


def inventory(expected_source: str | None, *, require_managed: bool = False) -> dict[str, Any]:
    result = _run(["/usr/bin/pacman", "-Q"])
    _need(
        result.returncode == 0 and len(result.stdout) <= 1024**2, "pacman inventory is unavailable"
    )
    raw = result.stdout.decode("ascii", "strict")
    _need(not raw or raw.endswith("\n"), "truncated pacman inventory")
    all_packages: dict[str, str] = {}
    for row in raw.splitlines():
        match = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9._+-]*) ([A-Za-z0-9][A-Za-z0-9._:+~+-]*)", row)
        if match is None or match[1] in all_packages:
            raise ValueError("malformed pacman inventory")
        all_packages[match[1]] = match[2]
    related = {
        name: ver
        for name, ver in all_packages.items()
        if "openrazer" in name.lower() or "razer-" in name.lower()
    }
    if not related:
        _need(
            not require_managed and expected_source is None and _imports() == (False, False),
            "OpenRazer state conflicts with an expected managed cohort",
        )
        return {"source": None, "state": "absent"}
    _need(set(related) == set(ROLES), "OpenRazer inventory is partial, conflicting, or unowned")
    _need(
        all(related[name] == PACKAGE_VERSION for name in ROLES),
        "installed package versions are not the exact cohort",
    )
    stamps: list[str] = []
    for role in ROLES:
        stamp = _file(STAMP_ROOT / role / "source-commit", STAMP_OWNER, 41)
        _need(
            re.fullmatch(rb"[0-9a-f]{40}\n", stamp) is not None,
            f"invalid installed source stamp: {role}",
        )
        stamps.append(stamp[:-1].decode("ascii"))
    _need(
        len(set(stamps)) == 1
        and (stamps[0] in OLD_SOURCES or (require_managed and stamps[0] == expected_source)),
        "installed source stamps are unknown or mixed",
    )
    _need(
        expected_source is not None and stamps[0] == expected_source,
        "installed OpenRazer cohort differs from expected source",
    )
    _need(_imports() == (True, True), "managed OpenRazer host imports are not discoverable")
    return {"source": stamps[0], "state": "managed"}


def snapshot(current: str, cohort: dict[str, Any]) -> dict[str, Any]:
    from . import local_dkms

    return local_dkms.snapshot(
        current,
        cohort,
        run=_run,
        module_root=MODULE_ROOT,
        module_owner=MODULE_OWNER,
        version=PACKAGE_VERSION.removesuffix("-1"),
    )


def probe_snapshot(current: str, cohort: dict[str, Any]) -> dict[str, Any]:
    from . import local_dkms

    return local_dkms.probe_snapshot(
        current,
        cohort,
        run=_run,
        module_root=MODULE_ROOT,
        module_owner=MODULE_OWNER,
        version=PACKAGE_VERSION.removesuffix("-1"),
    )


def modules_fresh(before: dict[str, Any], after: dict[str, Any], since: int) -> bool:
    from . import local_dkms

    return local_dkms.modules_fresh(before, after, since)


def naga_inactive(home: Path) -> None:
    runtime = Path(f"/run/user/{os.geteuid()}")
    info = runtime.lstat()
    _need(
        stat.S_ISDIR(info.st_mode)
        and info.st_uid == os.geteuid()
        and not stat.S_IMODE(info.st_mode) & 0o077,
        "user runtime directory is not safe",
    )
    result = _run(
        [
            "/usr/bin/systemctl",
            "--user",
            "show",
            "naga-control.service",
            "--property=ActiveState",
            "--value",
        ],
        home=str(home),
        session=True,
    )
    _need(
        result.returncode == 0 and result.stdout == b"inactive\n",
        "Naga user service is not verified inactive",
    )


def user_in_openrazer_group(home: Path) -> bool:
    result = _run(["/usr/bin/id", "-nG"], home=str(home))
    _need(result.returncode == 0, "could not inspect current user's groups")
    return "openrazer" in result.stdout.decode("ascii", "strict").split()


def add_openrazer_group(home: Path, username: str) -> None:
    _need(
        re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,31}", username) is not None,
        "unsafe desktop username",
    )
    result = _run(
        ["/usr/bin/sudo", "/usr/bin/usermod", "-aG", "openrazer", username],
        home=str(home),
        timeout=None,
        interactive=True,
    )
    _need(
        result.returncode == 0, "openrazer group addition failed after verified package transaction"
    )


def enable_daemon_without_start(home: Path) -> None:
    reload = _run(["/usr/bin/systemctl", "--user", "daemon-reload"], home=str(home), session=True)
    _need(reload.returncode == 0, "OpenRazer user-unit reload failed")
    enable = _run(
        ["/usr/bin/systemctl", "--user", "enable", "openrazer-daemon.service"],
        home=str(home),
        session=True,
    )
    _need(enable.returncode == 0, "OpenRazer daemon enable failed; it was not started")
