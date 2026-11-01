"""Process-lifetime seams only; no OS handler, socket, USB or input access."""

import asyncio
import threading

import pytest
from candidate_gui_process_fakes import GuiFactory, Lifetime, Signals
from candidate_startup_fakes import ADDRESS

from naga_control.application import candidate_process as service_module
from naga_control.application.candidate_process import CandidateServiceProcess
from naga_control.application.candidate_routes import CandidateApplication
from naga_control.ipc.candidate_preflight import CandidateStartupError


class Consumer:
    def __init__(self, trace: list[str]) -> None:
        self.trace = trace
        self.entered, self.stopped = asyncio.Event(), asyncio.Event()
        self.close_entered, self.close_release = asyncio.Event(), asyncio.Event()
        self.run_error: CandidateStartupError | None = None
        self.close_error: Exception | None = None
        self.block_close = False

    async def run(self) -> None:
        self.trace.append("run")
        self.entered.set()
        if self.run_error is not None:
            raise self.run_error
        await self.stopped.wait()

    def request_stop(self) -> None:
        self.stopped.set()

    async def close(self) -> None:
        self.trace.append("consumer")
        self.close_entered.set()
        if self.block_close:
            await self.close_release.wait()
        if self.close_error is not None:
            raise self.close_error


class Native:
    def __init__(self, trace: list[str]) -> None:
        self.trace = trace
        self.error: Exception | None = None

    async def connect(self, _address: str) -> None:
        raise AssertionError("Stub consumer cannot connect")

    async def close(self) -> None:
        self.trace.append("native")
        if self.error is not None:
            raise self.error


class ServiceHarness:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.trace: list[str] = []
        self.consumer, self.native = Consumer(self.trace), Native(self.trace)
        self.signals = Signals()
        self.signals.on_claim = lambda _callback: self.trace.append("claim")

        def consumer(**_kwargs: object) -> Consumer:
            return self.consumer

        def native(**_kwargs: object) -> Native:
            return self.native

        def registrar(**_kwargs: object) -> Signals:
            return self.signals

        monkeypatch.setattr(service_module, "CandidateServiceStartup", consumer)
        monkeypatch.setattr(service_module, "CandidateNativeBuses", native)
        monkeypatch.setattr(service_module, "CandidateNativeSignals", registrar)
        self.owner = CandidateServiceProcess(
            address=ADDRESS,
            application_factory=self.forbidden_application,
            dispatch_signal=lambda _callback: None,
            candidate=True,
        )

    @staticmethod
    def forbidden_application() -> CandidateApplication:
        raise AssertionError("Stub process must not construct an application")


class NativeGui(GuiFactory):
    def __init__(self) -> None:
        super().__init__()
        self.lifetime = Lifetime()
        self.order: list[int] = []

    async def close(self) -> None:
        self.order.append(sum(bus.disconnects for bus in self.buses))
        self.lifetime.loop = asyncio.get_running_loop()
        self.lifetime.thread = threading.current_thread()
        await self.lifetime.close()
