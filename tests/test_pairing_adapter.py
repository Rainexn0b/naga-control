import asyncio
from dataclasses import replace

import pytest
from candidate_lifecycle_fakes import owner_change
from dbus_next.constants import MessageFlag
from pairing_bus_fakes import PARENT, PairingBus

from naga_control.adapters.openrazer.pairing import OpenRazerPairing
from naga_control.domain.dock_pairing import PairingError, PairingState, PairingTarget


def adapter(bus: PairingBus, changes: list[str] | None = None) -> OpenRazerPairing:
    async def acquire() -> PairingBus:
        return bus

    return OpenRazerPairing(
        PairingTarget(":1.7", PARENT),
        bus_factory=acquire,
        invalidated=lambda: changes.append("lost") if changes is not None else None,
        timeout=0.2,
    )


async def results(port: OpenRazerPairing) -> PairingState:
    state = await port.connect()
    state = await port.request("refresh", state)
    return await port.request("scan", state, acknowledged=True)


async def test_capability_negotiation_is_passive_explicit_owner_and_no_autostart() -> None:
    bus = PairingBus()
    port = adapter(bus)
    assert not bus.calls and not bus.native_calls
    try:
        state = await port.connect()
        assert state.phase == "uninitialized"
        assert [call.member for call in bus.native_calls] == [
            "Introspect",
            "getPairingCapabilities",
            "getPairingState",
        ]
        assert all(call.flags & MessageFlag.NO_AUTOSTART for call in bus.native_calls)
    finally:
        await port.close()
    assert bus.disconnects == 1 and bus.cancelled_waiters == 0 and not bus.handlers


async def test_explicit_scanning_and_pairing_are_once_and_use_native_tokens_and_flags() -> None:
    bus = PairingBus()
    port = adapter(bus)
    try:
        state = await results(port)
        assert state.candidates == (0xE8,)
        state = await port.request("pair", state, acknowledged=True)
        assert state.phase == "verified" and state.serial == "NAGATEST"
        writes = [call for call in bus.native_calls if call.signature]
        assert [call.member for call in writes] == ["refreshPairing", "scanNearby", "pairNearby"]
        assert writes[-1].signature == "ttqb" and writes[-1].body == [17, 2, 0xE8, True]
    finally:
        await port.close()


async def test_successful_busy_commit_settles_using_cached_state_only() -> None:
    bus = PairingBus()
    port = adapter(bus)
    try:
        state = await port.connect()
        bus.busy_reads = 2
        state = await port.request("refresh", state)
        assert state.phase == "idle" and not state.busy
        assert [call.member for call in bus.native_calls].count("refreshPairing") == 1
        assert [call.member for call in bus.native_calls].count("getPairingState") == 3
    finally:
        await port.close()


@pytest.mark.parametrize("code", ["Uncertain", "Busy", "Conflict", "NotReady", "InvalidArgument"])
async def test_failed_dispatch_has_no_query_retry_or_error_payload_leak(code: str) -> None:
    bus = PairingBus()
    port = adapter(bus)
    try:
        state = await port.connect()
        bus.native_error = code
        before = len(bus.native_calls)
        with pytest.raises(PairingError) as raised:
            await port.request("refresh", state)
        assert raised.value.code == code and "PRIVATE" not in str(raised.value)
        assert len(bus.native_calls) == before + 1
    finally:
        await port.close()


async def test_timeout_is_unknown_outcome_and_never_queries_or_retries() -> None:
    bus = PairingBus()
    port = adapter(bus)
    try:
        state = await port.connect()
        bus.hold_member = "refreshPairing"
        bus.native_release.clear()
        with pytest.raises(PairingError) as raised:
            await port.request("refresh", state)
        assert raised.value.code == "Uncertain"
        assert [call.member for call in bus.native_calls][-1] == "refreshPairing"
    finally:
        bus.native_release.set()
        await port.close()


async def test_mismatched_generation_or_reply_sender_is_never_adopted() -> None:
    bus = PairingBus()
    port = adapter(bus)
    try:
        state = await port.connect()
        bus.state = replace(bus.state, generation=18)
        with pytest.raises(PairingError):
            await port.request("status", state)
        bus.state = state
        bus.native_sender = ":1.99"
        with pytest.raises(PairingError):
            await port.request("status", state)
    finally:
        await port.close()


async def test_owner_loss_fences_late_replies_without_following_new_owner() -> None:
    bus = PairingBus()
    changes: list[str] = []
    port = adapter(bus, changes)
    state = await port.connect()
    bus.hold_member = "refreshPairing"
    bus.native_release.clear()
    pending = asyncio.create_task(port.request("refresh", state))
    await bus.native_entered.wait()
    bus.emit(owner_change())
    bus.native_release.set()
    with pytest.raises(PairingError):
        await pending
    assert changes == ["lost"]
    assert all(call.destination == ":1.7" for call in bus.native_calls)
    await port.close()


async def test_cancel_resolves_only_cached_admission_and_stops_success_settle_queries() -> None:
    bus = PairingBus()
    port = adapter(bus)
    state = await results(port)
    bus.hold_member = "pairNearby"
    bus.native_release.clear()
    pending = asyncio.create_task(port.request("pair", state, acknowledged=True))
    await bus.native_entered.wait()
    cancelled = await port.cancel(state, pending=True)
    assert cancelled.phase == "uncertain"
    before = len(bus.native_calls)
    bus.native_release.set()
    with pytest.raises(PairingError):
        await pending
    assert len(bus.native_calls) == before
    assert [call.member for call in bus.native_calls][-2:] == ["getPairingState", "cancelPairing"]
    await port.close()


async def test_unknown_or_incomplete_capability_never_dispatches_readiness_or_scan() -> None:
    bus = PairingBus()
    del bus.capabilities["requires_isolation"]
    port = adapter(bus)
    try:
        with pytest.raises(PairingError):
            await port.connect()
        assert [call.member for call in bus.native_calls] == [
            "Introspect",
            "getPairingCapabilities",
        ]
    finally:
        await port.close()
