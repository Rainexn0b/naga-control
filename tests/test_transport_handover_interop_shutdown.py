# SPDX-License-Identifier: GPL-2.0-or-later
"""Failed/cancelled timeout and shutdown interop, fresh server per case."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Iterator
from typing import Any

import pytest
from dbus_next.constants import NameFlag, RequestNameReply
from transport_handover_fakes import (
    FakeCleanupOwner,
    bounded,
    capture_loop_errors,
    reset_ids,
)
from transport_handover_interop_fakes import (
    clean_harness,
    default_setup,
    harness,
    require_producer_root,
    wired_id,
)

from naga_control.adapters.openrazer.transport_handover_client import (
    connect_transport_handover,
    outcome_request,
)
from naga_control.application.transport_handover import TransportHandoverCoordinator
from naga_control.domain.transport_handover import (
    CONSUMER_NAME,
    SCHEMA_VERSION,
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


async def test_exporter_aclose_cancels_future() -> None:
    root = require_producer_root()
    bus, producer = harness(default_setup(published="hyperspeed"), root)
    try:
        reply = producer.command({"op": "exporter_cancel_probe"})
        probe: Any = reply.get("probe", {})
        assert reply.get("probe") is not None, reply
        # Clean barrier must NOT cancel the owned RPC future.
        assert probe.get("cancelled") is False, probe
    finally:
        clean_harness(bus, producer)


async def test_worker_stop_refuses_with_child() -> None:
    root = require_producer_root()
    bus, producer = harness(default_setup(published="hyperspeed"), root)
    try:
        reply = producer.command({"op": "worker_child_probe"})
        probe2: Any = reply.get("probe", {})
        assert probe2.get("child_alive") is True, probe2
        assert probe2.get("tracked") == 0, probe2
        # Correct barrier refuses while an owned child is alive.
        assert probe2.get("stop_raised") is True, probe2
        # No destructive hook may run before the refusal.
        assert probe2.get("destructive", []) == [], probe2
    finally:
        clean_harness(bus, producer)


async def test_heartbeat_not_blocked_by_drain_wait() -> None:
    root = require_producer_root()
    bus, producer = harness(default_setup(published="hyperspeed"), root)
    try:
        reply = producer.command({"op": "heartbeat_probe"})
        probe3: Any = reply.get("probe", {})
        # Non-blocking wait must let the heartbeat run on a tiny timeout.
        assert probe3.get("beats", 0) >= 3, probe3
    finally:
        clean_harness(bus, producer)


async def test_complete_timeout_contract_no_retry() -> None:
    root = require_producer_root()
    bus, producer = harness(default_setup(published="hyperspeed"), root)
    try:
        with capture_loop_errors() as records:
            producer.set_gate("drain", "set")
            client = await bounded(connect_transport_handover(bus.address))
            try:
                co = TransportHandoverCoordinator(client, FakeCleanupOwner(), complete_timeout=0.2)
                with pytest.raises(HandoverError):
                    await bounded(co.transfer(), timeout=8.0)
                rpc = producer.ledger()["rpc"]  # type: ignore[index]
                assert rpc["complete"] == 1 and rpc["get_outcome"] >= 1  # type: ignore[index]
                pending = producer.ledger().get("pending")
                assert pending is not None
                with pytest.raises(HandoverError):
                    await co.close()
            finally:
                await client.close()
                producer.set_gate("drain", "clear")
        assert records == []
    finally:
        try:
            clean_harness(bus, producer)
        except Exception:
            producer.force_kill()
            bus.close()
            raise


async def test_valid_ticket_null_source() -> None:
    root = require_producer_root()
    bus, producer = harness(default_setup(published=None), root)
    try:
        with capture_loop_errors() as records:
            client = await bounded(connect_transport_handover(bus.address))
            try:
                snap = await bounded(client.get_snapshot())
                assert snap.published is None
                target = wired_id(snap)
                begin = await bounded(
                    client.begin(
                        BeginRequest(
                            schema_version=SCHEMA_VERSION,
                            incarnation=snap.incarnation,
                            revision=snap.revision,
                            target_route_id=target,
                        )
                    )
                )
                assert begin.source_lease_id is None
                outcome = await bounded(
                    client.complete(
                        CompleteRequest(
                            schema_version=SCHEMA_VERSION,
                            ticket=begin.ticket,
                            source_lease_id=None,
                            cleanup_complete=True,
                        )
                    )
                )
                assert outcome.status == "owned" and outcome.lease_id is not None
                with pytest.raises(HandoverError):
                    await bounded(
                        client.complete(
                            CompleteRequest(
                                schema_version=SCHEMA_VERSION,
                                ticket=begin.ticket,
                                source_lease_id="e" * 32,
                                cleanup_complete=True,
                            )
                        )
                    )
                assert producer.ledger()["publish_calls"] == 1
            finally:
                await client.close()
        assert records == []
    finally:
        clean_harness(bus, producer)


async def test_same_unique_reacquire_blocks_old_ticket() -> None:
    root = require_producer_root()
    bus, producer = harness(default_setup(published="hyperspeed"), root)
    try:
        with capture_loop_errors() as records:
            client = await bounded(connect_transport_handover(bus.address))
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
                raw_bus: Any = client._bus  # type: ignore[attr-defined]
                await bounded(raw_bus.release_name(CONSUMER_NAME))  # type: ignore[attr-defined]
                reply_name = await bounded(
                    raw_bus.request_name(CONSUMER_NAME, NameFlag.DO_NOT_QUEUE)
                )  # type: ignore[attr-defined]
                assert reply_name is RequestNameReply.PRIMARY_OWNER
                await asyncio.sleep(0.5)
                with pytest.raises(HandoverError):
                    await bounded(
                        client.complete(
                            CompleteRequest(
                                schema_version=SCHEMA_VERSION,
                                ticket=begin.ticket,
                                source_lease_id=begin.source_lease_id,
                                cleanup_complete=True,
                            )
                        )
                    )
                assert producer.ledger()["quarantined"] is True
            finally:
                await client.close()
        assert records == []
    finally:
        clean_harness(bus, producer)


async def test_gated_provisional_peer_loss_no_publish() -> None:
    root = require_producer_root()
    bus, producer = harness(default_setup(published="hyperspeed"), root)
    try:
        with capture_loop_errors() as records:
            producer.set_gate("provisional", "set")
            client = await bounded(connect_transport_handover(bus.address))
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
                complete_task = asyncio.create_task(
                    client.complete(
                        CompleteRequest(
                            schema_version=SCHEMA_VERSION,
                            ticket=begin.ticket,
                            source_lease_id=begin.source_lease_id,
                            cleanup_complete=True,
                        )
                    )
                )
                await asyncio.sleep(0.3)
                await client.close()
                await asyncio.sleep(0.5)
                producer.set_gate("provisional", "clear")
                with pytest.raises(HandoverError):
                    await bounded(complete_task, timeout=8.0)
                ledger = producer.ledger()
                assert ledger["publish_calls"] == 0
            finally:
                with pytest.raises(HandoverError):
                    await bounded(client.get_snapshot())
        assert records == []
    finally:
        clean_harness(bus, producer)


async def test_abort_revokes_no_publish() -> None:
    root = require_producer_root()
    bus, producer = harness(default_setup(published="hyperspeed"), root)
    try:
        with capture_loop_errors() as records:
            client = await bounded(connect_transport_handover(bus.address))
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
                aborted = await bounded(client.abort(outcome_request(begin.ticket)))
                assert aborted.status == "aborted"
                assert producer.ledger()["publish_calls"] == 0
                assert producer.ledger()["pending"] is None
            finally:
                await client.close()
        assert records == []
    finally:
        clean_harness(bus, producer)


async def test_two_complete_waiters_cancel_then_later_join() -> None:
    root = require_producer_root()
    bus, producer = harness(default_setup(published="hyperspeed"), root)
    try:
        with capture_loop_errors() as records:
            producer.set_gate("drain", "set")
            client = await bounded(connect_transport_handover(bus.address))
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
                req = CompleteRequest(
                    schema_version=SCHEMA_VERSION,
                    ticket=begin.ticket,
                    source_lease_id=begin.source_lease_id,
                    cleanup_complete=True,
                )
                tasks = [asyncio.create_task(client.complete(req)) for _ in range(2)]
                await asyncio.sleep(0.1)
                for t in tasks:
                    t.cancel()
                for t in tasks:
                    with contextlib.suppress(BaseException):
                        await t
                producer.set_gate("drain", "clear")
                out = await bounded(client.get_outcome(outcome_request(begin.ticket)), timeout=8.0)
                assert out.status == "owned", out
                assert producer.ledger()["publish_calls"] == 1
                rpc = producer.ledger()["rpc"]  # type: ignore[index]
                assert rpc["complete"] == 2  # type: ignore[index]
            finally:
                await client.close()
        assert records == []
    finally:
        clean_harness(bus, producer)


async def test_failed_retire_keeps_lease_and_replays() -> None:
    root = require_producer_root()
    bus, producer = harness(default_setup(published="hyperspeed"), root)
    try:
        with capture_loop_errors() as records:
            producer.set_fail("retire", True)
            client = await bounded(connect_transport_handover(bus.address))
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
                first = await bounded(
                    client.complete(
                        CompleteRequest(
                            schema_version=SCHEMA_VERSION,
                            ticket=begin.ticket,
                            source_lease_id=begin.source_lease_id,
                            cleanup_complete=True,
                        )
                    )
                )
                assert first.status in ("quarantined", "stale", "aborted"), first
                assert producer.ledger()["publish_calls"] == 0
                assert producer.ledger()["quarantined"] is True
                second = await bounded(
                    client.complete(
                        CompleteRequest(
                            schema_version=SCHEMA_VERSION,
                            ticket=begin.ticket,
                            source_lease_id=begin.source_lease_id,
                            cleanup_complete=True,
                        )
                    )
                )
                assert second.status == first.status and second.ticket == first.ticket
                assert producer.ledger()["publish_calls"] == 0
            finally:
                await client.close()
                producer.set_fail("retire", False)
        assert records == []
    finally:
        clean_harness(bus, producer)
