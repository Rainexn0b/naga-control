"""Actual offscreen launcher/signals with fake runtime; no bus or hardware acquisition."""

import os
import signal
import sys
import time

from candidate_startup_fakes import ADDRESS
from pairing_gui_fakes import Runtime
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from naga_control.application.pairing import PairingModel
from naga_control.domain.dock_pairing import PairingTarget
from naga_control.gui import pairing_runner as module
from naga_control.gui.pairing_embedding import PairingGuiEmbedding, PairingRuntime


def run() -> None:
    made: list[Runtime] = []

    async def initialize(model: PairingModel) -> PairingRuntime:
        value = Runtime(model)
        value.cleanup.clear()
        made.append(value)
        return value

    original = (signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGINT))

    class FakeEmbedding(PairingGuiEmbedding):
        def __init__(
            self,
            *,
            address: str,
            target: PairingTarget,
            candidate: bool = False,
            pairing: bool = False,
        ) -> None:
            super().__init__(
                address=address,
                target=target,
                candidate=candidate,
                pairing=pairing,
                initialize=initialize,
            )
            self.timer = QTimer(self)
            self.timer.timeout.connect(self.step)
            self.timer.start(10)
            self.stopping = False

        def step(self) -> None:
            if not made:
                return
            if not self.stopping:
                self.stopping = True
                os.kill(os.getpid(), signal.SIGTERM)
            elif made[0].cleaning.is_set():
                assert not self.closed and self.window.isVisible()
                assert signal.getsignal(signal.SIGTERM) != original[0]
                assert made[0].port.calls == []  # No Connect, no settings/service activation.
                os.kill(os.getpid(), signal.SIGTERM)  # Repeated stop is not a default force-exit.
                made[0].cleanup.set()
                self.timer.stop()

    module.PairingGuiEmbedding = FakeEmbedding
    runner = module.PairingGuiRunner(
        address=ADDRESS, target=PairingTarget(":1.7", "DOCKTEST"), candidate=True, pairing=True
    )
    assert runner.run() == 0
    assert runner.closed and runner.owner is not None and runner.owner.worker.joined()
    assert not runner.quarantined
    assert original == (signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGINT))
    assert made[0].closes == 1 and made[0].port.calls == []


def quarantine(scenario: str) -> None:
    app = QApplication([])

    async def initialize(model: PairingModel) -> PairingRuntime:
        if scenario == "gui-initialize":
            raise RuntimeError("PRIVATE partial initialization")
        runtime = Runtime(model)
        runtime.failure = True
        return runtime

    owner = PairingGuiEmbedding(
        address=ADDRESS,
        target=PairingTarget(":1.7", "DOCKTEST"),
        candidate=True,
        pairing=True,
        initialize=initialize,
    )
    owner.start().show()
    deadline = time.monotonic() + 3
    while owner.runtime is None and not owner.quarantined and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.001)
    owner.request_close()
    while not owner.quarantined and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.001)
    assert owner.quarantined and not owner.closed
    assert owner.window.isVisible() and not owner.window.isEnabled()
    assert owner.worker.running
    assert "PRIVATE" not in owner.window.message.text()
    if scenario == "gui-cleanup":
        assert owner.runtime is not None


if __name__ == "__main__":
    os.environ["DBUS_SESSION_BUS_ADDRESS"] = ADDRESS
    if len(sys.argv) == 1:
        run()
    else:
        quarantine(sys.argv[1])
