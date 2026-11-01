"""Explicit process signal leases; no default/global signal-handler mutation."""

import signal
from collections.abc import Callable

from naga_control.ipc.candidate_preflight import CandidateStartupCleanupError, CandidateStartupError

type SignalClaim = Callable[[signal.Signals, Callable[[], None]], Callable[[], None]]


class CandidateSignalScope:
    """Borrow a registrar, own two returned conditional-release leases.

    Registrar must reject an incumbent, own partial failure before transfer,
    deliver callbacks on the embedding thread/loop, and release ONLY its own
    token (never overwrite a replacement handler). No native registrar default.
    """

    def __init__(self, *, claim: SignalClaim, request_stop: Callable[[], None]) -> None:
        self._claim, self._request_stop = claim, request_stop
        self._releases: list[Callable[[], None]] = []
        self._entered = False
        self._retired = False
        self._notified = False
        self._error: CandidateStartupCleanupError | None = None

    def start(self) -> None:
        if self._entered or self._retired:
            raise CandidateStartupError("Candidate signal scope is retired.")
        self._entered = True
        try:
            for number in (signal.SIGINT, signal.SIGTERM):
                self._releases.append(self._claim(number, self._notify))
        except Exception as error:
            if isinstance(error, CandidateStartupCleanupError):
                self._error = CandidateStartupCleanupError(
                    "Candidate signal acquisition cleanup failed; ownership retained."
                )
            self.close()
            raise CandidateStartupError("Candidate signal acquisition failed.") from None

    def _notify(self) -> None:
        if not self._retired and not self._notified:
            self._notified = True
            self._request_stop()  # Admission closes before control returns to the dispatcher.

    def close(self) -> None:
        if not self._retired:
            self._retired = True
            for release in reversed(self._releases):
                try:
                    release()
                except Exception:
                    if self._error is None:
                        self._error = CandidateStartupCleanupError(
                            "Candidate signal cleanup failed; ownership retained."
                        )
        if self._error is not None:
            raise self._error from None
