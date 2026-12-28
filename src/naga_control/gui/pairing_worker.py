"""Nonblocking Qt-facing loop owner; ambiguous native start never means clean exit."""

import asyncio
import threading
from collections.abc import Awaitable, Callable
from concurrent.futures import Future
from typing import Protocol

from naga_control.gui.worker import CoroFactory
from naga_control.ipc.candidate_preflight import CandidateStartupCleanupError, CandidateStartupError


class PairingLifetime(Protocol):
    async def close(self) -> None: ...


class PairingWorker[T: PairingLifetime]:
    def __init__(self, initialize: Callable[[], Awaitable[T]]) -> None:
        self._initialize = initialize
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._runtime: T | None = None
        self._initializing: asyncio.Task[None] | None = None
        self._shutdown: asyncio.Task[None] | None = None
        self._jobs: dict[Future[object], asyncio.Task[None] | None] = {}
        self._ready: Future[T] = Future()
        self._closed: Future[None] = Future()
        self._ready.set_running_or_notify_cancel()
        self._closed.set_running_or_notify_cancel()
        self._entered = self._closing = self._uncertain = self._safe = False

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> Future[T]:
        with self._lock:
            if self._entered or self._closing:
                raise CandidateStartupError("Pairing worker is one-shot.")
            self._entered = True
            try:
                self._thread = threading.Thread(target=self._run, name="naga-pairing", daemon=True)
            except BaseException:
                self._closing = True
                self._ready.set_exception(
                    CandidateStartupError("Pairing worker construction failed.")
                )
                self._closed.set_result(None)
                return self._ready
            try:
                self._thread.start()
            except BaseException:
                self._closing = self._uncertain = True
                self._ready.set_exception(
                    CandidateStartupError("Pairing worker start is uncertain.")
                )
                self._closed.set_exception(
                    CandidateStartupCleanupError("Pairing worker retained after uncertain start.")
                )
            return self._ready

    def submit(self, factory: CoroFactory) -> Future[object]:
        with self._lock:
            loop = self._loop
            if (
                self._closing
                or loop is None
                or not self._ready.done()
                or self._ready.exception() is not None
                or len(self._jobs) >= 2
            ):
                raise CandidateStartupError("Pairing worker admission is unavailable.")
            future: Future[object] = Future()
            future.set_running_or_notify_cancel()
            self._jobs[future] = None
            try:
                loop.call_soon_threadsafe(self._dispatch, factory, future)
            except BaseException:
                self._closing = self._uncertain = True
                self._jobs.pop(future, None)
                raise CandidateStartupError("Pairing worker dispatch failed.") from None
            return future

    def _dispatch(self, factory: CoroFactory, future: Future[object]) -> None:
        if future not in self._jobs:
            return
        coroutine = self._command(factory, future)
        try:
            task = asyncio.create_task(coroutine)
        except BaseException:
            coroutine.close()
            self._uncertain = True
            self._jobs.pop(future, None)
            future.set_exception(CandidateStartupError("Pairing dispatch is uncertain."))
            self.request_close()
            return
        task.add_done_callback(self._observe)
        with self._lock:
            self._jobs[future] = task

    async def _command(self, factory: CoroFactory, future: Future[object]) -> None:
        try:
            try:
                if self._closing:
                    raise CandidateStartupError("Pairing command retired before dispatch.")
                value = await factory()
            except BaseException:
                future.set_exception(
                    CandidateStartupError("Pairing request failed; outcome may be unknown.")
                )
            else:
                future.set_result(value)
        except BaseException:
            self._uncertain = True  # A completion callback failed; retain the owner.
        finally:
            with self._lock:
                self._jobs.pop(future, None)  # Includes pre-registered completion callbacks.

    def request_close(self) -> Future[None]:
        with self._lock:
            self._closing = True
            if not self._entered and not self._closed.done():
                self._closed.set_result(None)
            elif self._loop is not None and not self._closed.done():
                try:
                    self._loop.call_soon_threadsafe(self._begin_close)
                except BaseException:
                    self._uncertain = True
                    self._closed.set_exception(
                        CandidateStartupCleanupError(
                            "Pairing close dispatch failed; owner retained."
                        )
                    )
            return self._closed

    def joined(self) -> bool:
        """Qt may call after close completion; never block its event loop."""
        if not self._closed.done():
            return False
        self._closed.result()
        thread = self._thread
        if thread is threading.current_thread():
            raise CandidateStartupCleanupError("Pairing worker cannot join itself.")
        if thread is not None and thread.ident is not None:
            thread.join(0)
            return not thread.is_alive()
        return not self._uncertain

    def _run(self) -> None:
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            with self._lock:
                self._loop = loop
                self._initializing = loop.create_task(self._start())
                if self._closing:
                    loop.call_soon(self._begin_close)
            loop.run_forever()
            if not self._safe:
                raise CandidateStartupCleanupError("Pairing loop stopped before cleanup proof.")
            loop.run_until_complete(loop.shutdown_asyncgens())
            loop.run_until_complete(loop.shutdown_default_executor())
            loop.close()
            if not self._closed.done():
                self._closed.set_result(None)
        except BaseException:
            if not self._ready.done():
                self._ready.set_exception(
                    CandidateStartupError("Pairing worker initialization failed.")
                )
            if not self._closed.done():
                self._closed.set_exception(
                    CandidateStartupCleanupError(
                        "Pairing worker cleanup failed; ownership retained."
                    )
                )

    async def _start(self) -> None:
        try:
            self._runtime = await self._initialize()
        except BaseException:
            self._uncertain = True  # No returned lifetime means no cleanup proof.
            if not self._ready.done():
                self._ready.set_exception(
                    CandidateStartupError("Pairing frontend initialization failed.")
                )
            self.request_close()
        else:
            if not self._ready.done():
                self._ready.set_result(self._runtime)

    def _begin_close(self) -> None:
        if self._shutdown is None:
            self._shutdown = asyncio.create_task(self._drain())
            self._shutdown.add_done_callback(self._observe)

    async def _drain(self) -> None:
        if self._initializing is not None:
            await self._initializing
        failed = self._uncertain
        if self._runtime is not None:
            try:
                await self._runtime.close()
            except BaseException:
                failed = True
        while self._jobs:
            tasks = tuple(task for task in self._jobs.values() if task is not None)
            for task in tasks:
                await asyncio.wait((task,))  # Completion-only; never cancel entered jobs.
            if not tasks:
                await asyncio.sleep(0)
        if any(
            task is not asyncio.current_task() and not task.done() for task in asyncio.all_tasks()
        ):
            failed = True
        if failed or self._uncertain:
            if not self._closed.done():
                self._closed.set_exception(
                    CandidateStartupCleanupError(
                        "Pairing cleanup incomplete; loop and owner retained."
                    )
                )
            return
        self._safe = True
        asyncio.get_running_loop().call_soon(asyncio.get_running_loop().stop)

    @staticmethod
    def _observe(task: asyncio.Task[None]) -> None:
        if not task.cancelled():
            task.exception()
