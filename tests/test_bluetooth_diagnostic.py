"""Synthetic HID bus metadata only. Never inspect the host sysfs tree."""

from pathlib import Path
from typing import BinaryIO
from unittest.mock import Mock

import pytest

from naga_control.diagnostics.bluetooth import Finding, main, scan

ENTRY = "0005:068E:00E9.00AB"
HID_ID = b"HID_ID=0005:0000068E:000000E9"
PRIVATE = (
    b"HID_NAME=personal mouse \xff\n"
    b"HID_PHYS=01:23:45:67:89:AB\n"
    b"HID_UNIQ=FE:DC:BA:98:76:54\n"
    b"DEVPATH=/private/location\n"
)


@pytest.fixture
def sysfs(tmp_path: Path) -> Path:
    root = tmp_path / "private-sysfs"
    (root / "bus/hid/devices").mkdir(parents=True)
    return root


def _device(root: Path, name: str = ENTRY, record: bytes = HID_ID) -> Path:
    device = root / "devices/virtual/misc/uhid" / name
    device.mkdir(parents=True)
    (device / "uevent").write_bytes(PRIVATE + record + b"\n")
    link = root / "bus/hid/devices" / name
    link.symlink_to(Path("../../..") / device.relative_to(root))
    return device


def test_only_candidate_uevent_is_read_and_output_is_fixed(
    sysfs: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    device = _device(sysfs)
    # A misleading label and matching uevent in an unrelated entry must be ignored.
    _device(sysfs, "0005:1532:00E9.0002", HID_ID + b"\nHID_NAME=Razer Naga V3 Pro")
    _device(sysfs, "0003:1532:00E8.0003")
    original_open = Path.open
    reads: list[Path] = []

    def checked_open(path: Path, mode: str) -> BinaryIO:
        assert path == device / "uevent" and mode == "rb"
        reads.append(path)
        return original_open(path, "rb")

    monkeypatch.setattr(Path, "open", checked_open)
    assert main([], sysfs=sysfs) == 0
    assert reads == [device / "uevent"]
    out, err = capsys.readouterr()
    assert err == ""
    assert out == (
        "Naga V3 Pro Bluetooth HID metadata candidate (BUS_BLUETOOTH 068E:00E9). "
        "For settings and remapping, use USB or HyperSpeed, one at a time.\n"
    )


def test_case_insensitive_hex_and_no_model_name_required(sysfs: Path) -> None:
    device = _device(sysfs, ENTRY.lower())
    (device / "uevent").write_bytes(b"HID_ID=0005:0000068e:000000e9\n")
    assert scan(sysfs) is Finding.CANDIDATE


@pytest.mark.parametrize(
    "name",
    [
        "0003:068E:00E9.0001",
        "0005:1532:00E9.0001",
        "0005:068E:00E8.0001",
        "0003:1532:00E7.0001",
        "0003:1532:00E8.0001",
        "0005:068E:00E9",
        "0005:068E:00E9.000Z",
        ENTRY + "-suffix",
        "Razer Naga V3 Pro",
    ],
)
def test_other_entries_are_never_opened(
    sysfs: Path, name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _device(sysfs, name)
    monkeypatch.setattr(Path, "open", Mock(side_effect=AssertionError("unrelated device")))
    assert scan(sysfs) is Finding.ABSENT


@pytest.mark.parametrize(
    "record",
    [
        b"HID_NAME=Razer Naga V3 Pro",
        b"HID_ID=0003:0000068E:000000E9",
        b"HID_ID=0005:00001532:000000E9",
        b"HID_ID=0005:0000068E:000000E8",
        b"HID_ID=0005:068E:00E9",
        b"HID_NAME=" + HID_ID,
        HID_ID + b"0",
        HID_ID + b"\n" + HID_ID,
        HID_ID + b"\nHID_ID=0005:00001532:000000E8",
        HID_ID + b"\nHID_NAME=" + b"x" * 65536,
    ],
)
def test_missing_malformed_or_conflicting_metadata_is_inconclusive(
    sysfs: Path, record: bytes
) -> None:
    _device(sysfs, record=record)
    assert scan(sysfs) is Finding.INCONCLUSIVE


def test_ambiguous_entries_do_not_select_or_open_a_device(
    sysfs: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _device(sysfs)
    _device(sysfs, "0005:068E:00E9.00AC")
    monkeypatch.setattr(Path, "open", Mock(side_effect=AssertionError("ambiguous")))
    assert main([], sysfs=sysfs) == 2
    assert capsys.readouterr() == ("Ambiguous Bluetooth HID metadata. No device selected.\n", "")


def test_unreadable_or_disappearing_metadata_is_not_absence(
    sysfs: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([], sysfs=sysfs) == 1
    assert capsys.readouterr() == ("No matching Bluetooth HID metadata found.\n", "")
    device = _device(sysfs)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", Mock(side_effect=PermissionError(f"private: {device}")))
        assert main([], sysfs=sysfs) == 3
        assert capsys.readouterr() == (
            "Bluetooth HID metadata unavailable or inconsistent. Check again later.\n",
            "",
        )
    (device / "uevent").unlink()
    assert scan(sysfs) is Finding.INCONCLUSIVE
    device.rmdir()
    assert scan(sysfs) is Finding.INCONCLUSIVE
    assert scan(sysfs / "missing") is Finding.INCONCLUSIVE


def test_redirected_metadata_is_rejected_without_reading(
    sysfs: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    device = _device(sysfs)
    metadata = device / "uevent"
    metadata.unlink()
    metadata.symlink_to("other")
    (device / "other").write_bytes(HID_ID)
    outside = sysfs.parent / ENTRY
    outside.mkdir()
    (outside / "uevent").write_bytes(HID_ID)
    monkeypatch.setattr(Path, "open", Mock(side_effect=AssertionError("redirected")))
    assert scan(sysfs) is Finding.INCONCLUSIVE
    link = sysfs / "bus/hid/devices" / ENTRY
    link.unlink()
    link.symlink_to(outside)
    assert scan(sysfs) is Finding.INCONCLUSIVE


def test_cli_takes_no_identifiers_or_path_arguments(
    sysfs: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(Path, "iterdir", Mock(side_effect=AssertionError("unexpected scan")))
    assert main(["--help"], sysfs=sysfs) == 0
    assert "Usage:" in capsys.readouterr().out
    assert main(["--path", "/private/example"], sysfs=sysfs) == 64
    out, err = capsys.readouterr()
    assert not out and "Usage:" in err and "private" not in err
