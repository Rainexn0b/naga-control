"""Adversarial raw variants and immutable domain values, not Python coercion."""

from dataclasses import replace
from typing import cast

import pytest
from dbus_next.signature import Variant
from pairing_bus_fakes import PARENT, capabilities, wire, xml

from naga_control.adapters.openrazer.pairing_wire import (
    pairing_capabilities,
    pairing_methods,
    pairing_state,
)
from naga_control.domain.dock_pairing import PairingError, PairingState, PairingTarget, PairingToken

TARGET = PairingTarget(":1.7", PARENT)


@pytest.mark.parametrize("key", list(wire(PairingState(17, 0, "idle"))))
def test_every_state_variant_signature_and_field_is_required(key: str) -> None:
    raw = wire(PairingState(17, 0, "idle"))
    del raw[key]
    with pytest.raises(PairingError):
        pairing_state(raw, TARGET)
    raw[key] = Variant("v", Variant("s", "wrong"))
    with pytest.raises(PairingError):
        pairing_state(raw, TARGET)


@pytest.mark.parametrize("key", list(capabilities()))
def test_all_safety_capabilities_must_match_exactly(key: str) -> None:
    raw = capabilities()
    del raw[key]
    with pytest.raises(PairingError):
        pairing_capabilities(raw)


@pytest.mark.parametrize(
    "key,value",
    [
        ("schema_version", Variant("u", 2)),
        ("candidate_pid", Variant("q", 0xAB)),
        ("requires_isolation", Variant("b", False)),
        ("initial_only", Variant("b", False)),
        ("cancel_is_local", Variant("b", False)),
        ("scan_interruption_ack", Variant("b", False)),
    ],
)
def test_changed_safety_contract_is_not_supported(key: str, value: Variant) -> None:
    raw = capabilities()
    raw[key] = value
    with pytest.raises(PairingError):
        pairing_capabilities(raw)


@pytest.mark.parametrize(
    "changes",
    [
        {"generation": 0},
        {"generation": True},
        {"operation": True},
        {"operation": 2**64 - 1},
        {"phase": "acknowledged"},
        {"busy": 1},
        {"phase": "scanning", "busy": False},
        {"candidates": (True,), "phase": "results"},
        {"candidates": (0,), "phase": "results"},
        {"candidates": (65535,), "phase": "results"},
        {"candidates": (0xE8,)},
        {"candidates": (0xE8,) * 7, "phase": "results"},
        {"candidates": [0xE8], "phase": "results"},
        {"serial": "NAGATEST"},
        {"identity_generation": 31},
        {"phase": "verified"},
        {"phase": "verified", "serial": "NAGATEST", "identity_generation": True},
        {"phase": "verified", "serial": "bad/path", "identity_generation": 31},
    ],
)
def test_invalid_domain_state_cannot_be_constructed(changes: dict[str, object]) -> None:
    with pytest.raises(PairingError):
        replace(PairingState(17, 0, "idle"), **changes)


@pytest.mark.parametrize(
    "owner,serial",
    [
        ("org.razer", PARENT),
        (":1.7\n", PARENT),
        (":1", PARENT),
        (":1.7", "../DOCK"),
        (":1.7", "dock"),
        (":1.7", "D" * 23),
    ],
)
def test_target_cannot_guess_well_known_owner_or_inject_path(owner: str, serial: str) -> None:
    with pytest.raises(ValueError):
        PairingTarget(owner, serial)


@pytest.mark.parametrize(
    "document",
    [
        "",
        "<node",
        "<!ENTITY private 'x'><node/>",
        "<node/>",
        xml().replace('type="tt"', 'type="t"').replace('name="scanNearby"', 'name="unknown"'),
        xml().replace('direction="in"', 'direction="unknown"'),
        xml().replace('name="pairNearby"', 'name="scanNearby"'),
        xml().replace('type="q"', 'type="u"'),
        xml().replace("</node>", '<interface name="razer.device.dock.pairing"/></node>'),
    ],
)
def test_incomplete_duplicate_or_incompatible_introspection_is_rejected(document: str) -> None:
    with pytest.raises(PairingError):
        pairing_methods(document)


def test_identity_is_only_valid_in_verified_phase_and_never_equals_parent() -> None:
    state = PairingState(17, 3, "verified", identity_generation=31, serial="NAGATEST")
    assert pairing_state(wire(state), TARGET) == state
    raw = wire(replace(state, serial=PARENT))
    with pytest.raises(PairingError):
        pairing_state(raw, TARGET)
    assert "NAGATEST" not in repr(state)
    assert state.uncertain().serial == "" and state.uncertain().identity_generation == 0
    with pytest.raises(ValueError):
        PairingToken(cast(int, True), 17, 0)
