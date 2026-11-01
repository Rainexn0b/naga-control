"""Stop fences first, drains admitted work and owns one cancellation-safe close."""

import asyncio
import traceback
from typing import cast

import pytest
from dock_runtime_fakes import ControlledPort, bounded, entered, finish
from dock_settings_fakes import PARENT

from naga_control.service.dock_settings_runtime import (
    DockSettingsCleanupError,
    DockSettingsOperationError,
    DockSettingsRuntime,
)
from naga_control.service.hardware_worker import HardwareWorkerClosedError


async def test_stop_fences_active_work_rejects_queued_mutation_and_closes_only_after_drain() -> (
    None
):
    port = ControlledPort()
    runtime = DockSettingsRuntime(port)
    await runtime.start()
    await runtime.rescan((PARENT,))
    port.block_method = "read"
    active = asyncio.create_task(runtime.read_polling())
    queued = asyncio.create_task(runtime.write_polling(8000))
    stopper: asyncio.Task[None] | None = None
    try:
        await entered(port.entered)
        stopper = asyncio.create_task(runtime.stop())
        with pytest.raises(HardwareWorkerClosedError):
            await bounded(queued)
        assert not stopper.done() and not port.close_entered.is_set()
        assert not runtime.snapshot.settings_available
        with pytest.raises(HardwareWorkerClosedError):
            await runtime.read_polling()
        port.release.set()
        with pytest.raises(HardwareWorkerClosedError):
            await bounded(active)
        await bounded(stopper)
        assert port.calls == ["rescan", "read", "close"]
        assert port.client.handle.calls == []
        assert runtime.snapshot.status == "absent"
    finally:
        await finish(runtime, port, active, queued, *((stopper,) if stopper else ()))


@pytest.mark.parametrize("started", [False, True])
@pytest.mark.parametrize("fails", [False, True])
async def test_cancelled_stop_waiters_do_not_abandon_close_and_all_later_stops_join(
    started: bool,
    fails: bool,
) -> None:
    port = ControlledPort()
    port.block_close = True
    if fails:
        port.errors["close"] = RuntimeError("NAGATEST /sys/devices/usb/test-dock private cleanup")
    runtime = DockSettingsRuntime(port)
    if started:
        await runtime.start()
    first = asyncio.create_task(runtime.stop())
    second: asyncio.Task[None] | None = None
    try:
        await entered(port.close_entered)
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await bounded(first)
        second = asyncio.create_task(runtime.stop())
        await asyncio.sleep(0)
        assert not second.done()
        with pytest.raises(HardwareWorkerClosedError):
            await runtime.start()
        port.close_release.set()
        if fails:
            with pytest.raises(DockSettingsCleanupError) as raised:
                await bounded(second)
            public = "".join(traceback.format_exception(raised.value))
            assert "NAGATEST" not in public and "/sys/" not in public
            with pytest.raises(DockSettingsCleanupError) as repeated:
                await runtime.stop()
            assert repeated.value is raised.value
            assert runtime.snapshot.status == "unavailable"
        else:
            await bounded(second)
            await runtime.stop()
            assert runtime.snapshot.status == "absent"
        assert port.calls == ["close"]
    finally:
        await finish(runtime, port, first, *((second,) if second else ()))


async def test_cancelling_stop_while_native_work_blocks_preserves_the_owned_runner() -> None:
    port = ControlledPort()
    runtime = DockSettingsRuntime(port)
    await runtime.start()
    await runtime.rescan((PARENT,))
    port.block_method = "write"
    active = asyncio.create_task(runtime.write_polling(8000))
    stopper: asyncio.Task[None] | None = None
    try:
        await entered(port.entered)
        stopper = asyncio.create_task(runtime.stop())
        await asyncio.sleep(0)
        stopper.cancel()
        with pytest.raises(asyncio.CancelledError):
            await bounded(stopper)
        assert not port.close_entered.is_set()
        port.release.set()
        with pytest.raises(HardwareWorkerClosedError):
            await bounded(active)
        await bounded(runtime.stop())
        assert port.calls == ["rescan", "write", "close"]
        assert port.client.handle.calls == []
    finally:
        await finish(runtime, port, active, *((stopper,) if stopper else ()))


async def test_invalidation_failure_is_terminal_but_does_not_prevent_owned_close() -> None:
    port = ControlledPort()
    runtime = DockSettingsRuntime(port)
    await runtime.start()
    await runtime.rescan((PARENT,))
    port.invalidate_error = RuntimeError("NAGATEST /sys/devices/usb/test-dock private fence")
    runtime.mark_topology_stale()
    assert runtime.snapshot.polling is None and not runtime.snapshot.settings_available
    try:
        with pytest.raises(DockSettingsOperationError):
            await runtime.rescan((PARENT,))
        assert port.factory.calls == 1
        with pytest.raises(DockSettingsCleanupError):
            await runtime.stop()
        assert port.calls == ["rescan", "close"]
    finally:
        await finish(runtime, port)


async def test_abandoned_stop_failure_is_observed_without_an_extra_cleanup_attempt() -> None:
    port = ControlledPort()
    port.block_close = True
    port.errors["close"] = RuntimeError("private failed cleanup")
    runtime = DockSettingsRuntime(port)
    stopper = asyncio.create_task(runtime.stop())
    try:
        await entered(port.close_entered)
        stopper.cancel()
        with pytest.raises(asyncio.CancelledError):
            await bounded(stopper)
        owned = cast(asyncio.Task[None], getattr(runtime, "_stop_task", None))
        port.close_release.set()
        await bounded(asyncio.wait({owned}))
        await asyncio.sleep(0)
        assert getattr(owned, "_log_traceback", True) is False
        with pytest.raises(DockSettingsCleanupError):
            await runtime.stop()
        assert port.calls == ["close"]
    finally:
        await finish(runtime, port, stopper)
