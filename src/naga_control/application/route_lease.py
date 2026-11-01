"""One transient route permission, with direct hardware fenced around each call."""

from collections.abc import Callable
from threading import Lock

from naga_control.adapters.evdev.discovery import NagaConnection
from naga_control.domain.candidate_routes import CandidateRouteRetiredError
from naga_control.domain.dock_settings import DockParent
from naga_control.domain.hardware import (
    DeviceMode,
    HardwareScrollMode,
    HardwareState,
    SettingsFailure,
)
from naga_control.domain.profiles import Profile
from naga_control.ports.hardware import HardwareBackend, NagaTopology


class RouteLease:
    """Identity-owned permission, never revived or rebound after retirement."""

    def __init__(self, parent: NagaConnection | DockParent) -> None:
        self._parent = parent
        self._lock = Lock()
        self._retired = False

    @property
    def parent(self) -> NagaConnection | DockParent:
        return self._parent

    def retire(self) -> None:
        with self._lock:
            self._retired = True

    def check(self) -> None:
        with self._lock:
            if self._retired:
                raise CandidateRouteRetiredError("candidate route was retired") from None

    def direct_topology(self) -> tuple[NagaConnection, ...]:
        self.check()
        if not isinstance(self.parent, NagaConnection):
            raise CandidateRouteRetiredError("candidate route is not a direct connection")
        return (self.parent,)


class LeasedDirectBackend:
    """Candidate-only wrapper; normal mode verification and backend API are intact."""

    def __init__(self, backend: HardwareBackend, lease: RouteLease) -> None:
        self._backend = backend
        self._lease = lease

    def _invoke[T](self, operation: Callable[[], T]) -> T:
        self._lease.check()
        try:
            result = operation()
        except Exception:
            self._lease.check()
            raise
        self._lease.check()
        return result

    def rescan(self, connections: tuple[NagaTopology, ...]) -> HardwareState:
        self._lease.check()
        if len(connections) != 1 or next(iter(connections)) is not self._lease.parent:
            raise CandidateRouteRetiredError("candidate direct topology does not match its lease")
        return self._invoke(lambda: self._backend.rescan(connections))

    def refresh_state(self) -> HardwareState:
        return self._invoke(self._backend.refresh_state)

    def read_device_mode(self) -> DeviceMode:
        return self._invoke(self._backend.read_device_mode)

    def set_device_mode(self, mode: DeviceMode) -> DeviceMode:
        return self._invoke(lambda: self._backend.set_device_mode(mode))

    def move_dpi_stage(self, direction: int) -> HardwareState:
        return self._invoke(lambda: self._backend.move_dpi_stage(direction))

    def set_scroll_mode(self, mode: HardwareScrollMode) -> HardwareState:
        return self._invoke(lambda: self._backend.set_scroll_mode(mode))

    def move_scroll_mode(self, direction: int) -> HardwareState:
        return self._invoke(lambda: self._backend.move_scroll_mode(direction))

    def apply_profile_settings(
        self, profile: Profile
    ) -> tuple[HardwareState, tuple[SettingsFailure, ...]]:
        return self._invoke(lambda: self._backend.apply_profile_settings(profile))

    def invalidate(self) -> None:
        self._backend.invalidate()

    def close(self) -> None:
        self._lease.retire()
        self._backend.close()  # Existing direct close is query-free; cleanup must not require a live lease.
