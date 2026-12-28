"""Real nonblocking loop and Qt delivery, all producer/input/hardware boundaries fake."""

import threading

import pytest
from candidate_startup_fakes import candidate_process as candidate_process
from pairing_gui_fakes import Runtime, embedding
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from test_candidate_gui_embedding import until
from test_candidate_window import qapp as qapp

from naga_control.domain.dock_pairing import PairingState
from naga_control.gui.pairing_embedding import PairingGuiEmbedding
from naga_control.ipc.candidate_preflight import CandidateStartupError


def connected(qapp: QApplication, owner: PairingGuiEmbedding) -> None:
    owner.start().show()
    until(qapp, owner.window.connect_button.isEnabled)
    owner.window.connect_button.click()
    until(qapp, owner.window.refresh_button.isEnabled)


def scanned(qapp: QApplication, owner: PairingGuiEmbedding) -> None:
    connected(qapp, owner)
    window = owner.window
    window.refresh_button.click()
    until(
        qapp, lambda: window.status.text().startswith("idle") and window.refresh_button.isEnabled()
    )
    assert not window.scan_button.isEnabled()
    window.interruption.setChecked(True)
    window.scan_button.click()
    until(qapp, lambda: window.candidates.count() == 1 and window.candidates.isEnabled())
    until(qapp, window.refresh_button.isEnabled)


def close(qapp: QApplication, owner: PairingGuiEmbedding) -> None:
    owner.request_close()
    until(qapp, lambda: owner.closed)


def test_show_connect_and_readiness_do_not_scan_select_or_pair(
    qapp: QApplication, candidate_process: None
) -> None:
    owner, made = embedding()
    assert not made
    owner.start().show()
    until(qapp, owner.window.connect_button.isEnabled)
    assert made[0].port.calls == []
    owner.window.connect_button.click()
    until(qapp, owner.window.refresh_button.isEnabled)
    assert made[0].port.calls == [("connect", False)]
    close(qapp, owner)
    assert made[0].port.calls == [("connect", False)]


def test_pairing_requires_owned_scan_explicit_selection_and_both_acknowledgements(
    qapp: QApplication,
    candidate_process: None,
) -> None:
    owner, made = embedding()
    try:
        scanned(qapp, owner)
        window = owner.window
        assert window.candidates.currentIndex() == -1
        assert not window.pair_button.isEnabled() and not window.isolation.isChecked()
        window.isolation.setChecked(True)
        assert not window.pair_button.isEnabled()
        window.candidates.setCurrentIndex(0)
        assert window.pair_button.isEnabled()
        window.pair_button.click()
        window.pair_button.click()  # No double dispatch before worker publication.
        until(qapp, lambda: window.status.text().startswith("verified"))
        assert [name for name, _ in made[0].port.calls] == ["connect", "refresh", "scan", "pair"]
        assert all(thread != threading.get_ident() for thread in made[0].port.threads)
        assert "NAGATEST" not in window.message.text() + window.status.text()
    finally:
        close(qapp, owner)


def test_pending_pair_cancel_keeps_qt_responsive_and_late_verified_is_not_success(
    qapp: QApplication,
    candidate_process: None,
) -> None:
    owner, made = embedding()
    try:
        scanned(qapp, owner)
        port, window = made[0].port, owner.window
        port.hold = "pair"
        port.gate.clear()
        window.candidates.setCurrentIndex(0)
        window.isolation.setChecked(True)
        window.pair_button.click()
        until(qapp, port.inside.is_set)
        ticks: list[bool] = []
        QTimer.singleShot(0, lambda: ticks.append(True))
        until(qapp, lambda: bool(ticks))
        window.cancel_button.click()
        until(
            qapp,
            lambda: (
                owner.model.view.state is not None and owner.model.view.state.phase == "uncertain"
            ),
        )
        assert not window.pair_button.isEnabled()
        port.gate.set()
        until(qapp, lambda: not owner.model.view.working and not owner.model.view.cancelling)
        assert owner.model.view.state is not None and owner.model.view.state.serial == ""
        assert not owner.model.view.pair_ready
        assert not window.pair_button.isEnabled()
    finally:
        if made:
            made[0].port.gate.set()
        close(qapp, owner)


@pytest.mark.parametrize("candidates", [(), (0xAB,), (0xE8, 0xE8), (0xAB, 0xE8)])
def test_ineligible_scan_never_invites_selection_or_isolation_confirmation(
    qapp: QApplication, candidate_process: None, candidates: tuple[int, ...]
) -> None:
    owner, made = embedding()
    try:
        connected(qapp, owner)
        window = owner.window
        made[0].port.candidates = candidates
        window.refresh_button.click()
        until(qapp, lambda: window.status.text().startswith("idle"))
        window.interruption.setChecked(True)
        until(qapp, window.scan_button.isEnabled)
        window.scan_button.click()
        until(qapp, lambda: window.status.text().startswith("results"))
        until(qapp, window.refresh_button.isEnabled)
        assert not window.candidates.isEnabled() and window.candidates.currentIndex() == -1
        assert not window.isolation.isEnabled() and not window.pair_button.isEnabled()
        assert "Pairing blocked" in window.message.text()
        assert [name for name, _ in made[0].port.calls] == ["connect", "refresh", "scan"]
    finally:
        close(qapp, owner)


def test_close_retains_visible_disabled_window_until_entered_work_and_cleanup_join(
    qapp: QApplication,
    candidate_process: None,
) -> None:
    owner, made = embedding()
    connected(qapp, owner)
    port = made[0].port
    port.hold = "refresh"
    port.gate.clear()
    made[0].cleanup.clear()
    owner.window.refresh_button.click()
    until(qapp, port.inside.is_set)
    before = list(port.calls)
    owner.window.close()
    assert owner.window.isVisible() and not owner.window.isEnabled() and not owner.closed
    port.gate.set()
    until(qapp, made[0].cleaning.is_set)
    assert owner.window.isVisible() and not owner.closed
    made[0].cleanup.set()
    until(qapp, lambda: owner.closed)
    assert not owner.window.isVisible() and port.closes == 1
    assert port.calls == [*before, ("refresh", False)]


@pytest.mark.parametrize("phase", ["results", "verified"])
def test_foreign_initial_state_never_becomes_selected_or_pair_ready(
    qapp: QApplication,
    candidate_process: None,
    phase: str,
) -> None:
    def configure(runtime: Runtime) -> None:
        runtime.port.state = PairingState(
            17,
            2,
            phase,
            candidates=(0xE8,) if phase == "results" else (),
            identity_generation=31 if phase == "verified" else 0,
            serial="NAGATEST" if phase == "verified" else "",
        )

    owner, made = embedding(configure)
    try:
        connected(qapp, owner)
        assert owner.window.candidates.count() == 0 and not owner.window.pair_button.isEnabled()
        assert made[0].port.calls == [("connect", False)]
    finally:
        close(qapp, owner)


def test_owner_loss_fences_stale_displayed_selection(
    qapp: QApplication, candidate_process: None
) -> None:
    owner, made = embedding()
    try:
        scanned(qapp, owner)
        token = owner.model.view.token
        window = owner.window
        window.candidates.setCurrentIndex(0)
        window.isolation.setChecked(True)

        async def invalidate() -> None:
            made[0].controller.invalidate()

        owner.worker.submit(invalidate).result(3)

        # Simulate queued GUI intent with the stale displayed snapshot.
        async def stale() -> None:
            await made[0].controller.request(token, "pair", acknowledged=True, selected=True)

        failed = owner.worker.submit(stale)
        with pytest.raises(CandidateStartupError):
            failed.result(3)
        until(qapp, lambda: window.candidates.count() == 0)
        assert [name for name, _ in made[0].port.calls] == ["connect", "refresh", "scan"]
    finally:
        close(qapp, owner)
