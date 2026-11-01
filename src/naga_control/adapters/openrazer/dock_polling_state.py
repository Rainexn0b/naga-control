"""Parse the native generation-bound polling snapshot, never raw D-Bus variants."""

from collections.abc import Mapping
from typing import cast

from naga_control.adapters.openrazer.dock_identity import (
    DockRegistration,
    InvalidDockResponseError,
)
from naga_control.domain.dock_settings import DockPollingState, PollingObservation, valid_poll_rate

_FIELDS = {
    "schema_version",
    "serial",
    "generation",
    "setting",
    "requested",
    "revision",
    "observed",
    "observation_status",
    "pending",
    "requested_persisted",
}


def parse_polling_state(raw: object, binding: DockRegistration) -> DockPollingState:
    if not isinstance(raw, Mapping):
        raise InvalidDockResponseError("invalid candidate polling fields")
    value = cast(Mapping[str, object], raw)
    if set(value) != _FIELDS:
        raise InvalidDockResponseError("invalid candidate polling fields")
    if (
        type(value["schema_version"]) is not int
        or value["schema_version"] != 1
        or type(value["serial"]) is not str
        or value["serial"] != binding.serial
        or type(value["generation"]) is not int
        or value["generation"] != binding.generation
        or type(value["setting"]) is not str
        or value["setting"] != "mouse_poll_rate"
        or type(value["observation_status"]) is not str
        or type(value["pending"]) is not bool
        or type(value["requested_persisted"]) is not bool
    ):
        raise InvalidDockResponseError("candidate polling registration or types changed")
    try:
        return DockPollingState(
            requested=_rate(value["requested"]),
            revision=cast(int | None, value["revision"]),
            observed=_rate(value["observed"]),
            observation_status=cast(PollingObservation, value["observation_status"]),
            pending=value["pending"],
            requested_persisted=value["requested_persisted"],
        )
    except ValueError as error:
        raise InvalidDockResponseError("inconsistent candidate polling state") from error


def _rate(raw: object) -> int | None:
    if raw is None:
        return None
    if type(raw) is not tuple:
        raise InvalidDockResponseError("invalid native candidate polling vector")
    values = cast(tuple[object, ...], raw)
    if len(values) != 1 or not valid_poll_rate(values[0]):
        raise InvalidDockResponseError("invalid native candidate polling value")
    return cast(int, values[0])
