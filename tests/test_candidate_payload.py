"""Exact dependency/source/guard materialization, no installs or payload imports."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import cast

import pytest
from candidate_payload_fakes import PayloadInput

from buildpython.candidate_dbus_next import pin
from buildpython.candidate_dbus_next.wheel import record_bytes, write_wheel
from buildpython.candidate_payload import build, files


@pytest.fixture
def inputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> PayloadInput:
    return PayloadInput(tmp_path, monkeypatch)


@pytest.mark.parametrize("candidate", [False, 1, "true", None])
def test_payload_requires_exact_opt_in(tmp_path: Path, candidate: object) -> None:
    with pytest.raises(ValueError):
        build.materialize_candidate(
            tmp_path, tmp_path, tmp_path / "new", candidate=cast(bool, candidate)
        )
    assert not (tmp_path / "new").exists()


def test_materialized_payload_is_deterministic_and_preserves_every_dependency_byte(
    inputs: PayloadInput, tmp_path: Path
) -> None:
    a, b = inputs.build(tmp_path / "a"), inputs.build(tmp_path / "b")
    assert a.receipt_sha256 == b.receipt_sha256
    assert files.read_tree(a.root) == files.read_tree(b.root)
    python = build.verify_candidate_payload(a.root, receipt_sha256=a.receipt_sha256, candidate=True)
    for name, value in inputs.dependency.items():
        assert (python / name).read_bytes() == value
    assert (a.root / build.GUARD).read_bytes() == (
        inputs.package / "ipc/candidate_dbus_next.json"
    ).read_bytes()
    assert (a.root / "licenses/Naga-Control-LICENSE").exists()
    assert (a.root / "provenance/pyproject.toml").read_bytes() == (
        inputs.source / "pyproject.toml"
    ).read_bytes()
    assert not list(a.root.rglob("*.pyc"))
    assert not list(a.root.glob("bin*"))  # No new launchers/installed scripts.


@pytest.mark.parametrize("kind", ["directory", "file", "symlink"])
def test_existing_output_is_never_reused_or_modified(
    inputs: PayloadInput, tmp_path: Path, kind: str
) -> None:
    output = tmp_path / "existing"
    target = tmp_path / "target"
    target.mkdir()
    if kind == "directory":
        output.mkdir()
        (output / "keep").write_bytes(b"unrelated user work")
    elif kind == "file":
        output.write_bytes(b"unrelated user work")
    else:
        output.symlink_to(target, target_is_directory=True)
    with pytest.raises(OSError):
        inputs.build(output)
    assert not list(target.iterdir())
    if kind == "directory":
        assert (output / "keep").read_bytes() == b"unrelated user work"
    elif kind == "file":
        assert output.read_bytes() == b"unrelated user work"
    else:
        assert output.is_symlink()


@pytest.mark.parametrize(
    "change",
    ["wheel-byte", "wheel-name", "guard", "source-missing", "source-symlink", "source-data"],
)
def test_invalid_inputs_fail_before_claiming_output(
    inputs: PayloadInput, tmp_path: Path, change: str
) -> None:
    if change == "wheel-byte":
        changed = dict(inputs.dependency)
        changed["dbus_next/__init__.py"] = changed["dbus_next/__init__.py"].replace(
            b"execute", b"mutated"
        )
        changed[f"{pin.NEW_INFO}/RECORD"] = record_bytes(changed, f"{pin.NEW_INFO}/RECORD")
        payload = write_wheel(changed)
        assert len(payload) == inputs.wheel.stat().st_size
        inputs.wheel.write_bytes(payload)
        guard_path = inputs.package / "ipc/candidate_dbus_next.json"
        guard = json.loads(guard_path.read_bytes())
        guard["members_sha256"] = {n: pin.sha256(b) for n, b in changed.items()}
        guard_path.write_text(
            json.dumps(guard)
        )  # Forge members too; pinned artifact must reject it.
    elif change == "wheel-name":
        other = tmp_path / "unreviewed.whl"
        other.write_bytes(inputs.wheel.read_bytes())
        inputs.wheel = other
    elif change == "guard":
        (inputs.package / "ipc/candidate_dbus_next.json").write_bytes(b"{}")
    elif change == "source-missing":
        (inputs.package / "application/candidate_process.py").unlink()
    elif change == "source-symlink":
        (inputs.package / "redirect").symlink_to(tmp_path, target_is_directory=True)
    else:
        (inputs.package / "unreviewed.txt").write_bytes(b"unexpected payload")
    with pytest.raises((OSError, ValueError)):
        inputs.build(tmp_path / "new")
    assert not (tmp_path / "new").exists()


def test_regular_file_read_has_reviewed_two_mib_bound(tmp_path: Path) -> None:
    path = tmp_path / "oversized"
    with path.open("wb") as target:
        target.truncate(2 * 1024 * 1024 + 1)
    with pytest.raises(ValueError):
        files.read_file(path)


@pytest.mark.parametrize(
    "change", ["code", "record", "metadata", "license", "guard", "extra", "receipt", "symlink"]
)
def test_verification_rejects_payload_drift(
    inputs: PayloadInput, tmp_path: Path, change: str
) -> None:
    result = inputs.build(tmp_path / "new")
    paths = {
        "code": "python/naga_control/application/candidate_process.py",
        "record": f"python/{pin.NEW_INFO}/RECORD",
        "metadata": f"python/{pin.NEW_INFO}/METADATA",
        "license": f"python/{pin.NEW_INFO}/LICENSE",
        "guard": build.GUARD,
        "receipt": "candidate-payload.json",
        "extra": "python/unrecorded.py",
        "symlink": "python/redirect",
    }
    path = result.root / paths[change]
    if change == "symlink":
        path.symlink_to(inputs.package, target_is_directory=True)
    else:
        path.write_bytes(b"unreviewed")
    with pytest.raises((ValueError, KeyError)):
        build.verify_candidate_payload(
            result.root, receipt_sha256=result.receipt_sha256, candidate=True
        )


def test_receipt_digest_is_external_not_self_certified(
    inputs: PayloadInput, tmp_path: Path
) -> None:
    result = inputs.build(tmp_path / "new")
    path = result.root / "python/naga_control/__init__.py"
    path.write_bytes(b"# forged source\n")
    receipt = result.root / "candidate-payload.json"
    document = json.loads(receipt.read_bytes())
    document["members_sha256"]["python/naga_control/__init__.py"] = pin.sha256(path.read_bytes())
    receipt.write_text(json.dumps(document))
    with pytest.raises(ValueError, match="receipt digest"):
        build.verify_candidate_payload(
            result.root, receipt_sha256=result.receipt_sha256, candidate=True
        )


def test_partial_write_leaves_no_completion_and_never_cleans_unrelated_output(
    inputs: PayloadInput, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = files.os.fsync
    calls = 0

    def fail(descriptor: int) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("synthetic disk failure")
        original(descriptor)

    monkeypatch.setattr(files.os, "fsync", fail)
    output = tmp_path / "new"
    with pytest.raises(OSError):
        inputs.build(output)
    assert output.is_dir() and any(path.is_file() for path in output.rglob("*"))
    assert not (output / "candidate-payload.json").exists()
    with pytest.raises(FileExistsError):
        inputs.build(output)


def test_two_builders_cannot_share_output(inputs: PayloadInput, tmp_path: Path) -> None:
    output = tmp_path / "new"

    def attempt(_index: int) -> build.CandidatePayload | None:
        try:
            return inputs.build(output)
        except FileExistsError:
            return None

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(attempt, range(2)))
    assert sum(result is not None for result in results) == 1
    result = next(result for result in results if result is not None)
    build.verify_candidate_payload(output, receipt_sha256=result.receipt_sha256, candidate=True)


@pytest.mark.parametrize("kind", ["fifo", "executable", "large", "case-collision"])
def test_source_tree_requires_bounded_regular_unique_files(
    inputs: PayloadInput, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    path = inputs.package / "unsafe.py"
    if kind == "fifo":
        os.mkfifo(path)
    elif kind == "executable":
        path.write_bytes(b"# unexpected executable\n")
        path.chmod(0o700)
    elif kind == "large":
        monkeypatch.setattr(files, "MAX_FILE", 1000)
    else:
        (inputs.package / "INIT.py").write_bytes(b"# one\n")
        (inputs.package / "init.py").write_bytes(b"# two\n")
    with pytest.raises(ValueError):
        inputs.build(tmp_path / "new")
    assert not (tmp_path / "new").exists()
