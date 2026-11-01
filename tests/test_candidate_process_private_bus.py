"""Process service ownership over real private native transports, device peers fake."""

import asyncio
from collections.abc import Callable
from contextlib import suppress
from types import SimpleNamespace

import pytest
from candidate_client_bus_fakes import candidate_address as candidate_address
from candidate_gui_process_fakes import Signals
from candidate_lifecycle_fakes import FakeReaderLoop, FakeUsbMonitor
from candidate_lifecycle_fakes import no_lifecycle_loop_errors as no_lifecycle_loop_errors
from candidate_route_fakes import Factories
from candidate_startup_fakes import Context
from dock_runtime_fakes import bounded
from test_candidate_native_private_bus import closed, until
from test_candidate_native_private_bus import native_session as native_session
from test_candidate_native_private_bus import transports as transports

from naga_control.application import candidate_native_usb as usb_module
from naga_control.application import candidate_process as module
from naga_control.application.candidate_process import CandidateServiceProcess
from naga_control.application.candidate_routes import CandidateApplication
from naga_control.ipc.candidate_native_transport import NativeTransport
from naga_control.ipc.candidate_preflight import CandidateStartupCleanupError


@pytest.mark.integration
@pytest.mark.parametrize("failed_close", [False, True])
async def test_process_joins_native_physical_close_after_startup_consumes_transport_loss(
    native_session: str,
    transports: list[NativeTransport],
    monkeypatch: pytest.MonkeyPatch,
    failed_close: bool,
) -> None:
    context, monitor, reader = Context(), FakeUsbMonitor(), FakeReaderLoop()
    factories, signals = Factories(), Signals()

    def registrar(**_kwargs: object) -> Signals:
        return signals

    def imported(_name: str) -> SimpleNamespace:
        return SimpleNamespace(Context=lambda: context)

    def monitored(_context: object) -> FakeUsbMonitor:
        return monitor

    def dispatch(callback: Callable[[], None]) -> None:
        asyncio.get_running_loop().call_soon(callback)

    monkeypatch.setattr(module, "CandidateNativeSignals", registrar)
    monkeypatch.setattr(usb_module, "import_module", imported)
    monkeypatch.setattr(usb_module, "create_candidate_usb_monitor", monitored)
    owner = CandidateServiceProcess(
        address=native_session,
        application_factory=lambda: CandidateApplication(
            factories.make_direct, factories.make_dock
        ),
        dispatch_signal=dispatch,
        reader_loop=reader,
        candidate=True,
    )
    running = asyncio.create_task(owner.run())
    try:
        await until(lambda: monitor.calls == ["filter", "start"])
        assert len(transports) == 2
        if failed_close:
            original = transports[0].close

            def closed_but_uncertain(*, abort: bool = False) -> None:
                original(abort=abort)
                raise OSError("NAGATEST /private physical descriptor close failure")

            monkeypatch.setattr(transports[0], "close", closed_but_uncertain)
        signals.emit()
        if failed_close:
            with pytest.raises(CandidateStartupCleanupError) as first:
                await bounded(running)
            with pytest.raises(CandidateStartupCleanupError) as second:
                await bounded(owner.close())
            assert first.value is second.value
        else:
            await bounded(running)
            await bounded(owner.close())
        closed(transports)
        assert reader.removed == [73] and not context.enumerations and not factories.events
        assert not signals.callbacks
    finally:
        owner.request_stop()
        await bounded(asyncio.gather(running, return_exceptions=True))
        with suppress(CandidateStartupCleanupError):
            await bounded(owner.close())
