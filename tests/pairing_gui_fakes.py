"""Thread-safe gates around fake pairing; never constructs native factories."""

import asyncio
import threading
from collections.abc import Callable

from candidate_startup_fakes import ADDRESS
from pairing_fakes import PairingFake

from naga_control.application.pairing import PairingController, PairingModel
from naga_control.domain.dock_pairing import PairingAction, PairingState, PairingTarget
from naga_control.gui.pairing_embedding import PairingGuiEmbedding, PairingRuntime


class GuiPort(PairingFake):
    def __init__(self) -> None:
        super().__init__()
        self.hold: str | None = None
        self.gate = threading.Event()
        self.gate.set()
        self.inside = threading.Event()
        self.threads: list[int] = []

    async def request(
        self,
        action: PairingAction,
        expected: PairingState,
        *,
        acknowledged: bool = False,
    ) -> PairingState:
        self.threads.append(threading.get_ident())
        if self.hold == action:
            self.inside.set()
            while not self.gate.is_set():
                await asyncio.sleep(0.001)
        return await super().request(action, expected, acknowledged=acknowledged)


class Runtime:
    def __init__(self, model: PairingModel) -> None:
        self.port = GuiPort()
        self.controller = PairingController(model, self.port)
        self.cleanup = threading.Event()
        self.cleanup.set()
        self.cleaning = threading.Event()
        self.failure = False
        self.closes = 0

    async def close(self) -> None:
        self.closes += 1
        await self.controller.close()
        self.cleaning.set()
        while not self.cleanup.is_set():
            await asyncio.sleep(0.001)
        if self.failure:
            raise RuntimeError("PRIVATE cleanup failure")


def embedding(
    configure: Callable[[Runtime], None] = lambda runtime: None,
) -> tuple[PairingGuiEmbedding, list[Runtime]]:
    made: list[Runtime] = []

    async def initialize(model: PairingModel) -> PairingRuntime:
        runtime = Runtime(model)
        configure(runtime)
        made.append(runtime)
        return runtime

    return PairingGuiEmbedding(
        address=ADDRESS,
        target=PairingTarget(":1.7", "DOCKTEST"),
        candidate=True,
        pairing=True,
        initialize=initialize,
    ), made
