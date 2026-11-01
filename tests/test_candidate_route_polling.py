"""Application snapshots keep uncertain polling and retired errors fenced."""

import asyncio
import traceback
from typing import Never, cast

import pytest
from candidate_route_fakes import DirectOwner, DockOwner, Factories, direct_parent
from dock_runtime_fakes import bounded, entered
from dock_settings_fakes import PARENT

from naga_control.application.candidate_routes import CandidateApplication
from naga_control.application.route_lease import RouteLease
from naga_control.domain.candidate_routes import (
    CandidateRouteCleanupError,
    CandidateRouteError,
    CandidateRouteRetiredError,
)
from naga_control.domain.dock_settings import DockPollingSnapshot
from naga_control.ports.dock_settings import UnsupportedDockPollRateError


async def test_cancelled_dispatched_write_clears_application_observations_until_explicit_live_io() -> (
    None
):
    fakes = Factories()
    app = CandidateApplication(fakes.make_direct, fakes.make_dock)
    await app.start()
    await app.select_route("dock_settings", (PARENT,))
    owner = fakes.docks[0]
    owner.port.block_method = "write"
    write = asyncio.create_task(app.write_polling(8000))
    try:
        await entered(owner.port.entered)
        write.cancel()
        with pytest.raises(asyncio.CancelledError):
            await bounded(write)
        assert app.snapshot.status == "unavailable"
        owner.port.release.set()
        state = await app.get_polling_state()
        assert (
            state.status == "unavailable"
            and state.dock is not None
            and state.dock.polling is not None
        )
        assert state.dock.polling.requested == 8000
        assert (await app.read_polling()).status == "available"
    finally:
        fakes.unblock_all()
        await asyncio.gather(write, return_exceptions=True)
        await app.stop()


async def test_uncertain_write_failure_cannot_leave_old_confirmed_application_observations() -> (
    None
):
    fakes = Factories()
    app = CandidateApplication(fakes.make_direct, fakes.make_dock)
    await app.start()
    try:
        await app.select_route("dock_settings", (PARENT,))
        await app.write_polling(1000)
        owner = fakes.docks[0]
        owner.port.errors["write"] = RuntimeError("NAGATEST /sys/devices/usb/test-dock private")
        with pytest.raises(CandidateRouteError) as raised:
            await app.write_polling(8000)
        assert app.snapshot.status == "unavailable" and app.snapshot.dock is not None
        assert app.snapshot.dock.polling is None
        public = "".join(traceback.format_exception(raised.value))
        assert "NAGATEST" not in public and "/sys/" not in public
        pending = await app.get_polling_state()
        assert pending.dock is not None and not pending.dock.settings_available
    finally:
        await app.stop()


async def test_late_known_rejection_is_stale_not_reported_against_a_replacement_route() -> None:
    fakes = Factories()
    app = CandidateApplication(fakes.make_direct, fakes.make_dock)
    await app.start()
    await app.select_route("dock_settings", (PARENT,))
    owner = fakes.docks[0]
    owner.port.block_method = "write"
    owner.port.errors["write"] = UnsupportedDockPollRateError("private stale rejection")
    write = asyncio.create_task(app.write_polling(8000))
    try:
        await entered(owner.port.entered)
        app.mark_topology_stale()
        owner.port.release.set()
        with pytest.raises(CandidateRouteRetiredError):
            await bounded(write)
        assert app.snapshot.status == "unavailable" and app.snapshot.dock is None
    finally:
        fakes.unblock_all()
        await asyncio.gather(write, return_exceptions=True)
        await app.stop()


@pytest.mark.parametrize("rate", [True, "8000", 8000.0, 3000])
async def test_invalid_rate_does_not_enter_native_queue_or_destroy_verified_state(
    rate: object,
) -> None:
    fakes = Factories()
    app = CandidateApplication(fakes.make_direct, fakes.make_dock)
    await app.start()
    try:
        selected = await app.select_route("dock_settings", (PARENT,))
        with pytest.raises(ValueError):
            await app.write_polling(cast(int, rate))
        assert app.snapshot is selected
        assert fakes.docks[0].port.client.handle.calls == []
    finally:
        await app.stop()


async def test_construction_failure_is_redacted_and_never_falls_back_to_other_route() -> None:
    fakes = Factories()

    def bad_factory(_lease: RouteLease) -> Never:
        raise RuntimeError("NAGATEST /sys/devices/usb/test-direct private construction")

    app = CandidateApplication(bad_factory, fakes.make_dock)
    await app.start()
    try:
        with pytest.raises(CandidateRouteError) as raised:
            await app.select_route("direct", (direct_parent(),))
        assert "NAGATEST" not in "".join(traceback.format_exception(raised.value))
        assert not fakes.docks
        assert (await app.select_route("dock_settings", (PARENT,))).status == "available"
    finally:
        await app.stop()


async def test_failed_fence_retires_lease_attempts_stop_and_retains_replacement_barrier() -> None:
    fakes = Factories()

    class FailedFence(DirectOwner):
        def fence(self) -> None:
            raise RuntimeError("private early fence failure")

    def make_direct(lease: RouteLease) -> FailedFence:
        owner = FailedFence(lease, fakes, "faulty-direct")
        fakes.direct.append(owner)
        return owner

    app = CandidateApplication(make_direct, fakes.make_dock)
    await app.start()
    await app.select_route("direct", (direct_parent(),))
    owner = fakes.direct[0]
    app.mark_topology_stale()
    with pytest.raises(CandidateRouteRetiredError):
        owner.lease.check()
    await bounded(owner.stop_entered.wait())
    assert owner.stop_count == 1 and not fakes.docks
    with pytest.raises(CandidateRouteCleanupError):
        await app.select_route("dock_settings", (PARENT,))
    with pytest.raises(CandidateRouteCleanupError):
        await app.stop()


async def test_application_fences_cached_old_reply_even_if_child_returns_it_after_close() -> None:
    fakes = Factories()
    started, release = asyncio.Event(), asyncio.Event()

    class CachedReply(DockOwner):
        async def read_polling(self) -> DockPollingSnapshot:
            cached = self.snapshot
            started.set()
            await release.wait()
            return cached

    def make_dock(lease: RouteLease) -> CachedReply:
        owner = CachedReply(lease, fakes, "cached-dock")
        fakes.docks.append(owner)
        return owner

    app = CandidateApplication(fakes.make_direct, make_dock)
    await app.start()
    await app.select_route("dock_settings", (PARENT,))
    read = asyncio.create_task(app.read_polling())
    try:
        await bounded(started.wait())
        current = await app.select_route("direct", (direct_parent(),))
        release.set()
        with pytest.raises(CandidateRouteRetiredError):
            await bounded(read)
        assert app.snapshot is current and current.route == "direct"
    finally:
        release.set()
        await asyncio.gather(read, return_exceptions=True)
        await app.stop()
