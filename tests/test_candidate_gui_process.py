"""Concrete process composition with fake native factory and signal registrar."""

import signal
from typing import cast

import pytest
from candidate_gui_process_fakes import Signals
from candidate_gui_process_fakes import no_gui_process_loop_errors as no_gui_process_loop_errors
from candidate_process_fakes import NativeGui
from candidate_startup_fakes import ADDRESS
from candidate_startup_fakes import candidate_process as candidate_process
from PySide6.QtWidgets import QApplication
from test_candidate_gui_embedding import until
from test_candidate_window import qapp as qapp

from naga_control.gui import candidate_process as module
from naga_control.gui.candidate_process import CandidateGuiProcess
from naga_control.gui.candidate_worker import CandidateGuiPendingError
from naga_control.ipc.candidate_preflight import CandidateStartupCleanupError, CandidateStartupError


def make(monkeypatch: pytest.MonkeyPatch) -> tuple[CandidateGuiProcess, NativeGui, Signals]:
    native, signals = NativeGui(), Signals()

    def factory(**_kwargs: object) -> NativeGui:
        return native

    def registrar(**_kwargs: object) -> Signals:
        return signals

    monkeypatch.setattr(module, "CandidateNativeBuses", factory)
    monkeypatch.setattr(module, "CandidateNativeSignals", registrar)
    return (
        CandidateGuiProcess(address=ADDRESS, dispatch_signal=lambda _cb: None, candidate=True),
        native,
        signals,
    )


@pytest.mark.parametrize("candidate", [False, 1, "true", None])
def test_gui_process_requires_exact_opt_in(candidate: object) -> None:
    with pytest.raises(CandidateStartupError):
        CandidateGuiProcess(
            address=ADDRESS, dispatch_signal=lambda _cb: None, candidate=cast(bool, candidate)
        )


def test_gui_process_joins_native_factory_after_bus_before_thread_and_signals(
    qapp: QApplication, candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, native, signals = make(monkeypatch)
    assert not native.buses and not signals.claims
    window = owner.start()
    window.show()
    finished: list[bool] = []
    owner.finished.connect(finished.append)
    try:
        assert not native.buses
        window.connect_button.click()
        until(qapp, lambda: owner.model.state.view is not None)
        native.lifetime.block_close = True
        signals.emit()
        assert native.lifetime.close_entered.wait(3)
        assert native.order == [1] and signals.releases == [] and not finished
        assert native.lifetime.thread is not None and native.lifetime.thread.is_alive()
        with pytest.raises(CandidateGuiPendingError):
            owner.close(timeout=0.01)
        native.lifetime.close_release.set()
        until(qapp, lambda: finished == [True])
        assert not native.lifetime.thread.is_alive()
        assert signals.releases == [signal.SIGTERM, signal.SIGINT]
        assert [name for name, _args in native.calls.calls] == ["GetSnapshot"]
    finally:
        native.lifetime.close_release.set()
        owner.close()


def test_native_factory_failure_keeps_gui_worker_and_window_in_quarantine(
    qapp: QApplication, candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, native, _signals = make(monkeypatch)
    window = owner.start()
    window.show()
    native.lifetime.error = OSError("NAGATEST /private physical cleanup uncertainty")
    finished: list[bool] = []
    owner.finished.connect(finished.append)
    try:
        with pytest.raises(CandidateStartupCleanupError) as first:
            owner.close()
        with pytest.raises(CandidateStartupCleanupError) as second:
            owner.close()
        assert first.value is second.value and finished == [False]
        assert window.isVisible() and not window.isEnabled() and native.lifetime.closes == 1
        assert native.lifetime.thread is not None and native.lifetime.thread.is_alive()
    finally:
        native.lifetime.dispose_fake_quarantine()  # Only empty test-owned loop, never production.
        window.hide()


def test_window_startup_failure_also_joins_native_factory(
    qapp: QApplication, candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from naga_control.gui import candidate_embedding

    owner, native, signals = make(monkeypatch)

    def broken(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("synthetic window constructor failure")

    monkeypatch.setattr(candidate_embedding, "_EmbeddedWindow", broken)
    with pytest.raises(CandidateStartupError):
        owner.start()
    assert native.lifetime.closes == 1 and native.order == [0]
    assert native.lifetime.thread is not None and not native.lifetime.thread.is_alive()
    assert signals.releases == [signal.SIGTERM, signal.SIGINT]
