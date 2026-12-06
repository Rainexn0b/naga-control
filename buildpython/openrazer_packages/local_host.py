"""Read-only Arch host gates and post-transaction OpenRazer verification."""

from __future__ import annotations

import fcntl
import os
import pwd
import re
import shutil
import stat
import subprocess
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


def verify_headers(current: str) -> None:
    tree = (KERNEL_BUILD_ROOT / current / "build").resolve(strict=True)
    config = _file(tree / ".config", 0, 4 * 1024**2)
    _file(tree / "Makefile", 0, 4 * 1024**2)
    tools = ["make", "cc", "dkms", "git", "grep"]
    if b"CONFIG_CC_IS_CLANG=y" in config.splitlines():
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


def _dkms(current: str, managed: bool) -> str | None:
    result = _run(["/usr/bin/dkms", "status"])
    _need(
        result.returncode == 0 and len(result.stdout) <= 256 * 1024, "DKMS inventory is unavailable"
    )
    entries = [
        row
        for row in result.stdout.decode("ascii", "strict").splitlines()
        if row.startswith("openrazer-driver/")
    ]
    if not managed:
        _need(not entries, "unowned OpenRazer DKMS state conflicts with absent packages")
        return None
    prefix = f"openrazer-driver/3.12.1.pr2904.fix3, {current}, "
    active = [row for row in entries if row.startswith(prefix)]
    if (
        len(active) != 1
        or re.fullmatch(re.escape(prefix) + r"[A-Za-z0-9_+-]+: installed", active[0]) is None
        or not all(row.startswith("openrazer-driver/3.12.1.pr2904.fix3, ") for row in entries)
    ):
        raise ValueError("exact running-kernel OpenRazer DKMS record is not installed")
    return active[0]


def _module(module: str, current: str) -> dict[str, Any] | None:
    result = _run(["/usr/bin/modinfo", "-k", current, "-n", module])
    if result.returncode:
        error = result.stderr.decode("utf-8", "replace")
        _need(
            not result.stdout
            and re.search(rf"Module {re.escape(module)} not found\.?\s*$", error) is not None,
            f"modinfo could not verify {module}",
        )
        return None
    raw = result.stdout.decode("utf-8", "strict")
    _need(raw.endswith("\n") and raw.count("\n") == 1, f"invalid modinfo path for {module}")
    path = Path(raw[:-1])
    _need(path.is_absolute() and ".." not in path.parts, f"unsafe module path: {module}")
    root = (MODULE_ROOT / current).resolve(strict=True)
    dkms = (root / "updates/dkms").resolve(strict=True)
    info = path.lstat()
    _need(
        stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
        f"module path is a symlink or non-file: {module}",
    )
    real = path.resolve(strict=True)
    _need(real.is_relative_to(dkms), f"{module} is not installed under current-kernel updates/dkms")
    info = real.lstat()
    _need(
        stat.S_ISREG(info.st_mode)
        and info.st_nlink == 1
        and info.st_uid == MODULE_OWNER
        and not stat.S_IMODE(info.st_mode) & 0o022,
        f"unsafe installed module file: {module}",
    )
    return {
        "path": str(real),
        "dev": info.st_dev,
        "ino": info.st_ino,
        "size": info.st_size,
        "mtime_ns": info.st_mtime_ns,
        "ctime_ns": info.st_ctime_ns,
    }


def snapshot(current: str, cohort: dict[str, Any]) -> dict[str, Any]:
    managed = cohort["state"] == "managed"
    dkms = _dkms(current, managed)
    modules = {name: _module(name, current) for name in MODULES}
    _need(
        all(modules.values()) if managed else not any(modules.values()),
        "module files conflict with the installed cohort",
    )
    return {"dkms": dkms, "inventory": cohort, "kernel": current, "modules": modules}


def modules_fresh(before: dict[str, Any], after: dict[str, Any], since: int) -> bool:
    for name in MODULES:
        old, new = before["modules"][name], after["modules"][name]
        if new is None or new["ctime_ns"] < since:
            return False
        if old is not None and old["ctime_ns"] >= new["ctime_ns"]:
            return False
    return True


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
