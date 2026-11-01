"""Passive candidate name/device watches: no activation, discovery or hardware I/O."""

import asyncio
from collections.abc import Callable
from contextlib import suppress
from typing import Literal, Protocol, cast

from dbus_next.constants import MessageType
from dbus_next.message import Message
from dbus_next.validators import is_bus_name_valid

from naga_control.domain.candidate_lifecycle import CandidateWatchError
from naga_control.service.candidate_tasks import join_candidate_task

type WatchedName = Literal["org.razer", "org.nagacontrol.Service1"]
type MessageHandler = Callable[[Message], bool | None]
_DBUS = "org.freedesktop.DBus"
_PATH = "/org/freedesktop/DBus"


class CandidateWatchBus(Protocol):
    async def call(self, message: Message) -> Message | None: ...
    def add_message_handler(self, handler: MessageHandler) -> None: ...
    def remove_message_handler(self, handler: MessageHandler) -> None: ...
    async def wait_for_disconnect(self) -> None: ...
    def disconnect(self) -> None: ...


def _unique(value: object) -> bool:
    return type(value) is str and value.startswith(":") and is_bus_name_valid(value)


class CandidateBusWatch:
    """One loop-confined borrowed-bus watch with owned subscription cleanup.

    Razer owner changes update bookkeeping and invalidate, never reacquire a
    client. Candidate service changes permanently retire this client's watch,
    including loss/reacquire on the very same unique connection. Bus completion
    (including exceptional completion) means the supplied bus is disconnected.
    """

    def __init__(
        self,
        bus: CandidateWatchBus,
        name: WatchedName,
        *,
        invalidate: Callable[[], None],
        lost: Callable[[], None],
        timeout: float = 3,
    ) -> None:
        if name not in {"org.razer", "org.nagacontrol.Service1"} or timeout <= 0:
            raise ValueError("Invalid candidate watch configuration.")
        self._bus, self._name = bus, name
        self._invalidate, self._lost = invalidate, lost
        self._timeout = timeout
        self._owner: str | None = None
        self._epoch = 0
        self._failed = False
        self._stopping = False
        self._ready = False
        self._transport_lost = False
        self._handler_entered = False
        self._handler: MessageHandler = self._handle
        self._rules: list[str] = []
        self._start_task: asyncio.Task[None] | None = None
        self._stop_task: asyncio.Task[None] | None = None
        self._disconnected: asyncio.Task[None] | None = None

    @property
    def owner(self) -> str | None:
        self.check()
        return self._owner

    def check(self, expected: str | None = None) -> None:
        if (
            not self._ready
            or self._stopping
            or self._failed
            or (expected is not None and expected != self._owner)
        ):
            raise CandidateWatchError("Candidate lifecycle binding is unavailable.") from None

    async def start(self) -> None:
        if self._stopping:
            raise CandidateWatchError("Candidate lifecycle watch is retired.")
        if self._start_task is None:
            self._start_task = asyncio.create_task(self._subscribe())
            self._start_task.add_done_callback(self._observe)
        try:
            await join_candidate_task(self._start_task)
            self._check_starting()
        except (Exception, asyncio.CancelledError) as error:
            self.retire()
            with suppress(Exception):
                await self.stop()
            if isinstance(error, asyncio.CancelledError):
                raise error from None
            raise CandidateWatchError("Candidate lifecycle startup failed.") from None

    async def _subscribe(self) -> None:
        self._handler_entered = True
        self._bus.add_message_handler(self._handler)
        self._disconnected = asyncio.create_task(self._watch_disconnect())
        owner_rule = (
            "type='signal',sender='org.freedesktop.DBus',path='/org/freedesktop/DBus',"
            "interface='org.freedesktop.DBus',member='NameOwnerChanged',arg0='" + self._name + "'"
        )
        rules = [owner_rule]
        if self._name == "org.razer":
            rules += [
                "type='signal',sender='org.razer',path='/org/razer',interface='razer.devices',member='"
                + member
                + "'"
                for member in ("device_added", "device_removed")
            ]
        for rule in rules:
            self._rules.append(rule)  # Remote installation may beat a cancelled/error reply.
            await self._rpc("AddMatch", rule)
            self._check_starting()
        epoch = self._epoch
        self._owner = await self._get_owner()
        self._check_starting()
        if epoch != self._epoch:
            raise CandidateWatchError("Candidate owner changed during startup.")
        if self._name != "org.razer" and self._owner is None:
            raise CandidateWatchError("Candidate service has no current owner.")
        self._ready = True

    def _check_starting(self) -> None:
        if self._stopping or self._failed:
            raise CandidateWatchError("Candidate lifecycle startup was retired.")

    async def verify_owner(self, expected: str) -> None:
        self.check(expected)
        epoch = self._epoch
        owner = await self._get_owner()
        self.check(expected)
        if owner != expected or epoch != self._epoch:
            self._failed = True
            self._notify(self._invalidate)
            raise CandidateWatchError("Candidate owner changed during startup.") from None

    async def _get_owner(self) -> str | None:
        reply = await self._rpc("GetNameOwner", self._name)
        if reply is None:
            return None
        if (
            reply.signature != "s"
            or len(reply.body) != 1
            or not _unique(cast(object, reply.body[0]))
        ):
            raise CandidateWatchError("Invalid candidate owner response.")
        return cast(str, reply.body[0])

    async def _rpc(self, member: str, value: str) -> Message | None:
        reply = await asyncio.wait_for(
            self._bus.call(
                Message(
                    destination=_DBUS,
                    path=_PATH,
                    interface=_DBUS,
                    member=member,
                    signature="s",
                    body=[value],
                )
            ),
            self._timeout,
        )
        if reply is None or reply.sender != _DBUS:
            raise CandidateWatchError("Invalid candidate lifecycle reply sender.") from None
        if reply.message_type == MessageType.ERROR and (
            (member == "GetNameOwner" and reply.error_name == _DBUS + ".Error.NameHasNoOwner")
            or (member == "RemoveMatch" and reply.error_name == _DBUS + ".Error.MatchRuleNotFound")
        ):
            return None
        if reply.message_type != MessageType.METHOD_RETURN:
            raise CandidateWatchError("Candidate lifecycle bus request failed.") from None
        if member != "GetNameOwner" and (reply.signature != "" or reply.body):
            raise CandidateWatchError("Invalid candidate subscription response.")
        return reply

    def _handle(self, message: Message) -> bool:
        if self._stopping or self._failed or message.message_type != MessageType.SIGNAL:
            return False
        if (
            message.sender == _DBUS
            and message.path == _PATH
            and message.interface == _DBUS
            and message.member == "NameOwnerChanged"
            and message.signature == "sss"
            and len(message.body) == 3
        ):
            name, old, new = cast(list[object], message.body)
            if (
                name == self._name
                and type(name) is str
                and all(type(item) is str and (item == "" or _unique(item)) for item in (old, new))
            ):
                self._epoch += 1
                self._owner = cast(str, new) or None
                if self._name != "org.razer":
                    self._failed = True
                self._notify(self._invalidate)
        elif (
            self._owner is not None
            and message.sender == self._owner
            and self._name == "org.razer"
            and message.path == "/org/razer"
            and message.interface == "razer.devices"
            and message.member in {"device_added", "device_removed"}
            and message.signature == ""
            and message.body == []
        ):
            self._notify(self._invalidate)
        return False

    def _notify(self, callback: Callable[[], None]) -> None:
        try:
            callback()
        except Exception:
            self._failed = True
            with suppress(Exception):
                self._lost()

    def _fault(self) -> None:
        if not self._stopping and not self._failed:
            self._failed = True
            self._notify(self._invalidate)
            self._notify(self._lost)

    async def _watch_disconnect(self) -> None:
        try:
            await self._bus.wait_for_disconnect()
        except asyncio.CancelledError:
            return
        except Exception:
            pass
        self._transport_lost = True
        if not self._stopping:
            self._fault()

    def retire(self) -> None:
        self._stopping = True  # Query-free callback and RPC fence before any cleanup await.

    async def stop(self) -> None:
        self.retire()
        if self._stop_task is None:
            self._stop_task = asyncio.create_task(self._cleanup())
            self._stop_task.add_done_callback(self._observe)
        await join_candidate_task(self._stop_task)

    async def _cleanup(self) -> None:
        if self._start_task is not None:
            with suppress(Exception, asyncio.CancelledError):
                await self._start_task
        failed = False
        if self._handler_entered:
            try:
                self._bus.remove_message_handler(self._handler)
            except Exception:
                failed = True
        for rule in reversed(self._rules):
            if not self._transport_lost:
                try:
                    await self._rpc("RemoveMatch", rule)
                except Exception:
                    failed = True
        if failed:
            raise CandidateWatchError("Candidate lifecycle cleanup failed.") from None

    async def join_disconnect(self) -> None:
        """Bus owner closes transport, then joins; never cancel its shared waiter."""
        if self._disconnected is not None:
            await join_candidate_task(self._disconnected)
        else:
            with suppress(Exception):
                await self._bus.wait_for_disconnect()

    @staticmethod
    def _observe(task: asyncio.Task[None]) -> None:
        if not task.cancelled():
            task.exception()
