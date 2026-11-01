"""Owned runner loop tests with fake consumers/native leases; no parent OS signals."""

import asyncio
import signal
from collections.abc import Callable
from typing import cast

import pytest
from candidate_gui_process_fakes import Signals
from candidate_process_fakes import ServiceHarness
from candidate_startup_fakes import ADDRESS
from candidate_startup_fakes import candidate_process as candidate_process

from naga_control.application import candidate_runner_signals as signals_module
from naga_control.application.candidate_runner_signals import CandidateRunnerSignals
from naga_control.ipc.candidate_preflight import CandidateStartupError
from naga_control.service.candidate_runner import CandidateServiceRunner


class RunnerProbe(CandidateServiceRunner):
    @property
    def owned_loop(self) -> asyncio.AbstractEventLoop:
        assert self._loop is not None
        return self._loop

    async def drive_on_test_loop(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._signals = CandidateRunnerSignals(address=ADDRESS, dispatch=lambda _cb: None)
        await self._drive()

    def dispose_fake_signals(self) -> None:
        assert self._signals is not None
        self._signals.close()

    def exercise_dispatch(
        self, loop: asyncio.AbstractEventLoop, callback: Callable[[], None]
    ) -> None:
        self._loop = loop
        self._dispatch(callback)


def test_service_signal_dispatch_uses_public_selector_wakeup_seam() -> None:
    calls: list[str] = []

    class Loop:
        def call_soon(self, _callback: Callable[[], None]) -> None:
            calls.append("not-woken")

        def call_soon_threadsafe(self, _callback: Callable[[], None]) -> None:
            calls.append("woken")

    runner = RunnerProbe(
        address=ADDRESS, application_factory=ServiceHarness.forbidden_application, candidate=True
    )
    runner.exercise_dispatch(cast(asyncio.AbstractEventLoop, Loop()), lambda: None)
    assert calls == ["woken"]


@pytest.mark.parametrize("candidate", [False, 1, "true", None])
def test_service_runner_requires_exact_opt_in(candidate: object) -> None:
    with pytest.raises(CandidateStartupError):
        CandidateServiceRunner(
            address=ADDRESS,
            application_factory=ServiceHarness.forbidden_application,
            candidate=cast(bool, candidate),
        )


def test_service_runner_owns_new_loop_but_never_replaces_existing_default(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    h, native = ServiceHarness(monkeypatch), Signals()

    def registrar(**_kwargs: object) -> Signals:
        return native

    monkeypatch.setattr(signals_module, "CandidateNativeSignals", registrar)
    original = h.consumer.run

    async def run() -> None:
        asyncio.get_running_loop().call_soon(native.emit)
        await original()

    monkeypatch.setattr(h.consumer, "run", run)
    incumbent = asyncio.new_event_loop()
    asyncio.set_event_loop(incumbent)
    runner = RunnerProbe(
        address=ADDRESS, application_factory=ServiceHarness.forbidden_application, candidate=True
    )
    try:
        assert not h.trace
        assert runner.run() == 0 and runner.closed and not runner.quarantined
        assert runner.owned_loop.is_closed()
        assert asyncio.get_event_loop() is incumbent and not incumbent.is_closed()
        assert native.releases == [signal.SIGTERM, signal.SIGINT]
        assert h.trace == ["run", "consumer", "native"]
        with pytest.raises(CandidateStartupError):
            runner.run()
    finally:
        asyncio.set_event_loop(None)
        incumbent.close()


@pytest.mark.parametrize("phase", ["consumer", "native"])
async def test_failed_drive_retains_loop_and_native_signal_leases_for_quarantine(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch, phase: str
) -> None:
    h, native = ServiceHarness(monkeypatch), Signals()

    def registrar(**_kwargs: object) -> Signals:
        return native

    monkeypatch.setattr(signals_module, "CandidateNativeSignals", registrar)
    h.consumer.stopped.set()
    if phase == "native":
        h.native.error = RuntimeError("synthetic native uncertainty")
    else:
        from naga_control.ipc.candidate_preflight import CandidateStartupCleanupError

        h.consumer.close_error = CandidateStartupCleanupError("Synthetic consumer uncertainty.")
    runner = RunnerProbe(
        address=ADDRESS, application_factory=ServiceHarness.forbidden_application, candidate=True
    )
    await runner.drive_on_test_loop()
    assert runner.quarantined and not runner.closed and runner.owned_loop.is_running()
    assert native.claims == [signal.SIGINT, signal.SIGTERM] and not native.releases
    native.emit()
    assert h.trace.count("consumer") == h.trace.count("native") == 1
    runner.dispose_fake_signals()  # Only fake leases, not a product recovery path.
