"""Normal singleton ownership precedes application/fence startup and RPC readiness."""

import asyncio

import pytest
from candidate_ipc_fakes import Registry, Setup, invoke
from dbus_next.constants import RequestNameReply
from dbus_next.errors import DBusError
from dock_runtime_fakes import bounded, entered

from naga_control.domain.candidate_polling import CandidateControlError
from naga_control.ipc.candidate_server import CandidateHostCleanupError


async def ready(fake: Setup) -> None:
    await bounded(fake.fences.started.wait())
    await bounded(invoke(fake.host.interface, "GetSnapshot"))


async def test_public_name_is_claimed_before_ready_and_no_discovery_is_automatic() -> None:
    fake = Setup()
    fake.bus.block_claim = True
    stop = asyncio.Event()
    run = asyncio.create_task(fake.host.run(stop))
    request = asyncio.create_task(invoke(fake.host.interface, "GetSnapshot"))
    try:
        await bounded(fake.bus.claimed.wait())
        assert fake.trace == ["connect", "export", "claim"]
        assert not fake.fences.started.is_set() and fake.discover_calls == 0
        assert not request.done()
        fake.bus.claim_release.set()
        await ready(fake)
        await bounded(request)
        assert fake.bus.registry.owner is fake.bus and fake.discover_calls == 0
        assert fake.factories.events == []
        stop.set()
        await bounded(run)
        assert (
            fake.trace.index("fences:stop")
            < fake.trace.index("release")
            < fake.trace.index("disconnect")
        )
    finally:
        fake.unblock()
        stop.set()
        await asyncio.gather(run, request, return_exceptions=True)


@pytest.mark.parametrize(
    "reply", [RequestNameReply.EXISTS, RequestNameReply.IN_QUEUE, RequestNameReply.ALREADY_OWNER]
)
async def test_non_primary_reply_never_enters_application_or_fence_start(
    reply: RequestNameReply,
) -> None:
    fake = Setup()
    fake.bus.forced_reply = reply
    with pytest.raises(CandidateControlError):
        await asyncio.wait_for(fake.host.run(), 3)
    assert not fake.fences.started.is_set() and fake.discover_calls == 0
    assert not fake.factories.events and fake.bus.disconnected


async def test_incumbent_service_is_not_replaced_or_adopted_by_another_candidate_host() -> None:
    registry = Registry()
    first, second = Setup(registry), Setup(registry)
    stop = asyncio.Event()
    run = asyncio.create_task(first.host.run(stop))
    try:
        await ready(first)
        with pytest.raises(CandidateControlError):
            await second.host.run()
        assert registry.owner is first.bus and not first.bus.disconnected
        assert not second.fences.started.is_set() and second.discover_calls == 0
        await invoke(first.host.interface, "GetSnapshot")
    finally:
        stop.set()
        await bounded(run)


@pytest.mark.parametrize("bus_loss", [False, True])
async def test_stop_or_broker_loss_during_blocked_fence_start_joins_partial_start(
    bus_loss: bool,
) -> None:
    fake = Setup()
    fake.fences.block_start = True
    stop = asyncio.Event()
    run = asyncio.create_task(fake.host.run(stop))
    request = asyncio.create_task(invoke(fake.host.interface, "GetSnapshot"))
    try:
        await bounded(fake.fences.started.wait())
        assert not request.done()
        if bus_loss:
            fake.bus.lost.set()
        else:
            stop.set()
        await bounded(run)
        with pytest.raises(DBusError):
            await bounded(request)
        assert fake.fences.closed and fake.bus.disconnected and fake.discover_calls == 0
    finally:
        fake.unblock()
        stop.set()
        await asyncio.gather(run, request, return_exceptions=True)


async def test_failed_fence_start_attempts_both_cleanup_owners_before_name_release() -> None:
    fake = Setup()
    fake.fences.start_error = RuntimeError("NAGATEST /sys/private startup")
    with pytest.raises(CandidateControlError) as raised:
        await fake.host.run()
    assert "NAGATEST" not in str(raised.value)
    assert fake.fences.closed and fake.bus.disconnected
    assert fake.trace.index("fences:stop") < fake.trace.index("release")
    assert fake.control.snapshot.status == "absent"


async def test_cancellation_during_final_bus_roundtrip_cannot_abandon_transport_cleanup() -> None:
    fake = Setup()
    fake.bus.block_release = True
    stop = asyncio.Event()
    run = asyncio.create_task(fake.host.run(stop))
    try:
        await ready(fake)
        stop.set()
        await bounded(fake.bus.release_entered.wait())
        run.cancel()
        await asyncio.sleep(0)
        assert not run.done() and not fake.bus.disconnected
        fake.bus.release_continue.set()
        with pytest.raises(asyncio.CancelledError):
            await bounded(run)
        assert fake.bus.disconnected and fake.bus.registry.owner is None
    finally:
        fake.unblock()
        stop.set()
        await asyncio.gather(run, return_exceptions=True)


async def test_failed_cleanup_blocks_exit_retains_name_and_prevents_a_new_owner() -> None:
    registry = Registry()
    fake = Setup(registry)
    stop = asyncio.Event()
    run = asyncio.create_task(fake.host.run(stop))
    try:
        await ready(fake)
        await invoke(fake.host.interface, "SelectRoute", 0, "dock_settings")
        fake.factories.docks[0].stop_error = RuntimeError("NAGATEST private failed cleanup")
        with pytest.raises(DBusError):
            await invoke(fake.host.interface, "PrepareShutdown")
        with pytest.raises(DBusError):
            await invoke(fake.host.interface, "Exit")
        assert not stop.is_set() and registry.owner is fake.bus
        stop.set()
        with pytest.raises(CandidateHostCleanupError):
            await bounded(run)
        assert not fake.bus.disconnected and registry.owner is fake.bus
        second = Setup(registry)
        with pytest.raises(CandidateControlError):
            await second.host.run()
        assert not second.factories.events and registry.owner is fake.bus
    finally:
        fake.unblock()
        stop.set()
        await asyncio.gather(run, return_exceptions=True)
        fake.bus.disconnect()  # Test-only fake quarantine release; no live bus/resources exist.


async def test_prepare_then_exit_drains_once_and_releases_the_singleton_after_ack() -> None:
    fake = Setup()
    run = asyncio.create_task(fake.host.run())
    try:
        await ready(fake)
        with pytest.raises(DBusError):
            await invoke(fake.host.interface, "Exit")
        await invoke(fake.host.interface, "PrepareShutdown")
        await invoke(fake.host.interface, "PrepareShutdown")
        assert not fake.bus.disconnected
        await invoke(fake.host.interface, "Exit")
        await bounded(run)
        assert fake.trace.count("fences:stop") == 1 and fake.bus.disconnected
    finally:
        fake.unblock()
        fake.host.interface.mark_unavailable()
        # Run is normally complete; on a red assertion use the test-owned stop event.
        if not run.done():
            run.cancel()
        await asyncio.gather(run, return_exceptions=True)


async def test_cancelled_prepare_joins_blocked_work_before_ack_or_name_release() -> None:
    fake = Setup()
    stop = asyncio.Event()
    run = asyncio.create_task(fake.host.run(stop))
    tasks: list[asyncio.Task[object]] = []
    try:
        await ready(fake)
        selected = await fake.control.select_route(0, "dock_settings")
        port = fake.factories.docks[0].port
        port.block_method = "read"
        reader = asyncio.create_task(
            invoke(fake.host.interface, "ReadPolling", selected.generation)
        )
        tasks.append(reader)
        await entered(port.entered)
        prepare = asyncio.create_task(invoke(fake.host.interface, "PrepareShutdown"))
        tasks.append(prepare)
        await bounded(fake.fences.stop_entered.wait())
        prepare.cancel()
        with pytest.raises(asyncio.CancelledError):
            await bounded(prepare)
        second = asyncio.create_task(invoke(fake.host.interface, "PrepareShutdown"))
        tasks.append(second)
        await asyncio.sleep(0)
        assert not second.done() and fake.bus.registry.owner is fake.bus
        with pytest.raises(DBusError):
            await invoke(fake.host.interface, "GetSnapshot")
        with pytest.raises(DBusError):
            await invoke(fake.host.interface, "Exit")
        port.release.set()
        await bounded(second)
        with pytest.raises(DBusError):
            await bounded(reader)
        assert port.calls.count("close") == 1 and not fake.bus.disconnected
        await invoke(fake.host.interface, "Exit")
        await bounded(run)
    finally:
        fake.unblock()
        stop.set()
        await asyncio.gather(run, *tasks, return_exceptions=True)


@pytest.mark.parametrize("fence_failure", [False, True])
async def test_cancelled_run_waits_for_blocked_fence_stop_and_still_attempts_control_cleanup(
    fence_failure: bool,
) -> None:
    fake = Setup()
    fake.fences.block_stop = True
    if fence_failure:
        fake.fences.stop_error = RuntimeError("private fence cleanup")
    stop = asyncio.Event()
    run = asyncio.create_task(fake.host.run(stop))
    try:
        await ready(fake)
        await fake.control.select_route(0, "dock_settings")
        stop.set()
        await bounded(fake.fences.stop_entered.wait())
        run.cancel()
        await asyncio.sleep(0)
        run.cancel()
        await asyncio.sleep(0)
        assert not run.done() and not fake.bus.disconnected
        fake.fences.stop_release.set()
        with pytest.raises(CandidateHostCleanupError if fence_failure else asyncio.CancelledError):
            await bounded(run)
        assert fake.control.snapshot.status == "absent"
        assert fake.factories.docks[0].stop_count == 1
        assert fake.bus.disconnected is not fence_failure
    finally:
        fake.unblock()
        stop.set()
        await asyncio.gather(run, return_exceptions=True)
        if fence_failure:
            fake.bus.disconnect()  # Fake-only quarantined connection.
