"""Candidate GUI tests cross actual exported methods, never host buses or devices."""

import asyncio
from collections.abc import Callable
from typing import cast

from candidate_ipc_fakes import Setup, invoke
from dock_runtime_fakes import bounded

from naga_control.gui.candidate_model import CandidateModel
from naga_control.gui.candidate_presenter import CandidateConnection, CandidatePresenter
from naga_control.ipc.candidate_client import CandidateClient
from naga_control.ipc.candidate_service import CandidateControlInterface


class LocalCalls:
    def __init__(self, interface: CandidateControlInterface) -> None:
        self.interface = interface
        self.calls: list[tuple[str, tuple[object, ...]]] = []
        self.block: str | None = None
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.error: Exception | None = None
        self.override: str | None = None

    async def _call(self, method: str, *args: object) -> str:
        self.calls.append((method, args))
        if self.block == method:
            self.entered.set()
            await self.release.wait()
        if self.error is not None:
            raise self.error
        if self.override is not None:
            return self.override
        return cast(str, await invoke(self.interface, method, *args))

    async def call_get_snapshot(self) -> str:
        return await self._call("GetSnapshot")

    async def call_get_polling_configuration(self) -> str:
        return await self._call("GetPollingConfiguration")

    async def call_select_route(self, generation: int, route: str) -> str:
        return await self._call("SelectRoute", generation, route)

    async def call_read_polling(self, generation: int) -> str:
        return await self._call("ReadPolling", generation)

    async def call_get_polling_state(self, generation: int) -> str:
        return await self._call("GetPollingState", generation)

    async def call_apply_polling_configuration(self, generation: int, document: str) -> str:
        return await self._call("ApplyPollingConfiguration", generation, document)

    async def call_restore_polling(self, generation: int) -> str:
        return await self._call("RestorePolling", generation)

    async def call_prepare_shutdown(self) -> None:
        await self._call("PrepareShutdown")

    async def call_exit(self) -> None:
        await self._call("Exit")


class GuiHarness:
    def __init__(self, *, rates: object = None) -> None:
        self.fake = Setup(rates=rates)
        self.calls = LocalCalls(self.fake.host.interface)
        self.client = CandidateClient(self.calls)
        self.model = CandidateModel()
        self.presenter = CandidatePresenter(self.model, open_client=self.open)
        self.open_count = 0
        self.close_count = 0
        self.block_open = False
        self.open_entered = asyncio.Event()
        self.open_release = asyncio.Event()
        self.block_close = False
        self.close_entered = asyncio.Event()
        self.close_release = asyncio.Event()
        self.close_error: Exception | None = None
        self.invalidate: Callable[[], None] = lambda: None
        self.stopped = asyncio.Event()
        self.run: asyncio.Task[None] | None = None

    async def start(self) -> None:
        self.run = asyncio.create_task(self.fake.host.run(self.stopped))
        await bounded(self.fake.fences.started.wait())
        await bounded(invoke(self.fake.host.interface, "GetSnapshot"))

    async def open(self, invalidate: Callable[[], None]) -> CandidateConnection:
        self.open_count += 1
        self.invalidate = invalidate
        self.open_entered.set()
        if self.block_open:
            await self.open_release.wait()
        return CandidateConnection(self.client, self.close)

    async def close(self) -> None:
        self.close_count += 1
        self.close_entered.set()
        if self.block_close:
            await self.close_release.wait()
        if self.close_error is not None:
            raise self.close_error

    async def select(self) -> None:
        await self.presenter.connect()
        await self.presenter.request(self.model.state.token, "select", "dock_settings")

    async def finish(self) -> None:
        self.calls.release.set()
        self.open_release.set()
        self.close_release.set()
        self.fake.unblock()
        await bounded(self.presenter.close())
        self.stopped.set()
        if self.run is not None:
            await bounded(self.run)
        else:
            await bounded(self.fake.control.stop())
