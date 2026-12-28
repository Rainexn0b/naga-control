"""Read-only Linux Bluetooth HID metadata check. See docs/bluetooth.md."""

import re
import stat
import sys
from collections.abc import Sequence
from enum import Enum
from pathlib import Path

# The kernel uses short IDs in the bus entry and zero-padded IDs in uevent.
# This observed tuple is only a metadata hint, never an input or hardware route.
_ENTRY = re.compile(r"0005:068E:00E9\.[0-9A-F]{4,8}", re.ASCII | re.IGNORECASE)
_HID_ID = b"HID_ID=0005:0000068E:000000E9"
_MAX_UEVENT = 65536
_USAGE = (
    "Usage: Naga-Control-x86_64.AppImage bluetooth-check [--help]\n"
    "   or: python3 src/naga_control/diagnostics/bluetooth.py [--help]"
)


class Finding(Enum):
    CANDIDATE = (
        0,
        "Naga V3 Pro Bluetooth HID metadata candidate (BUS_BLUETOOTH 068E:00E9). "
        "For settings and remapping, use USB or HyperSpeed, one at a time.",
    )
    ABSENT = (1, "No matching Bluetooth HID metadata found.")
    AMBIGUOUS = (2, "Ambiguous Bluetooth HID metadata. No device selected.")
    INCONCLUSIVE = (3, "Bluetooth HID metadata unavailable or inconsistent. Check again later.")


def _confirmed_record(entry: Path, sysfs: Path) -> bool:
    device = entry.resolve(strict=True)
    if device.name != entry.name or not device.is_relative_to(sysfs / "devices"):
        return False
    metadata = device / "uevent"
    if not stat.S_ISREG(metadata.lstat().st_mode):
        return False
    with metadata.open("rb") as stream:
        data = stream.read(_MAX_UEVENT + 1)
    if len(data) > _MAX_UEVENT:
        return False
    # Ignore names, addresses and all other fields, even non-UTF-8 values.
    ids = [line.upper() for line in data.split(b"\n") if line.startswith(b"HID_ID=")]
    return ids == [_HID_ID]


def scan(sysfs: Path) -> Finding:
    """Inspect only the HID bus index and, for a single candidate, its uevent."""
    try:
        sysfs = sysfs.resolve(strict=True)
        entries = sysfs / "bus/hid/devices"
        candidates = [entry for entry in entries.iterdir() if _ENTRY.fullmatch(entry.name)]
        if not candidates:
            return Finding.ABSENT
        if len(candidates) != 1:
            return Finding.AMBIGUOUS
        if _confirmed_record(candidates[0], sysfs):
            return Finding.CANDIDATE
    except (OSError, RuntimeError):
        # Includes hot-unplug, permission failure and symlink loops. Exception
        # text can expose device paths, so only emit a fixed result.
        return Finding.INCONCLUSIVE
    return Finding.INCONCLUSIVE


def main(argv: Sequence[str], *, sysfs: Path) -> int:
    if argv:
        if tuple(argv) == ("--help",):
            print(_USAGE)
            print("Check for Naga V3 Pro Bluetooth HID metadata only. No device control.")
            return 0
        print(_USAGE, file=sys.stderr)
        return 64
    code, message = scan(sysfs).value
    print(message)
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:], sysfs=Path("/sys")))
