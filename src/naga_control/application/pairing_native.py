"""Source-only frontend lifetime. The separately managed producer is never stopped."""

import asyncio

from naga_control.adapters.openrazer.pairing import OpenRazerPairing
from naga_control.application.pairing import PairingController, PairingModel
from naga_control.domain.dock_pairing import PairingTarget
from naga_control.ipc.candidate_gui_bus import CandidateGuiBuses
from naga_control.ipc.candidate_native_bus import CandidateNativeBuses
from naga_control.ipc.candidate_preflight import (
    CandidateStartupCleanupError,
    candidate_process_preflight,
)
from naga_control.service.candidate_tasks import join_candidate_task


class PairingNativeRuntime:
    def __init__(self, address: str, target: PairingTarget, model: PairingModel) -> None:
        session = candidate_process_preflight(address)
        self._native = CandidateNativeBuses(address=address, candidate=True)
        self._buses = CandidateGuiBuses(session, connect=self._native.connect)
        port = OpenRazerPairing(
            target,
            bus_factory=self._buses.open,
            invalidated=lambda: self.controller.invalidate(),
        )
        self.controller = PairingController(model, port)
        self._closing: asyncio.Task[None] | None = None

    async def close(self) -> None:
        if self._closing is None:
            self._closing = asyncio.create_task(self._close())
            self._closing.add_done_callback(
                lambda task: None if task.cancelled() else task.exception()
            )
        await join_candidate_task(self._closing)

    async def _close(self) -> None:
        failed = False
        for cleanup in (self.controller.close, self._buses.close, self._native.close):
            try:
                await cleanup()
            except (Exception, asyncio.CancelledError):
                failed = True
        if failed:
            raise CandidateStartupCleanupError(
                "Pairing frontend cleanup failed; ownership retained."
            )
