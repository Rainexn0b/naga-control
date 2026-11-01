"""Explicit service fence composition; no production entry point or scan loop."""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress

from naga_control.adapters.evdev.candidate_usb_fence import CandidateUsbFence
from naga_control.adapters.evdev.monitor import AsyncioReaderLoop, UdevMonitor
from naga_control.domain.candidate_lifecycle import CandidateWatchError
from naga_control.ipc.candidate_watch import CandidateBusWatch, CandidateWatchBus
from naga_control.ipc.candidate_watch_owner import CandidateWatchOwner
from naga_control.service.candidate_tasks import join_candidate_task


class CandidateServiceFences:
    """Own registrations and a dedicated bus; borrow the embedding USB monitor.

    close_admission must be the host interface's terminal readiness gate. The
    required stop_event must also be supplied to CandidateSessionHost.run.
    A broken observation source stops the host, rather than merely invalidating
    once and permitting a fresh explicit selection without working fences.
    """

    def __init__(
        self,
        monitor: UdevMonitor,
        *,
        invalidate: Callable[[], None],
        close_admission: Callable[[], None],
        stop_event: asyncio.Event,
        bus_factory: Callable[[], Awaitable[CandidateWatchBus]],
        loop: AsyncioReaderLoop | None = None,
    ) -> None:
        self._invalidate, self._stop_event = invalidate, stop_event
        self._close_admission = close_admission
        self._bus_factory = bus_factory
        self._usb = CandidateUsbFence(
            monitor, invalidate=self._changed, lost=self._fault, loop=loop
        )
        self._owner: CandidateWatchOwner | None = None
        self._stopping = False
        self._failed = False
        self._start_task: asyncio.Task[None] | None = None
        self._stop_task: asyncio.Task[None] | None = None

    def _changed(self) -> None:
        if not self._stopping:
            try:
                self._invalidate()
            except Exception:
                self._fault()

    def _fault(self) -> None:
        if not self._stopping and not self._failed:
            self._failed = True
            with suppress(Exception):
                self._close_admission()  # Synchronous terminal RPC gate before another task runs.
            with suppress(Exception):
                self._invalidate()
            self._stop_event.set()  # Loop-confined native Event, not a fallible callback.

    async def start(self) -> None:
        if self._stopping:
            raise CandidateWatchError("Candidate service fences are retired.")
        if self._start_task is None:
            self._start_task = asyncio.create_task(self._start())
            self._start_task.add_done_callback(self._observe)
        try:
            await join_candidate_task(self._start_task)
            if self._stopping or self._failed:
                raise CandidateWatchError("Candidate service fence startup was retired.")
        except (Exception, asyncio.CancelledError) as error:
            with suppress(Exception):
                await self.stop()
            if isinstance(error, asyncio.CancelledError):
                raise error from None
            raise CandidateWatchError("Candidate service fence startup failed.") from None

    async def _start(self) -> None:
        await self._usb.start()
        bus = await self._bus_factory()  # Factory owns failed acquisition until transfer.
        watch = CandidateBusWatch(bus, "org.razer", invalidate=self._changed, lost=self._fault)
        self._owner = CandidateWatchOwner(bus, watch)
        if self._stopping or self._failed:
            raise CandidateWatchError("Candidate service fence startup was retired.")
        await watch.start()

    def _retire(self) -> None:
        self._stopping = True
        self._usb.retire()
        if self._owner is not None:
            self._owner.watch.retire()

    async def stop(self) -> None:
        self._retire()
        if self._stop_task is None:
            self._stop_task = asyncio.create_task(self._cleanup())
            self._stop_task.add_done_callback(self._observe)
        await join_candidate_task(self._stop_task)

    async def _cleanup(self) -> None:
        if self._start_task is not None:
            with suppress(Exception, asyncio.CancelledError):
                await self._start_task
        failed = False
        try:
            await self._usb.stop()
        except Exception:
            failed = True
        if self._owner is not None:
            try:
                await self._owner.close()
            except (Exception, asyncio.CancelledError):
                failed = True
        if failed:
            raise CandidateWatchError("Candidate service fence cleanup failed.") from None

    @staticmethod
    def _observe(task: asyncio.Task[None]) -> None:
        if not task.cancelled():
            task.exception()
