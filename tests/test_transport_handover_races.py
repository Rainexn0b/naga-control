"""Cancellation, timeout, peer-loss, and close races for the coordinator."""

import asyncio

import pytest
from transport_handover_fakes import (
    FakeCleanupOwner,
    FakePeer,
    bounded,
    capture_loop_errors,
    make_route,
    make_snapshot,
    reset_ids,
)

from naga_control.application.transport_handover import TransportHandoverCoordinator
from naga_control.domain.transport_handover import CompleteRequest, HandoverError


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


def _coordinator(peer: FakePeer) -> tuple[TransportHandoverCoordinator, FakeCleanupOwner]:
    cleanup = FakeCleanupOwner()
    return TransportHandoverCoordinator(peer, cleanup), cleanup


async def test_repeated_caller_cancel_keeps_owned_cleanup() -> None:
    with capture_loop_errors() as records:
        peer = _dual()
        coordinator, cleanup = _coordinator(peer)
        cleanup.stop_gate = asyncio.Event()
        task = asyncio.create_task(coordinator.transfer())
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert coordinator.busy
        joiner = asyncio.create_task(coordinator.join())
        await asyncio.sleep(0.02)
        joiner.cancel()
        with pytest.raises(asyncio.CancelledError):
            await joiner
        assert coordinator.busy
        cleanup.stop_gate.set()
        with pytest.raises(HandoverError) as caught:
            await bounded(coordinator.join())
        assert caught.value.kind == "Stale"
        assert peer.calls.count("abort") >= 1
        assert peer.activations == 0
        before = peer.activations
        assert len(cleanup.stops) == 1 and cleanup.held_outputs == set()
        with pytest.raises(HandoverError) as closed:
            await bounded(coordinator.close())
        assert closed.value is caught.value
        assert peer.activations == before
    assert records == []


async def test_cancel_before_first_owned_entry_makes_no_publication() -> None:
    with capture_loop_errors() as records:
        peer = _dual()
        gate = asyncio.Event()
        peer.gates["get_snapshot"] = gate
        coordinator, _ = _coordinator(peer)
        task = asyncio.create_task(coordinator.transfer())
        await asyncio.sleep(0.02)
        task.cancel()
        gate.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        with pytest.raises(HandoverError) as caught:
            await bounded(coordinator.join())
        assert caught.value.kind == "Stale"
        assert peer.calls == ["get_snapshot"]
        assert peer.activations == 0
        with pytest.raises(HandoverError):
            await bounded(coordinator.close())
    assert records == []


async def test_close_waiter_cancel_then_reclose_joins_cleanup() -> None:
    with capture_loop_errors() as records:
        peer = _dual()
        coordinator, cleanup = _coordinator(peer)
        cleanup.stop_gate = asyncio.Event()
        transfer = asyncio.create_task(coordinator.transfer())
        await asyncio.sleep(0.05)
        closer = asyncio.create_task(coordinator.close())
        await asyncio.sleep(0.02)
        closer.cancel()
        cleanup.stop_gate.set()
        with pytest.raises(asyncio.CancelledError):
            await bounded(closer)
        await bounded(coordinator.close())
        outcome = await bounded(transfer)
        assert outcome is not None and outcome.status == "owned"
        assert peer.closed and peer.calls.count("close") == 1
        assert len(cleanup.stops) == 1 and cleanup.held_outputs == set()
    assert records == []


async def test_late_complete_after_abort_replays_cached_outcome() -> None:
    from naga_control.domain.transport_handover import OutcomeRequest

    with capture_loop_errors() as records:
        peer = _dual()
        coordinator, _ = _coordinator(peer)
        outcome = await bounded(coordinator.transfer())
        assert outcome is not None and outcome.status == "owned"
        replayed = await bounded(
            peer.abort(OutcomeRequest(schema_version=1, ticket=outcome.ticket))
        )
        assert replayed.status == "owned" and replayed.lease_id == outcome.lease_id
        assert peer.activations == 1
        await coordinator.close()
    assert records == []


async def test_caller_cancel_after_complete_cannot_undo_hardware() -> None:
    from naga_control.domain.transport_handover import OutcomeRequest

    with capture_loop_errors() as records:
        peer = _dual()
        coordinator, _ = _coordinator(peer)
        transfer = asyncio.create_task(coordinator.transfer())
        outcome = await bounded(transfer)
        assert outcome is not None and outcome.status == "owned"
        replayed = await bounded(
            peer.abort(OutcomeRequest(schema_version=1, ticket=outcome.ticket))
        )
        assert replayed.status == "owned"
        assert peer.activations == 1
        await coordinator.close()
    assert records == []


async def test_peer_loss_fails_closed_without_handle_acquisition() -> None:
    with capture_loop_errors() as records:
        peer = _dual()
        peer.lose_peer()
        coordinator, cleanup = _coordinator(peer)
        with pytest.raises(HandoverError) as caught:
            await bounded(coordinator.transfer())
        assert caught.value.kind == "Unavailable"
        assert cleanup.fence_calls == 0 and cleanup.stops == []
        assert peer.activations == 0
        with pytest.raises(HandoverError) as closed:
            await bounded(coordinator.close())
        assert closed.value is caught.value
    assert records == []


async def test_failed_begin_never_completes_and_holds_barrier() -> None:
    with capture_loop_errors() as records:
        peer = _dual()
        peer.fail_next["begin"] = HandoverError("Busy")
        coordinator, cleanup = _coordinator(peer)
        with pytest.raises(HandoverError) as caught:
            await bounded(coordinator.transfer())
        assert caught.value.kind == "Busy"
        first = caught.value
        assert "complete" not in peer.calls and "abort" not in peer.calls
        assert len(cleanup.stops) == 1 and cleanup.held_outputs == set()
        with pytest.raises(HandoverError) as again:
            await bounded(coordinator.join())
        assert again.value is first
        with pytest.raises(HandoverError) as closed:
            await bounded(coordinator.close())
        assert closed.value is first
    assert records == []


async def test_first_error_identity_retained_where_cached() -> None:
    with capture_loop_errors() as records:
        peer = _dual()
        coordinator, cleanup = _coordinator(peer)
        cleanup.stop_error = HandoverError("Unavailable")
        with pytest.raises(HandoverError) as first:
            await bounded(coordinator.transfer())
        with pytest.raises(HandoverError) as second:
            await bounded(coordinator.join())
        assert second.value is first.value
        assert "complete" not in peer.calls
        assert len(cleanup.stops) == 1
        with pytest.raises(HandoverError) as closed:
            await bounded(coordinator.close())
        assert closed.value is first.value
    assert records == []


async def test_uncertain_complete_reply_never_retries_complete() -> None:
    from naga_control.domain.transport_handover import Outcome

    with capture_loop_errors() as records:
        peer = _dual()

        class UncertainPeer(FakePeer):
            async def complete(self, request: CompleteRequest) -> Outcome:
                self._enter("complete")
                self.complete_core(request)
                raise TimeoutError("reply lost")

        uncertain = UncertainPeer(peer.snapshot)
        coordinator, _ = _coordinator(uncertain)
        outcome = await bounded(coordinator.transfer())
        assert outcome is not None and outcome.status == "owned"
        assert uncertain.calls.count("complete") == 1
        assert uncertain.activations == 1
        await coordinator.close()
    assert records == []


async def test_cancel_during_cleanup_finishes_owned_stop() -> None:
    with capture_loop_errors() as records:
        peer = _dual()
        cleanup = FakeCleanupOwner()
        cleanup.stop_gate = asyncio.Event()
        coordinator = TransportHandoverCoordinator(peer, cleanup)
        task = asyncio.create_task(coordinator.transfer())
        await asyncio.sleep(0.05)
        assert cleanup.fence_calls == 1
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert coordinator.busy
        cleanup.stop_gate.set()
        with pytest.raises(HandoverError) as caught:
            await bounded(coordinator.join())
        assert caught.value.kind == "Stale"
        assert len(cleanup.stops) == 1 and cleanup.held_outputs == set()
        assert peer.calls.count("abort") == 1 and "complete" not in peer.calls
        with pytest.raises(HandoverError):
            await bounded(coordinator.close())
    assert records == []


async def test_cancel_during_complete_rejects_late_result() -> None:
    with capture_loop_errors() as records:
        peer = _dual()
        cleanup = FakeCleanupOwner()
        coordinator = TransportHandoverCoordinator(peer, cleanup)
        peer.gates["complete"] = asyncio.Event()
        peer.gates["abort"] = asyncio.Event()
        task = asyncio.create_task(coordinator.transfer())
        await asyncio.sleep(0.05)
        assert "complete" in peer.calls
        task.cancel()
        await asyncio.sleep(0.05)
        assert coordinator.busy
        peer.gates["complete"].set()
        await asyncio.sleep(0.05)
        peer.gates["abort"].set()
        with pytest.raises(asyncio.CancelledError):
            await task
        with pytest.raises(HandoverError) as caught:
            await bounded(coordinator.join())
        assert caught.value.kind == "Stale"
        assert peer.activations == 1
        assert peer.calls.count("complete") == 1
        assert peer.calls.count("abort") == 1
        with pytest.raises(HandoverError):
            await bounded(coordinator.close())
    assert records == []


async def test_cancel_during_query_rejects_pending_as_stale() -> None:
    with capture_loop_errors() as records:
        peer = _dual()
        cleanup = FakeCleanupOwner()
        coordinator = TransportHandoverCoordinator(peer, cleanup, complete_timeout=0.05)
        peer.gates["complete"] = asyncio.Event()
        peer.gates["get_outcome"] = asyncio.Event()
        task = asyncio.create_task(coordinator.transfer())
        await asyncio.sleep(0.2)
        assert "get_outcome" in peer.calls
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        peer.gates["get_outcome"].set()
        peer.gates["complete"].set()
        with pytest.raises(HandoverError) as caught:
            await bounded(coordinator.join())
        assert caught.value.kind == "Stale"
        assert peer.activations == 0
        with pytest.raises(HandoverError):
            await bounded(coordinator.close())
    assert records == []


async def test_close_cancel_two_waiters_finishes_cleanup_once() -> None:
    with capture_loop_errors() as records:
        peer = _dual()
        cleanup = FakeCleanupOwner()
        cleanup.stop_gate = asyncio.Event()
        coordinator = TransportHandoverCoordinator(peer, cleanup)
        transfer = asyncio.create_task(coordinator.transfer())
        await asyncio.sleep(0.05)
        first_close = asyncio.create_task(coordinator.close())
        second_close = asyncio.create_task(coordinator.close())
        await asyncio.sleep(0.02)
        first_close.cancel()
        with pytest.raises(asyncio.CancelledError):
            await bounded(first_close)
        second_close.cancel()
        with pytest.raises(asyncio.CancelledError):
            await bounded(second_close)
        assert not peer.closed
        cleanup.stop_gate.set()
        await bounded(coordinator.close())
        outcome = await bounded(transfer)
        assert outcome is not None and outcome.status == "owned"
        assert peer.closed and peer.calls.count("close") == 1
        assert len(cleanup.stops) == 1
    assert records == []
