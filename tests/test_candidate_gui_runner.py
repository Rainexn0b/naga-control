"""Admission tests only; actual Qt runner/signal lifetimes run in owned children."""

from typing import cast

import pytest
from candidate_startup_fakes import ADDRESS
from candidate_startup_fakes import candidate_process as candidate_process
from PySide6.QtWidgets import QApplication
from test_candidate_window import qapp as qapp

from naga_control.gui.candidate_runner import CandidateGuiRunner
from naga_control.ipc.candidate_preflight import CandidateStartupError


@pytest.mark.parametrize("candidate", [False, 1, "true", None])
def test_gui_runner_requires_exact_opt_in(candidate: object) -> None:
    with pytest.raises(CandidateStartupError):
        CandidateGuiRunner(address=ADDRESS, candidate=cast(bool, candidate))


def test_runner_cannot_take_over_an_existing_qapplication(
    qapp: QApplication, candidate_process: None
) -> None:
    runner = CandidateGuiRunner(address=ADDRESS, candidate=True)
    previous = qapp.quitOnLastWindowClosed()
    with pytest.raises(CandidateStartupError):
        runner.run()
    assert QApplication.instance() is qapp and qapp.quitOnLastWindowClosed() is previous
    assert not runner.closed and not runner.quarantined
