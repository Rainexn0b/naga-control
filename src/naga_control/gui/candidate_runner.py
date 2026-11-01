"""Explicit source-only Qt runner; keep Qt, worker and signal owners until proof."""

import argparse
import logging
from collections.abc import Callable, Sequence
from typing import cast

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication

from naga_control.application.candidate_runner_signals import (
    CandidateRunnerSignals,
    candidate_runner_preflight,
)
from naga_control.gui.candidate_process import CandidateGuiProcess
from naga_control.ipc.candidate_preflight import CandidateStartupCleanupError, CandidateStartupError


class _Dispatcher(QObject):
    queued = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.active = True
        self.queued.connect(self._deliver, Qt.ConnectionType.QueuedConnection)

    def dispatch(self, callback: Callable[[], None]) -> None:
        if not self.active:
            raise CandidateStartupCleanupError("Candidate Qt dispatcher is retired.")
        self.queued.emit(callback)

    @Slot(object)
    def _deliver(self, callback: object) -> None:
        if self.active:
            cast(Callable[[], None], callback)()

    @Slot()
    def pulse(self) -> None:
        # Enter Python regularly while Qt otherwise blocks in C++; Python OS
        # signal callbacks then run without a global wakeup-fd or signal patch.
        pass


class CandidateGuiRunner:
    """Own a new QApplication only; embedding an existing app uses the process API.

    Default Qt quit-on-last-window is disabled. An unsolicited Qt quit requests
    cleanup and re-enters Qt; failure leaves the worker/app/native signal leases
    owned and pumping, never a clean result. No automatic Connect or activation.
    """

    def __init__(self, *, address: str, candidate: bool = False) -> None:
        if candidate is not True:
            raise CandidateStartupError("Candidate GUI runner requires boolean opt-in.")
        self._address = address
        self._app: QApplication | None = None
        self._owner: CandidateGuiProcess | None = None
        self._signals: CandidateRunnerSignals | None = None
        self._dispatcher: _Dispatcher | None = None
        self._timer: QTimer | None = None
        self._entered = False
        self.closed = False
        self.quarantined = False
        self.error: CandidateStartupError | None = None

    def run(self) -> int:
        if self._entered:
            raise CandidateStartupError("Candidate GUI runner cannot be restarted.")
        self._entered = True
        candidate_runner_preflight(self._address)
        if QApplication.instance() is not None:
            raise CandidateStartupError("Candidate GUI runner requires its own Qt application.")
        self._app = QApplication(["naga-control-candidate"])
        self._app.setQuitOnLastWindowClosed(False)
        self._dispatcher = _Dispatcher()
        self._signals = CandidateRunnerSignals(
            address=self._address, dispatch=self._dispatcher.dispatch
        )
        self._timer = QTimer(self._dispatcher)
        self._timer.timeout.connect(self._dispatcher.pulse)
        self._timer.start(50)
        try:
            self._owner = CandidateGuiProcess(
                address=self._address,
                dispatch_signal=self._dispatcher.dispatch,
                claim_signal=self._signals.claim,
                candidate=True,
            )
            window = self._owner.start()
            self._owner.finished.connect(self._finished)
            window.show()
        except CandidateStartupCleanupError:
            self._quarantine()
        except Exception as primary:
            try:
                if self._owner is not None:
                    self._owner.close()
            except Exception as error:
                if error is not primary:
                    self._quarantine()
            if not self.quarantined:
                self.error = CandidateStartupError("Candidate GUI runner startup failed.")
                self._finish_clean()
        while not self.closed:
            self._app.exec()
            if not self.closed and not self.quarantined:
                self.error = CandidateStartupError(
                    "Candidate Qt loop exited before joined cleanup."
                )
                if self._owner is not None:
                    self._owner.request_close()
        if self.error is not None:
            raise self.error from None
        return 0

    def _finished(self, clean: bool) -> None:
        if clean and not self.quarantined:
            self._finish_clean()
        else:
            self._quarantine()

    def _finish_clean(self) -> None:
        assert self._signals is not None and self._dispatcher is not None
        try:
            self._signals.close()  # GUI worker/resource/thread proof precedes OS lease release.
        except Exception:
            self._quarantine()
            return
        self._dispatcher.active = False
        assert self._timer is not None and self._app is not None
        self._timer.stop()
        self.closed = True
        self._app.quit()

    def _quarantine(self) -> None:
        if not self.quarantined:
            self.quarantined = True
            self.error = CandidateStartupCleanupError(
                "Candidate GUI runner cleanup failed; app and worker retained."
            )
            logging.getLogger(__name__).error(str(self.error))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", action="store_true", required=True)
    parser.add_argument("--address", required=True)
    args = parser.parse_args(argv)
    try:
        return CandidateGuiRunner(address=args.address, candidate=args.candidate).run()
    except CandidateStartupError:
        logging.getLogger(__name__).error("Candidate GUI runner could not start.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
