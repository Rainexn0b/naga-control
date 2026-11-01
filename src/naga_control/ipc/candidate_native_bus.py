"""Opt-in native acquisition; cancellation joins rollback before transfer."""

import asyncio
from collections.abc import Callable
from contextlib import suppress

from dbus_next.constants import NameFlag
from dbus_next.message import Message

from naga_control.ipc.candidate_client import CandidateProxy
from naga_control.ipc.candidate_native_transport import NativeRawBus, NativeTransport
from naga_control.ipc.candidate_preflight import (
    CandidateSession,
    CandidateStartupCleanupError,
    CandidateStartupError,
    candidate_process_preflight,
)
from naga_control.ipc.candidate_service import CandidateControlInterface
from naga_control.ipc.candidate_watch import MessageHandler
from naga_control.service.candidate_tasks import join_candidate_task

_CONNECT_TIMEOUT = 3.0


def _observe[T](task: asyncio.Task[T]) -> None:
    if not task.cancelled():
        task.exception()


class NativeCandidateBus:
    """Transferred transport; exactly one native disconnect waiter owns fd close."""

    def __init__(
        self,
        transport: NativeTransport,
        raw: NativeRawBus,
        cleanup_failed: Callable[[CandidateStartupCleanupError], None],
    ) -> None:
        self._transport, self._raw = transport, raw
        self._cleanup_failed = cleanup_failed
        self._retired = False
        self._disconnect_error: CandidateStartupCleanupError | None = None
        self._lost = asyncio.create_task(self._wait())
        self._lost.add_done_callback(_observe)

    @property
    def unique_name(self) -> str | None:
        return self._raw.unique_name

    async def _wait(self) -> None:
        await self._transport.wait_for_disconnect()
        self._retired = True
        try:
            self._transport.close()
        except Exception:
            self._disconnect_error = CandidateStartupCleanupError(
                "Candidate native descriptor cleanup failed; ownership retained."
            )
            # Startup's transport observers intentionally treat exceptions as loss.
            # The retained factory separately preserves the physical-close barrier.
            self._cleanup_failed(self._disconnect_error)
            raise self._disconnect_error from None

    async def wait_for_disconnect(self) -> None:
        await join_candidate_task(self._lost)

    def disconnect(self) -> None:
        if self._disconnect_error is not None:
            raise self._disconnect_error from None
        if not self._retired and not self._lost.done():
            self._retired = True
            try:
                self._raw.disconnect()
            except Exception:
                self._disconnect_error = CandidateStartupCleanupError(
                    "Candidate native disconnect failed."
                )
                self._cleanup_failed(self._disconnect_error)
                raise self._disconnect_error from None

    def _check(self) -> None:
        if self._retired or self._lost.done():
            raise CandidateStartupError("Candidate native transport is retired.")

    async def call(self, message: Message) -> Message | None:
        self._check()
        return await self._raw.call(message)

    async def request_name(self, name: str, flags: NameFlag) -> object:
        self._check()
        return await self._raw.request_name(name, flags)

    async def release_name(self, name: str) -> object:
        self._check()
        return await self._raw.release_name(name)

    def export(self, path: str, interface: CandidateControlInterface) -> None:
        self._check()
        self._raw.export(path, interface)

    def add_message_handler(self, handler: MessageHandler) -> None:
        self._check()
        self._raw.add_message_handler(handler)

    def remove_message_handler(self, handler: MessageHandler) -> None:
        self._raw.remove_message_handler(handler)

    async def introspect(self, name: str, path: str) -> object:
        self._check()
        return await self._raw.introspect(name, path)

    def get_proxy_object(self, name: str, path: str, introspection: object) -> CandidateProxy:
        self._check()
        return self._raw.get_proxy_object(name, path, introspection)


class _Attempt:
    def __init__(
        self,
        session: CandidateSession,
        cleanup_failed: Callable[[CandidateStartupCleanupError], None],
    ) -> None:
        self.session = session
        self.cleanup_failed = cleanup_failed
        self.transport = NativeTransport()  # Inert, retained before any native constructor.
        self.retired = False
        self.transferred = False
        self._dispose_task: asyncio.Task[None] | None = None

    async def open(self) -> NativeCandidateBus:
        try:
            async with asyncio.timeout(_CONNECT_TIMEOUT):
                raw = await self.transport.connect(self.session.address)
            if self.retired:
                raise CandidateStartupError("Candidate acquisition was retired.")
            if candidate_process_preflight(self.session.address) != self.session:
                raise CandidateStartupError("Native candidate process session changed.")
            return NativeCandidateBus(self.transport, raw, self.cleanup_failed)
        except BaseException:
            try:
                self.transport.close(abort=True)
                await self.transport.wait_for_disconnect()
            except Exception:
                raise CandidateStartupCleanupError(
                    "Native candidate acquisition rollback failed; ownership retained."
                ) from None
            raise

    async def dispose(self, bus: NativeCandidateBus) -> None:
        if self._dispose_task is None:

            async def cleanup() -> None:
                bus.disconnect()
                await bus.wait_for_disconnect()

            self._dispose_task = asyncio.create_task(cleanup())
            self._dispose_task.add_done_callback(_observe)
        await join_candidate_task(self._dispose_task)


class CandidateNativeBuses:
    """Fresh dedicated connections; no address fallback, activation, retry or name claim.

    Successful return transfers all close authority to the consumer. close()
    retires factory admission and joins pending acquisitions only; it must never
    disconnect a transferred/quarantined service singleton behind its owner.
    It DOES surface physical-close failures reported by transferred transports;
    embedders must join it after consumer cleanup before announcing success.
    Keep this factory alive on failed rollback, and join it before stopping its
    event loop. At most two acquisitions can be pending; completed ones are reaped.
    """

    def __init__(self, *, address: str, candidate: bool = False) -> None:
        if candidate is not True:
            raise CandidateStartupError("Native candidate acquisition requires boolean opt-in.")
        self._address = address
        self._loop: asyncio.AbstractEventLoop | None = None
        self._retired = False
        self._attempts: dict[asyncio.Task[NativeCandidateBus], _Attempt] = {}
        self._error: CandidateStartupCleanupError | None = None
        self._close_task: asyncio.Task[None] | None = None

    def _check_loop(self) -> None:
        loop = asyncio.get_running_loop()
        if self._loop is None:
            self._loop = loop
        elif loop is not self._loop:
            raise CandidateStartupError("Native candidate factory belongs to another loop.")

    async def connect(self, address: str) -> NativeCandidateBus:
        self._check_loop()
        if self._retired or address != self._address:
            raise CandidateStartupError("Native candidate acquisition is retired.")
        session = candidate_process_preflight(address)
        self._attempts = {
            task: owner for task, owner in self._attempts.items() if not owner.transferred
        }
        if len(self._attempts) >= 2:
            raise CandidateStartupError("Native candidate acquisition capacity is unavailable.")
        try:
            owner = _Attempt(session, self._remember_error)
        except Exception:
            self._retired = True
            raise CandidateStartupError("Native candidate acquisition failed.") from None
        task = asyncio.create_task(owner.open())
        self._attempts[task] = owner
        task.add_done_callback(_observe)
        try:
            bus = await join_candidate_task(task)
            if self._retired or owner.retired:
                await owner.dispose(bus)
                raise CandidateStartupError("Native candidate acquisition was retired.")
            owner.transferred = True
            return bus
        except asyncio.CancelledError as primary:
            owner.retired = True
            while not task.done():
                with suppress(asyncio.CancelledError, Exception):
                    await join_candidate_task(task)
            if not task.cancelled() and task.exception() is None:
                # Cancellation can race the final transfer callback.
                while True:
                    try:
                        await owner.dispose(task.result())
                        break
                    except asyncio.CancelledError:
                        continue
                    except CandidateStartupCleanupError as error:
                        self._error, self._retired = error, True
                        raise
            failure = None if task.cancelled() else task.exception()
            if isinstance(failure, CandidateStartupCleanupError):
                self._error = failure
                self._retired = True
                raise self._error from None
            raise primary from None
        except CandidateStartupCleanupError as error:
            self._error, self._retired = error, True
            raise
        except Exception:
            self._retired = True
            raise CandidateStartupError("Native candidate acquisition failed.") from None

    async def close(self) -> None:
        self._check_loop()
        self._retired = True
        for owner in self._attempts.values():
            owner.retired = True
        if self._close_task is None:
            self._close_task = asyncio.create_task(self._close())
            self._close_task.add_done_callback(_observe)
        await join_candidate_task(self._close_task)
        if self._error is not None:
            raise self._error from None

    def _remember_error(self, error: CandidateStartupCleanupError) -> None:
        self._error = self._error or error
        self._retired = True

    async def _close(self) -> None:
        for task, owner in tuple(self._attempts.items()):
            with suppress(Exception, asyncio.CancelledError):
                await join_candidate_task(task)
            failure = None if task.cancelled() else task.exception()
            if isinstance(failure, CandidateStartupCleanupError):
                self._error = self._error or failure
            elif failure is None and not task.cancelled() and not owner.transferred:
                try:
                    await owner.dispose(task.result())
                except CandidateStartupCleanupError as error:
                    self._error = self._error or error
        if self._error is not None:
            raise self._error from None
