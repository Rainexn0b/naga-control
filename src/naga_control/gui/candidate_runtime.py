"""Qt-free GUI lifetime: presenter acquisition first, connector/bus cleanup next."""

import asyncio
from collections.abc import Awaitable, Callable

from naga_control.gui.candidate_connection import CandidateGuiConnector
from naga_control.gui.candidate_model import CandidateModel
from naga_control.gui.candidate_presenter import CandidatePresenter
from naga_control.ipc.candidate_gui_bus import CandidateGuiBuses, ConnectedCandidateGuiBus
from naga_control.ipc.candidate_preflight import (
    CandidateSession,
    CandidateStartupCleanupError,
    CandidateStartupError,
)


class CandidateGuiRuntime:
    """Construct on the owned worker loop; construction never connects a client."""

    def __init__(
        self,
        model: CandidateModel,
        session: CandidateSession,
        *,
        connect: Callable[[str], Awaitable[ConnectedCandidateGuiBus]],
    ) -> None:
        self._loop = asyncio.get_running_loop()
        self._buses = CandidateGuiBuses(session, connect=connect)
        self._connector = CandidateGuiConnector(bus_factory=self._buses.open)
        self.presenter = CandidatePresenter(model, open_client=self._connector.open)
        self._close_task: asyncio.Task[None] | None = None
        self._close_done = asyncio.Event()

    async def close(self) -> None:
        if asyncio.get_running_loop() is not self._loop:
            raise CandidateStartupError("Candidate GUI runtime belongs to another event loop.")
        if self._close_task is None:
            self._close_task = asyncio.create_task(self._close())
            self._close_task.add_done_callback(self._completed)
        # Completion-only GUI waiters cannot cancel cleanup or own its exception.
        await self._close_done.wait()
        self._close_task.result()

    def _completed(self, task: asyncio.Task[None]) -> None:
        if not task.cancelled():
            task.exception()
        self._close_done.set()

    async def _close(self) -> None:
        failed = False
        for stop in (self.presenter.close, self._connector.close, self._buses.close):
            try:
                await stop()
            except (Exception, asyncio.CancelledError):
                failed = True
        if failed:
            raise CandidateStartupCleanupError(
                "Candidate GUI cleanup failed; ownership retained."
            ) from None
