"""Truthful native close/shutdown: no false clean ACK on teardown failure."""

from __future__ import annotations

import asyncio
import traceback

import pytest
from test_transport_handover_client import FakeBus
from transport_handover_fakes import (
    FakeCleanupOwner,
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
from naga_control.application.transport_handover import TransportHandoverCoordinator
from naga_control.domain.transport_handover import CONSUMER_NAME, HandoverError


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


def _assert_redacted(error: HandoverError, secret: str) -> None:
    assert secret not in str(error)
    assert secret not in repr(error)
    formatted = "".join(traceback.format_exception(type(error), error, error.__traceback__))
    assert secret not in formatted
    assert error.__cause__ is None
    assert error.__context__ is None


async def test_counterexample_disconnect_failure_no_false_ack() -> None:
    """OSError on disconnect must raise the same fixed error, once only."""
    with capture_loop_errors() as records:
        _peer, bus, client = await _make_client()
        secret = "SECRET-SYNTHETIC-DISCONNECT-001"
        bus.disconnect_error = OSError(secret)
        with pytest.raises(HandoverError) as first:
            await bounded(client.close())
        assert first.value.kind == "Unavailable"
        _assert_redacted(first.value, secret)
        with pytest.raises(HandoverError) as second:
            await bounded(client.close())
        assert second.value is first.value
        assert bus.disconnect_calls == 1
        assert bus.released == [CONSUMER_NAME]
        assert bus.disconnected is False
    assert records == []


async def test_close_remove_failure_attempts_all() -> None:
    with capture_loop_errors() as records:
        _peer, bus, client = await _make_client()
        secret = "SECRET-SYNTHETIC-REMOVE-002"
        bus.remove_error = RuntimeError(secret)
        with pytest.raises(HandoverError) as first:
            await bounded(client.close())
        assert first.value.kind == "Unavailable"
        _assert_redacted(first.value, secret)
        with pytest.raises(HandoverError) as second:
            await bounded(client.close())
        assert second.value is first.value
        assert bus.released == [CONSUMER_NAME]
        assert bus.disconnect_calls == 1
        assert bus.disconnected is True
    assert records == []


async def test_close_release_failure_attempts_all() -> None:
    with capture_loop_errors() as records:
        _peer, bus, client = await _make_client()
        injected = HandoverError("Unavailable")
        bus.release_error = injected
        with pytest.raises(HandoverError) as first:
            await bounded(client.close())
        assert first.value is injected
        with pytest.raises(HandoverError) as second:
            await bounded(client.close())
        assert second.value is injected
        assert bus.released == []
        assert bus.disconnect_calls == 1
        assert bus.disconnected is True
    assert records == []


async def test_close_disconnect_failure_exact_identity() -> None:
    with capture_loop_errors() as records:
        _peer, bus, client = await _make_client()
        secret = "SECRET-SYNTHETIC-DISCONNECT-003"
        bus.disconnect_error = OSError(secret)
        with pytest.raises(HandoverError) as first:
            await bounded(client.close())
        _assert_redacted(first.value, secret)
        calls_after_first = bus.disconnect_calls
        with pytest.raises(HandoverError) as second:
            await bounded(client.close())
        assert second.value is first.value
        assert bus.disconnect_calls == calls_after_first == 1
    assert records == []


async def test_gated_release_two_cancels_third_joins_failure() -> None:
    """Two waiter cancels never cancel the owned task; third join replays."""
    with capture_loop_errors() as records:
        _peer, bus, client = await _make_client()
        injected = HandoverError("Unavailable")
        bus.release_error = injected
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
        with pytest.raises(HandoverError) as joined:
            await bounded(client.close())
        assert joined.value is injected
        with pytest.raises(HandoverError) as again:
            await bounded(client.close())
        assert again.value is injected
        assert bus.disconnect_calls == 1
    assert records == []


async def test_close_success_idempotent() -> None:
    with capture_loop_errors() as records:
        _peer, bus, client = await _make_client()
        await bounded(client.close())
        await bounded(client.close())
        assert bus.released == [CONSUMER_NAME]
        assert bus.disconnect_calls == 1
        assert bus.disconnected is True
        with pytest.raises(HandoverError):
            await bounded(client.get_snapshot())
    assert records == []


async def test_factory_primary_preserved_when_cleanup_fails() -> None:
    """Handshake primary survives failing release/disconnect; one attempt each."""
    with capture_loop_errors() as records:
        peer = FakePeer(make_snapshot([make_route("wired")]))
        bus = FakeBus(peer, {}, introspect_ok=False)
        release_failure = HandoverError("Unavailable")
        bus.release_error = release_failure
        secret = "SECRET-FACTORY-DISCONNECT-004"
        bus.disconnect_error = OSError(secret)
        with pytest.raises(HandoverError) as caught:
            await connect_transport_handover(
                "unix:path=/tmp/opencode/fake-bus", bus_factory=lambda _: bus
            )
        assert caught.value.kind == "Unavailable"
        _assert_redacted(caught.value, secret)
        assert bus.disconnect_calls == 1
        assert bus.released == []
    assert records == []


async def test_factory_second_handler_failure_disconnects_once() -> None:
    with capture_loop_errors() as records:
        peer = FakePeer(make_snapshot([make_route("wired")]))
        reg: dict[str, FakeBus] = {}
        bus = FakeBus(peer, reg)
        bus.fail_add = 0
        bus.introspect_hook = lambda: setattr(bus, "fail_add", 1)
        with pytest.raises(HandoverError) as caught:
            await connect_transport_handover(
                "unix:path=/tmp/opencode/fake-bus", bus_factory=lambda _: bus
            )
        assert caught.value.kind == "Unavailable"
        assert bus.disconnect_calls == 1
        assert bus.released == [CONSUMER_NAME]
        assert CONSUMER_NAME not in reg
    assert records == []


async def test_factory_repeat_cancel_joins_cleanup() -> None:
    """Repeated cancels still join owned teardown; original cancel preserved."""
    with capture_loop_errors() as records:
        peer = FakePeer(make_snapshot([make_route("wired")]))
        reg: dict[str, FakeBus] = {}
        bus = FakeBus(peer, reg, introspect_ok=False)
        gate = asyncio.Event()
        bus.release_gate = gate
        task = asyncio.create_task(
            connect_transport_handover(
                "unix:path=/tmp/opencode/fake-bus", bus_factory=lambda _: bus
            )
        )
        await asyncio.sleep(0.1)
        assert not task.done()
        task.cancel()
        await asyncio.sleep(0.05)
        assert not task.done()
        task.cancel()
        gate.set()
        with pytest.raises(HandoverError) as caught:
            await task
        assert caught.value.kind == "Unavailable"
        assert bus.disconnect_calls == 1
        assert bus.released == [CONSUMER_NAME]
        assert CONSUMER_NAME not in reg
    assert records == []


async def test_native_close_error_reaches_coordinator_close() -> None:
    """Coordinator close replays the native failure; never a false ACK."""
    with capture_loop_errors() as records:
        _peer, bus, client = await _make_client()
        secret = "SECRET-COORDINATOR-NATIVE-005"
        bus.disconnect_error = OSError(secret)
        cleanup = FakeCleanupOwner()
        coordinator = TransportHandoverCoordinator(client, cleanup)
        with pytest.raises(HandoverError) as first:
            await bounded(coordinator.close())
        assert first.value.kind == "Unavailable"
        _assert_redacted(first.value, secret)
        with pytest.raises(HandoverError) as second:
            await bounded(coordinator.close())
        assert second.value is first.value
        assert bus.disconnect_calls == 1
        assert cleanup.stops == []
    assert records == []
