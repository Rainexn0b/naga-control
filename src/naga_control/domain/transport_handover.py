"""Pure transport-handover candidate v1 types and selection rules.

This module is dependency-free: no Linux, Qt, OpenRazer, or D-Bus imports.
Identifiers that could name a physical machine (serials, USB ancestors,
route, lease, ticket, and incarnation IDs) use ``repr=False`` so formatted
tracebacks and logs never carry them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

SCHEMA_VERSION = 1
SERVER_NAME = "org.razer.NagaTransportHandoverCandidate1"
OBJECT_PATH = "/org/razer/NagaTransportHandoverCandidate1"
INTERFACE = "org.razer.NagaTransportHandoverCandidate1"
CONSUMER_NAME = "org.nagacontrol.TransportHandoverCandidate1"
ERROR_PREFIX = "org.razer.NagaTransportHandoverCandidate1.Error"

MAX_DOCUMENT_BYTES = 65536
MAX_ROUTES = 2
MIN_SEQUENCE = 1
MAX_SEQUENCE = 2**64 - 1

VENDOR_ID = 0x1532
PRODUCT_WIRED = 0x00E7
PRODUCT_HYPERSPEED = 0x00E8

TRANSPORT_WIRED = "wired"
TRANSPORT_HYPERSPEED = "hyperspeed"
TRANSPORTS = (TRANSPORT_WIRED, TRANSPORT_HYPERSPEED)

PHASE_AWAITING_CLEANUP = "awaiting_cleanup"

STATUS_AWAITING_CLEANUP = "awaiting_cleanup"
STATUS_IN_PROGRESS = "in_progress"
STATUS_OWNED = "owned"
STATUS_QUARANTINED = "quarantined"
STATUS_STALE = "stale"
STATUS_ABORTED = "aborted"
STATUSES = (
    STATUS_AWAITING_CLEANUP,
    STATUS_IN_PROGRESS,
    STATUS_OWNED,
    STATUS_QUARANTINED,
    STATUS_STALE,
    STATUS_ABORTED,
)

ERROR_FOR_STATUS: dict[str, str | None] = {
    STATUS_AWAITING_CLEANUP: None,
    STATUS_IN_PROGRESS: None,
    STATUS_OWNED: None,
    STATUS_QUARANTINED: "quarantined",
    STATUS_STALE: "stale",
    STATUS_ABORTED: "aborted",
}

HandoverErrorKind = Literal[
    "Unauthorized",
    "InvalidRequest",
    "Busy",
    "Stale",
    "Quarantined",
    "Unavailable",
    "Unconfirmed",
]

_ERROR_TEXT: dict[HandoverErrorKind, str] = {
    "Unauthorized": "Transport handover caller is not authorized.",
    "InvalidRequest": "Invalid transport handover message.",
    "Busy": "Transport handover is already in progress.",
    "Stale": "Transport handover state is stale. Refresh explicitly.",
    "Quarantined": "Transport handover is quarantined. Operator recovery required.",
    "Unavailable": "Transport handover peer is unavailable.",
    "Unconfirmed": "Transport handover outcome is not confirmed.",
}


class HandoverError(RuntimeError):
    """Fixed sanitized failure; never carries serials, paths, or tokens."""

    def __init__(self, kind: HandoverErrorKind) -> None:
        self.kind = kind
        super().__init__(_ERROR_TEXT[kind])

    def __repr__(self) -> str:
        return f"HandoverError({self.kind!r})"


_OPAQUE_RE = re.compile(r"[0-9a-f]{32}")
_SERIAL_RE = re.compile(r"[A-Z0-9]{1,22}")
_USB_RE = re.compile(r"usb[0-9]+")
_MAX_ANCESTOR_BYTES = 256
_BAD_PREFIXES = ("virtual", "input", "event")


def is_opaque_id(value: object) -> bool:
    """Check the 32 lowercase hex shape of route, lease, ticket, epochs."""
    return type(value) is str and _OPAQUE_RE.fullmatch(value) is not None


def is_serial(value: object) -> bool:
    """Check the trustworthy ASCII serial shape (A-Z0-9, length 1..22)."""
    return type(value) is str and _SERIAL_RE.fullmatch(value) is not None


def is_usb_ancestor(value: object) -> bool:
    """Strict canonical-subset lexical USB-ancestor check; never provenance.

    Canonical ``/sys/devices/...`` ASCII path, at most 256 bytes, no
    whitespace or NUL, no ``virtual``/``input``/``event`` prefixes, one USB
    component, and a dashed final component. This consumer check is
    intentionally stricter than the historical prototype lexicon; real USB
    canonical records interoperate.
    """
    if type(value) is not str:
        return False
    if not value.startswith("/sys/devices/"):
        return False
    try:
        size = len(value.encode("utf-8"))
    except UnicodeError:
        return False
    if size > _MAX_ANCESTOR_BYTES or not value.isascii():
        return False
    if any(char.isspace() or char == "\x00" for char in value):
        return False
    if value.endswith("/") or "//" in value:
        return False
    parts = value.split("/")[3:]
    if any(part in ("", ".", "..") for part in parts):
        return False
    if any(part.startswith(_BAD_PREFIXES) for part in parts):
        return False
    if not any(_USB_RE.fullmatch(part) for part in parts):
        return False
    return "-" in parts[-1]


def route_priority(transport: str) -> int | None:
    """Return fixed priority (wired 0, hyperspeed 1); None when ineligible."""
    if transport == TRANSPORT_WIRED:
        return 0
    if transport == TRANSPORT_HYPERSPEED:
        return 1
    return None


@dataclass(frozen=True, slots=True)
class Route:
    route_id: str = field(repr=False)
    transport: str
    vendor_id: int
    product_id: int
    serial: str = field(repr=False)
    generation: int
    usb_ancestor: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class PublishedLease:
    lease_id: str = field(repr=False)
    route_id: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class Snapshot:
    schema_version: int
    incarnation: str = field(repr=False)
    revision: int
    routes: tuple[Route, ...]
    removed_routes: tuple[Route, ...]
    published: PublishedLease | None = field(repr=False)
    claim_serial: str | None = field(repr=False)
    quarantined: bool


@dataclass(frozen=True, slots=True)
class BeginRequest:
    schema_version: int
    incarnation: str = field(repr=False)
    revision: int
    target_route_id: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class BeginReply:
    schema_version: int
    ticket: str = field(repr=False)
    incarnation: str = field(repr=False)
    revision: int
    source_lease_id: str | None = field(repr=False)
    target_route_id: str = field(repr=False)
    phase: str


@dataclass(frozen=True, slots=True)
class CompleteRequest:
    schema_version: int
    ticket: str = field(repr=False)
    source_lease_id: str | None = field(repr=False)
    cleanup_complete: bool


@dataclass(frozen=True, slots=True)
class OutcomeRequest:
    schema_version: int
    ticket: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class Outcome:
    schema_version: int
    ticket: str = field(repr=False)
    status: str
    incarnation: str = field(repr=False)
    revision: int
    source_lease_id: str | None = field(repr=False)
    target_route_id: str = field(repr=False)
    lease_id: str | None = field(repr=False)
    remapping_ready: bool
    error_code: str | None


@dataclass(frozen=True, slots=True)
class CleanupAck:
    ticket: str = field(repr=False)
    source_lease_id: str | None = field(repr=False)
    cleanup_complete: bool


PublishedState = Literal["none", "present", "removed", "unresolved"]


def published_state(snapshot: Snapshot) -> PublishedState:
    """Locate the published lease across present, removed, or neither list."""
    published = snapshot.published
    if published is None:
        return "none"
    for route in snapshot.routes:
        if route.route_id == published.route_id:
            return "present"
    for route in snapshot.removed_routes:
        if route.route_id == published.route_id:
            return "removed"
    return "unresolved"


def select_target(routes: tuple[Route, ...]) -> Route | None:
    """Return the highest-priority eligible route, ignoring arrival order."""
    best: Route | None = None
    best_rank = 2
    for route in routes:
        rank = route_priority(route.transport)
        if rank is None:
            continue
        if rank < best_rank:
            best = route
            best_rank = rank
    return best


def is_noop(snapshot: Snapshot, target: Route) -> bool:
    """Check the read-only no-op: published already equals the top target."""
    published = snapshot.published
    if published is None or published.route_id != target.route_id:
        return False
    return any(route.route_id == target.route_id for route in snapshot.routes)
