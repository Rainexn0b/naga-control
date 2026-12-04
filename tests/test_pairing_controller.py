import asyncio
from dataclasses import replace

import pytest
from pairing_fakes import PairingFake

from naga_control.application.pairing import PairingController, PairingModel
from naga_control.domain.dock_pairing import PairingError, PairingState


def owner() -> tuple[PairingController, PairingFake]:
    port = PairingFake()
    return PairingController(PairingModel(), port), port


async def results(controller: PairingController) -> None:
    await controller.connect()
    await controller.request(controller.model.view.token, "refresh")
    await controller.request(controller.model.view.token, "scan", acknowledged=True)


async def test_construction_connect_and_show_state_never_scan_implicitly() -> None:
    controller, port = owner()
    assert port.calls == []
    await controller.connect()
    assert port.calls == [("connect", False)]
    assert controller.model.view.state == PairingState(17, 0, "uninitialized")
    assert not controller.can_pair(controller.model.view.token)
    await controller.close()
    assert port.calls == [("connect", False)] and port.closes == 1


async def test_explicit_selection_isolation_ack_and_current_owned_scan_are_required() -> None:
    controller, port = owner()
    await results(controller)
    token = controller.model.view.token
    assert controller.can_pair(token)
    for ack, selected in ((False, True), (True, False), (1, True), (True, 1)):
        with pytest.raises(PairingError):
            await controller.request(token, "pair", acknowledged=ack, selected=selected)  # type: ignore[arg-type]
    assert [name for name, _ in port.calls] == ["connect", "refresh", "scan"]
    await controller.request(token, "pair", acknowledged=True, selected=True)
    state = controller.model.view.state
    assert state is not None and state.phase == "verified" and state.identity_generation == 31
    assert "NAGATEST" not in repr(state)
    await controller.close()


async def test_foreign_results_and_verified_state_require_fresh_reconciliation() -> None:
    for state in (
        PairingState(17, 2, "results", candidates=(0xE8,)),
        PairingState(17, 3, "verified", identity_generation=31, serial="NAGATEST"),
    ):
        controller, port = owner()
        port.state = state
        await controller.connect()
        shown = controller.model.view.state
        assert shown is not None and shown.phase == "uncertain" and shown.serial == ""
        assert not controller.can_pair(controller.model.view.token)
        with pytest.raises(PairingError):
            await controller.request(controller.model.view.token, "scan", acknowledged=True)
        await controller.request(controller.model.view.token, "reconcile")
        assert controller.model.view.state is not None
        assert controller.model.view.state.phase == "idle"
        await controller.close()


async def test_explicit_status_cannot_adopt_another_clients_scan_or_verification() -> None:
    controller, port = owner()
    await controller.connect()
    await controller.request(controller.model.view.token, "refresh")
    port.state = PairingState(17, 8, "verified", identity_generation=90, serial="OTHERTEST")
    await controller.request(controller.model.view.token, "status")
    assert controller.model.view.state is not None
    assert (
        controller.model.view.state.phase == "uncertain"
        and controller.model.view.state.serial == ""
    )
    await controller.close()


async def test_failure_has_fixed_error_and_no_query_retry_or_implicit_reconcile() -> None:
    controller, port = owner()
    await results(controller)
    port.failure = RuntimeError("PRIVATE_SERIAL /sys/private")
    await controller.request(controller.model.view.token, "pair", acknowledged=True, selected=True)
    assert controller.model.view.message == "Dock pairing: Unavailable"
    assert [name for name, _ in port.calls] == ["connect", "refresh", "scan", "pair"]
    port.failure = None
    port.state = PairingState(17, 3, "verified", identity_generation=31, serial="NAGATEST")
    await controller.request(controller.model.view.token, "status")
    assert controller.model.view.state is not None and controller.model.view.state.serial == ""
    assert not controller.can_pair(controller.model.view.token)
    await controller.close()


async def test_cancel_during_pair_suppresses_even_a_late_verified_result() -> None:
    controller, port = owner()
    await results(controller)
    port.block = "pair"
    port.release.clear()
    operation = asyncio.create_task(
        controller.request(
            controller.model.view.token,
            "pair",
            acknowledged=True,
            selected=True,
        )
    )
    await port.entered.wait()
    assert controller.model.view.working
    await controller.cancel()
    assert controller.model.view.state is not None
    assert controller.model.view.state.phase == "uncertain"
    port.release.set()
    await operation
    assert (
        controller.model.view.state.phase == "uncertain"
        and controller.model.view.state.serial == ""
    )
    assert not controller.can_pair(controller.model.view.token)
    await controller.close()


async def test_retirement_during_connection_discards_late_initial_snapshot() -> None:
    controller, port = owner()
    port.block = "connect"
    port.release.clear()
    connecting = asyncio.create_task(controller.connect())
    await port.entered.wait()
    controller.invalidate()
    port.release.set()
    await connecting
    assert not controller.model.view.connected and controller.model.view.state is None
    await controller.close()


async def test_close_is_query_free_retains_entered_work_and_is_completion_owned() -> None:
    controller, port = owner()
    await results(controller)
    port.block = "pair"
    port.release.clear()
    operation = asyncio.create_task(
        controller.request(
            controller.model.view.token,
            "pair",
            acknowledged=True,
            selected=True,
        )
    )
    await port.entered.wait()
    before = list(port.calls)
    closing = asyncio.create_task(controller.close())
    await asyncio.sleep(0)
    assert port.retired and port.closes == 0 and not closing.done()
    closing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await closing
    port.release.set()
    await operation
    await controller.close()
    assert port.calls == before and port.closes == 1
    assert controller.model.view.closing and controller.model.view.state is None


async def test_stale_displayed_token_never_selects_a_replacement_operation() -> None:
    controller, port = owner()
    await results(controller)
    token = controller.model.view.token
    with pytest.raises(PairingError):
        await controller.request(
            replace(token, operation=0), "pair", acknowledged=True, selected=True
        )
    assert len(port.calls) == 3
    await controller.close()
