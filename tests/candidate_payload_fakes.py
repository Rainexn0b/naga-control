"""Synthetic 31-member dependency; packaging tests never import archive code."""

import json
from pathlib import Path

import pytest

from buildpython.candidate_dbus_next import pin
from buildpython.candidate_dbus_next.wheel import record_bytes, write_wheel
from buildpython.candidate_payload import build


class PayloadInput:
    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.source = tmp_path / "checkout"
        self.package = self.source / "src/naga_control"
        self.dependency = {
            "dbus_next/__init__.py": b"raise AssertionError('payload must not execute')\n",
            f"{pin.NEW_INFO}/METADATA": b"Version: 0.2.3+naga.candidate.1\n",
            f"{pin.NEW_INFO}/LICENSE": b"MIT synthetic test-only license\n",
            f"{pin.NEW_INFO}/naga-candidate.json": b'{"candidate_only": true}\n',
            **{f"dbus_next/fake_{i}.py": b"# test-only\n" for i in range(26)},
        }
        self.dependency[f"{pin.NEW_INFO}/RECORD"] = record_bytes(
            self.dependency, f"{pin.NEW_INFO}/RECORD"
        )
        assert len(self.dependency) == 31
        self.wheel = tmp_path / pin.FILENAME
        wheel = write_wheel(self.dependency)
        self.wheel.write_bytes(wheel)
        monkeypatch.setattr(build, "DEPENDENCY_SHA256", pin.sha256(wheel))
        monkeypatch.setattr(build, "DEPENDENCY_SIZE", len(wheel))
        guard = {
            "version": pin.CANDIDATE_VERSION,
            "artifact_sha256": pin.sha256(wheel),
            "members_sha256": {n: pin.sha256(b) for n, b in self.dependency.items()},
        }
        for name in build.REQUIRED:
            path = self.package / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(
                json.dumps(guard).encode()
                if name.endswith(".json")
                else b"raise AssertionError('source must not execute')\n"
            )
        (self.source / "LICENSE").write_bytes(b"GPL-2.0-only synthetic license\n")
        (self.source / "pyproject.toml").write_bytes(b"# unchanged synthetic defaults\n")

    def build(self, output: Path) -> build.CandidatePayload:
        return build.materialize_candidate(self.source, self.wheel, output, candidate=True)
