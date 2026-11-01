"""Owned handover operation state: one ticket, cached outcome, first error.

The coordinator never cancels this task; waiters join it through a shield.
Local failure-path stops use a freshly minted nonce that is never sent
remotely, never Completed, and never Aborted.
"""

from __future__ import annotations

import asyncio
import secrets

from naga_control.domain.transport_handover import (
    SCHEMA_VERSION,
    CompleteRequest,
    HandoverError,
    HandoverErrorKind,
    Outcome,
    OutcomeRequest,
    Snapshot,
)


def fresh_nonce() -> str:
    """Mint a local-only 32 lowercase hex cleanup nonce."""
    return secrets.token_hex(16)


def ticket_request(ticket: str) -> OutcomeRequest:
    """Build the exact read-only ticket request for GetOutcome and Abort."""
    return OutcomeRequest(schema_version=SCHEMA_VERSION, ticket=ticket)


def complete_request(ticket: str, source: str | None) -> CompleteRequest:
    """Build the exact-ACK Complete request bound to one ticket and source."""
    return CompleteRequest(
        schema_version=SCHEMA_VERSION,
        ticket=ticket,
        source_lease_id=source,
        cleanup_complete=True,
    )


def outcome_failure(status: str) -> HandoverErrorKind:
    """Map a non-owned outcome status to the fixed terminal failure."""
    if status == "quarantined":
        return "Quarantined"
    if status in ("stale", "aborted"):
        return "Stale"
    return "Unconfirmed"


class HandoverOperation:
    """Single owned attempt with first-fixed-error retention."""

    __slots__ = (
        "aborted",
        "cleaned",
        "error",
        "fenced",
        "result",
        "snapshot",
        "stale",
        "task",
        "ticket",
    )

    def __init__(self) -> None:
        self.ticket: str | None = None
        self.stale = False
        self.fenced = False
        self.cleaned = False
        self.aborted: str | None = None
        self.task: asyncio.Task[None] | None = None
        self.result: Outcome | None = None
        self.error: HandoverError | None = None
        self.snapshot: Snapshot | None = None

    def note_error(self, error: HandoverError) -> None:
        """Retain the first fixed error; later errors never replace it."""
        if self.error is None:
            self.error = error


def consume(task: asyncio.Task[None]) -> None:
    """Drain a never-throwing owned task so the loop stays record-free."""
    if not task.cancelled():
        task.exception()
