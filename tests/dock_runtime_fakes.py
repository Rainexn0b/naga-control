"""Controlled polling port around the actual adapter and synthetic native client."""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from threading import Event, get_ident

from dock_settings_fakes import Client, Factory

from naga_control.adapters.openrazer.dock_polling import DockPollingBackend
from naga_control.domain.dock_settings import DockPollingSnapshot
from naga_control.ports.dock_settings import SettingsTopology
from naga_control.service.dock_settings_runtime import DockSettingsRuntime

TIMEOUT = 3


class ControlledPort:
    def __init__(self) -> None:
        self.client = Client()
        self.factory = Factory(self.client)
        self.backend = DockPollingBackend(self.factory)
        self.calls: list[str] = []
        self.threads: list[int] = []
        self.invalidations = 0
        self.block_method: str | None = None
        self.entered = Event()
        self.release = Event()
        self.blocked = False
        self.close_entered = Event()
        self.close_release = Event()
        self.block_close = False
        self.errors: dict[str, Exception] = {}
        self.invalidate_error: Exception | None = None
        self.after_call: Callable[[str], None] = lambda _method: None

    @property
    def snapshot(self) -> DockPollingSnapshot:
        return self.backend.snapshot

    def _call(self, name: str, operation: Callable[[], DockPollingSnapshot]) -> DockPollingSnapshot:
        self.calls.append(name)
        self.threads.append(get_ident())
        if self.block_method == name and not self.blocked:
            self.blocked = True
            self.entered.set()
            assert self.release.wait(8)
        error = self.errors.pop(name, None)
        if error is not None:
            raise error
        result = operation()
        self.after_call(name)
        return result

    def rescan(self, topology: tuple[SettingsTopology, ...]) -> DockPollingSnapshot:
        return self._call("rescan", lambda: self.backend.rescan(topology))

    def read_polling(self) -> DockPollingSnapshot:
        return self._call("read", self.backend.read_polling)

    def get_polling_state(self) -> DockPollingSnapshot:
        return self._call("state", self.backend.get_polling_state)

    def write_polling(self, rate: int) -> DockPollingSnapshot:
        return self._call("write", lambda: self.backend.write_polling(rate))

    def restore_polling(self) -> DockPollingSnapshot:
        return self._call("restore", self.backend.restore_polling)

    def invalidate(self) -> None:
        self.invalidations += 1
        if self.invalidate_error is not None:
            raise self.invalidate_error
        self.backend.invalidate()

    def close(self) -> None:
        self.calls.append("close")
        self.threads.append(get_ident())
        self.close_entered.set()
        if self.block_close:
            assert self.close_release.wait(8)
        self.backend.close()
        error = self.errors.pop("close", None)
        if error is not None:
            raise error


async def bounded[T](call: Awaitable[T]) -> T:
    return await asyncio.wait_for(asyncio.shield(call), TIMEOUT)


async def entered(event: Event) -> None:
    assert await asyncio.wait_for(asyncio.to_thread(event.wait, TIMEOUT), TIMEOUT + 1)


async def finish(
    runtime: DockSettingsRuntime, port: ControlledPort, *tasks: asyncio.Task[object]
) -> None:
    port.release.set()
    port.close_release.set()
    await bounded(asyncio.gather(*tasks, return_exceptions=True))
    # Tests assert cleanup failures before this unconditional final join.
    with suppress(RuntimeError):
        await bounded(runtime.stop())
