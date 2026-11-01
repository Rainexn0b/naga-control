"""Real process/startup/native ownership over synthetic transports; never hardware."""

import asyncio
from types import SimpleNamespace
from typing import cast

import pytest
from candidate_gui_process_fakes import GuiBus, Signals
from candidate_ipc_fakes import invoke
from candidate_lifecycle_fakes import no_lifecycle_loop_errors as no_lifecycle_loop_errors
from candidate_native_fakes import Transport
from candidate_startup_fakes import ADDRESS, Startup
from candidate_startup_fakes import candidate_process as candidate_process
from dock_runtime_fakes import bounded
from test_candidate_native_private_bus import until

from naga_control.application import candidate_process as module
from naga_control.application.candidate_process import CandidateServiceProcess
from naga_control.ipc import candidate_native_bus as bus_module
from naga_control.ipc.candidate_native_bus import CandidateNativeBuses
from naga_control.ipc.candidate_preflight import CandidateStartupCleanupError


def compose(
    monkeypatch: pytest.MonkeyPatch, h: Startup
) -> tuple[CandidateServiceProcess, list[Transport], Signals]:
    values = [Transport(), Transport()]
    for value, raw in zip(values, h.buses, strict=True):
        value.raw = cast(GuiBus, raw)  # Service-only structural subset, no GUI calls occur.
    available = iter(values)

    def transport() -> Transport:
        return next(available)

    signals = Signals()

    def registrar(**_kwargs: object) -> Signals:
        return signals

    def usb(**_kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(open=h.usb)

    monkeypatch.setattr(bus_module, "NativeTransport", transport)
    monkeypatch.setattr(module, "CandidateNativeSignals", registrar)
    monkeypatch.setattr(module, "CandidateNativeUsb", usb)
    return (
        CandidateServiceProcess(
            address=ADDRESS,
            application_factory=h.application,
            dispatch_signal=lambda _cb: None,
            reader_loop=h.loop,
            candidate=True,
        ),
        values,
        signals,
    )


async def test_cancelled_process_joins_late_native_acquisition_before_factory_barrier(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = Startup()
    owner, values, signals = compose(monkeypatch, h)
    values[1].block = True
    running = asyncio.create_task(owner.run())
    try:
        await bounded(values[1].entered.wait())
        running.cancel()
        await asyncio.sleep(0)
        assert not running.done() and not signals.releases
        assert h.registry.owner is h.buses[0].host
        values[1].release.set()
        with pytest.raises(asyncio.CancelledError):
            await bounded(running)
        await bounded(owner.close())
        assert h.registry.owner is None
        assert all(value.closes == [False] for value in values)
        assert all(bus.disconnects == 1 and bus.cancelled_waiters == 0 for bus in h.buses)
        assert not h.context.enumerations and not h.factories.events
    finally:
        values[1].release.set()
        owner.request_stop()
        await bounded(asyncio.gather(running, return_exceptions=True))
        await owner.close()
        await h.finish()


async def test_process_factory_barrier_never_force_disconnects_quarantined_singleton(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = Startup()
    owner, values, _signals = compose(monkeypatch, h)
    h.buses[1].disconnect_error = OSError("synthetic watch cleanup uncertainty")
    closed_factory: list[bool] = []
    original = CandidateNativeBuses.close

    async def factory_close(native: CandidateNativeBuses) -> None:
        closed_factory.append(True)
        assert h.registry.owner is h.buses[0].host
        await original(native)

    monkeypatch.setattr(CandidateNativeBuses, "close", factory_close)
    running = asyncio.create_task(owner.run())
    try:
        await bounded(values[1].entered.wait())
        interface = h.buses[0].host.interface
        assert interface is not None
        await bounded(invoke(interface, "GetSnapshot"))
        owner.request_stop()
        with pytest.raises(CandidateStartupCleanupError) as first:
            await bounded(running)
        with pytest.raises(CandidateStartupCleanupError) as second:
            await owner.close()
        assert first.value is second.value and closed_factory == [True]
        assert h.registry.owner is h.buses[0].host and h.buses[0].disconnects == 0
        assert values[0].closes == [] and h.buses[1].disconnects == 1
    finally:
        # Only release test-owned fake uncertainty; never a product recovery API.
        for bus in h.buses:
            bus.unblock()
            bus.host.disconnect()
        await bounded(asyncio.gather(running, return_exceptions=True))
        await until(lambda: all(value.closes for value in values))
        await h.finish()
