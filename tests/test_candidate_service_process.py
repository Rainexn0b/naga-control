"""Service process joins consumer, physical factory and signals, all resources fake."""

import asyncio
import signal
import traceback
from typing import cast

import pytest
from candidate_lifecycle_fakes import no_lifecycle_loop_errors as no_lifecycle_loop_errors
from candidate_process_fakes import ServiceHarness
from candidate_startup_fakes import ADDRESS
from candidate_startup_fakes import candidate_process as candidate_process
from dock_runtime_fakes import bounded

from naga_control.application.candidate_process import CandidateServiceProcess
from naga_control.ipc import candidate_preflight
from naga_control.ipc.candidate_preflight import CandidateStartupCleanupError, CandidateStartupError


@pytest.mark.parametrize("candidate", [False, 1, "true", None])
def test_service_process_requires_exact_opt_in(candidate: object) -> None:
    with pytest.raises(CandidateStartupError):
        CandidateServiceProcess(
            address=ADDRESS,
            application_factory=ServiceHarness.forbidden_application,
            dispatch_signal=lambda _callback: None,
            candidate=cast(bool, candidate),
        )


async def test_inert_process_close_does_not_start_or_claim_signals(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = ServiceHarness(monkeypatch)
    assert not h.trace
    await h.owner.close()
    await h.owner.close()
    assert h.trace == ["consumer", "native"] and not h.signals.claims
    with pytest.raises(CandidateStartupError):
        await h.owner.run()


async def test_signal_stop_retains_leases_until_consumer_then_factory_complete(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = ServiceHarness(monkeypatch)
    h.consumer.block_close = True
    running = asyncio.create_task(h.owner.run())
    try:
        await bounded(h.consumer.entered.wait())
        h.signals.emit()
        await bounded(h.consumer.close_entered.wait())
        assert h.trace == ["claim", "claim", "run", "consumer"]
        assert h.signals.releases == [] and not running.done()
        h.consumer.close_release.set()
        await bounded(running)
        await h.owner.close()
        assert h.trace[-2:] == ["consumer", "native"]
        assert h.signals.releases == [signal.SIGTERM, signal.SIGINT]
    finally:
        h.consumer.close_release.set()
        await h.owner.close()
        await running


@pytest.mark.parametrize("cleanup_failure", [False, True])
async def test_repeated_run_cancellation_joins_cleanup_and_failure_beats_cancel(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch, cleanup_failure: bool
) -> None:
    h = ServiceHarness(monkeypatch)
    h.consumer.block_close = True
    if cleanup_failure:
        h.native.error = OSError("NAGATEST /private late descriptor close")
    running = asyncio.create_task(h.owner.run())
    await bounded(h.consumer.entered.wait())
    running.cancel()
    await bounded(h.consumer.close_entered.wait())
    running.cancel()
    await asyncio.sleep(0)
    assert not running.done() and not h.signals.releases
    h.consumer.close_release.set()
    expected = CandidateStartupCleanupError if cleanup_failure else asyncio.CancelledError
    with pytest.raises(expected) as first:
        await bounded(running)
    if cleanup_failure:
        with pytest.raises(CandidateStartupCleanupError) as second:
            await h.owner.close()
        assert first.value is second.value
    else:
        await h.owner.close()
    assert h.trace[-2:] == ["consumer", "native"]
    assert h.signals.releases == [signal.SIGTERM, signal.SIGINT]


@pytest.mark.parametrize("phase", ["consumer", "native", "signals"])
async def test_cleanup_failure_is_cached_without_skipping_other_cleanup_or_retry(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch, phase: str
) -> None:
    h = ServiceHarness(monkeypatch)
    if phase == "consumer":
        h.consumer.close_error = CandidateStartupCleanupError("NAGATEST /private quarantine")
    elif phase == "native":
        h.native.error = OSError("NAGATEST /private physical close")
    else:
        h.signals.fail_release = signal.SIGTERM
    running = asyncio.create_task(h.owner.run())
    await bounded(h.consumer.entered.wait())
    h.owner.request_stop()
    with pytest.raises(CandidateStartupCleanupError) as first:
        await bounded(running)
    for _ in range(2):
        with pytest.raises(CandidateStartupCleanupError) as second:
            await h.owner.close()
        assert second.value is first.value
    assert h.trace[-2:] == ["consumer", "native"] and h.trace.count("native") == 1
    assert h.signals.releases == [signal.SIGTERM, signal.SIGINT]
    assert "NAGATEST" not in "".join(traceback.format_exception(first.value))


async def test_partial_signal_startup_joins_inert_owners_without_entering_consumer(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = ServiceHarness(monkeypatch)
    h.signals.fail_claim = signal.SIGTERM
    with pytest.raises(CandidateStartupError):
        await h.owner.run()
    assert h.trace[-2:] == ["consumer", "native"] and "run" not in h.trace
    assert h.signals.releases == [signal.SIGINT]


async def test_preflight_precedes_signal_or_consumer_start(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = ServiceHarness(monkeypatch)
    monkeypatch.setattr(candidate_preflight.os, "getresuid", lambda: (0, 0, 0))
    with pytest.raises(CandidateStartupError):
        await h.owner.run()
    assert h.trace == ["consumer", "native"] and not h.signals.claims


async def test_close_waiter_cancellation_does_not_cancel_process_teardown(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = ServiceHarness(monkeypatch)
    h.consumer.block_close = True
    closing = asyncio.create_task(h.owner.close())
    await bounded(h.consumer.close_entered.wait())
    closing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await closing
    assert h.trace == ["consumer"]
    h.consumer.close_release.set()
    await bounded(h.owner.close())
    assert h.trace == ["consumer", "native"]


@pytest.mark.parametrize("same_primary", [False, True])
async def test_only_exact_startup_primary_can_replay_without_becoming_cleanup_failure(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch, same_primary: bool
) -> None:
    h = ServiceHarness(monkeypatch)
    h.consumer.run_error = CandidateStartupError("Synthetic startup failure.")
    h.consumer.close_error = (
        h.consumer.run_error
        if same_primary
        else CandidateStartupError("Unrelated failure during close.")
    )
    with pytest.raises(CandidateStartupError) as first:
        await h.owner.run()
    assert isinstance(first.value, CandidateStartupCleanupError) is not same_primary
    with pytest.raises(CandidateStartupError) as second:
        await h.owner.close()
    assert first.value is second.value
    assert h.trace[-2:] == ["consumer", "native"]


async def test_foreign_loop_cannot_close_a_live_process(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = ServiceHarness(monkeypatch)
    running = asyncio.create_task(h.owner.run())
    try:
        await bounded(h.consumer.entered.wait())
        with pytest.raises(CandidateStartupError):
            await asyncio.to_thread(lambda: asyncio.run(h.owner.close()))
        assert not h.consumer.stopped.is_set() and not running.done()
    finally:
        await h.owner.close()
        await running
