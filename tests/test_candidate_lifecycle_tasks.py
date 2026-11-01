"""Owned completion waits stay cancellation-safe without abandoned error futures."""

import asyncio

import pytest
from candidate_lifecycle_fakes import no_lifecycle_loop_errors as no_lifecycle_loop_errors
from dock_runtime_fakes import bounded

from naga_control.service.candidate_tasks import join_candidate_task


@pytest.mark.parametrize("failure", [False, True])
async def test_cancelled_waiter_retains_owned_result_or_exact_error_without_loop_diagnostics(
    failure: bool,
) -> None:
    released = asyncio.Event()
    error = RuntimeError("synthetic owned failure")

    async def operation() -> int:
        await released.wait()
        if failure:
            raise error
        return 17

    owned = asyncio.create_task(operation())
    owned.add_done_callback(lambda task: None if task.cancelled() else task.exception())
    waiter = asyncio.create_task(join_candidate_task(owned))
    try:
        await asyncio.sleep(0)
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await bounded(waiter)
        assert not owned.done() and not owned.cancelled()
        released.set()
        if failure:
            with pytest.raises(RuntimeError) as raised:
                await bounded(join_candidate_task(owned))
            assert raised.value is error
        else:
            assert await bounded(join_candidate_task(owned)) == 17
    finally:
        released.set()
        await asyncio.gather(owned, waiter, return_exceptions=True)
