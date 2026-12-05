"""Real SIGINT/SIGTERM on isolated children; all device peers fake/private buses."""

import os
import signal
import time

import pytest
from candidate_gui_process_fakes import GuiFactory, set_fake_session_uid
from candidate_runner_subprocess import Child
from candidate_startup_fakes import ADDRESS
from candidate_startup_fakes import candidate_process as candidate_process

from naga_control.ipc import candidate_preflight
from naga_control.ipc.candidate_gui_bus import CandidateGuiBuses


@pytest.fixture(autouse=True)
def unprivileged_only() -> None:
    if os.getuid() == 0:
        pytest.skip("candidate process admission deliberately rejects root")


@pytest.mark.asyncio
async def test_fake_gui_bus_accepts_synthetic_non_1000_session_uid(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    uid = 1731
    monkeypatch.setattr(candidate_preflight.os, "getresuid", lambda: (uid, uid, uid))
    factory = GuiFactory()
    factory.on_open = lambda bus: set_fake_session_uid(bus, uid)
    session = candidate_preflight.candidate_process_preflight(ADDRESS)
    buses = CandidateGuiBuses(session, connect=factory.connect)
    try:
        await buses.open()
        assert factory.buses[0].credential_uid == factory.buses[0].broker_uid == uid
    finally:
        await buses.close()


@pytest.mark.parametrize("kind", ["service", "gui"])
@pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGTERM])
def test_real_signal_wakes_idle_runner_and_joins_clean_shutdown(
    kind: str, number: signal.Signals
) -> None:
    child = Child(kind, "normal", address=ADDRESS)
    try:
        assert child.stage("ready")["handlers_owned"]
        if kind == "gui":
            child.command("connect")
            child.stage("connected")
            records = child.records
            command = next(item for item in records if item["stage"] == "command-received")
            before = next(item for item in records if item["stage"] == "connect-before-click")
            after = next(item for item in records if item["stage"] == "connect-after-click")
            dispatched = next(item for item in records if item["stage"] == "connect-dispatched")
            bus_events = [item for item in records if item["stage"] == "fake-bus-connect"]
            connected_index = next(
                index for index, item in enumerate(records) if item["stage"] == "connected"
            )
            assert command["command"] == "connect"
            assert before["owner_present"] and before["window_present"] and before["button_enabled"]
            assert after["click_called"]
            assert records.index(dispatched) < records.index(after)
            assert any(item["result"] == "entry" for item in bus_events)
            assert any(item["result"] == "return" for item in bus_events)
            assert connected_index > records.index(after)
            assert any(
                item["stage"] == "gui-model"
                and item["connected"] is True
                and item["status"]
                in {
                    "connecting",
                    "connected",
                    "request-failed",
                    "client-not-ready",
                    "client-invalid-configuration",
                    "client-unavailable",
                    "client-invalid-response",
                    "other",
                }
                for item in records
            )
        child.send(number)
        result = child.finish()
        assert result["code"] == 0 and result["closed"] and not result["quarantined"]
    finally:
        child.close()


@pytest.mark.parametrize("kind", ["service", "gui"])
def test_idle_signal_delivery_does_not_depend_on_test_heartbeat(kind: str) -> None:
    child = Child(kind, "idle", address=ADDRESS)
    try:
        child.stage("ready")
        time.sleep(0.03)  # Enter the owned child's idle selector/Qt loop, no IPC commands.
        child.send(signal.SIGTERM)
        assert child.finish()["code"] == 0
    finally:
        child.close()


@pytest.mark.parametrize("kind", ["service", "gui"])
def test_repeated_real_signals_cannot_bypass_blocked_cleanup(kind: str) -> None:
    child = Child(kind, "closing", address=ADDRESS)
    try:
        child.stage("ready")
        child.send(signal.SIGTERM)
        assert child.stage("closing")["handlers_owned"]
        for _ in range(3):
            child.send(signal.SIGINT)
            child.send(signal.SIGTERM)
        child.command("inspect")
        state = child.stage("inspect")
        assert state["handlers_owned"] and not state["closed"]
        child.command("release")
        assert child.finish()["code"] == 0
    finally:
        child.close()


@pytest.mark.parametrize("kind", ["service", "gui"])
def test_real_signals_do_not_force_exit_failed_cleanup_quarantine(kind: str) -> None:
    child = Child(kind, "fail", address=ADDRESS)
    try:
        child.stage("ready")
        child.send(signal.SIGTERM)
        child.stage("closing")
        child.command("release")
        assert child.stage("quarantine")["handlers_owned"]
        child.send(signal.SIGTERM)
        child.send(signal.SIGINT)
        child.command("inspect")
        state = child.stage("inspect")
        assert state["quarantined"] and state["handlers_owned"] and not state["closed"]
        assert child.process.poll() is None
    finally:
        child.close()


def test_signal_during_service_startup_is_retained_until_late_startup_returns() -> None:
    child = Child("service", "startup", address=ADDRESS)
    try:
        child.stage("ready")
        child.send(signal.SIGINT)
        child.command("inspect")
        assert not child.stage("inspect")["closed"]
        child.command("release")
        assert child.finish()["code"] == 0
    finally:
        child.close()


def test_signal_during_gui_worker_startup_is_queued_until_worker_transfers() -> None:
    child = Child("gui", "startup", address=ADDRESS)
    try:
        assert child.stage("ready")["handlers_owned"]
        child.send(signal.SIGINT)
        child.send(signal.SIGTERM)
        assert child.finish()["code"] == 0
    finally:
        child.close()


@pytest.mark.parametrize("scenario", ["ghost", "loop-stop"])
def test_runner_cannot_certify_unjoined_tasks_or_unexpected_loop_stop(scenario: str) -> None:
    child = Child("service", scenario, address=ADDRESS)
    try:
        child.stage("ready")
        if scenario == "ghost":
            child.send(signal.SIGTERM)
        else:
            child.command("loop-stop")
        assert child.stage("quarantine")["handlers_owned"]
        child.command("inspect")
        state = child.stage("inspect")
        assert state["quarantined"] and not state["closed"]
    finally:
        child.close()


@pytest.mark.parametrize("kind", ["service", "gui"])
@pytest.mark.parametrize("scenario", ["incumbent-int", "incumbent-term", "runner-int"])
def test_real_incumbents_are_preserved_without_takeover(kind: str, scenario: str) -> None:
    child = Child(kind, scenario, address=ADDRESS)
    try:
        result = child.finish()
        assert result["code"] == 1 and not result["quarantined"]
    finally:
        child.close()


def test_unsolicited_qt_quit_cannot_abandon_pending_worker() -> None:
    child = Child("gui", "quit", address=ADDRESS)
    try:
        child.stage("ready")
        child.command("quit")
        child.stage("closing")
        child.command("inspect")
        pending = child.stage("inspect")
        assert not pending["closed"]
        child.command("release")
        result = child.finish()
        assert result["closed"] and not result["quarantined"]
        # Qt may cancel Quit when the window's closeEvent refuses premature exit.
        # Otherwise the runner re-enters Qt until the same cleanup proof arrives.
        assert result["code"] == (0 if pending["qt_exec_returns"] == 0 else 1)
    finally:
        child.close()
