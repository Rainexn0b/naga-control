"""Actual offscreen panel/worker ownership; no process activation or native bus."""

import signal
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import cast

import pytest
from candidate_gui_process_fakes import GuiFactory, Signals
from candidate_gui_process_fakes import no_gui_process_loop_errors as no_gui_process_loop_errors
from candidate_lifecycle_fakes import owner_change
from candidate_startup_fakes import ADDRESS
from candidate_startup_fakes import candidate_process as candidate_process
from PySide6.QtWidgets import QApplication
from test_candidate_window import qapp as qapp

from naga_control.domain.candidate_routes import CandidateRouteSnapshot
from naga_control.domain.dock_settings import DOCK_POLL_RATES, DockPollingSnapshot, DockPollingState
from naga_control.gui import candidate_embedding as embedding_module
from naga_control.gui.candidate_embedding import CandidateGuiEmbedding
from naga_control.gui.candidate_worker import CandidateGuiPendingError
from naga_control.ipc import candidate_preflight
from naga_control.ipc.candidate_preflight import CandidateStartupCleanupError, CandidateStartupError


def until(qapp: QApplication, predicate: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 3
    while not predicate() and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.002)
    qapp.processEvents()
    assert predicate()


def make() -> tuple[CandidateGuiEmbedding, GuiFactory, Signals]:
    factory, signals = GuiFactory(), Signals()
    owner = CandidateGuiEmbedding(
        address=ADDRESS, connect=factory.connect, claim_signal=signals.claim, candidate=True
    )
    return owner, factory, signals


def test_construction_start_show_and_drafts_do_not_connect_or_start_service(
    qapp: QApplication, candidate_process: None
) -> None:
    owner, factory, signals = make()
    assert not factory.buses and not signals.claims and owner.window is None
    window = owner.start()
    try:
        window.show()
        qapp.processEvents()
        window.rate_box.setCurrentIndex(window.rate_box.findData(8000))
        assert not factory.buses and window.route_box.currentIndex() == -1
        assert not window.apply_button.isEnabled()
    finally:
        owner.close()
        qapp.processEvents()
    assert signals.releases == [signal.SIGTERM, signal.SIGINT] and not window.isVisible()


def test_explicit_connect_uses_worker_and_signal_close_joins_before_window_disappears(
    qapp: QApplication, candidate_process: None
) -> None:
    owner, factory, signals = make()
    window = owner.start()
    finished: list[bool] = []
    owner.finished.connect(finished.append)
    window.show()
    try:
        window.connect_button.click()
        assert factory.calls.called.wait(3)
        assert window.status_label.text() == "unknown"  # No queued main-thread delivery yet.
        until(qapp, lambda: owner.model.state.view is not None)
        assert window.status_label.text() == "unselected / absent"
        assert all(thread != threading.get_ident() for thread in factory.calls.threads)
        signals.emit()
        assert window.observed_label.text() == "unknown" and not window.isEnabled()
        until(qapp, lambda: finished == [True])
        assert not window.isVisible()
        assert [name for name, _ in factory.calls.calls] == ["GetSnapshot"]
        assert factory.buses[0].disconnects == 1 and factory.buses[0].cancelled_waiters == 0
    finally:
        owner.close()
        qapp.processEvents()


def test_close_timeout_keeps_ui_owner_and_signals_until_blocked_request_drains(
    qapp: QApplication, candidate_process: None
) -> None:
    owner, factory, signals = make()
    factory.calls.block_snapshot = True
    window = owner.start()
    finished: list[bool] = []
    owner.finished.connect(finished.append)
    window.show()
    try:
        window.connect_button.click()
        assert factory.calls.called.wait(3)
        with pytest.raises(CandidateGuiPendingError):
            owner.close(timeout=0.01)
        assert window.isVisible() and not window.isEnabled()
        assert not finished and signals.releases == []
        factory.calls.release_thread.set()
        until(qapp, lambda: finished == [True])
        assert not window.isVisible() and factory.buses[0].cancelled_waiters == 0
    finally:
        factory.calls.release_thread.set()
        owner.close()
        qapp.processEvents()


@pytest.mark.parametrize("root", [False, True])
def test_preflight_rejects_before_signals_worker_or_window(
    qapp: QApplication, candidate_process: None, monkeypatch: pytest.MonkeyPatch, root: bool
) -> None:
    del qapp
    owner, factory, signals = make()
    if root:
        monkeypatch.setattr(candidate_preflight.os, "getresuid", lambda: (0, 0, 0))
    else:
        monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/other")
    with pytest.raises(CandidateStartupError):
        owner.start()
    assert signals.claims == [] and factory.buses == [] and owner.window is None


def test_signal_during_registration_retires_startup_before_worker_or_window(
    qapp: QApplication, candidate_process: None
) -> None:
    del qapp
    owner, factory, signals = make()
    signals.on_claim = lambda callback: callback()
    with pytest.raises(CandidateStartupError):
        owner.start()
    assert owner.window is None and factory.buses == []
    assert signals.releases == [signal.SIGTERM, signal.SIGINT]


def test_signal_cleanup_failure_is_cached_and_never_closes_the_window_as_clean(
    qapp: QApplication, candidate_process: None
) -> None:
    owner, _factory, signals = make()
    signals.fail_release = signal.SIGTERM
    window = owner.start()
    window.show()
    finished: list[bool] = []
    owner.finished.connect(finished.append)
    with pytest.raises(CandidateStartupCleanupError) as first:
        owner.close()
    with pytest.raises(CandidateStartupCleanupError) as second:
        owner.close()
    assert first.value is second.value and finished == [False]
    assert window.isVisible() and not window.isEnabled()
    assert signals.releases == [signal.SIGTERM, signal.SIGINT]
    window.hide()  # Test-owned, already-drained window; production failure is not a clean ACK.
    qapp.processEvents()


def test_ordinary_disconnect_and_window_close_share_reserved_cleanup_slot(
    qapp: QApplication, candidate_process: None
) -> None:
    owner, factory, _signals = make()
    factory.calls.block_snapshot = True
    window = owner.start()
    window.show()
    finished: list[bool] = []
    owner.finished.connect(finished.append)
    try:
        window.connect_button.click()
        assert factory.calls.called.wait(3)
        until(qapp, window.disconnect_button.isEnabled)
        window.disconnect_button.click()
        window.close()  # Even with two public reservations, final cleanup is admitted.
        assert window.isVisible() and not window.isEnabled()
        factory.calls.release_thread.set()
        until(qapp, lambda: finished == [True])
        assert factory.buses[0].disconnects == 1
    finally:
        factory.calls.release_thread.set()
        owner.close()
        qapp.processEvents()


def test_owner_loss_clears_view_without_automatic_connection_replacement(
    qapp: QApplication, candidate_process: None
) -> None:
    owner, factory, _signals = make()
    window = owner.start()
    try:
        window.connect_button.click()
        until(qapp, lambda: owner.model.state.view is not None)
        loop = factory.loop
        assert loop is not None
        loop.call_soon_threadsafe(
            factory.buses[0].emit, owner_change("org.nagacontrol.Service1", ":1.9", "")
        )
        until(qapp, lambda: not owner.model.state.connected and factory.buses[0].disconnects == 1)
        assert owner.model.state.view is None and len(factory.buses) == 1
        until(qapp, window.connect_button.isEnabled)
        window.connect_button.click()
        until(qapp, lambda: owner.model.state.view is not None)
        assert len(factory.buses) == 2
    finally:
        owner.close()
        qapp.processEvents()


def test_closing_window_clears_preexisting_confirmed_authority_before_join(
    qapp: QApplication, candidate_process: None
) -> None:
    owner, factory, _signals = make()
    factory.calls.snapshot = CandidateRouteSnapshot(
        "available",
        1,
        "dock_settings",
        dock=DockPollingSnapshot(
            "available",
            1,
            42,
            DOCK_POLL_RATES,
            DockPollingState(8000, 1, 8000, "confirmed", False, True),
        ),
    )
    window = owner.start()
    window.show()
    try:
        window.connect_button.click()
        until(qapp, lambda: owner.model.state.view is not None)
        assert window.observed_label.text() == "8000 Hz (confirmed)"
        window.close()
        assert window.observed_label.text() == window.requested_label.text() == "unknown"
        assert window.persisted_label.text() == "unknown" and not window.isEnabled()
    finally:
        owner.close()
        qapp.processEvents()


def test_signal_acquisition_failure_precedes_worker_creation(
    qapp: QApplication, candidate_process: None
) -> None:
    del qapp
    owner, factory, signals = make()
    signals.fail_claim = signal.SIGTERM
    before = {thread.ident for thread in threading.enumerate()}
    with pytest.raises(CandidateStartupError):
        owner.start()
    assert not signals.callbacks and signals.releases == [signal.SIGINT]
    assert owner.window is None and not factory.buses
    assert {thread.ident for thread in threading.enumerate()} == before


def test_window_construction_failure_joins_initialized_worker(
    qapp: QApplication, candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    del qapp
    owner, factory, signals = make()
    before = {thread.ident for thread in threading.enumerate()}

    def broken(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("NAGATEST /private widget construction")

    monkeypatch.setattr(embedding_module, "_EmbeddedWindow", broken)
    with pytest.raises(CandidateStartupError):
        owner.start()
    assert owner.window is None and not factory.buses
    assert signals.releases == [signal.SIGTERM, signal.SIGINT]
    assert {thread.ident for thread in threading.enumerate()} == before


def test_foreign_thread_cannot_close_or_mutate_gui_owner(
    qapp: QApplication, candidate_process: None
) -> None:
    owner, factory, _signals = make()
    owner.start()
    try:
        with ThreadPoolExecutor(max_workers=1) as executor, pytest.raises(CandidateStartupError):
            executor.submit(owner.request_close).result(timeout=3)
        assert not factory.buses
    finally:
        owner.close()
        qapp.processEvents()


@pytest.mark.parametrize("candidate", [False, 1, "true", None])
def test_embedding_requires_exact_boolean_opt_in(candidate: object) -> None:
    factory, signals = GuiFactory(), Signals()
    with pytest.raises(CandidateStartupError):
        CandidateGuiEmbedding(
            address=ADDRESS,
            connect=factory.connect,
            claim_signal=signals.claim,
            candidate=cast(bool, candidate),
        )
