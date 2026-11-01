"""Fake peer, cleanup owner, and builders for handover consumer tests.

No real D-Bus, sysfs, input, or hardware use. IDs are deterministic opaque
hex; USB ancestors are synthetic canonical records, never live provenance.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Generator
from typing import Any

from naga_control.domain.transport_handover import (
    SCHEMA_VERSION,
    BeginReply,
    BeginRequest,
    CleanupAck,
    CompleteRequest,
    HandoverError,
    Outcome,
    OutcomeRequest,
    PublishedLease,
    Route,
    Snapshot,
    is_noop,
    select_target,
)

TIMEOUT = 8.0

_counters: dict[str, int] = {}


def fresh_id(prefix: str = "id") -> str:
    """Mint a deterministic 32 lowercase hex opaque ID (globally unique)."""
    del prefix
    _counters["all"] = _counters.get("all", 0) + 1
    return f"{_counters['all']:032x}"


def reset_ids() -> None:
    _counters.clear()


def make_route(
    transport: str,
    *,
    serial: str = "TESTSERIAL0001",
    ancestor: str = "/sys/devices/pci0000:00/usb1/1-1",
    generation: int = 3,
    route_id: str | None = None,
) -> Route:
    vendor = 0x1532
    product = 0x00E7 if transport == "wired" else 0x00E8
    return Route(
        route_id=route_id or fresh_id("route"),
        transport=transport,
        vendor_id=vendor,
        product_id=product,
        serial=serial,
        generation=generation,
        usb_ancestor=ancestor,
    )


def make_snapshot(
    routes: list[Route],
    *,
    published: PublishedLease | None = None,
    removed: list[Route] | None = None,
    revision: int = 7,
    incarnation: str | None = None,
    claim_serial: str | None = None,
    quarantined: bool = False,
) -> Snapshot:
    return Snapshot(
        schema_version=SCHEMA_VERSION,
        incarnation=incarnation or fresh_id("incarnation"),
        revision=revision,
        routes=tuple(routes),
        removed_routes=tuple(removed or []),
        published=published,
        claim_serial=claim_serial,
        quarantined=quarantined,
    )


@contextlib.contextmanager
def capture_loop_errors() -> Generator[list[dict[str, Any]], None, None]:
    """Collect loop exception-handler records; tests must find none."""
    loop = asyncio.get_running_loop()
    records: list[dict[str, Any]] = []
    previous = loop.get_exception_handler()

    def _handler(loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
        records.append(dict(context))

    loop.set_exception_handler(_handler)
    try:
        yield records
    finally:
        loop.set_exception_handler(previous)


async def bounded[T](call: Awaitable[T], timeout: float = TIMEOUT) -> T:
    return await asyncio.wait_for(asyncio.shield(call), timeout)


class FakePeer:
    """Scriptable producer stand-in with a synchronous strict core."""

    def __init__(self, snapshot: Snapshot, trace: list[str] | None = None) -> None:
        self.snapshot = snapshot
        self.trace = trace if trace is not None else []
        self.calls: list[str] = []
        self.pending: dict[str, dict[str, Any]] = {}
        self.outcomes: dict[str, Outcome] = {}
        self.activations = 0
        self.lost = False
        self.closed = False
        self.fail_next: dict[str, HandoverError] = {}
        self.gates: dict[str, asyncio.Event] = {}
        self._tickets = 0
        self._leases = 0

    def _enter(self, name: str) -> None:
        if self.lost:
            raise HandoverError("Unavailable")
        self.calls.append(name)
        self.trace.append("peer:" + name)
        error = self.fail_next.pop(name, None)
        if error is not None:
            raise error

    async def _gate(self, name: str) -> None:
        gate = self.gates.get(name)
        if gate is not None:
            await gate.wait()

    async def get_snapshot(self) -> Snapshot:
        self._enter("get_snapshot")
        await self._gate("get_snapshot")
        return self.snapshot

    async def begin(self, request: BeginRequest) -> BeginReply:
        self._enter("begin")
        await self._gate("begin")
        return self.begin_core(request)

    def begin_core(self, request: BeginRequest) -> BeginReply:
        if request.incarnation != self.snapshot.incarnation:
            raise HandoverError("Stale")
        if request.revision != self.snapshot.revision:
            raise HandoverError("Stale")
        target = select_target(self.snapshot.routes)
        if target is None or request.target_route_id != target.route_id:
            raise HandoverError("InvalidRequest")
        if self.snapshot.published is not None and is_noop(self.snapshot, target):
            raise HandoverError("InvalidRequest")
        if self.pending:
            raise HandoverError("Busy")
        self._tickets += 1
        ticket = f"{self._tickets:032x}"
        published = self.snapshot.published
        self.pending[ticket] = {
            "target": target.route_id,
            "source": published.lease_id if published is not None else None,
        }
        return BeginReply(
            schema_version=SCHEMA_VERSION,
            ticket=ticket,
            incarnation=self.snapshot.incarnation,
            revision=self.snapshot.revision,
            source_lease_id=published.lease_id if published is not None else None,
            target_route_id=target.route_id,
            phase="awaiting_cleanup",
        )

    async def complete(self, request: CompleteRequest) -> Outcome:
        self._enter("complete")
        await self._gate("complete")
        return self.complete_core(request)

    def complete_core(self, request: CompleteRequest) -> Outcome:
        cached = self.outcomes.get(request.ticket)
        if cached is not None:
            return cached
        record = self.pending.get(request.ticket)
        if record is None:
            raise HandoverError("Stale")
        if record["source"] != request.source_lease_id:
            raise HandoverError("Stale")
        self._leases += 1
        outcome = Outcome(
            schema_version=SCHEMA_VERSION,
            ticket=request.ticket,
            status="owned",
            incarnation=self.snapshot.incarnation,
            revision=self.snapshot.revision,
            source_lease_id=request.source_lease_id,
            target_route_id=record["target"],
            lease_id=f"{self._leases:032x}",
            remapping_ready=False,
            error_code=None,
        )
        self.outcomes[request.ticket] = outcome
        self._evict()
        del self.pending[request.ticket]
        self.activations += 1
        return outcome

    async def get_outcome(self, request: OutcomeRequest) -> Outcome:
        self._enter("get_outcome")
        await self._gate("get_outcome")
        return self.outcome_core(request)

    def outcome_core(self, request: OutcomeRequest) -> Outcome:
        cached = self.outcomes.get(request.ticket)
        if cached is not None:
            return cached
        record = self.pending.get(request.ticket)
        if record is None:
            raise HandoverError("Stale")
        return Outcome(
            schema_version=SCHEMA_VERSION,
            ticket=request.ticket,
            status="awaiting_cleanup",
            incarnation=self.snapshot.incarnation,
            revision=self.snapshot.revision,
            source_lease_id=record["source"],
            target_route_id=record["target"],
            lease_id=None,
            remapping_ready=False,
            error_code=None,
        )

    async def abort(self, request: OutcomeRequest) -> Outcome:
        self._enter("abort")
        await self._gate("abort")
        return self.abort_core(request)

    def abort_core(self, request: OutcomeRequest) -> Outcome:
        cached = self.outcomes.get(request.ticket)
        if cached is not None:
            return cached
        record = self.pending.pop(request.ticket, None)
        if record is None:
            raise HandoverError("Stale")
        outcome = Outcome(
            schema_version=SCHEMA_VERSION,
            ticket=request.ticket,
            status="aborted",
            incarnation=self.snapshot.incarnation,
            revision=self.snapshot.revision,
            source_lease_id=record["source"],
            target_route_id=record["target"],
            lease_id=None,
            remapping_ready=False,
            error_code="aborted",
        )
        self.outcomes[request.ticket] = outcome
        self._evict()
        return outcome

    def _evict(self) -> None:
        while len(self.outcomes) > 16:
            oldest = next(iter(self.outcomes))
            del self.outcomes[oldest]

    def lose_peer(self) -> None:
        self.lost = True

    async def close(self) -> None:
        self.closed = True
        self.calls.append("close")


class FakeCleanupOwner:
    """Owned local cleanup double with real held-output/grab/worker state."""

    def __init__(self, trace: list[str] | None = None) -> None:
        self.trace = trace if trace is not None else []
        self.fence_calls = 0
        self.fence_error: HandoverError | None = None
        self.fence_partial = False
        self.stops: list[tuple[str, str | None]] = []
        self.stop_error: HandoverError | None = None
        self.stop_gate: asyncio.Event | None = None
        self.dirty = True
        self.held_outputs: set[str] = set()
        self.grabs: set[str] = set()
        self.worker_admitted = False

    def fence(self) -> None:
        self.fence_calls += 1
        self.trace.append("cleanup:fence")
        if self.fence_error is not None and not self.fence_partial:
            raise self.fence_error
        self.held_outputs.add("left_alt")
        self.grabs.add("if01")
        self.worker_admitted = True
        if self.fence_error is not None:
            raise self.fence_error

    def needs_cleanup(self) -> bool:
        return self.dirty

    async def stop(self, ticket: str, source_lease_id: str | None) -> CleanupAck:
        self.stops.append((ticket, source_lease_id))
        self.held_outputs.clear()
        self.grabs.clear()
        self.worker_admitted = False
        self.trace.append("cleanup:release-held")
        self.trace.append("cleanup:stop-grabs")
        gate = self.stop_gate
        if gate is not None:
            await gate.wait()
        if self.stop_error is not None:
            raise self.stop_error
        self.trace.append("cleanup:drain-worker")
        self.trace.append("cleanup:ack")
        return CleanupAck(
            ticket=ticket,
            source_lease_id=source_lease_id,
            cleanup_complete=True,
        )
