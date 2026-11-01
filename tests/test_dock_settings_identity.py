"""No candidate identity can widen direct mouse or input selection."""

from dataclasses import replace
from typing import cast

import pytest
from dock_settings_fakes import PARENT, Client, Factory, direct_connection

from naga_control.adapters.openrazer.dock_polling import (
    DockPollingBackend,
    DockSettingsUnavailableError,
)
from naga_control.domain.dock_settings import DockParent
from naga_control.ports.dock_settings import DockPollingPort, SettingsTopology


def test_construction_is_inert_and_selection_has_no_setting_or_mode_operations() -> None:
    client = Client()
    factory = Factory(client)
    backend: DockPollingPort = DockPollingBackend(factory)
    assert backend.snapshot.status == "absent"
    assert factory.calls == client.metadata_reads == client.handle_reads == 0
    state = backend.rescan((PARENT,))
    assert state.settings_available
    assert not state.device_mode_control and not state.remapping_supported
    assert state.registration_generation == 42
    assert state.polling is None
    assert client.handle.calls == []


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema_version", 2),
        ("schema_version", True),
        ("physical_vid", 1234),
        ("physical_pid", 0x00E8),
        ("device_vid", 1234),
        ("device_pid", 0x00E7),
        ("slot", 2),
        ("slot", True),
        ("transport", "hyperspeed"),
        ("serial", "OTHER"),
        ("serial", "bad"),
        ("serial", "DOCKTEST"),
        ("parent_serial", "OTHER"),
        ("generation", 0),
        ("generation", True),
        ("generation", 2**64),
        ("generation", "42"),
        ("device_mode_control", True),
        ("remapping_supported", True),
        ("device_mode_control", 0),
    ],
)
def test_inconsistent_metadata_never_selects_or_writes(field: str, value: object) -> None:
    client = Client()
    client.info[field] = value
    state = DockPollingBackend(Factory(client)).rescan((PARENT,))
    assert state.status == "unsupported"
    assert state.error is not None and state.error.code == "invalid_response"
    assert not state.settings_available
    assert client.handle.calls == []


@pytest.mark.parametrize("field", ["schema_version", "parent_serial", "generation", "extra"])
def test_missing_or_extra_metadata_fields_fail_closed(field: str) -> None:
    client = Client()
    if field == "extra":
        client.info[field] = 1
    else:
        client.info.pop(field)
    assert DockPollingBackend(Factory(client)).rescan((PARENT,)).status == "unsupported"


@pytest.mark.parametrize("capability", ["transport_info", "dock_settings", "supported_poll_rates"])
@pytest.mark.parametrize("value", [False, 1, "true"])
def test_only_complete_boolean_capabilities_authorize_the_handle(
    capability: str, value: object
) -> None:
    client = Client()
    client.caps[capability] = value
    state = DockPollingBackend(Factory(client)).rescan((PARENT,))
    assert state.status == "unsupported"
    assert client.handle_reads == 0
    assert client.handle.calls == []


@pytest.mark.parametrize(
    "rates", [None, (), (1000, 125), (125, 125), (3000,), (True,), (1000.0,), "8000"]
)
def test_invalid_polling_advertisement_has_no_guessed_fallback(rates: object) -> None:
    client = Client()
    client.rates = rates
    assert DockPollingBackend(Factory(client)).rescan((PARENT,)).status == "unsupported"
    assert client.handle.calls == []


@pytest.mark.parametrize("attribute", ["_vid", "_pid"])
@pytest.mark.parametrize("value", [True, "1532", 1234])
def test_physical_identity_is_required_before_metadata(attribute: str, value: object) -> None:
    client = Client()
    setattr(client, attribute, value)
    assert DockPollingBackend(Factory(client)).rescan((PARENT,)).status == "unsupported"
    assert client.metadata_reads == client.handle_reads == 0


def test_dock_parent_itself_and_legacy_mouse_are_not_the_logical_settings_child() -> None:
    accessory = Client()
    accessory.caps = {}
    direct = Client(product_id=0x00E8)
    child = Client()
    state = DockPollingBackend(Factory(accessory, direct, child)).rescan((PARENT,))
    assert state.settings_available
    assert accessory.metadata_reads == direct.metadata_reads == 0
    assert child.handle.calls == []


def test_duplicate_logical_children_are_not_silently_chosen() -> None:
    first, second = Client(), Client()
    state = DockPollingBackend(Factory(first, second)).rescan((PARENT,))
    assert state.status == "unsupported"
    assert first.metadata_reads == second.metadata_reads == 0
    assert first.handle.calls == second.handle.calls == []


@pytest.mark.parametrize(
    "topology",
    [
        (PARENT, PARENT),
        (PARENT, replace(PARENT, usb_path="/sys/devices/usb/second-test-dock", serial="DOCKOTHER")),
        (PARENT, direct_connection("wired")),
        (PARENT, direct_connection("hyperspeed")),
        (direct_connection("wired"),),
    ],
)
def test_unsupported_or_ambiguous_physical_routes_do_not_construct_a_manager(
    topology: tuple[SettingsTopology, ...],
) -> None:
    factory = Factory(Client())
    assert not DockPollingBackend(factory).rescan(topology).settings_available
    assert factory.calls == 0


@pytest.mark.parametrize("phase", ["handle", "rates"])
def test_generation_change_during_selection_is_rejected(phase: str) -> None:
    client = Client()

    def change() -> None:
        client.info["generation"] = 43

    if phase == "handle":
        client.on_handle = change
    else:
        client.on_rates = change
    assert DockPollingBackend(Factory(client)).rescan((PARENT,)).status == "unsupported"
    assert client.handle.calls == []


def test_incompatible_handle_and_changed_registration_are_not_written() -> None:
    client = Client()
    client.handle.generation = 43
    assert DockPollingBackend(Factory(client)).rescan((PARENT,)).status == "unsupported"
    client.handle.generation = 42
    backend = DockPollingBackend(Factory(client))
    backend.rescan((PARENT,))
    client.info["generation"] = 43
    assert backend.write_polling(8000).status == "unsupported"
    assert client.handle.calls == []
    with pytest.raises(DockSettingsUnavailableError):
        backend.write_polling(8000)


def test_absence_and_wrong_typed_parent_do_not_enable_settings() -> None:
    factory = Factory(Client())
    backend = DockPollingBackend(factory)
    assert backend.rescan(()).status == "absent"
    invalid = cast(DockParent, object())
    assert backend.rescan((invalid,)).status == "unsupported"
    assert factory.calls == 0
