"""Passive lifecycle ports: synthetic messages/monitors only, no host context."""

import asyncio
from collections.abc import AsyncIterator, Callable
from typing import cast

import pytest
from candidate_gui_fakes import LocalCalls
from dbus_next.constants import MessageType
from dbus_next.message import Message

from naga_control.ipc.candidate_watch import MessageHandler

DBUS = "org.freedesktop.DBus"


@pytest.fixture(autouse=True)
async def no_lifecycle_loop_errors() -> AsyncIterator[None]:
    loop = asyncio.get_running_loop()
    previous = loop.get_exception_handler()
    errors: list[dict[str, object]] = []

    def caught(_loop: asyncio.AbstractEventLoop, context: dict[str, object]) -> None:
        errors.append(context)

    loop.set_exception_handler(caught)
    try:
        yield
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert errors == [], "Lifecycle tasks must not leave shielded/unobserved callback failures"
    finally:
        loop.set_exception_handler(previous)


def owner_change(
    name: object = "org.razer", old: object = ":1.7", new: object = ":1.8", **changes: object
) -> Message:
    values: dict[str, object] = {
        "message_type": MessageType.SIGNAL,
        "sender": DBUS,
        "path": "/org/freedesktop/DBus",
        "interface": DBUS,
        "member": "NameOwnerChanged",
        "signature": "sss",
        "body": [name, old, new],
    }
    values.update(changes)
    return Message(**values)  # pyright: ignore[reportArgumentType]


def device_signal(sender: str = ":1.7", member: str = "device_added", **changes: object) -> Message:
    values: dict[str, object] = {
        "message_type": MessageType.SIGNAL,
        "sender": sender,
        "path": "/org/razer",
        "interface": "razer.devices",
        "member": member,
        "signature": "",
        "body": [],
    }
    values.update(changes)
    return Message(**values)  # pyright: ignore[reportArgumentType]


class FakeWatchBus:
    def __init__(self) -> None:
        self.owners: dict[str, str | None] = {
            "org.razer": ":1.7",
            "org.nagacontrol.Service1": ":1.9",
        }
        self.calls: list[tuple[str, str]] = []
        self.trace: list[str] = []
        self.handlers: list[MessageHandler] = []
        self.old_handlers: list[MessageHandler] = []
        self.on_call: Callable[[str, str], None] = lambda _member, _value: None
        self.block: str | None = None
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.lost = asyncio.Event()
        self.errors: dict[str, Exception] = {}
        self.reply_error: str | None = None
        self.reply_sender = DBUS
        self.add_error: Exception | None = None
        self.remove_error: Exception | None = None
        self.disconnect_error: Exception | None = None
        self.disconnects = 0
        self.waiters = 0
        self.cancelled_waiters = 0

    async def call(self, message: Message) -> Message:
        assert message.destination == DBUS and message.interface == DBUS
        member = message.member
        assert member in {
            "GetNameOwner",
            "AddMatch",
            "RemoveMatch",
        }  # Never activate/scan a service.
        value = cast(str, message.body[0])
        self.calls.append((member, value))
        self.trace.append(member)
        self.on_call(member, value)
        if self.block == member:
            self.entered.set()
            await self.release.wait()
        if member in self.errors:
            raise self.errors[member]
        error = self.reply_error
        owner = self.owners.get(value)
        if member == "GetNameOwner" and owner is None:
            error = DBUS + ".Error.NameHasNoOwner"
        if error is not None:
            return Message(
                message_type=MessageType.ERROR,
                sender=self.reply_sender,
                reply_serial=1,
                error_name=error,
                signature="s",
                body=["NAGATEST /sys/private"],
            )
        return Message(
            message_type=MessageType.METHOD_RETURN,
            sender=self.reply_sender,
            reply_serial=1,
            signature="s" if member == "GetNameOwner" else "",
            body=[owner] if member == "GetNameOwner" else [],
        )

    def add_message_handler(self, handler: MessageHandler) -> None:
        self.trace.append("add_handler")
        self.handlers.append(handler)
        self.old_handlers.append(handler)
        if self.add_error is not None:
            raise self.add_error

    def remove_message_handler(self, handler: MessageHandler) -> None:
        self.trace.append("remove_handler")
        assert any(item is handler for item in self.handlers)
        if self.remove_error is not None:
            raise self.remove_error
        self.handlers.remove(handler)

    def emit(self, message: Message) -> None:
        for handler in tuple(self.handlers):
            assert handler(message) is False

    async def wait_for_disconnect(self) -> None:
        self.waiters += 1
        try:
            await self.lost.wait()
        except asyncio.CancelledError:
            self.cancelled_waiters += 1
            raise

    def disconnect(self) -> None:
        self.trace.append("disconnect")
        self.disconnects += 1
        if self.disconnect_error is not None:
            raise self.disconnect_error
        self.lost.set()

    def unblock(self) -> None:
        self.release.set()
        self.lost.set()  # Test-only release of a synthetic failed-cleanup quarantine.


class FakeClientBus(FakeWatchBus):
    def __init__(self, calls: LocalCalls) -> None:
        super().__init__()
        self.application = calls
        self.targets: list[tuple[str, str]] = []
        self.introspect_entered = asyncio.Event()
        self.introspect_release = asyncio.Event()
        self.block_introspect = False
        self.on_introspect: Callable[[], None] = lambda: None

    async def introspect(self, name: str, path: str) -> object:
        self.targets.append((name, path))
        self.introspect_entered.set()
        self.on_introspect()
        if self.block_introspect:
            await self.introspect_release.wait()
        return object()

    def get_proxy_object(self, name: str, path: str, introspection: object) -> "FakeClientBus":
        assert name == ":1.9" and path == "/org/nagacontrol/Candidate1"
        return self

    def get_interface(self, name: str) -> LocalCalls:
        assert name == "org.nagacontrol.Candidate1"
        return self.application


class FakeUsbMonitor:
    def __init__(self) -> None:
        self.fd = 73
        self.calls: list[str] = []
        self.events: list[object] = []
        self.polls = 0
        self.poll_error: Exception | None = None
        self.start_error: Exception | None = None

    def filter_by(self, subsystem: str) -> None:
        assert subsystem == "usb"
        self.calls.append("filter")

    def start(self) -> None:
        self.calls.append("start")
        if self.start_error is not None:
            raise self.start_error

    def fileno(self) -> int:
        return self.fd

    def poll(self, timeout: float = 0) -> object | None:
        assert timeout == 0
        self.polls += 1
        if self.poll_error is not None:
            raise self.poll_error
        return self.events.pop(0) if self.events else None


class FakeReaderLoop:
    def __init__(self) -> None:
        self.reader: Callable[[], None] | None = None
        self.added: list[int] = []
        self.removed: list[int] = []
        self.add_error: Exception | None = None
        self.remove_error: Exception | None = None

    def add_reader(self, fd: int, callback: Callable[[], None]) -> None:
        self.added.append(fd)
        self.reader = callback
        if self.add_error is not None:
            raise self.add_error

    def remove_reader(self, fd: int) -> bool:
        self.removed.append(fd)
        if self.remove_error is not None:
            raise self.remove_error
        return True

    def emit(self) -> None:
        assert self.reader is not None
        self.reader()
