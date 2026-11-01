"""Strict Candidate1 wire views do not coerce values or accept private identity."""

import json
from copy import deepcopy
from typing import cast

import pytest

from naga_control.domain.dock_settings import DOCK_POLL_RATES
from naga_control.ipc.candidate_state import CandidateProtocolError, parse_candidate_snapshot

DOCK: dict[str, object] = {
    "status": "available",
    "runtime_generation": 5,
    "registration_generation": 42,
    "supported_poll_rates": list(DOCK_POLL_RATES),
    "settings_available": True,
    "device_mode_control": False,
    "remapping_supported": False,
    "error_code": None,
    "polling": {
        "requested": 8000,
        "revision": 9,
        "observed": 1000,
        "observation_status": "observed",
        "pending": True,
        "requested_persisted": True,
    },
}


def payload() -> dict[str, object]:
    return {
        "schema_version": 1,
        "generation": 3,
        "status": "available",
        "route": "dock_settings",
        "error_code": None,
        "direct": None,
        "dock": deepcopy(DOCK),
    }


def test_pending_requested_persisted_and_observed_are_never_conflated() -> None:
    view = parse_candidate_snapshot(json.dumps(payload()))
    assert view.generation == 3 and view.dock is not None
    assert view.dock.generation == 5 and view.dock.registration_generation == 42
    polling = view.dock.polling
    assert polling is not None and polling.pending and polling.requested_persisted
    assert polling.requested == 8000 and polling.observed == 1000


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("schema_version", True),
        ("schema_version", 2),
        ("generation", True),
        ("generation", "3"),
        ("generation", -1),
        ("generation", 2**64),
        ("status", "NAGATEST /sys/private"),
        ("route", "mouse_dock_pro"),
        ("route", []),
        ("route", "direct"),
        ("error_code", "NAGATEST /sys/private"),
        ("serial", "NAGATEST"),
        ("dock", None),
        ("direct", {}),
    ],
)
def test_invalid_or_private_outer_fields_fail_without_echo(key: str, value: object) -> None:
    data = payload()
    data[key] = value
    with pytest.raises(CandidateProtocolError) as raised:
        parse_candidate_snapshot(json.dumps(data))
    assert str(raised.value) == "Invalid candidate service response."


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("runtime_generation", False),
        ("registration_generation", 0),
        ("settings_available", 1),
        ("settings_available", False),
        ("device_mode_control", True),
        ("remapping_supported", True),
        ("supported_poll_rates", [125, True]),
        ("supported_poll_rates", [1000, 125]),
        ("supported_poll_rates", [1000, 1000]),
        ("supported_poll_rates", [3000]),
        ("supported_poll_rates", []),
        ("supported_poll_rates", "8000"),
        ("parent_serial", "DOCKTEST"),
        ("status", "absent"),
        ("error_code", "serial NAGATEST"),
    ],
)
def test_invalid_dock_fields_never_enable_writes(key: str, value: object) -> None:
    data = payload()
    dock = deepcopy(DOCK)
    dock[key] = value
    data["dock"] = dock
    with pytest.raises(CandidateProtocolError):
        parse_candidate_snapshot(json.dumps(data))


@pytest.mark.parametrize(
    "document",
    [
        "",
        "[]",
        "null",
        "NaN",
        "{" * 1000,
        "\ud800",
        "#" * 8193,
        '{"schema_version":1,"schema_version":1}',
        '{"serial":"NAGATEST /sys/private"}',
    ],
)
def test_malformed_bounded_or_duplicate_documents_are_fixed_errors(document: str) -> None:
    with pytest.raises(CandidateProtocolError) as raised:
        parse_candidate_snapshot(document)
    assert "NAGATEST" not in str(raised.value) and "/sys/" not in str(raised.value)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("requested", True),
        ("requested", "8000"),
        ("requested", 3000),
        ("requested", None),
        ("revision", 0),
        ("revision", True),
        ("revision", 2**64),
        ("observed", True),
        ("observed", 3000),
        ("observation_status", "acknowledged"),
        ("pending", False),
        ("pending", 1),
        ("requested_persisted", 1),
        ("serial", "NAGATEST"),
    ],
)
def test_polling_vectors_flags_and_confirmation_remain_strict(key: str, value: object) -> None:
    data = payload()
    dock = cast(dict[str, object], data["dock"])
    polling = cast(dict[str, object], dock["polling"])
    polling[key] = value
    with pytest.raises(CandidateProtocolError):
        parse_candidate_snapshot(json.dumps(data))


@pytest.mark.parametrize("field", ["generation", "pending"])
def test_duplicate_keys_are_rejected_even_if_every_other_field_is_valid(field: str) -> None:
    document = json.dumps(payload())
    token = '"generation": 3' if field == "generation" else '"pending": true'
    document = document.replace(token, token + "," + token)
    with pytest.raises(CandidateProtocolError):
        parse_candidate_snapshot(document)


def test_snapshot_accepts_exact_document_bound_but_never_more() -> None:
    document = json.dumps(payload())
    document += " " * (8192 - len(document))
    assert parse_candidate_snapshot(document).generation == 3
    with pytest.raises(CandidateProtocolError):
        parse_candidate_snapshot(document + " ")
