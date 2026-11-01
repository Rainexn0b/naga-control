"""Native private-bus D-Bus client for the handover candidate v1 peer.

The factory requires an explicit bus address, installs the owner watch
and subscription before resolving anything, owns the consumer name with
``DO_NOT_QUEUE`` (never replacing an incumbent), pins the server unique
owner across resolve/introspect/re-resolve, and never follows owner
changes or re-acquires handles. Every reply is revalidated after its
await: closed/invalid state plus the bound sender. No ``org.razer`` or
device-manager use. Qt stays out.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from importlib import import_module
from typing import Protocol, cast

from dbus_next.constants import MessageType, NameFlag, RequestNameReply
from dbus_next.errors import DBusError
from dbus_next.message import Message

from naga_control.adapters.openrazer.transport_handover_close import (
    NativeCloseOutcome,
    join_construction_teardown,
    scrub_primary,
    teardown_native_bus,
)
from naga_control.adapters.openrazer.transport_handover_connection import (
    ConstructionWatch,
    error_from_reply,
    map_dbus_error,
    resolve_name_owner,
    subscribe_owner_changes,
    verify_export,
)
from naga_control.adapters.openrazer.transport_handover_wire import (
    dumps_begin_request,
    dumps_complete_request,
    dumps_ticket_request,
    loads_begin_reply,
    loads_outcome,
    loads_snapshot,
)
from naga_control.domain.transport_handover import (
    CONSUMER_NAME,
    INTERFACE,
    OBJECT_PATH,
    SCHEMA_VERSION,
    SERVER_NAME,
    BeginReply,
    BeginRequest,
    CompleteRequest,
    HandoverError,
    Outcome,
    OutcomeRequest,
    Snapshot,
)

MessageHandler = Callable[[Message], "Message | bool | None"]


class HandoverMessageBus(Protocol):
    """Owned private connection; connected in place before use."""

    @property
    def unique_name(self) -> str | None: ...

    async def connect(self) -> None: ...

    async def request_name(self, name: str, flags: NameFlag) -> RequestNameReply: ...

    async def release_name(self, name: str) -> object: ...

    async def call(self, message: Message) -> Message | None: ...

    def add_message_handler(self, handler: MessageHandler) -> None: ...

    def remove_message_handler(self, handler: MessageHandler) -> None: ...

    def disconnect(self) -> None: ...


def _default_bus(address: str) -> HandoverMessageBus:
    module = import_module("dbus_next.aio")
    factory = cast("Callable[..., HandoverMessageBus]", module.MessageBus)
    return factory(address)


class TransportHandoverClient:
    """Pinned-owner native peer; writes never re-acquire a handle."""

    def __init__(self, bus: HandoverMessageBus, owner: str) -> None:
        self._bus = bus
        self._owner = owner
        unique = bus.unique_name
        self._me = unique if type(unique) is str else ""
        self._invalid = False
        self._closed = False
        self._disconnected = False
        self._released = False
        self._close_task: asyncio.Task[None] | None = None
        self._close_error: HandoverError | None = None
        self._close_outcome: NativeCloseOutcome | None = None
        bus.add_message_handler(self._watch_owner)

    @property
    def server_owner(self) -> str:
        return self._owner

    @property
    def invalid(self) -> bool:
        return self._invalid or self._closed

    def _watch_owner(self, message: Message) -> None:
        try:
            if message.message_type is not MessageType.SIGNAL:
                return
            if message.sender != "org.freedesktop.DBus" or message.path != "/org/freedesktop/DBus":
                return
            if message.interface != "org.freedesktop.DBus" or message.member != "NameOwnerChanged":
                return
            raw_body = cast("list[object]", message.body)
            if type(raw_body) is not list or len(raw_body) != 3:
                return
            name, _old, new = raw_body
            if name == SERVER_NAME:
                if new != self._owner:
                    self._invalid = True
            elif name == CONSUMER_NAME and new != self._me:
                self._invalid = True
        except Exception:
            return

    async def _rpc(self, member: str, payload: str | None) -> str:
        if self._closed:
            raise HandoverError("Unavailable")
        if self._invalid:
            raise HandoverError("Stale")
        message = Message(
            destination=self._owner,
            path=OBJECT_PATH,
            interface=INTERFACE,
            member=member,
            signature="" if payload is None else "s",
            body=[] if payload is None else [payload],
        )
        try:
            reply = await self._bus.call(message)
        except HandoverError:
            raise
        except asyncio.CancelledError:
            raise
        except DBusError as error:
            raise map_dbus_error(error) from None
        except Exception:
            raise HandoverError("Unavailable") from None
        if self._closed:
            raise HandoverError("Unavailable")
        if self._invalid:
            raise HandoverError("Stale")
        if reply is None or reply.message_type is not MessageType.METHOD_RETURN:
            raise error_from_reply(reply) from None
        if reply.sender != self._owner:
            self._invalid = True
            raise HandoverError("Stale")
        if reply.signature != "s" or type(reply.body) is not list or len(reply.body) != 1:
            raise HandoverError("Unavailable")
        text = reply.body[0]
        if type(text) is not str:
            raise HandoverError("Unavailable")
        return text

    async def get_snapshot(self) -> Snapshot:
        return loads_snapshot(await self._rpc("GetSnapshot", None))

    async def begin(self, request: BeginRequest) -> BeginReply:
        return loads_begin_reply(await self._rpc("Begin", dumps_begin_request(request)))

    async def complete(self, request: CompleteRequest) -> Outcome:
        return loads_outcome(await self._rpc("Complete", dumps_complete_request(request)))

    async def get_outcome(self, request: OutcomeRequest) -> Outcome:
        return loads_outcome(await self._rpc("GetOutcome", dumps_ticket_request(request)))

    async def abort(self, request: OutcomeRequest) -> Outcome:
        return loads_outcome(await self._rpc("Abort", dumps_ticket_request(request)))

    async def close(self) -> None:
        """Join the owned truthful close barrier; waiters may cancel."""
        self._closed = True
        task = self._close_task
        if task is None:
            task = asyncio.create_task(self._close_owned())
            task.add_done_callback(_consume_close)
            self._close_task = task
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            raise
        error = self._close_error
        if error is not None:
            raise error

    async def _close_owned(self) -> None:
        """Non-throwing barrier; attempt all steps once, cache first failure."""
        try:
            outcome = await teardown_native_bus(
                self._bus, self._watch_owner, release=True, disconnect=True
            )
        except asyncio.CancelledError:
            outcome = NativeCloseOutcome(
                remove_attempted=True,
                release_attempted=True,
                disconnect_attempted=True,
                error=scrub_primary(HandoverError("Unavailable")),
            )
        except HandoverError as failure:
            outcome = NativeCloseOutcome(
                remove_attempted=True,
                release_attempted=True,
                disconnect_attempted=True,
                error=scrub_primary(failure),
            )
        except Exception:
            outcome = NativeCloseOutcome(
                remove_attempted=True,
                release_attempted=True,
                disconnect_attempted=True,
                error=scrub_primary(HandoverError("Unavailable")),
            )
        self._close_outcome = outcome
        self._released = outcome.release_ok
        self._disconnected = outcome.disconnect_ok
        self._close_error = outcome.error


def _consume_close(task: asyncio.Task[None]) -> None:
    if not task.cancelled():
        task.exception()


async def connect_transport_handover(
    bus_address: str,
    *,
    bus_factory: Callable[[str], HandoverMessageBus] | None = None,
) -> TransportHandoverClient:
    """Connect only the explicit bus; never read environment bus defaults."""
    if type(bus_address) is not str or not bus_address:
        raise HandoverError("InvalidRequest")
    factory = bus_factory if bus_factory is not None else _default_bus
    try:
        raw = factory(bus_address)
    except asyncio.CancelledError:
        raise
    except HandoverError:
        raise
    except Exception:
        raise HandoverError("Unavailable") from None
    watching = False
    claimed = False
    watch_handler: MessageHandler | None = None
    try:
        try:
            await raw.connect()
        except asyncio.CancelledError:
            raise
        except Exception:
            raise HandoverError("Unavailable") from None
        unique = raw.unique_name
        me = unique if type(unique) is str else ""
        watch = ConstructionWatch(SERVER_NAME, CONSUMER_NAME, me)
        watch_handler = watch.handler
        try:
            raw.add_message_handler(watch_handler)
        except asyncio.CancelledError:
            raise
        except Exception:
            raise HandoverError("Unavailable") from None
        watching = True
        reply = await raw.request_name(CONSUMER_NAME, NameFlag.DO_NOT_QUEUE)
        if reply is not RequestNameReply.PRIMARY_OWNER:
            raise HandoverError("Busy")
        claimed = True
        await subscribe_owner_changes(raw)
        owner = await resolve_name_owner(raw, SERVER_NAME)
        await verify_export(raw, owner)
        again = await resolve_name_owner(raw, SERVER_NAME)
        try:
            lease = await resolve_name_owner(raw, CONSUMER_NAME)
        except HandoverError:
            raise HandoverError("Stale") from None
        if again != owner or lease != me or me == "":
            raise HandoverError("Stale")
        if watch.server_changed or watch.consumer_changed:
            raise HandoverError("Stale")
        try:
            raw.remove_message_handler(watch_handler)
        except asyncio.CancelledError:
            raise
        except Exception:
            raise HandoverError("Unavailable") from None
        watching = False
        try:
            return TransportHandoverClient(raw, owner)
        except asyncio.CancelledError:
            raise
        except HandoverError:
            raise
        except Exception:
            raise HandoverError("Unavailable") from None
    except asyncio.CancelledError as cancelled:
        await join_construction_teardown(
            raw, watch_handler if watching else None, release=claimed, disconnect=True
        )
        raise cancelled
    except HandoverError as primary:
        await join_construction_teardown(
            raw, watch_handler if watching else None, release=claimed, disconnect=True
        )
        raise scrub_primary(primary) from None
    except Exception:
        await join_construction_teardown(
            raw, watch_handler if watching else None, release=claimed, disconnect=True
        )
        raise HandoverError("Unavailable") from None


def outcome_request(ticket: str) -> OutcomeRequest:
    """Build the exact read-only ticket request for GetOutcome and Abort."""
    return OutcomeRequest(schema_version=SCHEMA_VERSION, ticket=ticket)
