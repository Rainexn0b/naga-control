"""Real candidate loop/thread ownership, bounded commands and no cancel-all escape."""

import asyncio
import threading
import traceback

import pytest
from candidate_gui_process_fakes import Lifetime
from candidate_gui_process_fakes import no_gui_process_loop_errors as no_gui_process_loop_errors
from candidate_lifecycle_fakes import no_lifecycle_loop_errors as no_lifecycle_loop_errors

from naga_control.gui.candidate_worker import CandidateGuiPendingError, CandidateGuiWorker
from naga_control.ipc.candidate_preflight import CandidateStartupCleanupError, CandidateStartupError


def test_real_worker_is_inert_until_started_and_joins_runtime_before_thread_exit() -> None:
    lifetime = Lifetime()
    worker = CandidateGuiWorker(lifetime.initialize)
    assert not worker.running and lifetime.loop is None
    assert worker.start() is lifetime and worker.running

    async def thread() -> int:
        return threading.get_ident()

    result = worker.submit(thread)
    assert not result.cancel()
    assert result.result(timeout=3) != threading.get_ident()
    worker.close()
    worker.close()
    assert not worker.running and lifetime.closes == 1
    with pytest.raises(CandidateStartupError):
        worker.start()


def test_stopped_worker_rejects_without_creating_a_coroutine() -> None:
    lifetime = Lifetime()
    worker = CandidateGuiWorker(lifetime.initialize)
    called: list[bool] = []

    async def operation() -> None:
        called.append(True)

    with pytest.raises(CandidateStartupError):
        worker.submit(operation)
    worker.close()
    with pytest.raises(CandidateStartupError):
        worker.start()
    assert not called and lifetime.closes == 0


def test_two_command_slots_cannot_crowd_out_owned_shutdown() -> None:
    lifetime = Lifetime()
    worker = CandidateGuiWorker(lifetime.initialize)
    worker.start()
    entered, release = threading.Event(), threading.Event()

    async def operation() -> None:
        entered.set()
        assert await asyncio.to_thread(release.wait, 8)

    first = worker.submit(operation)
    assert entered.wait(3)
    second = worker.submit(operation)
    try:
        with pytest.raises(CandidateStartupError):
            worker.submit(operation)
        closed = worker.request_close()
        assert not closed.cancel() and not closed.done() and worker.running
        with pytest.raises(CandidateStartupError):
            worker.submit(operation)
    finally:
        release.set()
        worker.close()
    assert first.done() and second.done() and not worker.running


async def test_cancelled_external_waiter_cannot_cancel_the_owned_command() -> None:
    lifetime = Lifetime()
    worker = CandidateGuiWorker(lifetime.initialize)
    worker.start()
    entered, release, cancelled = threading.Event(), threading.Event(), threading.Event()

    async def operation() -> int:
        entered.set()
        try:
            assert await asyncio.to_thread(release.wait, 8)
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return 19

    result = worker.submit(operation)
    assert entered.wait(3)
    waiter = asyncio.wrap_future(result)
    try:
        assert not result.cancel()  # The admitted handle itself is already running.
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter
        await asyncio.sleep(0)  # Let wrap_future's cancellation bridge actually run.
        assert not result.cancelled() and not cancelled.is_set()
        release.set()
        assert await asyncio.to_thread(result.result, 3) == 19
    finally:
        release.set()
        worker.close()


def test_close_timeout_retains_live_thread_and_later_join_is_clean() -> None:
    lifetime = Lifetime()
    lifetime.block_close = True
    worker = CandidateGuiWorker(lifetime.initialize)
    worker.start()
    try:
        with pytest.raises(CandidateGuiPendingError):
            worker.close(timeout=0.01)
        assert lifetime.close_entered.wait(3) and worker.running and lifetime.closes == 1
        lifetime.close_release.set()
        worker.close()
        assert not worker.running and lifetime.closes == 1
    finally:
        lifetime.close_release.set()
        worker.close()


def test_start_timeout_owns_late_initialization_and_cleanup() -> None:
    lifetime = Lifetime()
    release = threading.Event()

    async def initialize() -> Lifetime:
        await asyncio.to_thread(release.wait, 8)
        return await lifetime.initialize()

    worker = CandidateGuiWorker(initialize)
    try:
        with pytest.raises(CandidateGuiPendingError):
            worker.start(timeout=0.01)
        assert worker.running
        release.set()
        worker.close()
        assert lifetime.closes == 1 and not worker.running
    finally:
        release.set()
        worker.close()


def test_failed_cleanup_replays_exact_error_and_keeps_loop_running_without_retry() -> None:
    lifetime = Lifetime()
    lifetime.error = RuntimeError("NAGATEST /private failed GUI cleanup")
    worker = CandidateGuiWorker(lifetime.initialize)
    worker.start()
    try:
        with pytest.raises(CandidateStartupCleanupError) as first:
            worker.close()
        with pytest.raises(CandidateStartupCleanupError) as second:
            worker.close()
        assert first.value is second.value and lifetime.closes == 1 and worker.running
        assert "NAGATEST" not in "".join(traceback.format_exception(first.value))
    finally:
        lifetime.dispose_fake_quarantine()


def test_failed_initialization_is_fixed_and_rolls_back_empty_loop() -> None:
    async def initialize() -> Lifetime:
        raise RuntimeError("NAGATEST /private initializer")

    worker = CandidateGuiWorker(initialize)
    with pytest.raises(CandidateStartupError) as raised:
        worker.start()
    worker.close()
    assert not worker.running and "NAGATEST" not in "".join(
        traceback.format_exception(raised.value)
    )


def test_uncertain_initialization_cannot_stop_loop_without_a_returned_runtime() -> None:
    lifetime = Lifetime()

    async def initialize() -> Lifetime:
        await lifetime.initialize()  # Test-owned factory retains its pre-transfer resource.
        raise CandidateStartupCleanupError("NAGATEST /private uncertain acquisition")

    worker = CandidateGuiWorker(initialize)
    try:
        with pytest.raises(CandidateStartupCleanupError):
            worker.start()
        with pytest.raises(CandidateStartupCleanupError):
            worker.close()
        assert worker.running and lifetime.closes == 0
    finally:
        lifetime.dispose_fake_quarantine()


def test_unjoined_background_task_prevents_false_clean_shutdown() -> None:
    lifetime = Lifetime()
    ghosts: list[asyncio.Task[None]] = []

    async def ghost() -> None:
        await asyncio.Event().wait()

    async def initialize() -> Lifetime:
        ghosts.append(asyncio.create_task(ghost()))
        return await lifetime.initialize()

    worker = CandidateGuiWorker(initialize)
    worker.start()
    try:
        with pytest.raises(CandidateStartupCleanupError):
            worker.close()
        assert worker.running and not ghosts[0].cancelled()
    finally:

        async def dispose_owned_fake() -> None:
            ghosts[0].cancel()
            await asyncio.gather(*ghosts, return_exceptions=True)

        assert lifetime.loop is not None
        if lifetime.loop.is_running():
            asyncio.run_coroutine_threadsafe(dispose_owned_fake(), lifetime.loop).result(timeout=3)
            lifetime.dispose_fake_quarantine()
        else:
            # Negative guard probes may have unsafely closed this fake loop.
            # Do not create an unawaitable cleanup coroutine on that closed loop.
            for task in ghosts:
                coroutine = task.get_coro()
                if coroutine is not None:
                    coroutine.close()


def test_worker_refuses_self_join_without_stopping_its_loop() -> None:
    lifetime = Lifetime()
    worker = CandidateGuiWorker(lifetime.initialize)
    worker.start()

    async def join() -> None:
        with pytest.raises(CandidateStartupError):
            worker.close()

    try:
        worker.submit(join).result(timeout=3)
        assert worker.running
    finally:
        worker.close()
