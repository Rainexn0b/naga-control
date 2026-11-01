"""Small async ports for the transport-handover consumer candidate.

Only domain types cross this boundary; no adapter or D-Bus imports.
"""

from typing import Protocol

from naga_control.domain.transport_handover import (
    BeginReply,
    BeginRequest,
    CleanupAck,
    CompleteRequest,
    Outcome,
    OutcomeRequest,
    Snapshot,
)


class HandoverPeer(Protocol):
    """Read-only snapshot plus one owned ticket lifecycle, all query-free."""

    async def get_snapshot(self) -> Snapshot: ...

    async def begin(self, request: BeginRequest) -> BeginReply: ...

    async def complete(self, request: CompleteRequest) -> Outcome: ...

    async def get_outcome(self, request: OutcomeRequest) -> Outcome: ...

    async def abort(self, request: OutcomeRequest) -> Outcome: ...

    async def close(self) -> None: ...


class CleanupOwner(Protocol):
    """Owned local cleanup: sync fence plus one cached stop per operation.

    ``fence`` may partially fence before raising; the coordinator still runs
    exactly one ``stop`` afterwards and retains the terminal error. ``stop``
    releases held outputs, stops grabs, and drains old workers, then returns
    a local-only ACK. That ACK never authorizes a remote ``Complete``: the
    coordinator Completes only with a server-bound ticket after validation,
    and failure-path stops use a locally minted nonce that is never sent
    remotely, never Completed, and never Aborted.
    """

    def fence(self) -> None: ...

    def needs_cleanup(self) -> bool: ...

    async def stop(self, ticket: str, source_lease_id: str | None) -> CleanupAck: ...
