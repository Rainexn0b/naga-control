"""Watched acquisition keeps old owners fenced and all cleanup failures owned."""

import asyncio

import pytest
from candidate_gui_fakes import GuiHarness
from candidate_lifecycle_fakes import FakeClientBus, owner_change
from candidate_lifecycle_fakes import no_lifecycle_loop_errors as no_lifecycle_loop_errors
from dbus_next.errors import DBusError
from dock_runtime_fakes import bounded

from naga_control.domain.candidate_lifecycle import CandidateWatchError
from naga_control.gui.candidate_connection import CandidateGuiConnector
from naga_control.gui.candidate_model import CandidateModel
from naga_control.gui.candidate_presenter import CandidatePresenter
from naga_control.ipc.candidate_client import CandidateClientError
from naga_control.ipc.candidate_client_connection import CandidateClientConnector
from naga_control.ipc.candidate_service import ERROR_PREFIX


def setup(h: GuiHarness) -> tuple[FakeClientBus, CandidateClientConnector]:
    bus = FakeClientBus(h.calls)

    async def opened() -> FakeClientBus:
        return bus

    return bus, CandidateClientConnector(bus_factory=opened)


async def test_watched_acquisition_is_inert_and_closing_client_leaves_service_owned() -> None:
    h = GuiHarness()
    await h.start()
    bus, connector = setup(h)
    changes: list[str] = []
    try:
        connection = await connector.open(lambda: changes.append("invalidate"))
        assert h.calls.calls == [] and h.fake.discover_calls == 0
        assert [member for member, _ in bus.calls] == ["AddMatch", "GetNameOwner", "GetNameOwner"]
        assert bus.targets == [(":1.9", "/org/nagacontrol/Candidate1")]
        assert (await connection.client.snapshot()).route is None
        await connection.close()
        assert bus.disconnects == 1 and not bus.handlers and changes == []
        assert not h.stopped.is_set()
        with pytest.raises(CandidateClientError):
            await connection.client.select_route(0, "dock_settings")
        assert h.fake.discover_calls == 0
    finally:
        bus.unblock()
        await connector.close()
        await h.finish()


@pytest.mark.parametrize("mode", ["absent", "same_unique_signal", "unannounced_replacement"])
async def test_absent_owner_or_same_unique_loss_during_introspection_rolls_back(
    mode: str,
) -> None:
    h = GuiHarness()
    bus, connector = setup(h)
    if mode == "absent":
        bus.owners["org.nagacontrol.Service1"] = None
    elif mode == "same_unique_signal":
        bus.on_introspect = lambda: bus.emit(
            owner_change("org.nagacontrol.Service1", ":1.9", ":1.9")
        )
    else:

        def replace_without_signal() -> None:
            bus.owners["org.nagacontrol.Service1"] = ":1.10"

        bus.on_introspect = replace_without_signal
    try:
        with pytest.raises(CandidateClientError):
            await connector.open(lambda: None)
        assert bus.disconnects == 1 and not bus.handlers and not h.calls.calls
    finally:
        bus.unblock()
        await connector.close()
        await h.finish()


@pytest.mark.parametrize("late_error", [False, True])
async def test_watch_fences_late_rpc_success_and_error_after_same_owner_reacquire(
    late_error: bool,
) -> None:
    h = GuiHarness()
    await h.start()
    bus, connector = setup(h)
    task: asyncio.Task[object] | None = None
    changes: list[bool] = []
    try:
        connection = await connector.open(lambda: changes.append(True))
        h.calls.block = "GetSnapshot"
        task = asyncio.create_task(connection.client.snapshot())
        await bounded(h.calls.entered.wait())
        bus.emit(owner_change("org.nagacontrol.Service1", ":1.9", ":1.9"))
        if late_error:
            h.calls.error = DBusError(
                ERROR_PREFIX + ".NotSupported", "NAGATEST /sys/private old error"
            )
        h.calls.release.set()
        with pytest.raises(CandidateClientError) as raised:
            await bounded(task)
        assert raised.value.kind == "Unavailable" and changes == [True]
        before = len(h.calls.calls)
        with pytest.raises(CandidateClientError):
            await connection.client.snapshot()
        assert len(h.calls.calls) == before
    finally:
        bus.unblock()
        h.calls.release.set()
        await asyncio.gather(*((task,) if task else ()), return_exceptions=True)
        await connector.close()
        await h.finish()


async def test_broker_loss_invalidates_and_allows_clean_disconnect_without_remote_queries() -> None:
    h = GuiHarness()
    bus, connector = setup(h)
    changed = asyncio.Event()
    try:
        connection = await connector.open(changed.set)
        bus.lost.set()
        await bounded(changed.wait())
        before = len(bus.calls)
        await connection.close()
        assert len(bus.calls) == before and bus.disconnects == 1
        assert bus.cancelled_waiters == 0 and not h.calls.calls
    finally:
        bus.unblock()
        await connector.close()
        await h.finish()


async def test_construction_cleanup_failure_is_retained_even_without_returned_connection() -> None:
    h = GuiHarness()
    bus, connector = setup(h)
    bus.errors["GetNameOwner"] = RuntimeError("NAGATEST /sys/private acquire")
    bus.disconnect_error = RuntimeError("NAGATEST /sys/private disconnect")
    try:
        with pytest.raises(CandidateClientError):
            await connector.open(lambda: None)
        assert bus.disconnects == 1
        with pytest.raises(CandidateWatchError) as first:
            await connector.close()
        with pytest.raises(CandidateWatchError) as second:
            await connector.close()
        assert first.value is second.value and "NAGATEST" not in str(first.value)
        before = list(bus.calls)
        with pytest.raises(CandidateClientError):
            await connector.open(lambda: None)
        assert bus.calls == before and bus.disconnects == 1
    finally:
        bus.unblock()
        await h.finish()


async def test_repeated_factory_cancellation_joins_teardown_before_returning_cancel() -> None:
    h = GuiHarness()
    bus, connector = setup(h)
    bus.block_introspect = True
    opened = asyncio.create_task(connector.open(lambda: None))
    try:
        await bounded(bus.introspect_entered.wait())
        bus.block = "RemoveMatch"
        opened.cancel()
        await bounded(bus.entered.wait())
        opened.cancel()
        await asyncio.sleep(0)
        assert not opened.done() and bus.disconnects == 0
        with pytest.raises(CandidateClientError):
            await connector.close()  # No false clean ACK while factory ownership is active.
        bus.release.set()
        with pytest.raises(asyncio.CancelledError):
            await bounded(opened)
        assert bus.disconnects == 1 and not bus.handlers and not h.calls.calls
    finally:
        bus.unblock()
        bus.introspect_release.set()
        await asyncio.gather(opened, return_exceptions=True)
        await connector.close()
        await h.finish()


async def test_source_gui_opener_drains_on_observed_loss_without_automatic_reconnect() -> None:
    h = GuiHarness()
    await h.start()
    bus = FakeClientBus(h.calls)

    async def opened() -> FakeClientBus:
        return bus

    connector = CandidateGuiConnector(bus_factory=opened)
    model = CandidateModel()
    presenter = CandidatePresenter(model, open_client=connector.open)
    try:
        await presenter.connect()
        assert model.state.view is not None and model.state.connected
        before = len(bus.calls)
        bus.emit(owner_change("org.nagacontrol.Service1", ":1.9", ""))
        assert model.state.view is None and not model.state.connected
        await bounded(presenter.disconnect())
        assert bus.disconnects == 1 and len(bus.calls) == before + 1  # RemoveMatch only.
        assert [name for name, _ in h.calls.calls] == ["GetSnapshot"]
    finally:
        bus.unblock()
        await presenter.close()
        await connector.close()
        await h.finish()


async def test_pretransfer_factory_error_is_fixed_and_does_not_leave_an_admission_open() -> None:
    calls: list[bool] = []

    async def broken() -> FakeClientBus:
        calls.append(True)
        raise RuntimeError("NAGATEST /sys/private acquisition")

    connector = CandidateClientConnector(bus_factory=broken)
    with pytest.raises(CandidateClientError) as raised:
        await connector.open(lambda: None)
    assert str(raised.value) == "Candidate service is unavailable. Reconnect explicitly."
    await connector.close()
    assert calls == [True]
