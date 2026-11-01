"""Verified connections are fresh, one-broker, one-user and cancellation-safe."""

import asyncio
import traceback

import pytest
from candidate_lifecycle_fakes import no_lifecycle_loop_errors as no_lifecycle_loop_errors
from candidate_startup_fakes import ADDRESS, Startup
from candidate_startup_fakes import candidate_process as candidate_process
from dock_runtime_fakes import bounded

from naga_control.ipc.candidate_preflight import (
    CandidateStartupCleanupError,
    CandidateStartupError,
    candidate_process_preflight,
)
from naga_control.ipc.candidate_startup_bus import CandidateStartupConnections
from naga_control.ipc.service import BUS_NAME


def connections(h: Startup) -> CandidateStartupConnections:
    return CandidateStartupConnections(
        candidate_process_preflight(ADDRESS), connect=h.connect, stop_event=asyncio.Event()
    )


async def test_two_fresh_buses_verify_daemon_self_and_broker_before_transfer(
    candidate_process: None,
) -> None:
    h = Startup()
    owner = connections(h)
    try:
        first = await owner.open("host")
        second = await owner.open("watch")
        assert first is not second and h.addresses == [ADDRESS, ADDRESS]
        assert h.buses[0].calls == [
            ("GetConnectionUnixUser", "org.freedesktop.DBus"),
            ("GetConnectionUnixUser", ":1.40"),
            ("GetId", ""),
        ]
        with pytest.raises(CandidateStartupError):
            await owner.open("host")
    finally:
        await owner.close()
        await h.finish()
    assert [bus.disconnects for bus in h.buses] == [1, 1]
    assert [bus.cancelled_waiters for bus in h.buses] == [0, 0]


@pytest.mark.parametrize(
    "field,value",
    [
        ("broker_uid", 0),
        ("credential_uid", 1001),
        ("credential_uid", True),
        ("reply_sender", ":1.7"),
        ("identity_signature", "t"),
        ("broker", "bad"),
        ("unique_name", None),
        ("unique_name", "org.razer"),
    ],
)
async def test_bad_credentials_or_connection_identity_are_closed_before_transfer(
    candidate_process: None, field: str, value: object
) -> None:
    h = Startup()
    setattr(h.buses[0], field, value)
    owner = connections(h)
    try:
        with pytest.raises(CandidateStartupError):
            await owner.open("host")
        assert h.buses[0].disconnects == 1 and not h.buses[0].host.trace.count("export")
    finally:
        await owner.close()
        await h.finish()


@pytest.mark.parametrize("same_raw", [False, True])
async def test_reused_connection_or_replacement_broker_cannot_become_watch(
    candidate_process: None, same_raw: bool
) -> None:
    h = Startup()
    if same_raw:
        h.buses[1] = h.buses[0]
    else:
        h.buses[1].broker = "b" * 32
    owner = connections(h)
    try:
        await owner.open("host")
        with pytest.raises(CandidateStartupError):
            await owner.open("watch")
        assert h.buses[0].disconnects == 0  # Never disconnect a borrowed/aliased host.
        if not same_raw:
            assert h.buses[1].disconnects == 1
    finally:
        await owner.close()
        await h.finish()


async def test_cancelled_host_waiter_does_not_cancel_native_disconnect_future(
    candidate_process: None,
) -> None:
    h = Startup()
    owner = connections(h)
    first = await owner.open("host")
    waiter = asyncio.create_task(first.wait_for_disconnect())
    try:
        await asyncio.sleep(0)
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter
        assert h.buses[0].cancelled_waiters == 0 and not h.buses[0].lost.is_set()
    finally:
        await owner.close()
        await h.finish()


async def test_cancelled_acquisition_joins_late_transfer_then_disconnect(
    candidate_process: None,
) -> None:
    h = Startup()
    h.block_connect = 0
    owner = connections(h)
    opening = asyncio.create_task(owner.open("host"))
    try:
        await bounded(h.connect_entered[0].wait())
        opening.cancel()
        await asyncio.sleep(0)
        opening.cancel()
        await asyncio.sleep(0)
        assert not opening.done()
        h.connect_release[0].set()
        with pytest.raises(asyncio.CancelledError):
            await bounded(opening)
        assert h.buses[0].disconnects == 1
    finally:
        h.connect_release[0].set()
        await asyncio.gather(opening, return_exceptions=True)
        await owner.close()
        await h.finish()


async def test_failed_acquisition_cleanup_retains_exact_one_shot_failure(
    candidate_process: None,
) -> None:
    h = Startup()
    h.buses[0].broker_uid = 0
    h.buses[0].disconnect_error = RuntimeError("NAGATEST /sys/private cleanup")
    owner = connections(h)
    try:
        with pytest.raises(CandidateStartupCleanupError) as first:
            await owner.open("host")
        with pytest.raises(CandidateStartupCleanupError) as close_first:
            await owner.close()
        with pytest.raises(CandidateStartupCleanupError) as close_second:
            await owner.close()
        assert close_first.value is close_second.value
        with pytest.raises(CandidateStartupError):
            await owner.open("host")
        assert h.buses[0].disconnects == 1
        assert "NAGATEST" not in "".join(traceback.format_exception(first.value))
    finally:
        await h.finish()


async def test_close_joins_pending_factory_and_blocks_fresh_admission(
    candidate_process: None,
) -> None:
    h = Startup()
    h.block_connect = 0
    owner = connections(h)
    opened = asyncio.create_task(owner.open("host"))
    await bounded(h.connect_entered[0].wait())
    closed = asyncio.create_task(owner.close())
    try:
        await asyncio.sleep(0)
        assert not closed.done()
        with pytest.raises(CandidateStartupError):
            await owner.open("watch")
        h.connect_release[0].set()
        await bounded(closed)
        with pytest.raises(CandidateStartupError):
            await bounded(opened)
        assert h.buses[0].disconnects == 1
    finally:
        h.connect_release[0].set()
        await asyncio.gather(opened, closed, return_exceptions=True)
        await owner.close()
        await h.finish()


async def test_confirmed_transport_loss_never_flushes_name_or_disconnects_again(
    candidate_process: None,
) -> None:
    h = Startup()
    owner = connections(h)
    try:
        first = await owner.open("host")
        h.buses[0].disconnect()
        await bounded(first.wait_for_disconnect())
        before = list(h.buses[0].trace)
        with pytest.raises(CandidateStartupError):
            await first.release_name(BUS_NAME)
        await first.close()
        assert h.buses[0].trace == before and h.buses[0].disconnects == 1
    finally:
        await owner.close()
        await h.finish()


async def test_stop_during_factory_prevents_late_successful_transfer(
    candidate_process: None,
) -> None:
    h = Startup()
    h.block_connect = 0
    stopped = asyncio.Event()
    owner = CandidateStartupConnections(
        candidate_process_preflight(ADDRESS), connect=h.connect, stop_event=stopped
    )
    opened = asyncio.create_task(owner.open("host"))
    try:
        await bounded(h.connect_entered[0].wait())
        stopped.set()
        h.connect_release[0].set()
        with pytest.raises(CandidateStartupError):
            await bounded(opened)
        assert h.buses[0].disconnects == 1
    finally:
        h.connect_release[0].set()
        await asyncio.gather(opened, return_exceptions=True)
        await owner.close()
        await h.finish()
