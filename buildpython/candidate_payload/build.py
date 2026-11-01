"""Candidate-only source/dependency payload, exact RECORD preserved without pip."""

import argparse
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from buildpython.candidate_dbus_next import pin
from buildpython.candidate_dbus_next.wheel import check_record, read_wheel

from .files import read_file, read_tree, write_tree

DEPENDENCY_SHA256 = "6e2b65a8d9da7b41b862e73d6838df0d191e79df012f449893a74279bb3bd880"
DEPENDENCY_SIZE = 232684
GUARD = "python/naga_control/ipc/candidate_dbus_next.json"
REQUIRED = {
    "__init__.py",
    "ipc/candidate_dbus_next.json",
    "ipc/candidate_native_transport.py",
    "application/candidate_process.py",
    "gui/candidate_process.py",
}


@dataclass(frozen=True)
class CandidatePayload:
    root: Path
    receipt_sha256: str


def _json(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode("ascii")


def _check_dependency(members: dict[str, bytes], guard: bytes) -> None:
    document = json.loads(guard)
    expected = {name: pin.sha256(data) for name, data in members.items()}
    if (
        document
        != {
            "version": pin.CANDIDATE_VERSION,
            "artifact_sha256": DEPENDENCY_SHA256,
            "members_sha256": expected,
        }
        or len(expected) != 31
    ):
        raise ValueError("Candidate dependency/JSON guard provenance mismatch.")
    check_record(members, f"{pin.NEW_INFO}/RECORD")


def materialize_candidate(
    source: Path, wheel: Path, output: Path, *, candidate: bool = False
) -> CandidatePayload:
    """Local trusted source checkout, pinned local wheel, exclusive fresh output.

    This is NOT an installed distribution/AppImage/venv and ships no launcher.
    It contains source, GUI assets, the guard, licenses and exact dependency bytes.
    Other runtime dependencies remain caller-owned. Provenance is an integrity
    receipt, not a signature or hardware/deployment approval. No payload executes.
    """
    if candidate is not True:
        raise ValueError("Candidate payload requires exact boolean opt-in.")
    payload = read_file(wheel)
    if (
        wheel.name != pin.FILENAME
        or len(payload) != DEPENDENCY_SIZE
        or pin.sha256(payload) != DEPENDENCY_SHA256
    ):
        raise ValueError("Expected the exact reviewed candidate wheel.")
    dependency = read_wheel(payload, info=pin.NEW_INFO)
    package = read_tree(source / "src/naga_control", source=True)
    if not package.keys() >= REQUIRED:
        raise ValueError("Candidate source package is incomplete.")
    for name in package:
        if not (
            name.endswith(".py")
            or name == "ipc/candidate_dbus_next.json"
            or (name.startswith("gui/assets/") and name.endswith((".png", ".json")))
        ):
            raise ValueError("Unexpected source package data.")
    _check_dependency(dependency, package["ipc/candidate_dbus_next.json"])
    members = {f"python/naga_control/{name}": data for name, data in package.items()}
    members.update({"python/" + name: data for name, data in dependency.items()})
    members["licenses/Naga-Control-LICENSE"] = read_file(source / "LICENSE")
    members["provenance/pyproject.toml"] = read_file(source / "pyproject.toml")
    receipt = _json(
        {
            "schema_version": 1,
            "candidate_only": True,
            "kind": "source-materialization",
            "dependency_sha256": DEPENDENCY_SHA256,
            "members_sha256": {name: pin.sha256(data) for name, data in members.items()},
            "builder_sha256": {
                name: pin.sha256(read_file(Path(__file__).with_name(name)))
                for name in ("__init__.py", "build.py", "files.py")
            },
        }
    )
    write_tree(output, members, receipt)  # Completion receipt last, no overwrite/cleanup.
    result = CandidatePayload(output, pin.sha256(receipt))
    verify_candidate_payload(output, receipt_sha256=result.receipt_sha256, candidate=True)
    return result


def verify_candidate_payload(root: Path, *, receipt_sha256: str, candidate: bool = False) -> Path:
    """Require an externally retained receipt digest; verify without any import.

    Do this before use and keep the payload under a trusted cooperative owner.
    Verification does not lock files against later edits or authorize startup.
    Use PYTHONDONTWRITEBYTECODE=1; unexpected files, including bytecode, fail.
    """
    if candidate is not True:
        raise ValueError("Candidate payload verification requires boolean opt-in.")
    members = read_tree(root)
    receipt = members.pop("candidate-payload.json")
    if pin.sha256(receipt) != receipt_sha256:
        raise ValueError("Candidate payload receipt digest mismatch.")
    document = json.loads(receipt)
    if (
        set(document)
        != {
            "schema_version",
            "candidate_only",
            "kind",
            "dependency_sha256",
            "members_sha256",
            "builder_sha256",
        }
        or type(document["schema_version"]) is not int
        or document["schema_version"] != 1
        or document["candidate_only"] is not True
        or document["kind"] != "source-materialization"
        or document["dependency_sha256"] != DEPENDENCY_SHA256
        or document["members_sha256"] != {n: pin.sha256(b) for n, b in members.items()}
    ):
        raise ValueError("Candidate payload inventory mismatch.")
    dependency = {
        name[7:]: data
        for name, data in members.items()
        if name.startswith(("python/dbus_next/", f"python/{pin.NEW_INFO}/"))
    }
    _check_dependency(dependency, members[GUARD])
    return root / "python"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True, action="store_true")
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--wheel", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        result = materialize_candidate(
            args.source, args.wheel, args.output, candidate=args.candidate
        )
    except (OSError, ValueError, KeyError):
        parser.error("Candidate payload construction failed; inputs/output retained, no install.")
    print(json.dumps({"root": str(result.root), "receipt_sha256": result.receipt_sha256}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
