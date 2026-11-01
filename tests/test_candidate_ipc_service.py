"""Invoke actual exported dbus-next methods with bounded startup/readiness gates."""

import asyncio
import json
import traceback
from typing import Protocol, cast

import pytest
from candidate_ipc_fakes import Setup, invoke, methods
from candidate_route_fakes import direct_parent
from dbus_next.errors import DBusError
from dock_runtime_fakes import bounded

from naga_control.config.candidate_polling import dump_candidate_polling
from naga_control.domain.candidate_polling import CandidatePollingConfiguration
from naga_control.ipc.candidate_service import (
    CANDIDATE_INTERFACE,
    CANDIDATE_OBJECT_PATH,
    ERROR_PREFIX,
    CandidateControlInterface,
)

SIGNATURES = {
    "GetSnapshot": ("", "s"),
    "GetPollingConfiguration": ("", "s"),
    "SelectRoute": ("ts", "s"),
    "ReadPolling": ("t", "s"),
    "GetPollingState": ("t", "s"),
    "ApplyPollingConfiguration": ("ts", "s"),
    "RestorePolling": ("t", "s"),
    "PrepareShutdown": ("", ""),
    "Exit": ("", ""),
}


class WireError(Protocol):
    type: str
    text: str


def error_kind(error: DBusError) -> str:
    return cast(WireError, error).type


@pytest.mark.parametrize("name", SIGNATURES)
async def test_candidate_exported_contract_is_distinct_from_legacy_service(name: str) -> None:
    fake = Setup()
    try:
        exported = methods(fake.host.interface)
        assert set(exported) == set(SIGNATURES)
        assert (exported[name].in_signature, exported[name].out_signature) == SIGNATURES[name]
        assert fake.host.interface.name == CANDIDATE_INTERFACE == "org.nagacontrol.Candidate1"
        assert CANDIDATE_OBJECT_PATH == "/org/nagacontrol/Candidate1"
    finally:
        await fake.control.stop()


async def test_startup_waiters_are_bounded_before_readiness_or_provider_access() -> None:
    fake = Setup()
    interface = CandidateControlInterface(
        fake.control, prepare_shutdown=fake.control.stop, request_exit=lambda: None, call_limit=2
    )
    first = asyncio.create_task(invoke(interface, "GetSnapshot"))
    second = asyncio.create_task(invoke(interface, "GetPollingConfiguration"))
    try:
        await asyncio.sleep(0)
        with pytest.raises(DBusError) as raised:
            await bounded(invoke(interface, "SelectRoute", 0, "dock_settings"))
        assert error_kind(raised.value) == ERROR_PREFIX + ".Busy"
        assert fake.discover_calls == 0 and fake.factories.events == []
        assert not first.done() and not second.done()
        await fake.control.start()
        interface.mark_ready()
        assert json.loads(cast(str, await bounded(first)))["route"] is None
        assert "requested" not in cast(str, await bounded(second))
        assert fake.discover_calls == 0
    finally:
        interface.mark_unavailable()
        await asyncio.gather(first, second, return_exceptions=True)
        await fake.control.stop()


async def test_failed_startup_terminally_rejects_pending_and_future_requests() -> None:
    fake = Setup()
    pending = asyncio.create_task(invoke(fake.host.interface, "GetSnapshot"))
    await asyncio.sleep(0)
    fake.host.interface.mark_unavailable()
    fake.host.interface.mark_ready()
    try:
        for operation in (pending, invoke(fake.host.interface, "GetPollingConfiguration")):
            with pytest.raises(DBusError) as raised:
                await bounded(operation)
            assert error_kind(raised.value) == ERROR_PREFIX + ".Unavailable"
        assert fake.discover_calls == 0 and fake.factories.events == []
    finally:
        await fake.control.stop()


async def test_exported_polling_round_trip_is_requested_only_and_identity_free() -> None:
    fake = Setup()
    await fake.control.start()
    interface = fake.host.interface
    interface.mark_ready()
    try:
        initial = json.loads(cast(str, await invoke(interface, "GetSnapshot")))
        selected = json.loads(
            cast(
                str, await invoke(interface, "SelectRoute", initial["generation"], "dock_settings")
            )
        )
        generation = selected["generation"]
        assert selected["dock"]["polling"] is None
        assert (
            not selected["dock"]["remapping_supported"]
            and not selected["dock"]["device_mode_control"]
        )
        document = dump_candidate_polling(CandidatePollingConfiguration(8000))
        result_text = cast(
            str, await invoke(interface, "ApplyPollingConfiguration", generation, document)
        )
        assert (
            "NAGATEST" not in result_text
            and "DOCKTEST" not in result_text
            and "/sys/" not in result_text
        )
        result = json.loads(result_text)
        assert set(result) == {
            "schema_version",
            "generation",
            "status",
            "route",
            "error_code",
            "direct",
            "dock",
        }
        assert set(result["dock"]) == {
            "status",
            "runtime_generation",
            "registration_generation",
            "supported_poll_rates",
            "settings_available",
            "device_mode_control",
            "remapping_supported",
            "error_code",
            "polling",
        }
        assert set(result["dock"]["polling"]) == {
            "requested",
            "revision",
            "observed",
            "observation_status",
            "pending",
            "requested_persisted",
        }
        assert (
            result["dock"]["polling"]["requested"] == result["dock"]["polling"]["observed"] == 8000
        )
        await invoke(interface, "ReadPolling", generation)
        await invoke(interface, "GetPollingState", generation)
        await invoke(interface, "RestorePolling", generation)
        assert fake.discover_calls == 1
    finally:
        await fake.control.stop()


async def test_direct_snapshot_never_claims_mode_or_input_readiness() -> None:
    fake = Setup()
    fake.topology = (direct_parent(),)
    await fake.control.start()
    fake.host.interface.mark_ready()
    try:
        value = json.loads(cast(str, await invoke(fake.host.interface, "SelectRoute", 0, "direct")))
        assert value["dock"] is None
        assert value["direct"]["input_readiness"] == "not_exposed"
        assert set(value["direct"]) == {
            "status",
            "transport",
            "hardware_generation",
            "error_code",
            "poll_rate",
            "input_readiness",
        }
        assert "NAGATEST" not in str(value) and "/sys/" not in str(value)
    finally:
        await fake.control.stop()


async def test_unexpected_discovery_failure_is_fixed_and_does_not_construct_a_child() -> None:
    fake = Setup()
    fake.discovery_error = RuntimeError("NAGATEST /sys/private native discovery")
    await fake.control.start()
    fake.host.interface.mark_ready()
    try:
        with pytest.raises(DBusError) as raised:
            await invoke(fake.host.interface, "SelectRoute", 0, "dock_settings")
        assert error_kind(raised.value) == ERROR_PREFIX + ".Unavailable"
        assert str(raised.value) == "Candidate service is unavailable."
        public = "".join(traceback.format_exception(raised.value))
        assert "private native discovery" not in public and not fake.factories.events
    finally:
        await fake.control.stop()


async def test_stale_invalid_and_no_intent_errors_are_fixed_without_backend_payloads() -> None:
    fake = Setup()
    await fake.control.start()
    fake.host.interface.mark_ready()
    try:
        selected = json.loads(
            cast(str, await invoke(fake.host.interface, "SelectRoute", 0, "dock_settings"))
        )
        generation = selected["generation"]
        checks = [
            ("ReadPolling", (generation - 1,), "StaleGeneration"),
            (
                "ApplyPollingConfiguration",
                (generation, "serial='NAGATEST /sys/private'"),
                "InvalidConfiguration",
            ),
            ("RestorePolling", (generation,), "NotReady"),
        ]
        for name, arguments, kind in checks:
            with pytest.raises(DBusError) as raised:
                await invoke(fake.host.interface, name, *arguments)
            assert error_kind(raised.value) == ERROR_PREFIX + "." + kind
            public = "".join(traceback.format_exception(raised.value))
            assert "NAGATEST" not in str(raised.value) and "/sys/" not in str(raised.value)
            assert "private native" not in public
        assert all(
            method != "write" for method, _, _ in fake.factories.docks[0].port.client.handle.calls
        )
    finally:
        await fake.control.stop()
