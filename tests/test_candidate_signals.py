"""Signal callbacks fence once; partial registration and token cleanup stay owned."""

import signal
import traceback

import pytest
from candidate_gui_process_fakes import Signals

from naga_control.application.candidate_signals import CandidateSignalScope
from naga_control.ipc.candidate_preflight import CandidateStartupCleanupError, CandidateStartupError


def test_explicit_scope_claims_only_two_signals_and_retired_callbacks_are_inert() -> None:
    claims = Signals()
    stopped: list[bool] = []
    scope = CandidateSignalScope(claim=claims.claim, request_stop=lambda: stopped.append(True))
    assert not claims.claims
    scope.start()
    assert claims.claims == [signal.SIGINT, signal.SIGTERM]
    claims.emit()
    claims.emit(signal.SIGINT)
    assert stopped == [True]
    scope.close()
    scope.close()
    assert claims.releases == [signal.SIGTERM, signal.SIGINT]
    for callback in claims.old:
        callback()
    assert stopped == [True] and claims.callbacks == {}


@pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGTERM])
def test_partial_signal_acquisition_rolls_back_without_raw_context(number: signal.Signals) -> None:
    claims = Signals()
    claims.fail_claim = number
    scope = CandidateSignalScope(claim=claims.claim, request_stop=lambda: None)
    with pytest.raises(CandidateStartupError) as raised:
        scope.start()
    assert "NAGATEST" not in "".join(traceback.format_exception(raised.value))
    assert not claims.callbacks
    scope.close()


def test_failed_release_attempts_both_tokens_and_replays_exact_error_without_retry() -> None:
    claims = Signals()
    claims.fail_release = signal.SIGTERM
    scope = CandidateSignalScope(claim=claims.claim, request_stop=lambda: None)
    scope.start()
    with pytest.raises(CandidateStartupCleanupError) as first:
        scope.close()
    with pytest.raises(CandidateStartupCleanupError) as second:
        scope.close()
    assert first.value is second.value
    assert claims.releases == [signal.SIGTERM, signal.SIGINT]


def test_replacement_handler_is_not_removed_by_old_lease_cleanup() -> None:
    claims = Signals()
    scope = CandidateSignalScope(claim=claims.claim, request_stop=lambda: None)
    scope.start()

    def replacement() -> None:
        pass

    claims.callbacks[signal.SIGTERM] = replacement
    scope.close()
    assert claims.callbacks == {signal.SIGTERM: replacement}


def test_closed_scope_cannot_acquire_signals_again() -> None:
    claims = Signals()
    scope = CandidateSignalScope(claim=claims.claim, request_stop=lambda: None)
    scope.close()
    with pytest.raises(CandidateStartupError):
        scope.start()
    assert claims.claims == []
