"""Real signal routing on an activation-free private broker, all device peers fake."""

import asyncio
from collections.abc import Awaitable, Callable
from importlib import import_module
from typing import Protocol, cast

import pytest
from candidate_client_bus_fakes import candidate_address as candidate_address
from candidate_ipc_fakes import Setup
from candidate_lifecycle_fakes import no_lifecycle_loop_errors as no_lifecycle_loop_errors
from dbus_next.constants import NameFlag
from dbus_next.message import Message
from dock_runtime_fakes import bounded

from naga_control.ipc.candidate_client import CandidateClientError
from naga_control.ipc.candidate_client_connection import (
    CandidateClientConnector,
    CandidateConnectionBus,
)
from naga_control.ipc.candidate_server import CandidateSessionHost
from naga_control.ipc.candidate_service import CandidateControlInterface
from naga_control.ipc.candidate_watch import CandidateBusWatch
from naga_control.ipc.candidate_watch_owner import CandidateWatchOwner
from naga_control.ipc.service import BUS_NAME


class Bus(CandidateConnectionBus, Protocol):
    async def connect(self) -> "Bus": ...
    async def request_name(self, name: str, flags: NameFlag) -> object: ...
    async def release_name(self, name: str) -> object: ...
    def export(self, path: str, interface: CandidateControlInterface) -> None: ...
    def send(self, message: Message) -> Awaitable[None]: ...


def bus(address: str) -> Bus:
    factory = cast(Callable[..., Bus], import_module("dbus_next.aio").MessageBus)
    return factory(bus_address=address)


@pytest.mark.integration
async def test_real_razer_device_signal_only_invalidates_without_device_rpc(
    candidate_address: str,
) -> None:
    peer, client = bus(candidate_address), bus(candidate_address)
    changed, lost = asyncio.Event(), asyncio.Event()
    watch = CandidateBusWatch(client, "org.razer", invalidate=changed.set, lost=lost.set)
    owner = CandidateWatchOwner(client, watch)
    try:
        await peer.connect()
        await peer.request_name("org.razer", NameFlag.DO_NOT_QUEUE)
        await client.connect()
        await watch.start()
        assert watch.owner is not None and not changed.is_set()
        # Peer exports no device/query endpoint. The watch must require none.
        await peer.send(Message.new_signal("/org/razer", "razer.devices", "device_added"))
        await bounded(changed.wait())
        assert not lost.is_set()
    finally:
        await owner.close()
        peer.disconnect()
        await bounded(peer.wait_for_disconnect())


@pytest.mark.integration
async def test_real_client_owner_loss_requires_explicit_fresh_connection(
    candidate_address: str,
) -> None:
    first, second = Setup(), Setup()
    first_bus, second_bus = bus(candidate_address), bus(candidate_address)
    client_buses = [bus(candidate_address), bus(candidate_address)]
    open_count = 0

    async def client_factory() -> Bus:
        nonlocal open_count
        result = client_buses[open_count]
        open_count += 1
        return await result.connect()

    connector = CandidateClientConnector(bus_factory=client_factory)
    first_host = CandidateSessionHost(
        first.control, bus_factory=first_bus.connect, fences_factory=first.make_fences
    )
    second_host = CandidateSessionHost(
        second.control, bus_factory=second_bus.connect, fences_factory=second.make_fences
    )
    stopped, second_stopped = asyncio.Event(), asyncio.Event()
    run = asyncio.create_task(first_host.run(stopped))
    replacement: asyncio.Task[None] | None = None
    changed = asyncio.Event()
    try:
        await bounded(first.fences.started.wait())
        connection = await connector.open(changed.set)
        assert (await connection.client.snapshot()).generation == 0
        stopped.set()
        await bounded(run)
        await bounded(changed.wait())
        replacement = asyncio.create_task(second_host.run(second_stopped))
        await bounded(second.fences.started.wait())
        with pytest.raises(CandidateClientError):
            await connection.client.select_route(0, "dock_settings")
        assert open_count == 1 and second.discover_calls == 0
        await connection.close()
        fresh = await connector.open(lambda: None)
        assert (await fresh.client.snapshot()).generation == 0
        assert open_count == 2 and second.discover_calls == 0
        await fresh.close()
    finally:
        await connector.close()
        stopped.set()
        second_stopped.set()
        await asyncio.gather(run, *((replacement,) if replacement else ()), return_exceptions=True)
        if replacement is None:
            await second.control.stop()


@pytest.mark.integration
async def test_real_same_unique_loss_and_reacquire_does_not_revive_client(
    candidate_address: str,
) -> None:
    fake = Setup()
    server, client = bus(candidate_address), bus(candidate_address)
    host = CandidateSessionHost(
        fake.control, bus_factory=server.connect, fences_factory=fake.make_fences
    )
    stopped = asyncio.Event()
    run = asyncio.create_task(host.run(stopped))

    async def opened() -> Bus:
        return await client.connect()

    connector = CandidateClientConnector(bus_factory=opened)
    changed = asyncio.Event()
    try:
        await bounded(fake.fences.started.wait())
        connection = await connector.open(changed.set)
        await server.release_name(BUS_NAME)
        await server.request_name(BUS_NAME, NameFlag.DO_NOT_QUEUE)
        await bounded(changed.wait())
        with pytest.raises(CandidateClientError):
            await connection.client.select_route(0, "dock_settings")
        assert fake.discover_calls == 0 and not fake.factories.events
        await connection.close()
    finally:
        await connector.close()
        stopped.set()
        await bounded(run)
