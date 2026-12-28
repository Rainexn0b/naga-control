"""Checkout-only Linux software inventory for the attended dock trial."""

import os
import re
import stat
import sys
from pathlib import Path

_RELEASE = re.compile(r"([0-9]{1,3}\.[0-9]{1,3}(?:\.[0-9]{1,3})?)(?:[A-Za-z._+-][A-Za-z0-9._+-]*)?")
_TOOLS = {
    "Common": ("make", "cc"),
    "GNU": ("gcc", "ld", "as", "ar", "nm", "objcopy", "objdump", "readelf", "strip"),
    "LLVM": (
        "clang",
        "ld.lld",
        "llvm-ar",
        "llvm-nm",
        "llvm-objcopy",
        "llvm-objdump",
        "llvm-readelf",
        "llvm-strip",
    ),
}
_LOCKDOWN = {
    "[none] integrity confidentiality": "none",
    "none [integrity] confidentiality": "integrity",
    "none integrity [confidentiality]": "confidentiality",
}


def _read(path: Path, limit: int = 256) -> str | None:
    """Only small regular metadata files; procfs sizes need not reflect content."""
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            return None
        with path.open("rb") as source:
            data = source.read(limit + 1)
        if not data or len(data) > limit or b"\0" in data:
            return None
        return data.decode("utf-8").removesuffix("\n")
    except (OSError, UnicodeError):
        return None


def _release(value: str | None) -> re.Match[str] | None:
    if not value or len(value) > 64 or ".." in value:
        return None
    return _RELEASE.fullmatch(value)


def _build(root: Path, release: str) -> Path | None:
    # Distribution build links commonly point into /usr/src on split-header systems.
    try:
        tree = (root / "lib/modules" / release / "build").resolve(strict=True)
        if tree.is_dir() and any(
            tree.is_relative_to(root / base)
            for base in ("lib/modules", "usr/lib/modules", "usr/src")
        ):
            return tree
    except (OSError, RuntimeError):
        pass
    return None


def _header(tree: Path | None, name: str, limit: int = 256) -> str | None:
    if tree is not None:
        try:
            path = (tree / name).resolve(strict=True)
            if path.is_relative_to(tree):
                return _read(path, limit)
        except (OSError, RuntimeError):
            pass
    return None


def _compare(value: str | None, running: str) -> str:
    if not _release(value):
        return "unknown"
    return "match" if value == running else "mismatch"


def _flag(config: str | None, name: str) -> str | None:
    """Only explicit Kconfig booleans count. Never evaluate configuration text."""
    entries = re.findall(rf"^[ \t]*(?:#[ \t]*)?{name}\b.*$", config or "", re.MULTILINE)
    if not entries:
        return None
    values = {f"{name}=y": "yes", f"{name}=n": "no", f"# {name} is not set": "no"}
    return values.get(entries[0], "unknown") if len(entries) == 1 else "unknown"


def _compiler(config: str | None) -> str:
    gcc = _flag(config, "CONFIG_CC_IS_GCC")
    clang = _flag(config, "CONFIG_CC_IS_CLANG")
    if gcc == "yes" and clang in (None, "no"):
        return "GCC"
    if clang == "yes" and gcc in (None, "no"):
        return "Clang (LLVM=1)"
    return "unknown"


def _headers(root: Path, running: str) -> list[str]:
    match = _release(running)
    version = match[1] if match else "unknown"
    tree = _build(root, running) if match else None
    makefile = _header(tree, "Makefile", 4 * 1024**2)
    config = _header(tree, ".config", 4 * 1024**2)
    release = _compare(_header(tree, "include/config/kernel.release"), running)
    uts = _header(tree, "include/generated/utsrelease.h")
    define = re.fullmatch(r'#define[ \t]+UTS_RELEASE[ \t]+"([^"]+)"', uts or "")
    generated = _compare(define[1] if define else None, running)
    compiler = _compiler(config) if release == generated == "match" and makefile else "unknown"
    return [
        f"Running kernel (numeric version only): {version}",
        f"Build directory: {'found' if tree else 'unknown'}",
        f"Build Makefile: {'readable' if makefile else 'unknown'}",
        f"Build config: {'readable' if config else 'unknown'}",
        f"kernel.release vs running: {release}",
        f"UTS_RELEASE vs running: {generated}",
        f"Compiler for matching headers: {compiler}",
        *[
            f"Build config {key}: {_flag(config, key) or 'unknown'}"
            for key in ("CONFIG_MODULES", "CONFIG_MODULE_SIG", "CONFIG_MODULE_SIG_FORCE")
        ],
    ]


def _tool(root: Path, name: str) -> str:
    result = "missing"
    for directory in ("usr/bin", "bin"):
        path = root / directory / name
        try:
            if stat.S_ISREG(path.stat().st_mode) and os.access(path, os.X_OK):
                return "found"
            result = "not executable"
        except FileNotFoundError:
            continue
        except OSError:
            result = "unknown"
    return result


def software_report(root: Path) -> str:
    """Use the system root in the CLI and a synthetic tree in tests."""
    running = _read(root / "proc/sys/kernel/osrelease")
    disabled = _read(root / "proc/sys/kernel/modules_disabled")
    enforce = _read(root / "sys/module/module/parameters/sig_enforce")
    lockdown = _read(root / "sys/kernel/security/lockdown")
    boolean = {"0": "no", "1": "yes"}
    signature = {**boolean, "Y": "yes", "N": "no"}
    lines = [
        "Dock trial: software observations only",
        *_headers(root, running or ""),
        f"Runtime modules_disabled: {boolean.get(disabled or '', 'unknown')}",
        f"Runtime sig_enforce: {signature.get(enforce or '', 'unknown')}",
        f"Runtime lockdown: {_LOCKDOWN.get(lockdown or '', 'unknown')}",
    ]
    for family, tools in _TOOLS.items():
        lines.append(f"{family} tools (metadata only):")
        lines.extend(f"  {name}: {_tool(root, name)}" for name in tools)
    lines.append("Module acceptance, staging, hardware and recovery remain unverified.")
    return "\n".join(lines)


def main() -> int:
    if len(sys.argv) != 1:
        print("This preflight takes no arguments.", file=sys.stderr)
        return 2
    if sys.platform != "linux":
        print("This preflight requires Linux.", file=sys.stderr)
        return 2
    uids, gids = os.getresuid(), os.getresgid()
    if (
        0 in uids + gids
        or len(set(uids)) != 1
        or len(set(gids)) != 1
        or any(key in os.environ for key in ("SUDO_UID", "SUDO_USER", "PKEXEC_UID", "DOAS_USER"))
    ):
        print("Run directly as an unprivileged user.", file=sys.stderr)
        return 2
    print(software_report(Path("/")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
