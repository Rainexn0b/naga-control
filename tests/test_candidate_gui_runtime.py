"""GUI lifetime joins presenter acquisition, connector, then retained bus ownership."""

import asyncio
import traceback

import pytest
from candidate_gui_fakes import GuiHarness
from candidate_gui_process_fakes import GuiBus
from candidate_lifecycle_fakes import no_lifecycle_loop_errors as no_lifecycle_loop_errors
from candidate_lifecycle_fakes import owner_change
from candidate_startup_fakes import ADDRESS
from candidate_startup_fakes import candidate_process as candidate_process
from dock_runtime_fakes import bounded

from naga_control.gui.candidate_model import CandidateModel
from naga_control.gui.candidate_runtime import CandidateGuiRuntime
from naga_control.ipc.candidate_gui_bus import CandidateGuiBuses
from naga_control.ipc.candidate_preflight import (
    CandidateStartupCleanupError,
    CandidateStartupError,
    candidate_process_preflight,
)


async def test_runtime_is_inert_and_explicit_reconnect_disposes_only_old_gui_bus(
    candidate_process: None,
) -> None:
    h = GuiHarness()
    await h.start()
    buses: list[GuiBus] = []

    async def connect(address: str) -> GuiBus:
        assert address == ADDRESS
        bus = GuiBus(h.calls, f":1.{60 + len(buses)}")
        buses.append(bus)
        return bus

    model = CandidateModel()
    runtime = CandidateGuiRuntime(model, candidate_process_preflight(ADDRESS), connect=connect)
    try:
        assert buses == [] and h.calls.calls == []
        await runtime.presenter.connect()
        assert model.state.connected and model.state.view is not None
        await runtime.presenter.disconnect()
        await runtime.presenter.connect()
        assert len(buses) == 2 and buses[0].disconnects == 1
        await runtime.close()
        assert all(bus.disconnects == 1 and bus.cancelled_waiters == 0 for bus in buses)
        assert [name for name, _ in h.calls.calls] == ["GetSnapshot", "GetSnapshot"]
        assert not h.stopped.is_set() and h.fake.discover_calls == 0
    finally:
        for bus in buses:
            bus.unblock()
        await runtime.close()
        await h.finish()


async def test_close_joins_late_presenter_acquisition_before_connector_close(
    candidate_process: None,
) -> None:
    h = GuiHarness()
    await h.start()  # A missing close fence must fail assertions, not park on fake readiness.
    entered, release = asyncio.Event(), asyncio.Event()
    bus = GuiBus(h.calls)

    async def connect(_address: str) -> GuiBus:
        entered.set()
        await release.wait()
        return bus

    runtime = CandidateGuiRuntime(
        CandidateModel(), candidate_process_preflight(ADDRESS), connect=connect
    )
    opening = asyncio.create_task(runtime.presenter.connect())
    await bounded(entered.wait())
    closing = asyncio.create_task(runtime.close())
    try:
        await asyncio.sleep(0)
        closing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await closing
        assert bus.disconnects == 0
        release.set()
        await bounded(runtime.close())
        await bounded(opening)
        assert bus.disconnects == 1 and not h.calls.calls
    finally:
        release.set()
        bus.unblock()
        await bounded(asyncio.gather(opening, closing, return_exceptions=True))
        try:
            await bounded(runtime.close())
        finally:
            await h.finish()


async def test_credential_acquisition_cleanup_failure_survives_missing_gui_connection(
    candidate_process: None,
) -> None:
    h = GuiHarness()
    bus = GuiBus(h.calls)
    bus.broker_uid = 0
    bus.disconnect_error = RuntimeError("NAGATEST /private failed native disconnect")
    opens: list[bool] = []

    async def connect(_address: str) -> GuiBus:
        opens.append(True)
        return bus

    runtime = CandidateGuiRuntime(
        CandidateModel(), candidate_process_preflight(ADDRESS), connect=connect
    )
    try:
        await runtime.presenter.connect()
        with pytest.raises(CandidateStartupCleanupError) as first:
            await runtime.close()
        with pytest.raises(CandidateStartupCleanupError) as second:
            await runtime.close()
        assert first.value is second.value and "NAGATEST" not in "".join(
            traceback.format_exception(first.value)
        )
        await runtime.presenter.connect()
        assert opens == [True] and bus.disconnects == 1
    finally:
        bus.unblock()
        await h.finish()


async def test_runtime_explicit_apply_and_owner_loss_never_stop_or_reconnect_service(
    candidate_process: None,
) -> None:
    h = GuiHarness()
    await h.start()
    bus = GuiBus(h.calls)
    opens: list[bool] = []

    async def connect(_address: str) -> GuiBus:
        opens.append(True)
        return bus

    model = CandidateModel()
    runtime = CandidateGuiRuntime(model, candidate_process_preflight(ADDRESS), connect=connect)
    try:
        await runtime.presenter.connect()
        await runtime.presenter.request(model.state.token, "select", "dock_settings")
        assert h.fake.factories.docks[0].port.client.handle.calls == []
        await runtime.presenter.request(model.state.token, "apply", 8000)
        assert model.state.view is not None and model.state.view.dock is not None
        bus.emit(owner_change("org.nagacontrol.Service1", ":1.9", ""))
        assert model.state.view is None and not model.state.connected
        await runtime.close()
        assert opens == [True] and not h.stopped.is_set()
        assert [name for name, _ in h.calls.calls] == [
            "GetSnapshot",
            "SelectRoute",
            "ApplyPollingConfiguration",
        ]
    finally:
        bus.unblock()
        await runtime.close()
        await h.finish()


async def test_confirmed_loss_rejects_gui_introspection_before_native_write(
    candidate_process: None,
) -> None:
    h = GuiHarness()
    bus = GuiBus(h.calls)

    async def connect(_address: str) -> GuiBus:
        return bus

    owner = CandidateGuiBuses(candidate_process_preflight(ADDRESS), connect=connect)
    try:
        wrapped = await owner.open()
        assert not bus.host.trace.count("claim") and not bus.host.trace.count("export")
        bus.lost.set()
        await bounded(wrapped.wait_for_disconnect())
        with pytest.raises(CandidateStartupError):
            await wrapped.introspect(":1.9", "/org/nagacontrol/Candidate1")
        assert not bus.client.targets
        await owner.close()
        assert bus.cancelled_waiters == 0
    finally:
        bus.unblock()
        await owner.close()
        await h.finish()


@pytest.mark.parametrize("fail", [False, True])
async def test_cancelled_gui_close_waiter_retains_and_replays_owned_outcome(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch, fail: bool
) -> None:
    entered, release = asyncio.Event(), asyncio.Event()
    attempts: list[bool] = []
    error = CandidateStartupCleanupError("Synthetic retained GUI cleanup failure.")

    async def connect(_address: str) -> GuiBus:
        raise AssertionError("Closing an inert runtime must not connect.")

    async def close_owned() -> None:
        attempts.append(True)
        entered.set()
        await release.wait()
        if fail:
            raise error

    runtime = CandidateGuiRuntime(
        CandidateModel(), candidate_process_preflight(ADDRESS), connect=connect
    )
    monkeypatch.setattr(runtime, "_close", close_owned)
    closing = asyncio.create_task(runtime.close())
    try:
        await bounded(entered.wait())
        closing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await closing
        release.set()
        for _ in range(2):
            if fail:
                with pytest.raises(CandidateStartupCleanupError) as raised:
                    await bounded(runtime.close())
                assert raised.value is error
            else:
                await bounded(runtime.close())
        assert attempts == [True]
    finally:
        release.set()
        await asyncio.gather(closing, return_exceptions=True)
        if fail:
            with pytest.raises(CandidateStartupCleanupError):
                await bounded(runtime.close())
        else:
            await bounded(runtime.close())
