"""Native acquisition peers; no real socket, OS signal registration or USB context."""

import asyncio
import signal
from collections.abc import Callable
from typing import ClassVar, cast

from candidate_gui_process_fakes import GuiBus, StaticCalls

from naga_control.application.candidate_native_signals import Handler
from naga_control.ipc.candidate_native_transport import NativeRawBus


class Raw(GuiBus):
    error: ClassVar[Exception | None] = None
    made: ClassVar[list["Raw"]] = []

    def __init__(self, *, bus_address: str) -> None:
        super().__init__(StaticCalls())
        self.address = bus_address
        self.finalizes = 0
        self._setup_socket()
        self.made.append(self)
        if self.error is not None:
            raise self.error

    def _setup_socket(self) -> None:
        raise AssertionError("Native adapter must replace blocking library socket setup")

    def _finalize(self, _error: object = None) -> None:
        self.finalizes += 1
        self.lost.set()

    async def connect(self) -> "Raw":
        return self


class Handle:
    def __init__(self) -> None:
        self.closes = 0
        self.error: Exception | None = None

    def close(self) -> None:
        self.closes += 1
        if self.error is not None:
            raise self.error


class Socket(Handle):
    def __init__(self) -> None:
        super().__init__()
        self.stream = Handle()
        self.trace: list[tuple[str, object]] = []
        self.fail: str | None = None

    def setblocking(self, blocking: bool) -> None:
        self.trace.append(("blocking", blocking))
        if self.fail == "blocking":
            raise RuntimeError("NAGATEST /private socket setup")

    def makefile(self, mode: str) -> Handle:
        self.trace.append(("makefile", mode))
        if self.fail == "makefile":
            raise RuntimeError("NAGATEST /private stream construction")
        return self.stream

    def fileno(self) -> int:
        return 501


class Transport:
    def __init__(self) -> None:
        self.raw = GuiBus(StaticCalls())
        self.entered, self.release = asyncio.Event(), asyncio.Event()
        self.block = False
        self.error: Exception | None = None
        self.close_error: Exception | None = None
        self.closes: list[bool] = []
        self.addresses: list[str] = []

    async def connect(self, address: str) -> NativeRawBus:
        self.addresses.append(address)
        self.entered.set()
        if self.block:
            await self.release.wait()
        if self.error is not None:
            raise self.error
        return cast(NativeRawBus, self.raw)

    def close(self, *, abort: bool = False) -> None:
        self.closes.append(abort)
        if self.close_error is not None:
            raise self.close_error
        if abort:
            self.raw.lost.set()

    async def wait_for_disconnect(self) -> None:
        await self.raw.wait_for_disconnect()


class Signals:
    def __init__(self) -> None:
        self.handlers: dict[signal.Signals, Handler] = {
            signal.SIGINT: signal.default_int_handler,
            signal.SIGTERM: signal.SIG_DFL,
        }
        self.writes: list[signal.Signals] = []
        self.gets: list[signal.Signals] = []
        self.fail_before = False
        self.fail_after = False
        self.queued: list[Callable[[], None]] = []

    def getsignal(self, number: signal.Signals) -> Handler:
        self.gets.append(number)
        return self.handlers[number]

    def set_signal(self, number: signal.Signals, handler: Handler) -> Handler:
        self.writes.append(number)
        if self.fail_before:
            self.fail_before = False
            raise RuntimeError("NAGATEST /private signal mutation")
        old = self.handlers[number]
        self.handlers[number] = handler
        if self.fail_after:
            self.fail_after = False
            raise RuntimeError("NAGATEST /private partial signal mutation")
        return old

    def emit(self, number: signal.Signals) -> None:
        handler = self.handlers[number]
        assert callable(handler)
        handler(number, None)

    def drain(self) -> None:
        while self.queued:
            self.queued.pop(0)()
