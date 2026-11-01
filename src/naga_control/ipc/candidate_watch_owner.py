"""Exclusive bus/watch teardown, shared by source-only service and GUI adapters."""

import asyncio
from contextlib import suppress

from naga_control.ipc.candidate_watch import (
    CandidateBusWatch,
    CandidateWatchBus,
    CandidateWatchError,
)
from naga_control.service.candidate_tasks import join_candidate_task


class CandidateWatchOwner:
    def __init__(self, bus: CandidateWatchBus, watch: CandidateBusWatch) -> None:
        self.bus, self.watch = bus, watch
        self._close_task: asyncio.Task[None] | None = None

    async def close(self) -> None:
        self.watch.retire()
        if self._close_task is None:
            self._close_task = asyncio.create_task(self._close())
            self._close_task.add_done_callback(
                lambda task: None if task.cancelled() else task.exception()
            )
        await join_candidate_task(self._close_task)

    async def _close(self) -> None:
        failed = False
        try:
            await self.watch.stop()
        except (Exception, asyncio.CancelledError):
            failed = True
        try:
            self.bus.disconnect()
        except Exception:
            failed = True
        else:
            # Completion, including a transport error, confirms the bus is closed.
            with suppress(Exception):
                await self.watch.join_disconnect()
        if failed:
            raise CandidateWatchError("Candidate lifecycle connection cleanup failed.") from None
