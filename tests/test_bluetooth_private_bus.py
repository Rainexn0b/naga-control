"""Exercise the ordinary service and client with fake devices on a private broker."""

import asyncio
import json
from collections.abc import Callable
from importlib import import_module
from typing import Protocol, cast

import pytest
from candidate_client_bus_fakes import candidate_address as candidate_address
from test_service_cli import RunningStopEvent, Service

from naga_control.ipc.client import IntrospectableBus, connect_service_client
from naga_control.ipc.server import SessionBus
from naga_control.service.bluetooth_hint import BluetoothHint
from naga_control.service.service_cli import run


class Bus(SessionBus, IntrospectableBus, Protocol):
    async def connect(self) -> "Bus": ...
    async def wait_for_disconnect(self) -> None: ...


class FakeService(Service):
    def __init__(self) -> None:
        super().__init__()
        self.state: dict[str, object] = {"status": "absent", "generation": 1, "transport": None}

    def snapshot(self) -> dict[str, object]:
        return self.state


@pytest.mark.integration
async def test_bluetooth_hint_round_trip_and_usb_precedence(candidate_address: str) -> None:
    factory = cast(Callable[..., Bus], import_module("dbus_next.aio").MessageBus)
    server = factory(bus_address=candidate_address)
    client = factory(bus_address=candidate_address)
    service = FakeService()
    stopped = RunningStopEvent()
    probes: list[int] = []

    def probe() -> bool:
        probes.append(1)
        return True

    task = asyncio.create_task(
        run(
            service,
            bus_factory=server.connect,
            stop_event=stopped,
            install_signal_handler=lambda _signal, _handler: None,
            bluetooth_hint=BluetoothHint(probe),
        )
    )
    try:
        async with asyncio.timeout(5):
            await stopped.wait_entered.wait()
            await client.connect()
            typed = await connect_service_client(client)
            assert probes == []
            assert json.loads(await typed.snapshot_document()) == {
                **service.state,
                "bluetooth_candidate": True,
            }
            service.state.update(status="available", transport="wired", generation=2)
            assert json.loads(await typed.snapshot_document()) == service.state
            assert probes == [1]
    finally:
        stopped.set()
        client.disconnect()
        await asyncio.wait_for(task, 5)
    assert service.events == ["start", "stop"]
