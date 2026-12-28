"""Synthetic ObjectManager replies only; never contact the host BlueZ daemon."""

import asyncio
import json
import os
import subprocess
import sys
from copy import deepcopy
from importlib import import_module
from pathlib import Path
from typing import Any, cast
from unittest.mock import Mock

import pytest
from candidate_client_bus_fakes import candidate_address as candidate_address
from dbus_next.constants import MessageFlag
from dbus_next.message import Message
from dbus_next.signature import Variant

from scripts import bluetooth_bluez_check as bluez
from scripts.bluetooth_bluez_check import Result

DEVICE = "/org/bluez/hci0/dev_PRIVATE"
SERVICE = DEVICE + "/service00bb"
CHAR = SERVICE + "/char00bc"
SUFFIX = "-f97c-7f90-0e7f-6c6f4e36db1c"


def variant(signature: str, value: object) -> dict[str, object]:
    return {"type": signature, "data": value}


@pytest.fixture
def objects() -> bluez.Objects:
    result: bluez.Objects = {
        DEVICE: {
            "org.bluez.Device1": {
                "Modalias": variant("s", "usb:v068Ep00E9d0100"),
                "Connected": variant("b", True),
                "Paired": variant("b", True),
                "ServicesResolved": variant("b", True),
                "Name": variant("s", "PRIVATE"),
                "Address": variant("s", "PRIVATE"),
            }
        },
        SERVICE: {
            "org.bluez.GattService1": {
                "UUID": variant("s", "52401523" + SUFFIX),
                "Device": variant("o", DEVICE),
                "Primary": variant("b", True),
            }
        },
    }
    for index in range(3):
        flags = ["write-without-response", "write"] if index == 0 else ["read", "notify"]
        result[CHAR + str(index)] = {
            "org.bluez.GattCharacteristic1": {
                "Service": variant("o", SERVICE),
                "UUID": variant("s", f"5240152{index + 4}" + SUFFIX.upper()),
                "Flags": variant("as", flags),
                "Value": variant("ay", [17, 33]),
            }
        }
    return result


def inspect(objects: bluez.Objects) -> Result:
    raw = json.dumps({"type": "a{oa{sa{sv}}}", "data": [objects]}).encode()
    return bluez.inspect_snapshot(raw)


def test_profile_uses_links_and_uuids_without_fixed_paths_or_handles(
    objects: bluez.Objects,
) -> None:
    objects["/other"] = {"org.bluez.Battery1": {}, "org.bluez.Device1": {}}
    assert inspect(objects) is Result.MATCH
    objects[DEVICE]["org.bluez.Battery1"] = {}
    assert inspect(objects) is Result.WITH_BATTERY


@pytest.mark.parametrize(
    "alias",
    [None, "bluetooth:v068Ep00E9d0100", "usb:v1532p00E8d0100", "usb:v068Ep00E9d0100x"],
)
def test_model_label_and_service_alone_do_not_match(
    objects: bluez.Objects, alias: str | None
) -> None:
    device = objects[DEVICE]["org.bluez.Device1"]
    device["Name"] = variant("s", "Razer Naga V3 Pro")
    if alias is None:
        del device["Modalias"]
    else:
        device["Modalias"] = variant("s", alias)
    assert inspect(objects) is Result.ABSENT


@pytest.mark.parametrize(
    ("property_name", "expected"),
    [
        ("Connected", Result.DISCONNECTED),
        ("Paired", Result.UNPAIRED),
        ("ServicesResolved", Result.UNRESOLVED),
    ],
)
def test_state_required(objects: bluez.Objects, property_name: str, expected: Result) -> None:
    device = objects[DEVICE]["org.bluez.Device1"]
    device[property_name] = variant("b", False)
    assert inspect(objects) is expected
    device[property_name] = variant("b", 1)
    assert inspect(objects) is Result.UNKNOWN
    del device[property_name]
    assert inspect(objects) is Result.UNKNOWN


@pytest.mark.parametrize("path", [DEVICE, SERVICE, CHAR + "0", CHAR + "1", CHAR + "2"])
def test_ambiguity_stops_selection(objects: bluez.Objects, path: str) -> None:
    objects[path + "_second"] = deepcopy(objects[path])
    assert inspect(objects) is Result.AMBIGUOUS


@pytest.mark.parametrize(
    ("path", "property_name", "value"),
    [
        (SERVICE, "Device", variant("o", "/other")),
        (SERVICE, "Primary", variant("b", False)),
        (SERVICE, "UUID", variant("s", "52401524" + SUFFIX)),
        (CHAR + "0", "Service", variant("o", "/other")),
        (CHAR + "0", "Flags", variant("as", ["write"])),
        (CHAR + "1", "Flags", variant("as", ["read"])),
        (CHAR + "2", "Flags", variant("as", ["notify"])),
    ],
)
def test_incomplete_or_unrelated_service(
    objects: bluez.Objects, path: str, property_name: str, value: dict[str, object]
) -> None:
    next(iter(objects[path].values()))[property_name] = value
    assert inspect(objects) is Result.DIFFERENT


@pytest.mark.parametrize("raw", [b"PRIVATE", b"\xff", b"{}", b'{"type":"s","data":["PRIVATE"]}'])
def test_malformed_reply(raw: bytes) -> None:
    assert bluez.inspect_snapshot(raw) is Result.UNKNOWN


@pytest.mark.parametrize(
    "failure", [FileNotFoundError("PRIVATE"), subprocess.TimeoutExpired("PRIVATE", 5)]
)
def test_cli_redacts_errors(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failure: Exception
) -> None:
    monkeypatch.setattr(sys, "argv", ["check"])
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    run = Mock(side_effect=failure)
    monkeypatch.setattr(subprocess, "run", run)
    assert bluez.main() == 3
    assert capsys.readouterr() == (Result.UNKNOWN.value[1] + "\n", "")
    run.assert_called_once()
    assert run.call_args.kwargs["stderr"] == subprocess.DEVNULL
    assert run.call_args.kwargs["env"] == {"LC_ALL": "C"}
    assert run.call_args.kwargs["timeout"] == 5


@pytest.mark.parametrize(("args", "uid"), [(["check", "PRIVATE"], 1000), (["check"], 0)])
def test_refusal_before_bus(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], args: list[str], uid: int
) -> None:
    monkeypatch.setattr(sys, "argv", args)
    monkeypatch.setattr(os, "geteuid", lambda: uid)
    run = Mock()
    monkeypatch.setattr(subprocess, "run", run)
    assert bluez.main() == 64
    assert "PRIVATE" not in capsys.readouterr().err
    run.assert_not_called()


@pytest.mark.integration
async def test_one_passive_call_on_private_bus(
    candidate_address: str, objects: bluez.Objects, monkeypatch: pytest.MonkeyPatch
) -> None:
    executable, system, *args = bluez.COMMAND
    if not Path(executable).is_file():
        pytest.skip("optional BlueZ diagnostic requires busctl")
    assert system == "--system" and candidate_address.startswith("unix:path=")
    monkeypatch.setattr(bluez, "COMMAND", (executable, "--address=" + candidate_address, *args))
    bus = await import_module("dbus_next.aio").MessageBus(bus_address=candidate_address).connect()
    calls: list[Message] = []

    def handle(message: Message) -> Message | None:
        if message.destination != "org.bluez":
            return None
        calls.append(message)
        return Message.new_method_return(message, "a{oa{sa{sv}}}", [typed])

    try:
        typed: dict[str, Any] = {
            path: {
                interface: {
                    key: Variant(
                        item["type"], bytes(item["data"]) if key == "Value" else item["data"]
                    )
                    for key, item in props.items()
                }
                for interface, props in interfaces.items()
            }
            for path, interfaces in objects.items()
        }
        bus.add_message_handler(handle)
        await bus.request_name("org.bluez")
        assert await asyncio.to_thread(bluez.check) is Result.MATCH
        (request,) = calls
        assert request.path == "/" and request.interface == "org.freedesktop.DBus.ObjectManager"
        assert request.member == "GetManagedObjects" and not cast(list[object], request.body)
        assert request.flags == MessageFlag.NO_AUTOSTART
    finally:
        bus.disconnect()
        await bus.wait_for_disconnect()
