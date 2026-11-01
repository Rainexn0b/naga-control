"""Stop and cancellation keep late resources and topology workers owned."""

import asyncio
import gc
import weakref

import pytest
from candidate_ipc_fakes import invoke
from candidate_lifecycle_fakes import FakeReaderLoop, FakeUsbMonitor
from candidate_lifecycle_fakes import no_lifecycle_loop_errors as no_lifecycle_loop_errors
from candidate_startup_fakes import Context, Startup
from candidate_startup_fakes import candidate_process as candidate_process
from dock_runtime_fakes import bounded

from naga_control.application.candidate_startup import CandidateUsbResources
from naga_control.ipc.candidate_preflight import CandidateStartupCleanupError, CandidateStartupError


class RemovalLoop(FakeReaderLoop):
    def __init__(self) -> None:
        super().__init__()
        self.detached = asyncio.Event()

    def remove_reader(self, fd: int) -> bool:
        result = super().remove_reader(fd)
        self.detached.set()
        return result


@pytest.mark.parametrize("index", [0, 1])
async def test_cancelled_run_joins_late_bus_transfer_before_return(
    candidate_process: None, index: int
) -> None:
    h = Startup()
    h.block_connect = index
    h.run = asyncio.create_task(h.owner.run())
    try:
        await bounded(h.connect_entered[index].wait())
        h.run.cancel()
        await asyncio.sleep(0)
        h.run.cancel()
        await asyncio.sleep(0)
        assert not h.run.done()
        if index == 1:
            assert h.registry.owner is h.buses[0].host
        h.connect_release[index].set()
        with pytest.raises(asyncio.CancelledError):
            await bounded(h.run)
        assert h.registry.owner is None and h.buses[index].disconnects == 1
        assert not h.context.enumerations and not h.factories.events
        assert all(bus.cancelled_waiters == 0 for bus in h.buses)
    finally:
        await h.finish()


async def test_process_change_during_connect_closes_late_bus_before_export(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = Startup()
    h.block_connect = 0
    h.run = asyncio.create_task(h.owner.run())
    try:
        await bounded(h.connect_entered[0].wait())
        monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/other")
        h.connect_release[0].set()
        with pytest.raises(CandidateStartupError):
            await bounded(h.run)
        assert h.buses[0].host.interface is None and h.buses[0].disconnects == 1
        assert h.usb_calls == 0
    finally:
        await h.finish()


async def test_cancelled_close_waiter_does_not_abandon_worker_drain(
    candidate_process: None,
) -> None:
    h = Startup()
    interface = await h.started()
    await invoke(interface, "SelectRoute", 0, "dock_settings")
    child = h.factories.docks[0]
    child.block_stop = True
    closing = asyncio.create_task(h.owner.close())
    try:
        await bounded(child.stop_entered.wait())
        closing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await bounded(closing)
        assert h.registry.owner is h.buses[0].host
        child.stop_release.set()
        await bounded(h.owner.close())
        assert h.registry.owner is None and child.stop_count == 1
    finally:
        await h.finish()


async def test_context_lifetime_covers_topology_worker_after_reader_detachment(
    candidate_process: None,
) -> None:
    h = Startup()
    reader = RemovalLoop()
    h.loop = reader
    refs: list[weakref.ReferenceType[Context]] = []

    def resources() -> CandidateUsbResources:
        context = Context()
        context.block = True
        refs.append(weakref.ref(context))
        return CandidateUsbResources(context, FakeUsbMonitor())

    # Rebuild only this explicit embedding, with no hidden test-only production hook.
    from naga_control.application.candidate_startup import CandidateServiceStartup

    h.owner = CandidateServiceStartup(
        address="unix:path=/synthetic/naga-candidate-session",
        connect=h.connect,
        usb_factory=resources,
        application_factory=h.application,
        reader_loop=h.loop,
        candidate=True,
    )
    interface = await h.started()
    selection = asyncio.create_task(invoke(interface, "SelectRoute", 0, "dock_settings"))
    closing: asyncio.Task[None] | None = None
    try:
        context = refs[0]()
        assert context is not None
        await bounded(asyncio.to_thread(context.entered.wait, 3))
        release = context.release
        del context
        closing = asyncio.create_task(h.owner.close())
        await bounded(reader.detached.wait())
        gc.collect()
        assert refs[0]() is not None and h.registry.owner is h.buses[0].host
        release.set()
        await bounded(asyncio.gather(selection, return_exceptions=True))
        await bounded(closing)
        assert not h.factories.events and h.loop.removed == [73]
        gc.collect()
        assert refs[0]() is None
    finally:
        remaining = refs[0]()
        if remaining is not None:
            remaining.release.set()
        await asyncio.gather(selection, *((closing,) if closing else ()), return_exceptions=True)
        await h.finish()


async def test_cancelled_startup_with_failed_late_cleanup_cannot_hide_quarantine(
    candidate_process: None,
) -> None:
    h = Startup()
    h.block_connect = 1
    h.buses[1].broker_uid = 0
    h.buses[1].disconnect_error = RuntimeError("NAGATEST /sys/private late disconnect")
    h.run = asyncio.create_task(h.owner.run())
    try:
        await bounded(h.connect_entered[1].wait())
        h.run.cancel()
        await asyncio.sleep(0)
        h.connect_release[1].set()
        with pytest.raises(CandidateStartupCleanupError):
            await bounded(h.run)
        assert h.registry.owner is h.buses[0].host and h.buses[1].disconnects == 1
    finally:
        await h.finish()


async def test_foreign_loop_cannot_stop_or_adopt_the_service_owner(candidate_process: None) -> None:
    h = Startup()
    interface = await h.started()
    try:
        with pytest.raises(CandidateStartupError):
            await asyncio.to_thread(lambda: asyncio.run(h.owner.close()))
        assert h.run is not None and not h.run.done()
        assert isinstance(await invoke(interface, "GetSnapshot"), str)
    finally:
        await h.finish()
