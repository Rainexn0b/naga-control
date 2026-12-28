"""Source-only flags and real offscreen/signal lifetime; never launches normal entry points."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from candidate_startup_fakes import ADDRESS
from candidate_startup_fakes import candidate_process as candidate_process

from naga_control.domain.dock_pairing import PairingTarget
from naga_control.gui.pairing_runner import PairingGuiRunner, main
from naga_control.ipc.candidate_preflight import CandidateStartupError


@pytest.mark.parametrize(
    "missing", ["--candidate", "--pairing", "--address", "--producer-owner", "--dock-serial"]
)
def test_cli_requires_all_explicit_arguments_before_constructing_qt(missing: str) -> None:
    arguments = {
        "--candidate": [],
        "--pairing": [],
        "--address": [ADDRESS],
        "--producer-owner": [":1.7"],
        "--dock-serial": ["DOCKTEST"],
    }
    with pytest.raises(SystemExit) as raised:
        main(
            [
                item
                for flag, values in arguments.items()
                if flag != missing
                for item in [flag, *values]
            ]
        )
    assert raised.value.code == 2


@pytest.mark.parametrize(
    "flags",
    [("--cand", "--pairing"), ("--candidate", "--pair"), ("--candidate", "--pairing", "PRIVATE")],
)
def test_cli_rejects_partial_optins_and_redacts_bad_arguments(
    flags: tuple[str, ...], capsys: pytest.CaptureFixture[str], candidate_process: None
) -> None:
    with pytest.raises(SystemExit) as raised:
        main(
            [
                *flags,
                "--address",
                "unix:path=/wrong",
                "--producer-owner",
                ":1.7",
                "--dock-serial",
                "PRIVATEDOCK",
            ]
        )
    assert raised.value.code == 2
    assert "PRIVATE" not in capsys.readouterr().err


@pytest.mark.parametrize("candidate,pairing", [(False, True), (True, False), (1, True), (True, 1)])
def test_boolean_optins_cannot_be_coerced(candidate: bool, pairing: bool) -> None:
    with pytest.raises(CandidateStartupError):
        PairingGuiRunner(
            address=ADDRESS,
            target=PairingTarget(":1.7", "DOCKTEST"),
            candidate=candidate,
            pairing=pairing,
        )


def test_wrong_explicit_session_fails_before_qt_or_signals(candidate_process: None) -> None:
    runner = PairingGuiRunner(
        address="unix:path=/wrong",
        target=PairingTarget(":1.7", "DOCKTEST"),
        candidate=True,
        pairing=True,
    )
    with pytest.raises(CandidateStartupError):
        runner.run()
    assert runner.app is None and runner.owner is None and runner.signals is None


@pytest.mark.parametrize("scenario", ["runner", "gui-cleanup", "gui-initialize"])
def test_actual_offscreen_runner_and_quarantine_lifetimes(scenario: str) -> None:
    if os.getuid() == 0:
        pytest.skip("native signals deliberately reject root")
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            sys.executable,
            str(root / "tests/pairing_runner_probe.py"),
            *([] if scenario == "runner" else [scenario]),
        ],
        env={
            **os.environ,
            "PYTHONPATH": str(root / "src"),
            "QT_QPA_PLATFORM": "offscreen",
            "PYTHONDONTWRITEBYTECODE": "1",
        },
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
