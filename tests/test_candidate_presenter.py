"""Candidate intent stays explicit, bounded, epoch-bound and owned until close."""

import asyncio
from dataclasses import replace

import pytest
from candidate_gui_fakes import GuiHarness
from candidate_route_fakes import direct_parent
from dbus_next.errors import DBusError
from dock_runtime_fakes import bounded

from naga_control.gui.candidate_model import CandidateToken
from naga_control.gui.candidate_presenter import CandidateAction
from naga_control.ipc.candidate_service import ERROR_PREFIX
from naga_control.ipc.candidate_snapshot import candidate_snapshot_document


async def test_constructor_connect_and_snapshot_refresh_never_select_or_write() -> None:
    h = GuiHarness()
    assert h.calls.calls == [] and h.open_count == 0
    await h.start()
    try:
        await h.presenter.connect()
        await h.presenter.request(h.model.state.token, "refresh")
        assert h.open_count == 1 and h.model.state.view is not None
        assert h.model.state.view.route is None
        assert [name for name, _ in h.calls.calls] == ["GetSnapshot", "GetSnapshot"]
        assert h.fake.discover_calls == 0
    finally:
        await h.finish()


async def test_explicit_select_apply_export_and_restore_keep_native_state_separate() -> None:
    h = GuiHarness()
    await h.start()
    try:
        await h.select()
        token = h.model.state.token
        await h.presenter.request(token, "restore")  # Unknown intent is not a default.
        assert "Restore" in h.model.state.message
        await h.presenter.request(token, "apply", 8000)
        view = h.model.state.view
        assert view is not None and view.dock is not None and view.dock.polling is not None
        assert view.dock.polling.requested == view.dock.polling.observed == 8000
        await h.presenter.request(token, "export")
        assert h.model.state.document is not None and "requested = 8000" in h.model.state.document
        await h.presenter.request(token, "restore")
        assert h.fake.discover_calls == 1
        assert [name for name, _ in h.calls.calls].count("ApplyPollingConfiguration") == 1
    finally:
        await h.finish()


@pytest.mark.parametrize("action", ["apply", "restore", "read", "state"])
async def test_stale_displayed_generation_never_calls_client(action: CandidateAction) -> None:
    h = GuiHarness()
    await h.start()
    try:
        await h.select()
        token = h.model.state.token
        assert token.generation is not None
        before = len(h.calls.calls)
        await h.presenter.request(CandidateToken(token.session, token.generation - 1), action, 8000)
        assert len(h.calls.calls) == before and "generation changed" in h.model.state.message
    finally:
        await h.finish()


@pytest.mark.parametrize("rate", [2000, 4000, 8000, True, None, "1000"])
async def test_unsupported_draft_is_rejected_without_clamping_or_proxy_admission(
    rate: object,
) -> None:
    h = GuiHarness(rates=[125, 500, 1000])
    await h.start()
    try:
        await h.select()
        before = len(h.calls.calls)
        await h.presenter.request(h.model.state.token, "apply", rate)
        await h.presenter.request(h.model.state.token, "restore")
        assert len(h.calls.calls) == before
        assert h.fake.factories.docks[0].port.client.handle.calls == []
    finally:
        await h.finish()


async def test_direct_route_and_unknown_readiness_never_enable_candidate_writes() -> None:
    h = GuiHarness()
    h.fake.topology = (direct_parent(),)
    await h.start()
    try:
        await h.presenter.connect()
        await h.presenter.request(h.model.state.token, "select", "direct")
        before = len(h.calls.calls)
        await h.presenter.request(h.model.state.token, "apply", 1000)
        await h.presenter.request(h.model.state.token, "restore")
        assert len(h.calls.calls) == before and not h.fake.factories.docks
    finally:
        await h.finish()


async def test_only_one_gui_command_is_admitted_while_a_call_blocks() -> None:
    h = GuiHarness()
    await h.start()
    tasks: list[asyncio.Task[None]] = []
    try:
        await h.select()
        token = h.model.state.token
        h.calls.block = "ReadPolling"
        tasks.append(asyncio.create_task(h.presenter.request(token, "read")))
        await bounded(h.calls.entered.wait())
        before = len(h.calls.calls)
        await h.presenter.request(token, "apply", 8000)
        await h.presenter.connect()
        assert len(h.calls.calls) == before and h.model.state.busy
    finally:
        h.calls.release.set()
        await asyncio.gather(*tasks, return_exceptions=True)
        await h.finish()


@pytest.mark.parametrize("late_error", [False, True])
async def test_disconnect_fences_late_success_and_error_and_joins_pending_work(
    late_error: bool,
) -> None:
    h = GuiHarness()
    await h.start()
    tasks: list[asyncio.Task[None]] = []
    try:
        await h.select()
        token = h.model.state.token
        h.calls.block = "ReadPolling"
        tasks.append(asyncio.create_task(h.presenter.request(token, "read")))
        await bounded(h.calls.entered.wait())
        if late_error:
            h.calls.error = RuntimeError("NAGATEST /sys/private late error")
        tasks.append(asyncio.create_task(h.presenter.disconnect()))
        await bounded(h.close_entered.wait())
        await asyncio.sleep(0)
        assert h.model.state.view is None and h.model.state.busy
        assert not tasks[-1].done() and h.model.state.session != token.session
        h.calls.release.set()
        await bounded(asyncio.gather(*tasks))
        assert h.model.state.view is None and not h.model.state.connected
        assert "NAGATEST" not in h.model.state.message and h.close_count == 1
        assert not h.stopped.is_set()  # GUI disconnect never shuts the service down.
    finally:
        h.calls.error = None
        h.calls.release.set()
        await asyncio.gather(*tasks, return_exceptions=True)
        await h.finish()


async def test_cancelled_waiter_cannot_replay_mutation_and_reconnect_requires_old_drain() -> None:
    h = GuiHarness()
    await h.start()
    operation: asyncio.Task[None] | None = None
    try:
        await h.select()
        old = h.model.state.token
        h.calls.block = "ApplyPollingConfiguration"
        operation = asyncio.create_task(h.presenter.request(old, "apply", 8000))
        await bounded(h.calls.entered.wait())
        operation.cancel()
        with pytest.raises(asyncio.CancelledError):
            await bounded(operation)
        await h.presenter.connect()
        assert h.open_count == 1 and h.model.state.view is None
        h.calls.release.set()
        await bounded(h.presenter.disconnect())
        assert h.model.state.view is None
        h.calls.block = None
        await h.presenter.connect()
        before = len(h.calls.calls)
        await h.presenter.request(old, "apply", 4000)
        assert len(h.calls.calls) == before
        assert [name for name, _ in h.calls.calls].count("ApplyPollingConfiguration") == 1
        assert h.open_count == 2
    finally:
        h.calls.release.set()
        if operation is not None:
            await asyncio.gather(operation, return_exceptions=True)
        await h.finish()


async def test_close_during_blocked_acquisition_owns_late_connection_and_does_no_initial_query() -> (
    None
):
    h = GuiHarness()
    h.block_open = True
    opened = asyncio.create_task(h.presenter.connect())
    closed: asyncio.Task[None] | None = None
    try:
        await bounded(h.open_entered.wait())
        closed = asyncio.create_task(h.presenter.close())
        await asyncio.sleep(0)
        assert not closed.done()
        h.open_release.set()
        await bounded(asyncio.gather(opened, closed))
        assert h.close_count == 1 and h.calls.calls == [] and h.model.state.view is None
    finally:
        h.open_release.set()
        await asyncio.gather(opened, *((closed,) if closed else ()), return_exceptions=True)
        await h.finish()


@pytest.mark.parametrize("failure", [False, True])
async def test_cancelled_disconnect_waiter_cannot_abandon_close_or_clear_cleanup_barrier(
    failure: bool,
) -> None:
    h = GuiHarness()
    await h.start()
    closing: asyncio.Task[None] | None = None
    try:
        await h.presenter.connect()
        h.block_close = True
        if failure:
            h.close_error = RuntimeError("NAGATEST /sys/private close")
        closing = asyncio.create_task(h.presenter.disconnect())
        await bounded(h.close_entered.wait())
        closing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await bounded(closing)
        assert h.model.state.busy
        h.close_release.set()
        await h.presenter.disconnect()
        await h.presenter.connect()
        assert h.open_count == (1 if failure else 2)
        assert h.close_count == 1 and "NAGATEST" not in h.model.state.message
    finally:
        h.close_release.set()
        if closing is not None:
            await asyncio.gather(closing, return_exceptions=True)
        await h.finish()


async def test_remote_error_clears_authority_without_retry_and_refresh_is_explicit() -> None:
    h = GuiHarness()
    await h.start()
    try:
        await h.select()
        h.calls.error = DBusError(ERROR_PREFIX + ".StaleGeneration", "NAGATEST /sys/private")
        await h.presenter.request(h.model.state.token, "read")
        assert h.model.state.view is None and "generation changed" in h.model.state.message
        before = len(h.calls.calls)
        await h.presenter.request(h.model.state.token, "apply", 8000)
        assert len(h.calls.calls) == before
        h.calls.error = None
        await h.presenter.request(h.model.state.token, "refresh")
        assert h.model.state.view is not None and h.open_count == 1
    finally:
        await h.finish()


async def test_decreasing_generation_reply_is_rejected_even_on_same_owner() -> None:
    h = GuiHarness()
    await h.start()
    try:
        await h.select()
        snapshot = h.fake.control.snapshot
        h.calls.override = candidate_snapshot_document(replace(snapshot, generation=0))
        await h.presenter.request(h.model.state.token, "refresh")
        assert (
            h.model.state.view is None
            and "Invalid candidate service response" in h.model.state.message
        )
    finally:
        h.calls.override = None
        await h.finish()


async def test_error_cannot_erase_same_owner_generation_high_water_mark() -> None:
    h = GuiHarness()
    await h.start()
    try:
        await h.select()
        snapshot = h.fake.control.snapshot
        h.calls.error = RuntimeError("synthetic transport error")
        await h.presenter.request(h.model.state.token, "read")
        assert h.model.state.view is None
        h.calls.error = None
        h.calls.override = candidate_snapshot_document(replace(snapshot, generation=0))
        await h.presenter.request(h.model.state.token, "refresh")
        assert (
            h.model.state.view is None
            and "Invalid candidate service response" in h.model.state.message
        )
    finally:
        h.calls.error = None
        h.calls.override = None
        await h.finish()


async def test_unknown_bookkeeping_retains_intent_without_making_apply_ready() -> None:
    h = GuiHarness()
    await h.start()
    try:
        await h.select()
        token = h.model.state.token
        await h.presenter.request(token, "apply", 8000)
        h.fake.factories.docks[0].port.client.metadata_error = RuntimeError("unknown readiness")
        await h.presenter.request(token, "read")
        await h.presenter.request(token, "state")
        view = h.model.state.view
        assert view is not None and view.dock is not None and not view.dock.settings_available
        assert view.dock.polling is not None and view.dock.polling.requested == 8000
        before = len(h.calls.calls)
        await h.presenter.request(token, "apply", 4000)
        assert len(h.calls.calls) == before
    finally:
        await h.finish()


async def test_owner_loss_callback_disables_controls_and_drains_without_reconnect_or_replay() -> (
    None
):
    h = GuiHarness()
    await h.start()
    pending: asyncio.Task[None] | None = None
    try:
        await h.select()
        old_callback = h.invalidate
        h.calls.block = "ReadPolling"
        pending = asyncio.create_task(h.presenter.request(h.model.state.token, "read"))
        await bounded(h.calls.entered.wait())
        old_callback()
        assert h.model.state.view is None and not h.model.state.connected
        assert h.open_count == 1
        h.calls.release.set()
        await bounded(pending)
        await h.presenter.disconnect()
        await h.presenter.connect()
        token = h.model.state.token
        old_callback()  # A retired observer cannot disconnect the fresh connection.
        assert h.model.state.token == token and h.model.state.connected
        assert h.open_count == 2 and h.close_count == 1
    finally:
        h.calls.release.set()
        if pending is not None:
            await asyncio.gather(pending, return_exceptions=True)
        await h.finish()


async def test_owner_loss_during_factory_acquisition_retires_the_late_client_without_query() -> (
    None
):
    h = GuiHarness()
    h.block_open = True
    opened = asyncio.create_task(h.presenter.connect())
    try:
        await bounded(h.open_entered.wait())
        h.invalidate()
        h.open_release.set()
        await bounded(opened)
        await h.presenter.disconnect()
        assert h.close_count == 1 and not h.calls.calls and h.model.state.view is None
    finally:
        h.open_release.set()
        await asyncio.gather(opened, return_exceptions=True)
        await h.finish()


async def test_restore_requires_full_advertisement_even_with_known_supported_intent() -> None:
    h = GuiHarness(rates=[125, 500, 1000])
    await h.start()
    try:
        await h.select()
        await h.presenter.request(h.model.state.token, "apply", 1000)
        before = len(h.calls.calls)
        await h.presenter.request(h.model.state.token, "restore")
        assert len(h.calls.calls) == before
        assert "all six rates" in h.model.state.message
    finally:
        await h.finish()
