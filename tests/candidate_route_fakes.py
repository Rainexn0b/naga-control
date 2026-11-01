"""Fresh child owners and synthetic physical routes; no native managers/devices."""

import asyncio

from dock_runtime_fakes import ControlledPort
from service_runtime_fakes import available

from naga_control.adapters.evdev.discovery import EventNode, NagaConnection
from naga_control.application.candidate_owners import DockSettingsOwner
from naga_control.application.route_lease import RouteLease
from naga_control.domain.dock_settings import DockPollingSnapshot
from naga_control.domain.hardware import HardwareState
from naga_control.service.dock_settings_runtime import DockSettingsRuntime


def direct_parent() -> NagaConnection:
    path = "/sys/devices/usb/test-direct"
    node = EventNode("/synthetic/not-opened", path, "01", "1532", "00e8")
    return NagaConnection(path, "1532", "00e8", "hyperspeed", "NAGATEST", None, (node,))


class TraceOwner:
    def __init__(self, lease: RouteLease, trace: "Factories", name: str) -> None:
        self.lease = lease
        self.trace = trace
        self.name = name
        self.start_entered = asyncio.Event()
        self.start_release = asyncio.Event()
        self.stop_entered = asyncio.Event()
        self.stop_release = asyncio.Event()
        self.block_start = False
        self.block_stop = False
        self.start_error: BaseException | None = None
        self.stop_error: BaseException | None = None
        self.fence_error: Exception | None = None
        self.stop_count = 0

    async def enter_start(self) -> None:
        self.trace.events.append(self.name + ":start")
        self.trace.active.add(self.name)
        assert len(self.trace.active) == 1, "concurrent route owners"
        self.start_entered.set()
        if self.block_start:
            await self.start_release.wait()
        self.lease.check()
        if self.start_error is not None:
            raise self.start_error

    def fence(self) -> None:
        self.lease.retire()
        self.trace.events.append(self.name + ":fence")
        if self.fence_error is not None:
            raise self.fence_error

    async def begin_stop(self) -> None:
        self.stop_count += 1
        self.trace.events.append(self.name + ":stop")
        self.stop_entered.set()
        if self.block_stop:
            await self.stop_release.wait()

    def finish_stop(self) -> None:
        if self.stop_error is not None:
            raise self.stop_error
        self.trace.active.discard(self.name)
        self.trace.events.append(self.name + ":closed")


class DirectOwner(TraceOwner):
    async def start(self) -> HardwareState:
        await self.enter_start()
        return available()

    async def stop(self) -> None:
        await self.begin_stop()
        self.finish_stop()


class DockOwner(TraceOwner):
    def __init__(self, lease: RouteLease, trace: "Factories", name: str) -> None:
        super().__init__(lease, trace, name)
        self.port = ControlledPort()
        self.inner = DockSettingsOwner(DockSettingsRuntime(self.port), lease)

    @property
    def snapshot(self) -> DockPollingSnapshot:
        return self.inner.snapshot

    async def start(self) -> DockPollingSnapshot:
        await self.enter_start()
        return await self.inner.start()

    def fence(self) -> None:
        super().fence()
        self.inner.fence()

    async def stop(self) -> None:
        await self.begin_stop()
        await self.inner.stop()
        self.finish_stop()

    async def read_polling(self) -> DockPollingSnapshot:
        return await self.inner.read_polling()

    async def get_polling_state(self) -> DockPollingSnapshot:
        return await self.inner.get_polling_state()

    async def write_polling(self, rate: int) -> DockPollingSnapshot:
        return await self.inner.write_polling(rate)

    async def restore_polling(self) -> DockPollingSnapshot:
        return await self.inner.restore_polling()


class Factories:
    def __init__(self) -> None:
        self.events: list[str] = []
        self.active: set[str] = set()
        self.direct: list[DirectOwner] = []
        self.docks: list[DockOwner] = []
        self.next_start_blocked = False
        self.next_start_error: BaseException | None = None

    def _configure(self, owner: TraceOwner) -> None:
        self.events.append(owner.name + ":factory")
        owner.block_start = self.next_start_blocked
        owner.start_error = self.next_start_error
        self.next_start_blocked = False
        self.next_start_error = None

    def make_direct(self, lease: RouteLease) -> DirectOwner:
        owner = DirectOwner(lease, self, f"direct{len(self.direct) + 1}")
        self._configure(owner)
        self.direct.append(owner)
        return owner

    def make_dock(self, lease: RouteLease) -> DockOwner:
        owner = DockOwner(lease, self, f"dock{len(self.docks) + 1}")
        self._configure(owner)
        self.docks.append(owner)
        return owner

    def unblock_all(self) -> None:
        for owner in [*self.direct, *self.docks]:
            owner.start_release.set()
            owner.stop_release.set()
        for owner in self.docks:
            owner.port.release.set()
            owner.port.close_release.set()
