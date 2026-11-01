"""Fail-closed inventory, metadata and archive checks using synthetic wheels only."""

import csv
import io
import stat
import warnings
import zipfile
from pathlib import Path

import pytest
from candidate_dependency_fakes import input_wheel, members, raw_wheel, recorded, trust_fake

from buildpython.candidate_dbus_next import build, pin, wheel


@pytest.mark.parametrize(
    "name",
    [
        "../escape",
        "/absolute",
        "dbus_next/../escape",
        "dbus_next/./file",
        "dbus_next//file",
        "dbus_next\\evil",
        "C:/evil",
        "other/file.py",
        "dbus_next/",
        "dbus_next/bad\x00tail",
        "dbus_next/é.py",
    ],
)
def test_unsafe_members_are_never_extracted(tmp_path: Path, name: str) -> None:
    payload = raw_wheel([(name, b"bad")])
    with pytest.raises(ValueError):
        wheel.read_wheel(payload, info=pin.OLD_INFO)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("second", ["dbus_next/a.py", "dbus_next/A.py", "dbus_next/a.py/child"])
def test_duplicate_case_alias_and_file_parent_collisions(second: str) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        payload = raw_wheel([("dbus_next/a.py", b"one"), (second, b"two")])
    with pytest.raises(ValueError, match="duplicate"):
        wheel.read_wheel(payload, info=pin.OLD_INFO)


@pytest.mark.parametrize(
    "mode",
    [
        stat.S_IFLNK | 0o777,
        stat.S_IFIFO | 0o644,
        stat.S_IFDIR | 0o755,
        stat.S_IFREG | 0o4755,
        stat.S_IFREG | 0o755,
    ],
)
def test_nonregular_or_executable_members_rejected(mode: int) -> None:
    entry = zipfile.ZipInfo("dbus_next/file")
    entry.create_system = 3
    entry.external_attr = mode << 16
    with pytest.raises(ValueError, match="type"):
        wheel.read_wheel(raw_wheel([(entry, b"target")]), info=pin.OLD_INFO)


@pytest.mark.parametrize("kind", ["archive", "member", "total", "count"])
def test_bounded_archive_reading(monkeypatch: pytest.MonkeyPatch, kind: str) -> None:
    payload = wheel.write_wheel(members())
    monkeypatch.setattr(
        wheel,
        {
            "archive": "MAX_ARCHIVE",
            "member": "MAX_MEMBER",
            "total": "MAX_TOTAL",
            "count": "MAX_MEMBERS",
        }[kind],
        1,
    )
    with pytest.raises(ValueError):
        wheel.read_wheel(payload, info=pin.OLD_INFO)


@pytest.mark.parametrize("kind", ["junk", "truncated", "crc", "extra", "comment", "encrypted"])
def test_malformed_archives_rejected(kind: str) -> None:
    payload = wheel.write_wheel(members())
    if kind == "junk":
        payload = b"not a ZIP"
    elif kind == "truncated":
        payload = payload[:40]
    elif kind == "crc":
        payload = payload.replace(b"MIT fake", b"NOT fake", 1)
    elif kind in {"extra", "comment"}:
        entry = zipfile.ZipInfo("dbus_next/file")
        if kind == "extra":
            entry.extra = b"\x01\x00\x00\x00"
        else:
            entry.comment = b"unexpected"
        payload = raw_wheel([(entry, b"content")])
    else:
        data = bytearray(payload)
        local = data.index(b"PK\x03\x04")
        central = data.index(b"PK\x01\x02")
        data[local + 6] |= 1
        data[central + 8] |= 1
        payload = bytes(data)
    with pytest.raises(ValueError):
        wheel.read_wheel(payload, info=pin.OLD_INFO)


@pytest.mark.parametrize(
    "kind",
    [
        "missing",
        "duplicate",
        "extra",
        "wrong-hash",
        "wrong-size",
        "self-hash",
        "bad-csv",
        "bad-utf8",
    ],
)
def test_record_inventory_and_hash_consistency(kind: str) -> None:
    value = members()
    record = f"{pin.OLD_INFO}/RECORD"
    rows = list(csv.reader(io.StringIO(value[record].decode())))
    if kind == "missing":
        rows.pop(0)
    elif kind == "duplicate":
        rows.append(rows[0])
    elif kind == "extra":
        rows.append(["dbus_next/not-there", "", ""])
    elif kind == "wrong-hash":
        rows[0][1] = "sha256=wrong"
    elif kind == "wrong-size":
        rows[0][2] = "999"
    elif kind == "self-hash":
        rows[-1][1] = "sha256=wrong"
    output = io.StringIO()
    csv.writer(output).writerows(rows)
    value[record] = output.getvalue().encode()
    if kind == "bad-csv":
        value[record] = b'"unterminated'
    elif kind == "bad-utf8":
        value[record] = b"\xff"
    with pytest.raises(ValueError, match="RECORD"):
        wheel.read_wheel(wheel.write_wheel(value), info=pin.OLD_INFO)


@pytest.mark.parametrize("change", ["inventory", "license", "source"])
def test_archive_hash_does_not_replace_member_license_pins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    upstream = input_wheel(tmp_path, monkeypatch)
    trusted = members()
    value = dict(trusted)
    if change == "inventory":
        value["dbus_next/extra.py"] = b"extra"
    elif change == "license":
        value[f"{pin.OLD_INFO}/LICENSE"] = b"changed license"
    else:
        value[pin.SOURCE] += b"extra source"
    payload = wheel.write_wheel(recorded(value))
    trust_fake(monkeypatch, trusted, payload)  # Archive identity allowed; member/license pin not.
    upstream.write_bytes(payload)
    with pytest.raises(ValueError, match="provenance"):
        build.build_candidate_wheel(upstream, tmp_path / "out", candidate=True)
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    "field,replacement",
    [
        ("Name: dbus-next", "Name: other"),
        ("Version: 0.2.3", "Version: 0.2.4"),
        ("License: MIT", "License: other"),
        ("Version: 0.2.3", "Version: 0.2.3\nVersion: 0.2.3"),
        ("License: MIT", "License: MIT\nRequires-Dist: other"),
    ],
)
def test_metadata_is_checked_even_for_a_trusted_fake_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, field: str, replacement: str
) -> None:
    value = members()
    metadata = f"{pin.OLD_INFO}/METADATA"
    value[metadata] = value[metadata].replace(field.encode(), replacement.encode())
    value = recorded(value)
    payload = wheel.write_wheel(value)
    trust_fake(monkeypatch, value, payload)
    upstream = tmp_path / pin.UPSTREAM_FILENAME
    upstream.write_bytes(payload)
    with pytest.raises(ValueError, match="metadata"):
        build.build_candidate_wheel(upstream, tmp_path / "out", candidate=True)
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    "field,replacement",
    [
        ("Wheel-Version: 1.0", "Wheel-Version: 2.0"),
        ("Root-Is-Purelib: true", "Root-Is-Purelib: false"),
        ("Tag: py3-none-any", "Tag: cp314-cp314-linux_x86_64"),
        ("Tag: py3-none-any", "Tag: py3-none-any\nTag: other"),
    ],
)
def test_wheel_metadata_must_match_candidate_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, field: str, replacement: str
) -> None:
    value = members()
    name = f"{pin.OLD_INFO}/WHEEL"
    value[name] = value[name].replace(field.encode(), replacement.encode())
    value = recorded(value)
    payload = wheel.write_wheel(value)
    trust_fake(monkeypatch, value, payload)
    upstream = tmp_path / pin.UPSTREAM_FILENAME
    upstream.write_bytes(payload)
    with pytest.raises(ValueError, match="wheel metadata"):
        build.build_candidate_wheel(upstream, tmp_path / "out", candidate=True)
    assert not (tmp_path / "out").exists()
