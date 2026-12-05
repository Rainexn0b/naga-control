"""Owned signal-test subprocess only: fake device peers, optional private native bus."""

import asyncio
import json
import os
import signal
import sys
import threading
from collections.abc import Callable
from types import SimpleNamespace

import pytest
from candidate_gui_process_fakes import set_fake_session_uid
from candidate_lifecycle_fakes import FakeReaderLoop, FakeUsbMonitor
from candidate_process_fakes import NativeGui, ServiceHarness
from candidate_route_fakes import Factories
from candidate_runner_subprocess import model_status, safe_failure_class
from candidate_startup_fakes import Context
from PySide6.QtCore import QSocketNotifier, QTimer
from PySide6.QtWidgets import QApplication

from naga_control.application import candidate_native_usb as usb_module
from naga_control.application.candidate_process import CandidateServiceProcess
from naga_control.application.candidate_routes import CandidateApplication
from naga_control.application.candidate_signals import SignalClaim
from naga_control.gui import candidate_process as gui_module
from naga_control.gui import candidate_runner as gui_runner
from naga_control.gui.candidate_runtime import CandidateGuiRuntime
from naga_control.ipc import candidate_native_bus as bus_module
from naga_control.ipc.candidate_native_transport import NativeTransport
from naga_control.ipc.candidate_preflight import CandidateStartupError
from naga_control.service import candidate_runner as service_runner


def emit(stage: str, **values: object) -> None:
    print(json.dumps({"stage": stage, **values}), flush=True)


class GuiProbe(gui_runner.CandidateGuiRunner):
    def test_command(self, line: bytes) -> None:
        owner = self._owner
        window = None if owner is None else owner.window
        if line == b"connect":
            button = None if window is None else window.connect_button
            enabled = button is not None and button.isEnabled()
            emit(
                "connect-before-click",
                owner_present=owner is not None,
                window_present=window is not None,
                button_enabled=enabled,
            )
            clicked = False
            if button is not None:
                button.clicked.connect(lambda: emit("connect-dispatched"))
                button.click()  # Explicit test user intent only.
                clicked = True
            emit("connect-after-click", click_called=clicked)
        elif line == b"quit" and owner is not None and window is not None:
            assert self._app is not None
            self._app.quit()


class Control:
    def __init__(
        self, runner: service_runner.CandidateServiceRunner | gui_runner.CandidateGuiRunner
    ) -> None:
        self.runner = runner
        self.ready = self.closing = self.failed = self.connected = False
        self.release: Callable[[], None] = lambda: None
        self.is_ready: Callable[[], bool] = lambda: False
        self.is_closing: Callable[[], bool] = lambda: False
        self.is_connected: Callable[[], bool] = lambda: False
        self.loop: asyncio.AbstractEventLoop | None = None
        self.notifier: QSocketNotifier | None = None
        self.timer: QTimer | None = None
        self.errors: list[str] = []
        self.buffer = b""
        self.qt_returns: list[int] = []
        self.ghosts: list[asyncio.Task[None]] = []
        self.idle = False
        self.unsafe_closed: Callable[[], bool] = lambda: False
        self.connect_requested = False
        self.last_gui_state: tuple[bool, bool, str] | None = None

    def report_gui_state(self) -> None:
        if not self.connect_requested:
            return
        owner = getattr(self.runner, "_owner", None)
        model = None if owner is None else getattr(owner, "model", None)
        state = None if model is None else model.state
        snapshot = (
            False if state is None else bool(state.busy),
            False if state is None else bool(state.connected),
            "no-model" if state is None else model_status(state.message),
        )
        if snapshot != self.last_gui_state:
            self.last_gui_state = snapshot
            emit(
                "gui-model",
                busy=snapshot[0],
                connected=snapshot[1],
                status=snapshot[2],
            )

    def service_start(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.loop.set_exception_handler(lambda _loop, _item: self.errors.append("loop-error"))
        os.set_blocking(0, False)
        self.loop.add_reader(0, self.read)
        self.loop.call_later(0.01, self.tick)

    def gui_start(self) -> None:
        os.set_blocking(0, False)
        self.notifier = QSocketNotifier(0, QSocketNotifier.Type.Read)
        self.notifier.activated.connect(self.read)
        self.timer = QTimer(self.notifier)
        self.timer.timeout.connect(self.tick)
        self.timer.start(10)

    def tick(self) -> None:
        self.report_gui_state()
        if self.unsafe_closed():
            emit("unsafe-closed")
            return
        if not self.ready and self.is_ready():
            self.ready = True
            emit("ready", handlers_owned=self.handlers_owned())
        if not self.closing and self.is_closing():
            self.closing = True
            emit("closing", handlers_owned=self.handlers_owned())
        if not self.connected and self.is_connected():
            self.connected = True
            emit("connected")
        if self.runner.quarantined and not self.failed:
            self.failed = True
            emit("quarantine", handlers_owned=self.handlers_owned())
        if self.idle and self.ready:
            if self.timer is not None:
                self.timer.stop()
            return  # No test heartbeat may hide a broken product selector wake/Qt pulse.
        if self.loop is not None and not self.runner.closed:
            self.loop.call_later(0.01, self.tick)

    @staticmethod
    def handlers_owned() -> bool:
        return (
            signal.getsignal(signal.SIGINT) is not signal.default_int_handler
            and signal.getsignal(signal.SIGTERM) is not signal.SIG_DFL
        )

    def read(self, *_args: object) -> None:
        try:
            part = os.read(0, 4096)
        except BlockingIOError:
            return
        if not part:
            if self.loop is not None:
                self.loop.remove_reader(0)
            if self.notifier is not None:
                self.notifier.setEnabled(False)
            return
        self.buffer += part
        while b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)
            if line == b"release":
                self.release()
            elif line == b"connect":
                self.connect_requested = True
                emit("command-received", command="connect")
                if isinstance(self.runner, GuiProbe):
                    self.runner.test_command(line)
            elif line == b"inspect":
                emit(
                    "inspect",
                    quarantined=self.runner.quarantined,
                    handlers_owned=self.handlers_owned(),
                    closed=self.runner.closed,
                    qt_exec_returns=len(self.qt_returns),
                )
            elif line == b"loop-stop" and self.loop is not None:
                self.loop.stop()
            elif isinstance(self.runner, GuiProbe):
                self.runner.test_command(line)


def main() -> None:
    kind, scenario = sys.argv[1:]
    address = os.environ["DBUS_SESSION_BUS_ADDRESS"]
    patch = pytest.MonkeyPatch()
    native = scenario.startswith("native")
    transports: list[NativeTransport] = []
    before = {number: signal.getsignal(number) for number in (signal.SIGINT, signal.SIGTERM)}
    if scenario == "incumbent-int":
        signal.signal(signal.SIGINT, lambda _n, _f: None)
    elif scenario == "incumbent-term":
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    before = {number: signal.getsignal(number) for number in before}
    context, monitor, reader, factories = Context(), FakeUsbMonitor(), FakeReaderLoop(), Factories()

    def application() -> CandidateApplication:
        return CandidateApplication(factories.make_direct, factories.make_dock)

    def transport() -> NativeTransport:
        value = NativeTransport()
        transports.append(value)
        if scenario == "native-fail":
            original = value.close

            def fail(*, abort: bool = False) -> None:
                original(abort=abort)
                raise OSError("synthetic test-only physical close uncertainty")

            patch.setattr(value, "close", fail)
        return value

    if native:
        patch.setattr(bus_module, "NativeTransport", transport)

    runner: service_runner.CandidateServiceRunner | gui_runner.CandidateGuiRunner
    if kind == "service":
        runner = service_runner.CandidateServiceRunner(
            address=address, application_factory=application, candidate=True
        )
        control = Control(runner)
        control.idle = scenario == "idle"
        if native:

            def imported(_name: str) -> SimpleNamespace:
                return SimpleNamespace(Context=lambda: context)

            def monitored(_context: object) -> FakeUsbMonitor:
                return monitor

            patch.setattr(usb_module, "import_module", imported)
            patch.setattr(usb_module, "create_candidate_usb_monitor", monitored)

            def process(
                *,
                address: str,
                application_factory: Callable[[], CandidateApplication],
                dispatch_signal: Callable[[Callable[[], None]], None],
                claim_signal: SignalClaim,
                candidate: bool,
            ) -> CandidateServiceProcess:
                value = CandidateServiceProcess(
                    address=address,
                    application_factory=application_factory,
                    dispatch_signal=dispatch_signal,
                    claim_signal=claim_signal,
                    reader_loop=reader,
                    candidate=candidate,
                )
                control.service_start()

                control.is_ready = lambda: (
                    len(transports) == 2 and monitor.calls == ["filter", "start"]
                )
                return value

            patch.setattr(service_runner, "CandidateServiceProcess", process)
        else:
            h = ServiceHarness(patch)
            original = h.consumer.run
            if scenario in {"closing", "fail"}:
                h.consumer.block_close = True
            if scenario == "fail":
                h.native.error = OSError("synthetic test-owned native cleanup failure")
            control.release = h.consumer.close_release.set
            control.is_closing = h.consumer.close_entered.is_set

            async def run() -> None:
                control.service_start()
                control.is_ready = lambda: True
                if scenario == "startup":
                    control.release = h.consumer.close_release.set
                    await h.consumer.close_release.wait()
                if scenario == "ghost":

                    async def unjoined() -> None:
                        await asyncio.Event().wait()

                    control.ghosts.append(asyncio.create_task(unjoined()))
                await original()

            patch.setattr(h.consumer, "run", run)
    else:
        runner = GuiProbe(address=address, candidate=True)
        control = Control(runner)
        control.idle = scenario == "idle"
        original_exec = QApplication.exec

        def qt_exec(_app: QApplication) -> int:
            result = original_exec()
            control.qt_returns.append(result)
            return result

        patch.setattr(QApplication, "exec", qt_exec)
        factory = NativeGui()
        if not native:
            original_bus_connect = factory.connect

            async def observed_bus_connect(address: str) -> object:
                emit("fake-bus-connect", result="entry")
                try:
                    bus = await original_bus_connect(address)
                except BaseException as error:
                    emit(
                        "fake-bus-connect",
                        result="failure",
                        failure_class=safe_failure_class(error),
                    )
                    raise
                emit("fake-bus-connect", result="return")
                return bus

            patch.setattr(factory, "connect", observed_bus_connect)

            def gui_native(**_kwargs: object) -> NativeGui:
                return factory

            patch.setattr(gui_module, "CandidateNativeBuses", gui_native)
            factory.on_open = lambda bus: set_fake_session_uid(bus, os.getuid())
            factory.lifetime.block_close = scenario in {"closing", "fail", "quit"}
            if scenario == "fail":
                factory.lifetime.error = OSError("synthetic test-owned GUI cleanup failure")
            control.release = factory.lifetime.close_release.set
            control.is_closing = factory.lifetime.close_entered.is_set
            control.unsafe_closed = lambda: (
                runner.closed
                and factory.lifetime.thread is not None
                and factory.lifetime.thread.is_alive()
            )

        original_gui = gui_runner.CandidateGuiProcess

        class DelayedGui(original_gui):
            async def _initialize(self) -> CandidateGuiRuntime:
                control.ready = True
                emit("ready", handlers_owned=control.handlers_owned())
                await asyncio.sleep(0.2)  # Test-only late worker initialization; no resource I/O.
                return await super()._initialize()

        def gui_process(
            *,
            address: str,
            dispatch_signal: Callable[[Callable[[], None]], None],
            claim_signal: SignalClaim,
            candidate: bool,
        ) -> gui_module.CandidateGuiProcess:
            value = (DelayedGui if scenario == "startup" else original_gui)(
                address=address,
                dispatch_signal=dispatch_signal,
                claim_signal=claim_signal,
                candidate=candidate,
            )
            control.gui_start()
            control.is_ready = lambda: value.window is not None
            control.is_connected = lambda: value.model.state.connected
            return value

        patch.setattr(gui_runner, "CandidateGuiProcess", gui_process)
    code = 0
    if scenario == "runner-int":

        async def inside_runner() -> None:
            nonlocal code
            incumbent = signal.getsignal(signal.SIGINT)
            try:
                runner.run()
            except CandidateStartupError:
                code = 1
            assert signal.getsignal(signal.SIGINT) is incumbent

        asyncio.run(inside_runner())
    else:
        try:
            code = runner.run()
        except CandidateStartupError:
            code = 1
    emit(
        "done",
        code=code,
        closed=runner.closed,
        quarantined=runner.quarantined,
        handlers_restored=all(signal.getsignal(n) is handler for n, handler in before.items()),
        loop_errors=control.errors,
        inventory=len(context.enumerations),
        native_calls=factories.events,
        transports=len(transports),
        transports_closed=all(
            value.socket is not None and value.socket.fileno() == -1 for value in transports
        ),
        gui_threads=[t.name for t in threading.enumerate() if t.name == "naga-candidate-gui"],
        qt_exec_returns=len(control.qt_returns),
    )
    patch.undo()


if __name__ == "__main__":
    main()
