"""Opt-in/no-clobber ownership and exact, reproducible local candidate transforms."""

import json
import os
import stat
import zipfile
from pathlib import Path
from typing import cast

import pytest
from candidate_dependency_fakes import input_wheel, members, recorded, trust_fake

from buildpython.candidate_dbus_next import build, pin
from buildpython.candidate_dbus_next.wheel import read_wheel, write_wheel


@pytest.mark.parametrize("candidate", [False, 1, "true", None])
def test_requires_exact_opt_in_before_input_or_output_access(
    tmp_path: Path, candidate: object
) -> None:
    with pytest.raises(ValueError, match="opt-in"):
        build.build_candidate_wheel(
            tmp_path / "missing", tmp_path / "out", candidate=cast(bool, candidate)
        )
    assert list(tmp_path.iterdir()) == []


def test_cli_has_no_default_input_output_or_opt_in(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as error:
        build.main(
            ["--upstream-wheel", str(tmp_path / "missing"), "--output", str(tmp_path / "out")]
        )
    assert error.value.code == 2 and list(tmp_path.iterdir()) == []


def test_reviewed_production_pins_are_not_fixture_provenance() -> None:
    assert pin.UPSTREAM_SHA256 == "58948f9aff9db08316734c0be2a120f6dc502124d9642f55e90ac82ffb16a18b"
    assert pin.UPSTREAM_SIZE == 57885
    inventory = pin.member_pins()
    assert len(inventory) == 30
    assert (
        inventory[pin.SOURCE] == "879d1abeb090f8693f80819694142bea38ec818880a210f8bccd0ae776b0b7f4"
    )
    assert (
        inventory[f"{pin.OLD_INFO}/LICENSE"]
        == "c454ab6b8e0653a8eab828a8cbaaa368a1bbfba982178bb18b6177e311eae4cc"
    )
    assert pin.sha256((pin.DIRECTORY / "send-reply.patch").read_bytes()) == pin.PATCH_SHA256
    assert (
        pin.BEFORE.replace(b"                self._exit(", b"                return self._exit(")
        == pin.AFTER
    )


def test_reviewed_patch_cannot_drift_silently(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upstream = input_wheel(tmp_path, monkeypatch)
    monkeypatch.setattr(pin, "DIRECTORY", tmp_path)
    (tmp_path / "send-reply.patch").write_bytes(b"unreviewed patch")
    with pytest.raises(ValueError, match="patch provenance"):
        build.build_candidate_wheel(upstream, tmp_path / "out", candidate=True)
    assert not (tmp_path / "out").exists()


def test_candidate_changes_only_fix_and_declared_identity_and_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upstream = input_wheel(tmp_path, monkeypatch)
    before = upstream.read_bytes()
    output = tmp_path / "new"
    artifact = build.build_candidate_wheel(upstream, output, candidate=True)
    result = read_wheel(artifact.read_bytes(), info=pin.NEW_INFO)
    assert artifact.name == pin.FILENAME and upstream.read_bytes() == before
    assert len(result) == len(members()) + 1
    for name, data in members().items():
        renamed = name.replace(pin.OLD_INFO, pin.NEW_INFO)
        if name == pin.SOURCE:
            assert result[renamed] == pin.AFTER
        elif name == "dbus_next/__version__.py":
            assert result[renamed] == f"__version__ = '{pin.CANDIDATE_VERSION}'\n".encode()
        elif name.endswith("/METADATA"):
            assert result[renamed] == data.replace(
                b"Version: 0.2.3\n", f"Version: {pin.CANDIDATE_VERSION}\n".encode()
            )
        elif not name.endswith("/RECORD"):
            assert result[renamed] == data  # Including complete upstream license.
    embedded = json.loads(result[f"{pin.NEW_INFO}/naga-candidate.json"])
    receipt = json.loads((output / "provenance.json").read_text())
    assert all(receipt[key] == value for key, value in embedded.items())
    assert receipt["artifact"] == {
        "filename": artifact.name,
        "size": artifact.stat().st_size,
        "sha256": pin.sha256(artifact.read_bytes()),
    }
    assert receipt["members_sha256"] == {n: pin.sha256(b) for n, b in result.items()}
    assert receipt["upstream"]["sha256"] == pin.sha256(before)
    assert (output / "requirements-candidate.txt").read_text() == (
        f"dbus-next=={pin.CANDIDATE_VERSION} --hash=sha256:{pin.sha256(artifact.read_bytes())}\n"
    )
    assert embedded["candidate_only"] is True
    assert output.stat().st_mode & 0o777 == 0o700
    assert all(path.stat().st_mode & 0o777 == 0o600 for path in output.iterdir())


def test_candidate_is_reproducible_despite_environment_and_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upstream = input_wheel(tmp_path, monkeypatch)
    first = build.build_candidate_wheel(upstream, tmp_path / "first", candidate=True)
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1")
    monkeypatch.setenv("TZ", "Pacific/Auckland")
    monkeypatch.setenv("PYTHONHASHSEED", "42")
    second = build.build_candidate_wheel(upstream, tmp_path / "second", candidate=True)
    assert first.read_bytes() == second.read_bytes()
    for name in ("requirements-candidate.txt", "provenance.json"):
        assert (first.parent / name).read_bytes() == (second.parent / name).read_bytes()
    with zipfile.ZipFile(first) as archive:
        assert archive.namelist() == sorted(archive.namelist())
        for entry in archive.infolist():
            assert entry.date_time == (2020, 1, 1, 0, 0, 0)
            assert entry.compress_type == zipfile.ZIP_STORED
            assert entry.external_attr >> 16 == stat.S_IFREG | 0o644


@pytest.mark.parametrize("kind", ["directory", "file", "symlink", "broken-symlink"])
def test_output_collision_never_reuses_or_modifies_incumbent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    upstream = input_wheel(tmp_path, monkeypatch)
    output = tmp_path / "occupied"
    sentinel = tmp_path / "sentinel"
    sentinel.write_bytes(b"user work")
    if kind == "directory":
        output.mkdir()
        (output / "user-work").write_bytes(b"preserve")
    elif kind == "file":
        output.write_bytes(b"preserve")
    else:
        output.symlink_to(sentinel if kind == "symlink" else tmp_path / "absent")
    with pytest.raises(FileExistsError):
        build.build_candidate_wheel(upstream, output, candidate=True)
    assert sentinel.read_bytes() == b"user work"
    if kind == "directory":
        assert [p.name for p in output.iterdir()] == ["user-work"]
    elif kind == "file":
        assert output.read_bytes() == b"preserve"
    else:
        assert output.is_symlink()


@pytest.mark.parametrize(
    "kind", ["symlink", "directory", "fifo", "wrong-name", "wrong-size", "wrong-hash"]
)
def test_rejects_wrong_input_without_claiming_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    upstream = input_wheel(tmp_path, monkeypatch)
    if kind == "symlink":
        actual = tmp_path / "actual"
        upstream.rename(actual)
        upstream.symlink_to(actual)
    elif kind in {"directory", "fifo"}:
        upstream.unlink()
        if kind == "directory":
            upstream.mkdir()
        else:
            os.mkfifo(upstream)
    elif kind == "wrong-name":
        upstream = upstream.rename(tmp_path / "renamed.whl")
    elif kind == "wrong-size":
        upstream.write_bytes(b"invalid")
    else:
        payload = bytearray(upstream.read_bytes())
        payload[-1] ^= 1
        upstream.write_bytes(payload)
    with pytest.raises((OSError, ValueError)):
        build.build_candidate_wheel(upstream, tmp_path / "out", candidate=True)
    assert not (tmp_path / "out").exists()


def test_rejects_symlink_output_parent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    upstream = input_wheel(tmp_path, monkeypatch)
    parent = tmp_path / "alias"
    parent.symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(OSError):
        build.build_candidate_wheel(upstream, parent / "out", candidate=True)
    assert not (tmp_path / "out").exists()


def test_write_failure_leaves_owned_partial_output_without_completion_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upstream = input_wheel(tmp_path, monkeypatch)
    original = build.os.fsync
    calls: list[int] = []

    def fail_first(descriptor: int) -> None:
        calls.append(descriptor)
        raise OSError("synthetic disk failure")

    monkeypatch.setattr(build.os, "fsync", fail_first)
    with pytest.raises(OSError, match="disk failure"):
        build.build_candidate_wheel(upstream, tmp_path / "out", candidate=True)
    assert calls and (tmp_path / "out").is_dir()
    assert not (tmp_path / "out/provenance.json").exists()
    monkeypatch.setattr(build.os, "fsync", original)
    with pytest.raises(FileExistsError):
        build.build_candidate_wheel(upstream, tmp_path / "out", candidate=True)


@pytest.mark.parametrize(
    "change",
    ["source-absent", "source-twice", "already-patched", "version-absent", "version-twice"],
)
def test_transform_applicability_is_exact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    value = members()
    if change == "source-absent":
        value[pin.SOURCE] = b"other source\n"
    elif change == "source-twice":
        value[pin.SOURCE] *= 2
    elif change == "already-patched":
        value[pin.SOURCE] = pin.AFTER
    else:
        value["dbus_next/__version__.py"] = (
            b"other\n" if change == "version-absent" else value["dbus_next/__version__.py"] * 2
        )
    value = recorded(value)
    payload = write_wheel(value)
    trust_fake(monkeypatch, value, payload)
    upstream = tmp_path / pin.UPSTREAM_FILENAME
    upstream.write_bytes(payload)
    with pytest.raises(ValueError, match="exactly once"):
        build.build_candidate_wheel(upstream, tmp_path / "out", candidate=True)
    assert not (tmp_path / "out").exists()
