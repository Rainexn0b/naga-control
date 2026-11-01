"""Opt-in settings-only runtime; never a remapping session or default service.

All APIs are confined to one asyncio loop. Native calls and close share one
owned thread, with at most queue_size waiting requests plus one active request.
Only invalidate is called synchronously: the port requires it to be I/O-free.
No discovery, timer, profile application, mode operation or restore is implicit.
"""

import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from threading import Event, Lock

from naga_control.domain.dock_settings import DockPollingSnapshot, valid_poll_rate
from naga_control.domain.hardware import HardwareIssue
from naga_control.ports.dock_settings import (
    DockPollingPort,
    DockSettingsUnavailableError,
    MissingDockIntentError,
    SettingsTopology,
    StaleDockRegistrationError,
    UnsupportedDockPollRateError,
)
from naga_control.service.hardware_worker import (
    HardwareQueueFullError,
    HardwareTopologyStaleError,
    HardwareWorkerClosedError,
    StaleHardwareOperationError,
)


class DockSettingsOperationError(RuntimeError):
    """An unexpected backend failure is redacted, never retried."""


class DockSettingsCleanupError(RuntimeError):
    """Owned cleanup failed; later stop callers observe the same failure."""


@dataclass(eq=False, slots=True)
class _Request:
    generation: int
    operation: Callable[[], DockPollingSnapshot]
    future: asyncio.Future[DockPollingSnapshot]
    rescan: bool = False
    bookkeeping: bool = False
    cancelled: Event = field(default_factory=Event)
    started: Event = field(default_factory=Event)


class DockSettingsRuntime:
    """Explicit async facade over a supplied settings port, with no live defaults."""

    def __init__(self, backend: DockPollingPort, *, queue_size: int = 16) -> None:
        if type(queue_size) is not int or queue_size < 1:
            raise ValueError("queue_size must be a positive integer")
        self._backend = backend
        self._queue: asyncio.Queue[_Request | None] = asyncio.Queue(maxsize=queue_size)
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="naga-dock-settings")
        self._generation_lock = Lock()
        self._generation = 0
        self._stale = True
        self._stopping = False
        self._loop: asyncio.AbstractEventLoop | None = None
        self._runner: asyncio.Task[None] | None = None
        self._stop_task: asyncio.Task[None] | None = None
        self._admitted: set[_Request] = set()
        self._fence_failed = False
        self._snapshot = DockPollingSnapshot("absent", 0)

    @property
    def snapshot(self) -> DockPollingSnapshot:
        return self._snapshot

    async def start(self) -> None:
        self._check_loop()
        if self._stopping:
            raise HardwareWorkerClosedError("candidate settings runtime is stopped")
        if self._runner is None:
            self._runner = asyncio.create_task(self._run())

    def mark_topology_stale(self) -> None:
        """Fence on USB/device/owner changes; rescan must be requested separately."""
        self._require_running()
        self._fence()
        self._discard_pending(stopping=False)

    async def rescan(self, topology: tuple[SettingsTopology, ...]) -> DockPollingSnapshot:
        self.mark_topology_stale()
        return await self._submit(lambda: self._backend.rescan(topology), rescan=True)

    async def read_polling(self) -> DockPollingSnapshot:
        return await self._submit(self._backend.read_polling)

    async def get_polling_state(self) -> DockPollingSnapshot:
        return await self._submit(self._backend.get_polling_state, bookkeeping=True)

    async def write_polling(self, rate: int) -> DockPollingSnapshot:
        if not valid_poll_rate(rate):
            raise ValueError("polling rate must be a known unsigned candidate value")
        return await self._submit(lambda: self._backend.write_polling(rate))

    async def restore_polling(self) -> DockPollingSnapshot:
        return await self._submit(self._backend.restore_polling)

    async def stop(self) -> None:
        self._check_loop()
        if self._stop_task is None:
            self._stopping = True
            self._fence()
            self._discard_pending(stopping=True)
            self._stop_task = asyncio.create_task(self._shutdown())
            self._stop_task.add_done_callback(self._observe_shutdown)
        await asyncio.shield(self._stop_task)

    def _check_loop(self) -> None:
        loop = asyncio.get_running_loop()
        if self._loop is None:
            self._loop = loop
        elif self._loop is not loop:
            raise RuntimeError("candidate settings runtime belongs to another event loop")

    def _require_running(self) -> None:
        self._check_loop()
        if self._runner is None or self._runner.done() or self._stopping:
            raise HardwareWorkerClosedError("candidate settings runtime is not running")

    def _fence(self) -> None:
        with self._generation_lock:
            self._generation += 1
        self._stale = True
        self._unavailable("Candidate topology changed.")
        try:
            self._backend.invalidate()
        except Exception:
            self._fence_failed = True  # Terminal; no rescan may reopen an unsafe port.

    def _unavailable(self, message: str) -> None:
        self._snapshot = DockPollingSnapshot(
            "unavailable",
            self._generation,
            error=HardwareIssue("device_unavailable", message),
        )

    async def _submit(
        self,
        operation: Callable[[], DockPollingSnapshot],
        *,
        rescan: bool = False,
        bookkeeping: bool = False,
    ) -> DockPollingSnapshot:
        self._require_running()
        if self._fence_failed:
            raise DockSettingsOperationError("candidate settings retirement failed")
        if self._stale and not rescan:
            raise HardwareTopologyStaleError("explicit candidate rescan is required")
        if len(self._admitted) >= self._queue.maxsize + 1:
            raise HardwareQueueFullError("candidate settings queue is full")
        future: asyncio.Future[DockPollingSnapshot] = asyncio.get_running_loop().create_future()
        request = _Request(self._generation, operation, future, rescan, bookkeeping)
        try:
            self._queue.put_nowait(request)
        except asyncio.QueueFull:
            raise HardwareQueueFullError("candidate settings queue is full") from None
        self._admitted.add(request)
        try:
            return await future
        except asyncio.CancelledError:
            request.cancelled.set()
            if (
                request.started.is_set()
                and request.generation == self._generation
                and not self._stopping
            ):
                self._unavailable("Candidate operation was cancelled; its outcome is unknown.")
            raise

    async def _run(self) -> None:
        loop = asyncio.get_running_loop()
        try:
            while (request := await self._queue.get()) is not None:
                try:
                    if request.future.cancelled():
                        continue
                    result = await loop.run_in_executor(self._executor, self._execute, request)
                    self._deliver_result(request, result)
                except Exception as error:
                    self._deliver_error(request, error)
                finally:
                    self._admitted.discard(request)
                    self._queue.task_done()
            self._queue.task_done()
        finally:
            await self._close()

    def _execute(self, request: _Request) -> DockPollingSnapshot:
        with self._generation_lock:
            current = self._generation
        if request.generation != current or request.cancelled.is_set():
            raise StaleHardwareOperationError("candidate operation was retired")
        request.started.set()
        return request.operation()

    def _completion_error(self, request: _Request) -> Exception | None:
        if self._stopping:
            return HardwareWorkerClosedError("candidate settings runtime is stopping")
        if request.generation != self._generation:
            return StaleHardwareOperationError("candidate topology changed during this operation")
        return None

    def _deliver_result(self, request: _Request, result: DockPollingSnapshot) -> None:
        if error := self._completion_error(request):
            self._deliver_error(request, error)
        elif not request.future.done():
            published = replace(result, generation=request.generation)
            if (
                request.bookkeeping
                and not self._snapshot.settings_available
                and published.settings_available
            ):
                published = replace(
                    published, status=self._snapshot.status, error=self._snapshot.error
                )
            self._snapshot = published
            if request.rescan:
                self._stale = False
            request.future.set_result(self._snapshot)

    def _deliver_error(self, request: _Request, error: Exception) -> None:
        public = self._completion_error(request) or _public_error(error)
        if not request.future.done():
            if self._completion_error(request) is None and not isinstance(
                public, (MissingDockIntentError, UnsupportedDockPollRateError)
            ):
                self._unavailable("Candidate settings operation failed.")
            request.future.set_exception(public)

    def _discard_pending(self, *, stopping: bool) -> None:
        while not self._queue.empty():
            request = self._queue.get_nowait()
            if request is not None:
                if not request.future.done():
                    request.future.set_exception(
                        HardwareWorkerClosedError("candidate settings runtime is stopping")
                        if stopping
                        else StaleHardwareOperationError(
                            "candidate operation was retired before dispatch"
                        )
                    )
                self._admitted.discard(request)
            self._queue.task_done()

    async def _shutdown(self) -> None:
        if self._runner is None:
            await self._close()
        else:
            self._queue.put_nowait(None)
            await self._runner

    async def _close(self) -> None:
        failed = self._fence_failed
        try:
            await asyncio.get_running_loop().run_in_executor(self._executor, self._backend.close)
        except Exception:
            failed = True
        finally:
            self._executor.shutdown(wait=False)
        if failed:
            self._unavailable("Candidate settings cleanup failed.")
            raise DockSettingsCleanupError("candidate settings cleanup failed") from None
        self._snapshot = DockPollingSnapshot("absent", self._generation)

    @staticmethod
    def _observe_shutdown(task: asyncio.Task[None]) -> None:
        if not task.cancelled():
            task.exception()  # Cleanup stays owned even if every stop waiter cancels.


def _public_error(error: Exception) -> Exception:
    for kind, message in (
        (StaleDockRegistrationError, "candidate registration was retired"),
        (DockSettingsUnavailableError, "explicit candidate rescan is required"),
        (MissingDockIntentError, "no requested polling value exists"),
        (UnsupportedDockPollRateError, "polling operation is unsupported for this route"),
        (StaleHardwareOperationError, "candidate operation was retired"),
    ):
        if isinstance(error, kind):
            return kind(message)
    return DockSettingsOperationError("candidate settings operation failed")
