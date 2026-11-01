"""Explicit polling intent/readback; no implicit restore, fallback, or retry."""

from typing import cast

import pytest
from dock_settings_fakes import PARENT, Client, Factory

from naga_control.adapters.openrazer.dock_polling import (
    DockPollingBackend,
    DockSettingsUnavailableError,
    MissingDockIntentError,
    UnsupportedDockPollRateError,
)
from naga_control.domain.dock_settings import DOCK_POLL_RATES


@pytest.mark.parametrize("rate", DOCK_POLL_RATES)
def test_explicit_write_reports_requested_and_confirmed_observed_values(rate: int) -> None:
    client = Client()
    backend = DockPollingBackend(Factory(client))
    backend.rescan((PARENT,))
    state = backend.write_polling(rate)
    assert state.settings_available and state.polling is not None
    assert state.polling.requested == state.polling.observed == rate
    assert state.polling.revision == 1
    assert state.polling.requested_persisted and not state.polling.pending
    assert client.handle.calls == [("write", "mouse_poll_rate", (rate,))]


@pytest.mark.parametrize("rate", [True, False, 8000.0, "8000", 0, -1, 3000, 65536, None])
def test_invalid_requests_do_not_query_metadata_or_mutate_intent(rate: object) -> None:
    client = Client()
    backend = DockPollingBackend(Factory(client))
    backend.rescan((PARENT,))
    before = client.metadata_reads
    with pytest.raises(ValueError):
        backend.write_polling(cast(int, rate))
    assert client.metadata_reads == before
    assert client.handle.calls == []


def test_runtime_advertisement_rejects_an_unsupported_request_without_clamping() -> None:
    client = Client()
    client.rates = [125, 500, 1000]
    backend = DockPollingBackend(Factory(client))
    state = backend.rescan((PARENT,))
    assert state.supported_poll_rates == (125, 500, 1000)
    before = client.metadata_reads
    with pytest.raises(UnsupportedDockPollRateError):
        backend.write_polling(8000)
    with pytest.raises(UnsupportedDockPollRateError):
        backend.restore_polling()
    assert client.metadata_reads == before and client.handle.calls == []
    assert backend.write_polling(500).polling is not None
    assert client.handle.calls == [("write", "mouse_poll_rate", (500,))]


def test_reads_never_replace_requested_intent_or_acknowledge_a_pending_request() -> None:
    client = Client()
    client.handle.response.update(
        requested=(8000,), revision=3, pending=True, requested_persisted=True
    )
    before = client.handle.response.copy()
    backend = DockPollingBackend(Factory(client))
    backend.rescan((PARENT,))
    state = backend.read_polling()
    assert state.polling is not None
    assert state.polling.requested == 8000 and state.polling.observed == 1000
    assert state.polling.pending and state.polling.requested_persisted
    assert client.handle.response == before
    assert client.handle.calls == [("read", "mouse_poll_rate", ())]


def test_retained_handle_can_query_pending_intent_while_transport_is_unknown() -> None:
    client = Client()
    backend = DockPollingBackend(Factory(client))
    backend.rescan((PARENT,))
    backend.write_polling(8000)
    client.metadata_error = RuntimeError("private device detail")
    assert backend.read_polling().status == "unavailable"
    client.handle.response.update(observed=None, observation_status="unknown", pending=True)
    before = client.metadata_reads
    state = backend.get_polling_state()
    assert state.status == "unavailable" and not state.settings_available
    assert state.polling is not None and state.polling.requested == 8000
    assert state.polling.observed is None and state.polling.pending
    assert client.metadata_reads == before
    assert client.handle_reads == 1
    assert backend.write_polling(4000).status == "unavailable"
    assert sum(method == "write" for method, _, _ in client.handle.calls) == 1


def test_restore_is_explicit_requires_intent_and_does_not_choose_a_default() -> None:
    client = Client()
    backend = DockPollingBackend(Factory(client))
    backend.rescan((PARENT,))
    with pytest.raises(MissingDockIntentError):
        backend.restore_polling()
    assert client.handle.calls == [("state", "mouse_poll_rate", ())]
    client.handle.response.update(
        requested=(8000,),
        revision=4,
        observed=None,
        observation_status="unknown",
        pending=True,
        requested_persisted=True,
    )
    before = client.handle.response.copy()
    backend.rescan((PARENT,))
    assert client.handle.response == before
    state = backend.restore_polling()
    assert state.polling is not None and state.polling.requested == 8000
    assert state.polling.revision == 4 and not state.polling.pending
    assert client.handle.calls[-2:] == [
        ("state", "mouse_poll_rate", ()),
        ("restore", "mouse_poll_rate", ()),
    ]


def test_failed_write_is_uncertain_not_retried_or_reacquired_and_errors_are_redacted() -> None:
    client = Client()
    factory = Factory(client)
    backend = DockPollingBackend(factory)
    backend.rescan((PARENT,))
    client.handle.write_error = RuntimeError("NAGATEST /sys/devices/usb/test-dock private")
    state = backend.write_polling(8000)
    assert state.status == "unavailable" and state.polling is None
    assert state.error is not None and "NAGATEST" not in str(state.error)
    assert "/sys/" not in str(state.error) and "private" not in str(state.error)
    assert client.handle.calls == [("write", "mouse_poll_rate", (8000,))]
    assert factory.calls == 1
    pending = backend.get_polling_state().polling
    assert pending is not None and pending.requested == 8000 and pending.pending
    assert pending.observation_status == "unconfirmed" and pending.observed is None
    backend.close()
    assert factory.calls == 1
    assert all(method != "restore" for method, _, _ in client.handle.calls)


@pytest.mark.parametrize("method", ["read_polling", "get_polling_state"])
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema_version", 2),
        ("schema_version", True),
        ("serial", "OTHER"),
        ("generation", 43),
        ("generation", True),
        ("setting", "mouse_dpi"),
        ("requested", (3000,)),
        ("observed", (True,)),
        ("observed", [1000]),
        ("observed", (1000, 2000)),
        ("pending", 1),
        ("requested_persisted", 0),
        ("revision", False),
        ("revision", 1),
        ("observation_status", "acknowledged"),
        ("observation_status", "unknown"),
        ("extra", 1),
    ],
)
def test_wrong_schema_types_vectors_and_state_flags_fail_closed(
    method: str,
    field: str,
    value: object,
) -> None:
    client = Client()
    client.handle.response[field] = value
    backend = DockPollingBackend(Factory(client))
    backend.rescan((PARENT,))
    operation = backend.read_polling if method == "read_polling" else backend.get_polling_state
    state = operation()
    assert state.status == "unsupported" and state.polling is None
    with pytest.raises(DockSettingsUnavailableError):
        backend.get_polling_state()


@pytest.mark.parametrize("field", ["observed", "generation", "schema_version", "requested"])
def test_missing_native_fields_are_not_defaulted(field: str) -> None:
    client = Client()
    client.handle.response.pop(field)
    backend = DockPollingBackend(Factory(client))
    backend.rescan((PARENT,))
    assert backend.read_polling().status == "unsupported"


def test_unconfirmed_or_malformed_write_reply_is_not_presented_as_success() -> None:
    client = Client()
    client.handle.reply_override = {
        **client.handle.response,
        "requested": (8000,),
        "revision": 1,
        "pending": True,
        "requested_persisted": True,
    }
    backend = DockPollingBackend(Factory(client))
    backend.rescan((PARENT,))
    state = backend.write_polling(8000)
    assert state.status == "unsupported" and state.polling is None
    assert client.handle.calls == [("write", "mouse_poll_rate", (8000,))]


def test_query_free_close_is_terminal_and_never_restores() -> None:
    client = Client()
    backend = DockPollingBackend(Factory(client))
    backend.rescan((PARENT,))
    before = client.metadata_reads
    backend.close()
    backend.close()
    assert backend.snapshot.status == "absent"
    for operation in (backend.read_polling, backend.get_polling_state, backend.restore_polling):
        with pytest.raises(DockSettingsUnavailableError):
            operation()
    with pytest.raises(DockSettingsUnavailableError):
        backend.rescan((PARENT,))
    assert client.metadata_reads == before and client.handle.calls == []
