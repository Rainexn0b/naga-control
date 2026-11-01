# SPDX-License-Identifier: GPL-2.0-or-later
"""Pure release-control marshaling plus clean-proof diagnostics.

Shared by the private-bus producer server (system python) and the
Naga interop tests (venv). Stdlib only; no bus, hardware, or Qt.
"""

from __future__ import annotations

from typing import Any


def apply_set_fail(provider: Any, target: str, value: Any) -> None:
    """Marshal a staged failure flag, including release controls."""
    flag = Exception("staged") if value else None
    if target == "drain":
        provider.fail_drain = flag
    elif target == "retire":
        provider.fail_retire = flag
    elif target == "provisional":
        provider.fail_provisional = flag
    elif target == "publish":
        provider.fail_publish = flag
    elif target == "fence":
        provider.fail_fence = flag
    elif target == "release":
        provider.fail_release = flag
    elif target == "snapshot":
        provider.fail_snapshot = flag
    elif target == "resource_close_provisional":
        if value:
            provider.fail_close_kinds.add("provisional")
        else:
            provider.fail_close_kinds.discard("provisional")
    elif target == "resource_close_published":
        if value:
            provider.fail_close_kinds.add("published")
        else:
            provider.fail_close_kinds.discard("published")
    else:
        raise ValueError("bad fail target")


def apply_inject(provider: Any, op: str) -> dict[str, Any]:
    """Marshal a resource-injection control; never touches hardware."""
    if op == "inject_unknown":
        provider.inject_unknown()
        return {"injected": True, "held": int(provider.held_count())}
    if op == "clear_provisional":
        provider.clear_provisional_without_close()
        return {"cleared": True, "held": int(provider.held_count())}
    raise ValueError("unknown inject op")


def build_ledger_reply(
    cid: Any,
    broker: Any,
    worker: Any,
    provider: Any,
    ledger: list[str],
    rpc_counts: dict[str, int],
    loop_errors: list[str],
) -> dict[str, Any]:
    """Build the ledger reply with shutdown release-proof diagnostics."""
    pending = broker._pending
    try:
        worker_pending = worker.pending_count()
    except Exception:
        worker_pending = -1
    try:
        active_rpc = int(broker._active_rpc)
    except Exception:
        active_rpc = -1
    try:
        held = int(provider.held_count())
    except Exception:
        held = -1
    try:
        provisional_held = provider._provisional is not None
    except Exception:
        provisional_held = True
    return {
        "id": cid,
        "ledger": list(ledger),
        "drain_calls": provider.drain_calls,
        "retire_calls": provider.retire_calls,
        "provisional_calls": provider.provisional_calls,
        "publish_calls": provider.publish_calls,
        "release_calls": getattr(provider, "release_calls", -1),
        "verify_calls": getattr(provider, "verify_calls", -1),
        "held": held,
        "provisional_held": bool(provisional_held),
        "pending": pending["ticket"] if pending else None,
        "quarantined": bool(broker._reg.is_quarantined() or broker._candidate.quarantined),
        "published_none": provider.published is None,
        "rpc": dict(rpc_counts),
        "worker_pending": worker_pending,
        "active_rpc": active_rpc,
        "loop_errors": list(loop_errors),
    }


def assert_clean_release_proof(reply: dict[str, Any]) -> dict[str, Any]:
    """Assert a positive shutdown proof: zero held, verified, no late publish."""
    assert reply.get("held") == 0, reply
    assert reply.get("provisional_held") is False, reply
    assert reply.get("published_none") is True, reply
    assert (reply.get("release_calls") or 0) >= 1, reply
    assert (reply.get("verify_calls") or 0) >= 1, reply
    assert reply.get("loop_errors") == [], reply
    return {
        "held": 0,
        "release_calls": int(reply.get("release_calls") or 0),
        "verify_calls": int(reply.get("verify_calls") or 0),
        "publish_calls": int(reply.get("publish_calls") or 0),
    }


def assert_failed_release_barrier(reply: dict[str, Any]) -> dict[str, Any]:
    """Assert a fail-closed barrier: quarantine kept, no clean proof."""
    assert reply.get("quarantined") is True, reply
    assert (reply.get("release_calls") or 0) >= 1, reply
    return {
        "held": reply.get("held"),
        "release_calls": int(reply.get("release_calls") or 0),
        "quarantined": True,
    }
