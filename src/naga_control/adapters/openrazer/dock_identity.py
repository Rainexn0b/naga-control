"""Strict native candidate metadata; a dock PID/name is never mouse identity."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Protocol, cast

from naga_control.adapters.openrazer.client_factory import ManagerSnapshot
from naga_control.domain.dock_settings import DOCK_POLL_RATES, DockParent, valid_naga_serial

_FIELDS = {
    "schema_version",
    "transport",
    "physical_vid",
    "physical_pid",
    "device_vid",
    "device_pid",
    "serial",
    "parent_serial",
    "slot",
    "generation",
    "device_mode_control",
    "remapping_supported",
}


class InvalidDockResponseError(ValueError):
    """An incompatible native value cannot authorize a candidate operation."""


class MissingDockCapabilityError(ValueError):
    """The installed client/daemon does not expose this complete candidate API."""


class NativeDockSettings(Protocol):
    @property
    def generation(self) -> int: ...

    def read(self, setting: str) -> object: ...

    def state(self, setting: str) -> object: ...

    def write(self, setting: str, values: tuple[int, ...]) -> object: ...

    def restore(self, setting: str) -> object: ...


@dataclass(frozen=True, slots=True)
class DockRegistration:
    client: object = field(repr=False)
    handle: NativeDockSettings = field(repr=False)
    parent: DockParent = field(repr=False)
    serial: str = field(repr=False)
    generation: int
    supported_rates: tuple[int, ...]


def select_registration(
    manager: ManagerSnapshot,
    parent: DockParent,
    check_current: Callable[[], None],
) -> DockRegistration:
    check_current()
    candidates: list[object] = []
    for client in manager.devices:
        check_current()
        if not _physical_dock(client):
            continue
        has = getattr(client, "has", None)
        if not callable(has):
            continue
        flags: list[bool] = []
        for name in ("transport_info", "dock_settings", "supported_poll_rates"):
            result: object = has(name)
            if type(result) is not bool:
                raise InvalidDockResponseError("invalid candidate capabilities")
            flags.append(result)
        if all(flags):
            candidates.append(client)
    if len(candidates) != 1:
        raise MissingDockCapabilityError("exactly one complete candidate mouse is required")
    client = candidates[0]
    check_current()
    serial, generation = read_registration(client, parent)
    check_current()
    raw_handle: object = getattr(client, "dock_settings", None)
    handle_generation: object = getattr(raw_handle, "generation", None)
    if (
        raw_handle is None
        or type(handle_generation) is not int
        or handle_generation != generation
        or any(
            not callable(getattr(raw_handle, name, None))
            for name in ("read", "state", "write", "restore")
        )
    ):
        raise InvalidDockResponseError("candidate handle does not match registration")
    handle = cast(NativeDockSettings, raw_handle)
    # Accessing the native handle queries metadata again. Do not accept a change
    # between the two property reads, even if the object path is unchanged.
    check_current()
    rates = _supported_rates(getattr(client, "supported_poll_rates", None))
    check_current()
    if read_registration(client, parent) != (serial, generation):
        raise InvalidDockResponseError("candidate registration changed during selection")
    check_current()
    return DockRegistration(client, handle, parent, serial, generation, rates)


def read_registration(client: object, parent: DockParent) -> tuple[str, int]:
    if not _physical_dock(client):
        raise InvalidDockResponseError("candidate physical identity changed")
    raw: object = getattr(client, "transport_info", None)
    if not isinstance(raw, Mapping):
        raise InvalidDockResponseError("invalid candidate transport fields")
    value = cast(Mapping[str, object], raw)
    if set(value) != _FIELDS:
        raise InvalidDockResponseError("invalid candidate transport fields")
    fixed = {
        "schema_version": 1,
        "physical_vid": 0x1532,
        "physical_pid": 0x00A4,
        "device_vid": 0x1532,
        "device_pid": 0x00E8,
        "slot": 1,
    }
    if any(
        type(value[key]) is not int or value[key] != expected for key, expected in fixed.items()
    ):
        raise InvalidDockResponseError("unsupported candidate transport identity")
    if type(value["transport"]) is not str or value["transport"] != "mouse_dock_pro":
        raise InvalidDockResponseError("unsupported candidate transport")
    if any(
        type(value[key]) is not bool or value[key]
        for key in ("device_mode_control", "remapping_supported")
    ):
        raise InvalidDockResponseError("candidate cannot authorize mode or input control")
    serial, generation = value["serial"], value["generation"]
    client_serial: object = getattr(client, "serial", None)
    if (
        not valid_naga_serial(serial)
        or type(generation) is not int
        or not 1 <= generation < 2**64
        or type(value["parent_serial"]) is not str
        or value["parent_serial"] != parent.serial
        or serial == parent.serial
        or type(client_serial) is not str
        or client_serial != serial
    ):
        raise InvalidDockResponseError("candidate serial or generation does not match")
    return cast(str, serial), generation


def verify_registration(binding: DockRegistration) -> None:
    if read_registration(binding.client, binding.parent) != (binding.serial, binding.generation):
        raise InvalidDockResponseError("candidate registration changed")
    if (
        type(binding.handle.generation) is not int
        or binding.handle.generation != binding.generation
    ):
        raise InvalidDockResponseError("candidate handle changed")


def _physical_dock(client: object) -> bool:
    vendor: object = getattr(client, "_vid", None)
    product: object = getattr(client, "_pid", None)
    return (
        isinstance(vendor, int)
        and not isinstance(vendor, bool)
        and vendor == 0x1532
        and isinstance(product, int)
        and not isinstance(product, bool)
        and product == 0x00A4
    )


def _supported_rates(raw: object) -> tuple[int, ...]:
    if type(raw) not in (tuple, list):
        raise InvalidDockResponseError("invalid candidate polling choices")
    items = cast(tuple[object, ...] | list[object], raw)
    if not items or any(type(item) is not int or item not in DOCK_POLL_RATES for item in items):
        raise InvalidDockResponseError("invalid candidate polling choices")
    rates = cast(tuple[int, ...], tuple(items))
    if tuple(sorted(set(rates))) != rates:
        raise InvalidDockResponseError("candidate polling choices must be canonical")
    return rates
