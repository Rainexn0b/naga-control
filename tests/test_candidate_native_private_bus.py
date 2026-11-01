"""Exact candidate dependency on owned private brokers; USB/settings/input fake."""

import asyncio
import io
import os
from collections.abc import Callable
from contextlib import suppress
from importlib import metadata
from pathlib import Path
from types import SimpleNamespace
from typing import Never

import pytest
from candidate_client_bus_fakes import candidate_address as candidate_address
from candidate_lifecycle_fakes import FakeReaderLoop, FakeUsbMonitor
from candidate_lifecycle_fakes import no_lifecycle_loop_errors as no_lifecycle_loop_errors
from candidate_route_fakes import Factories
from candidate_startup_fakes import Context
from dbus_next.constants import NameFlag
from dock_runtime_fakes import bounded

from naga_control.application import candidate_native_usb as usb_module
from naga_control.application.candidate_native_usb import CandidateNativeUsb
from naga_control.application.candidate_routes import CandidateApplication
from naga_control.application.candidate_startup import CandidateServiceStartup
from naga_control.config.candidate_polling import dump_candidate_polling
from naga_control.domain.candidate_polling import CandidatePollingConfiguration
from naga_control.gui.candidate_connection import CandidateGuiConnector
from naga_control.ipc import candidate_native_bus as native_module
from naga_control.ipc.candidate_gui_bus import CandidateGuiBuses
from naga_control.ipc.candidate_native_bus import CandidateNativeBuses
from naga_control.ipc.candidate_native_transport import NativeTransport, reviewed_bus_class
from naga_control.ipc.candidate_preflight import CandidateStartupError, candidate_process_preflight
from naga_control.ipc.service import BUS_NAME


@pytest.fixture
def native_session(candidate_address: str, monkeypatch: pytest.MonkeyPatch) -> str:
    if metadata.version("dbus-next") != "0.2.3+naga.candidate.1":
        pytest.skip(
            "native integration requires the verified candidate dependency, never the baseline"
        )
    if os.getuid() == 0:
        pytest.skip("native candidate admission deliberately rejects root")
    reviewed_bus_class()  # A same-version but changed payload is a failure, not a skip.
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", candidate_address)
    for name in ("SUDO_UID", "SUDO_USER", "PKEXEC_UID"):
        monkeypatch.delenv(name, raising=False)
    return candidate_address


@pytest.fixture
def transports(monkeypatch: pytest.MonkeyPatch) -> list[NativeTransport]:
    values: list[NativeTransport] = []

    def create() -> NativeTransport:
        value = NativeTransport()
        values.append(value)
        return value

    monkeypatch.setattr(native_module, "NativeTransport", create)
    return values


def closed(values: list[NativeTransport]) -> None:
    assert values
    for value in values:
        assert value.socket is not None and value.socket.fileno() == -1
        assert isinstance(value.stream, io.IOBase) and value.stream.closed


async def until(predicate: Callable[[], bool]) -> None:
    async def wait() -> None:
        while not predicate():
            await asyncio.sleep(0)

    await bounded(wait())


@pytest.mark.integration
@pytest.mark.parametrize("explicit_apply", [False, True])
async def test_native_bus_and_usb_factories_embed_without_discovery_and_gui_close_leaves_service(
    native_session: str,
    transports: list[NativeTransport],
    monkeypatch: pytest.MonkeyPatch,
    explicit_apply: bool,
) -> None:
    context, monitor, loop = Context(), FakeUsbMonitor(), FakeReaderLoop()
    factories = Factories()

    def imported(_name: str) -> SimpleNamespace:
        return SimpleNamespace(Context=lambda: context)

    def monitored(_context: object) -> FakeUsbMonitor:
        assert _context is context
        return monitor

    monkeypatch.setattr(usb_module, "import_module", imported)
    monkeypatch.setattr(usb_module, "create_candidate_usb_monitor", monitored)
    server_buses = CandidateNativeBuses(address=native_session, candidate=True)
    client_buses = CandidateNativeBuses(address=native_session, candidate=True)
    usb = CandidateNativeUsb(address=native_session, candidate=True)
    service = CandidateServiceStartup(
        address=native_session,
        connect=server_buses.connect,
        usb_factory=usb.open,
        application_factory=lambda: CandidateApplication(
            factories.make_direct, factories.make_dock
        ),
        reader_loop=loop,
        candidate=True,
    )
    gui_buses = CandidateGuiBuses(
        candidate_process_preflight(native_session), connect=client_buses.connect
    )
    connector = CandidateGuiConnector(bus_factory=gui_buses.open)
    running = asyncio.create_task(service.run())
    try:
        await until(lambda: monitor.calls == ["filter", "start"])
        connection = await bounded(connector.open(lambda: None))
        view = await bounded(connection.client.snapshot())
        assert view.status == "absent" and view.route is None
        assert not context.enumerations and not factories.events
        if explicit_apply:
            view = await connection.client.select_route(view.generation, "dock_settings")
            assert factories.docks[0].port.client.handle.calls == []
            view = await connection.client.apply_configuration(
                view.generation, dump_candidate_polling(CandidatePollingConfiguration(8000))
            )
            assert view.dock is not None and view.dock.polling is not None
            assert view.dock.polling.observed == 8000
        before_inventory, before_events = tuple(context.enumerations), tuple(factories.events)
        before_native = tuple(factories.docks[0].port.client.handle.calls) if explicit_apply else ()
        await bounded(connection.close())
        await bounded(connector.close())
        await bounded(gui_buses.close())
        await bounded(client_buses.close())
        assert not running.done() and len(transports) == 3
        assert tuple(context.enumerations) == before_inventory
        assert tuple(factories.events) == before_events  # GUI close cannot stop the service route.
        service.request_stop()
        await bounded(running)
        await bounded(service.close())
        await bounded(server_buses.close())
        closed(transports)
        assert loop.removed == [73]
        assert tuple(context.enumerations) == before_inventory
        if explicit_apply:
            assert tuple(factories.docks[0].port.client.handle.calls) == before_native
            assert tuple(factories.events) == (
                *before_events,
                "dock1:fence",
                "dock1:stop",
                "dock1:closed",
            )
        else:
            assert not factories.events
    finally:
        await connector.close()
        await gui_buses.close()
        service.request_stop()
        await bounded(asyncio.gather(running, return_exceptions=True))
        await server_buses.close()
        await client_buses.close()


@pytest.mark.integration
async def test_native_singleton_conflict_closes_attempt_before_usb_acquisition(
    native_session: str, transports: list[NativeTransport]
) -> None:
    incumbent_factory = CandidateNativeBuses(address=native_session, candidate=True)
    contender_factory = CandidateNativeBuses(address=native_session, candidate=True)
    incumbent = await incumbent_factory.connect(native_session)
    await incumbent.request_name(BUS_NAME, NameFlag.DO_NOT_QUEUE)
    factories = Factories()
    acquired: list[bool] = []

    def forbidden_usb() -> Never:
        acquired.append(True)
        raise AssertionError("Singleton conflict cannot allocate USB state")

    service = CandidateServiceStartup(
        address=native_session,
        connect=contender_factory.connect,
        usb_factory=forbidden_usb,
        application_factory=lambda: CandidateApplication(
            factories.make_direct, factories.make_dock
        ),
        candidate=True,
    )
    try:
        with pytest.raises(CandidateStartupError):
            await bounded(service.run())
        await contender_factory.close()
        assert not acquired and not factories.events
        closed(transports[1:])
        assert transports[0].socket is not None and transports[0].socket.fileno() >= 0
    finally:
        incumbent.disconnect()
        await bounded(incumbent.wait_for_disconnect())
        await incumbent_factory.close()
        await contender_factory.close()
    closed(transports)


@pytest.mark.integration
async def test_native_nonexistent_local_socket_closes_constructed_handles(
    native_session: str,
    transports: list[NativeTransport],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del native_session
    address = "unix:path=" + str(tmp_path / "absent")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", address)
    factory = CandidateNativeBuses(address=address, candidate=True)
    with pytest.raises(CandidateStartupError):
        await bounded(factory.connect(address))
    await factory.close()
    closed(transports)


@pytest.mark.integration
@pytest.mark.parametrize("phase", ["stall", "reject", "eof", "long-line", "hello-eof"])
async def test_failed_or_stalled_native_auth_has_joined_physical_rollback(
    native_session: str,
    transports: list[NativeTransport],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    phase: str,
) -> None:
    del native_session
    address = "unix:path=" + str(tmp_path / "peer")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", address)
    monkeypatch.setattr(native_module, "_CONNECT_TIMEOUT", 0.05)
    handlers: list[asyncio.Task[None]] = []
    finished = asyncio.Event()

    async def accepted(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        current = asyncio.current_task()
        assert current is not None
        handlers.append(current)
        try:
            await reader.readline()
            if phase == "eof":
                return
            if phase == "hello-eof":
                writer.write(b"OK " + b"a" * 32 + b"\r\n")
                await writer.drain()
                assert await reader.readline() == b"BEGIN\r\n"
                return
            if phase == "reject":
                writer.write(b"ERROR synthetic rejection\r\n")
                await writer.drain()
            elif phase == "long-line":
                writer.write(b"x" * 4097)
                await writer.drain()
            with suppress(ConnectionResetError):
                while await reader.read(4096):
                    pass
        finally:
            writer.close()
            with suppress(ConnectionResetError, BrokenPipeError):
                await writer.wait_closed()
            finished.set()

    server = await asyncio.start_unix_server(accepted, path=tmp_path / "peer")
    factory = CandidateNativeBuses(address=address, candidate=True)
    try:
        with pytest.raises(CandidateStartupError):
            await bounded(factory.connect(address))
        await bounded(factory.close())
        await bounded(finished.wait())
        closed(transports)
    finally:
        await factory.close()
        server.close()
        await server.wait_closed()
        await bounded(asyncio.gather(*handlers))
