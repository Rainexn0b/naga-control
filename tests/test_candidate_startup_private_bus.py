"""Actual explicit startup connections on owned activation-free private brokers."""

import asyncio
import os
from typing import cast

import pytest
from candidate_client_bus_fakes import candidate_address as candidate_address
from candidate_lifecycle_fakes import no_lifecycle_loop_errors as no_lifecycle_loop_errors
from candidate_startup_fakes import Startup
from dbus_next.constants import NameFlag
from dock_runtime_fakes import bounded
from test_candidate_lifecycle_private_bus import Bus, bus

from naga_control.application.candidate_startup import (
    CandidateServiceStartup,
    CandidateUsbResources,
)
from naga_control.ipc.candidate_client_connection import CandidateClientConnector
from naga_control.ipc.candidate_preflight import CandidateStartupError
from naga_control.ipc.candidate_startup_bus import ConnectedCandidateBus
from naga_control.ipc.service import BUS_NAME


def process(monkeypatch: pytest.MonkeyPatch, address: str) -> None:
    if os.getuid() == 0:
        pytest.skip("real candidate session preflight deliberately rejects root")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", address)
    for key in ("SUDO_UID", "SUDO_USER", "PKEXEC_UID"):
        monkeypatch.delenv(key, raising=False)


@pytest.mark.integration
async def test_private_startup_credentials_rpc_and_native_disconnect_join(
    candidate_address: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    process(monkeypatch, candidate_address)
    h = Startup()
    transferred: list[Bus] = []
    usb_entered = asyncio.Event()

    async def connected(address: str) -> ConnectedCandidateBus:
        assert address == candidate_address
        result = await bus(address).connect()
        transferred.append(result)
        return cast(ConnectedCandidateBus, result)

    def resources() -> CandidateUsbResources:
        usb_entered.set()
        return CandidateUsbResources(h.context, h.monitor)

    owner = CandidateServiceStartup(
        address=candidate_address,
        connect=connected,
        application_factory=h.application,
        usb_factory=resources,
        reader_loop=h.loop,
        candidate=True,
    )
    running = asyncio.create_task(owner.run())
    connector = CandidateClientConnector(bus_factory=lambda: bus(candidate_address).connect())
    try:
        await bounded(usb_entered.wait())
        connection = await connector.open(lambda: None)
        snapshot = await bounded(connection.client.snapshot())
        assert snapshot.route is None and not h.context.enumerations
        assert len(transferred) == 2
        selected = await bounded(connection.client.select_route(0, "dock_settings"))
        assert selected.dock is not None and selected.dock.settings_available
        assert not h.factories.docks[0].port.client.handle.calls
        await connection.close()
        assert not running.done()  # GUI-only transport cleanup leaves the service.
        transferred[0].disconnect()  # Test-owned host transport loss, not a live bus.
        await bounded(running)
        await owner.close()
        assert h.loop.removed == [73] and not h.factories.active
    finally:
        await connector.close()
        owner.request_stop()
        await asyncio.gather(running, return_exceptions=True)
        await h.finish()


@pytest.mark.integration
async def test_private_incumbent_refusal_creates_no_usb_resources(
    candidate_address: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    process(monkeypatch, candidate_address)
    incumbent = await bus(candidate_address).connect()
    h = Startup()
    usb_calls: list[bool] = []

    async def connected(address: str) -> ConnectedCandidateBus:
        return cast(ConnectedCandidateBus, await bus(address).connect())

    def resources() -> CandidateUsbResources:
        usb_calls.append(True)
        return CandidateUsbResources(h.context, h.monitor)

    owner = CandidateServiceStartup(
        address=candidate_address,
        connect=connected,
        application_factory=h.application,
        usb_factory=resources,
        reader_loop=h.loop,
        candidate=True,
    )
    try:
        await incumbent.request_name(BUS_NAME, NameFlag.DO_NOT_QUEUE)
        with pytest.raises(CandidateStartupError):
            await bounded(owner.run())
        assert usb_calls == [] and h.context.enumerations == [] and not h.factories.events
    finally:
        incumbent.disconnect()
        await bounded(incumbent.wait_for_disconnect())
        await h.finish()
