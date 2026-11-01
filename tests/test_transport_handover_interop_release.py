# SPDX-License-Identifier: GPL-2.0-or-later
"""Interop release proof: real producer plus real native client, fake provider.

Positive peer-loss/abort during gated provisional then API shutdown is
CLEAN ONLY with diagnostic proof of zero held resources. Negative
unknown/failed release must report error, never clean. Negative fixtures
force-kill only the expected failed-quarantine child; that kill is
recovery, not a physical release claim. Ordinary clean_harness stays
strict and is used for every clean case.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Iterator
from typing import Any

import pytest
from transport_handover_fakes import bounded, capture_loop_errors, reset_ids
from transport_handover_interop_fakes import (
    default_setup,
    harness,
    require_producer_root,
    wired_id,
)
from transport_handover_interop_release_helpers import (
    assert_clean_release_proof,
    assert_failed_release_barrier,
)

from naga_control.adapters.openrazer.transport_handover_client import (
    connect_transport_handover,
    outcome_request,
)
from naga_control.domain.transport_handover import (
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


async def test_gated_provisional_peer_loss_shutdown_clean_with_proof() -> None:
    root = require_producer_root()
    bus, producer = harness(default_setup(published="hyperspeed"), root)
    exited = False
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
                mid: Any = producer.ledger()
                assert mid["publish_calls"] == 0
                assert mid["provisional_held"] is True
            finally:
                with pytest.raises(HandoverError):
                    await bounded(client.get_snapshot())
            reply = producer.shutdown_clean()
            exited = True
            detail: Any = reply.get("detail", {})
            assert detail.get("held") == 0, detail
            assert detail.get("provisional_held") is False, detail
            assert detail.get("published_none") is True, detail
            assert detail.get("release_calls", 0) >= 1, detail
            assert detail.get("verify_calls", 0) >= 1, detail
            assert detail.get("publish_calls") == 0, detail
            assert detail.get("loop_errors") == [], detail
        assert records == []
    finally:
        if not exited:
            producer.force_kill()
        bus.close()


async def test_abort_during_gated_provisional_shutdown_clean_with_proof() -> None:
    root = require_producer_root()
    bus, producer = harness(default_setup(published="hyperspeed"), root)
    exited = False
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
                abort_task = asyncio.create_task(client.abort(outcome_request(begin.ticket)))
                await asyncio.sleep(0.2)
                producer.set_gate("provisional", "clear")
                aborted = await bounded(abort_task, timeout=8.0)
                assert aborted.status == "aborted"
                with contextlib.suppress(HandoverError):
                    await bounded(complete_task, timeout=8.0)
                mid: Any = producer.ledger()
                assert mid["publish_calls"] == 0
            finally:
                await client.close()
            reply = producer.shutdown_clean()
            exited = True
            detail: Any = reply.get("detail", {})
            assert detail.get("held") == 0, detail
            assert detail.get("release_calls", 0) >= 1, detail
            assert detail.get("loop_errors") == [], detail
        assert records == []
    finally:
        if not exited:
            producer.force_kill()
        bus.close()


async def test_unknown_allocation_shutdown_reports_error_not_clean() -> None:
    root = require_producer_root()
    bus, producer = harness(default_setup(published="hyperspeed"), root)
    try:
        with capture_loop_errors() as records:
            injected: Any = producer.command({"op": "inject_unknown"})
            assert injected.get("ok") is True, injected
            mid: Any = producer.ledger()
            assert mid["held"] >= 1, mid
            reply: Any = producer.command({"op": "shutdown"}, timeout=15.0)
            assert reply.get("shutdown") != "clean", reply
            assert reply.get("error") is not None, reply
            after: Any = producer.ledger()
            assert_failed_release_barrier(after)
            assert after["held"] >= 1, after
        assert records == []
    finally:
        producer.force_kill()
        bus.close()


async def test_failed_resource_close_shutdown_reports_error_not_clean() -> None:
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
                producer.set_gate("provisional", "clear")
                with pytest.raises(HandoverError):
                    await bounded(complete_task, timeout=8.0)
                producer.set_fail("resource_close_provisional", True)
                reply: Any = producer.command({"op": "shutdown"}, timeout=15.0)
                assert reply.get("shutdown") != "clean", reply
                after: Any = producer.ledger()
                assert after["held"] >= 1, after
            finally:
                with pytest.raises(HandoverError):
                    await bounded(client.get_snapshot())
        assert records == []
    finally:
        producer.force_kill()
        bus.close()


async def test_positive_proof_helper_agrees_with_shutdown_detail() -> None:
    root = require_producer_root()
    bus, producer = harness(default_setup(published=None), root)
    exited = False
    try:
        with capture_loop_errors() as records:
            client = await bounded(connect_transport_handover(bus.address))
            try:
                snap = await bounded(client.get_snapshot())
                assert snap.published is None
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
                assert outcome.status == "owned"
            finally:
                await client.close()
            mid: Any = producer.ledger()
            reply = producer.shutdown_clean()
            exited = True
            detail: Any = reply.get("detail", {})
            assert detail.get("loop_errors") == [], detail
            proof = assert_clean_release_proof(
                {
                    "held": detail.get("held"),
                    "provisional_held": detail.get("provisional_held"),
                    "published_none": detail.get("published_none"),
                    "release_calls": detail.get("release_calls"),
                    "verify_calls": detail.get("verify_calls"),
                    "loop_errors": mid.get("loop_errors"),
                }
            )
            assert proof["held"] == 0
        assert records == []
    finally:
        if not exited:
            producer.force_kill()
        bus.close()
