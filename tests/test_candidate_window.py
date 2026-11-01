"""Offscreen candidate widgets send explicit epoch-bound intent, never hardware."""

import asyncio
import os
from collections.abc import Iterator
from dataclasses import replace
from typing import cast

import pytest
from candidate_gui_fakes import GuiHarness

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from naga_control.domain.dock_settings import DOCK_POLL_RATES
from naga_control.gui.candidate_model import CandidateModel
from naga_control.gui.candidate_presenter import CandidatePresenter
from naga_control.gui.candidate_window import CandidateWindow
from naga_control.gui.worker import CoroFactory, LoopWorker


@pytest.fixture(scope="module")
def qapp() -> Iterator[QApplication]:
    yield cast(QApplication, QApplication.instance() or QApplication([]))


class Runner:
    def __init__(self) -> None:
        self.tasks: list[asyncio.Task[object]] = []

    def __call__(self, factory: CoroFactory) -> None:
        self.tasks.append(asyncio.get_running_loop().create_task(factory()))

    async def drain(self, qapp: QApplication) -> None:
        await asyncio.gather(*self.tasks)
        self.tasks.clear()
        qapp.processEvents()


async def selected_window(qapp: QApplication, h: GuiHarness, runner: Runner) -> CandidateWindow:
    window = CandidateWindow(h.presenter, h.model, runner)
    window.connect_button.click()
    await runner.drain(qapp)
    window.route_box.setCurrentIndex(window.route_box.findData("dock_settings"))
    window.select_button.click()
    await runner.drain(qapp)
    return window


async def test_construct_show_and_rate_changes_never_connect_select_or_apply(
    qapp: QApplication,
) -> None:
    h, runner = GuiHarness(), Runner()
    window = CandidateWindow(h.presenter, h.model, runner)
    try:
        window.show()
        qapp.processEvents()
        assert h.open_count == 0 and not runner.tasks and h.calls.calls == []
        assert window.rate_box.currentIndex() == -1 and window.route_box.currentIndex() == -1
        assert not window.apply_button.isEnabled() and not window.restore_button.isEnabled()
        window.rate_box.setCurrentIndex(window.rate_box.findData(8000))
        qapp.processEvents()
        assert h.calls.calls == []
    finally:
        window.close()
        await runner.drain(qapp)
        await h.finish()


async def test_clicked_actions_cross_actual_ipc_and_keep_observed_and_requested_distinct(
    qapp: QApplication,
) -> None:
    h, runner = GuiHarness(), Runner()
    await h.start()
    window = await selected_window(qapp, h, runner)
    try:
        assert window.rate_box.currentIndex() == -1 and not window.apply_button.isEnabled()
        assert window.requested_label.text() == "unknown / unqueried"
        window.rate_box.setCurrentIndex(window.rate_box.findData(8000))
        assert window.apply_button.isEnabled()
        assert all(name != "ApplyPollingConfiguration" for name, _ in h.calls.calls)
        window.apply_button.click()
        await runner.drain(qapp)
        assert window.requested_label.text().startswith("8000 Hz")
        assert window.observed_label.text() == "8000 Hz (confirmed)"
        assert window.pending_label.text() == "false" and window.persisted_label.text() == "true"
        assert window.restore_button.isEnabled() and not window.mode_button.isEnabled()
        handle = h.fake.factories.docks[0].port.client.handle
        handle.response.update(observed=(1000,), observation_status="observed", pending=True)
        window.read_button.click()
        await runner.drain(qapp)
        assert window.requested_label.text().startswith("8000 Hz")
        assert (
            window.observed_label.text() == "1000 Hz (observed)"
            and window.pending_label.text() == "true"
        )
        window.export_button.click()
        await runner.drain(qapp)
        assert "requested = 8000" in window.document_box.toPlainText()
        window.restore_button.click()
        await runner.drain(qapp)
        assert window.observed_label.text() == "8000 Hz (confirmed)"
    finally:
        window.close()
        await runner.drain(qapp)
        assert all(name not in {"PrepareShutdown", "Exit"} for name, _ in h.calls.calls)
        assert not h.stopped.is_set()
        await h.finish()


async def test_restricted_rates_disable_choices_without_selecting_a_fallback(
    qapp: QApplication,
) -> None:
    h, runner = GuiHarness(rates=[125, 500, 1000]), Runner()
    await h.start()
    window = await selected_window(qapp, h, runner)
    try:
        assert [window.rate_box.itemData(i) for i in range(window.rate_box.count())] == list(
            DOCK_POLL_RATES
        )
        assert window.rate_box.currentIndex() == -1
        window.rate_box.setCurrentIndex(window.rate_box.findData(8000))
        assert not window.apply_button.isEnabled() and not window.restore_button.isEnabled()
        assert window.rate_box.currentData() == 8000
        window.refresh_button.click()
        await runner.drain(qapp)
        assert (
            window.rate_box.currentData() == 8000
        )  # Same epoch: retain unsupported draft, never clamp.
        assert not window.apply_button.isEnabled()
        assert h.fake.factories.docks[0].port.client.handle.calls == []
    finally:
        window.close()
        await runner.drain(qapp)
        await h.finish()


async def test_epoch_change_clears_draft_and_queued_ui_intent_cannot_target_new_state(
    qapp: QApplication,
) -> None:
    h, runner = GuiHarness(), Runner()
    await h.start()
    window = await selected_window(qapp, h, runner)
    try:
        window.rate_box.setCurrentIndex(window.rate_box.findData(4000))
        window.apply_button.click()  # Factory is queued, not yet executed on the asyncio loop.
        view = h.model.state.view
        assert view is not None
        h.model.publish(replace(h.model.state, view=replace(view, generation=view.generation + 1)))
        await runner.drain(qapp)
        assert all(name != "ApplyPollingConfiguration" for name, _ in h.calls.calls)
        assert window.rate_box.currentIndex() == -1
    finally:
        window.close()
        await runner.drain(qapp)
        await h.finish()


async def test_closed_widget_ignores_late_model_signals_and_does_not_stop_service(
    qapp: QApplication,
) -> None:
    h, runner = GuiHarness(), Runner()
    await h.start()
    window = await selected_window(qapp, h, runner)
    window.close()
    await runner.drain(qapp)
    before = window.status_label.text()
    h.model.publish(replace(h.model.state, message="new event"))
    qapp.processEvents()
    assert window.status_label.text() == before
    assert h.close_count == 1 and not h.stopped.is_set()
    await h.finish()


def test_real_worker_updates_reach_widgets_only_via_queued_main_thread_delivery(
    qapp: QApplication,
) -> None:
    worker = LoopWorker()
    worker.start()
    h = GuiHarness()

    def run(factory: CoroFactory) -> None:
        worker.submit(factory)

    window = CandidateWindow(h.presenter, h.model, run)
    try:
        worker.submit(h.start).result(timeout=3)
        worker.submit(h.presenter.connect).result(timeout=3)
        # No Qt event processing yet: worker publications must not synchronously touch widgets.
        assert window.status_label.text() == "unknown"
        qapp.processEvents()
        assert window.status_label.text() == "unselected / absent"
        worker.submit(h.presenter.close).result(timeout=3)
    finally:
        worker.submit(h.finish).result(timeout=3)
        window.close()
        worker.submit(h.presenter.close).result(timeout=3)
        worker.stop()
        qapp.processEvents()


def test_window_has_no_default_opener_or_service_activation_wiring(qapp: QApplication) -> None:
    del qapp
    model = CandidateModel()
    with pytest.raises(TypeError):
        CandidatePresenter(model)  # type: ignore[call-arg]  # pyright: ignore[reportCallIssue]
