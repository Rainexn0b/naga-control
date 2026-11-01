"""Only explicit, unambiguous requests construct one fresh route child."""

from dataclasses import replace
from typing import cast

import pytest
from candidate_route_fakes import Factories, direct_parent
from dock_settings_fakes import PARENT

from naga_control.application.candidate_factory import create_candidate_application
from naga_control.application.candidate_routes import CandidateApplication
from naga_control.domain.candidate_routes import CandidateRoute, CandidateRouteError
from naga_control.ports.dock_settings import MissingDockIntentError, SettingsTopology


async def test_factory_and_start_do_not_construct_children_discover_load_or_capture() -> None:
    fakes = Factories()
    app = create_candidate_application(
        candidate=True, direct_factory=fakes.make_direct, dock_factory=fakes.make_dock
    )
    assert app.snapshot.status == "absent" and fakes.events == []
    await app.start()
    await app.start()
    assert fakes.events == []
    await app.stop()
    assert fakes.events == []


@pytest.mark.parametrize("opt_in", [False, 1, "true", None])
def test_source_factory_requires_exact_explicit_boolean_opt_in(opt_in: object) -> None:
    with pytest.raises(ValueError):
        create_candidate_application(candidate=cast(bool, opt_in))


@pytest.mark.parametrize("route", ["dock_settings", "direct"])
async def test_explicit_request_constructs_only_its_selected_child(route: CandidateRoute) -> None:
    fakes = Factories()
    app = CandidateApplication(fakes.make_direct, fakes.make_dock)
    await app.start()
    try:
        topology = (PARENT,) if route == "dock_settings" else (direct_parent(),)
        selected = await app.select_route(route, topology)
        assert selected.status == "available" and selected.route == route
        assert len(fakes.direct) == (route == "direct")
        assert len(fakes.docks) == (route == "dock_settings")
        if selected.dock is not None:
            assert not selected.dock.device_mode_control and not selected.dock.remapping_supported
            assert fakes.docks[0].port.client.handle.calls == []
    finally:
        await app.stop()


@pytest.mark.parametrize("route", ["direct", "dock_settings"])
@pytest.mark.parametrize("kind", ["dual", "two_docks", "duplicates", "absent", "wrong_route"])
async def test_complete_physical_conflicts_absence_and_wrong_route_never_construct(
    route: CandidateRoute,
    kind: str,
) -> None:
    topology: tuple[SettingsTopology, ...]
    if kind == "dual":
        topology = (direct_parent(), PARENT)
    elif kind == "two_docks":
        topology = (
            PARENT,
            replace(PARENT, usb_path="/sys/devices/usb/test-other", serial="DOCKOTHER"),
        )
    elif kind == "duplicates":
        topology = (direct_parent(), direct_parent())
    elif kind == "absent":
        topology = ()
    else:
        topology = (PARENT,) if route == "direct" else (direct_parent(),)
    fakes = Factories()
    app = CandidateApplication(fakes.make_direct, fakes.make_dock)
    await app.start()
    try:
        state = await app.select_route(route, topology)
        assert state.status != "available"
        assert fakes.events == []
    finally:
        await app.stop()


async def test_switch_requires_joined_source_cleanup_before_destination_factory() -> None:
    fakes = Factories()
    app = CandidateApplication(fakes.make_direct, fakes.make_dock)
    await app.start()
    try:
        await app.select_route("direct", (direct_parent(),))
        await app.select_route("dock_settings", (PARENT,))
        assert fakes.events.index("direct1:closed") < fakes.events.index("dock1:factory")
        assert fakes.docks[0].port.client.handle.calls == []
        await app.write_polling(8000)
        await app.select_route("direct", (direct_parent(),))
        assert fakes.events.index("dock1:closed") < fakes.events.index("direct2:factory")
        assert fakes.active == {"direct2"}
        assert fakes.docks[0].port.calls[-1] == "close"
    finally:
        await app.stop()


async def test_lifecycle_event_only_retires_without_implicit_selection_or_restore() -> None:
    fakes = Factories()
    app = CandidateApplication(fakes.make_direct, fakes.make_dock)
    await app.start()
    try:
        await app.select_route("dock_settings", (PARENT,))
        await app.write_polling(8000)
        before = fakes.docks[0].port.calls.copy()
        app.mark_topology_stale()
        assert app.snapshot.status == "unavailable" and app.snapshot.dock is None
        with pytest.raises(CandidateRouteError):
            await app.read_polling()
        assert fakes.docks[0].port.calls == before
        assert len(fakes.docks) == 1 and not fakes.direct
        await app.select_route("dock_settings", (PARENT,))
        assert fakes.docks[1].port.client.handle.calls == []
    finally:
        await app.stop()


async def test_polling_requires_dock_route_and_preserves_explicit_intent_operations() -> None:
    fakes = Factories()
    app = CandidateApplication(fakes.make_direct, fakes.make_dock)
    await app.start()
    try:
        with pytest.raises(CandidateRouteError):
            await app.read_polling()
        await app.select_route("direct", (direct_parent(),))
        with pytest.raises(CandidateRouteError):
            await app.write_polling(8000)
        await app.select_route("dock_settings", (PARENT,))
        with pytest.raises(MissingDockIntentError):
            await app.restore_polling()
        written = await app.write_polling(8000)
        assert written.dock is not None and written.dock.polling is not None
        assert written.dock.polling.requested == written.dock.polling.observed == 8000
        await app.read_polling()
        await app.get_polling_state()
        assert (await app.restore_polling()).status == "available"
    finally:
        await app.stop()


@pytest.mark.parametrize(
    "path", ["/sys/devices/virtual/input/test", "/sys/devices/usb/../test", "/not-physical"]
)
async def test_spoofed_direct_parent_paths_do_not_construct_a_direct_owner(path: str) -> None:
    fakes = Factories()
    app = CandidateApplication(fakes.make_direct, fakes.make_dock)
    await app.start()
    try:
        original = direct_parent()
        parent = replace(
            original,
            usb_path=path,
            nodes=tuple(replace(node, usb_path=path) for node in original.nodes),
        )
        assert (await app.select_route("direct", (parent,))).status == "unsupported"
        assert not fakes.events
    finally:
        await app.stop()


async def test_invalid_route_request_does_not_retire_the_existing_child() -> None:
    fakes = Factories()
    app = CandidateApplication(fakes.make_direct, fakes.make_dock)
    await app.start()
    try:
        selected = await app.select_route("dock_settings", (PARENT,))
        with pytest.raises(ValueError):
            await app.select_route(cast(CandidateRoute, "auto"), (PARENT,))
        assert app.snapshot is selected
        assert (await app.read_polling()).status == "available"
    finally:
        await app.stop()


async def test_ambiguous_topology_retires_and_closes_previous_owner_without_fallback() -> None:
    fakes = Factories()
    app = CandidateApplication(fakes.make_direct, fakes.make_dock)
    await app.start()
    try:
        await app.select_route("direct", (direct_parent(),))
        state = await app.select_route("dock_settings", (PARENT, direct_parent()))
        assert state.status == "transport_conflict" and state.dock is None
        assert not fakes.active and fakes.direct[0].stop_count == 1
        assert not fakes.docks
    finally:
        await app.stop()
