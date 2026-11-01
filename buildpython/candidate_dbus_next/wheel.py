"""Bounded, non-extracting wheel checks and deterministic RECORD/ZIP encoding."""

import base64
import csv
import io
import re
import stat
import zipfile

from .pin import sha256

MAX_ARCHIVE = 2 * 1024 * 1024
MAX_MEMBER = 512 * 1024
MAX_TOTAL = 1024 * 1024
MAX_MEMBERS = 64


def record_bytes(members: dict[str, bytes], record: str) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    for name, data in sorted(members.items()):
        if name != record:
            digest = base64.urlsafe_b64encode(bytes.fromhex(sha256(data))).decode().rstrip("=")
            writer.writerow((name, f"sha256={digest}", str(len(data))))
    writer.writerow((record, "", ""))
    return output.getvalue().encode("utf-8")


def check_record(members: dict[str, bytes], record: str) -> None:
    try:
        rows = list(csv.reader(io.StringIO(members[record].decode("utf-8")), strict=True))
    except (KeyError, UnicodeError, csv.Error):
        raise ValueError("Invalid wheel RECORD.") from None
    seen: set[str] = set()
    for row in rows:
        if len(row) != 3 or row[0] in seen or row[0] not in members:
            raise ValueError("Invalid wheel RECORD inventory.")
        name, digest, size = row
        seen.add(name)
        if name == record:
            if digest or size:
                raise ValueError("Wheel RECORD must not hash itself.")
            continue
        expected = (
            base64.urlsafe_b64encode(bytes.fromhex(sha256(members[name]))).decode().rstrip("=")
        )
        if digest != f"sha256={expected}" or size != str(len(members[name])):
            raise ValueError("Wheel RECORD digest or size mismatch.")
    if seen != members.keys():
        raise ValueError("Incomplete wheel RECORD.")


def read_wheel(payload: bytes, *, info: str) -> dict[str, bytes]:
    """Accept only bounded regular members; never extract or execute archive code."""
    if len(payload) > MAX_ARCHIVE:
        raise ValueError("Wheel exceeds archive bound.")
    try:
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            entries = archive.infolist()
            if not entries or len(entries) > MAX_MEMBERS or archive.comment:
                raise ValueError("Invalid wheel inventory bound or comment.")
            members: dict[str, bytes] = {}
            folded: set[str] = set()
            total = 0
            for entry in entries:
                name = entry.filename
                parts = name.split("/")
                if (
                    entry.orig_filename != name
                    or re.fullmatch(r"[A-Za-z0-9_+.-]+(?:/[A-Za-z0-9_+.-]+)+", name) is None
                    or any(part in {".", ".."} for part in parts)
                    or name.casefold() in folded
                    or parts[0] not in {"dbus_next", info}
                    or any(
                        existing.startswith(name + "/") or name.startswith(existing + "/")
                        for existing in members
                    )
                ):
                    raise ValueError("Unsafe or duplicate wheel member.")
                mode = entry.external_attr >> 16
                total += entry.file_size
                if (
                    stat.S_IFMT(mode) not in {0, stat.S_IFREG}
                    or mode & 0o7111
                    or entry.flag_bits & ~0x800
                    or entry.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
                    or entry.extra
                    or entry.comment
                    or entry.file_size > MAX_MEMBER
                    or total > MAX_TOTAL
                ):
                    raise ValueError("Unsafe wheel type, flags or size.")
                members[name] = archive.read(entry)  # Also verifies CRC and local header agreement.
                folded.add(name.casefold())
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError):
        raise ValueError("Malformed wheel archive.") from None
    check_record(members, f"{info}/RECORD")
    return members


def write_wheel(members: dict[str, bytes]) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, data in sorted(members.items()):
            entry = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(entry, data)
    return output.getvalue()
