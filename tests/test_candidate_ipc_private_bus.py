"""Real private D-Bus protocol, with every hardware/input/topology boundary fake."""

import asyncio
import json
import select
import shutil
import subprocess
from collections.abc import Callable, Iterator
from importlib import import_module
from pathlib import Path
from typing import Protocol, cast

import pytest
from candidate_ipc_fakes import Setup
from dbus_next.constants import NameFlag
from dock_runtime_fakes import bounded
from private_bus_temp_fakes import private_temp_directory

from naga_control.config.candidate_polling import dump_candidate_polling
from naga_control.domain.candidate_polling import (
    CandidateControlError,
    CandidatePollingConfiguration,
)
from naga_control.ipc.candidate_server import CandidateSessionHost
from naga_control.ipc.candidate_service import (
    CANDIDATE_INTERFACE,
    CANDIDATE_OBJECT_PATH,
    CandidateControlInterface,
)
from naga_control.ipc.service import BUS_NAME


class Calls(Protocol):
    async def call_get_snapshot(self) -> str: ...
    async def call_select_route(self, generation: int, route: str) -> str: ...
    async def call_apply_polling_configuration(self, generation: int, document: str) -> str: ...
    async def call_get_polling_configuration(self) -> str: ...
    async def call_prepare_shutdown(self) -> None: ...
    async def call_exit(self) -> None: ...


class Proxy(Protocol):
    def get_interface(self, name: str) -> Calls: ...


class Bus(Protocol):
    async def connect(self) -> "Bus": ...
    async def request_name(self, name: str, flags: NameFlag) -> object: ...
    async def release_name(self, name: str) -> object: ...
    def export(self, path: str, interface: CandidateControlInterface) -> None: ...
    async def wait_for_disconnect(self) -> None: ...
    def disconnect(self) -> None: ...
    async def introspect(self, name: str, path: str) -> object: ...
    def get_proxy_object(self, name: str, path: str, introspection: object) -> Proxy: ...


@pytest.fixture
def private_address() -> Iterator[str]:
    executable = shutil.which("dbus-daemon")
    if executable is None:
        pytest.skip("private protocol test requires dbus-daemon")
    with private_temp_directory("naga-ipc-") as directory:
        process = subprocess.Popen(
            [
                executable,
                "--session",
                "--nofork",
                "--print-address=1",
                "--address=unix:path=" + str(Path(directory) / "bus"),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            assert process.stdout is not None
            assert select.select([process.stdout], [], [], 3)[0], "private broker did not start"
            address = process.stdout.readline().strip()
            assert address.startswith("unix:path=" + str(directory))
            yield address
        finally:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
            if process.stdout is not None:
                process.stdout.close()
            if process.stderr is not None:
                process.stderr.close()


@pytest.mark.integration
async def test_private_bus_candidate_rpcs_reach_only_fake_hardware_and_cleanly_exit(
    private_address: str,
) -> None:
    factory = cast(Callable[..., Bus], import_module("dbus_next.aio").MessageBus)
    server, client = factory(bus_address=private_address), factory(bus_address=private_address)
    fake = Setup()

    async def connect() -> Bus:
        return await server.connect()

    host = CandidateSessionHost(fake.control, bus_factory=connect, fences_factory=fake.make_fences)
    stop = asyncio.Event()
    run = asyncio.create_task(host.run(stop))
    try:
        await bounded(fake.fences.started.wait())
        await client.connect()
        tree = await client.introspect(BUS_NAME, CANDIDATE_OBJECT_PATH)
        calls = client.get_proxy_object(BUS_NAME, CANDIDATE_OBJECT_PATH, tree).get_interface(
            CANDIDATE_INTERFACE
        )
        initial = json.loads(await calls.call_get_snapshot())
        assert initial["route"] is None and fake.discover_calls == 0
        selected = json.loads(await calls.call_select_route(initial["generation"], "dock_settings"))
        generation = selected["generation"]
        assert selected["dock"]["polling"] is None
        text = await calls.call_apply_polling_configuration(
            generation, dump_candidate_polling(CandidatePollingConfiguration(8000))
        )
        assert "NAGATEST" not in text and "/sys/" not in text
        state = json.loads(text)
        assert state["dock"]["polling"]["requested"] == state["dock"]["polling"]["observed"] == 8000
        assert "requested = 8000" in await calls.call_get_polling_configuration()
        await calls.call_prepare_shutdown()
        await calls.call_exit()
        await bounded(run)
        assert fake.control.snapshot.status == "absent"
        assert fake.discover_calls == 1
    finally:
        fake.unblock()
        stop.set()
        await asyncio.gather(run, return_exceptions=True)
        client.disconnect()


@pytest.mark.integration
async def test_private_bus_incumbent_name_prevents_second_host_start(private_address: str) -> None:
    factory = cast(Callable[..., Bus], import_module("dbus_next.aio").MessageBus)
    first_bus, second_bus = (
        factory(bus_address=private_address),
        factory(bus_address=private_address),
    )
    first, second = Setup(), Setup()

    async def connect_first() -> Bus:
        return await first_bus.connect()

    async def connect_second() -> Bus:
        return await second_bus.connect()

    first_host = CandidateSessionHost(
        first.control, bus_factory=connect_first, fences_factory=first.make_fences
    )
    second_host = CandidateSessionHost(
        second.control, bus_factory=connect_second, fences_factory=second.make_fences
    )
    stopped = asyncio.Event()
    run = asyncio.create_task(first_host.run(stopped))
    try:
        await bounded(first.fences.started.wait())
        with pytest.raises(CandidateControlError):
            await bounded(second_host.run())
        assert second.discover_calls == 0 and second.factories.events == []
        assert not second.fences.started.is_set()
        assert not run.done() and first.discover_calls == 0
    finally:
        stopped.set()
        await asyncio.gather(run, return_exceptions=True)
