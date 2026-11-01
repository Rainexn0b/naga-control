# SPDX-License-Identifier: GPL-2.0-or-later
"""Real-producer/real-consumer handover interop on a private bus."""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import Iterator

import pytest
from dbus_next.aio.message_bus import MessageBus
from dbus_next.constants import MessageType
from transport_handover_fakes import (
    FakeCleanupOwner,
    bounded,
    capture_loop_errors,
    reset_ids,
)
from transport_handover_interop_fakes import (
    call_message,
    clean_harness,
    default_setup,
    harness,
    raw_consumer,
    require_producer_root,
    wired_id,
)

from naga_control.adapters.openrazer.transport_handover_client import (
    connect_transport_handover,
    outcome_request,
)
from naga_control.application.transport_handover import TransportHandoverCoordinator
from naga_control.domain.transport_handover import (
    INTERFACE,
    SCHEMA_VERSION,
    SERVER_NAME,
    BeginRequest,
    CompleteRequest,
    HandoverError,
)

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _ids() -> Iterator[None]:
    reset_ids()
    yield


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for var in (
        "DBUS_SESSION_BUS_ADDRESS",
        "DBUS_SYSTEM_BUS_ADDRESS",
        "DBUS_STARTER_ADDRESS",
        "DBUS_STARTER_BUS_TYPE",
    ):
        monkeypatch.delenv(var, raising=False)
    yield


async def test_happy_owned_noop_replay() -> None:
    root = require_producer_root()
    bus, producer = harness(default_setup(published="hyperspeed"), root)
    try:
        with capture_loop_errors() as records:
            client = await bounded(connect_transport_handover(bus.address))
            try:
                snap = await bounded(client.get_snapshot())
                assert len(snap.routes) == 2 and snap.published is not None
                before = producer.ledger()
                assert before["drain_calls"] == 0 and before["provisional_calls"] == 0
                cleanup = FakeCleanupOwner()
                coordinator = TransportHandoverCoordinator(client, cleanup)
                try:
                    outcome = await bounded(coordinator.transfer())
                    assert outcome is not None and outcome.status == "owned"
                    assert outcome.remapping_ready is False and outcome.lease_id is not None
                    assert cleanup.fence_calls == 1 and len(cleanup.stops) == 1
                    assert cleanup.held_outputs == set() and cleanup.grabs == set()
                    after = producer.ledger()
                    assert after["ledger"] == [
                        "provider-drain",
                        "retire-unpublish",
                        "target-reverify",
                        "single-activate",
                        "publish",
                    ]
                    fresh = await bounded(client.get_snapshot())
                    assert (
                        fresh.published is not None and fresh.published.lease_id == outcome.lease_id
                    )
                    assert fresh.published.route_id == wired_id(fresh)
                    assert await bounded(coordinator.transfer()) is None
                    ticket = outcome_request(outcome.ticket)
                    assert (await bounded(client.get_outcome(ticket))).status == "owned"
                    assert (await bounded(client.abort(ticket))).status == "owned"
                    from naga_control.domain.transport_handover import CompleteRequest as _CR

                    dup = await bounded(
                        client.complete(
                            _CR(
                                schema_version=SCHEMA_VERSION,
                                ticket=outcome.ticket,
                                source_lease_id=outcome.source_lease_id,
                                cleanup_complete=True,
                            )
                        )
                    )
                    assert dup.status == "owned" and dup.lease_id == outcome.lease_id
                    assert producer.ledger()["publish_calls"] == after["publish_calls"]  # type: ignore[index]
                finally:
                    with contextlib.suppress(HandoverError):
                        await coordinator.close()
            finally:
                await client.close()
        assert records == [] and producer.ledger()["pending"] is None
    finally:
        clean_harness(bus, producer)


async def test_unauthorized_denied_before_work() -> None:
    root = require_producer_root()
    bus, producer = harness(default_setup(published="hyperspeed"), root)
    try:
        with capture_loop_errors() as records:
            intruder = MessageBus(bus_address=bus.address)
            await bounded(intruder.connect())
            try:
                raw = call_message(SERVER_NAME, "GetSnapshot", [], "")
                reply = await bounded(intruder.call(raw))
                assert reply is not None and reply.message_type is MessageType.ERROR
                assert reply.error_name == INTERFACE + ".Error.Unauthorized"
                ledger = producer.ledger()
                assert ledger["drain_calls"] == 0 and ledger["publish_calls"] == 0
                assert ledger["rpc"]["get_snapshot"] == 0  # type: ignore[index]
            finally:
                intruder.disconnect()
        assert records == []
    finally:
        clean_harness(bus, producer)


async def test_malformed_rejected() -> None:
    root = require_producer_root()
    bus, producer = harness(default_setup(published="hyperspeed"), root)
    try:
        with capture_loop_errors() as records:
            raw_bus = await raw_consumer(bus.address)
            try:
                snap = await bounded(raw_bus.call(call_message(SERVER_NAME, "GetSnapshot", [], "")))
                assert snap is not None and snap.message_type is MessageType.METHOD_RETURN
                valid = json.loads(str(snap.body[0]))
                incarnation = str(valid["incarnation"])
                revision = int(valid["revision"])
                target = str(
                    next(r["route_id"] for r in valid["routes"] if r["transport"] == "wired")
                )
                dup = (
                    '{"incarnation":"'
                    + incarnation
                    + '","revision":'
                    + str(revision)
                    + ',"revision":'
                    + str(revision)
                    + ',"schema_version":1,'
                    + '"target_route_id":"'
                    + target
                    + '"}'
                )
                for payload in (
                    dup,
                    json.dumps(
                        {
                            "schema_version": True,
                            "incarnation": incarnation,
                            "revision": revision,
                            "target_route_id": target,
                        }
                    ),
                    json.dumps(
                        {
                            "schema_version": 1,
                            "incarnation": incarnation,
                            "revision": revision,
                            "target_route_id": target,
                            "pad": "x" * 70000,
                        }
                    ),
                ):
                    reply = await bounded(
                        raw_bus.call(call_message(SERVER_NAME, "Begin", [payload], "s"))
                    )
                    assert reply is not None and reply.message_type is MessageType.ERROR
                    assert (reply.error_name or "").endswith(".InvalidRequest")
                assert producer.ledger()["publish_calls"] == 0
            finally:
                raw_bus.disconnect()
        assert records == []
    finally:
        clean_harness(bus, producer)


async def test_stale_and_unknown_blocked() -> None:
    root = require_producer_root()
    bus, producer = harness(default_setup(published="hyperspeed"), root)
    try:
        with capture_loop_errors() as records:
            raw_bus = await raw_consumer(bus.address)
            try:
                snap_msg = await bounded(
                    raw_bus.call(call_message(SERVER_NAME, "GetSnapshot", [], ""))
                )
                assert snap_msg is not None and snap_msg.message_type is MessageType.METHOD_RETURN
                valid = json.loads(str(snap_msg.body[0]))
                incarnation = str(valid["incarnation"])
                revision = int(valid["revision"])
                target = str(
                    next(r["route_id"] for r in valid["routes"] if r["transport"] == "wired")
                )
                stale_inc = json.dumps(
                    {
                        "schema_version": 1,
                        "incarnation": "0" * 32,
                        "revision": revision,
                        "target_route_id": target,
                    }
                )
                stale_rev = json.dumps(
                    {
                        "schema_version": 1,
                        "incarnation": incarnation,
                        "revision": revision + 1,
                        "target_route_id": target,
                    }
                )
                for payload in (stale_inc, stale_rev):
                    reply = await bounded(
                        raw_bus.call(call_message(SERVER_NAME, "Begin", [payload], "s"))
                    )
                    assert reply is not None and reply.message_type is MessageType.ERROR
                    assert (reply.error_name or "").endswith(".Stale")
                wrong_src = json.dumps(
                    {
                        "schema_version": 1,
                        "ticket": "f" * 32,
                        "source_lease_id": "e" * 32,
                        "cleanup_complete": True,
                    }
                )
                reply3 = await bounded(
                    raw_bus.call(call_message(SERVER_NAME, "Complete", [wrong_src], "s"))
                )
                assert reply3 is not None and reply3.message_type is MessageType.ERROR
                unknown = json.dumps({"schema_version": 1, "ticket": "a" * 32})
                for member, body in (
                    ("Complete", [wrong_src]),
                    ("GetOutcome", [unknown]),
                    ("Abort", [unknown]),
                ):
                    reply_u = await bounded(
                        raw_bus.call(call_message(SERVER_NAME, member, body, "s"))
                    )
                    assert reply_u is not None and reply_u.message_type is MessageType.ERROR
                assert producer.ledger()["publish_calls"] == 0
                assert producer.ledger()["pending"] is None
            finally:
                raw_bus.disconnect()
        assert records == []
    finally:
        clean_harness(bus, producer)


async def test_consumer_name_loss_blocks_old_ticket() -> None:
    root = require_producer_root()
    bus, producer = harness(default_setup(published="hyperspeed"), root)
    try:
        with capture_loop_errors() as records:
            client = await bounded(connect_transport_handover(bus.address))
            snap = await bounded(client.get_snapshot())
            begin = await bounded(
                client.begin(
                    BeginRequest(
                        schema_version=SCHEMA_VERSION,
                        incarnation=snap.incarnation,
                        revision=snap.revision,
                        target_route_id=wired_id(snap),
                    )
                )
            )
            ticket, source = begin.ticket, begin.source_lease_id
            await client.close()
            await asyncio.sleep(0.5)
            assert producer.ledger()["quarantined"] is True
            client2 = await bounded(connect_transport_handover(bus.address))
            try:
                with pytest.raises(HandoverError) as caught:
                    await bounded(
                        client2.complete(
                            CompleteRequest(
                                schema_version=SCHEMA_VERSION,
                                ticket=ticket,
                                source_lease_id=source,
                                cleanup_complete=True,
                            )
                        )
                    )
                assert caught.value.kind == "Stale"
                snap2 = await bounded(client2.get_snapshot())
                with pytest.raises(HandoverError) as caught2:
                    await bounded(
                        client2.begin(
                            BeginRequest(
                                schema_version=SCHEMA_VERSION,
                                incarnation=snap2.incarnation,
                                revision=snap2.revision,
                                target_route_id=wired_id(snap2),
                            )
                        )
                    )
                assert caught2.value.kind in ("Stale", "Quarantined")
            finally:
                await client2.close()
        assert records == []
    finally:
        clean_harness(bus, producer)


async def test_peer_loss_no_publish_unrelated_kept() -> None:
    root = require_producer_root()
    bus, producer = harness(default_setup(published="hyperspeed"), root)
    try:
        with capture_loop_errors() as records:
            client = await bounded(connect_transport_handover(bus.address))
            try:
                unrelated = MessageBus(bus_address=bus.address)
                await bounded(unrelated.connect())
                try:
                    snap = await bounded(client.get_snapshot())
                    begin = await bounded(
                        client.begin(
                            BeginRequest(
                                schema_version=SCHEMA_VERSION,
                                incarnation=snap.incarnation,
                                revision=snap.revision,
                                target_route_id=wired_id(snap),
                            )
                        )
                    )
                    assert producer.ledger()["pending"] == begin.ticket
                    unrelated.disconnect()
                    await asyncio.sleep(0.3)
                    assert (await bounded(client.get_snapshot())).revision == snap.revision
                    assert client.invalid is False
                finally:
                    unrelated.disconnect()
            finally:
                await client.close()
            await asyncio.sleep(0.5)
            ledger = producer.ledger()
            assert ledger["publish_calls"] == 0 and ledger["quarantined"] is True
        assert records == []
    finally:
        clean_harness(bus, producer)


async def test_cancel_timeout_ownerloss() -> None:
    root = require_producer_root()
    bus, producer = harness(default_setup(published="hyperspeed"), root)
    try:
        with capture_loop_errors() as records:
            client = await bounded(connect_transport_handover(bus.address))
            try:
                cleanup = FakeCleanupOwner()
                cleanup.stop_gate = asyncio.Event()
                coordinator = TransportHandoverCoordinator(client, cleanup)
                task = asyncio.create_task(coordinator.transfer())
                await asyncio.sleep(0.3)
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await bounded(task, timeout=8.0)
                cleanup.stop_gate.set()
                with contextlib.suppress(HandoverError):
                    await bounded(coordinator.join(), timeout=8.0)
                assert cleanup.held_outputs == set() and cleanup.grabs == set()
                assert producer.ledger()["publish_calls"] == 0
                with pytest.raises(HandoverError):
                    await coordinator.close()
            finally:
                await client.close()
        assert records == []
    finally:
        clean_harness(bus, producer)
