"""Explicit source-only service embedding, not a CLI/activation or hardware gate."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from naga_control.adapters.evdev.discovery import UdevContext
from naga_control.adapters.evdev.monitor import AsyncioReaderLoop, UdevMonitor
from naga_control.adapters.openrazer.dock_discovery import discover_settings_topology
from naga_control.application.candidate_control import CandidateControl
from naga_control.application.candidate_routes import CandidateApplication
from naga_control.ipc.candidate_fences import CandidateServiceFences
from naga_control.ipc.candidate_preflight import (
    CandidateStartupCleanupError,
    CandidateStartupError,
    candidate_process_preflight,
)
from naga_control.ipc.candidate_server import CandidateHostCleanupError, CandidateSessionHost
from naga_control.ipc.candidate_startup_bus import (
    CandidateStartupBus,
    CandidateStartupConnections,
    ConnectedCandidateBus,
    Role,
)
from naga_control.ports.dock_settings import SettingsTopology
from naga_control.service.candidate_tasks import join_candidate_task


@dataclass(frozen=True, slots=True)
class CandidateUsbResources:
    """Exclusive lifetime references; never manually close a libudev-owned fd."""

    context: UdevContext
    monitor: UdevMonitor


class _OwnedFences:
    def __init__(
        self, fences: CandidateServiceFences, connections: CandidateStartupConnections
    ) -> None:
        self._fences, self._connections = fences, connections

    async def start(self) -> None:
        await self._fences.start()

    async def stop(self) -> None:
        failed = False
        try:
            await self._fences.stop()
        except (Exception, asyncio.CancelledError):
            failed = True
        try:
            await self._connections.close_watch()
        except (Exception, asyncio.CancelledError):
            failed = True
        if failed:
            raise CandidateStartupCleanupError(
                "Candidate source cleanup failed; ownership retained."
            ) from None


class CandidateServiceStartup:
    """One retained service owner, required factories, explicit matching bus address.

    Failed factories own pre-transfer resources. This object retains returned
    context/monitor AND bus owners through control/worker drain, including on
    cleanup failure. Caller keeps this owner and its loop alive until joined
    run/close, or operator/process recovery on uncertainty. No implicit route,
    inventory, profile, restore, signal registration or GUI startup is added.
    """

    def __init__(
        self,
        *,
        address: str,
        connect: Callable[[str], Awaitable[ConnectedCandidateBus]],
        usb_factory: Callable[[], CandidateUsbResources],
        application_factory: Callable[[], CandidateApplication],
        candidate: bool = False,
        reader_loop: AsyncioReaderLoop | None = None,
    ) -> None:
        if candidate is not True:
            raise CandidateStartupError("Candidate startup requires explicit boolean opt-in.")
        self._address, self._connect = address, connect
        self._usb_factory, self._application_factory = usb_factory, application_factory
        self._reader_loop = reader_loop
        self._stopped = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._usb: CandidateUsbResources | None = None
        self._connections: CandidateStartupConnections | None = None
        self._control: CandidateControl | None = None
        self._host: CandidateSessionHost | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    async def run(self) -> None:
        self._check_loop()
        if self._task is None:
            if self._stopped.is_set():
                raise CandidateStartupError("Candidate startup is retired.")
            self._task = asyncio.create_task(self._run())
            self._task.add_done_callback(self._observe)
        try:
            await join_candidate_task(self._task)
        except asyncio.CancelledError as error:
            self.request_stop()
            await self._join_cancelled()
            raise error from None

    def request_stop(self) -> None:
        """Owning-loop callback: fence ordinary RPCs and leases before any await."""
        self._check_loop()
        if self._host is not None:
            self._host.interface.mark_unavailable()
        if self._control is not None:
            self._control.mark_topology_stale()
        self._stopped.set()

    def _check_loop(self) -> None:
        loop = asyncio.get_running_loop()
        if self._loop is None:
            self._loop = loop
        elif self._loop is not loop:
            raise CandidateStartupError("Candidate startup belongs to another event loop.")

    async def close(self) -> None:
        self.request_stop()
        if self._task is not None:
            await join_candidate_task(self._task)

    async def _join_cancelled(self) -> None:
        assert self._task is not None
        while True:
            try:
                await join_candidate_task(self._task)
                return
            except asyncio.CancelledError:
                if self._task.cancelled():
                    raise CandidateStartupCleanupError(
                        "Candidate run was interrupted; ownership retained."
                    ) from None
                continue
            except CandidateStartupCleanupError:
                raise
            except Exception:
                return  # Preserve caller cancellation after successful startup rollback.

    async def _run(self) -> None:
        try:
            session = candidate_process_preflight(self._address)
            self._connections = CandidateStartupConnections(
                session, connect=self._connect, stop_event=self._stopped
            )
            self._control = CandidateControl(self._application_factory(), self._discover)
            self._host = CandidateSessionHost(
                self._control,
                bus_factory=lambda: self._connections_open("host"),
                fences_factory=self._fences,
            )
            try:
                await self._host.run(self._stopped)
            except CandidateHostCleanupError:
                raise CandidateStartupCleanupError(
                    "Candidate cleanup failed; ownership retained."
                ) from None
            except Exception:
                await self._connections.close()
                self._usb = None
                raise CandidateStartupError("Candidate startup failed.") from None
            await self._connections.close()
            self._usb = None  # Only after host/control/discovery and both disconnect joins.
        except CandidateStartupCleanupError:
            raise
        except Exception:
            raise CandidateStartupError("Candidate startup failed.") from None

    async def _connections_open(self, role: Role) -> CandidateStartupBus:
        assert self._connections is not None
        return await self._connections.open(role)

    def _fences(self, invalidate: Callable[[], None]) -> _OwnedFences:
        assert self._host is not None and self._connections is not None
        self._usb = self._usb_factory()  # Host owns the ordinary singleton before this call.
        fences = CandidateServiceFences(
            self._usb.monitor,
            invalidate=invalidate,
            close_admission=self._host.interface.mark_unavailable,
            stop_event=self._stopped,
            bus_factory=lambda: self._connections_open("watch"),
            loop=self._reader_loop,
        )
        return _OwnedFences(fences, self._connections)

    def _discover(self) -> tuple[SettingsTopology, ...]:
        resources = self._usb
        if resources is None:
            raise CandidateStartupError("Candidate topology lifetime is unavailable.")
        return discover_settings_topology(resources.context)

    @staticmethod
    def _observe(task: asyncio.Task[None]) -> None:
        if not task.cancelled():
            task.exception()
