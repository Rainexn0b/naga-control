import asyncio
from dataclasses import replace

import pytest
from candidate_lifecycle_fakes import owner_change
from dbus_next.constants import MessageFlag
from dbus_next.message import Message
from pairing_bus_fakes import PARENT, PairingBus

from naga_control.adapters.openrazer.pairing import OpenRazerPairing
from naga_control.application.pairing import PairingController, PairingModel
from naga_control.domain.dock_pairing import (
    MAX_PAIRING_TOKEN,
    PairingError,
    PairingState,
    PairingTarget,
)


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


async def test_cancel_fences_an_admitted_pair_before_its_first_rpc() -> None:
    bus = PairingBus()
    port = adapter(bus)
    try:
        state = await results(port)
        pending = asyncio.create_task(port.request("pair", state, acknowledged=True))
        await asyncio.sleep(0)  # request admitted, adapter's owned task still queued
        await port.cancel(state, pending=True)
        with pytest.raises(PairingError, match="Uncertain"):
            await pending
        assert "pairNearby" not in [call.member for call in bus.native_calls]
    finally:
        await port.close()


async def test_controller_cancel_fences_pair_before_scheduling_its_cancel_task() -> None:
    bus = PairingBus()
    controller = PairingController(PairingModel(), adapter(bus))
    model = controller.model
    try:
        await controller.connect()
        await controller.request(model.view.token, "refresh")
        await controller.request(model.view.token, "scan", acknowledged=True)
        pending = asyncio.create_task(
            controller.request(model.view.token, "pair", acknowledged=True, selected=True)
        )
        await asyncio.sleep(0)  # Controller admitted the request.
        await asyncio.sleep(0)  # Adapter queued its task, no pair RPC yet.
        assert model.view.working and bus.native_calls[-1].member == "scanNearby"
        await controller.cancel()
        await pending
        assert model.view.state is not None and model.view.state.phase == "uncertain"
        assert not model.view.pair_ready
        assert "pairNearby" not in [call.member for call in bus.native_calls]
    finally:
        await controller.close()


async def test_recovery_does_not_authorize_stale_mutations_or_other_generations() -> None:
    bus = PairingBus()
    port = adapter(bus)
    try:
        state = await results(port)
        await port.request("pair", state, acknowledged=True)
        before = len(bus.native_calls)
        for old in (
            state,
            replace(state.uncertain(), generation=18),
            replace(state.uncertain(), operation=0),
        ):
            with pytest.raises(PairingError, match="StaleRegistration"):
                await port.request("reconcile", old)
        with pytest.raises(PairingError, match="StaleRegistration"):
            await port.request("pair", state.uncertain(), acknowledged=True)
        assert len(bus.native_calls) == before
    finally:
        await port.close()


async def test_reconciliation_rechecks_operation_limit_after_cached_read() -> None:
    bus = PairingBus()
    bus.state = PairingState(17, MAX_PAIRING_TOKEN - 2, "uncertain")
    port = adapter(bus)
    try:
        state = await port.connect()
        bus.state = replace(state, operation=MAX_PAIRING_TOKEN - 1)
        with pytest.raises(PairingError, match="Unavailable"):
            await port.request("reconcile", state)
        assert bus.native_calls[-1].member == "getPairingState"
    finally:
        await port.close()


@pytest.mark.parametrize("check_status", [False, True])
async def test_failed_cached_settle_allows_explicit_reconciliation_without_replaying_pair(
    check_status: bool,
) -> None:
    class FailedSettleBus(PairingBus):
        async def call(self, message: Message) -> Message:
            reply = await super().call(message)
            if message.member == "pairNearby":
                self.native_error = "Unavailable"
            return reply

    bus = FailedSettleBus()
    controller = PairingController(PairingModel(), adapter(bus))
    model = controller.model
    try:
        await controller.connect()
        await controller.request(model.view.token, "refresh")
        await controller.request(model.view.token, "scan", acknowledged=True)
        bus.busy_reads = 1
        await controller.request(model.view.token, "pair", acknowledged=True, selected=True)
        assert model.view.state is not None and model.view.state.phase == "uncertain"
        assert not model.view.pair_ready
        assert [call.member for call in bus.native_calls][-2:] == ["pairNearby", "getPairingState"]
        bus.native_error = None
        if check_status:
            await controller.request(model.view.token, "status")
            assert model.view.token.operation == 3
            assert model.view.state.phase == "uncertain" and not model.view.state.serial
        await controller.request(model.view.token, "reconcile")
        assert model.view.state.phase == "idle"
        assert [call.member for call in bus.native_calls if call.signature] == [
            "refreshPairing",
            "scanNearby",
            "pairNearby",
            "reconcilePairing",
        ]
    finally:
        await controller.close()
