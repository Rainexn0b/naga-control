"""Explicit candidate polling, separate from the mode/remapping hardware backend.

The owner supplies a complete physical topology and fences this binding on every
topology/bus-owner change. Native calls must run on an owned blocking worker.
No constructor, rescan, failure, invalidate or close writes/restores settings.
"""

from collections.abc import Callable
from dataclasses import replace
from threading import Lock

from naga_control.adapters.openrazer.client_factory import ManagerFactory, default_manager_factory
from naga_control.adapters.openrazer.dock_identity import (
    DockRegistration,
    InvalidDockResponseError,
    MissingDockCapabilityError,
    select_registration,
    verify_registration,
)
from naga_control.adapters.openrazer.dock_polling_state import parse_polling_state
from naga_control.domain.dock_settings import (
    DOCK_POLL_RATES,
    DockParent,
    DockPollingSnapshot,
    valid_poll_rate,
)
from naga_control.domain.hardware import HardwareIssue, HardwareIssueCode
from naga_control.ports.dock_settings import (
    DockSettingsUnavailableError as DockSettingsUnavailableError,
)
from naga_control.ports.dock_settings import MissingDockIntentError as MissingDockIntentError
from naga_control.ports.dock_settings import SettingsTopology
from naga_control.ports.dock_settings import (
    StaleDockRegistrationError as StaleDockRegistrationError,
)
from naga_control.ports.dock_settings import (
    UnsupportedDockPollRateError as UnsupportedDockPollRateError,
)


class DockPollingBackend:
    """Use one serialized blocking worker; invalidation/close may run off-worker.

    These query-free fences reject new admissions and late results, but cannot
    recall a native call already dispatched. Native owner/generation checks still
    protect physical operations. This is never a remapping backend.
    """

    def __init__(self, manager_factory: ManagerFactory | None = None) -> None:
        self._manager_factory = manager_factory or default_manager_factory
        self._lock = Lock()
        self._epoch = 0
        self._closed = False
        self._binding: DockRegistration | None = None
        self._snapshot = DockPollingSnapshot("absent", 0)

    @property
    def snapshot(self) -> DockPollingSnapshot:
        with self._lock:
            return self._snapshot

    def rescan(self, topology: tuple[SettingsTopology, ...]) -> DockPollingSnapshot:
        with self._lock:
            self._require_open()
            self._epoch += 1
            epoch = self._epoch
            self._binding = None
            self._snapshot = DockPollingSnapshot("absent", epoch)
            if not topology:
                return self._snapshot
            if len(topology) > 1:
                status = (
                    "multiple_device_conflict"
                    if all(isinstance(parent, DockParent) for parent in topology)
                    else "transport_conflict"
                )
                self._snapshot = DockPollingSnapshot(
                    status,
                    epoch,
                    error=HardwareIssue(status, "Multiple physical routes are ambiguous."),
                )
                return self._snapshot
            parent = next(iter(topology))
            if not isinstance(parent, DockParent):
                self._snapshot = DockPollingSnapshot(
                    "unsupported",
                    epoch,
                    error=HardwareIssue(
                        "matching_device_not_found", "A physical dock is required."
                    ),
                )
                return self._snapshot

        def check_current() -> None:
            with self._lock:
                self._assert_current(epoch, None)

        try:
            binding = select_registration(self._manager_factory(), parent, check_current)
        except StaleDockRegistrationError:
            raise
        except MissingDockCapabilityError:
            return self._failure(epoch, None, "unsupported_capability")
        except ValueError:
            return self._failure(epoch, None, "invalid_response")
        except Exception:
            return self._failure(epoch, None, "backend_unavailable")
        with self._lock:
            self._assert_current(epoch, None)
            self._binding = binding
            self._snapshot = DockPollingSnapshot(
                "available", epoch, binding.generation, binding.supported_rates
            )
            return self._snapshot

    def read_polling(self) -> DockPollingSnapshot:
        return self._invoke(lambda binding: binding.handle.read("mouse_poll_rate"))

    def get_polling_state(self) -> DockPollingSnapshot:
        # The retained generation-bound handle can query intent during unknown
        # readiness. Do not construct a new handle or perform a live RF read here.
        return self._invoke(lambda binding: binding.handle.state("mouse_poll_rate"), ready=False)

    def write_polling(self, rate: int) -> DockPollingSnapshot:
        if not valid_poll_rate(rate):
            raise ValueError("polling rate must be a supported unsigned candidate value")
        _, binding = self._capture()
        if rate not in binding.supported_rates:
            raise UnsupportedDockPollRateError("polling rate is not advertised for this route")
        return self._invoke(
            lambda current: current.handle.write("mouse_poll_rate", (rate,)),
            expected=binding,
            written=rate,
        )

    def restore_polling(self) -> DockPollingSnapshot:
        epoch, binding = self._capture()
        # Version-1 restore chooses the daemon's current intent, not a client-side
        # revision CAS. Restricted advertisements cannot safely validate a concurrent
        # change between state and restore; require the complete known candidate set.
        if binding.supported_rates != DOCK_POLL_RATES:
            raise UnsupportedDockPollRateError(
                "restore requires the full candidate polling contract"
            )

        def restore(current: DockRegistration) -> object:
            intent = parse_polling_state(current.handle.state("mouse_poll_rate"), current)
            with self._lock:
                self._assert_current(epoch, current)
            if intent.requested is None:
                raise MissingDockIntentError("no requested polling value exists")
            return current.handle.restore("mouse_poll_rate")

        return self._invoke(restore, expected=binding, restoring=True)

    def invalidate(self) -> None:
        with self._lock:
            if not self._closed:
                self._epoch += 1
                self._binding = None
                self._snapshot = DockPollingSnapshot(
                    "unavailable",
                    self._epoch,
                    error=HardwareIssue("device_unavailable", "Candidate topology changed."),
                )

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._closed = True
                self._epoch += 1
                self._binding = None
                self._snapshot = DockPollingSnapshot("absent", self._epoch)

    def _invoke(
        self,
        operation: Callable[[DockRegistration], object],
        *,
        ready: bool = True,
        expected: DockRegistration | None = None,
        written: int | None = None,
        restoring: bool = False,
    ) -> DockPollingSnapshot:
        epoch, binding = self._capture()
        if expected is not None and binding is not expected:
            raise StaleDockRegistrationError("candidate registration was retired")
        try:
            with self._lock:
                self._assert_current(epoch, binding)
            if ready:
                verify_registration(binding)
            with self._lock:
                self._assert_current(epoch, binding)
            polling = parse_polling_state(operation(binding), binding)
            if (written is not None or restoring) and (
                polling.pending
                or polling.observation_status != "confirmed"
                or (written is not None and polling.requested != written)
            ):
                raise InvalidDockResponseError("candidate write was not confirmed")
        except (MissingDockIntentError, StaleDockRegistrationError):
            raise
        except ValueError:
            return self._failure(epoch, binding, "invalid_response", retire=True)
        except Exception:
            return self._failure(epoch, binding, "device_unavailable")
        with self._lock:
            self._assert_current(epoch, binding)
            self._snapshot = (
                DockPollingSnapshot(
                    "available", epoch, binding.generation, binding.supported_rates, polling
                )
                if ready
                else replace(self._snapshot, polling=polling)
            )
            return self._snapshot

    def _capture(self) -> tuple[int, DockRegistration]:
        with self._lock:
            self._require_open()
            if self._binding is None:
                raise DockSettingsUnavailableError("explicit candidate rescan is required")
            return self._epoch, self._binding

    def _assert_current(self, epoch: int, binding: DockRegistration | None) -> None:
        if self._closed or self._epoch != epoch or self._binding is not binding:
            raise StaleDockRegistrationError("candidate registration was retired") from None

    def _require_open(self) -> None:
        if self._closed:
            raise DockSettingsUnavailableError("candidate settings backend is closed")

    def _failure(
        self,
        epoch: int,
        binding: DockRegistration | None,
        code: HardwareIssueCode,
        *,
        retire: bool = False,
    ) -> DockPollingSnapshot:
        with self._lock:
            self._assert_current(epoch, binding)
            unsupported = code in {"unsupported_capability", "invalid_response"}
            if retire:
                self._binding = None
            self._snapshot = DockPollingSnapshot(
                "unsupported" if unsupported else "unavailable",
                epoch,
                binding.generation if binding is not None and not retire else None,
                binding.supported_rates if binding is not None and not retire else (),
                error=HardwareIssue(
                    code,
                    "Candidate settings are incompatible."
                    if unsupported
                    else "Candidate settings are unavailable.",
                ),
            )
            return self._snapshot
