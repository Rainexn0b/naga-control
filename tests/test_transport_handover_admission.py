"""Admission failures must still run owned local cleanup exactly once.

After the local fence is attempted, Begin failures, malformed replies,
binding mismatches, and stale cancels all release held outputs, stop
grabs, and drain the old worker via one local stop (server ticket when
one arrived, else a locally minted nonce never sent remotely). No
Complete ever follows, and no false ACK is produced.
"""

import asyncio
import traceback

import pytest
from transport_handover_fakes import (
    FakeCleanupOwner,
    FakePeer,
    bounded,
    capture_loop_errors,
    fresh_id,
    make_route,
    make_snapshot,
    reset_ids,
)

from naga_control.application.transport_handover import TransportHandoverCoordinator
from naga_control.domain.transport_handover import (
    BeginReply,
    CleanupAck,
    HandoverError,
    PublishedLease,
    Snapshot,
    is_opaque_id,
    is_usb_ancestor,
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


def _dual() -> FakePeer:
    wired = make_route("wired", ancestor="/sys/devices/pci0000:00/usb1/1-1")
    hyper = make_route("hyperspeed", ancestor="/sys/devices/pci0000:00/usb1/1-2")
    return FakePeer(make_snapshot([wired, hyper]))


def _coordinator(peer: FakePeer, cleanup: FakeCleanupOwner) -> TransportHandoverCoordinator:
    return TransportHandoverCoordinator(peer, cleanup)


async def test_begin_unavailable_still_cleans_up() -> None:
    with capture_loop_errors() as records:
        peer = _dual()
        cleanup = FakeCleanupOwner()
        coordinator = _coordinator(peer, cleanup)
        peer.fail_next["begin"] = HandoverError("Unavailable")
        with pytest.raises(HandoverError) as caught:
            await bounded(coordinator.transfer())
        assert caught.value.kind == "Unavailable"
        assert cleanup.fence_calls == 1 and len(cleanup.stops) == 1
        assert cleanup.held_outputs == set() and cleanup.grabs == set()
        assert cleanup.worker_admitted is False
        assert peer.pending == {} and peer.outcomes == {}
        assert "complete" not in peer.calls and "abort" not in peer.calls
        assert peer.activations == 0
        with pytest.raises(HandoverError) as again:
            await bounded(coordinator.close())
        assert again.value is caught.value
    assert records == []


async def test_begin_busy_still_cleans_up() -> None:
    with capture_loop_errors() as records:
        peer = _dual()
        cleanup = FakeCleanupOwner()
        coordinator = _coordinator(peer, cleanup)
        peer.fail_next["begin"] = HandoverError("Busy")
        with pytest.raises(HandoverError) as caught:
            await bounded(coordinator.transfer())
        assert caught.value.kind == "Busy"
        assert len(cleanup.stops) == 1 and cleanup.held_outputs == set()
        assert "complete" not in peer.calls
        with pytest.raises(HandoverError):
            await bounded(coordinator.close())
    assert records == []


async def test_malformed_reply_still_cleans_up_without_remote_calls() -> None:
    with capture_loop_errors() as records:
        peer = _dual()
        cleanup = FakeCleanupOwner()
        coordinator = _coordinator(peer, cleanup)

        async def malformed(request: object) -> BeginReply:
            del request
            return BeginReply(1, 123, peer.snapshot.incarnation, 7, None, "x", "y")  # type: ignore[arg-type]

        peer.begin = malformed  # type: ignore[method-assign]
        with pytest.raises(HandoverError) as caught:
            await bounded(coordinator.transfer())
        assert caught.value.kind == "Stale"
        assert len(cleanup.stops) == 1 and cleanup.grabs == set()
        assert "complete" not in peer.calls and "abort" not in peer.calls
        with pytest.raises(HandoverError):
            await bounded(coordinator.close())
    assert records == []


async def test_binding_mismatch_aborts_server_ticket() -> None:
    with capture_loop_errors() as records:
        peer = _dual()
        cleanup = FakeCleanupOwner()
        coordinator = _coordinator(peer, cleanup)
        real_begin = peer.begin

        async def mismatched(request: object) -> BeginReply:
            from naga_control.domain.transport_handover import BeginRequest

            assert isinstance(request, BeginRequest)
            reply = await real_begin(request)
            return BeginReply(
                schema_version=reply.schema_version,
                ticket=reply.ticket,
                incarnation=fresh_id("wrong"),
                revision=reply.revision,
                source_lease_id=reply.source_lease_id,
                target_route_id=reply.target_route_id,
                phase=reply.phase,
            )

        peer.begin = mismatched  # type: ignore[method-assign]
        with pytest.raises(HandoverError) as caught:
            await bounded(coordinator.transfer())
        assert caught.value.kind == "Stale"
        assert len(cleanup.stops) == 1
        server_tickets = list(peer.outcomes)
        assert len(server_tickets) == 1
        assert cleanup.stops == [(server_tickets[0], None)]
        assert peer.outcomes[server_tickets[0]].status == "aborted"
        assert peer.calls.count("abort") == 1
        assert "complete" not in peer.calls and peer.activations == 0
        assert cleanup.held_outputs == set() and cleanup.worker_admitted is False
        with pytest.raises(HandoverError):
            await bounded(coordinator.close())
    assert records == []


async def test_stale_before_ticket_runs_nonce_cleanup_only() -> None:
    with capture_loop_errors() as records:
        peer = _dual()
        cleanup = FakeCleanupOwner()
        coordinator = _coordinator(peer, cleanup)
        peer.gates["get_snapshot"] = asyncio.Event()
        task = asyncio.create_task(coordinator.transfer())
        await asyncio.sleep(0.02)
        task.cancel()
        peer.gates["get_snapshot"].set()
        with pytest.raises(asyncio.CancelledError):
            await task
        with pytest.raises(HandoverError) as caught:
            await bounded(coordinator.join())
        assert caught.value.kind == "Stale"
        assert peer.calls == ["get_snapshot"]
        assert len(cleanup.stops) == 1 and cleanup.held_outputs == set()
        nonce = cleanup.stops[0][0]
        assert is_opaque_id(nonce) and peer.outcomes == {} and peer.pending == {}
        with pytest.raises(HandoverError):
            await bounded(coordinator.close())
    assert records == []


async def test_partial_fence_retains_terminal_error_and_cleans() -> None:
    with capture_loop_errors() as records:
        peer = _dual()
        cleanup = FakeCleanupOwner()
        cleanup.fence_error = HandoverError("Quarantined")
        cleanup.fence_partial = True
        coordinator = _coordinator(peer, cleanup)
        with pytest.raises(HandoverError) as caught:
            await bounded(coordinator.transfer())
        assert caught.value.kind == "Quarantined"
        assert cleanup.fence_calls == 1 and len(cleanup.stops) == 1
        assert cleanup.held_outputs == set() and cleanup.grabs == set()
        assert "begin" not in peer.calls and "complete" not in peer.calls
        with pytest.raises(HandoverError) as again:
            await bounded(coordinator.close())
        assert again.value is caught.value
    assert records == []


async def test_wrong_ack_aborts_and_holds_barrier() -> None:
    with capture_loop_errors() as records:
        peer = _dual()
        cleanup = FakeCleanupOwner()
        coordinator = _coordinator(peer, cleanup)
        real_stop = cleanup.stop

        async def wrong_ack(ticket: str, source: str | None) -> CleanupAck:
            ack = await real_stop(ticket, source)
            assert ack.cleanup_complete is True
            return CleanupAck(ticket="f" * 32, source_lease_id=source, cleanup_complete=True)

        cleanup.stop = wrong_ack  # type: ignore[method-assign]
        with pytest.raises(HandoverError) as caught:
            await bounded(coordinator.transfer())
        assert caught.value.kind == "Stale"
        assert peer.calls.count("abort") == 1
        assert "complete" not in peer.calls and peer.activations == 0
        with pytest.raises(HandoverError) as again:
            await bounded(coordinator.join())
        assert again.value is caught.value
        with pytest.raises(HandoverError):
            await bounded(coordinator.close())
    assert records == []


async def test_noop_has_no_fence_or_cleanup() -> None:
    with capture_loop_errors() as records:
        peer = _dual()
        lease = PublishedLease(
            lease_id=fresh_id("lease"), route_id=peer.snapshot.routes[0].route_id
        )
        peer.snapshot = make_snapshot(
            list(peer.snapshot.routes),
            published=lease,
            revision=peer.snapshot.revision,
            incarnation=peer.snapshot.incarnation,
        )
        cleanup = FakeCleanupOwner()
        coordinator = _coordinator(peer, cleanup)
        assert await bounded(coordinator.transfer()) is None
        assert cleanup.fence_calls == 0 and cleanup.stops == []
        assert cleanup.held_outputs == set() and cleanup.worker_admitted is False
        await bounded(coordinator.close())
    assert records == []


async def test_outcomes_never_imply_remapping_readiness() -> None:
    with capture_loop_errors() as records:
        peer = _dual()
        cleanup = FakeCleanupOwner()
        coordinator = _coordinator(peer, cleanup)
        outcome = await bounded(coordinator.transfer())
        assert outcome is not None and outcome.remapping_ready is False
        assert cleanup.worker_admitted is False and cleanup.held_outputs == set()
        assert cleanup.grabs == set()
        await bounded(coordinator.close())
    assert records == []


async def test_failure_stop_pins_old_source_lease() -> None:
    with capture_loop_errors() as records:
        snapshot = _dual().snapshot
        lease_id = fresh_id("lease")
        removed = make_route("wired", ancestor="/sys/devices/pci0000:00/usb1/1-9")
        assert snapshot.routes[0].route_id != removed.route_id
        published_snapshot = make_snapshot(
            [snapshot.routes[0], snapshot.routes[1]],
            published=PublishedLease(lease_id=lease_id, route_id=removed.route_id),
            removed=[removed],
            revision=snapshot.revision,
            incarnation=snapshot.incarnation,
        )
        peer = FakePeer(published_snapshot)
        cleanup = FakeCleanupOwner()
        coordinator = TransportHandoverCoordinator(peer, cleanup)
        peer.fail_next["begin"] = HandoverError("Unavailable")
        with pytest.raises(HandoverError) as caught:
            await bounded(coordinator.transfer())
        assert caught.value.kind == "Unavailable"
        assert len(cleanup.stops) == 1
        nonce, pinned_source = cleanup.stops[0]
        assert pinned_source == lease_id
        assert is_opaque_id(nonce) and nonce != lease_id
        assert "complete" not in peer.calls and "abort" not in peer.calls
        with pytest.raises(HandoverError):
            await bounded(coordinator.close())
    assert records == []


async def test_secrets_never_surface_in_errors_or_tracebacks() -> None:
    secret_serial = "SECRET9SERIAL"
    secret_path = "/sys/devices/pci0000:00/usb9/9-9"
    route = make_route("wired", serial=secret_serial, ancestor=secret_path)
    snapshot = make_snapshot([route])
    peer = FakePeer(snapshot)
    cleanup = FakeCleanupOwner()
    coordinator = _coordinator(peer, cleanup)
    peer.fail_next["begin"] = HandoverError("Busy")
    try:
        await bounded(coordinator.transfer())
        raise AssertionError("must raise")
    except HandoverError as error:
        assert secret_serial not in str(error) and secret_path not in str(error)
        assert secret_serial not in repr(error) and secret_path not in repr(error)
        formatted = "".join(traceback.format_exception(type(error), error, error.__traceback__))
        assert secret_serial not in formatted and secret_path not in formatted
    assert secret_serial not in repr(snapshot) and secret_path not in repr(snapshot)
    with pytest.raises(HandoverError):
        await bounded(coordinator.close())


def test_usb_ancestor_golden_vectors() -> None:
    valid = (
        "/sys/devices/pci0000:00/usb1/1-1",
        "/sys/devices/pci0000:00/0000:00:14.0/usb3/3-2",
        "/sys/devices/pci0000:00/usb1/1-1/1-1:1.0",
    )
    for ancestor in valid:
        assert is_usb_ancestor(ancestor), ancestor
    invalid = (
        "/sys/fake/usb1/1-1",
        "/sys/devices/virtualfoo/usb1/1-1",
        "/sys/devices/input0/usb1/1-1",
        "/sys/devices/usb1/x x-1",
        "/sys/devices/usb1/x\x00NUL-1",
        "/sys/devices/usb1/" + "a" * 240 + "/1-1",
        "/sys/devices/usb1/1-1/",
        "/sys/devices//usb1/1-1",
        "/sys/devices/usb1/../1-1",
        "relative/usb1/1-1",
        "/sys/devices/pci0000:00/usb1/plain",
        "/sys/devices/pci0000:00/1-1",
        "/sys/devices/pci0000:00/usb1/é-1",
        "",
    )
    for ancestor in invalid:
        assert not is_usb_ancestor(ancestor), ancestor


async def test_none_snapshot_fails_closed_without_crash() -> None:
    with capture_loop_errors() as records:
        peer = _dual()
        cleanup = FakeCleanupOwner()
        coordinator = _coordinator(peer, cleanup)

        async def none_snapshot() -> Snapshot:
            return None  # type: ignore[return-value]

        peer.get_snapshot = none_snapshot  # type: ignore[method-assign]
        with pytest.raises(HandoverError) as caught:
            await bounded(coordinator.transfer())
        assert caught.value.kind == "Unavailable"
        assert cleanup.fence_calls == 0 and cleanup.stops == []
        with pytest.raises(HandoverError):
            await bounded(coordinator.close())
    assert records == []
