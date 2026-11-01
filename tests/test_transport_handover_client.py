"""Native client tests: explicit bus, pinned owner, no re-acquisition."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable

import pytest
from dbus_next.constants import MessageType, NameFlag, RequestNameReply
from dbus_next.errors import DBusError
from dbus_next.message import Message
from transport_handover_fakes import (
    FakePeer,
    bounded,
    capture_loop_errors,
    make_route,
    make_snapshot,
    reset_ids,
)

from naga_control.adapters.openrazer.transport_handover_client import (
    MessageHandler,
    TransportHandoverClient,
    connect_transport_handover,
    outcome_request,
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
)


@pytest.fixture(autouse=True)
def _ids() -> None:
    reset_ids()


@pytest.fixture(autouse=True)
def _isolated_bus_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "DBUS_SESSION_BUS_ADDRESS",
        "DBUS_SYSTEM_BUS_ADDRESS",
        "DBUS_STARTER_ADDRESS",
        "DBUS_STARTER_BUS_TYPE",
    ):
        monkeypatch.delenv(var, raising=False)


class FakeBus:
    def __init__(
        self,
        peer: FakePeer,
        registry: dict[str, FakeBus],
        *,
        introspect_ok: bool = True,
    ) -> None:
        self._peer = peer
        self._registry = registry
        self._introspect_ok = introspect_ok
        self._unique = ":1.90"
        self.server_owner = ":1.50"
        self._serial = 0
        self.connected = False
        self.disconnected = False
        self.released: list[str] = []
        self.rpc_calls: list[str] = []
        self.name_queries = 0
        self.script_error: DBusError | None = None
        self.malformed: str | None = None
        self._handlers: list[MessageHandler] = []
        self.matched: list[str] = []
        self.consumer_lost = False
        self.add_match_hook: Callable[[], None] | None = None
        self.introspect_hook: Callable[[], None] | None = None
        self.pre_reply_hook: Callable[[str], None] | None = None
        self.spoof_sender: str | None = None
        self.spoof_error: str | None = None
        self.fail_add = 0
        self.remove_error: Exception | None = None
        self.release_error: HandoverError | None = None
        self.release_gate: asyncio.Event | None = None
        self.call_gate: asyncio.Event | None = None
        self.disconnect_calls = 0
        self.disconnect_error: Exception | None = None
        self.connect_error: Exception | None = None

    @property
    def unique_name(self) -> str | None:
        return self._unique

    async def connect(self) -> None:
        if self.connect_error is not None:
            raise self.connect_error
        self.connected = True

    async def request_name(self, name: str, flags: NameFlag) -> RequestNameReply:
        assert name == CONSUMER_NAME and flags is NameFlag.DO_NOT_QUEUE
        holder = self._registry.get(name)
        if holder is not None and holder is not self:
            return RequestNameReply.EXISTS
        self._registry[name] = self
        return RequestNameReply.PRIMARY_OWNER

    async def release_name(self, name: str) -> object:
        gate = self.release_gate
        if gate is not None:
            await gate.wait()
        if self.release_error is not None:
            raise self.release_error
        self.released.append(name)
        if self._registry.get(name) is self:
            del self._registry[name]
        from dbus_next.constants import ReleaseNameReply

        return ReleaseNameReply.RELEASED

    def add_message_handler(self, handler: MessageHandler) -> None:
        if self.fail_add > 0:
            self.fail_add -= 1
            raise RuntimeError("scripted handler installation failure")
        self._handlers.append(handler)

    def remove_message_handler(self, handler: MessageHandler) -> None:
        if self.remove_error is not None:
            raise self.remove_error
        if handler in self._handlers:
            self._handlers.remove(handler)

    def disconnect(self) -> None:
        self.disconnect_calls += 1
        if self.disconnect_error is not None:
            raise self.disconnect_error
        self.disconnected = True

    def _reply_serial(self, message: Message) -> int:
        self._serial += 1
        return message.serial or self._serial

    def emit_owner_change(self, name: str, old: str, new: str) -> None:
        message = Message(
            sender="org.freedesktop.DBus",
            path="/org/freedesktop/DBus",
            interface="org.freedesktop.DBus",
            member="NameOwnerChanged",
            signature="sss",
            body=[name, old, new],
            message_type=MessageType.SIGNAL,
        )
        for handler in list(self._handlers):
            handler(message)

    async def call(self, message: Message) -> Message | None:
        gate = self.call_gate
        if gate is not None:
            await gate.wait()
        if message.interface == "org.freedesktop.DBus" and message.member == "AddMatch":
            self.matched.append(message.body[0] if message.body else "")
            if self.add_match_hook is not None:
                self.add_match_hook()
            return Message(
                message_type=MessageType.METHOD_RETURN,
                reply_serial=self._reply_serial(message),
                sender="org.freedesktop.DBus",
                signature="",
                body=[],
            )
        if message.interface == "org.freedesktop.DBus" and message.member == "GetNameOwner":
            self.name_queries += 1
            wanted = message.body[0] if message.body else ""
            if wanted == CONSUMER_NAME:
                owner = "" if self.consumer_lost else self._unique
            else:
                owner = self.server_owner
            return Message(
                message_type=MessageType.METHOD_RETURN,
                reply_serial=self._reply_serial(message),
                sender="org.freedesktop.DBus",
                signature="s",
                body=[owner],
            )
        if message.member == "Introspect":
            assert message.destination == self.server_owner
            if self.introspect_hook is not None:
                self.introspect_hook()
            if not self._introspect_ok:
                return Message.new_error(message, "org.freedesktop.DBus.Error.Failed", "no")
            xml = f'<node><interface name="{INTERFACE}"/></node>'
            return Message(
                message_type=MessageType.METHOD_RETURN,
                reply_serial=self._reply_serial(message),
                sender=self.server_owner,
                signature="s",
                body=[xml],
            )
        return await self._handover(message)

    async def _handover(self, message: Message) -> Message:
        from naga_control.adapters.openrazer.transport_handover_wire import (
            dumps_begin_reply,
            dumps_outcome,
            dumps_snapshot,
            loads_begin_request,
            loads_complete_request,
            loads_ticket_request,
        )

        assert message.destination == self.server_owner
        assert message.path == OBJECT_PATH and message.interface == INTERFACE
        self.rpc_calls.append(message.member)
        if self.pre_reply_hook is not None:
            self.pre_reply_hook(message.member)
        if self.script_error is not None:
            raise self.script_error
        if self.spoof_error is not None:
            return Message.new_error(message, self.spoof_error, "raw body must never surface")
        try:
            if message.member == "GetSnapshot":
                assert message.body == []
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
                raise AssertionError("unknown member")
        except HandoverError as error:
            return Message.new_error(
                message, ERROR_PREFIX + "." + error.kind, "fixed sanitized failure"
            )
        if self.malformed is not None:
            payload = self.malformed
        return Message(
            message_type=MessageType.METHOD_RETURN,
            reply_serial=self._reply_serial(message),
            sender=self.spoof_sender or self.server_owner,
            signature="s",
            body=[payload],
        )


def _setup() -> tuple[FakePeer, dict[str, FakeBus]]:
    peer = FakePeer(make_snapshot([make_route("wired")]))
    return peer, {}


async def _connect(peer: FakePeer, registry: dict[str, FakeBus]) -> TransportHandoverClient:
    bus = FakeBus(peer, registry)
    return await connect_transport_handover(
        "unix:path=/tmp/opencode/fake-bus", bus_factory=lambda _: bus
    )


async def test_explicit_address_required_and_env_ignored() -> None:
    peer, registry = _setup()
    os.environ["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/tmp/opencode/ignored"
    try:
        with pytest.raises(HandoverError):
            await connect_transport_handover("", bus_factory=lambda _: FakeBus(peer, registry))
        with pytest.raises(HandoverError):
            await connect_transport_handover(  # type: ignore[arg-type]
                None,  # type: ignore[arg-type]
                bus_factory=lambda _: FakeBus(peer, registry),
            )
    finally:
        del os.environ["DBUS_SESSION_BUS_ADDRESS"]
    assert registry == {}


async def test_happy_path_uses_pinned_owner() -> None:
    with capture_loop_errors() as records:
        peer, registry = _setup()
        bus = FakeBus(peer, registry)
        client = await connect_transport_handover(
            "unix:path=/tmp/opencode/fake-bus", bus_factory=lambda _: bus
        )
        try:
            snapshot = await bounded(client.get_snapshot())
            assert snapshot.revision == peer.snapshot.revision
            target = snapshot.routes[0].route_id
            reply = await bounded(
                client.begin(
                    BeginRequest(
                        schema_version=SCHEMA_VERSION,
                        incarnation=snapshot.incarnation,
                        revision=snapshot.revision,
                        target_route_id=target,
                    )
                )
            )
            assert reply.target_route_id == target
            outcome = await bounded(
                client.complete(
                    CompleteRequest(
                        schema_version=SCHEMA_VERSION,
                        ticket=reply.ticket,
                        source_lease_id=reply.source_lease_id,
                        cleanup_complete=True,
                    )
                )
            )
            assert outcome.status == "owned" and outcome.remapping_ready is False
            assert outcome.lease_id is not None
            assert any("NameOwnerChanged" in rule for rule in bus.matched)
            assert (await bounded(client.get_outcome(outcome_request(reply.ticket)))).status == (
                "owned"
            )
            assert (await bounded(client.abort(outcome_request(reply.ticket)))).status == "owned"
            assert peer.activations == 1
            assert client.server_owner == ":1.50"
        finally:
            await client.close()
    assert records == []


async def test_duplicate_construct_is_busy_without_replace() -> None:
    peer, registry = _setup()
    first = await _connect(peer, registry)
    try:
        second_bus = FakeBus(peer, registry)
        with pytest.raises(HandoverError) as caught:
            await connect_transport_handover(
                "unix:path=/tmp/opencode/fake-bus",
                bus_factory=lambda _: second_bus,
            )
        assert caught.value.kind == "Busy"
        assert second_bus.disconnected
        assert not first.invalid
    finally:
        await first.close()


async def test_factory_failure_closes_owned_bus() -> None:
    peer, registry = _setup()
    bus = FakeBus(peer, registry, introspect_ok=False)
    with pytest.raises(HandoverError):
        await connect_transport_handover(
            "unix:path=/tmp/opencode/fake-bus", bus_factory=lambda _: bus
        )
    assert bus.disconnected
    assert CONSUMER_NAME not in registry


async def test_server_owner_change_invalidates_writes_forever() -> None:
    peer, registry = _setup()
    client = await _connect(peer, registry)
    try:
        bus = client._bus  # type: ignore[attr-defined]
        assert type(bus) is FakeBus
        queries_before = bus.name_queries
        bus.emit_owner_change("org.razer.NagaTransportHandoverCandidate1", ":1.50", ":1.51")
        assert client.invalid
        bus.server_owner = ":1.50"
        bus.emit_owner_change("org.razer.NagaTransportHandoverCandidate1", ":1.51", ":1.50")
        with pytest.raises(HandoverError) as caught:
            await client.get_snapshot()
        assert caught.value.kind == "Stale"
        assert bus.name_queries == queries_before
    finally:
        await client.close()


async def test_consumer_name_loss_invalidates_client() -> None:
    peer, registry = _setup()
    client = await _connect(peer, registry)
    try:
        bus = client._bus  # type: ignore[attr-defined]
        assert type(bus) is FakeBus
        bus.emit_owner_change(CONSUMER_NAME, ":1.90", "")
        assert client.invalid
        with pytest.raises(HandoverError) as caught:
            await client.get_snapshot()
        assert caught.value.kind == "Stale"
    finally:
        await client.close()
