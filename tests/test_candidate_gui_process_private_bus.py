"""Full Qt/worker/client embedding on isolated brokers, hardware owners fake."""

import asyncio
import os
from collections.abc import Callable
from typing import cast

import pytest
from candidate_client_bus_fakes import candidate_address as candidate_address
from candidate_gui_process_fakes import Signals
from candidate_ipc_fakes import Setup
from candidate_lifecycle_fakes import no_lifecycle_loop_errors as no_lifecycle_loop_errors
from dock_runtime_fakes import bounded
from PySide6.QtWidgets import QApplication
from test_candidate_lifecycle_private_bus import Bus, bus
from test_candidate_window import qapp as qapp

from naga_control.gui.candidate_embedding import CandidateGuiEmbedding
from naga_control.ipc.candidate_gui_bus import ConnectedCandidateGuiBus
from naga_control.ipc.candidate_server import CandidateSessionHost


async def until(qapp: QApplication, predicate: Callable[[], bool]) -> None:
    async def pump() -> None:
        while not predicate():
            qapp.processEvents()
            await asyncio.sleep(0.002)
        qapp.processEvents()

    await bounded(pump())


@pytest.mark.integration
@pytest.mark.parametrize("transport_loss", [False, True])
async def test_private_gui_embedding_owns_only_client_and_joins_native_waiters(
    candidate_address: str,
    qapp: QApplication,
    monkeypatch: pytest.MonkeyPatch,
    transport_loss: bool,
) -> None:
    if os.getuid() == 0:
        pytest.skip("real candidate GUI preflight deliberately rejects root")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", candidate_address)
    for key in ("SUDO_UID", "SUDO_USER", "PKEXEC_UID"):
        monkeypatch.delenv(key, raising=False)
    fake = Setup()
    server = bus(candidate_address)
    host = CandidateSessionHost(
        fake.control, bus_factory=server.connect, fences_factory=fake.make_fences
    )
    stopped = asyncio.Event()
    service = asyncio.create_task(host.run(stopped))
    signals = Signals()
    raw_clients: list[Bus] = []
    loops: list[asyncio.AbstractEventLoop] = []
    worker_errors: list[dict[str, object]] = []

    async def connected(address: str) -> ConnectedCandidateGuiBus:
        loop = asyncio.get_running_loop()
        loop.set_exception_handler(lambda _loop, context: worker_errors.append(context))
        loops.append(loop)
        raw = await bus(address).connect()
        raw_clients.append(raw)
        return cast(ConnectedCandidateGuiBus, raw)

    owner = CandidateGuiEmbedding(
        address=candidate_address, connect=connected, claim_signal=signals.claim, candidate=True
    )
    finished: list[bool] = []
    owner.finished.connect(finished.append)
    try:
        await bounded(fake.fences.started.wait())
        window = owner.start()
        window.show()
        assert not raw_clients and fake.discover_calls == 0
        window.connect_button.click()
        await until(qapp, lambda: owner.model.state.view is not None)
        assert fake.discover_calls == 0 and len(raw_clients) == 1
        if transport_loss:
            loops[0].call_soon_threadsafe(raw_clients[0].disconnect)
            await until(
                qapp, lambda: not owner.model.state.connected and not owner.model.state.busy
            )
            assert owner.model.state.view is None and len(raw_clients) == 1
        else:
            window.route_box.setCurrentIndex(window.route_box.findData("dock_settings"))
            window.select_button.click()
            await until(
                qapp,
                lambda: (
                    owner.model.state.view is not None and owner.model.state.view.dock is not None
                ),
            )
            assert (
                fake.discover_calls == 1 and fake.factories.docks[0].port.client.handle.calls == []
            )
        window.close()
        await until(qapp, lambda: finished == [True])
        assert not window.isVisible() and not stopped.is_set() and not service.done()
        assert worker_errors == []
        assert signals.callbacks == {} and len(raw_clients) == 1
    finally:
        owner.close()
        qapp.processEvents()
        stopped.set()
        fake.unblock()
        await bounded(service)


@pytest.mark.integration
async def test_private_absent_service_is_not_activated_by_explicit_gui_connect(
    candidate_address: str, qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    if os.getuid() == 0:
        pytest.skip("real candidate GUI preflight deliberately rejects root")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", candidate_address)
    for key in ("SUDO_UID", "SUDO_USER", "PKEXEC_UID"):
        monkeypatch.delenv(key, raising=False)
    connected_buses: list[Bus] = []
    worker_errors: list[dict[str, object]] = []

    async def connected(address: str) -> ConnectedCandidateGuiBus:
        asyncio.get_running_loop().set_exception_handler(
            lambda _loop, context: worker_errors.append(context)
        )
        raw = await bus(address).connect()
        connected_buses.append(raw)
        return cast(ConnectedCandidateGuiBus, raw)

    signals = Signals()
    owner = CandidateGuiEmbedding(
        address=candidate_address, connect=connected, claim_signal=signals.claim, candidate=True
    )
    finished: list[bool] = []
    owner.finished.connect(finished.append)
    try:
        window = owner.start()
        assert not connected_buses
        window.connect_button.click()
        await until(qapp, lambda: bool(connected_buses) and not owner.model.state.busy)
        assert owner.model.state.view is None and not owner.model.state.connected
        window.close()
        await until(qapp, lambda: finished == [True])
        assert worker_errors == [] and len(connected_buses) == 1
    finally:
        owner.close()
        qapp.processEvents()
