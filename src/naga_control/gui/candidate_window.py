"""Source-only polling panel. Caller owns its worker and joins presenter.close()."""

from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCloseEvent, QStandardItemModel
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from naga_control.domain.dock_settings import DOCK_POLL_RATES
from naga_control.gui.candidate_model import CandidateModel, can_apply, can_restore
from naga_control.gui.candidate_presenter import CandidateAction, CandidatePresenter
from naga_control.gui.worker import CoroFactory, Runner


class CandidateWindow(QWidget):
    changed = Signal()
    finished = Signal(bool)
    cleanup_failed = Signal()

    def __init__(self, presenter: CandidatePresenter, model: CandidateModel, run: Runner) -> None:
        super().__init__()
        self._presenter, self._model, self._run = presenter, model, run
        self._shown = model.state
        self._queued = 0
        self._disconnecting = False
        self._closed = False
        self.changed.connect(self._render, Qt.ConnectionType.QueuedConnection)
        self.finished.connect(self._finish, Qt.ConnectionType.QueuedConnection)
        self._remove_listener = model.listen(self.changed.emit)
        self.setWindowTitle("Naga Control - source-only dock settings candidate")
        layout = QVBoxLayout(self)
        warning = QLabel(
            "Not activated or hardware-accepted. Connect only to an explicitly managed candidate. No automatic route selection, writes or restore."
        )
        warning.setWordWrap(True)
        layout.addWidget(warning)
        controls = QHBoxLayout()
        self.connect_button = QPushButton("Connect")
        self.disconnect_button = QPushButton("Disconnect")
        self.refresh_button = QPushButton("Refresh snapshot")
        for button in (self.connect_button, self.disconnect_button, self.refresh_button):
            controls.addWidget(button)
        layout.addLayout(controls)
        self.route_box = QComboBox()
        self.route_box.addItem("Direct (normal input/mode gates)", "direct")
        self.route_box.addItem("Dock settings only", "dock_settings")
        self.route_box.setCurrentIndex(-1)
        self.select_button = QPushButton("Select route explicitly")
        self.rate_box = QComboBox()
        for rate in DOCK_POLL_RATES:
            self.rate_box.addItem(f"{rate} Hz", rate)
        self.rate_box.setCurrentIndex(-1)
        self.apply_button = QPushButton("Apply selected rate")
        self.read_button = QPushButton("Read observed polling")
        self.state_button = QPushButton("Query requested intent")
        self.restore_button = QPushButton("Restore requested polling explicitly")
        self.export_button = QPushButton("Export cached requested TOML")
        self.mode_button = QPushButton("Mode control not exposed")
        self.mode_button.setEnabled(False)
        form = QFormLayout()
        self.status_label, self.requested_label, self.observed_label = QLabel(), QLabel(), QLabel()
        self.pending_label, self.persisted_label = QLabel(), QLabel()
        self.persisted_label.setToolTip(
            "Remembered OpenRazer intent persistence, not file freshness or hardware confirmation."
        )
        for name, widget in (
            ("Route / readiness", self.status_label),
            ("Requested", self.requested_label),
            ("Observed", self.observed_label),
            ("Pending", self.pending_label),
            ("Requested persisted", self.persisted_label),
            ("Choose route", self.route_box),
            ("", self.select_button),
            ("Draft rate", self.rate_box),
            ("", self.apply_button),
        ):
            form.addRow(name, widget)
        layout.addLayout(form)
        for button in (
            self.read_button,
            self.state_button,
            self.restore_button,
            self.export_button,
            self.mode_button,
        ):
            layout.addWidget(button)
        self.remapping_label = QLabel(
            "Dock remapping unsupported. Direct input readiness is not exposed here."
        )
        self.remapping_label.setWordWrap(True)
        layout.addWidget(self.remapping_label)
        self.document_box = QTextEdit()
        self.document_box.setReadOnly(True)
        layout.addWidget(self.document_box)
        self.message_label = QLabel()
        self.message_label.setTextFormat(Qt.TextFormat.PlainText)
        self.message_label.setWordWrap(True)
        layout.addWidget(self.message_label)
        self.connect_button.clicked.connect(lambda: self._queue(self._presenter.connect))
        self.disconnect_button.clicked.connect(
            lambda: self._queue(self._presenter.disconnect, interrupt=True)
        )
        self.refresh_button.clicked.connect(lambda: self._request("refresh"))
        self.select_button.clicked.connect(
            lambda: self._request("select", self.route_box.currentData())
        )
        self.apply_button.clicked.connect(
            lambda: self._request("apply", self.rate_box.currentData())
        )
        self.read_button.clicked.connect(lambda: self._request("read"))
        self.state_button.clicked.connect(lambda: self._request("state"))
        self.restore_button.clicked.connect(lambda: self._request("restore"))
        self.export_button.clicked.connect(lambda: self._request("export"))
        self.rate_box.currentIndexChanged.connect(self._update_actions)
        self.route_box.currentIndexChanged.connect(self._update_actions)
        self._render()  # Construction renders only; it never schedules a connection.

    def _request(self, action: CandidateAction, value: object = None) -> None:
        token = self._shown.token  # Capture the displayed epoch, not a future worker refresh.
        self._queue(lambda: self._presenter.request(token, action, value))

    def _queue(self, factory: CoroFactory, *, interrupt: bool = False) -> None:
        if self._closed or (self._disconnecting if interrupt else self._queued):
            return
        self._queued += 1
        if interrupt:
            self._disconnecting = True
        self._update_actions()

        async def invoke() -> None:
            try:
                await factory()
            finally:
                self.finished.emit(interrupt)

        try:
            self._run(invoke)
        except Exception:
            self._queued -= 1
            if interrupt:
                self._disconnecting = False
            self.message_label.setText("Candidate worker is unavailable.")
            self._update_actions()

    def _finish(self, interrupt: bool) -> None:
        self._queued -= 1
        if interrupt:
            self._disconnecting = False
        self._render()

    def _render(self) -> None:
        if self._closed:
            return
        state = self._model.state
        if state.token != self._shown.token:
            self.rate_box.setCurrentIndex(-1)  # Never carry a draft into a replacement route/owner.
        self._shown = state
        view = state.view
        dock = None if view is None else view.dock
        polling = None if dock is None else dock.polling
        self.status_label.setText(
            "unknown" if view is None else f"{view.route or 'unselected'} / {view.status}"
        )
        self.requested_label.setText(
            "unknown / unqueried"
            if polling is None or polling.requested is None
            else f"{polling.requested} Hz (revision {polling.revision})"
        )
        self.observed_label.setText(
            "unknown"
            if polling is None
            else (
                f"unknown ({polling.observation_status})"
                if polling.observed is None
                else f"{polling.observed} Hz ({polling.observation_status})"
            )
        )
        self.pending_label.setText("unknown" if polling is None else str(polling.pending).lower())
        self.persisted_label.setText(
            "unknown" if polling is None else str(polling.requested_persisted).lower()
        )
        self.document_box.setPlainText(state.document or "")
        self.message_label.setText(state.message)
        rates = () if dock is None else dock.supported_poll_rates
        items = self.rate_box.model()
        assert isinstance(items, QStandardItemModel)
        for index, rate in enumerate(DOCK_POLL_RATES):
            item = items.item(index)
            assert item is not None
            item.setEnabled(rate in rates)
        self._update_actions()

    def _update_actions(self) -> None:
        state = self._shown
        idle = not self._closed and not self._queued and not state.busy
        view = state.view
        dock = None if view is None else view.dock
        self.connect_button.setEnabled(idle and not state.connected)
        self.disconnect_button.setEnabled(
            not self._closed and not self._disconnecting and state.connected
        )
        self.refresh_button.setEnabled(idle and state.connected)
        self.route_box.setEnabled(idle and view is not None)
        self.select_button.setEnabled(
            idle and view is not None and self.route_box.currentIndex() >= 0
        )
        self.rate_box.setEnabled(idle and dock is not None and dock.settings_available)
        self.apply_button.setEnabled(idle and can_apply(view, self.rate_box.currentData()))
        self.read_button.setEnabled(idle and dock is not None)
        self.state_button.setEnabled(idle and dock is not None)
        self.restore_button.setEnabled(idle and can_restore(view))
        self.export_button.setEnabled(idle and state.connected)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._closed:
            super().closeEvent(event)
            return
        self._closed = True
        self._remove_listener()
        self._shown = replace(self._shown, view=None, document=None)
        try:
            self._run(self._presenter.close)  # Disconnect only; never PrepareShutdown/Exit.
        except Exception:
            self.cleanup_failed.emit()  # Embedding owner must retain/join the presenter.
        super().closeEvent(event)
