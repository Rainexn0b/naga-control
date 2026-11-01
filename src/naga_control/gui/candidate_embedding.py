"""Explicit Qt embedding with a retained worker; no QApplication/CLI defaults."""

import threading
from collections.abc import Awaitable, Callable
from contextlib import suppress

from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QApplication

from naga_control.application.candidate_signals import CandidateSignalScope, SignalClaim
from naga_control.gui.candidate_model import CandidateModel
from naga_control.gui.candidate_runtime import CandidateGuiRuntime
from naga_control.gui.candidate_window import CandidateWindow
from naga_control.gui.candidate_worker import CandidateGuiPendingError, CandidateGuiWorker
from naga_control.gui.worker import CoroFactory, Runner
from naga_control.ipc.candidate_gui_bus import ConnectedCandidateGuiBus
from naga_control.ipc.candidate_preflight import (
    CandidateSession,
    CandidateStartupCleanupError,
    CandidateStartupError,
    candidate_process_preflight,
)


class _EmbeddedWindow(CandidateWindow):
    def __init__(
        self,
        runtime: CandidateGuiRuntime,
        model: CandidateModel,
        run: Runner,
        request_close: Callable[[], None],
    ) -> None:
        super().__init__(runtime.presenter, model, run)
        self._request_close = request_close
        self._joined = False

    def closeEvent(self, event: QCloseEvent) -> None:
        super().closeEvent(event)  # Detach model and retire presenter, never stop the service.
        if not self._joined:
            self.setEnabled(False)
            self.status_label.setText("closing / no hardware authority")
            self.requested_label.setText("unknown")
            self.observed_label.setText("unknown")
            self.pending_label.setText("unknown")
            self.persisted_label.setText("unknown")
            self.document_box.clear()
            event.ignore()  # Keep Qt/owner alive until resource AND thread joins succeed.
            self._request_close()

    def joined_close(self) -> None:
        self._joined = True
        self.close()


class CandidateGuiEmbedding(QObject):
    """Caller owns QApplication and pumps Qt until finished(True), not merely close.

    Constructor is inert. Required connected-bus factory owns pre-transfer
    failure; required signal registrar supplies conditional-release leases.
    Retain this object, window, factory and worker on failure. No force-exit,
    service start/stop, fallback connection, automatic connect or replay exists.
    """

    finished = Signal(bool)
    cleanup_failed = Signal()
    _completed = Signal()
    _command_error = Signal()

    def __init__(
        self,
        *,
        address: str,
        connect: Callable[[str], Awaitable[ConnectedCandidateGuiBus]],
        claim_signal: SignalClaim,
        candidate: bool = False,
    ) -> None:
        if candidate is not True:
            raise CandidateStartupError("Candidate GUI requires explicit boolean opt-in.")
        super().__init__()
        self._thread = threading.get_ident()
        self._address, self._connect = address, connect
        self._signals = CandidateSignalScope(claim=claim_signal, request_stop=self.request_close)
        self._session: CandidateSession | None = None
        self.model = CandidateModel()
        self.window: _EmbeddedWindow | None = None
        self._worker: CandidateGuiWorker[CandidateGuiRuntime] | None = None
        self._entered = False
        self._closing = False
        self._finished = False
        self._error: CandidateStartupError | None = None
        self._completed.connect(self._settle, Qt.ConnectionType.QueuedConnection)
        self._command_error.connect(self._show_command_error, Qt.ConnectionType.QueuedConnection)

    def _check_thread(self) -> None:
        if threading.get_ident() != self._thread:
            raise CandidateStartupError("Candidate GUI belongs to another thread.")

    def start(self, timeout: float = 5) -> CandidateWindow:
        self._check_thread()
        if self._entered or self._closing:
            raise CandidateStartupError("Candidate GUI cannot be restarted.")
        self._entered = True
        try:
            self._session = candidate_process_preflight(self._address)
            app = QApplication.instance()
            if app is None or QThread.currentThread() != app.thread():
                raise CandidateStartupError(
                    "Candidate GUI requires its owning Qt application thread."
                )
            self._signals.start()
            if self._closing:
                raise CandidateStartupError("Candidate GUI startup was retired.")
            self._worker = CandidateGuiWorker(self._initialize)
            runtime = self._worker.start(timeout)
            if self._closing:
                raise CandidateStartupError("Candidate GUI startup was retired.")
            self.window = _EmbeddedWindow(runtime, self.model, self.run, self._begin_close)
            return self.window  # No show, event loop, connection or snapshot query.
        except Exception:
            self._closing = True
            failed = False
            if self._worker is not None:
                try:
                    self._worker.close(timeout)
                except Exception:
                    failed = True
            try:
                self._signals.close()
            except Exception:
                failed = True
            self._error = (
                CandidateStartupCleanupError(
                    "Candidate GUI startup cleanup failed; ownership retained."
                )
                if failed
                else CandidateStartupError("Candidate GUI startup failed.")
            )
            raise self._error from None

    async def _initialize(self) -> CandidateGuiRuntime:
        session = candidate_process_preflight(self._address)
        if session != self._session:
            raise CandidateStartupError("Candidate GUI process session changed.")
        return CandidateGuiRuntime(self.model, session, connect=self._connect)

    def run(self, factory: CoroFactory) -> None:
        self._check_thread()
        worker = self._worker
        if self._closing or worker is None:
            raise CandidateStartupError("Candidate GUI command admission is retired.")
        future = worker.submit(factory)
        future.add_done_callback(
            lambda result: self._command_error.emit() if result.exception() is not None else None
        )

    def request_close(self) -> None:
        self._check_thread()
        if self._closing:
            return
        if self.window is not None:
            self.window.close()
        self._begin_close()

    def _begin_close(self) -> None:
        self._check_thread()
        if self._closing:
            return
        self._closing = True
        if self._worker is not None:
            self._worker.request_close().add_done_callback(lambda _result: self._completed.emit())

    def close(self, timeout: float = 5) -> None:
        """Explicit blocking join; GUI-close events instead settle via queued notification."""
        self._check_thread()
        self.request_close()
        self._finish(timeout)
        if self._error is not None:
            raise self._error from None

    @Slot()
    def _settle(self) -> None:
        with suppress(CandidateGuiPendingError):
            self._finish(5)

    def _finish(self, timeout: float) -> None:
        if self._finished:
            return
        failed = False
        if self._worker is not None:
            try:
                self._worker.close(timeout)
            except CandidateGuiPendingError:
                if self.window is not None:
                    self.window.message_label.setText(
                        "Cleanup is still pending; owner/worker retained."
                    )
                raise
            except Exception:
                failed = True
        try:
            self._signals.close()
        except Exception:
            failed = True
        self._finished = True
        if failed or self._error is not None:
            self._error = self._error or CandidateStartupCleanupError(
                "Candidate GUI cleanup failed; retain the owner for recovery."
            )
            if self.window is not None:
                self.window.message_label.setText(
                    "Cleanup failed or pending; owner/worker retained. Do not force exit."
                )
            self.cleanup_failed.emit()
            self.finished.emit(False)
        else:
            if self.window is not None:
                self.window.joined_close()
            self.finished.emit(True)

    @Slot()
    def _show_command_error(self) -> None:
        if self.window is not None and not self._closing:
            self.window.message_label.setText("Candidate GUI request failed; reconnect explicitly.")
