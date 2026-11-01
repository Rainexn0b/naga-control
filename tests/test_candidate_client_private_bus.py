"""Actual typed client on an activation-free broker; all service owners are fake."""

import asyncio
from collections.abc import Callable
from importlib import import_module
from typing import cast

import pytest
from candidate_client_bus_fakes import ClientBus
from candidate_client_bus_fakes import candidate_address as candidate_address
from candidate_ipc_fakes import Setup
from dock_runtime_fakes import bounded

from naga_control.config.candidate_polling import dump_candidate_polling
from naga_control.domain.candidate_polling import CandidatePollingConfiguration
from naga_control.ipc.candidate_client import CandidateClientError, connect_candidate_client
from naga_control.ipc.candidate_server import CandidateSessionHost


def bus(address: str) -> ClientBus:
    factory = cast(Callable[..., ClientBus], import_module("dbus_next.aio").MessageBus)
    return factory(bus_address=address)


@pytest.mark.integration
async def test_typed_client_private_bus_roundtrip_remains_fake_and_explicit(
    candidate_address: str,
) -> None:
    server, client = bus(candidate_address), bus(candidate_address)
    fake = Setup()
    host = CandidateSessionHost(
        fake.control, bus_factory=server.connect, fences_factory=fake.make_fences
    )
    stopped = asyncio.Event()
    run = asyncio.create_task(host.run(stopped))
    try:
        await bounded(fake.fences.started.wait())
        await client.connect()
        typed = await connect_candidate_client(client)
        initial = await typed.snapshot()
        assert initial.generation == 0 and fake.discover_calls == 0
        selected = await typed.select_route(initial.generation, "dock_settings")
        state = await typed.apply_configuration(
            selected.generation, dump_candidate_polling(CandidatePollingConfiguration(8000))
        )
        assert state.dock is not None and state.dock.polling is not None
        assert state.dock.polling.requested == state.dock.polling.observed == 8000
        assert "requested = 8000" in await typed.configuration_document()
        await typed.read_polling(selected.generation)
        await typed.get_polling_state(selected.generation)
        await typed.restore_polling(selected.generation)
        await typed.prepare_shutdown()
        await typed.exit()
        await bounded(run)
    finally:
        stopped.set()
        fake.unblock()
        await asyncio.gather(run, return_exceptions=True)
        client.disconnect()


@pytest.mark.integration
async def test_absent_candidate_owner_is_not_activated_or_replaced_by_legacy_interface(
    candidate_address: str,
) -> None:
    client = bus(candidate_address)
    try:
        await client.connect()
        with pytest.raises(CandidateClientError) as raised:
            await connect_candidate_client(client)
        assert raised.value.kind == "Unavailable"
    finally:
        client.disconnect()


@pytest.mark.integration
async def test_old_client_cannot_follow_replacement_owner_even_when_generation_resets(
    candidate_address: str,
) -> None:
    first_bus, second_bus, client = (
        bus(candidate_address),
        bus(candidate_address),
        bus(candidate_address),
    )
    first, second = Setup(), Setup()
    first_host = CandidateSessionHost(
        first.control, bus_factory=first_bus.connect, fences_factory=first.make_fences
    )
    second_host = CandidateSessionHost(
        second.control, bus_factory=second_bus.connect, fences_factory=second.make_fences
    )
    stop_first, stop_second = asyncio.Event(), asyncio.Event()
    run_first = asyncio.create_task(first_host.run(stop_first))
    run_second: asyncio.Task[None] | None = None
    try:
        await bounded(first.fences.started.wait())
        await client.connect()
        old = await connect_candidate_client(client)
        assert (await old.snapshot()).generation == 0
        stop_first.set()
        await bounded(run_first)
        run_second = asyncio.create_task(second_host.run(stop_second))
        await bounded(second.fences.started.wait())
        with pytest.raises(CandidateClientError):
            await old.select_route(0, "dock_settings")
        assert second.discover_calls == 0 and not second.factories.events
        fresh = await connect_candidate_client(client)
        assert (await fresh.snapshot()).generation == 0
        assert second.discover_calls == 0
    finally:
        stop_first.set()
        stop_second.set()
        await asyncio.gather(
            run_first, *((run_second,) if run_second else ()), return_exceptions=True
        )
        client.disconnect()
        if run_second is None:
            await second.control.stop()
