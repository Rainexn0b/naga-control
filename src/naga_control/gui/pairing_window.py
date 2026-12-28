"""Source-only initial-pairing wizard: render snapshots and emit captured intent."""

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from naga_control.application.pairing import PairingController, PairingModel
from naga_control.domain.dock_pairing import PairingAction
from naga_control.gui.worker import CoroFactory, Runner


class PairingWindow(QWidget):
    changed = Signal()
    completed = Signal(bool)

    def __init__(self, model: PairingModel, run: Runner, request_close: Callable[[], None]) -> None:
        super().__init__()
        self._model, self._run, self._request_close = model, run, request_close
        self._controller: PairingController | None = None
        self._ordinary = self._cancelling = self._closing = self._joined = False
        self._shown = model.view
        self._choices: object = None
        self.changed.connect(self._render, Qt.ConnectionType.QueuedConnection)
        self.completed.connect(self._completed, Qt.ConnectionType.QueuedConnection)
        self._remove_listener = model.listen(self.changed.emit)
        self.setWindowTitle("Naga Control - source-only initial dock pairing")
        layout = QVBoxLayout(self)
        self.warning = QLabel(
            "Experimental, not hardware-accepted. Empty Dock Pro only. Use a separate keyboard: "
            "scanning may interrupt input for about ten seconds. Disconnect wired/original receivers. "
            "Discovery lists model PIDs, not unique mice. Original-receiver recovery is unvalidated."
        )
        self.warning.setWordWrap(True)
        layout.addWidget(self.warning)
        self.connect_button = QPushButton("Connect to explicit managed owner")
        self.refresh_button = QPushButton("Check readiness (no scan)")
        self.status_button = QPushButton("Cached status")
        row = QHBoxLayout()
        for button in (self.connect_button, self.refresh_button, self.status_button):
            row.addWidget(button)
        layout.addLayout(row)
        self.interruption = QCheckBox(
            "I have a separate keyboard and accept scan input interruption."
        )
        self.scan_button = QPushButton("Scan once")
        self.candidates = QComboBox()
        self.isolation = QCheckBox(
            "Only my intended Naga is in pairing mode nearby (PID is not unique identity)."
        )
        self.pair_button = QPushButton("Confirm initial pairing of selected Naga once")
        self.reconcile_button = QPushButton("Reconcile explicitly (read-only, no retry)")
        self.cancel_button = QPushButton("Cancel locally (cannot abort USB or roll back)")
        self.close_button = QPushButton("Close frontend")
        self.status = QLabel("Not connected")
        self.message = QLabel(model.view.message)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        for widget in (
            self.interruption,
            self.scan_button,
            self.candidates,
            self.isolation,
            self.pair_button,
            self.reconcile_button,
            self.cancel_button,
            self.status,
            self.message,
            self.close_button,
        ):
            layout.addWidget(widget)
        self.connect_button.clicked.connect(self._connect)
        self.refresh_button.clicked.connect(lambda: self._request("refresh"))
        self.status_button.clicked.connect(lambda: self._request("status"))
        self.scan_button.clicked.connect(lambda: self._request("scan"))
        self.pair_button.clicked.connect(lambda: self._request("pair"))
        self.reconcile_button.clicked.connect(lambda: self._request("reconcile"))
        self.cancel_button.clicked.connect(self._cancel)
        self.close_button.clicked.connect(self.close)
        self.interruption.toggled.connect(self._actions)
        self.isolation.toggled.connect(self._actions)
        self.candidates.currentIndexChanged.connect(self._actions)
        self._render()

    def ready(self, controller: PairingController) -> None:
        self._controller = controller
        self._actions()

    def _connect(self) -> None:
        if self._controller is not None:
            self._queue(self._controller.connect)

    def _request(self, action: PairingAction) -> None:
        controller = self._controller
        if controller is None:
            return
        token = self._shown.token
        ack = self.interruption.isChecked() if action == "scan" else self.isolation.isChecked()
        selected = self.candidates.currentIndex() >= 0 and self.candidates.currentData() == 0xE8
        self._queue(lambda: controller.request(token, action, acknowledged=ack, selected=selected))

    def _cancel(self) -> None:
        if self._controller is not None:
            self._queue(self._controller.cancel, interrupt=True)

    def _queue(self, factory: CoroFactory, *, interrupt: bool = False) -> None:
        if self._closing or (self._cancelling if interrupt else self._ordinary):
            return
        if interrupt:
            self._cancelling = True
        else:
            self._ordinary = True
        self._actions()

        async def invoke() -> object:
            try:
                return await factory()
            finally:
                self.completed.emit(interrupt)

        try:
            self._run(invoke)
        except Exception:
            self._completed(interrupt)
            self.message.setText("Pairing worker is unavailable.")

    def _completed(self, interrupt: bool) -> None:
        if interrupt:
            self._cancelling = False
        else:
            self._ordinary = False
        self._render()

    def _render(self) -> None:
        if self._joined:
            return
        view = self._model.view
        state = view.state
        choices = (view.token, () if state is None else state.candidates)
        if choices != self._choices:
            self._choices = choices
            self.candidates.clear()
            for pid in () if state is None else state.candidates:
                self.candidates.addItem(
                    "Naga V3 Pro model (00e8)" if pid == 0xE8 else f"Unsupported model {pid:04x}",
                    pid,
                )
            self.candidates.setCurrentIndex(-1)
            self.isolation.setChecked(False)
            self.interruption.setChecked(False)
        self._shown = view
        self.status.setText(
            "No current authority"
            if state is None
            else f"{state.phase} / backend busy: {state.busy}"
        )
        self.message.setText(view.message)
        self._actions()

    def _actions(self) -> None:
        view, controller = self._shown, self._controller
        state = view.state
        idle = (
            controller is not None
            and not self._closing
            and not self._ordinary
            and not self._cancelling
            and not view.working
            and not view.cancelling
        )
        backend_idle = idle and state is not None and not state.busy
        self.connect_button.setEnabled(idle and view.session == 0)
        self.refresh_button.setEnabled(backend_idle and view.connected)
        self.status_button.setEnabled(idle and view.connected)
        self.scan_button.setEnabled(
            backend_idle
            and state is not None
            and state.phase == "idle"
            and self.interruption.isChecked()
        )
        eligible = backend_idle and view.pair_ready
        self.candidates.setEnabled(eligible)
        self.isolation.setEnabled(eligible)
        self.pair_button.setEnabled(
            bool(
                eligible
                and self.candidates.currentIndex() >= 0
                and self.candidates.currentData() == 0xE8
                and self.isolation.isChecked()
            )
        )
        self.reconcile_button.setEnabled(backend_idle and view.connected)
        self.cancel_button.setEnabled(
            not self._closing
            and not self._cancelling
            and view.connected
            and state is not None
            and state.phase != "verified"
        )

    def joined_close(self) -> None:
        self._joined = True
        self._remove_listener()
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._joined:
            super().closeEvent(event)
            return
        event.ignore()
        if not self._closing:
            self._closing = True
            self.setEnabled(False)
            self.message.setText(
                "Closing waits for entered work; it does not abort firmware or stop OpenRazer."
            )
            self._request_close()
