"""Strict schema, bounds, and redaction tests for the handover wire codec."""

import json
import traceback

import pytest
from transport_handover_fakes import fresh_id, make_route, make_snapshot, reset_ids

from naga_control.adapters.openrazer.transport_handover_wire import (
    dumps_begin_reply,
    dumps_begin_request,
    dumps_complete_request,
    dumps_outcome,
    dumps_snapshot,
    dumps_ticket_request,
    loads_begin_reply,
    loads_begin_request,
    loads_complete_request,
    loads_outcome,
    loads_snapshot,
    loads_ticket_request,
)
from naga_control.domain.transport_handover import (
    SCHEMA_VERSION,
    BeginReply,
    BeginRequest,
    CompleteRequest,
    HandoverError,
    Outcome,
    OutcomeRequest,
    PublishedLease,
    Route,
    Snapshot,
)

SERIAL = "TESTSERIAL0001"
SECRETS = ("SECRET9SERIAL", "/sys/devices/pci0000:00/usb9/9-9", "a" * 32)


@pytest.fixture(autouse=True)
def _ids() -> None:
    reset_ids()


@pytest.fixture(autouse=True)
def _isolated_bus_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "DBUS_SESSION_BUS_ADDRESS",
        "DBUS_SYSTEM_BUS_ADDRESS",
        "DBUS_STARTER_ADDRESS",
        "DBUS_STARTER_BUS_TYPE",
    ):
        monkeypatch.delenv(var, raising=False)


def _route_doc(route: Route) -> dict[str, object]:
    return {
        "route_id": route.route_id,
        "transport": route.transport,
        "vendor_id": route.vendor_id,
        "product_id": route.product_id,
        "serial": route.serial,
        "generation": route.generation,
        "usb_ancestor": route.usb_ancestor,
    }


def _snapshot_doc(snapshot: Snapshot) -> dict[str, object]:
    published = snapshot.published
    return {
        "schema_version": snapshot.schema_version,
        "incarnation": snapshot.incarnation,
        "revision": snapshot.revision,
        "routes": [_route_doc(route) for route in snapshot.routes],
        "removed_routes": [_route_doc(route) for route in snapshot.removed_routes],
        "published": (
            None
            if published is None
            else {"lease_id": published.lease_id, "route_id": published.route_id}
        ),
        "claim_serial": snapshot.claim_serial,
        "quarantined": snapshot.quarantined,
    }


def _dump_snapshot(snapshot: Snapshot) -> str:
    return json.dumps(_snapshot_doc(snapshot), separators=(",", ":"))


def _redacted(error: HandoverError) -> None:
    text = str(error) + repr(error)
    for secret in SECRETS:
        assert secret not in text
    formatted = "".join(traceback.format_exception(type(error), error, error.__traceback__))
    for secret in SECRETS:
        assert secret not in formatted


def test_snapshot_round_trip_native_classes() -> None:
    route = make_route("wired", serial=SERIAL)
    published = PublishedLease(lease_id=fresh_id("lease"), route_id=route.route_id)
    snapshot = make_snapshot([route], published=published)
    parsed = loads_snapshot(dumps_snapshot(snapshot))
    assert parsed == snapshot
    assert type(parsed.schema_version) is int
    assert type(parsed.revision) is int
    assert type(parsed.quarantined) is bool
    assert type(parsed.routes[0].generation) is int
    assert type(parsed.routes[0].vendor_id) is int


def test_begin_complete_outcome_round_trip() -> None:
    ticket, incarnation, target = fresh_id("t"), fresh_id("i"), fresh_id("r")
    reply = loads_begin_reply(
        dumps_begin_reply(
            BeginReply(
                schema_version=SCHEMA_VERSION,
                ticket=ticket,
                incarnation=incarnation,
                revision=9,
                source_lease_id=None,
                target_route_id=target,
                phase="awaiting_cleanup",
            )
        )
    )
    assert (reply.ticket, reply.source_lease_id) == (ticket, None)
    request = loads_begin_request(
        dumps_begin_request(
            BeginRequest(
                schema_version=SCHEMA_VERSION,
                incarnation=incarnation,
                revision=9,
                target_route_id=target,
            )
        )
    )
    assert request.target_route_id == target
    complete = loads_complete_request(
        dumps_complete_request(
            CompleteRequest(
                schema_version=SCHEMA_VERSION,
                ticket=ticket,
                source_lease_id=None,
                cleanup_complete=True,
            )
        )
    )
    assert complete.cleanup_complete is True
    assert loads_ticket_request(dumps_ticket_request(OutcomeRequest(1, ticket))).ticket == ticket
    outcome = loads_outcome(
        dumps_outcome(
            Outcome(
                schema_version=SCHEMA_VERSION,
                ticket=ticket,
                status="owned",
                incarnation=incarnation,
                revision=9,
                source_lease_id=None,
                target_route_id=target,
                lease_id=fresh_id("lease"),
                remapping_ready=False,
                error_code=None,
            )
        )
    )
    assert outcome.status == "owned" and outcome.remapping_ready is False


def test_missing_extra_duplicate_keys_rejected() -> None:
    snapshot = make_snapshot([make_route("hyperspeed")])
    document = _snapshot_doc(snapshot)
    for key in ("routes", "revision", "quarantined"):
        mutated = dict(document)
        del mutated[key]
        with pytest.raises(HandoverError):
            loads_snapshot(json.dumps(mutated))
    mutated = dict(document)
    mutated["extra"] = 1
    with pytest.raises(HandoverError):
        loads_snapshot(json.dumps(mutated))
    raw = json.dumps(document)
    raw = raw.replace('"revision":', '"revision":7,"revision":8,', 1)
    with pytest.raises(HandoverError):
        loads_snapshot(raw)


def test_nonfinite_float_and_bool_coercion_rejected() -> None:
    snapshot = make_snapshot([make_route("wired")])
    document = _snapshot_doc(snapshot)
    document["revision"] = 7.0  # type: ignore[dict-item]
    with pytest.raises(HandoverError):
        loads_snapshot(json.dumps(document))
    document["revision"] = 7
    document["quarantined"] = 1  # type: ignore[dict-item]
    with pytest.raises(HandoverError):
        loads_snapshot(json.dumps(document))
    document["quarantined"] = False
    routes = document["routes"]
    assert type(routes) is list
    first = dict(routes[0])  # type: ignore[index]
    first["generation"] = True
    document["routes"] = [first]
    with pytest.raises(HandoverError):
        loads_snapshot(json.dumps(document))
    for raw in ('{"a":NaN}', '{"a":Infinity}', '{"a":-Infinity}'):
        with pytest.raises(HandoverError):
            loads_snapshot(raw)


def test_identity_product_and_dock_rejected() -> None:
    snapshot = make_snapshot([make_route("wired", serial=SERIAL)])
    document = _snapshot_doc(snapshot)
    routes = document["routes"]
    assert type(routes) is list
    first = dict(routes[0])  # type: ignore[index]
    for bad in ("short", "UPPERCASEHEX00000000000000000000", "g" * 32, 7):
        first["route_id"] = bad
        document["routes"] = [first]
        with pytest.raises(HandoverError):
            loads_snapshot(json.dumps(document))
    first["route_id"] = snapshot.routes[0].route_id
    first["transport"] = "mouse_dock_pro"
    document["routes"] = [first]
    with pytest.raises(HandoverError):
        loads_snapshot(json.dumps(document))
    first["transport"] = "wired"
    first["product_id"] = 0x00E8
    document["routes"] = [first]
    with pytest.raises(HandoverError):
        loads_snapshot(json.dumps(document))
    first["product_id"] = 0x00E7
    first["vendor_id"] = 0x1531
    document["routes"] = [first]
    with pytest.raises(HandoverError):
        loads_snapshot(json.dumps(document))
    first["vendor_id"] = 0x1532
    first["serial"] = "bad serial!"
    document["routes"] = [first]
    with pytest.raises(HandoverError):
        loads_snapshot(json.dumps(document))


def test_ancestor_lexical_and_sequence_bounds() -> None:
    snapshot = make_snapshot([make_route("wired")])
    document = _snapshot_doc(snapshot)
    routes = document["routes"]
    assert type(routes) is list
    first = dict(routes[0])  # type: ignore[index]
    for bad in (
        "/sys/fake/usb1/1-1",
        "/sys/devices/virtualfoo/usb1/1-1",
        "/sys/devices/input0/usb1/1-1",
        "/sys/devices/usb1/x x-1",
        "/sys/devices/usb1/x\x00NUL-1",
        "/sys/devices/virtual/input/event5",
        "relative/path",
        "/sys/devices/pci0000:00/usb1/",
        "/sys//devices/pci/usb1/1-1",
        "/sys/devices/pci/usb1/../1-1",
        "/sys/devices/pci/usb1/plain",
        "/sys/devices/pci/input/1-1",
        "/sys/devices/pci0000:00/usb1/" + "a" * 240 + "/1-1",
        "/sys/devices/pci0000:00/usb1/é-1",
    ):
        first["usb_ancestor"] = bad
        document["routes"] = [first]
        with pytest.raises(HandoverError):
            loads_snapshot(json.dumps(document))
    first["usb_ancestor"] = snapshot.routes[0].usb_ancestor
    for bad in (0, 2**64, -1, "7"):
        document["revision"] = bad
        with pytest.raises(HandoverError):
            loads_snapshot(json.dumps(document))
    document["revision"] = 2**64 - 1
    parsed = loads_snapshot(json.dumps(document))
    assert parsed.revision == 2**64 - 1


def test_route_collection_rules() -> None:
    first = make_route("wired", ancestor="/sys/devices/pci0000:00/usb1/1-1")
    second = make_route("wired", ancestor="/sys/devices/pci0000:00/usb1/1-2")
    with pytest.raises(HandoverError):
        loads_snapshot(_dump_snapshot(make_snapshot([first, second])))
    extra = make_route("hyperspeed", ancestor="/sys/devices/pci0000:00/usb1/1-3")
    with pytest.raises(HandoverError):
        loads_snapshot(_dump_snapshot(make_snapshot([first, extra, extra])))
    twin = make_route("hyperspeed", ancestor="/sys/devices/pci0000:00/usb1/1-3")
    snapshot = make_snapshot([first, twin], removed=[twin])
    with pytest.raises(HandoverError):
        loads_snapshot(_dump_snapshot(snapshot))
    assert loads_snapshot(_dump_snapshot(make_snapshot([]))).routes == ()


def test_outcome_status_error_mapping_and_phases() -> None:
    ticket, incarnation, target = fresh_id("t"), fresh_id("i"), fresh_id("r")

    def outcome(status: str, lease: str | None, error: str | None) -> Outcome:
        return Outcome(
            schema_version=SCHEMA_VERSION,
            ticket=ticket,
            status=status,
            incarnation=incarnation,
            revision=4,
            source_lease_id=None,
            target_route_id=target,
            lease_id=lease,
            remapping_ready=False,
            error_code=error,
        )

    assert loads_outcome(dumps_outcome(outcome("owned", fresh_id("l"), None))).status == "owned"
    for status, error in (
        ("awaiting_cleanup", None),
        ("in_progress", None),
        ("quarantined", "quarantined"),
        ("stale", "stale"),
        ("aborted", "aborted"),
    ):
        assert loads_outcome(dumps_outcome(outcome(status, None, error))).status == status
    with pytest.raises(HandoverError):
        dumps_outcome(outcome("owned", None, None))
    with pytest.raises(HandoverError):
        dumps_outcome(outcome("aborted", fresh_id("l"), "aborted"))
    with pytest.raises(HandoverError):
        dumps_outcome(outcome("stale", None, None))
    with pytest.raises(HandoverError):
        loads_outcome(
            json.dumps(
                {
                    "schema_version": 1,
                    "ticket": ticket,
                    "status": "bogus",
                    "incarnation": incarnation,
                    "revision": 4,
                    "source_lease_id": None,
                    "target_route_id": target,
                    "lease_id": None,
                    "remapping_ready": False,
                    "error_code": None,
                }
            )
        )
    with pytest.raises(HandoverError):
        dumps_begin_reply(BeginReply(1, ticket, incarnation, 4, None, target, phase="in_progress"))
    with pytest.raises(HandoverError):
        dumps_complete_request(CompleteRequest(1, ticket, None, False))


def test_document_size_bound() -> None:
    snapshot = make_snapshot([make_route("wired")], claim_serial="A" * 22, incarnation="c" * 32)
    text = dumps_snapshot(snapshot)
    assert len(text.encode("utf-8")) <= 65536
    oversized = text[:-2] + ',"pad":"' + "x" * 65536 + '"}'
    with pytest.raises(HandoverError):
        loads_snapshot(oversized)


def test_errors_are_fixed_and_redacted() -> None:
    secret_serial, secret_path, secret_token = SECRETS
    route = make_route("wired", serial=secret_serial, ancestor=secret_path)
    snapshot = make_snapshot([route])
    assert snapshot.routes[0].serial == secret_serial
    corrupt = _snapshot_doc(snapshot)
    routes = corrupt["routes"]
    assert type(routes) is list
    first = dict(routes[0])  # type: ignore[index]
    first["generation"] = "not-an-int"
    corrupt["routes"] = [first]
    try:
        loads_snapshot(json.dumps(corrupt))
        raise AssertionError("must reject")
    except HandoverError as error:
        assert error.kind == "InvalidRequest"
        _redacted(error)
    try:
        loads_begin_reply(
            json.dumps(
                {
                    "schema_version": 1,
                    "ticket": secret_token,
                    "incarnation": "z" * 32,
                    "revision": 0,
                    "source_lease_id": None,
                    "target_route_id": "q" * 32,
                    "phase": "awaiting_cleanup",
                }
            )
        )
        raise AssertionError("must reject")
    except HandoverError as error:
        _redacted(error)
