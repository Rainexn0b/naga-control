"""Owned cleanup-confirmed handover coordinator (consumer candidate).

Injected ports only: a read-only snapshot plus one ticket lifecycle from
``HandoverPeer`` and a fenced local cleanup from ``CleanupOwner``. The
coordinator never opens, grabs, verifies, or resumes any input session;
later bridges own mode, proxy, held-key, and grab gates.

Order: snapshot validation, sync fence, Begin, one owned cached cleanup
stop, exact-ACK Complete, strict bound Outcome proof. Once the local
fence is attempted, every failure path still runs exactly one local stop
(a server-bound ticket when one arrived, else a locally minted nonce that
is never sent remotely) before caching the terminal error. Caller
cancellation retires the exact ticket and requests Abort when known, but
never abandons the owned cleanup. A Complete timeout queries read-only
GetOutcome instead of retrying blindly. Close owns one non-throwing task
that joins the operation, closes the peer exactly once, then replays the
first fixed error.
"""

from __future__ import annotations

import asyncio
from contextlib import suppress

from naga_control.application.transport_handover_operation import (
    HandoverOperation,
    complete_request,
    consume,
    fresh_nonce,
    outcome_failure,
    ticket_request,
)
from naga_control.domain.transport_handover import (
    SCHEMA_VERSION,
    BeginReply,
    BeginRequest,
    CleanupAck,
    HandoverError,
    Outcome,
    Snapshot,
    is_noop,
    is_opaque_id,
    published_state,
    select_target,
)
from naga_control.ports.transport_handover import CleanupOwner, HandoverPeer


class TransportHandoverCoordinator:
    """Serialize one owned handover; waiters join a non-throwing task."""

    def __init__(
        self,
        peer: HandoverPeer,
        cleanup: CleanupOwner,
        *,
        complete_timeout: float = 5.0,
    ) -> None:
        if complete_timeout <= 0:
            raise ValueError("handover complete timeout must be positive")
        self._peer = peer
        self._cleanup = cleanup
        self._timeout = complete_timeout
        self._active: HandoverOperation | None = None
        self._closed = False
        self._peer_closed = False
        self._close_task: asyncio.Task[None] | None = None
        self._close_error: HandoverError | None = None

    @property
    def busy(self) -> bool:
        operation = self._active
        return operation is not None and operation.task is not None and not operation.task.done()

    async def transfer(self) -> Outcome | None:
        """Run one handover; None is the read-only local no-op result."""
        if self._closed or self._close_task is not None:
            raise HandoverError("Unavailable")
        current = self._active
        if current is not None and current.task is not None and not current.task.done():
            raise HandoverError("Busy")
        if current is not None and current.error is not None:
            raise current.error
        operation = HandoverOperation()
        operation.task = asyncio.create_task(self._run(operation))
        operation.task.add_done_callback(consume)
        self._active = operation
        try:
            await asyncio.shield(operation.task)
        except asyncio.CancelledError:
            operation.stale = True
            ticket = operation.ticket
            if ticket is not None:
                operation.aborted = ticket
                with suppress(Exception):
                    await asyncio.shield(self._peer.abort(ticket_request(ticket)))
            raise
        if operation.error is not None:
            raise operation.error
        return operation.result

    async def join(self) -> Outcome | None:
        """Replay the cached result or first fixed error of the owned task."""
        operation = self._active
        if operation is None or operation.task is None:
            return None
        await asyncio.shield(operation.task)
        if operation.error is not None:
            raise operation.error
        return operation.result

    async def close(self) -> None:
        """Join the owned task, close the peer once, replay the first error."""
        self._closed = True
        task = self._close_task
        if task is None:
            task = asyncio.create_task(self._close_owned())
            task.add_done_callback(consume)
            self._close_task = task
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            raise
        if self._close_error is not None:
            raise self._close_error

    async def _close_owned(self) -> None:
        """Non-throwing close barrier: join, close once, cache first error."""
        try:
            operation = self._active
            if operation is not None and operation.task is not None:
                await operation.task
                if operation.error is not None and self._close_error is None:
                    self._close_error = operation.error
            if not self._peer_closed:
                try:
                    await self._peer.close()
                finally:
                    self._peer_closed = True
        except asyncio.CancelledError:
            if self._close_error is None:
                self._close_error = HandoverError("Stale")
        except HandoverError as error:
            if self._close_error is None:
                self._close_error = error
        except Exception:
            if self._close_error is None:
                self._close_error = HandoverError("Unavailable")

    async def _run(self, operation: HandoverOperation) -> None:
        try:
            snapshot = await self._peer.get_snapshot()
        except HandoverError as error:
            operation.note_error(error)
            return
        except asyncio.CancelledError:
            operation.note_error(HandoverError("Stale"))
            return
        except Exception:
            operation.note_error(HandoverError("Unavailable"))
            return
        if type(snapshot) is not Snapshot:
            operation.note_error(HandoverError("Unavailable"))
            return
        operation.snapshot = snapshot
        try:
            if await self._admit(operation, snapshot):
                await self._settle(operation, snapshot)
        except asyncio.CancelledError:
            await self._failed(
                operation,
                self._source_of(snapshot),
                operation.ticket,
                HandoverError("Stale"),
            )
        except HandoverError as error:
            await self._failed(operation, self._source_of(snapshot), operation.ticket, error)
        except Exception:
            await self._failed(
                operation,
                self._source_of(snapshot),
                operation.ticket,
                HandoverError("Unavailable"),
            )

    async def _failed(
        self,
        operation: HandoverOperation,
        source: str | None,
        abort_ticket: str | None,
        error: HandoverError,
        local_ticket: str | None = None,
    ) -> None:
        """Run the single owned local stop, retire, and cache the error."""
        operation.note_error(error)
        if operation.fenced and not operation.cleaned:
            operation.cleaned = True
            if local_ticket is not None:
                stop_ticket = local_ticket
            elif abort_ticket is not None and is_opaque_id(abort_ticket):
                stop_ticket = abort_ticket
            else:
                stop_ticket = fresh_nonce()
            with suppress(Exception):
                await asyncio.shield(self._cleanup.stop(stop_ticket, source))
        if (
            abort_ticket is not None
            and is_opaque_id(abort_ticket)
            and operation.aborted != abort_ticket
        ):
            operation.aborted = abort_ticket
            with suppress(Exception):
                await self._peer.abort(ticket_request(abort_ticket))

    async def _admit(self, operation: HandoverOperation, snapshot: Snapshot) -> bool:
        if snapshot.quarantined:
            operation.note_error(HandoverError("Quarantined"))
            return False
        if published_state(snapshot) == "unresolved":
            operation.note_error(HandoverError("Unavailable"))
            return False
        if len({route.serial for route in snapshot.routes}) > 1:
            operation.note_error(HandoverError("Unavailable"))
            return False
        ancestors = [route.usb_ancestor for route in snapshot.routes]
        if len(set(ancestors)) != len(ancestors):
            operation.note_error(HandoverError("Unavailable"))
            return False
        target = select_target(snapshot.routes)
        if target is None or is_noop(snapshot, target):
            return False
        source = self._source_of(snapshot)
        operation.fenced = True
        try:
            self._cleanup.fence()
        except HandoverError as error:
            await self._failed(operation, source, None, error)
            return False
        except Exception:
            await self._failed(operation, source, None, HandoverError("Unavailable"))
            return False
        if operation.stale:
            await self._failed(operation, source, None, HandoverError("Stale"))
            return False
        try:
            reply = await self._peer.begin(
                BeginRequest(
                    schema_version=SCHEMA_VERSION,
                    incarnation=snapshot.incarnation,
                    revision=snapshot.revision,
                    target_route_id=target.route_id,
                )
            )
        except HandoverError as error:
            await self._failed(operation, source, None, error)
            return False
        except Exception:
            await self._failed(operation, source, None, HandoverError("Unavailable"))
            return False
        if type(reply) is not BeginReply:
            await self._failed(operation, source, None, HandoverError("Unavailable"))
            return False
        if not self._bound_reply(reply, snapshot, target.route_id):
            ticket = reply.ticket if type(reply.ticket) is str else None
            await self._failed(operation, source, ticket, HandoverError("Stale"))
            return False
        operation.ticket = reply.ticket
        if operation.stale:
            ticket = operation.ticket
            await self._failed(operation, source, ticket, HandoverError("Stale"), ticket)
            return False
        return True

    def _bound_reply(self, reply: BeginReply, snapshot: Snapshot, target: str) -> bool:
        if type(reply.ticket) is not str or not reply.ticket:
            return False
        if reply.incarnation != snapshot.incarnation or reply.revision != snapshot.revision:
            return False
        if reply.target_route_id != target or reply.phase != "awaiting_cleanup":
            return False
        published = snapshot.published
        expected = published.lease_id if published is not None else None
        return reply.source_lease_id == expected

    async def _settle(self, operation: HandoverOperation, snapshot: Snapshot) -> None:
        ticket = operation.ticket
        if ticket is None:
            await self._failed(operation, self._source_of(snapshot), None, HandoverError("Stale"))
            return
        source = self._source_of(snapshot)
        operation.cleaned = True
        try:
            ack = await asyncio.shield(self._cleanup.stop(ticket, source))
        except HandoverError as error:
            await self._failed(operation, source, ticket, error)
            return
        except Exception:
            await self._failed(operation, source, ticket, HandoverError("Unavailable"))
            return
        if type(ack) is not CleanupAck:
            await self._failed(operation, source, ticket, HandoverError("Unavailable"))
            return
        if (
            ack.ticket != ticket
            or ack.source_lease_id != source
            or ack.cleanup_complete is not True
        ):
            await self._failed(operation, source, ticket, HandoverError("Stale"))
            return
        if operation.stale:
            await self._failed(operation, source, ticket, HandoverError("Stale"), ticket)
            return
        try:
            outcome: Outcome | None = await asyncio.wait_for(
                self._peer.complete(complete_request(ticket, source)),
                self._timeout,
            )
        except TimeoutError:
            outcome = await self._query_after_timeout(operation, snapshot, ticket)
            if outcome is None:
                return
        except HandoverError as error:
            operation.note_error(error)
            return
        except Exception:
            operation.note_error(HandoverError("Unavailable"))
            return
        if operation.stale:
            operation.note_error(HandoverError("Stale"))
            return
        if type(outcome) is not Outcome:
            operation.note_error(HandoverError("Unavailable"))
            return
        try:
            operation.result = self._bound_outcome(outcome, snapshot, ticket)
        except HandoverError as error:
            operation.note_error(error)

    async def _query_after_timeout(
        self, operation: HandoverOperation, snapshot: Snapshot, ticket: str
    ) -> Outcome | None:
        try:
            outcome = await self._peer.get_outcome(ticket_request(ticket))
        except HandoverError as error:
            operation.note_error(error)
            return None
        except Exception:
            operation.note_error(HandoverError("Unavailable"))
            return None
        if operation.stale:
            operation.note_error(HandoverError("Stale"))
            return None
        if type(outcome) is not Outcome:
            operation.note_error(HandoverError("Unavailable"))
            return None
        try:
            return self._bound_outcome(outcome, snapshot, ticket)
        except HandoverError as error:
            operation.note_error(error)
            return None

    def _bound_outcome(self, outcome: Outcome, snapshot: Snapshot, ticket: str) -> Outcome:
        target = select_target(snapshot.routes)
        if target is None:
            raise HandoverError("Stale")
        if (
            outcome.ticket != ticket
            or outcome.incarnation != snapshot.incarnation
            or outcome.revision != snapshot.revision
            or outcome.target_route_id != target.route_id
        ):
            raise HandoverError("Stale")
        if outcome.source_lease_id != self._source_of(snapshot):
            raise HandoverError("Stale")
        if outcome.status != "owned":
            raise HandoverError(outcome_failure(outcome.status))
        if outcome.lease_id is None or outcome.remapping_ready is not False:
            raise HandoverError("Stale")
        return outcome

    def _source_of(self, snapshot: Snapshot) -> str | None:
        published = snapshot.published
        return published.lease_id if published is not None else None
