"""Candidate controller, bus and mandatory fence owners with no live defaults."""

import asyncio
import inspect
from collections.abc import Awaitable, Callable
from threading import Event, get_ident
from typing import Protocol, cast

from candidate_route_fakes import DockOwner, Factories
from dbus_next.constants import NameFlag, ReleaseNameReply, RequestNameReply
from dbus_next.service import ServiceInterface
from dock_settings_fakes import PARENT

from naga_control.application.candidate_control import CandidateControl
from naga_control.application.candidate_routes import CandidateApplication
from naga_control.application.route_lease import RouteLease
from naga_control.ipc.candidate_server import CandidateSessionHost
from naga_control.ipc.candidate_service import CandidateControlInterface
from naga_control.ipc.service import BUS_NAME
from naga_control.ports.dock_settings import SettingsTopology


class Exported(Protocol):
    name: str
    disabled: bool
    in_signature: str
    out_signature: str
    fn: Callable[..., object]


def methods(interface: CandidateControlInterface) -> dict[str, Exported]:
    get_methods = cast(Callable[[ServiceInterface], list[Exported]], ServiceInterface._get_methods)  # pyright: ignore[reportUnknownMemberType, reportPrivateUsage]
    return {item.name: item for item in get_methods(interface) if not item.disabled}


async def invoke(interface: CandidateControlInterface, name: str, *args: object) -> object:
    value = methods(interface)[name].fn(interface, *args)
    assert inspect.isawaitable(value)
    return await cast(Awaitable[object], value)


class Fences:
    def __init__(self, callback: Callable[[], None], trace: list[str]) -> None:
        self.callback = callback
        self.trace = trace
        self.started = asyncio.Event()
        self.start_release = asyncio.Event()
        self.stop_entered = asyncio.Event()
        self.stop_release = asyncio.Event()
        self.block_start = False
        self.block_stop = False
        self.start_error: Exception | None = None
        self.stop_error: Exception | None = None
        self.closed = False

    async def start(self) -> None:
        self.trace.append("fences:start")
        self.started.set()
        if self.block_start:
            await self.start_release.wait()
        if self.closed:
            raise RuntimeError("synthetic fences were stopped")
        if self.start_error is not None:
            raise self.start_error

    def emit(self) -> None:
        if not self.closed:
            self.callback()

    async def stop(self) -> None:
        self.closed = True
        self.trace.append("fences:stop")
        self.stop_entered.set()
        if self.block_stop:
            await self.stop_release.wait()
        if self.stop_error is not None:
            raise self.stop_error


class Registry:
    def __init__(self) -> None:
        self.owner: FakeBus | None = None


class FakeBus:
    def __init__(self, registry: Registry, trace: list[str]) -> None:
        self.registry = registry
        self.trace = trace
        self.interface: CandidateControlInterface | None = None
        self.path: str | None = None
        self.disconnected = False
        self.lost = asyncio.Event()
        self.claimed = asyncio.Event()
        self.claim_release = asyncio.Event()
        self.block_claim = False
        self.forced_reply: RequestNameReply | None = None
        self.release_entered = asyncio.Event()
        self.release_continue = asyncio.Event()
        self.block_release = False

    def export(self, path: str, interface: CandidateControlInterface) -> None:
        self.path, self.interface = path, interface
        self.trace.append("export")

    async def request_name(self, name: str, flags: NameFlag) -> object:
        assert name == BUS_NAME and flags == NameFlag.DO_NOT_QUEUE
        self.trace.append("claim")
        self.claimed.set()
        if self.block_claim:
            await self.claim_release.wait()
        if self.forced_reply is not None:
            return self.forced_reply
        if self.registry.owner is not None:
            return RequestNameReply.EXISTS
        self.registry.owner = self
        return RequestNameReply.PRIMARY_OWNER

    async def release_name(self, name: str) -> object:
        assert name == BUS_NAME
        self.release_entered.set()
        if self.block_release:
            await self.release_continue.wait()
        self.trace.append("release")
        if self.registry.owner is self:
            self.registry.owner = None
        return ReleaseNameReply.RELEASED

    async def wait_for_disconnect(self) -> None:
        await self.lost.wait()

    def disconnect(self) -> None:
        self.trace.append("disconnect")
        self.disconnected = True
        if self.registry.owner is self:
            self.registry.owner = None
        self.lost.set()


class Setup:
    def __init__(self, registry: Registry | None = None, *, rates: object = None) -> None:
        self.factories = Factories()

        def make_dock(lease: RouteLease) -> DockOwner:
            owner = self.factories.make_dock(lease)
            if rates is not None:
                owner.port.client.rates = rates
            return owner

        self.app = CandidateApplication(self.factories.make_direct, make_dock)
        self.topology: tuple[SettingsTopology, ...] = (PARENT,)
        self.discover_calls = 0
        self.discover_threads: list[int] = []
        self.block_discovery = False
        self.discovery_entered = Event()
        self.discovery_release = Event()
        self.discovery_error: Exception | None = None
        self.control = CandidateControl(self.app, self.discover)
        self.trace: list[str] = []
        self.bus = FakeBus(registry or Registry(), self.trace)
        self.fences = Fences(self.control.mark_topology_stale, self.trace)
        self.host = CandidateSessionHost(
            self.control, bus_factory=self.connect, fences_factory=self.make_fences
        )

    def discover(self) -> tuple[SettingsTopology, ...]:
        self.discover_calls += 1
        self.discover_threads.append(get_ident())
        self.discovery_entered.set()
        if self.block_discovery:
            assert self.discovery_release.wait(8)
        if self.discovery_error is not None:
            raise self.discovery_error
        return self.topology

    async def connect(self) -> FakeBus:
        self.trace.append("connect")
        return self.bus

    def make_fences(self, callback: Callable[[], None]) -> Fences:
        self.fences.callback = callback
        return self.fences

    def unblock(self) -> None:
        self.discovery_release.set()
        self.bus.claim_release.set()
        self.bus.release_continue.set()
        self.fences.start_release.set()
        self.fences.stop_release.set()
        self.factories.unblock_all()
