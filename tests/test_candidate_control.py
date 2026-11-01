"""Generation/capability admission precedes explicit candidate hardware requests."""

import asyncio
from threading import get_ident
from typing import cast

import pytest
from candidate_ipc_fakes import Setup
from candidate_route_fakes import direct_parent
from dock_runtime_fakes import bounded, entered

from naga_control.config.candidate_polling import dump_candidate_polling, parse_candidate_polling
from naga_control.domain.candidate_polling import (
    CandidateNotReadyError,
    CandidatePollingConfiguration,
    CandidateStaleGenerationError,
    CandidateUnsupportedError,
)
from naga_control.domain.candidate_routes import CandidateRouteBusyError
from naga_control.domain.errors import ConfigValidationError
from naga_control.ports.dock_settings import UnsupportedDockPollRateError


async def test_start_and_configuration_peek_do_not_discover_or_select() -> None:
    fake = Setup()
    await fake.control.start()
    try:
        assert parse_candidate_polling(fake.control.configuration_document()).requested is None
        assert fake.discover_calls == 0 and fake.factories.events == []
        selected = await fake.control.select_route(0, "dock_settings")
        assert fake.discover_calls == 1 and fake.discover_threads[0] != get_ident()
        assert selected.dock is not None and selected.dock.polling is None
        assert fake.factories.docks[0].port.client.handle.calls == []
    finally:
        await fake.control.stop()


@pytest.mark.parametrize("rate", [125, 500, 1000, 2000, 4000, 8000])
async def test_explicit_document_apply_uses_advertisement_and_reports_separate_native_state(
    rate: int,
) -> None:
    fake = Setup()
    await fake.control.start()
    try:
        selected = await fake.control.select_route(0, "dock_settings")
        state = await fake.control.apply_configuration(
            selected.generation, dump_candidate_polling(CandidatePollingConfiguration(rate))
        )
        assert state.dock is not None and state.dock.polling is not None
        assert state.dock.polling.requested == state.dock.polling.observed == rate
        assert parse_candidate_polling(fake.control.configuration_document()).requested == rate
        assert fake.discover_calls == 1
    finally:
        await fake.control.stop()


async def test_empty_intent_and_unsupported_direct_requests_do_not_choose_a_default() -> None:
    fake = Setup()
    fake.topology = (direct_parent(),)
    await fake.control.start()
    try:
        selected = await fake.control.select_route(0, "direct")
        with pytest.raises(ConfigValidationError):
            await fake.control.apply_configuration(
                selected.generation, dump_candidate_polling(CandidatePollingConfiguration())
            )
        with pytest.raises(CandidateUnsupportedError):
            await fake.control.apply_configuration(
                selected.generation, dump_candidate_polling(CandidatePollingConfiguration(8000))
            )
        assert not fake.factories.docks
    finally:
        await fake.control.stop()


async def test_restricted_advertisement_rejects_high_rate_without_native_or_intent_mutation() -> (
    None
):
    fake = Setup(rates=[125, 500, 1000])
    await fake.control.start()
    try:
        selected = await fake.control.select_route(0, "dock_settings")
        with pytest.raises(CandidateUnsupportedError):
            await fake.control.apply_configuration(
                selected.generation, dump_candidate_polling(CandidatePollingConfiguration(8000))
            )
        assert fake.factories.docks[0].port.client.handle.calls == []
        assert parse_candidate_polling(fake.control.configuration_document()).requested is None
    finally:
        await fake.control.stop()


async def test_stale_generation_rejects_mutation_before_native_metadata() -> None:
    fake = Setup()
    await fake.control.start()
    try:
        selected = await fake.control.select_route(0, "dock_settings")
        port = fake.factories.docks[0].port
        before = port.client.metadata_reads
        with pytest.raises(CandidateStaleGenerationError):
            await fake.control.apply_configuration(
                selected.generation - 1, dump_candidate_polling(CandidatePollingConfiguration(8000))
            )
        assert port.client.metadata_reads == before and port.client.handle.calls == []
    finally:
        await fake.control.stop()


async def test_lifecycle_event_during_discovery_fences_late_topology_without_child_construction() -> (
    None
):
    fake = Setup()
    fake.block_discovery = True
    await fake.control.start()
    selected = asyncio.create_task(fake.control.select_route(0, "dock_settings"))
    try:
        await entered(fake.discovery_entered)
        fake.control.mark_topology_stale()
        with pytest.raises(CandidateRouteBusyError):
            await fake.control.select_route(fake.control.snapshot.generation, "dock_settings")
        fake.discovery_release.set()
        with pytest.raises(CandidateStaleGenerationError):
            await bounded(selected)
        assert fake.factories.events == []
    finally:
        fake.unblock()
        await asyncio.gather(selected, return_exceptions=True)
        await fake.control.stop()


async def test_cancelled_selection_and_stop_keep_blocked_discovery_owned_until_drained() -> None:
    fake = Setup()
    fake.block_discovery = True
    await fake.control.start()
    selected = asyncio.create_task(fake.control.select_route(0, "dock_settings"))
    stopper: asyncio.Task[None] | None = None
    try:
        await entered(fake.discovery_entered)
        selected.cancel()
        with pytest.raises(asyncio.CancelledError):
            await bounded(selected)
        stopper = asyncio.create_task(fake.control.stop())
        await asyncio.sleep(0)
        assert not stopper.done()
        fake.discovery_release.set()
        await bounded(stopper)
        assert not fake.factories.events
    finally:
        fake.unblock()
        await asyncio.gather(selected, *((stopper,) if stopper else ()), return_exceptions=True)
        await fake.control.stop()


async def test_cancelled_selection_cannot_construct_a_child_after_the_waiter_is_gone() -> None:
    fake = Setup()
    fake.block_discovery = True
    await fake.control.start()
    selected = asyncio.create_task(fake.control.select_route(0, "dock_settings"))
    try:
        await entered(fake.discovery_entered)
        selected.cancel()
        with pytest.raises(asyncio.CancelledError):
            await bounded(selected)
        with pytest.raises(CandidateRouteBusyError):
            await fake.control.select_route(fake.control.snapshot.generation, "dock_settings")
        fake.discovery_release.set()
        owned = fake.control._selection  # pyright: ignore[reportPrivateUsage]
        assert owned is not None
        with pytest.raises(CandidateStaleGenerationError):
            await bounded(owned)
        assert fake.factories.events == []
    finally:
        fake.unblock()
        await asyncio.gather(selected, return_exceptions=True)
        await fake.control.stop()


async def test_bookkeeping_and_toml_peeks_cannot_reenable_unknown_write_readiness() -> None:
    fake = Setup()
    await fake.control.start()
    try:
        selected = await fake.control.select_route(0, "dock_settings")
        await fake.control.apply_configuration(
            selected.generation, dump_candidate_polling(CandidatePollingConfiguration(8000))
        )
        port = fake.factories.docks[0].port
        port.client.metadata_error = RuntimeError("synthetic unavailable")
        assert (await fake.control.read_polling(selected.generation)).status == "unavailable"
        await fake.control.get_polling_state(selected.generation)
        assert parse_candidate_polling(fake.control.configuration_document()).requested == 8000
        with pytest.raises(CandidateNotReadyError):
            await fake.control.apply_configuration(
                selected.generation, dump_candidate_polling(CandidatePollingConfiguration(4000))
            )
    finally:
        await fake.control.stop()


@pytest.mark.parametrize("generation", [True, False, 0.0, "0", None, -1, 2**64])
@pytest.mark.parametrize("operation", ["select", "read", "state", "apply", "restore"])
async def test_invalid_native_generation_is_rejected_before_discovery_or_native_calls(
    generation: object, operation: str
) -> None:
    fake = Setup()
    await fake.control.start()
    try:
        selected = await fake.control.select_route(0, "dock_settings")
        port = fake.factories.docks[0].port
        before = port.client.metadata_reads
        value = cast(int, generation)
        calls = {
            "select": lambda: fake.control.select_route(value, "dock_settings"),
            "read": lambda: fake.control.read_polling(value),
            "state": lambda: fake.control.get_polling_state(value),
            "apply": lambda: fake.control.apply_configuration(
                value, dump_candidate_polling(CandidatePollingConfiguration(8000))
            ),
            "restore": lambda: fake.control.restore_polling(value),
        }
        with pytest.raises(ValueError, match="generation"):
            await calls[operation]()
        assert fake.control.snapshot == selected and fake.discover_calls == 1
        assert port.client.metadata_reads == before and port.client.handle.calls == []
    finally:
        await fake.control.stop()


async def test_loaded_native_intent_is_exported_only_after_explicit_bookkeeping_without_restore() -> (
    None
):
    fake = Setup()
    await fake.control.start()
    try:
        selected = await fake.control.select_route(0, "dock_settings")
        handle = fake.factories.docks[0].port.client.handle
        handle.response.update(
            requested=(8000,),
            revision=7,
            observed=None,
            observation_status="unknown",
            pending=True,
            requested_persisted=True,
        )
        assert parse_candidate_polling(fake.control.configuration_document()).requested is None
        state = await fake.control.get_polling_state(selected.generation)
        assert state.dock is not None and state.dock.polling is not None
        assert state.dock.polling.pending and state.dock.polling.requested_persisted
        assert state.dock.polling.observed is None and state.dock.polling.revision == 7
        assert parse_candidate_polling(fake.control.configuration_document()).requested == 8000
        assert handle.calls == [("state", "mouse_poll_rate", ())]
    finally:
        await fake.control.stop()
    assert handle.calls == [("state", "mouse_poll_rate", ())]


async def test_restricted_restore_never_uses_state_probe_to_authorize_native_restore() -> None:
    fake = Setup(rates=[125, 500, 1000])
    await fake.control.start()
    try:
        selected = await fake.control.select_route(0, "dock_settings")
        with pytest.raises(UnsupportedDockPollRateError):
            await fake.control.restore_polling(selected.generation)
        assert fake.factories.docks[0].port.client.handle.calls == []
    finally:
        await fake.control.stop()
