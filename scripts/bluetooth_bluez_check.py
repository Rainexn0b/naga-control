"""Compare one BlueZ metadata snapshot with the published Naga V3 Pro LE profile."""

import json
import os
import re
import subprocess
import sys
from enum import Enum
from typing import Any, cast

COMMAND = (
    "/usr/bin/busctl",
    "--system",
    "--auto-start=no",
    "--allow-interactive-authorization=no",
    "--timeout=3s",
    "--json=short",
    "call",
    "org.bluez",
    "/",
    "org.freedesktop.DBus.ObjectManager",
    "GetManagedObjects",
)
# BlueZ uses the PnP vendor namespace here. The observed LE device says "usb:".
_MODALIAS = re.compile(r"usb:v068Ep00E9d[0-9A-F]{4}", re.ASCII | re.IGNORECASE)
_DEVICE = "org.bluez.Device1"
_SERVICE = "org.bluez.GattService1"
_CHARACTERISTIC = "org.bluez.GattCharacteristic1"
_UUID = "52401523-f97c-7f90-0e7f-6c6f4e36db1c"
_EXPECTED = {
    "52401524-f97c-7f90-0e7f-6c6f4e36db1c": {"write", "write-without-response"},
    "52401525-f97c-7f90-0e7f-6c6f4e36db1c": {"read", "notify"},
    "52401526-f97c-7f90-0e7f-6c6f4e36db1c": {"read", "notify"},
}
type Properties = dict[str, Any]
type Objects = dict[str, dict[str, Properties]]


class Result(Enum):
    MATCH = (0, "BlueZ metadata matches the captured Bluetooth profile. Device control unverified.")
    WITH_BATTERY = (
        0,
        "BlueZ metadata matches the captured Bluetooth profile and lists Battery1. "
        "Device control unverified.",
    )
    ABSENT = (1, "BlueZ lists no matching Bluetooth model ID.")
    AMBIGUOUS = (2, "Multiple matching BlueZ records. No selection made.")
    UNKNOWN = (3, "BlueZ metadata unavailable or incomplete.")
    DISCONNECTED = (4, "BlueZ lists the model but reports it disconnected.")
    UNPAIRED = (4, "BlueZ lists the model but reports it unpaired.")
    UNRESOLVED = (4, "BlueZ has not resolved the model's services.")
    DIFFERENT = (5, "BlueZ does not expose the complete captured service and characteristic flags.")


def _property(properties: Properties, name: str, signature: str) -> Any:
    variant = properties[name]
    if variant["type"] != signature:
        raise ValueError
    data = variant["data"]
    if signature == "b" and type(data) is not bool:
        raise ValueError
    if signature in ("s", "o") and not isinstance(data, str):
        raise ValueError
    if signature == "as":
        if not isinstance(data, list):
            raise ValueError
        items = cast(list[object], data)
        if not all(isinstance(item, str) for item in items):
            raise ValueError
        return items
    return data


def _children(
    objects: Objects, interface: str, reference: str, parent: str, uuid: str
) -> list[str]:
    matches: list[str] = []
    for path, interfaces in objects.items():
        if interface not in interfaces:
            continue
        props = interfaces[interface]
        if _property(props, reference, "o") != parent:
            continue
        if _property(props, "UUID", "s").lower() == uuid:
            if not path.startswith(parent + "/"):
                raise ValueError
            matches.append(path)
    return matches


def _profile(objects: Objects, device: str) -> Result:
    props = objects[device][_DEVICE]
    for name, result in (
        ("Connected", Result.DISCONNECTED),
        ("Paired", Result.UNPAIRED),
        ("ServicesResolved", Result.UNRESOLVED),
    ):
        if not _property(props, name, "b"):
            return result
    services = _children(objects, _SERVICE, "Device", device, _UUID)
    if not services:
        return Result.DIFFERENT
    if len(services) != 1:
        return Result.AMBIGUOUS
    service = services[0]
    if not _property(objects[service][_SERVICE], "Primary", "b"):
        return Result.DIFFERENT
    for uuid, required in _EXPECTED.items():
        paths = _children(objects, _CHARACTERISTIC, "Service", service, uuid)
        if not paths:
            return Result.DIFFERENT
        if len(paths) != 1:
            return Result.AMBIGUOUS
        flags = _property(objects[paths[0]][_CHARACTERISTIC], "Flags", "as")
        if not required.issubset(flags):
            return Result.DIFFERENT
    return Result.WITH_BATTERY if "org.bluez.Battery1" in objects[device] else Result.MATCH


def inspect_snapshot(raw: bytes) -> Result:
    """Consume busctl JSON in memory. Return only fixed, non-identifying results."""
    try:
        reply = json.loads(raw)
        if reply["type"] != "a{oa{sa{sv}}}":
            return Result.UNKNOWN
        objects: Objects
        (objects,) = reply["data"]
        candidates = [
            path
            for path, interfaces in objects.items()
            if _DEVICE in interfaces
            and "Modalias" in interfaces[_DEVICE]
            and _MODALIAS.fullmatch(_property(interfaces[_DEVICE], "Modalias", "s"))
        ]
        if not candidates:
            return Result.ABSENT
        if len(candidates) != 1:
            return Result.AMBIGUOUS
        return _profile(objects, candidates[0])
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError):
        return Result.UNKNOWN


def check() -> Result:
    try:
        reply = subprocess.run(
            COMMAND,
            env={"LC_ALL": "C"},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return Result.UNKNOWN
    return inspect_snapshot(reply.stdout)


def main() -> int:
    if len(sys.argv) != 1 or sys.platform != "linux" or os.geteuid() == 0:
        print("Run as an ordinary Linux user without arguments.", file=sys.stderr)
        return 64
    code, message = check().value
    print(message)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
