"""Bounded ownership transfer and joined pre-transfer rollback, all transports fake."""

import asyncio
import traceback
from typing import cast

import pytest
from candidate_lifecycle_fakes import no_lifecycle_loop_errors as no_lifecycle_loop_errors
from candidate_native_fakes import Transport
from candidate_startup_fakes import ADDRESS
from candidate_startup_fakes import candidate_process as candidate_process
from dock_runtime_fakes import bounded

from naga_control.ipc import candidate_native_bus as module
from naga_control.ipc import candidate_preflight
from naga_control.ipc.candidate_native_bus import CandidateNativeBuses
from naga_control.ipc.candidate_preflight import CandidateStartupCleanupError, CandidateStartupError
from naga_control.ipc.candidate_startup_bus import CandidateStartupBus


@pytest.mark.parametrize("candidate", [False, 1, "true", None])
def test_native_bus_requires_exact_opt_in(candidate: object) -> None:
    with pytest.raises(CandidateStartupError):
        CandidateNativeBuses(address=ADDRESS, candidate=cast(bool, candidate))


async def test_inert_factory_transfers_close_authority_without_claiming_or_activating(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    transports: list[Transport] = []

    def create() -> Transport:
        value = Transport()
        transports.append(value)
        return value

    monkeypatch.setattr(module, "NativeTransport", create)
    factory = CandidateNativeBuses(address=ADDRESS, candidate=True)
    assert not transports
    bus = await factory.connect(ADDRESS)
    assert transports[0].addresses == [ADDRESS]
    assert not transports[0].raw.calls and not transports[0].raw.host.trace
    await factory.close()  # A transferred service may be quarantined; never disconnect it here.
    assert not transports[0].closes and transports[0].raw.disconnects == 0
    bus.disconnect()
    await bounded(bus.wait_for_disconnect())
    assert transports[0].closes == [False] and transports[0].raw.cancelled_waiters == 0
    with pytest.raises(CandidateStartupError):
        await bus.introspect(":1.9", "/candidate")


@pytest.mark.parametrize("kind", ["address", "root", "environment"])
async def test_preflight_precedes_native_allocation(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    created: list[bool] = []
    monkeypatch.setattr(module, "NativeTransport", lambda: created.append(True))
    factory = CandidateNativeBuses(address=ADDRESS, candidate=True)
    if kind == "root":
        monkeypatch.setattr(candidate_preflight.os, "getresuid", lambda: (0, 0, 0))
    elif kind == "environment":
        monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/other")
    with pytest.raises(CandidateStartupError):
        await factory.connect("unix:path=/other" if kind == "address" else ADDRESS)
    assert created == []
    await factory.close()


async def test_cancelled_connect_waiter_joins_late_transport_before_raising(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    transport = Transport()
    transport.block = True
    monkeypatch.setattr(module, "NativeTransport", lambda: transport)
    factory = CandidateNativeBuses(address=ADDRESS, candidate=True)
    task = asyncio.create_task(factory.connect(ADDRESS))
    try:
        await bounded(transport.entered.wait())
        task.cancel()
        await asyncio.sleep(0)
        assert not task.done() and not transport.closes
        task.cancel()  # Repeated cancellation cannot abandon the native attempt.
        transport.release.set()
        with pytest.raises(asyncio.CancelledError):
            await bounded(task)
        assert transport.closes == [True] and transport.raw.cancelled_waiters == 0
        await factory.close()
    finally:
        transport.release.set()
        await asyncio.gather(task, return_exceptions=True)
        await factory.close()


async def test_close_retires_and_joins_two_pending_attempts_without_transfer(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    values = [Transport(), Transport()]
    for value in values:
        value.block = True
    available = iter(values)
    monkeypatch.setattr(module, "NativeTransport", lambda: next(available))
    factory = CandidateNativeBuses(address=ADDRESS, candidate=True)
    opening = [asyncio.create_task(factory.connect(ADDRESS)) for _ in values]
    closing: asyncio.Task[None] | None = None
    try:
        for value in values:
            await bounded(value.entered.wait())
        with pytest.raises(CandidateStartupError, match="capacity"):
            await factory.connect(ADDRESS)
        closing = asyncio.create_task(factory.close())
        await asyncio.sleep(0)
        closing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await closing
        assert not any(value.closes for value in values)
        for value in values:
            value.release.set()
        await bounded(factory.close())
        results = await bounded(asyncio.gather(*opening, return_exceptions=True))
        assert all(isinstance(result, CandidateStartupError) for result in results)
        assert all(value.closes == [True] for value in values)
    finally:
        for value in values:
            value.release.set()
        await asyncio.gather(*opening, return_exceptions=True)
        await factory.close()


async def test_timeout_rolls_back_and_normalizes_error_without_native_waiter_cancellation(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    transport = Transport()
    transport.block = True
    monkeypatch.setattr(module, "NativeTransport", lambda: transport)
    monkeypatch.setattr(module, "_CONNECT_TIMEOUT", 0.01)
    factory = CandidateNativeBuses(address=ADDRESS, candidate=True)
    with pytest.raises(CandidateStartupError):
        await bounded(factory.connect(ADDRESS))
    await factory.close()
    assert transport.closes == [True] and transport.raw.cancelled_waiters == 0


async def test_failed_rollback_is_retained_and_replays_exact_fixed_error(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    transport = Transport()
    transport.error = RuntimeError("NAGATEST /private failed auth")
    transport.close_error = CandidateStartupCleanupError(
        "Candidate native descriptor cleanup failed."
    )
    monkeypatch.setattr(module, "NativeTransport", lambda: transport)
    factory = CandidateNativeBuses(address=ADDRESS, candidate=True)
    with pytest.raises(CandidateStartupCleanupError) as first:
        await factory.connect(ADDRESS)
    with pytest.raises(CandidateStartupCleanupError) as second:
        await factory.close()
    assert first.value is second.value and transport.closes == [True]
    assert "NAGATEST" not in "".join(traceback.format_exception(second.value))
    with pytest.raises(CandidateStartupError):
        await factory.connect(ADDRESS)


async def test_disconnect_failure_is_cached_without_retry_or_false_ack(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    transport = Transport()
    transport.raw.disconnect_error = OSError("synthetic native failure")
    monkeypatch.setattr(module, "NativeTransport", lambda: transport)
    factory = CandidateNativeBuses(address=ADDRESS, candidate=True)
    bus = await factory.connect(ADDRESS)
    failure: CandidateStartupCleanupError | None = None
    try:
        with pytest.raises(CandidateStartupCleanupError) as first:
            bus.disconnect()
        with pytest.raises(CandidateStartupCleanupError) as second:
            bus.disconnect()
        failure = first.value
        assert first.value is second.value and transport.raw.disconnects == 1
    finally:
        transport.raw.unblock()  # Dispose only the test-owned fake uncertainty.
        await bounded(bus.wait_for_disconnect())
        with pytest.raises(CandidateStartupCleanupError) as retained:
            await factory.close()
        if failure is not None:
            assert retained.value is failure


async def test_factory_preserves_physical_close_failure_when_transport_observer_treats_it_as_loss(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    transport = Transport()
    transport.close_error = OSError("NAGATEST /private native close uncertainty")
    monkeypatch.setattr(module, "NativeTransport", lambda: transport)
    factory = CandidateNativeBuses(address=ADDRESS, candidate=True)
    bus = await factory.connect(ADDRESS)
    consumer = CandidateStartupBus(bus)
    transport.raw.unblock()  # Confirmed broker loss, followed by failed descriptor close.
    await bounded(consumer.wait_for_disconnect())
    await bounded(consumer.close())  # Its raw contract intentionally consumes loss exceptions.
    with pytest.raises(CandidateStartupCleanupError) as first:
        await bounded(factory.close())
    with pytest.raises(CandidateStartupCleanupError) as second:
        await factory.close()
    assert first.value is second.value and transport.closes == [False]
    assert "NAGATEST" not in "".join(traceback.format_exception(first.value))


async def test_close_wins_completed_acquisition_before_consumer_transfer(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    transport = Transport()
    monkeypatch.setattr(module, "NativeTransport", lambda: transport)
    factory = CandidateNativeBuses(address=ADDRESS, candidate=True)
    closing: list[asyncio.Task[None]] = []

    async def connected(_address: str) -> module.NativeRawBus:
        def close_next() -> None:
            closing.append(asyncio.create_task(factory.close()))

        asyncio.get_running_loop().call_soon(close_next)
        return cast(module.NativeRawBus, transport.raw)

    monkeypatch.setattr(transport, "connect", connected)
    with pytest.raises(CandidateStartupError):
        await bounded(factory.connect(ADDRESS))
    await bounded(asyncio.gather(*closing))
    await factory.close()
    assert transport.raw.disconnects == 1 and transport.closes == [False]


async def test_identity_change_during_acquisition_rolls_back_before_transfer(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    transport = Transport()
    monkeypatch.setattr(module, "NativeTransport", lambda: transport)
    factory = CandidateNativeBuses(address=ADDRESS, candidate=True)

    async def connected(_address: str) -> module.NativeRawBus:
        monkeypatch.setattr(candidate_preflight.os, "getresuid", lambda: (2000, 2000, 2000))
        return cast(module.NativeRawBus, transport.raw)

    monkeypatch.setattr(transport, "connect", connected)
    with pytest.raises(CandidateStartupError):
        await factory.connect(ADDRESS)
    await factory.close()
    assert transport.closes == [True] and transport.raw.disconnects == 0
