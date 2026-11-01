"""Explicit private-bus construction handshake for the handover peer.

Order: install the owner watch, claim the consumer name, subscribe to
owner changes, then resolve and re-resolve the pinned server owner. Any
server or consumer lease change observed in the window fails closed.
Match rules die with the owned connection on cleanup.
"""

from __future__ import annotations

import asyncio
from typing import Protocol, cast

from dbus_next.constants import MessageType
from dbus_next.errors import DBusError
from dbus_next.message import Message
from dbus_next.validators import is_bus_name_valid

from naga_control.domain.transport_handover import (
    ERROR_PREFIX,
    INTERFACE,
    OBJECT_PATH,
    HandoverError,
    HandoverErrorKind,
)

_DAEMON_NAME = "org.freedesktop.DBus"
_DAEMON_PATH = "/org/freedesktop/DBus"
_INTROSPECTABLE = "org.freedesktop.DBus.Introspectable"
_OWNER_MATCH_RULE = (
    "sender='org.freedesktop.DBus',interface='org.freedesktop.DBus',"
    "path='/org/freedesktop/DBus',member='NameOwnerChanged'"
)

_KINDS: tuple[HandoverErrorKind, ...] = (
    "Unauthorized",
    "InvalidRequest",
    "Busy",
    "Stale",
    "Quarantined",
    "Unavailable",
)


class HandshakeBus(Protocol):
    """Owned private connection used only during construction."""

    @property
    def unique_name(self) -> str | None: ...

    async def call(self, message: Message) -> Message | None: ...


def map_dbus_error(error: DBusError) -> HandoverError:
    """Map a D-Bus error name to a fixed sanitized failure, never raw text."""
    raw_name = cast("object", getattr(error, "type", None))
    if type(raw_name) is str and raw_name.startswith(ERROR_PREFIX + "."):
        suffix = raw_name[len(ERROR_PREFIX) + 1 :]
        if suffix in _KINDS:
            return HandoverError(suffix)
    return HandoverError("Unavailable")


def error_from_reply(reply: Message | None) -> HandoverError:
    """Map an ERROR reply to a fixed failure without echoing its body."""
    if reply is not None and reply.message_type is MessageType.ERROR:
        raw_name = reply.error_name
        if type(raw_name) is str and raw_name.startswith(ERROR_PREFIX + "."):
            suffix = raw_name[len(ERROR_PREFIX) + 1 :]
            if suffix in _KINDS:
                return HandoverError(suffix)
    return HandoverError("Unavailable")


class ConstructionWatch:
    """Latch owner changes observed while the handshake is in flight.

    Bounded by design: two flags plus a generation counter, no per-event
    storage, so a signal flood cannot grow memory. Any server change, or
    any consumer lease change away from the claimed name, fails closed,
    even if the lease reads back as owned at the end of the window.
    """

    def __init__(self, server_name: str, consumer_name: str, me: str) -> None:
        self._server_name = server_name
        self._consumer_name = consumer_name
        self._me = me
        self.server_changed = False
        self.consumer_changed = False
        self.generation = 0

    def handler(self, message: Message) -> Message | bool | None:
        """Collect NameOwnerChanged signals; never raise from the loop."""
        try:
            if message.message_type is not MessageType.SIGNAL:
                return
            if message.sender != _DAEMON_NAME or message.path != _DAEMON_PATH:
                return
            if message.interface != _DAEMON_NAME or message.member != "NameOwnerChanged":
                return
            raw_body = cast("list[object]", message.body)
            if type(raw_body) is not list or len(raw_body) != 3:
                return
            name, _old, new = raw_body
            self.generation += 1
            if name == self._server_name:
                self.server_changed = True
            elif name == self._consumer_name and new != self._me:
                self.consumer_changed = True
        except Exception:
            return None
        return None


async def _daemon_call(bus: HandshakeBus, member: str, body: list[str]) -> Message:
    try:
        reply = await bus.call(
            Message(
                destination=_DAEMON_NAME,
                path=_DAEMON_PATH,
                interface=_DAEMON_NAME,
                member=member,
                signature="s",
                body=body,
            )
        )
    except HandoverError:
        raise
    except asyncio.CancelledError:
        raise
    except DBusError as error:
        raise map_dbus_error(error) from None
    except Exception:
        raise HandoverError("Unavailable") from None
    if reply is None:
        raise HandoverError("Unavailable") from None
    return reply


def _check_sender(reply: Message, expected: str) -> None:
    if reply.message_type is not MessageType.METHOD_RETURN:
        raise error_from_reply(reply) from None
    if reply.sender != expected:
        raise HandoverError("Stale") from None


async def resolve_name_owner(bus: HandshakeBus, name: str) -> str:
    """Resolve a bus name to its unique owner; fail closed on any drift."""
    reply = await _daemon_call(bus, "GetNameOwner", [name])
    _check_sender(reply, _DAEMON_NAME)
    if (
        reply.signature != "s"
        or type(reply.body) is not list
        or len(reply.body) != 1
        or type(reply.body[0]) is not str
        or not reply.body[0].startswith(":")
        or not is_bus_name_valid(reply.body[0])
    ):
        raise HandoverError("Unavailable") from None
    return reply.body[0]


async def verify_export(bus: HandshakeBus, owner: str) -> None:
    """Verify the pinned owner exports the handover interface."""
    try:
        reply = await bus.call(
            Message(
                destination=owner,
                path=OBJECT_PATH,
                interface=_INTROSPECTABLE,
                member="Introspect",
                signature="",
                body=[],
            )
        )
    except HandoverError:
        raise
    except asyncio.CancelledError:
        raise
    except DBusError as error:
        raise map_dbus_error(error) from None
    except Exception:
        raise HandoverError("Unavailable") from None
    if reply is None:
        raise HandoverError("Unavailable") from None
    _check_sender(reply, owner)
    if (
        reply.signature != "s"
        or type(reply.body) is not list
        or len(reply.body) != 1
        or type(reply.body[0]) is not str
        or INTERFACE not in reply.body[0]
    ):
        raise HandoverError("Unavailable") from None


async def subscribe_owner_changes(bus: HandshakeBus) -> None:
    """Subscribe to owner changes; subscription failure blocks construction."""
    reply = await _daemon_call(bus, "AddMatch", [_OWNER_MATCH_RULE])
    _check_sender(reply, _DAEMON_NAME)
