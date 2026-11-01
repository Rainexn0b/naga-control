"""Actual candidate host composition with passive fake observation sources."""

import asyncio
from collections.abc import Callable
from contextlib import suppress

import pytest
from candidate_ipc_fakes import Setup, invoke
from candidate_lifecycle_fakes import FakeReaderLoop, FakeUsbMonitor, FakeWatchBus, device_signal
from candidate_lifecycle_fakes import no_lifecycle_loop_errors as no_lifecycle_loop_errors
from dbus_next.errors import DBusError
from dock_runtime_fakes import bounded

from naga_control.ipc.candidate_fences import CandidateServiceFences
from naga_control.ipc.candidate_server import CandidateHostCleanupError, CandidateSessionHost


class Host:
    def __init__(self) -> None:
        self.fake = Setup()
        self.bus = FakeWatchBus()
        self.monitor, self.loop = FakeUsbMonitor(), FakeReaderLoop()
        self.stop = asyncio.Event()
        self.bus_entered, self.bus_release = asyncio.Event(), asyncio.Event()
        self.block_bus = False
        self.group: CandidateServiceFences | None = None
        self.host = CandidateSessionHost(
            self.fake.control, bus_factory=self.fake.connect, fences_factory=self.fences
        )
        self.run: asyncio.Task[None] | None = None

    async def connect(self) -> FakeWatchBus:
        self.bus_entered.set()
        if self.block_bus:
            await self.bus_release.wait()
        return self.bus

    def fences(self, invalidate: Callable[[], None]) -> CandidateServiceFences:
        self.group = CandidateServiceFences(
            self.monitor,
            invalidate=invalidate,
            close_admission=self.host.interface.mark_unavailable,
            stop_event=self.stop,
            bus_factory=self.connect,
            loop=self.loop,
        )
        return self.group

    async def start(self) -> None:
        self.run = asyncio.create_task(self.host.run(self.stop))
        await bounded(self.bus_entered.wait())
        await bounded(invoke(self.host.interface, "GetSnapshot"))

    async def finish(self, *, cleanup_failure: bool = False) -> None:
        self.bus_release.set()
        self.bus.release.set()
        self.fake.unblock()
        self.stop.set()
        if self.run is not None:
            if cleanup_failure:
                with suppress(CandidateHostCleanupError):
                    await bounded(self.run)
            else:
                await bounded(self.run)
        self.bus.unblock()


async def test_host_readiness_requires_sources_and_events_never_schedule_discovery_or_restore() -> (
    None
):
    h = Host()
    await h.start()
    try:
        assert h.fake.discover_calls == 0 and not h.fake.factories.events
        selected = await h.fake.control.select_route(0, "dock_settings")
        native = h.fake.factories.docks[0].port.client.handle
        assert native.calls == []
        h.monitor.events = [object()]
        h.loop.emit()
        assert h.fake.control.snapshot.generation > selected.generation
        assert h.fake.control.snapshot.route is None and h.fake.discover_calls == 1
        h.bus.emit(device_signal())
        assert h.fake.discover_calls == 1 and native.calls == []
        assert not h.stop.is_set()  # Healthy lifecycle changes fence, not auto-stop/recover.
    finally:
        await h.finish()
    assert h.loop.removed == [73] and h.bus.disconnects == 1


@pytest.mark.parametrize("usb_fault", [False, True])
async def test_source_loss_closes_rpc_admission_before_shutdown_and_cannot_accept_reselection(
    usb_fault: bool,
) -> None:
    h = Host()
    await h.start()
    try:
        await h.fake.control.select_route(0, "dock_settings")
        if usb_fault:
            h.monitor.poll_error = OSError("NAGATEST /sys/private source")
            h.loop.emit()
            assert h.stop.is_set()  # USB readiness callback fences synchronously.
            with pytest.raises(DBusError):
                await invoke(h.host.interface, "GetSnapshot")  # No yield before checking the gate.
        else:
            h.bus.lost.set()
            await bounded(h.stop.wait())
        with pytest.raises(DBusError):
            await invoke(
                h.host.interface, "SelectRoute", h.fake.control.snapshot.generation, "dock_settings"
            )
        assert h.fake.discover_calls == 1
        assert h.run is not None
        await bounded(h.run)
        assert h.fake.control.snapshot.status == "absent" and h.fake.bus.disconnected
        assert h.fake.factories.docks[0].port.client.handle.calls == []
    finally:
        await h.finish()


async def test_cancelled_blocked_startup_drains_late_bus_before_releasing_singleton() -> None:
    h = Host()
    h.block_bus = True
    h.run = asyncio.create_task(h.host.run(h.stop))
    try:
        await bounded(h.bus_entered.wait())
        h.run.cancel()
        await asyncio.sleep(0)
        assert not h.run.done() and h.fake.bus.registry.owner is h.fake.bus
        h.bus_release.set()
        with pytest.raises(asyncio.CancelledError):
            await bounded(h.run)
        assert all(member in {"AddMatch", "RemoveMatch"} for member, _ in h.bus.calls)
        assert h.bus.disconnects == 1
        assert h.fake.bus.disconnected and h.loop.removed == [73]
        before = h.monitor.polls
        h.loop.emit()
        assert h.monitor.polls == before
    finally:
        h.bus_release.set()
        h.stop.set()
        h.bus.unblock()
        await asyncio.gather(h.run, return_exceptions=True)


async def test_cleanup_failure_attempts_both_sources_and_retains_the_service_singleton() -> None:
    h = Host()
    await h.start()
    h.loop.remove_error = RuntimeError("NAGATEST /sys/private remove reader")
    try:
        h.stop.set()
        assert h.run is not None
        with pytest.raises(CandidateHostCleanupError):
            await bounded(h.run)
        assert h.bus.disconnects == 1 and not h.bus.handlers
        assert not h.fake.bus.disconnected and h.fake.bus.registry.owner is h.fake.bus
        assert h.group is not None
        with pytest.raises(RuntimeError) as first:
            await h.group.stop()
        with pytest.raises(RuntimeError) as second:
            await h.group.stop()
        assert first.value is second.value and h.loop.removed == [73]
    finally:
        await h.finish(cleanup_failure=True)
        h.fake.bus.disconnect()  # Test-owned fake quarantine only; no live bus or descriptor.
