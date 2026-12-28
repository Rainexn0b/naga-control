"""Connection summary with optional service diagnostics and safe actions."""

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFormLayout, QGroupBox, QLabel, QPushButton, QVBoxLayout, QWidget

from naga_control.gui.models import ServiceModel, ServiceSnapshotView
from naga_control.gui.presenter import GuiPresenter
from naga_control.gui.profile_mode_view import DEVICE_MODE_HELP, device_mode_view, openrazer_notice
from naga_control.gui.worker import Runner

_OPENRAZER_GUIDE = (
    "https://github.com/Rainexn0b/naga-control/blob/main/docs/release-notes.md#required-openrazer"
)
_DISCOVERY_GUIDE = (
    "https://github.com/Rainexn0b/naga-control/blob/main/docs/troubleshooting.md"
    "#usb-detected-but-no-openrazer-match"
)
_SETUP_HELP = (
    "The mouse is detected, but hardware settings and software remapping need "
    "OpenRazer. The AppImage installs Naga Control only. Use the project's "
    "compatible OpenRazer build with Naga V3 Pro support; ordinary upstream "
    "packages are not a substitute. Follow the guide for your distribution "
    "and reboot or re-login after installation. No packages are installed automatically."
)


class OverviewPage(QWidget):
    """Show service state; never import evdev or OpenRazer here."""

    model_changed = Signal()

    def __init__(self, presenter: GuiPresenter, model: ServiceModel, run: Runner) -> None:
        super().__init__()
        self.presenter = presenter
        self.model = model
        self._run = run

        self.model.add_listener(self.model_changed.emit)
        self.model_changed.connect(self._update_from_model, Qt.ConnectionType.QueuedConnection)

        self.connection_label = QLabel("connecting…")
        self.status_label = QLabel("unknown")
        self.transport_label = QLabel("unknown")
        self.generation_label = QLabel("unknown")
        self.revision_label = QLabel("unknown")
        self.error_label = QLabel("none")
        self.error_label.setWordWrap(True)
        self.mode_label = QLabel("unknown")
        self.mode_label.setWordWrap(True)
        self.requested_mode_label = QLabel("unknown")
        self.requested_mode_label.setWordWrap(True)
        for label in (self.mode_label, self.requested_mode_label, self.status_label):
            label.setToolTip(DEVICE_MODE_HELP)
        self.status_label.setWordWrap(True)
        self.mode_error_label = QLabel("none")
        self.mode_error_label.setWordWrap(True)
        self.observed_dpi_label = QLabel("unknown")
        self.scroll_mode_label = QLabel("unknown")
        self.poll_rate_label = QLabel("unknown")
        self.battery_label = QLabel("unknown")
        self.charging_label = QLabel("unknown")
        self.firmware_label = QLabel("unknown")
        self.settings_failures_label = QLabel("none")
        self.settings_failures_label.setWordWrap(True)
        self.calibrating_label = QLabel("no")
        self.refresh_button = QPushButton("Refresh")
        self.release_button = QPushButton("Release generated outputs")

        self.bluetooth_hint = QLabel(
            "Your Naga V3 Pro may be connected over Bluetooth. Settings and button remapping "
            "require a USB data cable or the HyperSpeed receiver. Connect only one at a time."
        )
        self.bluetooth_hint.setWordWrap(True)

        self.openrazer_setup = QGroupBox("OpenRazer setup required")
        setup_layout = QVBoxLayout(self.openrazer_setup)
        self.openrazer_help_label = QLabel()
        self.openrazer_help_label.setWordWrap(True)
        setup_layout.addWidget(self.openrazer_help_label)
        self.openrazer_guide_button = QPushButton()
        setup_layout.addWidget(self.openrazer_guide_button)
        self._guide_url = _OPENRAZER_GUIDE
        self.openrazer_guide_button.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(self._guide_url))
        )

        form = QFormLayout()
        form.addRow("Service", self.connection_label)
        form.addRow("Software remapping", self.status_label)
        form.addRow("Requested device mode", self.requested_mode_label)
        form.addRow("Observed device mode", self.mode_label)
        form.addRow("Mode error", self.mode_error_label)
        form.addRow("Transport", self.transport_label)
        form.addRow("Hardware error", self.error_label)
        form.addRow("Observed DPI", self.observed_dpi_label)
        form.addRow("Scroll wheel mode", self.scroll_mode_label)
        form.addRow("Poll rate", self.poll_rate_label)
        form.addRow("Battery", self.battery_label)
        form.addRow("Charging", self.charging_label)
        form.addRow("Firmware", self.firmware_label)
        form.addRow("Setting failures", self.settings_failures_label)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)

        self.diagnostics_button = QPushButton("Show diagnostics")
        self.diagnostics_button.setCheckable(True)
        self.diagnostics_widget = QWidget()
        diagnostics = QFormLayout()
        diagnostics.addRow("Generation", self.generation_label)
        diagnostics.addRow("Configuration revision", self.revision_label)
        diagnostics.addRow("Calibrating", self.calibrating_label)
        diagnostics.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        actions = QVBoxLayout()
        actions.addWidget(self.refresh_button)
        actions.addWidget(self.release_button)
        self.calibrate_button = QPushButton("Toggle calibration")
        actions.addWidget(self.calibrate_button)

        diagnostics_column = QVBoxLayout(self.diagnostics_widget)
        diagnostics_column.setContentsMargins(0, 0, 0, 0)
        diagnostics_column.addLayout(diagnostics)
        diagnostics_column.addLayout(actions)
        self.diagnostics_widget.hide()
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setAlignment(Qt.AlignmentFlag.AlignTop)
        column.addWidget(self.openrazer_setup)
        column.addWidget(self.bluetooth_hint)
        column.addLayout(form)
        column.addWidget(self.diagnostics_button)
        column.addWidget(self.diagnostics_widget)

        self.refresh_button.clicked.connect(lambda: self._run(self.presenter.refresh))
        self.release_button.clicked.connect(lambda: self._run(self.presenter.release_all))
        self.calibrate_button.clicked.connect(self._toggle_calibration)
        self.diagnostics_button.toggled.connect(self._show_diagnostics)
        self._update_from_model()

    def _show_diagnostics(self, expanded: bool) -> None:
        self.diagnostics_widget.setVisible(expanded)
        self.diagnostics_button.setText("Hide diagnostics" if expanded else "Show diagnostics")

    def _toggle_calibration(self) -> None:
        snapshot = self.model.snapshot
        active = snapshot is not None and snapshot.calibrating
        call = self.presenter.end_calibration if active else self.presenter.begin_calibration
        self._run(call)

    def _show_openrazer_notice(self, snapshot: ServiceSnapshotView | None) -> None:
        notice = openrazer_notice(snapshot) if snapshot else None
        if not notice or not snapshot:
            self.openrazer_setup.hide()
            return
        self.openrazer_setup.setTitle(notice)
        if snapshot.error_code == "matching_device_not_found":
            first_step = (
                "Wake the mouse and keep only the HyperSpeed receiver connected."
                if snapshot.transport == "hyperspeed"
                else "Keep only the USB cable connected."
            )
            self.openrazer_help_label.setText(
                f"{first_step} If the problem persists, check the OpenRazer driver for the "
                "running kernel, the user daemon and device permissions."
            )
            self.openrazer_guide_button.setText("Troubleshoot OpenRazer detection")
            self._guide_url = _DISCOVERY_GUIDE
        else:
            self.openrazer_help_label.setText(_SETUP_HELP)
            self.openrazer_guide_button.setText("Open OpenRazer installation guide")
            self._guide_url = _OPENRAZER_GUIDE
        self.openrazer_setup.show()

    def _update_from_model(self) -> None:
        connection = self.model.connection
        self.connection_label.setText(
            "online" if connection.reachable else f"offline: {connection.detail}"
        )
        snapshot = self.model.snapshot
        mode = device_mode_view(self.model)
        self.status_label.setText(mode.remapping)
        self.requested_mode_label.setText(mode.requested)
        self.mode_label.setText(mode.observed)
        self.mode_error_label.setText(mode.error or "none")
        self._show_openrazer_notice(snapshot if connection.reachable else None)
        self.bluetooth_hint.setVisible(
            connection.reachable
            and snapshot is not None
            and snapshot.bluetooth_candidate is True
            and snapshot.status == "absent"
            and snapshot.transport is None
            and snapshot.error is None
            and snapshot.error_code is None
        )
        self.calibrate_button.setEnabled(not (snapshot and snapshot.desired_mode == "firmware"))
        self.transport_label.setText(
            snapshot.transport if snapshot and snapshot.transport else "none"
        )
        self.generation_label.setText(str(snapshot.generation) if snapshot else "unknown")
        self.calibrating_label.setText("yes" if snapshot and snapshot.calibrating else "no")
        self.error_label.setText(snapshot.error if snapshot and snapshot.error else "none")
        observed = snapshot.observed if snapshot else None
        dpi = observed.dpi if observed else None
        self.observed_dpi_label.setText(
            f"{dpi[0]}x{dpi[1]} (stage {observed.active_dpi_stage})"
            if dpi and observed
            else "unknown"
        )
        self.scroll_mode_label.setText(
            observed.scroll_mode if observed and observed.scroll_mode else "unknown"
        )
        self.poll_rate_label.setText(
            f"{observed.poll_rate} Hz" if observed and observed.poll_rate else "unknown"
        )
        if observed and observed.battery_percent is not None:
            charging = " charging" if observed.charging else ""
            self.battery_label.setText(f"{observed.battery_percent:.0f}%{charging}")
        else:
            self.battery_label.setText("unknown")
        self.charging_label.setText(
            ("yes" if observed.charging else "no")
            if observed and observed.charging is not None
            else "unknown"
        )
        self.firmware_label.setText(
            observed.firmware_version if observed and observed.firmware_version else "unknown"
        )
        failures = observed.settings_failures if observed else ()
        self.settings_failures_label.setText("; ".join(failures) if failures else "none")
        revision = self.model.configuration_revision
        self.revision_label.setText(str(revision) if revision is not None else "unknown")
