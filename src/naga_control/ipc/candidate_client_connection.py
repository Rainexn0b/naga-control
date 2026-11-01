"""Watched client acquisition on a required fresh, explicitly supplied bus."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

from naga_control.ipc.candidate_client import (
    CandidateCalls,
    CandidateClient,
    CandidateClientBus,
    CandidateClientError,
)
from naga_control.ipc.candidate_service import CANDIDATE_INTERFACE, CANDIDATE_OBJECT_PATH
from naga_control.ipc.candidate_watch import CandidateBusWatch, CandidateWatchBus
from naga_control.ipc.candidate_watch_owner import CandidateWatchOwner
from naga_control.ipc.service import BUS_NAME


class CandidateConnectionBus(CandidateClientBus, CandidateWatchBus, Protocol):
    """One dedicated connected bus; wait completion means transport is closed."""


class _WatchedCalls:
    def __init__(self, calls: CandidateCalls, watch: CandidateBusWatch, owner: str) -> None:
        self._calls, self._watch, self._owner = calls, watch, owner

    async def _guarded[T](self, operation: Callable[[], Awaitable[T]]) -> T:
        self._watch.check(self._owner)
        try:
            result = await operation()
        except Exception:
            self._watch.check(self._owner)
            raise
        self._watch.check(self._owner)
        return result

    async def call_get_snapshot(self) -> str:
        return await self._guarded(self._calls.call_get_snapshot)

    async def call_get_polling_configuration(self) -> str:
        return await self._guarded(self._calls.call_get_polling_configuration)

    async def call_select_route(self, generation: int, route: str) -> str:
        return await self._guarded(lambda: self._calls.call_select_route(generation, route))

    async def call_read_polling(self, generation: int) -> str:
        return await self._guarded(lambda: self._calls.call_read_polling(generation))

    async def call_get_polling_state(self, generation: int) -> str:
        return await self._guarded(lambda: self._calls.call_get_polling_state(generation))

    async def call_apply_polling_configuration(self, generation: int, document: str) -> str:
        return await self._guarded(
            lambda: self._calls.call_apply_polling_configuration(generation, document)
        )

    async def call_restore_polling(self, generation: int) -> str:
        return await self._guarded(lambda: self._calls.call_restore_polling(generation))

    async def call_prepare_shutdown(self) -> None:
        await self._guarded(self._calls.call_prepare_shutdown)

    async def call_exit(self) -> None:
        await self._guarded(self._calls.call_exit)


@dataclass(frozen=True, slots=True)
class WatchedCandidateConnection:
    client: CandidateClient
    close: Callable[[], Awaitable[None]]


class CandidateClientConnector:
    """Retain construction/cleanup ownership even when acquisition never returns.

    Keep this connector alive while its opener is used, including after failed
    cleanup. It permits one connection, has no force-release/retry API, and never
    selects a bus address, activates a service or follows a replacement owner.
    """

    def __init__(self, *, bus_factory: Callable[[], Awaitable[CandidateConnectionBus]]) -> None:
        self._factory = bus_factory
        self._opening = False
        self._owner: CandidateWatchOwner | None = None

    async def open(self, invalidate: Callable[[], None]) -> WatchedCandidateConnection:
        if self._opening or self._owner is not None:
            raise CandidateClientError("Unavailable")
        self._opening = True
        try:
            return await self._open(invalidate)
        except asyncio.CancelledError:
            raise
        except Exception:
            raise CandidateClientError("Unavailable") from None
        finally:
            self._opening = False

    async def _open(self, invalidate: Callable[[], None]) -> WatchedCandidateConnection:
        # The factory owns interrupted acquisition until it transfers a bus.
        bus = await self._factory()
        watch = CandidateBusWatch(bus, BUS_NAME, invalidate=invalidate, lost=invalidate)
        owner = CandidateWatchOwner(bus, watch)
        self._owner = owner
        try:
            await watch.start()
            unique = watch.owner
            if unique is None:
                raise CandidateClientError("Unavailable")
            tree = await bus.introspect(unique, CANDIDATE_OBJECT_PATH)
            calls = bus.get_proxy_object(unique, CANDIDATE_OBJECT_PATH, tree).get_interface(
                CANDIDATE_INTERFACE
            )
            await watch.verify_owner(unique)
            client = CandidateClient(_WatchedCalls(calls, watch, unique))
            return WatchedCandidateConnection(client, lambda: self._release(owner))
        except (Exception, asyncio.CancelledError) as error:
            cancellation = error if isinstance(error, asyncio.CancelledError) else None
            while True:
                try:
                    await self._release(owner)
                    break
                except asyncio.CancelledError as cancelled:
                    cancellation = cancellation or cancelled
                except Exception:
                    break  # Retain self._owner and its exact failed close task.
            if cancellation is not None:
                raise cancellation from None
            raise CandidateClientError("Unavailable") from None

    async def _release(self, owner: CandidateWatchOwner) -> None:
        await owner.close()
        if self._owner is owner:
            self._owner = None

    async def close(self) -> None:
        """Embedding owner joins presenter acquisition before final connector close."""
        if self._opening:
            raise CandidateClientError("Busy")
        if self._owner is not None:
            await self._release(self._owner)
