"""Candidate-only loop thread: join resources before stopping, never cancel-all."""

import asyncio
import threading
import time
from collections.abc import Awaitable, Callable
from concurrent.futures import Future, TimeoutError
from contextlib import suppress
from typing import Protocol

from naga_control.gui.worker import CoroFactory
from naga_control.ipc.candidate_preflight import CandidateStartupCleanupError, CandidateStartupError


class GuiLifetime(Protocol):
    async def close(self) -> None: ...


class CandidateGuiPendingError(CandidateStartupError):
    """A bounded wait expired, not proof of failure or released ownership."""


class CandidateGuiWorker[T: GuiLifetime]:
    """One-shot bounded owner. Keep alive after timeout or uncertain cleanup.

    Two public command reservations permit one ordinary action plus disconnect.
    A separate retained shutdown slot cannot be crowded out. Returned Futures
    are running/non-cancellable handles, not cancellation authority over tasks.
    The embedding main thread must join close before dropping this worker.
    """

    def __init__(self, initialize: Callable[[], Awaitable[T]]) -> None:
        self._initialize = initialize
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._ready: Future[T] = Future()
        self._closed: Future[None] = Future()
        self._ready.set_running_or_notify_cancel()
        self._closed.set_running_or_notify_cancel()
        self._entered = False
        self._closing = False
        self._runtime: T | None = None
        self._initializing: asyncio.Task[None] | None = None
        self._shutdown: asyncio.Task[None] | None = None
        self._pending: dict[Future[object], asyncio.Task[None] | None] = {}
        self._safe_to_close = False
        self._initialization_uncertain = False

    @property
    def running(self) -> bool:
        thread = self._thread
        return thread is not None and thread.is_alive()

    def start(self, timeout: float = 5) -> T:
        with self._lock:
            if self._entered or self._closing:
                raise CandidateStartupError("Candidate worker cannot be restarted.")
            self._entered = True
            self._thread = threading.Thread(
                target=self._run, name="naga-candidate-gui", daemon=True
            )
            try:
                self._thread.start()
            except Exception:
                self._closed.set_result(None)  # No thread entered; no resource was acquired.
                raise CandidateStartupError("Candidate worker startup failed.") from None
        try:
            return self._ready.result(timeout=timeout)
        except TimeoutError:
            self.request_close()
            raise CandidateGuiPendingError("Candidate worker startup is still pending.") from None

    def submit(self, factory: CoroFactory) -> Future[object]:
        with self._lock:
            loop = self._loop
            if (
                self._closing
                or loop is None
                or not loop.is_running()
                or not self.running
                or not self._ready.done()
                or self._ready.exception() is not None
                or len(self._pending) >= 2
            ):
                raise CandidateStartupError("Candidate worker command admission is unavailable.")
            result: Future[object] = Future()
            result.set_running_or_notify_cancel()
            self._pending[result] = None
            try:
                loop.call_soon_threadsafe(self._dispatch, factory, result)
            except Exception:
                self._pending.pop(result)
                raise CandidateStartupError("Candidate worker command submission failed.") from None
            return result

    def _dispatch(self, factory: CoroFactory, result: Future[object]) -> None:
        task = asyncio.create_task(self._command(factory, result))
        task.add_done_callback(self._observe)
        with self._lock:
            self._pending[result] = task

    async def _command(self, factory: CoroFactory, result: Future[object]) -> None:
        failure: CandidateStartupError | None = None
        value: object = None
        try:
            if self._closing:
                raise CandidateStartupError("Candidate command was retired before dispatch.")
            value = await factory()
        except (Exception, asyncio.CancelledError):
            failure = CandidateStartupError("Candidate GUI command failed.")
        with self._lock:
            self._pending.pop(result)
        if failure is None:
            result.set_result(value)
        else:
            result.set_exception(failure)

    def request_close(self) -> Future[None]:
        with self._lock:
            if not self._closing:
                self._closing = True  # Terminal command admission before a loop callback.
                if not self._entered:
                    self._closed.set_result(None)
                elif self._loop is not None:
                    self._loop.call_soon_threadsafe(self._begin_shutdown)
            return self._closed

    def close(self, timeout: float = 5) -> None:
        if self._thread is threading.current_thread():
            raise CandidateStartupError("Candidate worker cannot join itself.")
        started = time.monotonic()
        try:
            self.request_close().result(timeout=timeout)
        except TimeoutError:
            raise CandidateGuiPendingError("Candidate GUI cleanup is still pending.") from None
        thread = self._thread
        if thread is not None and thread.ident is not None:
            thread.join(max(0, timeout - (time.monotonic() - started)))
            if thread.is_alive():
                raise CandidateGuiPendingError("Candidate worker thread join is still pending.")

    def _run(self) -> None:
        loop: asyncio.AbstractEventLoop | None = None
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            with self._lock:
                self._loop = loop
                self._initializing = loop.create_task(self._start_runtime())
                if self._closing:
                    loop.call_soon(self._begin_shutdown)
            loop.run_forever()
            if not self._safe_to_close:
                raise CandidateStartupCleanupError("Candidate loop stopped before cleanup proof.")
            loop.run_until_complete(loop.shutdown_asyncgens())
            loop.run_until_complete(loop.shutdown_default_executor())
            loop.close()
            self._closed.set_result(None)
        except Exception:
            if not self._ready.done():
                self._ready.set_exception(CandidateStartupError("Candidate worker startup failed."))
            if not self._closed.done():
                self._closed.set_exception(
                    CandidateStartupCleanupError(
                        "Candidate worker cleanup failed; ownership retained."
                    )
                )
            # No cancellation, loop close or thread-reference discard on uncertainty.

    async def _start_runtime(self) -> None:
        try:
            self._runtime = await self._initialize()
        except CandidateStartupCleanupError:
            self._initialization_uncertain = True
            self._ready.set_exception(
                CandidateStartupCleanupError(
                    "Candidate initialization cleanup failed; ownership retained."
                )
            )
            self.request_close()
        except (Exception, asyncio.CancelledError):
            self._ready.set_exception(CandidateStartupError("Candidate GUI initialization failed."))
            self.request_close()
        else:
            self._ready.set_result(self._runtime)

    def _begin_shutdown(self) -> None:
        if self._shutdown is None:
            self._shutdown = asyncio.create_task(self._drain())
            self._shutdown.add_done_callback(self._observe)

    async def _drain(self) -> None:
        if self._initializing is not None:
            await self._initializing  # Late initialization transfers before close.
        failed = self._initialization_uncertain
        if self._runtime is not None:
            try:
                await self._runtime.close()
            except (Exception, asyncio.CancelledError):
                failed = True
        with self._lock:
            tasks = tuple(task for task in self._pending.values() if task is not None)
        for task in tasks:
            with suppress(Exception, asyncio.CancelledError):
                await task
        current = asyncio.current_task()
        if any(task is not current and not task.done() for task in asyncio.all_tasks()):
            failed = True  # Never cancel unknown/uncertain resources to manufacture success.
        if failed:
            self._closed.set_exception(
                CandidateStartupCleanupError("Candidate GUI cleanup failed; worker retained.")
            )
            return  # Retain the live loop/runtime for operator/process recovery.
        self._safe_to_close = True
        asyncio.get_running_loop().call_soon(asyncio.get_running_loop().stop)

    @staticmethod
    def _observe(task: asyncio.Task[None]) -> None:
        if not task.cancelled():
            task.exception()
