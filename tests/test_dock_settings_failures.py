"""Native parser failures, uncertain restores, and pending candidate intent."""

import pytest
from dock_settings_fakes import PARENT, Client, Factory, NativeSettings, polling

from naga_control.adapters.openrazer.dock_polling import (
    DockPollingBackend,
    DockSettingsUnavailableError,
)


@pytest.mark.parametrize("method", ["read", "state", "write", "restore"])
def test_native_parser_rejection_retires_binding_without_retry(method: str) -> None:
    client = Client()
    factory = Factory(client)
    backend = DockPollingBackend(factory)
    backend.rescan((PARENT,))
    client.handle.response.update(requested=(8000,), revision=1, pending=True)

    def malformed(current: str) -> None:
        if current == method:
            raise ValueError("NAGATEST /sys/devices/usb/test-dock native parser details")

    client.handle.on_call = malformed
    operation = {
        "read": backend.read_polling,
        "state": backend.get_polling_state,
        "write": lambda: backend.write_polling(8000),
        "restore": backend.restore_polling,
    }[method]
    state = operation()
    assert state.status == "unsupported" and state.error is not None
    assert state.polling is None and state.registration_generation is None
    assert state.error.code == "invalid_response"
    assert "NAGATEST" not in repr(state) and "/sys/" not in repr(state)
    with pytest.raises(DockSettingsUnavailableError):
        backend.read_polling()
    assert factory.calls == 1
    assert [name for name, _, _ in client.handle.calls] == (
        ["state", "restore"] if method == "restore" else [method]
    )


def test_native_metadata_parser_rejection_is_incompatible_not_transient() -> None:
    client = Client()
    client.metadata_error = ValueError("private metadata parser rejection")
    state = DockPollingBackend(Factory(client)).rescan((PARENT,))
    assert state.status == "unsupported" and state.error is not None
    assert state.error.code == "invalid_response" and client.handle.calls == []


def test_failed_restore_is_not_retried_and_retains_only_explicit_bookkeeping() -> None:
    client = Client()
    client.handle.response.update(requested=(8000,), revision=3, pending=True)
    client.handle.restore_error = RuntimeError("private uncertain restore")
    factory = Factory(client)
    backend = DockPollingBackend(factory)
    backend.rescan((PARENT,))
    assert backend.restore_polling().status == "unavailable"
    assert client.handle.calls == [
        ("state", "mouse_poll_rate", ()),
        ("restore", "mouse_poll_rate", ()),
    ]
    state = backend.get_polling_state()
    assert state.status == "unavailable" and state.polling is not None
    assert state.polling.requested == 8000 and state.polling.pending
    backend.invalidate()
    backend.rescan((PARENT,))
    backend.close()
    assert factory.calls == 2
    assert len(client.handle.calls) == 3


def test_restricted_advertisement_preserves_unsupported_existing_intent_without_applying_it() -> (
    None
):
    client = Client()
    client.rates = [125, 500, 1000]
    client.handle.response.update(requested=(8000,), revision=3, pending=True)
    backend = DockPollingBackend(Factory(client))
    backend.rescan((PARENT,))
    state = backend.get_polling_state()
    assert state.polling is not None and state.polling.requested == 8000
    assert state.polling.observed == 1000 and state.polling.pending
    assert state.supported_poll_rates == (125, 500, 1000)
    assert client.handle.calls == [("state", "mouse_poll_rate", ())]


def test_restore_returns_current_daemon_intent_not_a_fabricated_revision_cas() -> None:
    class ChangedIntent(NativeSettings):
        def restore(self, setting: str) -> object:
            self.response.update(requested=(4000,), revision=4)
            return super().restore(setting)

    client = Client()
    client.handle = ChangedIntent()
    client.handle.response.update(requested=(8000,), revision=3, pending=True)
    backend = DockPollingBackend(Factory(client))
    backend.rescan((PARENT,))
    state = backend.restore_polling()
    assert state.polling is not None
    assert state.polling.requested == state.polling.observed == 4000
    assert state.polling.revision == 4 and not state.polling.pending


@pytest.mark.parametrize("response", [None, [], 1, {}, {**polling(), "has_observed": True}])
def test_non_native_snapshot_is_rejected_without_raw_dbus_fallback(response: object) -> None:
    client = Client()
    client.handle.reply_override = response
    backend = DockPollingBackend(Factory(client))
    backend.rescan((PARENT,))
    assert backend.read_polling().status == "unsupported"
    assert client.handle.calls == [("read", "mouse_poll_rate", ())]


@pytest.mark.parametrize("revision", [True, 0, -1, "1", 1.0, 2**64])
def test_pending_request_requires_strict_bounded_revision(revision: object) -> None:
    client = Client()
    client.handle.response.update(requested=(8000,), revision=revision, pending=True)
    backend = DockPollingBackend(Factory(client))
    backend.rescan((PARENT,))
    assert backend.get_polling_state().status == "unsupported"


def test_old_confirmation_cannot_acknowledge_a_new_pending_intent_even_at_equal_rate() -> None:
    client = Client()
    client.handle.response.update(
        requested=(1000,),
        revision=2,
        pending=True,
        observation_status="confirmed",
        requested_persisted=False,
    )
    backend = DockPollingBackend(Factory(client))
    backend.rescan((PARENT,))
    state = backend.read_polling()
    assert state.polling is not None
    assert state.polling.observed == state.polling.requested == 1000
    assert state.polling.pending and not state.polling.requested_persisted
    assert client.handle.calls == [("read", "mouse_poll_rate", ())]
