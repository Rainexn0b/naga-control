"""Native client against a fake v1 exporter on a real private bus.

Every hardware/input/topology boundary stays fake; only the D-Bus framing
is real, and only on the spawned private address. Needs ``dbus-daemon``.
"""

import select
import shutil
import subprocess
from collections.abc import Callable, Iterator
from importlib import import_module
from pathlib import Path
from typing import Protocol, cast

import pytest
from dbus_next.constants import MessageType, NameFlag, RequestNameReply
from dbus_next.message import Message
from private_bus_temp_fakes import private_temp_directory
from transport_handover_fakes import (
    FakePeer,
    bounded,
    capture_loop_errors,
    make_route,
    make_snapshot,
    reset_ids,
)

from naga_control.adapters.openrazer.transport_handover_client import (
    connect_transport_handover,
    outcome_request,
)
from naga_control.adapters.openrazer.transport_handover_wire import (
    dumps_begin_reply,
    dumps_outcome,
    dumps_snapshot,
    loads_begin_request,
    loads_complete_request,
    loads_ticket_request,
)
from naga_control.domain.transport_handover import (
    CONSUMER_NAME,
    ERROR_PREFIX,
    INTERFACE,
    OBJECT_PATH,
    SCHEMA_VERSION,
    BeginRequest,
    CompleteRequest,
    HandoverError,
    Snapshot,
)

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _ids() -> None:
    reset_ids()


@pytest.fixture
def private_address() -> Iterator[str]:
    import os

    executable = shutil.which("dbus-daemon")
    if executable is None:
        pytest.skip("private protocol test requires dbus-daemon")
    for var in (
        "DBUS_SESSION_BUS_ADDRESS",
        "DBUS_SYSTEM_BUS_ADDRESS",
        "DBUS_STARTER_ADDRESS",
        "DBUS_STARTER_BUS_TYPE",
    ):
        os.environ.pop(var, None)
    with private_temp_directory("naga-handover-") as directory:
        process = subprocess.Popen(
            [
                executable,
                "--session",
                "--nofork",
                "--print-address=1",
                "--address=unix:path=" + str(Path(directory) / "bus"),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            assert process.stdout is not None
            assert select.select([process.stdout], [], [], 3)[0]
            address = process.stdout.readline().strip()
            assert address.startswith("unix:path=" + str(directory))
            yield address
        finally:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
            if process.stdout is not None:
                process.stdout.close()
            if process.stderr is not None:
                process.stderr.close()


class PrivateBus(Protocol):
    async def connect(self) -> None: ...

    async def request_name(self, name: str, flags: NameFlag) -> RequestNameReply: ...

    def add_message_handler(self, handler: Callable[[Message], Message | bool | None]) -> None: ...

    async def call(self, message: Message) -> Message | None: ...

    def disconnect(self) -> None: ...


def _bus(address: str) -> PrivateBus:
    factory = cast("Callable[..., PrivateBus]", import_module("dbus_next.aio").MessageBus)
    return factory(bus_address=address)


class FakeExporter:
    """Contract-shaped producer stand-in with sender authorization."""

    def __init__(self, peer: FakePeer, server_name: str) -> None:
        self._peer = peer
        self._server_name = server_name
        self._authorized: set[str] = set()

    def authorize(self, unique_name: str) -> None:
        self._authorized.add(unique_name)

    def handle(self, message: Message) -> Message | bool | None:
        if message.message_type is not MessageType.METHOD_CALL:
            return None
        if message.path != OBJECT_PATH:
            return None
        if message.interface == "org.freedesktop.DBus.Introspectable":
            if message.member != "Introspect":
                return None
            xml = (
                f'<node><interface name="{INTERFACE}">'
                "<method name='GetSnapshot'/><method name='Begin'/>"
                "<method name='Complete'/><method name='GetOutcome'/>"
                "<method name='Abort'/></interface></node>"
            )
            return Message.new_method_return(message, signature="s", body=[xml])
        if message.interface != INTERFACE:
            return None
        sender = message.sender or ""
        if sender not in self._authorized:
            return Message.new_error(
                message, ERROR_PREFIX + ".Unauthorized", "fixed sanitized failure"
            )
        try:
            if message.member == "GetSnapshot":
                if message.body != []:
                    raise HandoverError("InvalidRequest")
                payload = dumps_snapshot(self._peer.snapshot)
            elif message.member == "Begin":
                reply = self._peer.begin_core(loads_begin_request(message.body[0]))
                payload = dumps_begin_reply(reply)
            elif message.member == "Complete":
                outcome = self._peer.complete_core(loads_complete_request(message.body[0]))
                payload = dumps_outcome(outcome)
            elif message.member == "GetOutcome":
                outcome = self._peer.outcome_core(loads_ticket_request(message.body[0]))
                payload = dumps_outcome(outcome)
            elif message.member == "Abort":
                outcome = self._peer.abort_core(loads_ticket_request(message.body[0]))
                payload = dumps_outcome(outcome)
            else:
                raise HandoverError("InvalidRequest")
        except HandoverError as error:
            return Message.new_error(
                message, ERROR_PREFIX + "." + error.kind, "fixed sanitized failure"
            )
        except Exception:
            return Message.new_error(
                message, ERROR_PREFIX + ".Unavailable", "fixed sanitized failure"
            )
        return Message.new_method_return(message, signature="s", body=[payload])


def _snapshot() -> Snapshot:
    wired = make_route("wired", ancestor="/sys/devices/pci0000:00/usb1/1-1")
    hyper = make_route("hyperspeed", ancestor="/sys/devices/pci0000:00/usb1/1-2")
    return make_snapshot([wired, hyper])


async def test_private_bus_round_trip_with_sender_auth(private_address: str) -> None:
    server = _bus(private_address)
    intruder = _bus(private_address)
    peer = FakePeer(_snapshot())
    exporter = FakeExporter(peer, "org.razer.NagaTransportHandoverCandidate1")
    with capture_loop_errors() as records:
        await bounded(server.connect())
        server.add_message_handler(exporter.handle)
        reply = await bounded(
            server.request_name("org.razer.NagaTransportHandoverCandidate1", NameFlag.DO_NOT_QUEUE)
        )
        assert reply is RequestNameReply.PRIMARY_OWNER
        client = await bounded(connect_transport_handover(private_address))
        try:
            exporter.authorize(await _consumer_owner(server))
            snapshot = await bounded(client.get_snapshot())
            assert snapshot.revision == peer.snapshot.revision
            target = snapshot.routes[0].route_id
            begin = await bounded(
                client.begin(
                    BeginRequest(
                        schema_version=SCHEMA_VERSION,
                        incarnation=snapshot.incarnation,
                        revision=snapshot.revision,
                        target_route_id=target,
                    )
                )
            )
            assert begin.phase == "awaiting_cleanup"
            outcome = await bounded(
                client.complete(
                    CompleteRequest(
                        schema_version=SCHEMA_VERSION,
                        ticket=begin.ticket,
                        source_lease_id=begin.source_lease_id,
                        cleanup_complete=True,
                    )
                )
            )
            assert outcome.status == "owned" and outcome.remapping_ready is False
            assert outcome.lease_id is not None
            assert (await bounded(client.get_outcome(outcome_request(begin.ticket)))).status == (
                "owned"
            )
            assert (await bounded(client.abort(outcome_request(begin.ticket)))).status == "owned"
            assert peer.activations == 1

            await bounded(intruder.connect())
            raw = Message(
                destination=client.server_owner,
                path=OBJECT_PATH,
                interface=INTERFACE,
                member="GetSnapshot",
                signature="",
                body=[],
            )
            intruder_reply = await bounded(intruder.call(raw))
            assert intruder_reply is not None
            assert intruder_reply.message_type is MessageType.ERROR
            assert intruder_reply.error_name == ERROR_PREFIX + ".Unauthorized"
        finally:
            await client.close()
            intruder.disconnect()
            server.disconnect()
    assert records == []


async def _consumer_owner(server: PrivateBus) -> str:
    reply = await bounded(
        server.call(
            Message(
                destination="org.freedesktop.DBus",
                path="/org/freedesktop/DBus",
                interface="org.freedesktop.DBus",
                member="GetNameOwner",
                signature="s",
                body=[CONSUMER_NAME],
            )
        )
    )
    if reply is None:
        raise AssertionError("missing name owner reply")
    owner = reply.body[0]
    assert type(owner) is str
    return owner


async def test_private_bus_owner_loss_invalidates_client(private_address: str) -> None:
    import asyncio

    server = _bus(private_address)
    peer = FakePeer(_snapshot())
    exporter = FakeExporter(peer, "org.razer.NagaTransportHandoverCandidate1")
    with capture_loop_errors() as records:
        await bounded(server.connect())
        server.add_message_handler(exporter.handle)
        assert (
            await bounded(
                server.request_name(
                    "org.razer.NagaTransportHandoverCandidate1", NameFlag.DO_NOT_QUEUE
                )
            )
            is RequestNameReply.PRIMARY_OWNER
        )
        client = await bounded(connect_transport_handover(private_address))
        try:
            exporter.authorize(await _consumer_owner(server))
            assert not client.invalid
            server.disconnect()
            for _ in range(100):
                if client.invalid:
                    break
                await asyncio.sleep(0.05)
            assert client.invalid
            with pytest.raises(HandoverError) as caught:
                await bounded(client.get_snapshot())
            assert caught.value.kind == "Stale"
            assert peer.activations == 0
        finally:
            await client.close()
    assert records == []
