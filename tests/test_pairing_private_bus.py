"""Native Naga adapter/controller against actual pairing-only OpenRazer source fakes."""

import asyncio
import os
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import pytest
from candidate_client_bus_fakes import candidate_address as candidate_address
from pairing_private_fakes import Producer
from PySide6.QtWidgets import QApplication
from test_candidate_native_private_bus import native_session as native_session
from test_candidate_window import qapp as qapp

from naga_control.application.pairing import PairingModel
from naga_control.application.pairing_native import PairingNativeRuntime
from naga_control.domain.dock_pairing import PairingError, PairingTarget
from naga_control.gui.pairing_embedding import PairingGuiEmbedding


@pytest.fixture
async def producer(native_session: str, tmp_path: Path) -> AsyncIterator[Producer]:
    explicit = os.environ.get("NAGA_PAIRING_PRODUCER_SOURCE")
    if not explicit:
        pytest.skip(
            "actual producer source integration requires explicit NAGA_PAIRING_PRODUCER_SOURCE"
        )
    source = Path(explicit).resolve(strict=True)
    assert (source / "pylib/tests/integration_tests/dock_pairing_fixture.py").is_file()
    value = Producer(source, native_session, tmp_path)
    try:
        await value.start()
        yield value
    finally:
        await value.close()


def runtime(producer: Producer) -> PairingNativeRuntime:
    return PairingNativeRuntime(
        producer.address, PairingTarget(producer.owner, "DOCK123"), PairingModel()
    )


async def results(value: PairingNativeRuntime) -> None:
    controller = value.controller
    await controller.connect()
    await controller.request(controller.model.view.token, "refresh")
    await controller.request(controller.model.view.token, "scan", acknowledged=True)
    assert controller.model.view.pair_ready


@pytest.mark.integration
async def test_native_negotiation_readiness_scan_pair_and_query_free_frontend_close(
    producer: Producer,
) -> None:
    value = runtime(producer)
    try:
        assert await producer.calls() == []
        await value.controller.connect()
        assert await producer.calls() == []
        controller = value.controller
        await controller.request(controller.model.view.token, "refresh")
        await controller.request(controller.model.view.token, "scan", acknowledged=True)
        await controller.request(
            controller.model.view.token, "pair", acknowledged=True, selected=True
        )
        state = controller.model.view.state
        assert state is not None and state.phase == "verified" and state.serial == "NAGA123"
        before = await producer.calls()
        assert before.count("write:pairing_scan") == before.count("write:pairing_select") == 1
        await value.close()
        assert await producer.calls() == before
        assert await producer.call("ping") == [True]  # Closing consumer never shuts down producer.
    finally:
        await value.close()


@pytest.mark.integration
async def test_native_pending_pair_is_responsive_cancelled_and_only_explicit_reconcile_verifies(
    producer: Producer,
) -> None:
    value = runtime(producer)
    try:
        await results(value)
        controller = value.controller
        await producer.call("holdWrite")
        pending = asyncio.create_task(
            controller.request(
                controller.model.view.token,
                "pair",
                acknowledged=True,
                selected=True,
            )
        )
        assert await producer.notice() == "pairing-write-held"
        assert await producer.call("ping") == [True]
        await controller.cancel()
        await producer.call("releaseWrite")
        await pending
        await producer.call("settle")
        assert controller.model.view.state is not None
        assert (
            controller.model.view.state.phase == "uncertain"
            and controller.model.view.state.serial == ""
        )
        await controller.request(
            controller.model.view.token, "status"
        )  # Explicit cached drain check.
        assert controller.model.view.state.phase == "uncertain"
        await controller.request(controller.model.view.token, "reconcile")
        assert controller.model.view.state.phase == "verified"
        assert (await producer.calls()).count("write:pairing_select") == 1
    finally:
        await producer.call("releaseWrite")
        await value.close()


@pytest.mark.integration
async def test_native_lost_scan_ack_has_no_retry_and_reconcile_resolves_consumed_operation(
    producer: Producer,
) -> None:
    value = runtime(producer)
    try:
        controller = value.controller
        await controller.connect()
        await controller.request(controller.model.view.token, "refresh")
        await producer.call("loseNextAck")
        await controller.request(controller.model.view.token, "scan", acknowledged=True)
        await producer.call("settle")
        assert (
            controller.model.view.state is not None
            and controller.model.view.state.phase == "uncertain"
        )
        assert await producer.calls() == ["read:pairing_state", "write:pairing_scan"]
        await controller.request(controller.model.view.token, "reconcile")
        assert controller.model.view.state.phase == "idle"
        assert (await producer.calls()).count("write:pairing_scan") == 1
    finally:
        await value.close()


@pytest.mark.integration
async def test_native_lost_pair_ack_needs_reconciliation_and_never_repeats_selection(
    producer: Producer,
) -> None:
    value = runtime(producer)
    controller = value.controller
    try:
        await results(value)
        await producer.call("loseNextAck")
        await controller.request(
            controller.model.view.token, "pair", acknowledged=True, selected=True
        )
        await producer.call("settle")
        before = await producer.calls()
        assert before.count("write:pairing_select") == 1
        assert "write:pairing_reconcile" not in before
        await controller.request(controller.model.view.token, "status")
        view = controller.model.view
        assert view.state is not None and view.state.phase == "uncertain"
        assert not view.state.serial and not view.pair_ready
        with pytest.raises(PairingError, match="NotReady"):
            await controller.request(view.token, "pair", acknowledged=True, selected=True)
        assert await producer.calls() == before
        await controller.request(view.token, "reconcile")
        state = controller.model.view.state
        assert state is not None and state.phase == "verified" and state.serial == "NAGA123"
        calls = await producer.calls()
        assert calls.count("write:pairing_select") == calls.count("write:pairing_reconcile") == 1
    finally:
        await value.close()


@pytest.mark.integration
async def test_native_wired_attachment_after_scan_blocks_selection(producer: Producer) -> None:
    value = runtime(producer)
    controller = value.controller
    try:
        await results(value)
        await producer.call("attachWiredMetadata")
        await controller.request(
            controller.model.view.token, "pair", acknowledged=True, selected=True
        )
        await producer.call("settle")
        view = controller.model.view
        assert view.state is not None and view.state.phase == "uncertain"
        assert not view.pair_ready and not view.state.serial
        calls = await producer.calls()
        assert calls.count("write:pairing_scan") == 1
        assert "write:pairing_select" not in calls
    finally:
        await value.close()


@pytest.mark.integration
async def test_native_foreign_results_cannot_become_current_scan_authority(
    producer: Producer,
) -> None:
    first, second = runtime(producer), runtime(producer)
    try:
        await results(first)
        await second.controller.connect()
        state = second.controller.model.view.state
        assert state is not None and state.phase == "uncertain"
        assert not second.controller.model.view.pair_ready
    finally:
        await first.close()
        await second.close()


@pytest.mark.integration
@pytest.mark.parametrize("cancel", [False, True])
async def test_actual_offscreen_wizard_native_transport_and_producer_source_lifetime(
    producer: Producer,
    qapp: QApplication,
    cancel: bool,
) -> None:
    async def until(predicate: Callable[[], bool]) -> None:
        async with asyncio.timeout(5):
            while not predicate():
                qapp.processEvents()
                await asyncio.sleep(0.002)
            qapp.processEvents()

    owner = PairingGuiEmbedding(
        address=producer.address,
        target=PairingTarget(producer.owner, "DOCK123"),
        candidate=True,
        pairing=True,
    )
    window = owner.start()
    window.show()
    try:
        await until(window.connect_button.isEnabled)
        assert await producer.calls() == []
        window.connect_button.click()
        await until(window.refresh_button.isEnabled)
        assert await producer.calls() == []
        window.refresh_button.click()
        await until(
            lambda: window.status.text().startswith("idle") and window.refresh_button.isEnabled()
        )
        window.interruption.setChecked(True)
        window.scan_button.click()
        await until(lambda: window.candidates.count() == 1 and window.refresh_button.isEnabled())
        assert window.candidates.currentIndex() == -1 and not window.pair_button.isEnabled()
        window.candidates.setCurrentIndex(0)
        window.isolation.setChecked(True)
        if cancel:
            await producer.call("holdWrite")
        window.pair_button.click()
        if cancel:
            assert await producer.notice() == "pairing-write-held"
            await until(window.cancel_button.isEnabled)
            window.cancel_button.click()
            await until(
                lambda: (
                    owner.model.view.cancelling is False
                    and owner.model.view.state is not None
                    and owner.model.view.state.phase == "uncertain"
                )
            )
            assert await producer.call("ping") == [True]
            await producer.call("releaseWrite")
            await until(lambda: not owner.model.view.working)
            assert not owner.model.view.pair_ready and "verified" not in window.status.text()
        else:
            await until(lambda: window.status.text().startswith("verified"))
        await producer.call("settle")
        before = await producer.calls()
        owner.request_close()
        await until(lambda: owner.closed)
        assert owner.worker.joined() and not window.isVisible()
        assert await producer.calls() == before and await producer.call("ping") == [True]
    finally:
        await producer.call("releaseWrite")
        owner.request_close()
        await until(lambda: owner.closed)
