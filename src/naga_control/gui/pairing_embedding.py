"""Explicit Qt owner: retain window/runtime/loop until nonblocking joined cleanup."""

from collections.abc import Awaitable, Callable
from typing import Protocol

from PySide6.QtCore import QObject, QThread, QTimer, Signal
from PySide6.QtWidgets import QApplication

from naga_control.application.pairing import PairingController, PairingModel
from naga_control.application.pairing_native import PairingNativeRuntime
from naga_control.domain.dock_pairing import PairingTarget
from naga_control.gui.pairing_window import PairingWindow
from naga_control.gui.pairing_worker import PairingLifetime, PairingWorker
from naga_control.gui.worker import CoroFactory
from naga_control.ipc.candidate_preflight import (
    CandidateStartupCleanupError,
    CandidateStartupError,
    candidate_process_preflight,
)


class PairingRuntime(PairingLifetime, Protocol):
    @property
    def controller(self) -> PairingController: ...


class PairingGuiEmbedding(QObject):
    finished = Signal(bool)

    def __init__(
        self,
        *,
        address: str,
        target: PairingTarget,
        candidate: bool = False,
        pairing: bool = False,
        initialize: Callable[[PairingModel], Awaitable[PairingRuntime]] | None = None,
    ) -> None:
        super().__init__()
        app = QApplication.instance()
        if (
            candidate is not True
            or pairing is not True
            or not isinstance(app, QApplication)
            or QThread.currentThread() != app.thread()
        ):
            raise CandidateStartupError(
                "Pairing embedding requires Qt main-thread and both opt-ins."
            )
        self.model = PairingModel()
        self._address = address

        async def native(model: PairingModel) -> PairingRuntime:
            return PairingNativeRuntime(address, target, model)

        factory = native if initialize is None else initialize
        self.worker = PairingWorker(lambda: factory(self.model))
        self.window = PairingWindow(self.model, self._submit, self.request_close)
        self.runtime: PairingRuntime | None = None
        self.closed = self.quarantined = self._entered = self._closing = False
        self.error: CandidateStartupError | None = None
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._poll)
        self._ready = None

    def start(self) -> PairingWindow:
        if self._entered:
            raise CandidateStartupError("Pairing embedding is one-shot.")
        candidate_process_preflight(self._address)
        self._entered = True
        self._ready = self.worker.start()
        self._timer.start(20)
        return self.window  # Construction/start/show never connects to a producer.

    def _submit(self, factory: CoroFactory) -> None:
        self.worker.submit(factory)

    def request_close(self) -> None:
        if not self._closing:
            self._closing = True
            self.window.close()  # Ignored until joined; fences all GUI admission now.
            self.worker.request_close()
            self._timer.start(20)

    def _poll(self) -> None:
        if self._ready is not None and self._ready.done():
            ready, self._ready = self._ready, None
            try:
                self.runtime = ready.result()
                if not self._closing:
                    self.window.ready(self.runtime.controller)
            except Exception:
                self.error = CandidateStartupError("Pairing frontend initialization failed.")
                self.request_close()
        if not self._closing or self.quarantined:
            return
        try:
            joined = self.worker.joined()
        except Exception:
            self.quarantined = True
            self.error = CandidateStartupCleanupError(
                "Pairing cleanup failed; frontend ownership retained."
            )
            self.window.message.setText(str(self.error))
            self._timer.stop()
            self.finished.emit(False)
            return
        if joined:
            self.closed = True
            self._timer.stop()
            self.window.joined_close()
            self.finished.emit(True)
