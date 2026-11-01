"""Separate real runner processes/native transports on owned private brokers."""

import asyncio
import signal

import pytest
from candidate_client_bus_fakes import candidate_address as candidate_address
from candidate_runner_subprocess import Child
from test_candidate_native_private_bus import native_session as native_session

from naga_control.gui.candidate_connection import CandidateGuiConnector
from naga_control.ipc.candidate_gui_bus import CandidateGuiBuses
from naga_control.ipc.candidate_native_bus import CandidateNativeBuses
from naga_control.ipc.candidate_preflight import candidate_process_preflight


async def verify_snapshot(address: str) -> None:
    native = CandidateNativeBuses(address=address, candidate=True)
    buses = CandidateGuiBuses(candidate_process_preflight(address), connect=native.connect)
    connector = CandidateGuiConnector(bus_factory=buses.open)
    try:
        connection = await connector.open(lambda: None)
        view = await connection.client.snapshot()
        assert view.route is None and view.status == "absent"
    finally:
        await connector.close()
        await buses.close()
        await native.close()


@pytest.mark.integration
@pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGTERM])
def test_real_gui_signal_joins_native_worker_but_keeps_separate_service_alive(
    native_session: str, number: signal.Signals
) -> None:
    service = Child("service", "native", address=native_session)
    gui: Child | None = None
    try:
        assert service.stage("ready")["handlers_owned"]
        asyncio.run(verify_snapshot(native_session))  # Confirm the actual IPC admission gate.
        gui = Child("gui", "native", address=native_session)
        assert gui.stage("ready")["handlers_owned"]
        gui.command("connect")
        gui.stage("connected")
        gui.send(number)
        result = gui.finish()
        assert result["code"] == 0 and result["transports"] == 1
        assert service.process.poll() is None
        asyncio.run(verify_snapshot(native_session))
        service.send(signal.SIGTERM)
        result = service.finish()
        assert result["code"] == 0 and result["transports"] == 2
        assert result["inventory"] == 0 and result["native_calls"] == []
    finally:
        if gui is not None:
            gui.close()
        service.close()


@pytest.mark.integration
def test_real_native_close_failure_retains_runner_and_os_leases(
    native_session: str,
) -> None:
    service = Child("service", "native-fail", address=native_session)
    try:
        service.stage("ready")
        asyncio.run(verify_snapshot(native_session))
        service.send(signal.SIGTERM)
        assert service.stage("quarantine")["handlers_owned"]
        service.send(signal.SIGTERM)
        service.send(signal.SIGINT)
        service.command("inspect")
        state = service.stage("inspect")
        assert state["quarantined"] and not state["closed"] and state["handlers_owned"]
    finally:
        service.close()  # Only owned synthetic child; no hardware/session process is killed.
