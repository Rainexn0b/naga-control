"""Explicit settings topology; never broaden direct evdev source discovery."""

from naga_control.adapters.evdev.discovery import (
    UdevContext,
    discover_naga_connections,
)
from naga_control.domain.dock_settings import DockParent
from naga_control.ports.dock_settings import SettingsTopology


def discover_dock_parents(context: UdevContext) -> tuple[DockParent, ...]:
    """Inventory initialized USB parents only, using an explicitly supplied context."""
    parents: list[DockParent] = []
    for device in context.list_devices(subsystem="usb"):
        if device.device_type != "usb_device" or not device.is_initialized:
            continue
        vendor = _text(device.attributes.get("idVendor"))
        product = _text(device.attributes.get("idProduct"))
        if (
            vendor is None
            or product is None
            or (vendor.lower(), product.lower()) != ("1532", "00a4")
        ):
            continue
        serial = _text(device.attributes.get("serial"))
        raw_advertised = device.properties.get("ID_SERIAL_SHORT")
        advertised = _text(raw_advertised)
        if serial is None or (raw_advertised is not None and serial != advertised):
            continue
        try:
            parents.append(DockParent(device.sys_path, serial))
        except ValueError:
            continue  # Unusable USB metadata is not permission to query a guessed mouse.
    return tuple(sorted(parents, key=lambda parent: parent.usb_path))


def discover_settings_topology(context: UdevContext) -> tuple[SettingsTopology, ...]:
    """Retain direct-route conflicts without admitting dock event nodes as input."""
    return (*discover_naga_connections(context), *discover_dock_parents(context))


def _text(value: object) -> str | None:
    if type(value) is str:
        return value
    if type(value) is bytes:
        try:
            return value.decode("ascii")
        except UnicodeDecodeError:
            return None
    return None
