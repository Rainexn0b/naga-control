"""Coordinator order, selection, and failure-barrier tests."""

import asyncio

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
    HandoverError,
    PublishedLease,
    Snapshot,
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


def _dual(serial: str = "TESTSERIAL0001") -> Snapshot:
    wired = make_route("wired", serial=serial, ancestor="/sys/devices/pci0000:00/usb1/1-1")
    hyper = make_route("hyperspeed", serial=serial, ancestor="/sys/devices/pci0000:00/usb1/1-2")
    return make_snapshot([wired, hyper])


def _coordinator(
    snapshot: Snapshot, trace: list[str] | None = None
) -> tuple[TransportHandoverCoordinator, FakePeer, FakeCleanupOwner]:
    peer = FakePeer(snapshot, trace=trace)
    cleanup = FakeCleanupOwner(trace=trace)
    return TransportHandoverCoordinator(peer, cleanup), peer, cleanup


async def test_happy_path_owned_lease_binding_and_order() -> None:
    trace: list[str] = []
    coordinator, peer, cleanup = _coordinator(_dual(), trace=trace)
    with capture_loop_errors() as records:
        try:
            outcome = await bounded(coordinator.transfer())
        finally:
            await coordinator.close()
    assert outcome is not None
    assert outcome.status == "owned" and outcome.remapping_ready is False
    assert outcome.lease_id is not None
    assert outcome.revision == peer.snapshot.revision
    assert outcome.incarnation == peer.snapshot.incarnation
    assert outcome.source_lease_id is None
    assert outcome.target_route_id == peer.snapshot.routes[0].route_id
    fence_at = trace.index("cleanup:fence")
    begin_at = trace.index("peer:begin")
    ack_at = trace.index("cleanup:ack")
    complete_at = trace.index("peer:complete")
    assert fence_at < begin_at < ack_at < complete_at
    assert trace.index("cleanup:release-held") > begin_at
    assert trace.index("cleanup:stop-grabs") > begin_at
    assert cleanup.stops == [(outcome.ticket, None)]
    assert peer.activations == 1 and peer.closed
    assert records == []


async def test_noop_when_published_is_highest_ready() -> None:
    trace: list[str] = []
    snapshot = _dual()
    published = PublishedLease(lease_id=fresh_id("lease"), route_id=snapshot.routes[0].route_id)
    snapshot = make_snapshot(
        list(snapshot.routes),
        published=published,
        revision=snapshot.revision,
        incarnation=snapshot.incarnation,
    )
    coordinator, peer, cleanup = _coordinator(snapshot, trace=trace)
    with capture_loop_errors() as records:
        try:
            assert await bounded(coordinator.transfer()) is None
        finally:
            await coordinator.close()
    assert trace == ["peer:get_snapshot"]
    assert peer.calls[0] == "get_snapshot"
    assert "begin" not in peer.calls and "complete" not in peer.calls
    assert "abort" not in peer.calls and peer.activations == 0
    assert cleanup.fence_calls == 0 and cleanup.stops == []
    assert records == []


async def test_priority_both_orders_select_wired_same_mouse() -> None:
    for builder in ("wired-first", "hyperspeed-first"):
        reset_ids()
        wired = make_route("wired", ancestor="/sys/devices/pci0000:00/usb1/1-1")
        hyper = make_route("hyperspeed", ancestor="/sys/devices/pci0000:00/usb1/1-2")
        routes = [wired, hyper] if builder == "wired-first" else [hyper, wired]
        coordinator, _, _ = _coordinator(make_snapshot(routes))
        try:
            outcome = await bounded(coordinator.transfer())
        finally:
            await coordinator.close()
        assert outcome is not None
        assert outcome.target_route_id == wired.route_id


async def test_unresolved_published_blocks_without_effects() -> None:
    trace: list[str] = []
    snapshot = _dual()
    published = PublishedLease(lease_id=fresh_id("lease"), route_id=fresh_id("ghost"))
    snapshot = make_snapshot(
        list(snapshot.routes),
        published=published,
        revision=snapshot.revision,
        incarnation=snapshot.incarnation,
    )
    coordinator, peer, cleanup = _coordinator(snapshot, trace=trace)
    with capture_loop_errors() as records:
        try:
            with pytest.raises(HandoverError) as caught:
                await bounded(coordinator.transfer())
        finally:
            with pytest.raises(HandoverError):
                await coordinator.close()
    assert caught.value.kind == "Unavailable"
    assert trace == ["peer:get_snapshot"]
    assert cleanup.stops == [] and cleanup.fence_calls == 0 and peer.activations == 0
    assert records == []


async def test_different_serials_duplicate_usb_and_invalid_blocked() -> None:
    serial_a = make_route("wired", serial="AAA", ancestor="/sys/devices/pci0000:00/usb1/1-1")
    serial_b = make_route("hyperspeed", serial="BBB", ancestor="/sys/devices/pci0000:00/usb1/1-2")
    coordinator, peer, _ = _coordinator(make_snapshot([serial_a, serial_b]))
    with pytest.raises(HandoverError) as caught:
        await bounded(coordinator.transfer())
    assert caught.value.kind == "Unavailable"
    with pytest.raises(HandoverError):
        await coordinator.close()
    assert peer.activations == 0

    duplicate = make_snapshot(
        [
            make_route("wired", ancestor="/sys/devices/pci0000:00/usb1/1-1"),
            make_route("hyperspeed", ancestor="/sys/devices/pci0000:00/usb1/1-1"),
        ]
    )
    coordinator, _, _ = _coordinator(duplicate)
    with pytest.raises(HandoverError) as caught:
        await bounded(coordinator.transfer())
    assert caught.value.kind == "Unavailable"
    with pytest.raises(HandoverError):
        await coordinator.close()

    peer_invalid = FakePeer(make_snapshot([make_route("wired")]))
    peer_invalid.fail_next["get_snapshot"] = HandoverError("InvalidRequest")
    cleanup_invalid = FakeCleanupOwner()
    coordinator_invalid = TransportHandoverCoordinator(peer_invalid, cleanup_invalid)
    with pytest.raises(HandoverError) as caught:
        await bounded(coordinator_invalid.transfer())
    assert caught.value.kind == "InvalidRequest"
    assert cleanup_invalid.fence_calls == 0
    with pytest.raises(HandoverError):
        await coordinator_invalid.close()


async def test_wrong_ack_and_cleanup_failure_abort_without_complete() -> None:
    coordinator, peer, cleanup = _coordinator(_dual())

    async def wrong_stop(ticket: str, source: str | None) -> object:
        from naga_control.domain.transport_handover import CleanupAck

        return CleanupAck(ticket="f" * 32, source_lease_id=source, cleanup_complete=True)

    cleanup.stop = wrong_stop  # type: ignore[method-assign]
    with pytest.raises(HandoverError) as caught:
        await bounded(coordinator.transfer())
    assert caught.value.kind == "Stale"
    assert "complete" not in peer.calls
    assert peer.calls.count("abort") == 1 and peer.activations == 0
    with pytest.raises(HandoverError):
        await coordinator.close()

    reset_ids()
    coordinator, peer, cleanup = _coordinator(_dual())
    cleanup.stop_error = HandoverError("Unavailable")
    with pytest.raises(HandoverError) as caught:
        await bounded(coordinator.transfer())
    assert caught.value.kind == "Unavailable"
    assert "complete" not in peer.calls
    assert peer.calls.count("abort") == 1 and peer.activations == 0
    with pytest.raises(HandoverError):
        await coordinator.close()


async def test_no_owner_dirty_cleanup_still_runs_stop() -> None:
    coordinator, _, cleanup = _coordinator(_dual())
    assert cleanup.dirty
    outcome = await bounded(coordinator.transfer())
    await coordinator.close()
    assert outcome is not None and outcome.status == "owned"
    assert len(cleanup.stops) == 1


async def test_complete_timeout_queries_outcome_only() -> None:
    from naga_control.domain.transport_handover import CompleteRequest, Outcome

    class UncertainPeer(FakePeer):
        async def complete(self, request: CompleteRequest) -> Outcome:
            self._enter("complete")
            self.complete_core(request)
            raise TimeoutError("reply lost")

    snapshot = _dual()
    peer = UncertainPeer(snapshot)
    cleanup = FakeCleanupOwner()
    coordinator = TransportHandoverCoordinator(peer, cleanup, complete_timeout=5.0)
    with capture_loop_errors() as records:
        try:
            outcome = await bounded(coordinator.transfer())
        finally:
            await coordinator.close()
    assert outcome is not None and outcome.status == "owned"
    assert peer.calls.count("complete") == 1
    assert "get_outcome" in peer.calls
    assert peer.activations == 1
    assert records == []


async def test_complete_timeout_pending_reports_unconfirmed() -> None:
    import asyncio

    peer = FakePeer(_dual())
    coordinator = TransportHandoverCoordinator(peer, FakeCleanupOwner(), complete_timeout=0.05)
    peer.gates["complete"] = asyncio.Event()
    with capture_loop_errors() as records:
        try:
            with pytest.raises(HandoverError) as caught:
                await bounded(coordinator.transfer())
        finally:
            peer.gates["complete"].set()
            with pytest.raises(HandoverError):
                await coordinator.close()
    assert caught.value.kind == "Unconfirmed"
    assert peer.calls.count("complete") == 1
    assert peer.activations == 0
    assert records == []


async def test_busy_while_pending_and_reentrant_after() -> None:
    import asyncio

    coordinator, peer, cleanup = _coordinator(_dual())
    cleanup.stop_gate = asyncio.Event()
    first = asyncio.create_task(coordinator.transfer())
    await asyncio.sleep(0.05)
    assert coordinator.busy
    with pytest.raises(HandoverError) as caught:
        await coordinator.transfer()
    assert caught.value.kind == "Busy"
    assert peer.calls.count("begin") == 1
    cleanup.stop_gate.set()
    outcome = await bounded(first)
    assert outcome is not None and outcome.status == "owned"
    second = await bounded(coordinator.transfer())
    assert second is None or second.status == "owned"
    await coordinator.close()


async def test_failed_close_replays_identical_error_to_all_waiters() -> None:
    with capture_loop_errors() as records:
        peer = FakePeer(_dual())
        cleanup = FakeCleanupOwner()
        cleanup.stop_error = HandoverError("Unavailable")
        coordinator = TransportHandoverCoordinator(peer, cleanup)
        with pytest.raises(HandoverError) as first:
            await bounded(coordinator.transfer())
        first_close = asyncio.create_task(coordinator.close())
        second_close = asyncio.create_task(coordinator.close())
        with pytest.raises(HandoverError) as second:
            await bounded(first_close)
        with pytest.raises(HandoverError) as third:
            await bounded(second_close)
        assert second.value is first.value and third.value is first.value
        assert peer.calls.count("close") == 1
    assert records == []
