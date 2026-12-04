"""Strict raw D-Bus pairing contract, not version-string or display-name detection."""

from collections.abc import Mapping
from typing import Protocol, cast
from xml.etree import ElementTree

from dbus_next.signature import Variant

from naga_control.domain.dock_pairing import PairingError, PairingState, PairingTarget

PAIRING_INTERFACE = "razer.device.dock.pairing"
METHODS = {
    "getPairingCapabilities": ("", "a{sv}"),
    "getPairingState": ("", "a{sv}"),
    "refreshPairing": ("tt", "a{sv}"),
    "scanNearby": ("ttb", "a{sv}"),
    "pairNearby": ("ttqb", "a{sv}"),
    "reconcilePairing": ("tt", "a{sv}"),
    "cancelPairing": ("tt", "a{sv}"),
}


class _WireVariant(Protocol):
    signature: str
    value: object


def pairing_methods(xml: object) -> None:
    if type(xml) is not str or not 1 <= len(xml) <= 32768 or "<!ENTITY" in xml:
        raise PairingError("InvalidResponse")
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError:
        raise PairingError("InvalidResponse") from None
    nodes = [node for node in root.findall("interface") if node.get("name") == PAIRING_INTERFACE]
    if root.tag != "node" or len(nodes) != 1:
        raise PairingError("NotSupported")
    observed: dict[str, tuple[str, str]] = {}
    for method in nodes[0].findall("method"):
        name = method.get("name", "")
        if name not in METHODS or name in observed:
            raise PairingError("NotSupported")
        args = method.findall("arg")
        if any(arg.get("direction") not in {"in", "out"} or not arg.get("type") for arg in args):
            raise PairingError("InvalidResponse")
        observed[name] = (
            "".join(arg.get("type", "") for arg in args if arg.get("direction") == "in"),
            "".join(arg.get("type", "") for arg in args if arg.get("direction") == "out"),
        )
    if observed != METHODS:
        raise PairingError("NotSupported")


def _fields(raw: object, signatures: dict[str, str]) -> dict[str, object]:
    if not isinstance(raw, Mapping):
        raise PairingError("InvalidResponse")
    values = cast(Mapping[object, object], raw)
    if len(values) != len(signatures) or set(values) != set(signatures):
        raise PairingError("InvalidResponse")
    result: dict[str, object] = {}
    for name, signature in signatures.items():
        item = values[name]
        if not isinstance(item, Variant):
            raise PairingError("InvalidResponse")
        variant = cast(_WireVariant, item)
        if type(variant.signature) is not str or variant.signature != signature:
            raise PairingError("InvalidResponse")
        result[name] = variant.value
    return result


def pairing_capabilities(raw: object) -> None:
    values = _fields(
        raw,
        {
            "schema_version": "u",
            "initial_only": "b",
            "candidate_pid": "q",
            "requires_isolation": "b",
            "scan_interruption_ack": "b",
            "cancel_is_local": "b",
        },
    )
    if (
        type(values["schema_version"]) is not int
        or values["schema_version"] != 1
        or type(values["candidate_pid"]) is not int
        or values["candidate_pid"] != 0xE8
        or any(
            values[key] is not True
            for key in (
                "initial_only",
                "requires_isolation",
                "scan_interruption_ack",
                "cancel_is_local",
            )
        )
    ):
        raise PairingError("NotSupported")


def pairing_state(raw: object, target: PairingTarget) -> PairingState:
    values = _fields(
        raw,
        {
            "schema_version": "u",
            "parent_serial": "s",
            "generation": "t",
            "operation": "t",
            "phase": "s",
            "busy": "b",
            "candidates": "aq",
            "identity_generation": "t",
            "serial": "s",
        },
    )
    if (
        type(values["schema_version"]) is not int
        or values["schema_version"] != 1
        or type(values["parent_serial"]) is not str
        or values["parent_serial"] != target.parent_serial
        or type(values["candidates"]) is not list
        or values["serial"] == target.parent_serial
    ):
        raise PairingError("InvalidResponse")
    return PairingState(
        cast(int, values["generation"]),
        cast(int, values["operation"]),
        cast(str, values["phase"]),
        cast(bool, values["busy"]),
        tuple(cast(list[int], values["candidates"])),
        cast(int, values["identity_generation"]),
        cast(str, values["serial"]),
    )
