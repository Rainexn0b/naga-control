"""No real OS handlers: fake signal registry proves conditional token ownership."""

import signal
import traceback
from concurrent.futures import ThreadPoolExecutor
from typing import cast

import pytest
from candidate_native_fakes import Signals
from candidate_startup_fakes import ADDRESS
from candidate_startup_fakes import candidate_process as candidate_process

from naga_control.application import candidate_native_signals as module
from naga_control.application.candidate_native_signals import CandidateNativeSignals
from naga_control.application.candidate_signals import CandidateSignalScope
from naga_control.ipc.candidate_preflight import CandidateStartupCleanupError, CandidateStartupError


@pytest.fixture
def registry(monkeypatch: pytest.MonkeyPatch) -> Signals:
    value = Signals()
    monkeypatch.setattr(module.signal, "getsignal", value.getsignal)
    monkeypatch.setattr(module.signal, "signal", value.set_signal)
    return value


@pytest.mark.parametrize("candidate", [False, 1, "true", None])
def test_native_signals_require_exact_opt_in(candidate: object) -> None:
    with pytest.raises(CandidateStartupError):
        CandidateNativeSignals(
            address=ADDRESS, dispatch=lambda _cb: None, candidate=cast(bool, candidate)
        )


def test_native_scope_queues_bounded_callbacks_then_conditionally_restores(
    candidate_process: None, registry: Signals
) -> None:
    stopped: list[bool] = []
    native = CandidateNativeSignals(
        address=ADDRESS, dispatch=registry.queued.append, candidate=True
    )
    scope = CandidateSignalScope(claim=native.claim, request_stop=lambda: stopped.append(True))
    assert not registry.writes
    scope.start()
    for _ in range(20):
        registry.emit(signal.SIGINT)
        registry.emit(signal.SIGTERM)
    assert len(registry.queued) == 2 and not stopped
    registry.drain()
    assert stopped == [True]
    scope.close()
    scope.close()
    assert registry.handlers == {
        signal.SIGINT: signal.default_int_handler,
        signal.SIGTERM: signal.SIG_DFL,
    }
    assert registry.writes == [signal.SIGINT, signal.SIGTERM, signal.SIGTERM, signal.SIGINT]


def test_retired_or_replaced_handler_never_receives_queued_delivery(
    candidate_process: None, registry: Signals
) -> None:
    delivered: list[bool] = []
    native = CandidateNativeSignals(
        address=ADDRESS, dispatch=registry.queued.append, candidate=True
    )
    release = native.claim(signal.SIGTERM, lambda: delivered.append(True))
    registry.emit(signal.SIGTERM)

    def replacement(_number: int, _frame: object) -> None:
        pass

    registry.handlers[signal.SIGTERM] = replacement
    release()
    registry.drain()
    assert not delivered and registry.handlers[signal.SIGTERM] is replacement
    assert registry.writes == [signal.SIGTERM]


def incumbent_handler(_number: int, _frame: object) -> None:
    pass


@pytest.mark.parametrize("incumbent", [signal.SIG_IGN, incumbent_handler])
def test_incumbent_is_rejected_without_os_mutation(
    candidate_process: None, registry: Signals, incumbent: module.Handler
) -> None:
    registry.handlers[signal.SIGTERM] = incumbent
    native = CandidateNativeSignals(
        address=ADDRESS, dispatch=registry.queued.append, candidate=True
    )
    with pytest.raises(CandidateStartupError, match="incumbent"):
        native.claim(signal.SIGTERM, lambda: None)
    assert registry.handlers[signal.SIGTERM] is incumbent and not registry.writes


def test_foreign_thread_rejection_precedes_registry_access(
    candidate_process: None, registry: Signals
) -> None:
    native = CandidateNativeSignals(
        address=ADDRESS, dispatch=registry.queued.append, candidate=True
    )
    with ThreadPoolExecutor(max_workers=1) as executor, pytest.raises(CandidateStartupError):
        executor.submit(native.claim, signal.SIGTERM, lambda: None).result(timeout=3)
    assert not registry.writes and not registry.gets


@pytest.mark.parametrize("after", [False, True])
def test_partial_os_registration_failure_rolls_back_owned_token(
    candidate_process: None, registry: Signals, after: bool
) -> None:
    native = CandidateNativeSignals(
        address=ADDRESS, dispatch=registry.queued.append, candidate=True
    )
    registry.fail_after, registry.fail_before = after, not after
    with pytest.raises(CandidateStartupError) as error:
        native.claim(signal.SIGTERM, lambda: None)
    assert registry.handlers[signal.SIGTERM] is signal.SIG_DFL
    assert "NAGATEST" not in "".join(traceback.format_exception(error.value))


def test_failed_release_is_retained_without_retry(
    candidate_process: None, registry: Signals
) -> None:
    native = CandidateNativeSignals(
        address=ADDRESS, dispatch=registry.queued.append, candidate=True
    )
    release = native.claim(signal.SIGTERM, lambda: None)
    registry.fail_before = True
    with pytest.raises(CandidateStartupCleanupError) as first:
        release()
    with pytest.raises(CandidateStartupCleanupError) as second:
        release()
    assert first.value is second.value and registry.writes == [signal.SIGTERM, signal.SIGTERM]


def test_dispatch_failure_is_not_false_clean_signal_release(
    candidate_process: None, registry: Signals
) -> None:
    def fail(_callback: object) -> None:
        raise RuntimeError("NAGATEST /private dispatch failure")

    native = CandidateNativeSignals(address=ADDRESS, dispatch=fail, candidate=True)
    release = native.claim(signal.SIGTERM, lambda: None)
    registry.emit(signal.SIGTERM)
    with pytest.raises(CandidateStartupCleanupError) as error:
        release()
    assert registry.handlers[signal.SIGTERM] is signal.SIG_DFL
    assert "NAGATEST" not in "".join(traceback.format_exception(error.value))


def test_scope_releases_first_native_lease_if_second_signal_has_an_incumbent(
    candidate_process: None, registry: Signals
) -> None:
    registry.handlers[signal.SIGTERM] = signal.SIG_IGN
    native = CandidateNativeSignals(
        address=ADDRESS, dispatch=registry.queued.append, candidate=True
    )
    scope = CandidateSignalScope(claim=native.claim, request_stop=lambda: None)
    with pytest.raises(CandidateStartupError):
        scope.start()
    assert registry.handlers[signal.SIGINT] is signal.default_int_handler
    assert registry.handlers[signal.SIGTERM] is signal.SIG_IGN
    assert registry.writes == [signal.SIGINT, signal.SIGINT]


def test_changed_session_rejects_signal_claim_before_registry_access(
    candidate_process: None, registry: Signals, monkeypatch: pytest.MonkeyPatch
) -> None:
    native = CandidateNativeSignals(
        address=ADDRESS, dispatch=registry.queued.append, candidate=True
    )
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/other")
    with pytest.raises(CandidateStartupError):
        native.claim(signal.SIGTERM, lambda: None)
    assert not registry.writes and not registry.gets


def test_partial_native_registration_rollback_failure_stays_a_scope_cleanup_barrier(
    candidate_process: None, registry: Signals, monkeypatch: pytest.MonkeyPatch
) -> None:
    native = CandidateNativeSignals(
        address=ADDRESS, dispatch=registry.queued.append, candidate=True
    )
    scope = CandidateSignalScope(claim=native.claim, request_stop=lambda: None)

    def partial(number: signal.Signals, handler: module.Handler) -> module.Handler:
        previous = registry.set_signal(number, handler)
        if number == signal.SIGTERM:
            registry.fail_before = True  # Its owned restoration will fail before mutation.
            raise RuntimeError("NAGATEST /private partially registered signal")
        return previous

    monkeypatch.setattr(module.signal, "signal", partial)
    with pytest.raises(CandidateStartupCleanupError) as first:
        scope.start()
    with pytest.raises(CandidateStartupCleanupError) as second:
        scope.close()
    assert first.value is second.value
    assert registry.handlers[signal.SIGINT] is signal.default_int_handler
    assert registry.handlers[signal.SIGTERM] is not signal.SIG_DFL
    registry.emit(signal.SIGTERM)  # Uncertain retained registration is already inert.
    assert not registry.queued
    assert "NAGATEST" not in "".join(traceback.format_exception(first.value))
