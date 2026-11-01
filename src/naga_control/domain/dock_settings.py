"""Settings-only candidate values; never input or firmware-mode authorization."""

import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Literal

from naga_control.domain.hardware import HardwareIssue, HardwareStatus

DOCK_POLL_RATES = (125, 500, 1000, 2000, 4000, 8000)
type PollingObservation = Literal["unknown", "observed", "confirmed", "unconfirmed"]


def valid_naga_serial(value: object) -> bool:
    return type(value) is str and re.fullmatch(r"[A-Z0-9]{1,22}", value, re.ASCII) is not None


def valid_poll_rate(value: object) -> bool:
    return type(value) is int and value in DOCK_POLL_RATES


@dataclass(frozen=True, slots=True)
class DockParent:
    """Transient physical USB identity, deliberately containing no input nodes."""

    usb_path: str = field(repr=False)
    serial: str = field(repr=False)

    def __post_init__(self) -> None:
        if (
            type(self.usb_path) is not str
            or not self.usb_path.startswith("/sys/devices/")
            or self.usb_path == "/sys/devices/virtual"
            or self.usb_path.startswith("/sys/devices/virtual/")
            or any(ord(char) < 33 or ord(char) > 126 for char in self.usb_path)
            or str(PurePosixPath(self.usb_path)) != self.usb_path
            or ".." in self.usb_path.split("/")
            or not valid_naga_serial(self.serial)
        ):
            raise ValueError("invalid physical dock identity")

    @property
    def transport(self) -> Literal["mouse_dock_pro"]:
        return "mouse_dock_pro"

    @property
    def vendor_id(self) -> str:
        return "1532"

    @property
    def product_id(self) -> str:
        return "00a4"

    @property
    def nodes(self) -> tuple[object, ...]:
        return ()


@dataclass(frozen=True, slots=True)
class DockPollingState:
    """Daemon intent and observation are independent, registration-scoped facts."""

    requested: int | None
    revision: int | None
    observed: int | None
    observation_status: PollingObservation
    pending: bool
    requested_persisted: bool

    def __post_init__(self) -> None:
        if any(
            value is not None and not valid_poll_rate(value)
            for value in (self.requested, self.observed)
        ):
            raise ValueError("invalid dock polling value")
        if type(self.pending) is not bool or type(self.requested_persisted) is not bool:
            raise ValueError("invalid dock polling flags")
        if type(self.observation_status) is not str or self.observation_status not in {
            "unknown",
            "observed",
            "confirmed",
            "unconfirmed",
        }:
            raise ValueError("invalid dock polling observation")
        if (self.observed is not None) != (self.observation_status in {"observed", "confirmed"}):
            raise ValueError("inconsistent dock polling observation")
        if self.requested is None:
            if self.revision is not None or self.pending or self.requested_persisted:
                raise ValueError("absent dock polling intent has state")
            if self.observation_status in {"confirmed", "unconfirmed"}:
                raise ValueError("dock polling confirmation needs intent")
        elif type(self.revision) is not int or not 1 <= self.revision < 2**64:
            raise ValueError("invalid dock polling revision")
        elif not self.pending and (
            self.observation_status != "confirmed" or self.observed != self.requested
        ):
            raise ValueError("unapplied dock polling intent cannot be confirmed")


@dataclass(frozen=True, slots=True)
class DockPollingSnapshot:
    """Candidate settings availability is not remapping or device-mode readiness."""

    status: HardwareStatus
    generation: int
    registration_generation: int | None = None
    supported_poll_rates: tuple[int, ...] = ()
    polling: DockPollingState | None = None
    error: HardwareIssue | None = None

    def __post_init__(self) -> None:
        if type(self.generation) is not int or self.generation < 0:
            raise ValueError("invalid candidate generation")
        if self.status not in {
            "absent",
            "available",
            "unavailable",
            "unsupported",
            "transport_conflict",
            "multiple_device_conflict",
        }:
            raise ValueError("invalid candidate availability")
        if self.registration_generation is not None and (
            type(self.registration_generation) is not int
            or not 1 <= self.registration_generation < 2**64
        ):
            raise ValueError("invalid candidate registration generation")
        if (
            type(self.supported_poll_rates) is not tuple
            or any(not valid_poll_rate(rate) for rate in self.supported_poll_rates)
            or tuple(sorted(set(self.supported_poll_rates))) != self.supported_poll_rates
        ):
            raise ValueError("invalid candidate polling choices")
        if self.status == "available" and (
            self.registration_generation is None
            or not self.supported_poll_rates
            or self.error is not None
        ):
            raise ValueError("available candidate needs a verified registration")
        if self.status == "absent" and (
            self.registration_generation is not None
            or self.polling is not None
            or self.supported_poll_rates
            or self.error is not None
        ):
            raise ValueError("absent candidate cannot retain state")

    @property
    def settings_available(self) -> bool:
        return self.status == "available"

    @property
    def device_mode_control(self) -> Literal[False]:
        return False

    @property
    def remapping_supported(self) -> Literal[False]:
        return False
