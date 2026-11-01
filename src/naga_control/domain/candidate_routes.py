"""Candidate application state; dock settings never imply input/mode readiness."""

from dataclasses import dataclass
from typing import Literal

from naga_control.domain.dock_settings import DockPollingSnapshot
from naga_control.domain.hardware import HardwareIssue, HardwareState, HardwareStatus

type CandidateRoute = Literal["direct", "dock_settings"]
type RouteResult = HardwareState | DockPollingSnapshot


@dataclass(frozen=True, slots=True)
class CandidateRouteSnapshot:
    status: HardwareStatus
    generation: int
    route: CandidateRoute | None = None
    direct: HardwareState | None = None
    dock: DockPollingSnapshot | None = None
    error: HardwareIssue | None = None

    def __post_init__(self) -> None:
        if type(self.generation) is not int or self.generation < 0:
            raise ValueError("invalid candidate application generation")
        if self.status not in {
            "absent",
            "available",
            "unavailable",
            "unsupported",
            "transport_conflict",
            "multiple_device_conflict",
        }:
            raise ValueError("invalid candidate application availability")
        if self.route not in {None, "direct", "dock_settings"}:
            raise ValueError("invalid candidate application route")
        if (self.direct is not None and self.route != "direct") or (
            self.dock is not None and self.route != "dock_settings"
        ):
            raise ValueError("candidate result belongs to another route")
        result = self.direct if self.direct is not None else self.dock
        if result is not None and self.status != result.status:
            raise ValueError("candidate route availability does not match its result")
        if self.status == "available" and (result is None or self.error is not None):
            raise ValueError("available candidate route needs a result")


class CandidateRouteError(RuntimeError):
    """A fixed public routing failure, without raw device exception details."""


class CandidateRouteRetiredError(CandidateRouteError):
    """The exact application lease is no longer authorized."""


class CandidateRouteBusyError(CandidateRouteError):
    """Only one route transition is admitted; there is no unbounded switch queue."""


class CandidateRouteCleanupError(CandidateRouteError):
    """Failed cleanup quarantines the owner and prevents route replacement."""
