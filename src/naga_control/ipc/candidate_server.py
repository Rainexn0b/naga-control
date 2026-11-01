"""Source-only candidate host: normal singleton first, hardware ownership later.

Bus and lifecycle-fence factories are mandatory explicit embedding dependencies;
there is no production activation, host-bus connection or live monitor default.
Fences must observe USB/OpenRazer ownership changes without automatic discovery.
"""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import Protocol

from dbus_next.constants import NameFlag, RequestNameReply

from naga_control.application.candidate_control import CandidateControl
from naga_control.domain.candidate_polling import CandidateControlError
from naga_control.ipc.candidate_service import CANDIDATE_OBJECT_PATH, CandidateControlInterface
from naga_control.ipc.service import BUS_NAME


class CandidateSessionBus(Protocol):
    async def request_name(self, name: str, flags: NameFlag) -> object: ...
    async def release_name(self, name: str) -> object: ...
    def export(self, path: str, interface: CandidateControlInterface) -> None: ...
    async def wait_for_disconnect(self) -> None: ...
    def disconnect(self) -> None: ...


class CandidateLifecycleFences(Protocol):
    """Own all fencing sources from before readiness until joined stop.

    Start/stop must tolerate interrupted startup and cannot revive a retired
    callback. Fencing is bookkeeping only; no RF/discovery/restore belongs here.
    """

    async def start(self) -> None: ...
    async def stop(self) -> None: ...


class CandidateHostCleanupError(CandidateControlError):
    """Keep the dedicated bus/name quarantined while cleanup is uncertain."""


class CandidateSessionHost:
    def __init__(
        self,
        control: CandidateControl,
        *,
        bus_factory: Callable[[], Awaitable[CandidateSessionBus]],
        fences_factory: Callable[[Callable[[], None]], CandidateLifecycleFences],
    ) -> None:
        self._control = control
        self._bus_factory = bus_factory
        self._fences_factory = fences_factory
        self._bus: CandidateSessionBus | None = None
        self._owns_name = False
        self._fences: CandidateLifecycleFences | None = None
        self._fences_entered = False
        self._cleanup_task: asyncio.Task[None] | None = None
        self._finalizer: asyncio.Task[None] | None = None
        self._running = False
        self._stopped = asyncio.Event()
        self._exit_requested = False
        self.interface = CandidateControlInterface(
            control, prepare_shutdown=self._ensure_cleanup, request_exit=self._request_exit
        )

    async def run(self, stop_event: asyncio.Event | None = None) -> None:
        if self._running:
            raise CandidateControlError("candidate host cannot be restarted")
        self._running = True
        self._stopped = stop_event if stop_event is not None else self._stopped
        disconnected: asyncio.Task[None] | None = None
        startup: asyncio.Task[None] | None = None
        stop_waiter: asyncio.Task[None] | None = None
        failed = False
        cancellation: asyncio.CancelledError | None = None
        try:
            if not self._stopped.is_set():
                self._bus = await self._bus_factory()
                self._bus.export(CANDIDATE_OBJECT_PATH, self.interface)
                reply = await self._bus.request_name(BUS_NAME, NameFlag.DO_NOT_QUEUE)
                # A fresh dedicated connection must become PRIMARY, never adopt
                # an incumbent/previous owner or replace/queue behind a service.
                if reply != RequestNameReply.PRIMARY_OWNER:
                    raise CandidateControlError("candidate service singleton is already owned")
                self._owns_name = True
                disconnected = asyncio.create_task(self._watch_disconnect())
                startup = asyncio.create_task(self._start_resources())
                stop_waiter = asyncio.create_task(self._wait_stop())
                done, _ = await asyncio.wait(
                    {startup, stop_waiter}, return_when=asyncio.FIRST_COMPLETED
                )
                if startup in done:
                    await startup
                if not self._stopped.is_set():
                    self.interface.mark_ready()
                    await self._stopped.wait()
        except asyncio.CancelledError as error:
            cancellation = error
        except Exception:
            failed = True
        finally:
            self.interface.mark_unavailable()
            self._finalizer = asyncio.create_task(
                self._finalize((startup, stop_waiter, disconnected))
            )
            self._finalizer.add_done_callback(
                lambda task: None if task.cancelled() else task.exception()
            )
            cleanup_error: Exception | None = None
            while True:
                try:
                    await asyncio.shield(self._finalizer)
                    break
                except asyncio.CancelledError as error:
                    if cancellation is None:
                        cancellation = error
                except Exception as error:
                    cleanup_error = error
                    break
            if cleanup_error is not None:
                # Keep self and its dedicated bus alive until process/operator
                # recovery. Do not falsely release the singleton after failed cleanup.
                raise CandidateHostCleanupError(
                    "candidate host cleanup failed; ownership quarantined"
                ) from None
        if cancellation is not None:
            raise cancellation from None
        if failed:
            raise CandidateControlError("candidate host startup or transport failed") from None

    async def _start_resources(self) -> None:
        await self._control.start()
        if not self._stopped.is_set():
            self._fences = self._fences_factory(self._control.mark_topology_stale)
            self._fences_entered = True
            await self._fences.start()

    async def _wait_stop(self) -> None:
        await self._stopped.wait()

    async def _finalize(self, tasks: tuple[asyncio.Task[None] | None, ...]) -> None:
        self._control.mark_topology_stale()
        for task in tasks:
            if task is not None:
                task.cancel()
                with suppress(Exception, asyncio.CancelledError):
                    await task
        failed = False
        try:
            await self._ensure_cleanup()
        except Exception:
            failed = True
        bus = self._bus
        if bus is not None and (not failed or not self._owns_name):
            if self._owns_name:
                with suppress(Exception):
                    await asyncio.wait_for(bus.release_name(BUS_NAME), timeout=3)
            bus.disconnect()
            self._owns_name = False
        if failed:
            raise CandidateHostCleanupError("candidate host resource cleanup failed") from None

    async def _watch_disconnect(self) -> None:
        bus = self._bus
        if bus is None:
            return
        try:
            await bus.wait_for_disconnect()
        finally:
            self.interface.mark_unavailable()
            self._control.mark_topology_stale()
            self._stopped.set()

    def _request_exit(self) -> None:
        self._exit_requested = True
        # Yield the handler's completion/reply before the run loop begins release.
        asyncio.get_running_loop().call_soon(self._stopped.set)

    async def _ensure_cleanup(self) -> None:
        if self._cleanup_task is None:
            self.interface.mark_unavailable()
            self._control.mark_topology_stale()
            self._cleanup_task = asyncio.create_task(self._cleanup())
            self._cleanup_task.add_done_callback(
                lambda task: None if task.cancelled() else task.exception()
            )
        await asyncio.shield(self._cleanup_task)

    async def _cleanup(self) -> None:
        failed = False
        if self._fences_entered and self._fences is not None:
            try:
                await self._fences.stop()
            except (Exception, asyncio.CancelledError):
                failed = True
        try:
            await self._control.stop()
        except (Exception, asyncio.CancelledError):
            failed = True
        if failed:
            raise CandidateHostCleanupError("candidate host resource cleanup failed") from None
