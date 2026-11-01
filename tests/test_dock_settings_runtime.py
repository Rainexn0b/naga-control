"""Settings readiness is independent of mode/remapping, with explicit-only I/O."""

import asyncio
from threading import get_ident
from typing import cast

import pytest
from dock_runtime_fakes import ControlledPort, finish
from dock_settings_fakes import PARENT, direct_connection

from naga_control.ports.dock_settings import MissingDockIntentError, UnsupportedDockPollRateError
from naga_control.service.dock_settings_runtime import DockSettingsRuntime
from naga_control.service.hardware_worker import (
    HardwareTopologyStaleError,
    HardwareWorkerClosedError,
)


async def test_start_and_snapshot_are_inert_until_explicit_selection() -> None:
    port = ControlledPort()
    runtime = DockSettingsRuntime(port)
    assert runtime.snapshot.status == "absent" and port.calls == []
    await runtime.start()
    await runtime.start()
    try:
        await asyncio.sleep(0)
        assert port.calls == [] and port.factory.calls == 0
        with pytest.raises(HardwareTopologyStaleError):
            await runtime.read_polling()
        selected = await runtime.rescan((PARENT,))
        assert selected.settings_available and selected.polling is None
        assert not selected.remapping_supported and not selected.device_mode_control
        assert port.calls == ["rescan"] and port.client.handle.calls == []
        for _ in range(3):
            await asyncio.sleep(0)
            assert runtime.snapshot is selected
        assert port.calls == ["rescan"]
    finally:
        await finish(runtime, port)


async def test_all_native_operations_and_close_share_one_non_event_loop_thread() -> None:
    port = ControlledPort()
    runtime = DockSettingsRuntime(port)
    await runtime.start()
    try:
        await runtime.rescan((PARENT,))
        await runtime.read_polling()
        await runtime.write_polling(8000)
        await runtime.get_polling_state()
        restored = await runtime.restore_polling()
        assert restored.polling is not None and restored.polling.observed == 8000
        assert runtime.snapshot is restored
        await runtime.stop()
        assert port.calls == ["rescan", "read", "write", "state", "restore", "close"]
        assert len(set(port.threads)) == 1 and port.threads[0] != get_ident()
        assert runtime.snapshot.status == "absent"
    finally:
        await finish(runtime, port)


async def test_reconnect_selects_only_and_never_restores_or_applies_a_default() -> None:
    port = ControlledPort()
    runtime = DockSettingsRuntime(port)
    await runtime.start()
    try:
        await runtime.rescan((PARENT,))
        await runtime.write_polling(8000)
        count = len(port.client.handle.calls)
        runtime.mark_topology_stale()
        assert runtime.snapshot.status == "unavailable" and runtime.snapshot.polling is None
        for operation in (runtime.read_polling, runtime.get_polling_state, runtime.restore_polling):
            with pytest.raises(HardwareTopologyStaleError):
                await operation()
        assert (await runtime.rescan((PARENT,))).polling is None
        assert len(port.client.handle.calls) == count
        assert (await runtime.get_polling_state()).polling is not None
        assert [name for name, _, _ in port.client.handle.calls] == ["write", "state"]
        assert port.factory.calls == 2
    finally:
        await finish(runtime, port)


async def test_availability_error_retains_intent_but_state_query_cannot_restore_readiness() -> None:
    port = ControlledPort()
    runtime = DockSettingsRuntime(port)
    await runtime.start()
    try:
        await runtime.rescan((PARENT,))
        await runtime.write_polling(8000)
        port.client.metadata_error = RuntimeError("private unknown route")
        assert (await runtime.read_polling()).status == "unavailable"
        before = port.client.metadata_reads
        pending = await runtime.get_polling_state()
        assert pending.status == "unavailable" and pending.polling is not None
        assert pending.polling.requested == 8000
        assert port.client.metadata_reads == before
        assert port.factory.calls == 1
        port.client.metadata_error = None
        assert (await runtime.read_polling()).settings_available
    finally:
        await finish(runtime, port)


async def test_unsupported_write_and_missing_restore_intent_do_not_destroy_valid_readiness() -> (
    None
):
    port = ControlledPort()
    port.client.rates = [125, 500, 1000]
    runtime = DockSettingsRuntime(port)
    await runtime.start()
    try:
        selected = await runtime.rescan((PARENT,))
        with pytest.raises(UnsupportedDockPollRateError):
            await runtime.write_polling(8000)
        assert runtime.snapshot is selected
        with pytest.raises(UnsupportedDockPollRateError):
            await runtime.restore_polling()
        assert runtime.snapshot is selected
        port.client.rates = [125, 500, 1000, 2000, 4000, 8000]
        selected = await runtime.rescan((PARENT,))
        with pytest.raises(MissingDockIntentError):
            await runtime.restore_polling()
        assert runtime.snapshot is selected
        assert all(method not in {"write", "restore"} for method, _, _ in port.client.handle.calls)
    finally:
        await finish(runtime, port)


@pytest.mark.parametrize("rate", [True, False, 0, 3000, "8000", 8000.0, None])
async def test_invalid_request_is_rejected_before_queueing_or_metadata(rate: object) -> None:
    port = ControlledPort()
    runtime = DockSettingsRuntime(port)
    await runtime.start()
    try:
        await runtime.rescan((PARENT,))
        with pytest.raises(ValueError):
            await runtime.write_polling(cast(int, rate))
        assert port.calls == ["rescan"] and port.client.handle.calls == []
    finally:
        await finish(runtime, port)


@pytest.mark.parametrize("queue_size", [True, False, 0, -1, 1.0, "16"])
def test_queue_bound_cannot_be_disabled_or_coerced(queue_size: object) -> None:
    with pytest.raises(ValueError):
        DockSettingsRuntime(ControlledPort(), queue_size=cast(int, queue_size))


async def test_ambiguous_complete_topology_never_selects_a_client_or_creates_input() -> None:
    port = ControlledPort()
    runtime = DockSettingsRuntime(port)
    await runtime.start()
    try:
        state = await runtime.rescan((PARENT, direct_connection("wired")))
        assert state.status == "transport_conflict"
        assert not state.remapping_supported and not state.device_mode_control
        assert port.factory.calls == 0 and port.client.handle.calls == []
    finally:
        await finish(runtime, port)


async def test_operations_before_start_and_after_stop_are_closed() -> None:
    port = ControlledPort()
    runtime = DockSettingsRuntime(port)
    with pytest.raises(HardwareWorkerClosedError):
        await runtime.rescan((PARENT,))
    await runtime.stop()
    for operation in (
        runtime.start,
        runtime.read_polling,
        runtime.get_polling_state,
        runtime.restore_polling,
    ):
        with pytest.raises(HardwareWorkerClosedError):
            await operation()
    assert port.calls == ["close"]


async def test_runtime_cannot_be_reused_from_another_event_loop() -> None:
    port = ControlledPort()
    runtime = DockSettingsRuntime(port)
    await runtime.start()
    try:
        await runtime.rescan((PARENT,))
        with pytest.raises(RuntimeError, match="another event loop"):
            await asyncio.to_thread(asyncio.run, runtime.write_polling(8000))
        assert port.calls == ["rescan"] and port.client.handle.calls == []
    finally:
        await finish(runtime, port)
