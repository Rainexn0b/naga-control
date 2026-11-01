"""Conservative USB-event fencing; no input inventory, evdev open or device query."""

import asyncio
from collections.abc import Callable
from contextlib import suppress
from importlib import import_module
from typing import Protocol, cast

from naga_control.adapters.evdev.discovery import UdevContext
from naga_control.adapters.evdev.monitor import AsyncioReaderLoop, UdevMonitor
from naga_control.domain.candidate_lifecycle import CandidateWatchError


class _MonitorFactory(Protocol):
    def from_netlink(self, context: UdevContext, source: str = "udev") -> UdevMonitor: ...


def create_candidate_usb_monitor(context: UdevContext) -> UdevMonitor:
    """Explicit borrowed pyudev monitor; caller owns context/monitor lifetime.

    Use public pyudev lifetime management, never close its fd behind libudev.
    No default context, input-node discovery or physical mouse query is added.
    """
    factory = cast(_MonitorFactory, import_module("pyudev").Monitor)
    return factory.from_netlink(context, source="udev")


class CandidateUsbFence:
    """Borrow a monitor; own its reader registration until joined stop.

    Every USB event conservatively invalidates. This is not device identity or
    permission to select/grab a node. Unrelated USB changes can require explicit
    route reselection; avoid remove-time sysfs heuristics or cached event paths.
    """

    def __init__(
        self,
        monitor: UdevMonitor,
        *,
        invalidate: Callable[[], None],
        lost: Callable[[], None],
        loop: AsyncioReaderLoop | None = None,
    ) -> None:
        self._monitor = monitor
        self._invalidate, self._lost = invalidate, lost
        self._loop = loop
        self._fd: int | None = None
        self._entered = False
        self._closed = False
        self._failed = False
        self._stop_error: CandidateWatchError | None = None

    async def start(self) -> None:
        if self._closed or self._entered:
            raise CandidateWatchError("Candidate USB fence cannot be restarted.")
        try:
            self._monitor.filter_by("usb")
            self._monitor.start()
            fd = self._monitor.fileno()
            if type(fd) is not int or fd < 0:
                raise ValueError
            self._fd = fd
            self._loop = self._loop or asyncio.get_running_loop()
            self._entered = True  # add_reader can fail after partial registration.
            self._loop.add_reader(fd, self._ready)
        except Exception:
            raise CandidateWatchError("Candidate USB fence startup failed.") from None

    def _ready(self) -> None:
        if self._closed or self._failed:
            return
        try:
            for _ in range(32):  # No unbounded drain or task per event.
                if self._monitor.poll(timeout=0) is None:
                    return
                self._invalidate()
        except Exception:
            self._failed = True
            with suppress(Exception):
                self._invalidate()
            with suppress(Exception):
                self._lost()

    def retire(self) -> None:
        self._closed = True

    async def stop(self) -> None:
        self.retire()
        if self._entered:
            self._entered = False
            assert self._loop is not None and self._fd is not None
            try:
                self._loop.remove_reader(self._fd)  # Stored fd, never a reused/current fileno.
            except Exception:
                self._stop_error = CandidateWatchError("Candidate USB fence cleanup failed.")
        if self._stop_error is not None:
            raise self._stop_error from None
