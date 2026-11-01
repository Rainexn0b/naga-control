"""Explicit startup resources, no native context, session bus or device nodes."""

import asyncio
from collections.abc import Iterable
from threading import Event, get_ident
from typing import cast

import pytest
from candidate_ipc_fakes import FakeBus, Registry, invoke
from candidate_lifecycle_fakes import FakeReaderLoop, FakeUsbMonitor, FakeWatchBus
from candidate_route_fakes import Factories
from dbus_next.constants import MessageType, NameFlag
from dbus_next.message import Message
from dock_runtime_fakes import bounded
from test_dock_settings_discovery import dock
from test_evdev_discovery import FakeContext

from naga_control.adapters.evdev.discovery import UdevDevice
from naga_control.application.candidate_routes import CandidateApplication
from naga_control.application.candidate_startup import (
    CandidateServiceStartup,
    CandidateUsbResources,
)
from naga_control.ipc import candidate_preflight
from naga_control.ipc.candidate_service import CandidateControlInterface

ADDRESS = "unix:path=/synthetic/naga-candidate-session"
UID = 1000


@pytest.fixture
def candidate_process(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(candidate_preflight.os, "getresuid", lambda: (UID, UID, UID))
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", ADDRESS)
    for key in ("SUDO_UID", "SUDO_USER", "PKEXEC_UID"):
        monkeypatch.delenv(key, raising=False)


class StartupBus(FakeWatchBus):
    def __init__(self, registry: Registry, unique: str) -> None:
        super().__init__()
        self.unique_name: str | None = unique
        self.host = FakeBus(registry, self.trace)
        self.credential_uid: object = UID
        self.broker_uid: object = UID
        self.broker: object = "a" * 32
        self.identity_signature: str | None = None

    async def call(self, message: Message) -> Message:
        if message.member not in {"GetConnectionUnixUser", "GetId"}:
            return await super().call(message)
        member = message.member
        value = cast(str, message.body[0]) if message.body else ""
        self.calls.append((member, value))
        self.trace.append(member)
        self.on_call(member, value)
        if self.block == member:
            self.entered.set()
            await self.release.wait()
        if member in self.errors:
            raise self.errors[member]
        result = self.broker
        if member == "GetConnectionUnixUser":
            result = self.broker_uid if value == "org.freedesktop.DBus" else self.credential_uid
        return Message(
            message_type=MessageType.METHOD_RETURN,
            sender=self.reply_sender,
            reply_serial=1,
            signature=self.identity_signature or ("s" if member == "GetId" else "u"),
            body=[result],
        )

    async def request_name(self, name: str, flags: NameFlag) -> object:
        return await self.host.request_name(name, flags)

    async def release_name(self, name: str) -> object:
        return await self.host.release_name(name)

    def export(self, path: str, interface: CandidateControlInterface) -> None:
        self.host.export(path, interface)

    def disconnect(self) -> None:
        super().disconnect()
        self.host.disconnect()


class Context(FakeContext):
    def __init__(self) -> None:
        super().__init__((), (dock(),))
        self.enumerations: list[int] = []
        self.block = False
        self.entered, self.release = Event(), Event()

    def list_devices(self, **kwargs: str) -> Iterable[UdevDevice]:
        self.enumerations.append(get_ident())
        self.entered.set()
        if self.block:
            assert self.release.wait(8)
        return super().list_devices(**kwargs)


class Startup:
    def __init__(self, *, candidate: bool = True) -> None:
        self.registry = Registry()
        self.buses = [StartupBus(self.registry, ":1.40"), StartupBus(self.registry, ":1.41")]
        self.factories = Factories()
        self.context = Context()
        self.monitor, self.loop = FakeUsbMonitor(), FakeReaderLoop()
        self.application_calls = 0
        self.usb_calls = 0
        self.addresses: list[str] = []
        self.connect_entered = [asyncio.Event(), asyncio.Event()]
        self.connect_release = [asyncio.Event(), asyncio.Event()]
        self.block_connect: int | None = None
        self.usb_error: Exception | None = None
        self.application_error: Exception | None = None
        self.connect_error: Exception | None = None
        self.run: asyncio.Task[None] | None = None
        self.owner = CandidateServiceStartup(
            address=ADDRESS,
            connect=self.connect,
            usb_factory=self.usb,
            application_factory=self.application,
            candidate=candidate,
            reader_loop=self.loop,
        )

    def application(self) -> CandidateApplication:
        self.application_calls += 1
        if self.application_error is not None:
            raise self.application_error
        return CandidateApplication(self.factories.make_direct, self.factories.make_dock)

    def usb(self) -> CandidateUsbResources:
        assert self.registry.owner is self.buses[0].host
        self.usb_calls += 1
        if self.usb_error is not None:
            raise self.usb_error
        return CandidateUsbResources(self.context, self.monitor)

    async def connect(self, address: str) -> StartupBus:
        index = len(self.addresses)
        assert index < 2
        self.addresses.append(address)
        self.connect_entered[index].set()
        if self.block_connect == index:
            await self.connect_release[index].wait()
        if self.connect_error is not None:
            raise self.connect_error
        return self.buses[index]

    async def started(self) -> CandidateControlInterface:
        self.run = asyncio.create_task(self.owner.run())
        await bounded(self.connect_entered[1].wait())
        interface = self.buses[0].host.interface
        assert interface is not None
        await bounded(invoke(interface, "GetSnapshot"))
        return interface

    async def finish(self) -> None:
        self.owner.request_stop()
        for event in self.connect_release:
            event.set()
        for bus in self.buses:
            bus.release.set()
        self.context.release.set()
        self.factories.unblock_all()
        if self.run is not None:
            await bounded(asyncio.gather(self.run, return_exceptions=True))
        # Test-owned synthetic quarantine release, never a production recovery API.
        for bus in self.buses:
            bus.unblock()
            bus.host.disconnect()
        await asyncio.sleep(0)
