"""Real service composition, explicit factories and no automatic route admission."""

import traceback
from threading import get_ident

import pytest
from candidate_ipc_fakes import invoke
from candidate_lifecycle_fakes import device_signal
from candidate_lifecycle_fakes import no_lifecycle_loop_errors as no_lifecycle_loop_errors
from candidate_startup_fakes import ADDRESS, Startup
from candidate_startup_fakes import candidate_process as candidate_process
from dbus_next.constants import RequestNameReply
from dbus_next.errors import DBusError
from dock_runtime_fakes import bounded

from naga_control.ipc import candidate_preflight
from naga_control.ipc.candidate_preflight import CandidateStartupCleanupError, CandidateStartupError
from naga_control.ipc.candidate_state import parse_candidate_snapshot


async def test_inert_startup_then_explicit_selection_and_query_free_joined_stop(
    candidate_process: None,
) -> None:
    h = Startup()
    assert h.application_calls == h.usb_calls == 0 and not h.addresses
    interface = await h.started()
    try:
        assert h.application_calls == h.usb_calls == 1
        assert h.context.enumerations == [] and not h.factories.events
        assert h.addresses == [ADDRESS, ADDRESS]
        document = await invoke(interface, "GetSnapshot")
        assert isinstance(document, str)
        assert parse_candidate_snapshot(document).route is None
        selected = await invoke(interface, "SelectRoute", 0, "dock_settings")
        assert isinstance(selected, str)
        state = parse_candidate_snapshot(selected)
        assert state.dock is not None and state.dock.settings_available
        assert len(h.context.enumerations) == 3 and all(
            thread != get_ident() for thread in h.context.enumerations
        )
        native = h.factories.docks[0].port.client.handle
        assert native.calls == []
        before = list(h.context.enumerations)
        h.buses[1].emit(device_signal())
        assert h.context.enumerations == before and native.calls == []
        h.owner.request_stop()
        with pytest.raises(DBusError):
            await invoke(interface, "GetSnapshot")  # No intervening event-loop turn.
        with pytest.raises(DBusError):
            await invoke(interface, "SelectRoute", state.generation, "dock_settings")
        await bounded(h.owner.close())
        assert h.registry.owner is None and h.loop.removed == [73]
        assert native.calls == []
        assert [bus.disconnects for bus in h.buses] == [1, 1]
        assert [bus.cancelled_waiters for bus in h.buses] == [0, 0]
        await h.owner.close()
    finally:
        await h.finish()


@pytest.mark.parametrize("root", [False, True])
async def test_preflight_rejects_root_or_session_change_before_any_factory(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch, root: bool
) -> None:
    h = Startup()
    if root:
        monkeypatch.setattr(candidate_preflight.os, "getresuid", lambda: (0, 0, 0))
    else:
        monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/different")
    try:
        with pytest.raises(CandidateStartupError):
            await h.owner.run()
        assert h.application_calls == h.usb_calls == 0 and h.addresses == []
    finally:
        await h.finish()


async def test_singleton_refusal_never_constructs_usb_or_a_route(candidate_process: None) -> None:
    h = Startup()
    h.buses[0].host.forced_reply = RequestNameReply.EXISTS
    try:
        with pytest.raises(CandidateStartupError):
            await h.owner.run()
        assert h.usb_calls == 0 and h.context.enumerations == []
        assert len(h.addresses) == 1 and h.buses[0].disconnects == 1
        assert h.factories.events == []
    finally:
        await h.finish()


@pytest.mark.parametrize("stage", ["application", "connect", "usb"])
async def test_factory_errors_are_redacted_and_entered_resources_unwind(
    candidate_process: None, stage: str
) -> None:
    h = Startup()
    error = RuntimeError("NAGATEST /sys/private factory")
    setattr(h, stage + "_error", error)
    try:
        with pytest.raises(CandidateStartupError) as raised:
            await h.owner.run()
        assert "NAGATEST" not in "".join(traceback.format_exception(raised.value))
        assert h.registry.owner is None and not h.context.enumerations
        assert not h.factories.events
    finally:
        await h.finish()


async def test_source_observation_loss_closes_admission_and_stops_composition(
    candidate_process: None,
) -> None:
    h = Startup()
    interface = await h.started()
    try:
        h.monitor.poll_error = OSError("NAGATEST /sys/private monitor")
        h.loop.emit()
        with pytest.raises(DBusError):
            await invoke(interface, "GetSnapshot")
        await bounded(h.owner.close())
        assert h.registry.owner is None and h.context.enumerations == []
        assert h.buses[0].cancelled_waiters == h.buses[1].cancelled_waiters == 0
    finally:
        await h.finish()


async def test_watch_acquisition_cleanup_failure_keeps_the_claimed_singleton(
    candidate_process: None,
) -> None:
    h = Startup()
    h.buses[1].broker_uid = 0
    h.buses[1].disconnect_error = RuntimeError("NAGATEST /sys/private watch disconnect")
    try:
        with pytest.raises(CandidateStartupCleanupError) as first:
            await h.owner.run()
        with pytest.raises(CandidateStartupCleanupError) as second:
            await h.owner.close()
        assert first.value is second.value
        assert h.registry.owner is h.buses[0].host and h.buses[0].disconnects == 0
        assert h.buses[1].disconnects == 1 and h.loop.removed == [73]
    finally:
        await h.finish()


async def test_failed_usb_cleanup_retains_singleton_without_retry(candidate_process: None) -> None:
    h = Startup()
    await h.started()
    h.loop.remove_error = RuntimeError("NAGATEST /sys/private reader removal")
    try:
        with pytest.raises(CandidateStartupCleanupError):
            await h.owner.close()
        assert h.registry.owner is h.buses[0].host
        assert h.loop.removed == [73] and h.buses[1].disconnects == 1
        with pytest.raises(CandidateStartupCleanupError):
            await h.owner.close()
        assert h.loop.removed == [73] and h.buses[0].disconnects == 0
    finally:
        await h.finish()


async def test_close_before_start_cannot_later_create_resources(candidate_process: None) -> None:
    h = Startup()
    await h.owner.close()
    with pytest.raises(CandidateStartupError):
        await h.owner.run()
    assert h.application_calls == h.usb_calls == 0 and h.addresses == []


async def test_failed_host_disconnect_is_retained_after_resources_stop(
    candidate_process: None,
) -> None:
    h = Startup()
    await h.started()
    h.buses[0].disconnect_error = RuntimeError("NAGATEST /sys/private host disconnect")
    try:
        with pytest.raises(CandidateStartupCleanupError):
            await h.owner.close()
        # Resource cleanup succeeded before the host's explicit name release;
        # a later failed disconnect retains objects, not a name already released.
        assert h.registry.owner is None and h.loop.removed == [73]
        assert h.buses[0].disconnects == h.buses[1].disconnects == 1
        with pytest.raises(CandidateStartupCleanupError):
            await h.owner.run()
        assert h.buses[0].disconnects == 1
    finally:
        await h.finish()


@pytest.mark.parametrize("opt_in", [False, 1, "true", None])
def test_startup_requires_exact_boolean_candidate_opt_in(opt_in: object) -> None:
    with pytest.raises(CandidateStartupError):
        Startup(candidate=opt_in)  # pyright: ignore[reportArgumentType]
