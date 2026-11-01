"""Join owned lifecycle tasks without cancelling or abandoning their outcomes."""

import asyncio


async def join_candidate_task[T](task: asyncio.Task[T]) -> T:
    """Waiter cancellation never cancels the retained task or creates error futures.

    Owners retain the task and observe abandoned failures. Unlike shield(), this
    completion-only waiter does not log an owned error after waiter cancellation
    on Python 3.14. No private asyncio attributes or exception hooks are changed.
    """
    ready = asyncio.Event()

    def completed(_task: asyncio.Task[T]) -> None:
        ready.set()

    task.add_done_callback(completed)
    try:
        await ready.wait()
    finally:
        task.remove_done_callback(completed)
    return task.result()
