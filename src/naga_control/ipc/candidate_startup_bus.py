"""Two explicit connected-bus acquisitions, retained through verified teardown."""

import asyncio
import re
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import Literal, Protocol

from dbus_next.constants import MessageType, NameFlag
from dbus_next.message import Message
from dbus_next.validators import is_bus_name_valid

from naga_control.ipc.candidate_preflight import (
    CandidateSession,
    CandidateStartupCleanupError,
    CandidateStartupError,
    candidate_process_preflight,
)
from naga_control.ipc.candidate_server import CandidateSessionBus
from naga_control.ipc.candidate_service import CandidateControlInterface
from naga_control.ipc.candidate_watch import CandidateWatchBus, MessageHandler
from naga_control.service.candidate_tasks import join_candidate_task

_DBUS = "org.freedesktop.DBus"
type Role = Literal["host", "watch"]


class ConnectedCandidateBus(CandidateSessionBus, CandidateWatchBus, Protocol):
    @property
    def unique_name(self) -> str | None: ...


class CandidateStartupBus:
    """Wrap a transferred connected bus; native disconnect waiter is never cancelled."""

    def __init__(self, raw: ConnectedCandidateBus) -> None:
        self.raw = raw
        self._disconnect_entered = False
        self._disconnect_error: CandidateStartupCleanupError | None = None
        self._close_task: asyncio.Task[None] | None = None
        self._disconnected = asyncio.create_task(self._wait())

    async def _wait(self) -> None:
        # Exceptional completion also confirms transport closure.
        with suppress(Exception):
            await self.raw.wait_for_disconnect()

    async def wait_for_disconnect(self) -> None:
        await join_candidate_task(self._disconnected)

    def disconnect(self) -> None:
        if not self._disconnect_entered:
            self._disconnect_entered = True
            try:
                if not self._disconnected.done():
                    self.raw.disconnect()
            except Exception:
                self._disconnect_error = CandidateStartupCleanupError(
                    "Candidate connection cleanup failed; ownership retained."
                )
        if self._disconnect_error is not None:
            raise self._disconnect_error from None

    async def close(self) -> None:
        if self._close_task is None:
            self._close_task = asyncio.create_task(self._close())
            self._close_task.add_done_callback(_observe)
        await join_candidate_task(self._close_task)

    async def _close(self) -> None:
        self.disconnect()
        await self.wait_for_disconnect()

    async def call(self, message: Message) -> Message | None:
        self._require_connected()
        return await self.raw.call(message)

    async def request_name(self, name: str, flags: NameFlag) -> object:
        self._require_connected()
        return await self.raw.request_name(name, flags)

    async def release_name(self, name: str) -> object:
        self._require_connected()  # Host's best-effort flush must not write a known-dead bus.
        return await self.raw.release_name(name)

    def export(self, path: str, interface: CandidateControlInterface) -> None:
        self._require_connected()
        self.raw.export(path, interface)

    def add_message_handler(self, handler: MessageHandler) -> None:
        self._require_connected()
        self.raw.add_message_handler(handler)

    def remove_message_handler(self, handler: MessageHandler) -> None:
        self.raw.remove_message_handler(handler)

    def _require_connected(self) -> None:
        if self._disconnect_entered or self._disconnected.done():
            raise CandidateStartupError("Candidate connection is retired.")


def _observe[T](task: asyncio.Task[T]) -> None:
    if not task.cancelled():
        task.exception()


class CandidateStartupConnections:
    """Fixed host/watch slots, no bus address defaults or reconnect/retry.

    Factory owns any failed/interrupted acquisition until returning a fresh,
    dedicated connected bus. Retain this object AND the factory on uncertainty.
    A returned bus is owned before credential queries, including their failure.
    """

    def __init__(
        self,
        session: CandidateSession,
        *,
        connect: Callable[[str], Awaitable[ConnectedCandidateBus]],
        stop_event: asyncio.Event,
    ) -> None:
        self._session, self._connect, self._stopped = session, connect, stop_event
        self._tasks: dict[Role, asyncio.Task[CandidateStartupBus]] = {}
        self._owners: dict[Role, CandidateStartupBus] = {}
        self._retired: set[Role] = set()
        self._broker: str | None = None
        self._close_task: asyncio.Task[None] | None = None

    async def open(self, role: Role) -> CandidateStartupBus:
        if (
            role not in {"host", "watch"}
            or role in self._tasks
            or self._stopped.is_set()
            or self._close_task is not None
        ):
            raise CandidateStartupError("Candidate connection acquisition is retired.")
        task = asyncio.create_task(self._acquire(role))
        self._tasks[role] = task
        task.add_done_callback(_observe)
        try:
            return await join_candidate_task(task)
        except asyncio.CancelledError as error:
            self._retired.add(role)
            while not task.done():
                try:
                    await join_candidate_task(task)
                except asyncio.CancelledError:
                    continue
                except Exception:
                    break
            if task.done() and not task.cancelled():
                failure = task.exception()
                if isinstance(failure, CandidateStartupCleanupError):
                    raise failure from None
                if failure is None:
                    close = asyncio.create_task(task.result().close())
                    close.add_done_callback(_observe)
                    while True:
                        try:
                            await join_candidate_task(close)
                            break
                        except asyncio.CancelledError:
                            continue
            raise error from None

    async def _acquire(self, role: Role) -> CandidateStartupBus:
        owner: CandidateStartupBus | None = None
        try:
            if candidate_process_preflight(self._session.address) != self._session:
                raise CandidateStartupError("Candidate process session changed.")
            raw = await self._connect(self._session.address)
            if any(existing.raw is raw for existing in self._owners.values()):
                raise CandidateStartupError("Candidate requires dedicated connections.")
            owner = CandidateStartupBus(raw)
            self._owners[role] = owner
            unique = raw.unique_name
            if (
                type(unique) is not str
                or not unique.startswith(":")
                or not is_bus_name_valid(unique)
            ):
                raise CandidateStartupError("Candidate connection has no unique owner.")
            for name in (_DBUS, unique):
                value = await self._query(owner, "GetConnectionUnixUser", "s", [name])
                if type(value) is not int or value != self._session.uid:
                    raise CandidateStartupError("Candidate bus is not owned by this user.")
            broker = await self._query(owner, "GetId", "", [])
            if type(broker) is not str or not re.fullmatch(r"[0-9a-fA-F]{32}", broker):
                raise CandidateStartupError("Candidate broker identity is invalid.")
            if role == "host":
                self._broker = broker
            elif self._broker != broker or any(
                existing.raw.unique_name == unique
                for key, existing in self._owners.items()
                if key != role
            ):
                raise CandidateStartupError("Candidate broker connection changed.")
            if (
                self._stopped.is_set()
                or role in self._retired
                or candidate_process_preflight(self._session.address) != self._session
            ):
                raise CandidateStartupError("Candidate acquisition was retired.")
            return owner
        except Exception:
            if owner is not None:
                try:
                    await owner.close()
                except CandidateStartupCleanupError as error:
                    raise error from None  # Do not chain the raw acquisition error.
            raise CandidateStartupError("Candidate connection acquisition failed.") from None

    @staticmethod
    async def _query(
        bus: CandidateStartupBus, member: str, signature: str, body: list[object]
    ) -> object:
        reply = await asyncio.wait_for(
            bus.call(
                Message(
                    destination=_DBUS,
                    path="/org/freedesktop/DBus",
                    interface=_DBUS,
                    member=member,
                    signature=signature,
                    body=body,
                )
            ),
            timeout=3,
        )
        if (
            reply is None
            or reply.sender != _DBUS
            or reply.message_type != MessageType.METHOD_RETURN
            or reply.signature != ("u" if member == "GetConnectionUnixUser" else "s")
            or len(reply.body) != 1
        ):
            raise CandidateStartupError("Candidate bus credential response is invalid.")
        return reply.body[0]

    async def close(self) -> None:
        """Only after host cleanup succeeds; never release a quarantined singleton."""
        self._retired.update({"host", "watch"})
        if self._close_task is None:
            self._close_task = asyncio.create_task(self._close())
            self._close_task.add_done_callback(_observe)
        await join_candidate_task(self._close_task)

    async def _close(self) -> None:
        for task in self._tasks.values():
            with suppress(Exception, asyncio.CancelledError):
                await join_candidate_task(task)
        failed = False
        for role in ("watch", "host"):
            owner = self._owners.get(role)
            if owner is not None:
                try:
                    await owner.close()
                except Exception:
                    failed = True
        if failed:
            raise CandidateStartupCleanupError(
                "Candidate connection cleanup failed; ownership retained."
            ) from None

    async def close_watch(self) -> None:
        """Source cleanup includes failed acquisition, before the host drops its name."""
        owner = self._owners.get("watch")
        if owner is not None:
            await owner.close()
