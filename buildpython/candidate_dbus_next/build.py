"""Explicit candidate wheel builder: pinned local input, fresh output, no install."""

import argparse
import json
import os
import stat
from collections.abc import Sequence
from email import policy
from email.parser import BytesParser
from pathlib import Path

from . import pin
from .wheel import read_wheel, record_bytes, write_wheel


def _json(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode("ascii")


def _read_upstream(path: Path) -> bytes:
    if path.name != pin.UPSTREAM_FILENAME:
        raise ValueError("Expected the exact upstream wheel filename.")
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as source:
        details = os.fstat(source.fileno())
        if not stat.S_ISREG(details.st_mode) or details.st_size != pin.UPSTREAM_SIZE:
            raise ValueError("Expected a regular upstream wheel of the pinned size.")
        payload = source.read(pin.UPSTREAM_SIZE + 1)
    if len(payload) != pin.UPSTREAM_SIZE or pin.sha256(payload) != pin.UPSTREAM_SHA256:
        raise ValueError("Upstream wheel provenance mismatch.")
    return payload


def _replace_once(data: bytes, old: bytes, new: bytes) -> bytes:
    if data.count(old) != 1:
        raise ValueError("Candidate patch or identity change does not apply exactly once.")
    return data.replace(old, new)


def _check_metadata(members: dict[str, bytes]) -> None:
    metadata = BytesParser(policy=policy.default).parsebytes(members[f"{pin.OLD_INFO}/METADATA"])
    for key, expected in (
        ("Name", "dbus-next"),
        ("Version", pin.UPSTREAM_VERSION),
        ("License", "MIT"),
    ):
        if metadata.get_all(key) != [expected]:
            raise ValueError("Unexpected upstream package metadata.")
    if metadata.defects or metadata.get_all("Requires-Dist"):
        raise ValueError("Unexpected upstream metadata defects or dependencies.")
    wheel = BytesParser(policy=policy.default).parsebytes(members[f"{pin.OLD_INFO}/WHEEL"])
    for key, expected in (
        ("Wheel-Version", "1.0"),
        ("Root-Is-Purelib", "true"),
        ("Tag", "py3-none-any"),
    ):
        if wheel.get_all(key) != [expected]:
            raise ValueError("Unexpected upstream wheel metadata.")
    if members[f"{pin.OLD_INFO}/top_level.txt"] != b"dbus_next\n":
        raise ValueError("Unexpected upstream top-level package.")


def _candidate(payload: bytes) -> tuple[bytes, dict[str, object]]:
    upstream = read_wheel(payload, info=pin.OLD_INFO)
    inventory = {name: pin.sha256(data) for name, data in upstream.items()}
    if inventory != pin.member_pins():
        raise ValueError("Upstream member or license provenance mismatch.")
    if pin.sha256((pin.DIRECTORY / "send-reply.patch").read_bytes()) != pin.PATCH_SHA256:
        raise ValueError("Reviewed patch provenance mismatch.")
    _check_metadata(upstream)
    members = {
        name.replace(pin.OLD_INFO + "/", pin.NEW_INFO + "/", 1): data
        for name, data in upstream.items()
    }
    members[pin.SOURCE] = _replace_once(members[pin.SOURCE], pin.BEFORE, pin.AFTER)
    members["dbus_next/__version__.py"] = _replace_once(
        members["dbus_next/__version__.py"],
        b"__version__ = '0.2.3'\n",
        f"__version__ = '{pin.CANDIDATE_VERSION}'\n".encode("ascii"),
    )
    metadata = f"{pin.NEW_INFO}/METADATA"
    members[metadata] = _replace_once(
        members[metadata],
        b"Version: 0.2.3\n",
        f"Version: {pin.CANDIDATE_VERSION}\n".encode("ascii"),
    )
    provenance: dict[str, object] = {
        "schema_version": 1,
        "candidate_only": True,
        "distribution": "dbus-next",
        "version": pin.CANDIDATE_VERSION,
        "upstream": {
            "filename": pin.UPSTREAM_FILENAME,
            "size": pin.UPSTREAM_SIZE,
            "sha256": pin.UPSTREAM_SHA256,
            "url": pin.UPSTREAM_URL,
            "members_sha256": inventory,
        },
        "patch": {
            "path": pin.SOURCE,
            "sha256": pin.PATCH_SHA256,
            "before_sha256": inventory[pin.SOURCE],
            "after_sha256": pin.sha256(members[pin.SOURCE]),
            "description": "Return SendReply._exit from SendReply.__exit__; no other behavior change.",
        },
        "identity_changes": ["dist-info directory", "METADATA Version", "dbus_next/__version__.py"],
        "builder_sha256": {
            name: pin.sha256((pin.DIRECTORY / name).read_bytes())
            for name in (
                "__init__.py",
                "build.py",
                "pin.py",
                "wheel.py",
                "send-reply.patch",
                "upstream-members.json",
            )
        },
        "encoding": "sorted ZIP_STORED; 2020-01-01 UTC; regular 0644; sha256 RECORD",
    }
    members[f"{pin.NEW_INFO}/naga-candidate.json"] = _json(provenance)
    record = f"{pin.NEW_INFO}/RECORD"
    members[record] = record_bytes(members, record)
    wheel = write_wheel(members)
    if read_wheel(wheel, info=pin.NEW_INFO) != members:
        raise ValueError("Candidate wheel self-check failed.")
    receipt = {
        **provenance,
        "artifact": {"filename": pin.FILENAME, "size": len(wheel), "sha256": pin.sha256(wheel)},
        "members_sha256": {name: pin.sha256(data) for name, data in members.items()},
    }
    return wheel, receipt


def build_candidate_wheel(upstream: Path, output: Path, *, candidate: bool = False) -> Path:
    """No network/subprocess/import of input. Caller owns a trusted output parent.

    Validate everything in memory before claiming a new directory. Never reuse,
    replace, recursively clean or follow a final output symlink. A write failure
    leaves an incomplete directory for inspection, never a reusable build cache.
    Completion receipt is written last; consumers must verify its artifact hash.
    """
    if candidate is not True:
        raise ValueError("Candidate dependency construction requires exact boolean opt-in.")
    wheel, receipt = _candidate(_read_upstream(upstream))
    if output.name in {"", ".", ".."}:
        raise ValueError("Expected a fresh named output directory.")
    parent = os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.mkdir(output.name, mode=0o700, dir_fd=parent)
        directory = os.open(
            output.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent
        )
        try:
            files = {
                pin.FILENAME: wheel,
                "requirements-candidate.txt": (
                    f"dbus-next=={pin.CANDIDATE_VERSION} --hash=sha256:{pin.sha256(wheel)}\n"
                ).encode("ascii"),
                "provenance.json": _json(receipt),
            }
            for name, data in files.items():
                descriptor = os.open(
                    name,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                    0o600,
                    dir_fd=directory,
                )
                with os.fdopen(descriptor, "wb") as target:
                    target.write(data)
                    target.flush()
                    os.fsync(target.fileno())
            os.fsync(directory)
        finally:
            os.close(directory)
        os.fsync(parent)
    finally:
        os.close(parent)
    return output / pin.FILENAME


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", action="store_true", required=True)
    parser.add_argument("--upstream-wheel", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        print(build_candidate_wheel(args.upstream_wheel, args.output, candidate=args.candidate))
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
