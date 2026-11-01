"""Source-only opener glue; a dedicated bus factory is always explicit."""

from collections.abc import Awaitable, Callable

from naga_control.gui.candidate_presenter import CandidateConnection
from naga_control.ipc.candidate_client_connection import (
    CandidateClientConnector,
    CandidateConnectionBus,
)


class CandidateGuiConnector:
    def __init__(self, *, bus_factory: Callable[[], Awaitable[CandidateConnectionBus]]) -> None:
        self._connector = CandidateClientConnector(bus_factory=bus_factory)

    async def open(self, invalidate: Callable[[], None]) -> CandidateConnection:
        connection = await self._connector.open(invalidate)
        return CandidateConnection(connection.client, connection.close)

    async def close(self) -> None:
        await self._connector.close()
