"""Client/coordinator races: cancel, close, owner loss, sender, errors.

Proves outer cancellation never abandons the owned cleanup, late replies
are rejected after owner loss, the AddMatch construction race fails
closed, unexpected senders never yield readiness, and error text stays
fixed and redacted.
"""

import asyncio

import pytest
from dbus_next.errors import DBusError
from test_transport_handover_client import FakeBus
from transport_handover_fakes import (
    FakePeer,
    bounded,
    capture_loop_errors,
    make_route,
    make_snapshot,
    reset_ids,
)

from naga_control.adapters.openrazer.transport_handover_client import (
    TransportHandoverClient,
    connect_transport_handover,
)
from naga_control.domain.transport_handover import CONSUMER_NAME, ERROR_PREFIX, HandoverError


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


async def _make_client() -> tuple[FakePeer, FakeBus, TransportHandoverClient]:
    peer = FakePeer(make_snapshot([make_route("wired")]))
    bus = FakeBus(peer, {})
    client = await connect_transport_handover(
        "unix:path=/tmp/opencode/fake-bus", bus_factory=lambda _: bus
    )
    return peer, bus, client


async def test_late_owner_loss_rejects_begin_reply() -> None:
    with capture_loop_errors() as records:
        _peer, bus, client = await _make_client()
        try:
            snapshot = await bounded(client.get_snapshot())
            target = snapshot.routes[0].route_id
            from naga_control.domain.transport_handover import SCHEMA_VERSION, BeginRequest

            bus.pre_reply_hook = lambda member: (
                bus.emit_owner_change("org.razer.NagaTransportHandoverCandidate1", ":1.50", "")
                if member == "Begin"
                else None
            )
            with pytest.raises(HandoverError) as lost:
                await bounded(
                    client.begin(
                        BeginRequest(
                            schema_version=SCHEMA_VERSION,
                            incarnation=snapshot.incarnation,
                            revision=snapshot.revision,
                            target_route_id=target,
                        )
                    )
                )
            assert lost.value.kind == "Stale"
            assert "complete" not in bus.rpc_calls
        finally:
            await client.close()
    assert records == []


async def test_late_owner_loss_rejects_complete_reply() -> None:
    with capture_loop_errors() as records:
        peer, bus, client = await _make_client()
        try:
            from naga_control.domain.transport_handover import (
                SCHEMA_VERSION,
                BeginRequest,
                CompleteRequest,
            )

            snapshot = await bounded(client.get_snapshot())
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
            bus.pre_reply_hook = lambda member: (
                bus.emit_owner_change("org.razer.NagaTransportHandoverCandidate1", ":1.50", "")
                if member == "Complete"
                else None
            )
            with pytest.raises(HandoverError) as lost:
                await bounded(
                    client.complete(
                        CompleteRequest(
                            schema_version=SCHEMA_VERSION,
                            ticket=reply.ticket,
                            source_lease_id=reply.source_lease_id,
                            cleanup_complete=True,
                        )
                    )
                )
            assert lost.value.kind == "Stale"
            assert peer.activations == 1
        finally:
            await client.close()
    assert records == []


async def test_factory_add_match_race_fails_closed() -> None:
    with capture_loop_errors() as records:
        peer = FakePeer(make_snapshot([make_route("wired")]))
        bus = FakeBus(peer, {})
        bus.add_match_hook = lambda: bus.emit_owner_change(
            "org.razer.NagaTransportHandoverCandidate1", ":1.50", ":1.51"
        )
        with pytest.raises(HandoverError) as caught:
            await connect_transport_handover(
                "unix:path=/tmp/opencode/fake-bus", bus_factory=lambda _: bus
            )
        assert caught.value.kind == "Stale"
        assert bus.disconnected
        assert "org.nagacontrol.TransportHandoverCandidate1" in bus.released
    assert records == []


async def test_factory_consumer_lease_loss_fails_closed() -> None:
    with capture_loop_errors() as records:
        peer = FakePeer(make_snapshot([make_route("wired")]))
        bus = FakeBus(peer, {})

        def lose_lease() -> None:
            bus.consumer_lost = True
            bus.emit_owner_change("org.nagacontrol.TransportHandoverCandidate1", ":1.90", "")

        bus.add_match_hook = lose_lease
        with pytest.raises(HandoverError) as caught:
            await connect_transport_handover(
                "unix:path=/tmp/opencode/fake-bus", bus_factory=lambda _: bus
            )
        assert caught.value.kind == "Stale"
        assert bus.disconnected
    assert records == []


async def test_unexpected_reply_sender_rejected() -> None:
    with capture_loop_errors() as records:
        _peer, bus, client = await _make_client()
        try:
            bus.spoof_sender = ":1.99"
            with pytest.raises(HandoverError) as caught:
                await bounded(client.get_snapshot())
            assert caught.value.kind == "Stale"
            assert client.invalid
        finally:
            await client.close()
    assert records == []


async def test_malformed_error_reply_maps_fixed_redacted() -> None:
    with capture_loop_errors() as records:
        _peer, bus, client = await _make_client()
        try:
            bus.spoof_error = "org.example.Bogus"
            with pytest.raises(HandoverError) as caught:
                await bounded(client.get_snapshot())
            assert caught.value.kind == "Unavailable"
            assert "must never surface" not in str(caught.value)
        finally:
            await client.close()
    assert records == []


async def test_dbus_error_mapping_and_malformed_reply() -> None:
    _peer, bus, client = await _make_client()
    try:
        bus.script_error = DBusError(ERROR_PREFIX + ".Busy", "fixed")
        with pytest.raises(HandoverError) as caught:
            await bounded(client.get_snapshot())
        assert caught.value.kind == "Busy"
        bus.script_error = DBusError("org.freedesktop.DBus.Error.Unknown", "weird")
        with pytest.raises(HandoverError) as caught:
            await bounded(client.get_snapshot())
        assert caught.value.kind == "Unavailable"
        bus.script_error = None
        bus.malformed = '{"schema_version":1'
        with pytest.raises(HandoverError) as caught:
            await bounded(client.get_snapshot())
        assert caught.value.kind == "InvalidRequest"
    finally:
        await client.close()


async def test_close_is_idempotent_and_releases() -> None:
    _peer, bus, client = await _make_client()
    await client.close()
    await client.close()
    assert bus.released == [CONSUMER_NAME]
    assert bus.disconnect_calls == 1
    with pytest.raises(HandoverError):
        await bounded(client.get_snapshot())


async def test_late_owner_loss_rejects_snapshot_reply() -> None:
    with capture_loop_errors() as records:
        _peer, bus, client = await _make_client()
        try:
            bus.pre_reply_hook = lambda member: bus.emit_owner_change(
                "org.razer.NagaTransportHandoverCandidate1", ":1.50", ""
            )
            with pytest.raises(HandoverError) as lost:
                await bounded(client.get_snapshot())
            assert lost.value.kind == "Stale"
            assert client.invalid
        finally:
            await client.close()
    assert records == []


async def test_factory_consumer_reacquire_still_stale() -> None:
    with capture_loop_errors() as records:
        peer = FakePeer(make_snapshot([make_route("wired")]))
        registry: dict[str, FakeBus] = {}
        bus = FakeBus(peer, registry)

        def reacquire() -> None:
            bus.consumer_lost = True
            bus.emit_owner_change(CONSUMER_NAME, ":1.90", "")
            bus.consumer_lost = False
            bus.emit_owner_change(CONSUMER_NAME, "", ":1.90")

        bus.introspect_hook = reacquire
        with pytest.raises(HandoverError) as caught:
            await connect_transport_handover(
                "unix:path=/tmp/opencode/fake-bus", bus_factory=lambda _: bus
            )
        assert caught.value.kind == "Stale"
        assert bus.released == [CONSUMER_NAME]
        assert CONSUMER_NAME not in registry
        assert bus.disconnect_calls == 1
    assert records == []


async def test_factory_failures_preserve_fixed_primary() -> None:
    with capture_loop_errors() as records:
        peer = FakePeer(make_snapshot([make_route("wired")]))
        reg: dict[str, FakeBus] = {}
        bus = FakeBus(peer, reg)
        secret = "SECRET-RAW-CONNECT-FAILURE"
        bus.connect_error = OSError(secret)
        with pytest.raises(HandoverError) as c1:
            await connect_transport_handover(
                "unix:path=/tmp/opencode/fake-bus", bus_factory=lambda _: bus
            )
        assert c1.value.kind == "Unavailable" and secret not in str(c1.value)
        assert bus.disconnect_calls == 1 and reg == {}
        peer2 = FakePeer(make_snapshot([make_route("wired")]))
        reg2: dict[str, FakeBus] = {}
        bus2 = FakeBus(peer2, reg2)
        bus2.fail_add = 1
        with pytest.raises(HandoverError) as c2:
            await connect_transport_handover(
                "unix:path=/tmp/opencode/fake-bus", bus_factory=lambda _: bus2
            )
        assert c2.value.kind == "Unavailable" and bus2.disconnect_calls == 1 and reg2 == {}
        peer3 = FakePeer(make_snapshot([make_route("wired")]))
        reg3: dict[str, FakeBus] = {}
        bus3 = FakeBus(peer3, reg3)
        bus3.introspect_hook = lambda: setattr(bus3, "fail_add", 1)
        with pytest.raises(HandoverError) as c3:
            await connect_transport_handover(
                "unix:path=/tmp/opencode/fake-bus", bus_factory=lambda _: bus3
            )
        assert c3.value.kind == "Unavailable" and bus3.disconnect_calls == 1
        assert bus3.released == [CONSUMER_NAME] and CONSUMER_NAME not in reg3
        peer4 = FakePeer(make_snapshot([make_route("wired")]))
        reg4: dict[str, FakeBus] = {}
        bus4 = FakeBus(peer4, reg4, introspect_ok=False)
        bus4.disconnect_error = OSError("raw disconnect must never surface")
        with pytest.raises(HandoverError) as c4:
            await connect_transport_handover(
                "unix:path=/tmp/opencode/fake-bus", bus_factory=lambda _: bus4
            )
        assert c4.value.kind == "Unavailable" and bus4.disconnect_calls == 1
        assert bus4.released == [CONSUMER_NAME] and CONSUMER_NAME not in reg4
    assert records == []


async def test_close_gated_release_two_waiter_cancel() -> None:
    with capture_loop_errors() as records:
        _p, bus, client = await _make_client()
        gate = asyncio.Event()
        bus.release_gate = gate
        first = asyncio.create_task(client.close())
        second = asyncio.create_task(client.close())
        await asyncio.sleep(0.05)
        first.cancel()
        second.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        with pytest.raises(asyncio.CancelledError):
            await second
        assert bus.disconnect_calls == 0
        gate.set()
        await bounded(client.close())
        assert bus.released == [CONSUMER_NAME]
        assert bus.disconnect_calls == 1
        with pytest.raises(HandoverError):
            await bounded(client.get_snapshot())
    assert records == []


async def test_close_failures_disconnect_once() -> None:
    """Truthful barrier: failures raise the same fixed error, one attempt each."""
    with capture_loop_errors() as records:
        _p, bus, client = await _make_client()
        bus.release_error = HandoverError("Unavailable")
        with pytest.raises(HandoverError) as first:
            await bounded(client.close())
        assert first.value.kind == "Unavailable"
        with pytest.raises(HandoverError) as second:
            await bounded(client.close())
        assert second.value is first.value
        assert bus.disconnect_calls == 1
        assert bus.released == []
        _p2, bus2, client2 = await _make_client()
        bus2.disconnect_error = OSError("raw disconnect must never surface")
        with pytest.raises(HandoverError) as third:
            await bounded(client2.close())
        assert third.value.kind == "Unavailable"
        assert "must never surface" not in str(third.value)
        with pytest.raises(HandoverError) as fourth:
            await bounded(client2.close())
        assert fourth.value is third.value
        assert bus2.disconnect_calls == 1
    assert records == []


async def test_factory_cancel_completes_cleanup() -> None:
    with capture_loop_errors() as records:
        peer = FakePeer(make_snapshot([make_route("wired")]))
        reg: dict[str, FakeBus] = {}
        bus = FakeBus(peer, reg)
        gate = asyncio.Event()
        bus.call_gate = gate
        task = asyncio.create_task(
            connect_transport_handover(
                "unix:path=/tmp/opencode/fake-bus", bus_factory=lambda _: bus
            )
        )
        await asyncio.sleep(0.05)
        task.cancel()
        gate.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert bus.released == [CONSUMER_NAME]
        assert CONSUMER_NAME not in reg
        assert bus.disconnect_calls == 1
    assert records == []
