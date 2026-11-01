"""Logical process release never releases runner-owned native OS leases early."""

import asyncio
import signal
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import pytest
from candidate_gui_process_fakes import Signals
from candidate_startup_fakes import ADDRESS
from candidate_startup_fakes import candidate_process as candidate_process

from naga_control.application import candidate_runner_signals as module
from naga_control.application.candidate_runner_signals import (
    CandidateRunnerSignals,
    candidate_runner_preflight,
)
from naga_control.ipc.candidate_preflight import CandidateStartupCleanupError, CandidateStartupError


def make(monkeypatch: pytest.MonkeyPatch) -> tuple[CandidateRunnerSignals, Signals]:
    native = Signals()

    def factory(**_kwargs: object) -> Signals:
        return native

    monkeypatch.setattr(module, "CandidateNativeSignals", factory)
    return CandidateRunnerSignals(address=ADDRESS, dispatch=lambda _cb: None), native


def test_borrower_release_is_logical_and_runner_keeps_native_leases(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    bridge, native = make(monkeypatch)
    notified: list[bool] = []
    release = bridge.claim(signal.SIGTERM, lambda: notified.append(True))
    native.emit()
    assert notified == [True] and not native.releases
    release()
    native.emit()
    assert notified == [True] and not native.releases
    bridge.close()
    bridge.close()
    assert native.releases == [signal.SIGTERM]
    for callback in native.old:
        callback()
    assert notified == [True]


def test_runner_release_failure_is_cached_but_attempts_both_leases(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    bridge, native = make(monkeypatch)
    bridge.claim(signal.SIGINT, lambda: None)
    bridge.claim(signal.SIGTERM, lambda: None)
    native.fail_release = signal.SIGTERM
    with pytest.raises(CandidateStartupCleanupError) as first:
        bridge.close()
    with pytest.raises(CandidateStartupCleanupError) as second:
        bridge.close()
    assert first.value is second.value and native.releases == [signal.SIGTERM, signal.SIGINT]


def test_partial_native_claim_cleanup_uncertainty_cannot_become_clean_runner_close(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    bridge, native = make(monkeypatch)
    original = native.claim

    def claim(number: signal.Signals, callback: Callable[[], None]) -> Callable[[], None]:
        if number == signal.SIGTERM:
            raise CandidateStartupCleanupError("Synthetic native rollback uncertainty.")
        return original(number, callback)

    monkeypatch.setattr(native, "claim", claim)
    bridge.claim(signal.SIGINT, lambda: None)
    with pytest.raises(CandidateStartupCleanupError) as first:
        bridge.claim(signal.SIGTERM, lambda: None)
    with pytest.raises(CandidateStartupCleanupError) as second:
        bridge.close()
    assert first.value is second.value and native.releases == [signal.SIGINT]


async def test_runner_preflight_rejects_running_loop_without_changing_it(
    candidate_process: None,
) -> None:
    loop = asyncio.get_running_loop()
    with pytest.raises(CandidateStartupError):
        candidate_runner_preflight(ADDRESS)
    assert asyncio.get_running_loop() is loop


def test_runner_preflight_rejects_foreign_thread_before_loop_creation(
    candidate_process: None,
) -> None:
    with ThreadPoolExecutor(max_workers=1) as executor, pytest.raises(CandidateStartupError):
        executor.submit(candidate_runner_preflight, ADDRESS).result(timeout=3)
