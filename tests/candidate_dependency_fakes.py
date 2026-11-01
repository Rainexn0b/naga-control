"""Tiny local wheels; tests never download, install, import payloads or use devices."""

import io
import zipfile
from pathlib import Path

import pytest

from buildpython.candidate_dbus_next import pin
from buildpython.candidate_dbus_next.wheel import record_bytes, write_wheel


def members() -> dict[str, bytes]:
    value = {
        "dbus_next/__init__.py": b"raise AssertionError('wheel payload must not execute')\n",
        pin.SOURCE: pin.BEFORE,
        "dbus_next/__version__.py": b"__version__ = '0.2.3'\n",
        f"{pin.OLD_INFO}/LICENSE": b"MIT fake license, not upstream\n",
        f"{pin.OLD_INFO}/METADATA": b"Metadata-Version: 2.1\nName: dbus-next\nVersion: 0.2.3\nLicense: MIT\n\n",
        f"{pin.OLD_INFO}/WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n\n",
        f"{pin.OLD_INFO}/top_level.txt": b"dbus_next\n",
    }
    return recorded(value)


def recorded(value: dict[str, bytes]) -> dict[str, bytes]:
    result = dict(value)
    name = f"{pin.OLD_INFO}/RECORD"
    result[name] = record_bytes(result, name)
    return result


def trust_fake(monkeypatch: pytest.MonkeyPatch, value: dict[str, bytes], payload: bytes) -> None:
    """Test-only pin replacement; no runtime/public override exists."""
    monkeypatch.setattr(pin, "UPSTREAM_SIZE", len(payload))
    monkeypatch.setattr(pin, "UPSTREAM_SHA256", pin.sha256(payload))
    monkeypatch.setattr(pin, "member_pins", lambda: {n: pin.sha256(b) for n, b in value.items()})


def input_wheel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    value = members()
    payload = write_wheel(value)
    trust_fake(monkeypatch, value, payload)
    path = tmp_path / pin.UPSTREAM_FILENAME
    path.write_bytes(payload)
    return path


def raw_wheel(entries: list[tuple[str | zipfile.ZipInfo, bytes]]) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, data in entries:
            archive.writestr(name, data)
    return output.getvalue()
