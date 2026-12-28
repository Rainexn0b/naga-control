"""The Device tab can explain a possible Bluetooth connection without enabling it."""

import json
import os
from dataclasses import replace
from typing import cast
from unittest.mock import Mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from gui_support import make_presenter
from PySide6.QtWidgets import QApplication, QPushButton

from naga_control.gui.models import ServiceSnapshotView, parse_snapshot
from naga_control.gui.overview_page import OverviewPage
from naga_control.gui.profile_mode_view import is_software_verified

ABSENT = ServiceSnapshotView("absent", 1, None, None)
CANDIDATE = replace(ABSENT, bluetooth_candidate=True)


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return cast(QApplication, QApplication.instance() or QApplication([]))


@pytest.mark.parametrize("value", [True, False, None, 1, 0, "true", "false", [True], {"id": 1}])
def test_only_literal_json_true_requests_the_hint(value: object) -> None:
    document = json.dumps({"status": "absent", "generation": 1, "bluetooth_candidate": value})
    assert parse_snapshot(document).bluetooth_candidate is (value is True)


def test_hint_is_informational_and_clears_on_old_or_negative_snapshots(qapp: QApplication) -> None:
    presenter, model, client = make_presenter("")
    run = Mock()
    page = OverviewPage(presenter, model, run)
    page.show()
    legacy = parse_snapshot('{"status":"absent","generation":1}')
    assert legacy == ABSENT
    model.apply_snapshot(legacy)
    qapp.processEvents()
    assert page.bluetooth_hint.isHidden()
    controls = {button: button.isEnabled() for button in page.findChildren(QPushButton)}

    model.apply_snapshot(
        parse_snapshot('{"status":"absent","generation":1,"bluetooth_candidate":true}')
    )
    qapp.processEvents()
    assert page.bluetooth_hint.isVisible() and page.diagnostics_widget.isHidden()
    text = page.bluetooth_hint.text()
    assert "may be connected over Bluetooth" in text and "Naga V3 Pro" in text
    assert "settings" in text.lower() and "remapping" in text
    assert "USB data cable" in text and "HyperSpeed receiver" in text
    assert "one at a time" in text
    assert page.transport_label.text() == "none"
    assert page.status_label.text() == "Not ready (device absent)"
    assert not is_software_verified(model)
    assert {button: button.isEnabled() for button in page.findChildren(QPushButton)} == controls
    run.assert_not_called()
    assert not client.applied

    for view in (
        legacy,
        parse_snapshot('{"status":"absent","generation":1,"bluetooth_candidate":false}'),
    ):
        model.apply_snapshot(view)
        qapp.processEvents()
        assert page.bluetooth_hint.isHidden()
        model.apply_snapshot(CANDIDATE)
        qapp.processEvents()
        assert page.bluetooth_hint.isVisible()
    page.close()


def test_disconnect_drops_hint_until_fresh_snapshot(qapp: QApplication) -> None:
    presenter, model, _ = make_presenter("")
    model.apply_snapshot(CANDIDATE)
    page = OverviewPage(presenter, model, Mock())
    page.show()
    assert page.bluetooth_hint.isVisible()
    model.mark_unreachable("lost")
    qapp.processEvents()
    assert page.bluetooth_hint.isHidden()
    model.mark_reachable()
    qapp.processEvents()
    assert page.bluetooth_hint.isHidden()
    model.apply_snapshot(CANDIDATE)
    qapp.processEvents()
    assert page.bluetooth_hint.isVisible()
    page.close()


@pytest.mark.parametrize(
    "view",
    [
        replace(CANDIDATE, status="available"),
        replace(CANDIDATE, status="unavailable"),
        replace(CANDIDATE, status="unsupported"),
        replace(CANDIDATE, status="transport_conflict"),
        replace(CANDIDATE, status="multiple_device_conflict"),
        replace(CANDIDATE, status="unknown"),
        replace(CANDIDATE, transport="wired"),
        replace(CANDIDATE, transport="hyperspeed"),
        replace(CANDIDATE, transport="bluetooth"),
        replace(CANDIDATE, error="hardware failure"),
        replace(CANDIDATE, error_code="backend_unavailable"),
    ],
)
def test_conflicts_transports_and_hardware_errors_suppress_hint(
    qapp: QApplication, view: ServiceSnapshotView
) -> None:
    presenter, model, _ = make_presenter("")
    model.apply_snapshot(CANDIDATE)
    page = OverviewPage(presenter, model, Mock())
    page.show()
    assert page.bluetooth_hint.isVisible()
    model.apply_snapshot(view)
    qapp.processEvents()
    assert page.bluetooth_hint.isHidden()
    page.close()


def test_normal_absence_mode_error_and_openrazer_diagnostics_are_preserved(
    qapp: QApplication,
) -> None:
    presenter, model, _ = make_presenter("")
    mode_error = "device mode unavailable: hardware is not available"
    model.apply_snapshot(replace(CANDIDATE, mode_error=mode_error))
    page = OverviewPage(presenter, model, Mock())
    page.show()
    assert page.bluetooth_hint.isVisible()
    assert page.mode_error_label.text() == mode_error
    model.apply_snapshot(
        replace(
            CANDIDATE,
            status="unsupported",
            transport="hyperspeed",
            error_code="matching_device_not_found",
            error="OpenRazer listed no matching device.",
        )
    )
    qapp.processEvents()
    assert page.bluetooth_hint.isHidden()
    assert page.openrazer_setup.isVisible()
    assert page.openrazer_setup.title() == "USB detected, no OpenRazer match"
    assert page.error_label.text() == "OpenRazer listed no matching device."
    page.close()
