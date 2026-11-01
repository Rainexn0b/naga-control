"""Credential-checked GUI connections, explicit reconnect only, one retained slot."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Protocol

from dbus_next.message import Message

from naga_control.ipc.candidate_client import CandidateProxy
from naga_control.ipc.candidate_client_connection import CandidateConnectionBus
from naga_control.ipc.candidate_preflight import (
    CandidateSession,
    CandidateStartupError,
    candidate_process_preflight,
)
from naga_control.ipc.candidate_startup_bus import (
    CandidateStartupBus,
    CandidateStartupConnections,
    ConnectedCandidateBus,
)
from naga_control.ipc.candidate_watch import MessageHandler
from naga_control.service.candidate_tasks import join_candidate_task


class ConnectedCandidateGuiBus(ConnectedCandidateBus, CandidateConnectionBus, Protocol):
    """Fresh dedicated connected bus; factory owns failed pre-transfer acquisition."""


class _GuiBus:
    def __init__(self, owner: CandidateStartupBus, raw: ConnectedCandidateGuiBus) -> None:
        self._owner, self._raw = owner, raw
        self._closed = False
        self._lost = asyncio.create_task(owner.wait_for_disconnect())

    def _check(self) -> None:
        if self._closed or self._lost.done():
            raise CandidateStartupError("Candidate GUI transport is retired.")

    async def call(self, message: Message) -> Message | None:
        return await self._owner.call(message)

    async def introspect(self, name: str, path: str) -> object:
        self._check()
        return await self._raw.introspect(name, path)

    def get_proxy_object(self, name: str, path: str, introspection: object) -> CandidateProxy:
        self._check()
        return self._raw.get_proxy_object(name, path, introspection)

    def add_message_handler(self, handler: MessageHandler) -> None:
        self._owner.add_message_handler(handler)

    def remove_message_handler(self, handler: MessageHandler) -> None:
        self._owner.remove_message_handler(handler)

    def disconnect(self) -> None:
        self._closed = True
        self._owner.disconnect()

    async def wait_for_disconnect(self) -> None:
        await join_candidate_task(self._lost)


class CandidateGuiBuses:
    """Retain failed construction even when no client connection was returned."""

    def __init__(
        self,
        session: CandidateSession,
        *,
        connect: Callable[[str], Awaitable[ConnectedCandidateGuiBus]],
    ) -> None:
        self._session, self._connect = session, connect
        self._owner: CandidateStartupConnections | None = None
        self._raw: ConnectedCandidateGuiBus | None = None
        self._bus: _GuiBus | None = None
        self._opening = False
        self._closed = False
        self._failed = False

    async def open(self) -> CandidateConnectionBus:
        if self._opening or self._closed or self._failed:
            raise CandidateStartupError("Candidate GUI connection admission is retired.")
        self._opening = True
        try:
            if self._owner is not None:
                await self._owner.close()  # Previously explicit client disconnect must be clean.
                if self._bus is not None:
                    await self._bus.wait_for_disconnect()
                self._owner, self._raw = None, None
                self._bus = None
            if candidate_process_preflight(self._session.address) != self._session:
                raise CandidateStartupError("Candidate GUI process session changed.")
            self._owner = CandidateStartupConnections(
                self._session, connect=self._acquire, stop_event=asyncio.Event()
            )
            bound = await self._owner.open(
                "host"
            )  # Credential validation only; never claims a name.
            assert self._raw is not None
            self._bus = _GuiBus(bound, self._raw)
            return self._bus
        except asyncio.CancelledError:
            self._failed = True
            raise
        except Exception:
            self._failed = True
            raise CandidateStartupError("Candidate GUI connection acquisition failed.") from None
        finally:
            self._opening = False

    async def _acquire(self, address: str) -> ConnectedCandidateGuiBus:
        raw = await self._connect(address)
        self._raw = raw
        return raw

    async def close(self) -> None:
        self._closed = True
        if self._opening:
            raise CandidateStartupError("Candidate GUI acquisition is still active.")
        if self._owner is not None:
            await self._owner.close()
            if self._bus is not None:
                await self._bus.wait_for_disconnect()
