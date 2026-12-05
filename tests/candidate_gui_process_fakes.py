"""GUI process peers and signal leases; no native signal/session/device access."""

import asyncio
import signal
import threading
from collections.abc import Callable, Iterator
from typing import ClassVar

import pytest
from candidate_gui_fakes import LocalCalls
from candidate_ipc_fakes import Registry
from candidate_lifecycle_fakes import FakeClientBus
from candidate_startup_fakes import StartupBus

from naga_control.domain.candidate_routes import CandidateRouteSnapshot
from naga_control.ipc.candidate_client import CandidateProxy
from naga_control.ipc.candidate_snapshot import candidate_snapshot_document


class Signals:
    def __init__(self) -> None:
        self.callbacks: dict[signal.Signals, Callable[[], None]] = {}
        self.claims: list[signal.Signals] = []
        self.releases: list[signal.Signals] = []
        self.old: list[Callable[[], None]] = []
        self.fail_claim: signal.Signals | None = None
        self.fail_release: signal.Signals | None = None
        self.on_claim: Callable[[Callable[[], None]], None] = lambda _callback: None

    def claim(self, number: signal.Signals, callback: Callable[[], None]) -> Callable[[], None]:
        self.claims.append(number)
        if self.fail_claim == number:
            raise RuntimeError("NAGATEST /private signal acquisition")
        assert number not in self.callbacks
        self.callbacks[number] = callback
        self.old.append(callback)
        self.on_claim(callback)

        def release() -> None:
            self.releases.append(number)
            if self.fail_release == number:
                raise RuntimeError("NAGATEST /private signal release")
            if self.callbacks.get(number) is callback:
                del self.callbacks[number]  # Conditional token release, never remove a replacement.

        return release

    def emit(self, number: signal.Signals = signal.SIGTERM) -> None:
        self.callbacks[number]()


class GuiBus(StartupBus):
    def __init__(self, calls: LocalCalls, unique: str = ":1.60") -> None:
        super().__init__(Registry(), unique)
        self.client = FakeClientBus(calls)

    async def introspect(self, name: str, path: str) -> object:
        return await self.client.introspect(name, path)

    def get_proxy_object(self, name: str, path: str, introspection: object) -> CandidateProxy:
        return self.client.get_proxy_object(name, path, introspection)


def set_fake_session_uid(bus: GuiBus, uid: int) -> None:
    bus.credential_uid = uid
    bus.broker_uid = uid


class StaticCalls(LocalCalls):
    """Static fake service for real GUI worker tests; no service loop to adopt."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[object, ...]]] = []
        self.snapshot = CandidateRouteSnapshot("absent", 0)
        self.called = threading.Event()
        self.release_thread = threading.Event()
        self.block_snapshot = False
        self.threads: list[int] = []

    async def _call(self, method: str, *args: object) -> str:
        self.calls.append((method, args))
        self.threads.append(threading.get_ident())
        assert method == "GetSnapshot", "GUI startup/closure must not control the fake service"
        self.called.set()
        if self.block_snapshot:
            assert await asyncio.to_thread(self.release_thread.wait, 8)
        return candidate_snapshot_document(self.snapshot)


class GuiFactory:
    instances: ClassVar[list["GuiFactory"]] = []

    def __init__(self) -> None:
        self.instances.append(self)
        self.loop_errors: list[dict[str, object]] = []
        self.calls = StaticCalls()
        self.addresses: list[str] = []
        self.buses: list[GuiBus] = []
        self.on_open: Callable[[GuiBus], None] = lambda _bus: None
        self.loop: asyncio.AbstractEventLoop | None = None

    async def connect(self, address: str) -> GuiBus:
        self.loop = asyncio.get_running_loop()

        def caught(_loop: asyncio.AbstractEventLoop, context: dict[str, object]) -> None:
            self.loop_errors.append(context)

        self.loop.set_exception_handler(caught)
        self.addresses.append(address)
        bus = GuiBus(self.calls, f":1.{60 + len(self.buses)}")
        self.buses.append(bus)
        self.on_open(bus)
        return bus


class Lifetime:
    instances: ClassVar[list["Lifetime"]] = []

    def __init__(self) -> None:
        self.instances.append(self)
        self.loop_errors: list[dict[str, object]] = []
        self.loop: asyncio.AbstractEventLoop | None = None
        self.thread: threading.Thread | None = None
        self.close_entered = threading.Event()
        self.close_release = threading.Event()
        self.block_close = False
        self.error: Exception | None = None
        self.closes = 0

    async def initialize(self) -> "Lifetime":
        self.loop = asyncio.get_running_loop()

        def caught(_loop: asyncio.AbstractEventLoop, context: dict[str, object]) -> None:
            self.loop_errors.append(context)

        self.loop.set_exception_handler(caught)
        self.thread = threading.current_thread()
        return self

    async def close(self) -> None:
        self.closes += 1
        self.close_entered.set()
        if self.block_close:
            assert await asyncio.to_thread(self.close_release.wait, 8)
        if self.error is not None:
            raise self.error

    def dispose_fake_quarantine(self) -> None:
        """Only test-owned empty loop/thread; not a production force-release API."""
        loop, thread = self.loop, self.thread
        assert loop is not None and thread is not None
        if loop.is_closed():
            assert not thread.is_alive()
            return  # Unsafe counterfactual may already have closed this test-owned loop.
        assert loop.is_running()

        async def verify_empty() -> None:
            assert all(
                task is asyncio.current_task() or task.done() for task in asyncio.all_tasks()
            )

        asyncio.run_coroutine_threadsafe(verify_empty(), loop).result(timeout=3)
        loop.call_soon_threadsafe(loop.stop)
        thread.join(timeout=3)
        assert not thread.is_alive()
        loop.close()


@pytest.fixture(autouse=True)
def no_gui_process_loop_errors() -> Iterator[None]:
    gui_start, lifetime_start = len(GuiFactory.instances), len(Lifetime.instances)
    try:
        yield
        assert all(item.loop_errors == [] for item in GuiFactory.instances[gui_start:])
        assert all(item.loop_errors == [] for item in Lifetime.instances[lifetime_start:])
    finally:
        del GuiFactory.instances[gui_start:]
        del Lifetime.instances[lifetime_start:]
