"""Requested-only candidate TOML cannot migrate or widen legacy profile settings."""

from dataclasses import replace
from typing import cast

import pytest

from naga_control.config import dump_toml, parse_toml
from naga_control.config.candidate_polling import dump_candidate_polling, parse_candidate_polling
from naga_control.domain.candidate_polling import CandidatePollingConfiguration
from naga_control.domain.defaults import default_configuration
from naga_control.domain.errors import ConfigValidationError


@pytest.mark.parametrize("rate", [None, 125, 500, 1000, 2000, 4000, 8000])
def test_candidate_round_trip_contains_requested_intent_only(rate: int | None) -> None:
    value = CandidatePollingConfiguration(rate)
    document = dump_candidate_polling(value)
    assert parse_candidate_polling(document) == value
    assert "observed" not in document and "generation" not in document and "serial" not in document


@pytest.mark.parametrize("rate", [True, False, "8000", 8000.0, 0, -1, 3000, 65536])
def test_native_rate_types_are_not_coerced_or_clamped(rate: object) -> None:
    with pytest.raises(ConfigValidationError):
        CandidatePollingConfiguration(cast(int, rate))


@pytest.mark.parametrize(
    "document",
    [
        "",
        "schema_version=2\n[polling]",
        "schema_version=true\n[polling]",
        "schema_version=1",
        "schema_version=1\npolling=8000",
        "schema_version=1\n[polling]\nrequested=8000.0",
        "schema_version=1\n[polling]\nrequested=true",
        "schema_version=1\n[polling]\nrequested=3000",
        "schema_version=1\n[polling]\nrequested=8000\nrequested=1000",
        "schema_version=1\n[polling]\nobserved=8000",
        "schema_version=1\n[polling]\nserial='NAGATEST'",
        "schema_version=1\n[polling]\npath='/sys/devices/usb/test-dock'",
        "schema_version=1\n[polling]\nrevision=1",
        "schema_version=1\n[polling]\npending=false",
        "schema_version=1\n[polling]\nrequested_persisted=true",
        "schema_version=1\n[profiles.default]\npoll_rate=8000",
        "#" * 4097,
        "\ud800",
        "schema_version=1\n[polling]\nrequested='NAGATEST'",
    ],
)
def test_unknown_malformed_legacy_or_observed_documents_are_rejected_without_payload_echo(
    document: str,
) -> None:
    with pytest.raises(ConfigValidationError) as raised:
        parse_candidate_polling(document)
    assert "NAGATEST" not in str(raised.value) and "/sys/" not in str(raised.value)


@pytest.mark.parametrize("rate", [2000, 4000, 8000])
def test_legacy_profiles_and_toml_stay_unchanged_and_reject_high_rates(rate: int) -> None:
    configuration = default_configuration()
    assert parse_toml(dump_toml(configuration)) == configuration
    with pytest.raises(ConfigValidationError):
        replace(configuration.profile("default"), poll_rate=rate)


def test_document_bound_is_utf8_bytes_not_characters_and_accepts_exact_limit() -> None:
    prefix = "schema_version=1\n[polling]\n#"
    exact = prefix + "a" * (4096 - len(prefix))
    assert parse_candidate_polling(exact).requested is None
    for document in (exact + "a", prefix + "é" * 2048):
        with pytest.raises(ConfigValidationError):
            parse_candidate_polling(document)
