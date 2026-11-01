"""Strict JSON codec for the frozen transport-handover candidate v1 wire."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import NoReturn, cast

from naga_control.domain.transport_handover import (
    ERROR_FOR_STATUS,
    MAX_DOCUMENT_BYTES,
    MAX_ROUTES,
    MAX_SEQUENCE,
    MIN_SEQUENCE,
    PHASE_AWAITING_CLEANUP,
    PRODUCT_HYPERSPEED,
    PRODUCT_WIRED,
    SCHEMA_VERSION,
    STATUSES,
    TRANSPORT_HYPERSPEED,
    TRANSPORT_WIRED,
    VENDOR_ID,
    BeginReply,
    BeginRequest,
    CompleteRequest,
    HandoverError,
    Outcome,
    OutcomeRequest,
    PublishedLease,
    Route,
    Snapshot,
    is_opaque_id,
    is_serial,
    is_usb_ancestor,
    route_priority,
)


def _ks(text: str) -> set[str]:
    return set(text.split())


_KEY_SETS: dict[str, set[str]] = {
    "route": _ks("route_id transport vendor_id product_id serial generation usb_ancestor"),
    "published": _ks("lease_id route_id"),
    "snapshot": _ks("schema_version incarnation revision routes")
    | _ks("removed_routes published claim_serial quarantined"),
    "begin_request": _ks("schema_version incarnation revision target_route_id"),
    "begin_reply": _ks(
        "schema_version ticket incarnation revision source_lease_id target_route_id phase"
    ),
    "complete_request": _ks("schema_version ticket source_lease_id cleanup_complete"),
    "ticket_request": _ks("schema_version ticket"),
    "outcome": _ks(
        "schema_version ticket status incarnation revision source_lease_id "
        "target_route_id lease_id remapping_ready error_code"
    ),
}


def _invalid() -> HandoverError:
    return HandoverError("InvalidRequest")


def _no_constant(value: str) -> NoReturn:
    raise ValueError("non-finite JSON number")


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    seen: dict[str, object] = {}
    for key, value in pairs:
        if type(key) is not str or key in seen:
            raise ValueError("invalid JSON object keys")
        seen[key] = value
    return seen


def _load(document: object, kind: str) -> dict[str, object]:
    if type(document) is not str:
        raise _invalid() from None
    try:
        size = len(document.encode("utf-8"))
    except (UnicodeError, ValueError):
        raise _invalid() from None
    if size > MAX_DOCUMENT_BYTES:
        raise _invalid() from None
    try:
        value = json.loads(document, object_pairs_hook=_unique, parse_constant=_no_constant)
    except (ValueError, TypeError, RecursionError):
        raise _invalid() from None
    if type(value) is not dict:
        raise _invalid() from None
    return _narrow(cast("object", value), kind)


def _dump(payload: dict[str, object]) -> str:
    try:
        text = json.dumps(payload, separators=(",", ":"))
    except (TypeError, ValueError):
        raise _invalid() from None
    if len(text.encode("utf-8")) > MAX_DOCUMENT_BYTES:
        raise _invalid() from None
    return text


def _int(value: object) -> int:
    if type(value) is not int:
        raise _invalid() from None
    return value


def _seq(value: object) -> int:
    number = _int(value)
    if not MIN_SEQUENCE <= number <= MAX_SEQUENCE:
        raise _invalid() from None
    return number


def _schema(value: object) -> int:
    if _int(value) != SCHEMA_VERSION:
        raise _invalid() from None
    return SCHEMA_VERSION


def _exact_bool(value: object, expected: bool | None) -> bool:
    if type(value) is not bool:
        raise _invalid() from None
    if expected is not None and value is not expected:
        raise _invalid() from None
    return value


def _checked(value: object, good: Callable[[object], bool]) -> str:
    if not good(value):
        raise _invalid() from None
    assert type(value) is str
    return value


def _opaque(value: object) -> str:
    return _checked(value, is_opaque_id)


def _opt_opaque(value: object) -> str | None:
    return None if value is None else _opaque(value)


def _route(value: object) -> Route:
    fields = _narrow(value, "route")
    raw_transport = fields["transport"]
    if raw_transport not in (TRANSPORT_WIRED, TRANSPORT_HYPERSPEED):
        raise _invalid() from None
    transport = cast(str, raw_transport)
    if _int(fields["vendor_id"]) != VENDOR_ID:
        raise _invalid() from None
    product = _int(fields["product_id"])
    if product != (PRODUCT_WIRED if transport == TRANSPORT_WIRED else PRODUCT_HYPERSPEED):
        raise _invalid() from None
    raw_ancestor = fields["usb_ancestor"]
    if not is_usb_ancestor(raw_ancestor):
        raise _invalid() from None
    return Route(
        route_id=_opaque(fields["route_id"]),
        transport=transport,
        vendor_id=VENDOR_ID,
        product_id=product,
        serial=_checked(fields["serial"], is_serial),
        generation=_seq(fields["generation"]),
        usb_ancestor=cast(str, raw_ancestor),
    )


def _narrow(value: object, kind: str) -> dict[str, object]:
    narrowed = cast("dict[str, object]", value)
    if type(value) is not dict or set(narrowed.keys()) != _KEY_SETS[kind]:
        raise _invalid() from None
    return narrowed


def _dump_route(route: Route) -> dict[str, object]:
    if route_priority(route.transport) is None or route.vendor_id != VENDOR_ID:
        raise _invalid() from None
    want = PRODUCT_WIRED if route.transport == TRANSPORT_WIRED else PRODUCT_HYPERSPEED
    if route.product_id != want:
        raise _invalid() from None
    return {
        "route_id": _opaque(route.route_id),
        "transport": route.transport,
        "vendor_id": VENDOR_ID,
        "product_id": route.product_id,
        "serial": _checked(route.serial, is_serial),
        "generation": _seq(route.generation),
        "usb_ancestor": _checked(route.usb_ancestor, is_usb_ancestor),
    }


def _routes(value: object) -> tuple[Route, ...]:
    items = cast("list[object]", value)
    if type(value) is not list or len(items) > MAX_ROUTES:
        raise _invalid() from None
    routes = tuple(_route(item) for item in items)
    ids = [route.route_id for route in routes]
    if len(set(ids)) != len(ids) or len({route.transport for route in routes}) != len(ids):
        raise _invalid() from None
    return routes


def _published(value: object) -> PublishedLease | None:
    if value is None:
        return None
    fields = _narrow(value, "published")
    return PublishedLease(
        lease_id=_opaque(fields["lease_id"]), route_id=_opaque(fields["route_id"])
    )


def dumps_snapshot(snapshot: Snapshot) -> str:
    return _dump(
        {
            "schema_version": _schema(snapshot.schema_version),
            "incarnation": _opaque(snapshot.incarnation),
            "revision": _seq(snapshot.revision),
            "routes": [_dump_route(route) for route in snapshot.routes],
            "removed_routes": [_dump_route(route) for route in snapshot.removed_routes],
            "published": (
                None
                if snapshot.published is None
                else {
                    "lease_id": _opaque(snapshot.published.lease_id),
                    "route_id": _opaque(snapshot.published.route_id),
                }
            ),
            "claim_serial": None
            if snapshot.claim_serial is None
            else _checked(snapshot.claim_serial, is_serial),
            "quarantined": _exact_bool(snapshot.quarantined, None),
        }
    )


def loads_snapshot(document: str) -> Snapshot:
    value = _load(document, "snapshot")
    routes, removed = _routes(value["routes"]), _routes(value["removed_routes"])
    if {route.route_id for route in routes} & {route.route_id for route in removed}:
        raise _invalid() from None
    raw_claim = value["claim_serial"]
    if raw_claim is not None and not is_serial(raw_claim):
        raise _invalid() from None
    claim = cast("str | None", raw_claim)
    return Snapshot(
        schema_version=_schema(value["schema_version"]),
        incarnation=_opaque(value["incarnation"]),
        revision=_seq(value["revision"]),
        routes=routes,
        removed_routes=removed,
        published=_published(value["published"]),
        claim_serial=claim,
        quarantined=_exact_bool(value["quarantined"], None),
    )


def dumps_begin_request(request: BeginRequest) -> str:
    return _dump(
        {
            "schema_version": _schema(request.schema_version),
            "incarnation": _opaque(request.incarnation),
            "revision": _seq(request.revision),
            "target_route_id": _opaque(request.target_route_id),
        }
    )


def loads_begin_request(document: str) -> BeginRequest:
    value = _load(document, "begin_request")
    return BeginRequest(
        schema_version=_schema(value["schema_version"]),
        incarnation=_opaque(value["incarnation"]),
        revision=_seq(value["revision"]),
        target_route_id=_opaque(value["target_route_id"]),
    )


def dumps_begin_reply(reply: BeginReply) -> str:
    if reply.phase != PHASE_AWAITING_CLEANUP:
        raise _invalid() from None
    return _dump(
        {
            "schema_version": _schema(reply.schema_version),
            "ticket": _opaque(reply.ticket),
            "incarnation": _opaque(reply.incarnation),
            "revision": _seq(reply.revision),
            "source_lease_id": _opt_opaque(reply.source_lease_id),
            "target_route_id": _opaque(reply.target_route_id),
            "phase": PHASE_AWAITING_CLEANUP,
        }
    )


def loads_begin_reply(document: str) -> BeginReply:
    value = _load(document, "begin_reply")
    if value["phase"] != PHASE_AWAITING_CLEANUP:
        raise _invalid() from None
    return BeginReply(
        schema_version=_schema(value["schema_version"]),
        ticket=_opaque(value["ticket"]),
        incarnation=_opaque(value["incarnation"]),
        revision=_seq(value["revision"]),
        source_lease_id=_opt_opaque(value["source_lease_id"]),
        target_route_id=_opaque(value["target_route_id"]),
        phase=PHASE_AWAITING_CLEANUP,
    )


def dumps_complete_request(request: CompleteRequest) -> str:
    return _dump(
        {
            "schema_version": _schema(request.schema_version),
            "ticket": _opaque(request.ticket),
            "source_lease_id": _opt_opaque(request.source_lease_id),
            "cleanup_complete": _exact_bool(request.cleanup_complete, True),
        }
    )


def loads_complete_request(document: str) -> CompleteRequest:
    value = _load(document, "complete_request")
    return CompleteRequest(
        schema_version=_schema(value["schema_version"]),
        ticket=_opaque(value["ticket"]),
        source_lease_id=_opt_opaque(value["source_lease_id"]),
        cleanup_complete=_exact_bool(value["cleanup_complete"], True),
    )


def dumps_ticket_request(request: OutcomeRequest) -> str:
    return _dump(
        {
            "schema_version": _schema(request.schema_version),
            "ticket": _opaque(request.ticket),
        }
    )


def loads_ticket_request(document: str) -> OutcomeRequest:
    value = _load(document, "ticket_request")
    return OutcomeRequest(
        schema_version=_schema(value["schema_version"]),
        ticket=_opaque(value["ticket"]),
    )


def dumps_outcome(outcome: Outcome) -> str:
    text = _dump(
        {
            "schema_version": _schema(outcome.schema_version),
            "ticket": _opaque(outcome.ticket),
            "status": outcome.status,
            "incarnation": _opaque(outcome.incarnation),
            "revision": _seq(outcome.revision),
            "source_lease_id": _opt_opaque(outcome.source_lease_id),
            "target_route_id": _opaque(outcome.target_route_id),
            "lease_id": outcome.lease_id,
            "remapping_ready": outcome.remapping_ready,
            "error_code": outcome.error_code,
        }
    )
    loads_outcome(text)
    return text


def loads_outcome(document: str) -> Outcome:
    value = _load(document, "outcome")
    raw_status = value["status"]
    if raw_status not in STATUSES:
        raise _invalid() from None
    status = cast(str, raw_status)
    _exact_bool(value["remapping_ready"], False)
    if value["error_code"] != ERROR_FOR_STATUS[status]:
        raise _invalid() from None
    raw_lease = value["lease_id"]
    if status == "owned":
        lease: str | None = _opaque(raw_lease)
    elif raw_lease is not None:
        raise _invalid() from None
    else:
        lease = None
    return Outcome(
        schema_version=_schema(value["schema_version"]),
        ticket=_opaque(value["ticket"]),
        status=status,
        incarnation=_opaque(value["incarnation"]),
        revision=_seq(value["revision"]),
        source_lease_id=_opt_opaque(value["source_lease_id"]),
        target_route_id=_opaque(value["target_route_id"]),
        lease_id=lease,
        remapping_ready=False,
        error_code=cast("str | None", value["error_code"]),
    )
