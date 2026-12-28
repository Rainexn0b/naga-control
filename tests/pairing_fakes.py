"""Synthetic pairing port; no bus, source process, filesystem or input access."""

import asyncio
from dataclasses import replace

from naga_control.domain.dock_pairing import PairingAction, PairingState


class PairingFake:
    def __init__(self) -> None:
        self.state = PairingState(17, 0, "uninitialized")
        self.candidates: tuple[int, ...] = (0xE8,)
        self.calls: list[tuple[str, bool]] = []
        self.block: str | None = None
        self.entered, self.release = asyncio.Event(), asyncio.Event()
        self.release.set()
        self.failure: Exception | None = None
        self.retired = False
        self.closes = 0

    async def connect(self) -> PairingState:
        self.calls.append(("connect", False))
        if self.block == "connect":
            self.entered.set()
            await self.release.wait()
        return self.state

    async def request(
        self,
        action: PairingAction,
        expected: PairingState,
        *,
        acknowledged: bool = False,
    ) -> PairingState:
        self.calls.append((action, acknowledged))
        if self.block == action:
            self.entered.set()
            await self.release.wait()
        if self.failure is not None:
            raise self.failure
        if action == "status":
            return self.state
        self.state = {
            "refresh": PairingState(17, expected.operation + 1, "idle"),
            "scan": PairingState(17, expected.operation + 1, "results", candidates=self.candidates),
            "pair": PairingState(
                17, expected.operation + 1, "verified", identity_generation=31, serial="NAGATEST"
            ),
            "reconcile": PairingState(17, expected.operation + 1, "idle"),
        }[action]
        return self.state

    def fence_pending(self) -> None:
        pass  # This fake has no dispatch queue.

    async def cancel(self, expected: PairingState, *, pending: bool) -> PairingState:
        self.calls.append(("cancel", pending))
        self.state = replace(expected.uncertain(), operation=expected.operation + int(pending))
        return self.state

    def retire(self) -> None:
        self.retired = True

    async def close(self) -> None:
        self.closes += 1
