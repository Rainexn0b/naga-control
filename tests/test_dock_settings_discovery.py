"""USB-only candidate topology cannot widen the existing input allowlist."""

from collections.abc import Iterable
from dataclasses import replace
from typing import cast

import pytest
from test_evdev_discovery import FakeContext, FakeDevice

from naga_control.adapters.evdev.discovery import (
    EventNode,
    UdevDevice,
    discover_naga_connections,
    group_naga_nodes,
)
from naga_control.adapters.openrazer.dock_discovery import (
    discover_dock_parents,
    discover_settings_topology,
)
from naga_control.domain.dock_settings import DockParent, DockPollingSnapshot, DockPollingState
from naga_control.domain.hardware import HardwareStatus


def dock() -> FakeDevice:
    return FakeDevice(
        device_type="usb_device",
        sys_path="/sys/devices/usb/test-dock",
        attributes={"idVendor": b"1532", "idProduct": b"00A4", "serial": b"DOCKTEST"},
    )


def test_dock_parent_inventory_does_not_enumerate_input_nodes() -> None:
    class USBOnly(FakeContext):
        def list_devices(self, **kwargs: str) -> Iterable[UdevDevice]:
            assert kwargs == {"subsystem": "usb"}
            return super().list_devices(**kwargs)

    parents = discover_dock_parents(USBOnly((), (dock(),)))
    assert len(parents) == 1
    parent = parents[0]
    assert parent.serial == "DOCKTEST" and parent.product_id == "00a4"
    assert parent.transport == "mouse_dock_pro" and parent.nodes == ()
    assert "DOCKTEST" not in repr(parent) and "/sys/" not in repr(parent)


def test_candidate_topology_keeps_direct_conflicts_but_default_discovery_still_excludes_docks() -> (
    None
):
    wired = FakeDevice(
        device_type="usb_device",
        sys_path="/sys/devices/usb/test-wired",
        attributes={"idVendor": "1532", "idProduct": "00e7"},
    )
    context = FakeContext((), (dock(), wired))
    assert [parent.transport for parent in discover_settings_topology(context)] == [
        "wired",
        "mouse_dock_pro",
    ]
    assert [parent.transport for parent in discover_naga_connections(context)] == ["wired"]
    assert (
        group_naga_nodes(
            (EventNode("/not-input", "/sys/devices/usb/test-dock", "01", "1532", "00a4"),)
        )
        == ()
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("idVendor", "0000"),
        ("idProduct", "00e8"),
        ("serial", ""),
        ("serial", "bad"),
        ("serial", b"\xff"),
        ("serial", "A" * 23),
        ("serial", "DOCKTEST\n"),
    ],
)
def test_unusable_usb_identity_does_not_authorize_a_parent(field: str, value: object) -> None:
    device = dock()
    device.attributes = type(device.attributes)(
        {"idVendor": "1532", "idProduct": "00a4", "serial": "DOCKTEST", field: value}
    )
    assert discover_dock_parents(FakeContext((), (device,))) == ()


@pytest.mark.parametrize("advertised", ["OTHER", b"\xff", 1234])
def test_uninitialized_usb_and_conflicting_cached_serial_are_rejected(advertised: object) -> None:
    device = dock()
    device.is_initialized = False
    assert discover_dock_parents(FakeContext((), (device,))) == ()
    device.is_initialized = True
    device.properties = {"ID_SERIAL_SHORT": advertised}
    assert discover_dock_parents(FakeContext((), (device,))) == ()


@pytest.mark.parametrize(
    "path",
    [
        "",
        "/usb/test",
        "/sys/devices/virtual",
        "/sys/devices/virtual/input/test",
        "/sys/devices/usb/../test",
        "/sys/devices/usb//test",
        "/sys/devices/usb/test\n",
    ],
)
def test_virtual_relative_and_noncanonical_parent_paths_are_rejected(path: str) -> None:
    with pytest.raises(ValueError):
        DockParent(path, "DOCKTEST")


def test_duplicate_enumeration_is_not_silently_deduplicated_into_authority() -> None:
    device = dock()
    assert len(discover_dock_parents(FakeContext((), (device, device)))) == 2


@pytest.mark.parametrize("generation", [True, -1, 1.0])
def test_candidate_snapshot_generation_is_not_coerced(generation: object) -> None:
    with pytest.raises(ValueError):
        DockPollingSnapshot("absent", cast(int, generation))


def test_candidate_snapshot_has_no_mode_or_remapping_authorization() -> None:
    state = DockPollingSnapshot("available", 1, 42, (125, 500, 1000, 2000, 4000, 8000))
    assert state.settings_available
    assert not state.device_mode_control and not state.remapping_supported
    with pytest.raises(ValueError):
        replace(state, registration_generation=None)
    with pytest.raises(ValueError):
        replace(state, supported_poll_rates=(8000, 125))
    with pytest.raises(ValueError):
        DockPollingSnapshot(cast(HardwareStatus, "ready"), 1)


@pytest.mark.parametrize("revision", [None, 0, True, 2**64])
def test_requested_polling_needs_a_real_revision_and_cannot_fake_confirmation(
    revision: object,
) -> None:
    with pytest.raises(ValueError):
        DockPollingState(8000, cast(int, revision), None, "unknown", True, True)
    with pytest.raises(ValueError):
        DockPollingState(8000, 1, 1000, "observed", False, True)
