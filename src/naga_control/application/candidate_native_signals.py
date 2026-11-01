"""Opt-in main-thread OS leases; no asyncio/Qt private signal registry access."""

import signal
import threading
from collections.abc import Callable
from types import FrameType
from typing import cast

from naga_control.ipc.candidate_preflight import (
    CandidateStartupCleanupError,
    CandidateStartupError,
    candidate_process_preflight,
)

type Handler = signal.Handlers | Callable[[int, FrameType | None], None]


class _Lease:
    def __init__(
        self,
        number: signal.Signals,
        dispatch: Callable[[Callable[[], None]], None],
        notify: Callable[[], None],
        previous: Handler,
    ) -> None:
        self.number, self.dispatch, self.notify, self.previous = number, dispatch, notify, previous
        self.active = True
        self.notified = False
        self.released = False
        self.error: CandidateStartupCleanupError | None = None

        def handler(_number: int, _frame: FrameType | None) -> None:
            if self.active and not self.notified:
                self.notified = True  # Bound signal storms to one queued callback per lease.
                try:
                    self.dispatch(self.deliver)
                except Exception:
                    self.error = CandidateStartupCleanupError("Candidate signal dispatch failed.")

        self.handler = handler

    def deliver(self) -> None:
        if self.active and signal.getsignal(self.number) is self.handler:
            self.notify()

    def release(self) -> None:
        self.active = False  # Already queued callbacks become inert before restoration.
        if not self.released:
            self.released = True
            try:
                if signal.getsignal(self.number) is self.handler:
                    signal.signal(self.number, self.previous)
            except Exception:
                self.error = self.error or CandidateStartupCleanupError(
                    "Candidate signal release failed."
                )
        if self.error is not None:
            raise self.error from None


class CandidateNativeSignals:
    """Explicit registrar for CandidateSignalScope / CandidateGuiEmbedding.

    Required dispatch queues onto the owning embedding thread/loop; never run
    resource cleanup in a Python signal handler. Claim/release run on the main
    thread. Custom/ignored/incumbent asyncio handlers are rejected, not replaced.
    Registration changes must be cooperative main-thread operations, not arbitrary
    reentrant handler mutation. No force-exit or wakeup-fd/loop registry mutation.
    Retain the registrar/scope on uncertain release or dispatch failure.
    """

    def __init__(
        self,
        *,
        address: str,
        dispatch: Callable[[Callable[[], None]], None],
        candidate: bool = False,
    ) -> None:
        if candidate is not True:
            raise CandidateStartupError("Native candidate signals require boolean opt-in.")
        self._address, self._dispatch = address, dispatch
        self._leases: dict[signal.Signals, _Lease] = {}

    @staticmethod
    def _main_thread() -> None:
        if threading.current_thread() is not threading.main_thread():
            raise CandidateStartupError("Candidate signal registration requires the main thread.")

    def claim(self, number: signal.Signals, notify: Callable[[], None]) -> Callable[[], None]:
        self._main_thread()
        candidate_process_preflight(self._address)
        if number not in {signal.SIGINT, signal.SIGTERM} or number in self._leases:
            raise CandidateStartupError("Candidate signal registration is unavailable.")
        previous = signal.getsignal(number)
        allowed = signal.default_int_handler if number == signal.SIGINT else signal.SIG_DFL
        if previous is not allowed:
            raise CandidateStartupError("Candidate signal already has an incumbent.")
        lease = _Lease(number, self._dispatch, notify, cast(Handler, previous))
        self._leases[number] = lease  # Retain partial acquisition before mutating the OS registry.
        try:
            signal.signal(number, lease.handler)
        except BaseException:
            lease.release()
            raise CandidateStartupError("Candidate signal acquisition failed.") from None

        def release() -> None:
            self._main_thread()
            lease.release()

        return release
