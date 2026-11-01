"""Strict identity-free Candidate1 views; wire data is never input authority."""

import json
from dataclasses import dataclass
from typing import cast, get_args

from naga_control.domain.candidate_routes import CandidateRoute
from naga_control.domain.dock_settings import (
    DockPollingSnapshot,
    DockPollingState,
    PollingObservation,
)
from naga_control.domain.hardware import (
    HardwareIssue,
    HardwareIssueCode,
    HardwareStatus,
    HardwareTransport,
)


class CandidateProtocolError(ValueError):
    """Malformed/private/unsupported wire data must not reach a widget or log."""


@dataclass(frozen=True, slots=True)
class CandidateDirectView:
    status: HardwareStatus
    generation: int
    transport: HardwareTransport | None
    error_code: HardwareIssueCode | None
    poll_rate: int | None
    # No mode or remapping acknowledgement exists in this wire contract.


@dataclass(frozen=True, slots=True)
class CandidateView:
    generation: int
    status: HardwareStatus
    route: CandidateRoute | None
    error_code: HardwareIssueCode | None
    direct: CandidateDirectView | None
    dock: DockPollingSnapshot | None


def _object(value: object, keys: set[str]) -> dict[str, object]:
    if type(value) is not dict or set(cast(dict[str, object], value)) != keys:
        raise ValueError
    return cast(dict[str, object], value)


def _pairs(items: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(items)
    if len(result) != len(items):
        raise ValueError
    return result


def _uint(value: object, *, positive: bool = False) -> int:
    if type(value) is not int or not int(positive) <= value < 2**64:
        raise ValueError
    return value


def _status(value: object) -> HardwareStatus:
    if type(value) is not str or value not in get_args(HardwareStatus.__value__):
        raise ValueError
    return cast(HardwareStatus, value)


def _code(value: object) -> HardwareIssueCode | None:
    if value is None:
        return None
    if type(value) is not str or value not in get_args(HardwareIssueCode.__value__):
        raise ValueError
    return cast(HardwareIssueCode, value)


def _direct(value: object) -> CandidateDirectView:
    data = _object(
        value,
        {
            "status",
            "transport",
            "hardware_generation",
            "error_code",
            "poll_rate",
            "input_readiness",
        },
    )
    transport = data["transport"]
    if transport is not None and (
        type(transport) is not str or transport not in {"wired", "hyperspeed"}
    ):
        raise ValueError
    rate = data["poll_rate"]
    if rate is not None and (type(rate) is not int or rate not in {125, 500, 1000}):
        raise ValueError
    if data["input_readiness"] != "not_exposed":
        raise ValueError
    status, code = _status(data["status"]), _code(data["error_code"])
    if status == "available" and (transport is None or code is not None):
        raise ValueError
    return CandidateDirectView(
        status,
        _uint(data["hardware_generation"]),
        cast(HardwareTransport | None, transport),
        code,
        rate,
    )


def _polling(value: object) -> DockPollingState | None:
    if value is None:
        return None
    data = _object(
        value,
        {
            "requested",
            "revision",
            "observed",
            "observation_status",
            "pending",
            "requested_persisted",
        },
    )
    return DockPollingState(
        cast(int | None, data["requested"]),
        cast(int | None, data["revision"]),
        cast(int | None, data["observed"]),
        cast(PollingObservation, data["observation_status"]),
        cast(bool, data["pending"]),
        cast(bool, data["requested_persisted"]),
    )


def _dock(value: object) -> DockPollingSnapshot:
    data = _object(
        value,
        {
            "status",
            "runtime_generation",
            "registration_generation",
            "supported_poll_rates",
            "settings_available",
            "device_mode_control",
            "remapping_supported",
            "error_code",
            "polling",
        },
    )
    if data["device_mode_control"] is not False or data["remapping_supported"] is not False:
        raise ValueError
    rates = data["supported_poll_rates"]
    if type(rates) is not list:
        raise ValueError
    registration = data["registration_generation"]
    code = _code(data["error_code"])
    result = DockPollingSnapshot(
        _status(data["status"]),
        _uint(data["runtime_generation"]),
        None if registration is None else _uint(registration, positive=True),
        tuple(cast(list[int], rates)),
        _polling(data["polling"]),
        None if code is None else HardwareIssue(code, "Candidate settings are unavailable."),
    )
    if (
        type(data["settings_available"]) is not bool
        or data["settings_available"] != result.settings_available
    ):
        raise ValueError
    return result


def parse_candidate_snapshot(document: str) -> CandidateView:
    try:
        if (
            type(document) is not str
            or len(document) > 8192
            or len(document.encode("utf-8")) > 8192
        ):
            raise ValueError
        data = _object(
            json.loads(document, object_pairs_hook=_pairs),
            {
                "schema_version",
                "generation",
                "status",
                "route",
                "error_code",
                "direct",
                "dock",
            },
        )
        if type(data["schema_version"]) is not int or data["schema_version"] != 1:
            raise ValueError
        route = data["route"]
        if route is not None and (
            type(route) is not str or route not in {"direct", "dock_settings"}
        ):
            raise ValueError
        direct = None if data["direct"] is None else _direct(data["direct"])
        dock = None if data["dock"] is None else _dock(data["dock"])
        status, code = _status(data["status"]), _code(data["error_code"])
        if (direct is not None and route != "direct") or (
            dock is not None and route != "dock_settings"
        ):
            raise ValueError
        child = direct if direct is not None else dock
        if child is not None and child.status != status:
            raise ValueError
        if status == "available" and (child is None or code is not None):
            raise ValueError
        return CandidateView(
            _uint(data["generation"]),
            status,
            cast(CandidateRoute | None, route),
            code,
            direct,
            dock,
        )
    except (ValueError, TypeError, KeyError, RecursionError):
        raise CandidateProtocolError("Invalid candidate service response.") from None
