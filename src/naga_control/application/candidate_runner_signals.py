"""Runner-owned native leases outlive borrowed process scopes on uncertainty."""

import asyncio
import signal
import threading
from collections.abc import Callable

from naga_control.application.candidate_native_signals import CandidateNativeSignals
from naga_control.ipc.candidate_preflight import (
    CandidateStartupCleanupError,
    CandidateStartupError,
    candidate_process_preflight,
)


def candidate_runner_preflight(address: str) -> None:
    """No default-loop lookup/creation, no incumbent loop or signal replacement."""
    candidate_process_preflight(address)
    if threading.current_thread() is not threading.main_thread():
        raise CandidateStartupError("Candidate runner requires the main thread.")
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return
    raise CandidateStartupError("Candidate runner cannot replace a running event loop.")


class CandidateRunnerSignals:
    """Native registrar owns OS leases; process receives revocable logical leases.

    Closing a process scope disables its deliveries, NOT the native handlers.
    Only the runner releases those after consumer/factory/loop cleanup proof.
    Thus failed cleanup cannot restore default SIGTERM and make another ordinary
    stop request an accidental force-exit. No guarantee against SIGKILL, a new
    incumbent, external quit or dispatcher/OS failure is implied.
    """

    def __init__(self, *, address: str, dispatch: Callable[[Callable[[], None]], None]) -> None:
        self._native = CandidateNativeSignals(address=address, dispatch=dispatch, candidate=True)
        self._releases: list[Callable[[], None]] = []
        self._numbers: set[signal.Signals] = set()
        self._retired = False
        self._error: CandidateStartupCleanupError | None = None

    def claim(self, number: signal.Signals, notify: Callable[[], None]) -> Callable[[], None]:
        if self._retired or number in self._numbers:
            raise CandidateStartupError("Candidate runner signal admission is retired.")
        self._numbers.add(number)
        active = True

        def deliver() -> None:
            if active and not self._retired:
                notify()

        try:
            self._releases.append(self._native.claim(number, deliver))
        except CandidateStartupCleanupError:
            self._error = CandidateStartupCleanupError(
                "Candidate runner signal acquisition cleanup failed; ownership retained."
            )
            raise self._error from None

        def release() -> None:
            nonlocal active
            active = False

        return release

    def close(self) -> None:
        if not self._retired:
            self._retired = True
            for release in reversed(self._releases):
                try:
                    release()
                except Exception:
                    self._error = self._error or CandidateStartupCleanupError(
                        "Candidate runner signal cleanup failed; ownership retained."
                    )
        if self._error is not None:
            raise self._error from None
