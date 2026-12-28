"""Explicit asynchronous OpenRazer pairing, with independently admitted local cancel."""

from typing import Protocol

from naga_control.domain.dock_pairing import PairingAction, PairingState


class PairingPort(Protocol):
    async def connect(self) -> PairingState: ...

    async def request(
        self, action: PairingAction, expected: PairingState, *, acknowledged: bool = False
    ) -> PairingState: ...

    def fence_pending(self) -> None:
        """Immediately prevent queued dispatch without recalling entered requests."""
        ...

    async def cancel(self, expected: PairingState, *, pending: bool) -> PairingState: ...

    def retire(self) -> None:
        """I/O-free terminal fence; never cancel an entered native operation."""
        ...

    async def close(self) -> None: ...
