"""Subscription order, strict senders, passive bookkeeping and joined teardown."""

import asyncio
import traceback

import pytest
from candidate_lifecycle_fakes import FakeWatchBus, device_signal, owner_change
from candidate_lifecycle_fakes import no_lifecycle_loop_errors as no_lifecycle_loop_errors
from dbus_next.constants import MessageType
from dock_runtime_fakes import bounded

from naga_control.domain.candidate_lifecycle import CandidateWatchError
from naga_control.ipc.candidate_watch import CandidateBusWatch
from naga_control.ipc.candidate_watch_owner import CandidateWatchOwner


def make(bus: FakeWatchBus, *, client: bool = False) -> tuple[CandidateWatchOwner, list[str]]:
    changes: list[str] = []
    watch = CandidateBusWatch(
        bus,
        "org.nagacontrol.Service1" if client else "org.razer",
        invalidate=lambda: changes.append("invalidate"),
        lost=lambda: changes.append("lost"),
    )
    return CandidateWatchOwner(bus, watch), changes


async def test_subscribe_before_resolve_and_no_implicit_device_calls() -> None:
    bus = FakeWatchBus()
    owner, changes = make(bus)
    assert not bus.calls
    try:
        await owner.watch.start()
        await owner.watch.start()
        assert owner.watch.owner == ":1.7" and changes == []
        assert [method for method, _ in bus.calls] == ["AddMatch"] * 3 + ["GetNameOwner"]
        assert bus.trace[0] == "add_handler"
    finally:
        await owner.close()
    assert [method for method, _ in bus.calls][-3:] == ["RemoveMatch"] * 3
    assert bus.trace.index("remove_handler") < bus.trace.index("disconnect")
    assert bus.disconnects == 1 and bus.cancelled_waiters == 0 and changes == []
    await owner.close()
    assert bus.disconnects == 1


async def test_razer_absence_owner_replacement_and_devices_only_invalidate_without_resolve() -> (
    None
):
    bus = FakeWatchBus()
    bus.owners["org.razer"] = None
    owner, changes = make(bus)
    try:
        await owner.watch.start()
        assert owner.watch.owner is None
        before = len(bus.calls)
        bus.emit(owner_change(old="", new=":1.8"))
        assert owner.watch.owner == ":1.8"
        bus.emit(device_signal(sender=":1.8"))
        bus.emit(device_signal(sender=":1.8", member="device_removed"))
        bus.emit(device_signal(sender=":1.7"))  # Retired daemon cannot invalidate the new binding.
        assert changes == ["invalidate"] * 3 and len(bus.calls) == before
    finally:
        await owner.close()


@pytest.mark.parametrize("new", ["", ":1.10", ":1.9"])
async def test_client_owner_change_is_terminal_even_if_same_unique_reacquires(new: str) -> None:
    bus = FakeWatchBus()
    owner, changes = make(bus, client=True)
    try:
        await owner.watch.start()
        before = len(bus.calls)
        bus.emit(owner_change("org.nagacontrol.Service1", ":1.9", new))
        bus.emit(owner_change("org.nagacontrol.Service1", "", ":1.9"))
        with pytest.raises(CandidateWatchError):
            owner.watch.check()
        assert changes == ["invalidate"] and len(bus.calls) == before
    finally:
        await owner.close()


@pytest.mark.parametrize(
    "changes",
    [
        {"sender": ":1.55"},
        {"path": "/wrong"},
        {"interface": "other.interface"},
        {"member": "Other"},
        {"signature": "s", "body": ["org.razer"]},
        {"body": ["wrong.name", ":1.7", ":1.8"]},
        {"body": ["org.razer", False, ":1.8"]},
        {"body": ["org.razer", ":1.7", "org.razer"]},
        {"message_type": MessageType.METHOD_RETURN, "reply_serial": 1},
    ],
)
async def test_spoofed_or_malformed_owner_events_cannot_rebind_or_invalidate(
    changes: dict[str, object],
) -> None:
    bus = FakeWatchBus()
    owner, notifications = make(bus)
    try:
        await owner.watch.start()
        bus.emit(owner_change(**changes))
        assert owner.watch.owner == ":1.7" and notifications == []
    finally:
        await owner.close()


async def test_broker_loss_invalidates_and_does_no_dead_bus_remove_queries() -> None:
    bus = FakeWatchBus()
    owner, changes = make(bus)
    try:
        await owner.watch.start()
        bus.lost.set()
        await bounded(owner.watch.join_disconnect())
        assert changes == ["invalidate", "lost"]
        before = len(bus.calls)
        await owner.close()
        assert len(bus.calls) == before and bus.disconnects == 1
    finally:
        await owner.close()


async def test_startup_owner_race_is_fixed_error_and_rolls_back_before_disconnect() -> None:
    bus = FakeWatchBus()
    owner, _ = make(bus, client=True)
    bus.on_call = lambda member, _value: (
        bus.emit(owner_change("org.nagacontrol.Service1", ":1.9", ":1.10"))
        if member == "GetNameOwner"
        else None
    )
    try:
        with pytest.raises(CandidateWatchError):
            await owner.watch.start()
    finally:
        await owner.close()
    assert bus.disconnects == 1 and not bus.handlers


@pytest.mark.parametrize("stage", ["add_handler", "AddMatch", "GetNameOwner"])
async def test_partial_start_failure_detaches_and_redacts_raw_transport(stage: str) -> None:
    bus = FakeWatchBus()
    owner, _ = make(bus)
    error = RuntimeError("NAGATEST /sys/private bus")
    if stage == "add_handler":
        bus.add_error = error
    else:
        bus.errors[stage] = error
    try:
        with pytest.raises(CandidateWatchError) as raised:
            await owner.watch.start()
        assert "NAGATEST" not in "".join(traceback.format_exception(raised.value))
    finally:
        await owner.close()
    assert not bus.handlers and bus.disconnects == 1


async def test_cancelled_cleanup_waiter_does_not_cancel_subscription_or_disconnect_work() -> None:
    bus = FakeWatchBus()
    owner, _ = make(bus)
    await owner.watch.start()
    bus.block = "RemoveMatch"
    task = asyncio.create_task(owner.close())
    try:
        await bounded(bus.entered.wait())
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await bounded(task)
        assert bus.disconnects == 0
        bus.release.set()
        await bounded(owner.close())
        assert bus.disconnects == 1 and bus.cancelled_waiters == 0
        assert len([method for method, _ in bus.calls if method == "RemoveMatch"]) == 3
    finally:
        bus.unblock()
        await asyncio.gather(task, return_exceptions=True)
        await owner.close()


async def test_cleanup_failure_attempts_all_steps_and_replays_exact_fixed_error() -> None:
    bus = FakeWatchBus()
    owner, _ = make(bus)
    await owner.watch.start()
    bus.errors["RemoveMatch"] = RuntimeError("NAGATEST /sys/private remove")
    with pytest.raises(CandidateWatchError) as first:
        await owner.close()
    before = list(bus.calls)
    with pytest.raises(CandidateWatchError) as second:
        await owner.close()
    assert first.value is second.value
    assert bus.calls == before and bus.disconnects == 1
    assert len([method for method, _ in bus.calls if method == "RemoveMatch"]) == 3


async def test_faulted_watch_cannot_report_successful_restart_or_reopen_readiness() -> None:
    bus = FakeWatchBus()
    owner, _ = make(bus, client=True)
    try:
        await owner.watch.start()
        bus.emit(owner_change("org.nagacontrol.Service1", ":1.9", ""))
        with pytest.raises(CandidateWatchError):
            await owner.watch.start()
        with pytest.raises(CandidateWatchError):
            owner.watch.check()
    finally:
        await owner.close()


@pytest.mark.parametrize(
    "changes",
    [
        {"sender": "org.razer"},
        {"path": "/wrong"},
        {"interface": "wrong.interface"},
        {"member": "Unknown"},
        {"signature": "s", "body": ["payload"]},
    ],
)
async def test_device_events_require_current_unique_sender_and_exact_empty_wire_shape(
    changes: dict[str, object],
) -> None:
    bus = FakeWatchBus()
    owner, notifications = make(bus)
    try:
        await owner.watch.start()
        # Build from the actual helper then change validated Message attributes;
        # none of these signals may authorize bookkeeping or a hardware query.
        message = device_signal()
        for name, value in changes.items():
            setattr(message, name, value)
        bus.emit(message)
        assert notifications == [] and owner.watch.owner == ":1.7"
    finally:
        await owner.close()


async def test_forged_bus_reply_sender_fails_start_and_all_cleanup_is_still_attempted() -> None:
    bus = FakeWatchBus()
    owner, _ = make(bus)
    bus.reply_sender = ":1.55"
    try:
        with pytest.raises(CandidateWatchError):
            await owner.watch.start()
    finally:
        with pytest.raises(CandidateWatchError):
            await owner.close()
    assert bus.disconnects == 1 and not bus.handlers


async def test_stop_before_start_never_subscribes_or_resolves_an_owner() -> None:
    bus = FakeWatchBus()
    owner, _ = make(bus)
    await owner.close()
    with pytest.raises(CandidateWatchError):
        await owner.watch.start()
    assert bus.calls == [] and bus.disconnects == 1
