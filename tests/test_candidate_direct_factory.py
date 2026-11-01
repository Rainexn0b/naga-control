"""Actual direct service/worker composition, with fake OpenRazer and input owners."""

import asyncio
from dataclasses import replace
from threading import Event

import pytest
from candidate_route_fakes import Factories, direct_parent
from dock_runtime_fakes import bounded, entered
from dock_settings_fakes import PARENT
from service_runtime_fakes import Session
from test_openrazer_backend import FakeManager
from test_openrazer_mode import FakeDbus, ModeDevice

from naga_control.adapters.evdev.discovery import NagaConnection
from naga_control.adapters.openrazer.backend import OpenRazerBackend
from naga_control.application.candidate_factory import (
    create_candidate_application,
    create_candidate_direct_owner,
)
from naga_control.application.candidate_routes import CandidateApplication
from naga_control.application.route_lease import LeasedDirectBackend, RouteLease
from naga_control.domain.candidate_routes import (
    CandidateRouteCleanupError,
    CandidateRouteRetiredError,
)
from naga_control.domain.defaults import default_configuration
from naga_control.domain.hardware import HardwareState
from naga_control.domain.profiles import Configuration
from naga_control.ports.hardware import NagaTopology


def wired() -> NagaConnection:
    parent = direct_parent()
    return replace(
        parent,
        transport="wired",
        product_id="00e7",
        nodes=tuple(replace(node, product_id="00e7") for node in parent.nodes),
    )


async def test_direct_route_uses_original_mode_verification_before_real_service_session_start() -> (
    None
):
    device = ModeDevice(FakeDbus("0:0"))
    backend = OpenRazerBackend(lambda: FakeManager((device,)))
    fakes = Factories()
    sessions: list[Session] = []

    def session_factory(_parent: NagaConnection, _configuration: Configuration) -> Session:
        assert device.dbus.value == "3:0"
        session = Session()
        sessions.append(session)
        return session

    app = create_candidate_application(
        candidate=True,
        direct_factory=lambda lease: create_candidate_direct_owner(
            lease,
            backend=backend,
            load_configuration=lambda: default_configuration(),
            session_factory=session_factory,
        ),
        dock_factory=fakes.make_dock,
    )
    await app.start()
    try:
        state = await app.select_route("direct", (wired(),))
        assert state.status == "available" and state.direct is not None and state.dock is None
        assert device.dbus.writes == [(3, 0)]
        assert sessions[0].events == ["start"]
        await app.select_route("dock_settings", (PARENT,))
        assert sessions[0].events == ["start", "release", "stop"]
        assert fakes.docks[0].port.client.handle.calls == []
    finally:
        await app.stop()


async def test_failed_direct_mode_readback_never_creates_a_remapping_session() -> None:
    dbus = FakeDbus("0:0")
    dbus.ignore_write = True
    backend = OpenRazerBackend(lambda: FakeManager((ModeDevice(dbus),)))
    sessions: list[Session] = []

    def session_factory(_parent: NagaConnection, _configuration: Configuration) -> Session:
        session = Session()
        sessions.append(session)
        return session

    fakes = Factories()
    app = CandidateApplication(
        lambda lease: create_candidate_direct_owner(
            lease,
            backend=backend,
            load_configuration=lambda: default_configuration(),
            session_factory=session_factory,
        ),
        fakes.make_dock,
    )
    await app.start()
    try:
        await app.select_route("direct", (wired(),))
        assert dbus.writes == [(3, 0)] and not sessions
    finally:
        await app.stop()


async def test_retirement_during_direct_native_selection_fences_mode_profile_and_input_start() -> (
    None
):
    native_entered, release = Event(), Event()
    dbus = FakeDbus("0:0")

    class BlockingBackend(OpenRazerBackend):
        def rescan(self, connections: tuple[NagaTopology, ...]) -> HardwareState:
            result = super().rescan(connections)
            native_entered.set()
            assert release.wait(8)
            return result

    backend = BlockingBackend(lambda: FakeManager((ModeDevice(dbus),)))
    sessions: list[Session] = []

    def session_factory(_parent: NagaConnection, _configuration: Configuration) -> Session:
        session = Session()
        sessions.append(session)
        return session

    fakes = Factories()
    app = CandidateApplication(
        lambda lease: create_candidate_direct_owner(
            lease,
            backend=backend,
            load_configuration=lambda: default_configuration(),
            session_factory=session_factory,
        ),
        fakes.make_dock,
    )
    await app.start()
    selecting = asyncio.create_task(app.select_route("direct", (wired(),)))
    try:
        await entered(native_entered)
        app.mark_topology_stale()
        release.set()
        with pytest.raises(CandidateRouteRetiredError):
            await bounded(selecting)
        assert not dbus.writes and dbus.reads == 0 and not sessions
        assert (await app.select_route("dock_settings", (PARENT,))).status == "available"
    finally:
        release.set()
        await asyncio.gather(selecting, return_exceptions=True)
        await app.stop()


async def test_startup_rollback_close_failure_is_retained_despite_legacy_stop_noop_after_failure() -> (
    None
):
    class BadClose(OpenRazerBackend):
        def __init__(self) -> None:
            super().__init__(lambda: FakeManager(()))
            self.closes = 0

        def close(self) -> None:
            self.closes += 1
            super().close()
            raise RuntimeError("NAGATEST /sys/devices/usb/test-direct private close")

    def bad_load() -> None:
        raise RuntimeError("synthetic configuration load failed")

    backend = BadClose()
    fakes = Factories()
    app = CandidateApplication(
        lambda lease: create_candidate_direct_owner(
            lease, backend=backend, load_configuration=bad_load
        ),
        fakes.make_dock,
    )
    await app.start()
    with pytest.raises(CandidateRouteCleanupError):
        await app.select_route("direct", (wired(),))
    assert backend.closes == 1
    with pytest.raises(CandidateRouteCleanupError):
        await app.select_route("dock_settings", (PARENT,))
    with pytest.raises(CandidateRouteCleanupError):
        await app.stop()
    assert backend.closes == 1 and not fakes.docks


def test_lease_is_not_rebindable_and_retirement_fences_all_direct_mutations() -> None:
    parent = wired()
    device = ModeDevice(FakeDbus("3:0"))
    backend = OpenRazerBackend(lambda: FakeManager((device,)))
    lease = RouteLease(parent)
    guarded = LeasedDirectBackend(backend, lease)
    assert guarded.rescan((parent,)).status == "available"
    with pytest.raises(CandidateRouteRetiredError):
        guarded.rescan((replace(parent),))
    property_name = "parent"
    with pytest.raises(AttributeError):
        setattr(lease, property_name, direct_parent())
    lease.retire()
    operations = [
        guarded.refresh_state,
        guarded.read_device_mode,
        lambda: guarded.set_device_mode("firmware"),
        lambda: guarded.move_dpi_stage(1),
        lambda: guarded.move_scroll_mode(1),
        lambda: guarded.set_scroll_mode("free_spin"),
        lambda: guarded.apply_profile_settings(default_configuration().profile("default")),
    ]
    for operation in operations:
        with pytest.raises(CandidateRouteRetiredError):
            operation()
    guarded.close()
    assert not device.dbus.writes
