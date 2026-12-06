from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace as NS
from typing import Any

import pytest
from test_apply_openrazer_local import KERNEL, OLD, SOURCE, TTY, Pilot, apply

VERSION = "v0.6.2"
OTHER_KERNEL = "6.18.60-2-cachyos-lts"


@contextmanager
def hold_fd9(path: Path) -> Generator[None, None, None]:
    fd = os.open(path, os.O_RDWR)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        previous = os.dup(9)
    except OSError:
        previous = -1
    os.dup2(fd, 9)
    try:
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
        if previous < 0:
            os.close(9)
        else:
            os.dup2(previous, 9)
            os.close(previous)


class RepairPilot(Pilot):
    def __init__(
        self,
        root: Path,
        *,
        state: str = "missing",
        module_mode: str = "stale",
        post_missing: bool = False,
    ) -> None:
        super().__init__(root, installed=True)
        self._write_stamps(SOURCE)
        self.dkms_state = state
        self.module_mode = module_mode
        self.post_missing = post_missing
        self.repaired = False
        if state == "missing":
            for path in self._module_paths.values():
                path.unlink()
        receipt = self.workspace / "receipt.json"
        document = json.loads(receipt.read_bytes())
        document["version"] = VERSION
        raw = (json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n").encode()
        receipt.write_bytes(raw)
        (self.workspace / "receipt.sha256").write_text(hashlib.sha256(raw).hexdigest() + "\n")

    def run(self, command: list[str], **options: Any) -> subprocess.CompletedProcess[bytes]:
        if command[:2] == ["/usr/bin/dkms", "status"]:
            if self.repaired:
                row = (
                    f"openrazer-driver/3.12.1.pr2904.fix3, {OTHER_KERNEL}, x86_64: installed\n"
                    if self.post_missing
                    else f"openrazer-driver/3.12.1.pr2904.fix3, {KERNEL}, x86_64: installed\n"
                )
            elif self.dkms_state == "ready":
                row = f"openrazer-driver/3.12.1.pr2904.fix3, {KERNEL}, x86_64: installed\n"
            elif self.dkms_state == "malformed":
                row = f"openrazer-driver/3.12.1.pr2904.fix3, {OTHER_KERNEL}, x86_64: built\n"
            else:
                row = f"openrazer-driver/3.12.1.pr2904.fix3, {OTHER_KERNEL}, x86_64: installed\n"
            return subprocess.CompletedProcess(command, 0, row.encode(), b"")
        if command[0] == "/usr/bin/modinfo":
            name = command[-1]
            if self.module_mode == "not-found":
                return subprocess.CompletedProcess(
                    command, 1, b"", f"modinfo: ERROR: Module {name} not found.\n".encode()
                )
            if self.module_mode == "foreign":
                return subprocess.CompletedProcess(
                    command, 0, f"{self.root}/foreign/{name}.ko\n".encode(), b""
                )
        if command[:4] == ["/usr/bin/sudo", "/usr/bin/pacman", "-U", "--"]:
            result = super().run(command, **options)
            self.repaired = True
            return result
        return super().run(command, **options)

    def install_modules(self) -> None:
        self._write_modules()


def _call_repair(
    pilot: RepairPilot,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    *,
    installed: str = SOURCE,
) -> int:
    monkeypatch.setattr(apply, "__file__", str(pilot.app_path))
    monkeypatch.setattr(apply, "_RUNNER", pilot.run)
    monkeypatch.setattr(apply, "_ARCHIVE_READER", pilot.archive_members)
    monkeypatch.setattr(apply, "_HOST_CONFIGURE", pilot.configure_host)
    test_sys: Any = NS(executable="/usr/bin/python3", modules=sys.modules, stderr=sys.stderr)
    test_sys.stdin, test_sys.stdout = TTY(""), TTY()
    monkeypatch.setattr(apply, "sys", test_sys)
    monkeypatch.setattr(apply, "input", lambda _prompt="": "no\n", raising=False)
    return apply.main(
        [
            command,
            "--version",
            VERSION,
            "--workspace",
            str(pilot.workspace),
            "--state-dir",
            str(pilot.state),
            "--installed-commit",
            installed,
        ]
    )


def _probe_bytes(pilot: RepairPilot) -> dict[str, bytes]:
    return {
        str(path.relative_to(pilot.workspace)): path.read_bytes()
        for path in pilot.workspace.rglob("*")
        if path.is_file()
    }


def test_probe_reports_missing_and_ready_without_mutations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = RepairPilot(tmp_path / "missing")
    staged_build = tmp_path / "saved-build-stage"
    shutil.copytree(missing.workspace / "build-stage", staged_build)
    shutil.rmtree(missing.workspace / "build-stage")
    before = _probe_bytes(missing)
    state_before = sorted(path.name for path in missing.state.iterdir())
    with hold_fd9(missing.lock):
        assert _call_repair(missing, monkeypatch, "probe") == 0
    output = capsys.readouterr()
    assert (output.out, output.err) == ("missing\n", "")
    assert _probe_bytes(missing) == before
    assert sorted(path.name for path in missing.state.iterdir()) == state_before
    assert missing.sudo == []
    shutil.copytree(staged_build, missing.workspace / "build-stage")
    missing.repaired = True
    missing.install_modules()
    with hold_fd9(missing.lock):
        assert _call_repair(missing, monkeypatch, "preflight") == 1
    capsys.readouterr()
    assert not any(call[0] == "/bin/sh" for call in missing.calls)

    ready = RepairPilot(tmp_path / "ready", state="ready")
    shutil.rmtree(ready.workspace / "build-stage")
    with hold_fd9(ready.lock):
        assert _call_repair(ready, monkeypatch, "probe") == 0
    assert capsys.readouterr().out == "ready\n"
    assert ready.sudo == []


def test_probe_rejects_unknown_or_malformed_host_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    pilot = RepairPilot(tmp_path, module_mode="foreign")
    shutil.rmtree(pilot.workspace / "build-stage")
    with hold_fd9(pilot.lock):
        assert _call_repair(pilot, monkeypatch, "probe") == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert output.err.startswith("error:")
    assert pilot.sudo == []

    malformed = RepairPilot(tmp_path / "malformed", state="malformed")
    shutil.rmtree(malformed.workspace / "build-stage")
    with hold_fd9(malformed.lock):
        assert _call_repair(malformed, monkeypatch, "probe") == 1
    assert capsys.readouterr().out == ""

    malformed_preflight = RepairPilot(tmp_path / "malformed-preflight", state="malformed")
    with hold_fd9(malformed_preflight.lock):
        assert _call_repair(malformed_preflight, monkeypatch, "preflight") == 1
    assert not any(call[0] == "/bin/sh" for call in malformed_preflight.calls)
    assert malformed_preflight.sudo == []


def test_conventional_modinfo_not_found_is_known_missing_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pilot = RepairPilot(tmp_path, module_mode="not-found")
    # A failed modinfo result is accepted only for its conventional exact error.
    original = pilot.run

    def no_modules(command: list[str], **options: Any) -> subprocess.CompletedProcess[bytes]:
        if command[0] == "/usr/bin/modinfo":
            name = command[-1]
            return subprocess.CompletedProcess(
                command, 1, b"", f"modinfo: ERROR: Module {name} not found.\n".encode()
            )
        return original(command, **options)

    monkeypatch.setattr(pilot, "run", no_modules)
    shutil.rmtree(pilot.workspace / "build-stage")
    with hold_fd9(pilot.lock):
        assert _call_repair(pilot, monkeypatch, "probe") == 0
    assert capsys.readouterr().out == "missing\n"


def test_missing_state_preflights_and_applies_once_with_strict_postcheck(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pilot = RepairPilot(tmp_path)
    with hold_fd9(pilot.lock):
        assert _call_repair(pilot, monkeypatch, "preflight") == 0
        receipt = json.loads((pilot.workspace / "build-stage/naga-dkms-preflight.json").read_text())
        assert receipt["repair"] is True and receipt["dkms"]["state"] == "missing"
        compile_index = next(
            index for index, call in enumerate(pilot.calls) if call[0] == "/bin/sh"
        )
        assert pilot.calls[compile_index][2:] == [KERNEL, "LLVM=1"]
        assert _call_repair(pilot, monkeypatch, "apply") == 0
    assert len(pilot.sudo) == 1
    assert pilot.sudo[0][:4] == ["/usr/bin/sudo", "/usr/bin/pacman", "-U", "--"]
    assert "--needed" not in pilot.sudo[0]
    record = json.loads(next(pilot.state.glob("openrazer-local-*.json")).read_text())
    assert record["result"] == "verified" and record["old_source"] == SOURCE
    assert record["post"]["dkms"].endswith("installed")


def test_repair_refuses_ready_drift_changed_stamps_and_wrong_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready = RepairPilot(tmp_path / "ready-after-probe", state="ready")
    with hold_fd9(ready.lock):
        assert _call_repair(ready, monkeypatch, "preflight") == 1
    assert not any(call[0] == "/bin/sh" for call in ready.calls)

    drift = RepairPilot(tmp_path / "state-drift")
    with hold_fd9(drift.lock):
        assert _call_repair(drift, monkeypatch, "preflight") == 0
        drift.repaired = True
        drift.install_modules()
        assert _call_repair(drift, monkeypatch, "apply") == 1
    assert drift.sudo == []

    changed = RepairPilot(tmp_path / "stamp-drift")
    with hold_fd9(changed.lock):
        assert _call_repair(changed, monkeypatch, "preflight") == 0
        (changed.stamps / "openrazer-driver-dkms-local/source-commit").write_text(OLD + "\n")
        assert _call_repair(changed, monkeypatch, "apply") == 1
    assert changed.sudo == []

    wrong = RepairPilot(tmp_path / "wrong-target")
    shutil.rmtree(wrong.workspace / "build-stage")
    with hold_fd9(wrong.lock):
        assert _call_repair(wrong, monkeypatch, "probe", installed=OLD) == 1
    assert wrong.sudo == []


def test_postcheck_requires_active_kernel_and_never_enables_after_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pilot = RepairPilot(tmp_path, post_missing=True)
    with hold_fd9(pilot.lock):
        assert _call_repair(pilot, monkeypatch, "preflight") == 0
        assert _call_repair(pilot, monkeypatch, "apply") == 1
    assert len(pilot.sudo) == 1
    assert not any(call[:3] == ["/usr/bin/systemctl", "--user", "enable"] for call in pilot.calls)
