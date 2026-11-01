"""Bounded admission, stale completions, cancellation and explicit recovery."""

import asyncio
import traceback
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from typing import cast

import pytest
from dock_runtime_fakes import ControlledPort, bounded, entered, finish
from dock_settings_fakes import PARENT, Client

from naga_control.domain.dock_settings import DockPollingSnapshot
from naga_control.service.dock_settings_runtime import (
    DockSettingsOperationError,
    DockSettingsRuntime,
)
from naga_control.service.hardware_worker import (
    HardwareQueueFullError,
    HardwareTopologyStaleError,
    StaleHardwareOperationError,
)


async def test_queue_bound_includes_cancelled_inflight_work_until_native_completion() -> None:
    port = ControlledPort()
    runtime = DockSettingsRuntime(port, queue_size=1)
    await runtime.start()
    await runtime.rescan((PARENT,))
    port.block_method = "read"
    active = asyncio.create_task(runtime.read_polling())
    queued: asyncio.Task[DockPollingSnapshot] | None = None
    try:
        await entered(port.entered)
        active.cancel()
        with pytest.raises(asyncio.CancelledError):
            await bounded(active)
        assert runtime.snapshot.status == "unavailable" and runtime.snapshot.polling is None
        queued = asyncio.create_task(runtime.write_polling(8000))
        await asyncio.sleep(0)
        with pytest.raises(HardwareQueueFullError):
            await runtime.read_polling()
        assert port.calls == ["rescan", "read"]
        port.release.set()
        assert (await bounded(queued)).settings_available
        assert port.calls == ["rescan", "read", "write"]
    finally:
        await finish(runtime, port, active, *((queued,) if queued else ()))


async def test_cancelled_queued_mutation_never_dispatches_or_silently_retries() -> None:
    port = ControlledPort()
    runtime = DockSettingsRuntime(port, queue_size=1)
    await runtime.start()
    await runtime.rescan((PARENT,))
    port.block_method = "read"
    active = asyncio.create_task(runtime.read_polling())
    queued: asyncio.Task[DockPollingSnapshot] | None = None
    try:
        await entered(port.entered)
        queued = asyncio.create_task(runtime.write_polling(8000))
        await asyncio.sleep(0)
        queued.cancel()
        with pytest.raises(asyncio.CancelledError):
            await bounded(queued)
        with pytest.raises(HardwareQueueFullError):
            await runtime.restore_polling()
        port.release.set()
        await bounded(active)
        await bounded(runtime.get_polling_state())
        assert port.calls == ["rescan", "read", "state"]
        assert all(method != "write" for method, _, _ in port.client.handle.calls)
    finally:
        await finish(runtime, port, active, *((queued,) if queued else ()))


async def test_bursts_of_explicit_rescans_supersede_old_requests_without_growing_the_queue() -> (
    None
):
    port = ControlledPort()
    runtime = DockSettingsRuntime(port, queue_size=1)
    await runtime.start()
    await runtime.rescan((PARENT,))
    port.block_method = "read"
    active = asyncio.create_task(runtime.read_polling())
    rescans: list[asyncio.Task[DockPollingSnapshot]] = []
    try:
        await entered(port.entered)
        for _ in range(25):
            rescans.append(asyncio.create_task(runtime.rescan((PARENT,))))
            await asyncio.sleep(0)
        assert port.calls == ["rescan", "read"]
        port.release.set()
        with pytest.raises(StaleHardwareOperationError):
            await bounded(active)
        results = await bounded(asyncio.gather(*rescans, return_exceptions=True))
        assert all(isinstance(result, StaleHardwareOperationError) for result in results[:-1])
        assert isinstance(results[-1], DockPollingSnapshot) and results[-1].settings_available
        assert runtime.snapshot is results[-1]
        assert port.calls == ["rescan", "read", "rescan"]
    finally:
        await finish(runtime, port, active, *rescans)


@pytest.mark.parametrize("method", ["read", "state", "write", "restore"])
@pytest.mark.parametrize("fails", [False, True])
async def test_lifecycle_fence_rejects_queued_work_and_late_success_or_failure(
    method: str,
    fails: bool,
) -> None:
    port = ControlledPort()
    runtime = DockSettingsRuntime(port)
    await runtime.start()
    await runtime.rescan((PARENT,))
    port.block_method = "read"
    if fails:
        port.errors["read"] = RuntimeError("NAGATEST /sys/devices/usb/test-dock private failure")
    active = asyncio.create_task(runtime.read_polling())
    queued: asyncio.Task[DockPollingSnapshot] | None = None
    replacement: asyncio.Task[DockPollingSnapshot] | None = None
    try:
        await entered(port.entered)
        operation = {
            "read": runtime.read_polling,
            "state": runtime.get_polling_state,
            "write": lambda: runtime.write_polling(8000),
            "restore": runtime.restore_polling,
        }[method]
        queued = asyncio.create_task(operation())
        await asyncio.sleep(0)
        runtime.mark_topology_stale()
        retired = runtime.snapshot
        with pytest.raises(StaleHardwareOperationError):
            await bounded(queued)
        assert port.calls == ["rescan", "read"]
        assert not active.done()
        replacement = asyncio.create_task(runtime.rescan((PARENT,)))
        port.release.set()
        with pytest.raises(StaleHardwareOperationError) as raised:
            await bounded(active)
        public = "".join(traceback.format_exception(raised.value))
        assert "NAGATEST" not in public and "/sys/" not in public
        current = await bounded(replacement)
        assert current.generation > retired.generation and current.polling is None
        assert runtime.snapshot is current
        assert port.calls == ["rescan", "read", "rescan"]
    finally:
        await finish(
            runtime,
            port,
            active,
            *((queued,) if queued else ()),
            *((replacement,) if replacement else ()),
        )


async def test_retired_selection_cannot_reopen_settings_or_publish_a_new_binding() -> None:
    port = ControlledPort()
    port.block_method = "rescan"
    runtime = DockSettingsRuntime(port)
    await runtime.start()
    active = asyncio.create_task(runtime.rescan((PARENT,)))
    try:
        await entered(port.entered)
        runtime.mark_topology_stale()
        retired = runtime.snapshot
        port.release.set()
        with pytest.raises(StaleHardwareOperationError):
            await bounded(active)
        assert runtime.snapshot is retired
        with pytest.raises(HardwareTopologyStaleError):
            await runtime.write_polling(8000)
        assert port.client.handle.calls == []
        assert (await runtime.rescan((PARENT,))).settings_available
    finally:
        await finish(runtime, port, active)


async def test_retirement_after_executor_dispatch_but_before_start_prevents_backend_io() -> None:
    port = ControlledPort()
    runtime = DockSettingsRuntime(port)
    await runtime.start()
    await runtime.rescan((PARENT,))
    executor = cast(ThreadPoolExecutor, getattr(runtime, "_executor", None))
    occupied, release = Event(), Event()

    def occupy() -> None:
        occupied.set()
        assert release.wait(8)

    blocker = asyncio.get_running_loop().run_in_executor(executor, occupy)
    active: asyncio.Task[DockPollingSnapshot] | None = None
    try:
        await entered(occupied)
        active = asyncio.create_task(runtime.read_polling())
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        runtime.mark_topology_stale()
        release.set()
        await bounded(blocker)
        with pytest.raises(StaleHardwareOperationError):
            await bounded(active)
        assert port.calls == ["rescan"]
    finally:
        release.set()
        await bounded(blocker)
        await finish(runtime, port, *((active,) if active else ()))


async def test_daemon_replacement_with_identical_metadata_requires_explicit_selection() -> None:
    port = ControlledPort()
    old = port.client
    runtime = DockSettingsRuntime(port)
    await runtime.start()
    first = await runtime.rescan((PARENT,))
    port.block_method = "read"
    active = asyncio.create_task(runtime.read_polling())
    try:
        await entered(port.entered)
        runtime.mark_topology_stale()
        new = Client()
        port.factory.clients = (new,)
        port.release.set()
        with pytest.raises(StaleHardwareOperationError):
            await bounded(active)
        assert port.factory.calls == 1 and new.handle.calls == []
        current = await runtime.rescan((PARENT,))
        assert current.generation > first.generation
        assert current.registration_generation == first.registration_generation
        await runtime.write_polling(8000)
        assert new.handle.calls == [("write", "mouse_poll_rate", (8000,))]
        assert old.handle.calls == []
    finally:
        await finish(runtime, port, active)


async def test_cancelled_native_write_may_finish_but_cannot_publish_or_recover_via_state() -> None:
    port = ControlledPort()
    runtime = DockSettingsRuntime(port)
    await runtime.start()
    await runtime.rescan((PARENT,))
    port.block_method = "write"
    active = asyncio.create_task(runtime.write_polling(8000))
    try:
        await entered(port.entered)
        active.cancel()
        with pytest.raises(asyncio.CancelledError):
            await bounded(active)
        port.release.set()
        pending = await runtime.get_polling_state()
        assert pending.status == "unavailable" and pending.polling is not None
        assert pending.polling.requested == 8000
        assert [name for name, _, _ in port.client.handle.calls] == ["write", "state"]
        assert (await runtime.read_polling()).settings_available
        assert port.factory.calls == 1
    finally:
        await finish(runtime, port, active)


@pytest.mark.parametrize("malformed", [False, True])
async def test_unexpected_failure_is_redacted_settles_waiters_and_does_not_kill_worker(
    malformed: bool,
) -> None:
    class BrokenResult(ControlledPort):
        def read_polling(self) -> DockPollingSnapshot:
            if malformed:
                return cast(DockPollingSnapshot, None)
            return super().read_polling()

    port = BrokenResult()
    port.errors["read"] = RuntimeError("NAGATEST /sys/devices/usb/test-dock private detail")
    runtime = DockSettingsRuntime(port)
    await runtime.start()
    try:
        await runtime.rescan((PARENT,))
        with pytest.raises(DockSettingsOperationError) as raised:
            await bounded(runtime.read_polling())
        public = "".join(traceback.format_exception(raised.value))
        assert "NAGATEST" not in public and "/sys/" not in public
        assert runtime.snapshot.polling is None and not runtime.snapshot.settings_available
        assert not (await runtime.get_polling_state()).settings_available
        assert port.factory.calls == 1
        assert (await runtime.write_polling(1000)).settings_available
    finally:
        await finish(runtime, port)
