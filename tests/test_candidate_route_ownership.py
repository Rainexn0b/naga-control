"""Route replacement owns startup and joins source cleanup before construction."""

import asyncio
import traceback

import pytest
from candidate_route_fakes import Factories, direct_parent
from dock_runtime_fakes import bounded, entered
from dock_settings_fakes import PARENT

from naga_control.application.candidate_routes import CandidateApplication
from naga_control.domain.candidate_routes import (
    CandidateRouteBusyError,
    CandidateRouteCleanupError,
    CandidateRouteError,
    CandidateRouteRetiredError,
)


async def test_blocked_source_cleanup_fences_but_never_constructs_destination_early() -> None:
    fakes = Factories()
    app = CandidateApplication(fakes.make_direct, fakes.make_dock)
    await app.start()
    await app.select_route("direct", (direct_parent(),))
    old = fakes.direct[0]
    old.block_stop = True
    switch = asyncio.create_task(app.select_route("dock_settings", (PARENT,)))
    try:
        await bounded(old.stop_entered.wait())
        assert not fakes.docks and fakes.active == {"direct1"}
        assert app.snapshot.status == "unavailable"
        with pytest.raises(CandidateRouteBusyError):
            await app.select_route("direct", (direct_parent(),))
        old.stop_release.set()
        assert (await bounded(switch)).status == "available"
        assert old.stop_count == 1
        assert fakes.events.index("direct1:closed") < fakes.events.index("dock1:factory")
    finally:
        fakes.unblock_all()
        await asyncio.gather(switch, return_exceptions=True)
        await app.stop()


@pytest.mark.parametrize(
    "failure",
    [RuntimeError("NAGATEST /sys/devices/usb/test-direct private stop"), asyncio.CancelledError()],
)
async def test_failed_or_cancelled_cleanup_quarantines_owner_and_blocks_all_replacements(
    failure: BaseException,
) -> None:
    fakes = Factories()
    app = CandidateApplication(fakes.make_direct, fakes.make_dock)
    await app.start()
    await app.select_route("direct", (direct_parent(),))
    old = fakes.direct[0]
    old.stop_error = failure
    with pytest.raises(CandidateRouteCleanupError) as raised:
        await app.select_route("dock_settings", (PARENT,))
    public = "".join(traceback.format_exception(raised.value))
    assert "NAGATEST" not in public and "/sys/" not in public
    assert not fakes.docks and old.stop_count == 1
    for route in ("direct", "dock_settings"):
        with pytest.raises(CandidateRouteCleanupError):
            await app.select_route(route, ())
    with pytest.raises(CandidateRouteCleanupError) as stopped:
        await app.stop()
    assert stopped.value is raised.value and old.stop_count == 1
    assert app.snapshot.status == "unavailable"


async def test_topology_event_during_startup_retires_late_result_and_drains_partial_owner() -> None:
    fakes = Factories()
    fakes.next_start_blocked = True
    app = CandidateApplication(fakes.make_direct, fakes.make_dock)
    await app.start()
    selecting = asyncio.create_task(app.select_route("dock_settings", (PARENT,)))
    try:
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        owner = fakes.docks[0]
        await bounded(owner.start_entered.wait())
        app.mark_topology_stale()
        retired = app.snapshot
        owner.start_release.set()
        with pytest.raises(CandidateRouteRetiredError):
            await bounded(selecting)
        assert app.snapshot is retired
        assert not fakes.active and owner.stop_count == 1
        assert owner.port.factory.calls == 0
        assert (await app.select_route("direct", (direct_parent(),))).status == "available"
    finally:
        fakes.unblock_all()
        await asyncio.gather(selecting, return_exceptions=True)
        await app.stop()


async def test_cancelling_selection_does_not_abandon_partial_start_or_allow_a_second_owner() -> (
    None
):
    fakes = Factories()
    fakes.next_start_blocked = True
    app = CandidateApplication(fakes.make_direct, fakes.make_dock)
    await app.start()
    selecting = asyncio.create_task(app.select_route("dock_settings", (PARENT,)))
    stopper: asyncio.Task[None] | None = None
    try:
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        owner = fakes.docks[0]
        await bounded(owner.start_entered.wait())
        selecting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await bounded(selecting)
        with pytest.raises(CandidateRouteBusyError):
            await app.select_route("direct", (direct_parent(),))
        stopper = asyncio.create_task(app.stop())
        await asyncio.sleep(0)
        assert not stopper.done()
        owner.start_release.set()
        await bounded(stopper)
        assert not fakes.active and not fakes.direct
        assert owner.stop_count == 1 and app.snapshot.status == "absent"
    finally:
        fakes.unblock_all()
        await asyncio.gather(selecting, *((stopper,) if stopper else ()), return_exceptions=True)
        await app.stop()


@pytest.mark.parametrize(
    "error", [RuntimeError("NAGATEST private startup"), asyncio.CancelledError()]
)
async def test_failed_startup_is_joined_and_clean_rollback_allows_a_fresh_explicit_request(
    error: BaseException,
) -> None:
    fakes = Factories()
    fakes.next_start_error = error
    app = CandidateApplication(fakes.make_direct, fakes.make_dock)
    await app.start()
    try:
        with pytest.raises(CandidateRouteError):
            await app.select_route("direct", (direct_parent(),))
        assert not fakes.active and fakes.direct[0].stop_count == 1
        assert (await app.select_route("dock_settings", (PARENT,))).status == "available"
    finally:
        await app.stop()


async def test_cancelling_stop_does_not_cancel_owned_source_cleanup() -> None:
    fakes = Factories()
    app = CandidateApplication(fakes.make_direct, fakes.make_dock)
    await app.start()
    await app.select_route("dock_settings", (PARENT,))
    owner = fakes.docks[0]
    owner.block_stop = True
    first = asyncio.create_task(app.stop())
    try:
        await bounded(owner.stop_entered.wait())
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await bounded(first)
        second = asyncio.create_task(app.stop())
        await asyncio.sleep(0)
        assert not second.done()
        owner.stop_release.set()
        await bounded(second)
        assert owner.stop_count == 1 and not fakes.active
    finally:
        fakes.unblock_all()
        await asyncio.gather(first, return_exceptions=True)
        await app.stop()


async def test_late_polling_completion_cannot_publish_after_explicit_route_replacement() -> None:
    fakes = Factories()
    app = CandidateApplication(fakes.make_direct, fakes.make_dock)
    await app.start()
    await app.select_route("dock_settings", (PARENT,))
    owner = fakes.docks[0]
    owner.port.block_method = "write"
    write = asyncio.create_task(app.write_polling(8000))
    switch: asyncio.Task[object] | None = None
    try:
        await entered(owner.port.entered)
        switch = asyncio.create_task(app.select_route("direct", (direct_parent(),)))
        await bounded(owner.stop_entered.wait())
        assert not fakes.direct
        owner.port.release.set()
        with pytest.raises(CandidateRouteRetiredError):
            await bounded(write)
        current = await bounded(switch)
        assert app.snapshot is current and app.snapshot.route == "direct"
        assert owner.port.client.handle.calls == []
    finally:
        fakes.unblock_all()
        await asyncio.gather(write, *((switch,) if switch else ()), return_exceptions=True)
        await app.stop()


async def test_event_during_cleanup_prevents_stale_destination_construction() -> None:
    fakes = Factories()
    app = CandidateApplication(fakes.make_direct, fakes.make_dock)
    await app.start()
    await app.select_route("direct", (direct_parent(),))
    source = fakes.direct[0]
    source.block_stop = True
    switch = asyncio.create_task(app.select_route("dock_settings", (PARENT,)))
    try:
        await bounded(source.stop_entered.wait())
        app.mark_topology_stale()
        retired = app.snapshot
        source.stop_release.set()
        with pytest.raises(CandidateRouteRetiredError):
            await bounded(switch)
        assert app.snapshot is retired and not fakes.docks and not fakes.active
    finally:
        fakes.unblock_all()
        await asyncio.gather(switch, return_exceptions=True)
        await app.stop()
