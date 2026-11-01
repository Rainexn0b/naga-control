"""Fresh route children; no adoption of an already-running legacy service."""

import asyncio
from typing import Protocol

from naga_control.application.route_lease import RouteLease
from naga_control.domain.candidate_routes import RouteResult
from naga_control.domain.dock_settings import DockParent, DockPollingSnapshot
from naga_control.domain.hardware import HardwareState
from naga_control.service.dock_settings_runtime import DockSettingsRuntime
from naga_control.service.runtime import NagaService


class RouteOwner(Protocol):
    async def start(self) -> RouteResult: ...
    def fence(self) -> None: ...
    async def stop(self) -> None: ...


class DockRouteOwner(Protocol):
    @property
    def snapshot(self) -> DockPollingSnapshot: ...

    async def start(self) -> DockPollingSnapshot: ...
    def fence(self) -> None: ...
    async def stop(self) -> None: ...
    async def read_polling(self) -> DockPollingSnapshot: ...
    async def get_polling_state(self) -> DockPollingSnapshot: ...
    async def write_polling(self, rate: int) -> DockPollingSnapshot: ...
    async def restore_polling(self) -> DockPollingSnapshot: ...


class CandidateDirectService(NagaService):
    """Retain the first shutdown outcome, including startup's own rollback stop."""

    _joined_stop: asyncio.Task[None] | None = None

    async def stop(self) -> None:
        if self._joined_stop is None:
            self._joined_stop = asyncio.create_task(super().stop())
            self._joined_stop.add_done_callback(
                lambda task: None if task.cancelled() else task.exception()
            )
        await asyncio.shield(self._joined_stop)


class DirectServiceOwner:
    def __init__(self, service: CandidateDirectService, lease: RouteLease) -> None:
        self._service = service
        self._lease = lease
        self._fenced = False

    async def start(self) -> HardwareState:
        self._lease.check()
        state = await self._service.start()
        self._lease.check()
        return state

    def fence(self) -> None:
        self._lease.retire()
        if not self._fenced:
            self._fenced = True
            self._service.mark_topology_stale()

    async def stop(self) -> None:
        self.fence()
        await self._service.stop()


class DockSettingsOwner:
    def __init__(self, runtime: DockSettingsRuntime, lease: RouteLease) -> None:
        if not isinstance(lease.parent, DockParent):
            raise ValueError("dock owner requires a physical dock lease")
        self._runtime = runtime
        self._lease = lease
        self._parent = lease.parent
        self._started = False
        self._fenced = False

    @property
    def snapshot(self) -> DockPollingSnapshot:
        return self._runtime.snapshot

    async def start(self) -> DockPollingSnapshot:
        self._lease.check()
        await self._runtime.start()
        self._started = True
        self._lease.check()
        state = await self._runtime.rescan((self._parent,))
        self._lease.check()
        return state

    def fence(self) -> None:
        self._lease.retire()
        if self._started and not self._fenced:
            self._fenced = True
            self._runtime.mark_topology_stale()

    async def stop(self) -> None:
        self._lease.retire()
        await self._runtime.stop()

    async def read_polling(self) -> DockPollingSnapshot:
        self._lease.check()
        return await self._runtime.read_polling()

    async def get_polling_state(self) -> DockPollingSnapshot:
        self._lease.check()
        return await self._runtime.get_polling_state()

    async def write_polling(self, rate: int) -> DockPollingSnapshot:
        self._lease.check()
        return await self._runtime.write_polling(rate)

    async def restore_polling(self) -> DockPollingSnapshot:
        self._lease.check()
        return await self._runtime.restore_polling()
