"""Source-only pairing launcher; never spawn, replace or stop an OpenRazer producer."""

import argparse
import logging
import signal
from collections.abc import Callable, Sequence
from typing import Never, cast

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication

from naga_control.application.candidate_runner_signals import (
    CandidateRunnerSignals,
    candidate_runner_preflight,
)
from naga_control.domain.dock_pairing import PairingTarget
from naga_control.gui.pairing_embedding import PairingGuiEmbedding
from naga_control.ipc.candidate_preflight import CandidateStartupCleanupError, CandidateStartupError


class _Dispatcher(QObject):
    queued = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.active = True
        self.queued.connect(self._deliver, Qt.ConnectionType.QueuedConnection)

    def dispatch(self, callback: Callable[[], None]) -> None:
        if not self.active:
            raise CandidateStartupCleanupError("Pairing signal dispatcher is retired.")
        self.queued.emit(callback)

    @Slot(object)
    def _deliver(self, callback: object) -> None:
        if self.active:
            cast(Callable[[], None], callback)()

    @Slot()
    def pulse(self) -> None:
        pass  # Let Python deliver OS signals while Qt would otherwise wait in C++.


class PairingGuiRunner:
    def __init__(
        self,
        *,
        address: str,
        target: PairingTarget,
        candidate: bool = False,
        pairing: bool = False,
    ) -> None:
        if candidate is not True or pairing is not True:
            raise CandidateStartupError("Pairing launcher requires both boolean opt-ins.")
        self.address, self.target = address, target
        self.app: QApplication | None = None
        self.owner: PairingGuiEmbedding | None = None
        self.signals: CandidateRunnerSignals | None = None
        self.dispatcher: _Dispatcher | None = None
        self.timer: QTimer | None = None
        self.closed = self.quarantined = self._entered = False
        self.error: CandidateStartupError | None = None

    def run(self) -> int:
        if self._entered:
            raise CandidateStartupError("Pairing launcher is one-shot.")
        self._entered = True
        candidate_runner_preflight(self.address)
        if QApplication.instance() is not None:
            raise CandidateStartupError("Pairing launcher requires its own Qt application.")
        self.app = QApplication(["naga-control-pairing-candidate"])
        self.app.setQuitOnLastWindowClosed(False)
        self.dispatcher = _Dispatcher()
        self.signals = CandidateRunnerSignals(
            address=self.address, dispatch=self.dispatcher.dispatch
        )
        self.timer = QTimer(self.dispatcher)
        self.timer.timeout.connect(self.dispatcher.pulse)
        self.timer.start(50)
        try:
            self.owner = PairingGuiEmbedding(
                address=self.address,
                target=self.target,
                candidate=True,
                pairing=True,
            )
            self.owner.finished.connect(self._finished)
            for number in (signal.SIGTERM, signal.SIGINT):
                self.signals.claim(number, self.owner.request_close)
            self.owner.start().show()
        except CandidateStartupCleanupError:
            self._quarantine()
        except Exception:
            self.error = CandidateStartupError("Pairing launcher startup failed.")
            if self.owner is None:
                self._finish()
            else:
                self.owner.request_close()
        while not self.closed:
            self.app.exec()
            if not self.closed and self.owner is not None:
                self.error = self.error or CandidateStartupError(
                    "Qt exited before joined pairing cleanup."
                )
                self.owner.request_close()  # Keep Qt and OS leases alive even on unsolicited quit.
        if self.error is not None:
            raise self.error from None
        return 0

    def _finished(self, clean: bool) -> None:
        if clean and not self.quarantined:
            if self.owner is not None:
                self.error = self.error or self.owner.error
            self._finish()
        else:
            self._quarantine()

    def _finish(self) -> None:
        assert self.signals is not None and self.dispatcher is not None
        try:
            self.signals.close()  # Only after runtime, connection, loop and thread join.
        except Exception:
            self._quarantine()
            return
        self.dispatcher.active = False
        assert self.timer is not None and self.app is not None
        self.timer.stop()
        self.closed = True
        self.app.quit()

    def _quarantine(self) -> None:
        if not self.quarantined:
            self.quarantined = True
            self.error = CandidateStartupCleanupError(
                "Pairing frontend cleanup uncertain; owners retained."
            )
            logging.getLogger(__name__).error(str(self.error))


class _PairingParser(argparse.ArgumentParser):
    def error(self, message: str) -> Never:
        # argparse can echo a serial or private address from a malformed invocation.
        super().error("Invalid pairing arguments. Supply all five explicit options.")


def main(argv: Sequence[str] | None = None) -> int:
    parser = _PairingParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--candidate", action="store_true", required=True)
    parser.add_argument("--pairing", action="store_true", required=True)
    parser.add_argument("--address", required=True)
    parser.add_argument("--producer-owner", required=True)
    parser.add_argument("--dock-serial", required=True)
    args = parser.parse_args(argv)
    try:
        target = PairingTarget(args.producer_owner, args.dock_serial)
        return PairingGuiRunner(
            address=args.address,
            target=target,
            candidate=args.candidate,
            pairing=args.pairing,
        ).run()
    except (CandidateStartupError, ValueError):
        logging.getLogger(__name__).error("Pairing launcher could not start.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
