"""Explicit synchronous candidate polling, for an owned off-event-path worker."""

from typing import Protocol

from naga_control.domain.dock_settings import DockParent, DockPollingSnapshot
from naga_control.ports.hardware import NagaTopology

type SettingsTopology = NagaTopology | DockParent


class DockSettingsUnavailableError(RuntimeError):
    """An explicit rescan is needed; operations never select a replacement."""


class StaleDockRegistrationError(DockSettingsUnavailableError):
    """A retired operation cannot publish into a replacement binding."""


class UnsupportedDockPollRateError(ValueError):
    """A requested rate cannot be clamped or sent to an unsupported route."""


class MissingDockIntentError(ValueError):
    """Explicit restore has no requested value; no default may be chosen."""


class DockPollingPort(Protocol):
    """No input, mode, pairing, discovery timer or automatic restore operations."""

    @property
    def snapshot(self) -> DockPollingSnapshot: ...

    def rescan(self, topology: tuple[SettingsTopology, ...]) -> DockPollingSnapshot: ...

    def read_polling(self) -> DockPollingSnapshot: ...

    def get_polling_state(self) -> DockPollingSnapshot: ...

    def write_polling(self, rate: int) -> DockPollingSnapshot: ...

    def restore_polling(self) -> DockPollingSnapshot: ...

    def invalidate(self) -> None:
        """I/O-free, thread-safe retirement, including while a native call blocks."""
        ...

    def close(self) -> None: ...
