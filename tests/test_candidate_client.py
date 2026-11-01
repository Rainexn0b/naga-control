"""Typed Candidate1 client, fixed errors and existing-owner-only proxy binding."""

import asyncio
import json
import traceback
from typing import cast

import pytest
from candidate_gui_fakes import GuiHarness, LocalCalls
from dbus_next.constants import MessageType
from dbus_next.errors import DBusError
from dbus_next.message import Message

from naga_control.config.candidate_polling import dump_candidate_polling, parse_candidate_polling
from naga_control.domain.candidate_polling import CandidatePollingConfiguration
from naga_control.ipc.candidate_client import CandidateClientError, connect_candidate_client
from naga_control.ipc.candidate_service import (
    CANDIDATE_INTERFACE,
    CANDIDATE_OBJECT_PATH,
    ERROR_PREFIX,
)


async def test_real_exported_roundtrip_and_lifecycle_methods_are_explicit_only() -> None:
    h = GuiHarness()
    await h.start()
    try:
        initial = await h.client.snapshot()
        assert h.fake.discover_calls == 0
        selected = await h.client.select_route(initial.generation, "dock_settings")
        assert selected.dock is not None and selected.dock.polling is None
        assert parse_candidate_polling(await h.client.configuration_document()).requested is None
        for rate in (125, 500, 1000, 2000, 4000, 8000):
            state = await h.client.apply_configuration(
                selected.generation, dump_candidate_polling(CandidatePollingConfiguration(rate))
            )
            assert state.dock is not None and state.dock.polling is not None
            assert state.dock.polling.requested == state.dock.polling.observed == rate
        await h.client.read_polling(selected.generation)
        await h.client.get_polling_state(selected.generation)
        await h.client.restore_polling(selected.generation)
        await h.client.prepare_shutdown()
        await h.client.exit()
        assert h.run is not None
        await h.run
    finally:
        await h.finish()


@pytest.mark.parametrize(
    "kind",
    [
        "Busy",
        "StaleGeneration",
        "NotSupported",
        "NotReady",
        "InvalidConfiguration",
        "Unavailable",
        "Unexpected",
    ],
)
async def test_errors_are_fixed_and_drop_backend_traceback_context(kind: str) -> None:
    h = GuiHarness()
    h.calls.error = DBusError(ERROR_PREFIX + "." + kind, "NAGATEST /sys/private backend")
    try:
        with pytest.raises(CandidateClientError) as raised:
            await h.client.snapshot()
        assert raised.value.kind == ("Unavailable" if kind == "Unexpected" else kind)
        assert "NAGATEST" not in "".join(traceback.format_exception(raised.value))
        assert len(h.calls.calls) == 1
    finally:
        await h.finish()


@pytest.mark.parametrize("generation", [True, False, -1, 2**64, "0", 0.0, None])
async def test_invalid_generations_never_reach_proxy(generation: object) -> None:
    h = GuiHarness()
    try:
        with pytest.raises(CandidateClientError) as raised:
            await h.client.read_polling(cast(int, generation))
        assert raised.value.kind == "InvalidConfiguration" and h.calls.calls == []
    finally:
        await h.finish()


@pytest.mark.parametrize(
    "document", ["schema_version=1\n[polling]", "invalid", "serial='NAGATEST'", "#" * 4097]
)
async def test_invalid_apply_document_never_calls_proxy(document: str) -> None:
    h = GuiHarness()
    try:
        with pytest.raises(CandidateClientError):
            await h.client.apply_configuration(0, document)
        assert not h.calls.calls
    finally:
        await h.finish()


async def test_invalid_snapshot_response_is_not_an_apply_ack() -> None:
    h = GuiHarness()
    h.calls.override = json.dumps({"serial": "NAGATEST"})
    try:
        with pytest.raises(CandidateClientError) as raised:
            await h.client.snapshot()
        assert raised.value.kind == "InvalidResponse"
    finally:
        await h.finish()


async def test_export_is_canonical_requested_only_not_untrusted_comments_or_formatting() -> None:
    h = GuiHarness()
    h.calls.override = "schema_version=1\n[polling]\nrequested=8000 # NAGATEST /sys/private\n"
    try:
        document = await h.client.configuration_document()
        assert "NAGATEST" not in document and "/sys/" not in document
        assert parse_candidate_polling(document).requested == 8000
    finally:
        await h.finish()


async def test_cancelled_client_call_does_not_retry_or_translate_cancellation() -> None:
    h = GuiHarness()
    h.calls.block = "GetSnapshot"
    task = asyncio.create_task(h.client.snapshot())
    try:
        await h.calls.entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert len(h.calls.calls) == 1
    finally:
        h.calls.release.set()
        await asyncio.gather(task, return_exceptions=True)
        await h.finish()


class ProxyBus:
    def __init__(self, calls: LocalCalls) -> None:
        self.calls = calls
        self.owners: list[str | None] = [":1.7", ":1.7"]
        self.lookups = 0
        self.targets: list[tuple[str, str]] = []

    async def call(self, message: Message) -> Message:
        assert message.destination == "org.freedesktop.DBus" and message.member == "GetNameOwner"
        self.lookups += 1
        owner = self.owners.pop(0)
        if owner is None:
            return Message(
                message_type=MessageType.ERROR,
                reply_serial=1,
                error_name="org.freedesktop.DBus.Error.NameHasNoOwner",
                signature="s",
                body=["private"],
            )
        return Message(
            message_type=MessageType.METHOD_RETURN, reply_serial=1, signature="s", body=[owner]
        )

    async def introspect(self, name: str, path: str) -> object:
        self.targets.append((name, path))
        return object()

    def get_proxy_object(self, name: str, path: str, introspection: object) -> "ProxyBus":
        assert (name, path) == (":1.7", CANDIDATE_OBJECT_PATH)
        return self

    def get_interface(self, name: str) -> LocalCalls:
        assert name == CANDIDATE_INTERFACE
        return self.calls


async def test_proxy_is_pinned_to_unique_owner_and_connection_performs_no_application_calls() -> (
    None
):
    h = GuiHarness()
    try:
        bus = ProxyBus(h.calls)
        await connect_candidate_client(bus)
        assert bus.lookups == 2 and bus.targets == [(":1.7", CANDIDATE_OBJECT_PATH)]
        assert not h.calls.calls
    finally:
        await h.finish()


@pytest.mark.parametrize("owners", [[None], ["org.nagacontrol.Service1"], [":1.7", ":1.8"]])
async def test_absent_non_unique_or_changed_owner_fails_without_activation_or_fallback(
    owners: list[str | None],
) -> None:
    h = GuiHarness()
    try:
        bus = ProxyBus(h.calls)
        bus.owners = list(owners)
        with pytest.raises(CandidateClientError):
            await connect_candidate_client(bus)
        assert not h.calls.calls
    finally:
        await h.finish()
