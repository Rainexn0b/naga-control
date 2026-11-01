"""Candidate-only Qt process composition, with native cleanup on its worker loop."""

import asyncio
from collections.abc import Callable

from naga_control.application.candidate_native_signals import CandidateNativeSignals
from naga_control.application.candidate_signals import SignalClaim
from naga_control.gui.candidate_embedding import CandidateGuiEmbedding
from naga_control.gui.candidate_model import CandidateModel
from naga_control.gui.candidate_runtime import CandidateGuiRuntime
from naga_control.ipc.candidate_native_bus import CandidateNativeBuses
from naga_control.ipc.candidate_preflight import (
    CandidateSession,
    CandidateStartupCleanupError,
    CandidateStartupError,
    candidate_process_preflight,
)


class CandidateNativeGuiRuntime(CandidateGuiRuntime):
    """Existing completion-only close task also owns the retained native factory."""

    def __init__(
        self, model: CandidateModel, session: CandidateSession, *, native: CandidateNativeBuses
    ) -> None:
        self._native = native
        super().__init__(model, session, connect=native.connect)

    async def _close(self) -> None:
        failed = False
        try:
            await super()._close()  # Presenter, pending acquisitions, connector and GUI bus first.
        except (Exception, asyncio.CancelledError):
            failed = True
        try:
            await self._native.close()  # Even if the consumer consumed a descriptor-loss error.
        except (Exception, asyncio.CancelledError):
            failed = True
        if failed:
            raise CandidateStartupCleanupError(
                "Candidate native GUI cleanup failed; ownership retained."
            ) from None


class CandidateGuiProcess(CandidateGuiEmbedding):
    """Caller owns QApplication/Qt dispatcher and pumps until finished(True).

    Construction/start/show never connect. The required signal dispatcher queues
    to Qt's owning main thread; no OS signal handler runs cleanup directly. The
    embedding retains factory, registrar, runtime, worker and conditional signal
    leases on uncertainty. No entry point, default launcher or automatic connect.
    """

    def __init__(
        self,
        *,
        address: str,
        dispatch_signal: Callable[[Callable[[], None]], None],
        claim_signal: SignalClaim | None = None,
        candidate: bool = False,
    ) -> None:
        if candidate is not True:
            raise CandidateStartupError("Candidate GUI process requires boolean opt-in.")
        self._native = CandidateNativeBuses(address=address, candidate=True)
        self._registrar = CandidateNativeSignals(
            address=address, dispatch=dispatch_signal, candidate=True
        )
        super().__init__(
            address=address,
            connect=self._native.connect,
            claim_signal=self._registrar.claim if claim_signal is None else claim_signal,
            candidate=True,
        )

    async def _initialize(self) -> CandidateGuiRuntime:
        session = candidate_process_preflight(self._address)
        if session != self._session:
            raise CandidateStartupError("Candidate GUI process session changed.")
        return CandidateNativeGuiRuntime(self.model, session, native=self._native)
