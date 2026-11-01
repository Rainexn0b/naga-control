"""Truthful native private-bus teardown for the handover candidate.

One owned barrier attempts remove/release/disconnect exactly once each,
despite any ordinary failure, and caches the first fixed failure. Native
teardown never reports readiness and never claims the transport is gone
unless disconnect actually succeeded. Formatted tracebacks carry no raw
serials, paths, or OS causes.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from naga_control.domain.transport_handover import CONSUMER_NAME, HandoverError


class NativeTeardownBus(Protocol):
    """Minimal native bus surface needed for truthful teardown."""

    def remove_message_handler(self, handler: Callable[..., Any]) -> None: ...

    async def release_name(self, name: str) -> object: ...

    def disconnect(self) -> None: ...


@dataclass
class NativeCloseOutcome:
    """Attempted versus confirmed native teardown state."""

    remove_attempted: bool = False
    remove_ok: bool = False
    release_attempted: bool = False
    release_ok: bool = False
    disconnect_attempted: bool = False
    disconnect_ok: bool = False
    error: HandoverError | None = None


def _fixed_unavailable() -> HandoverError:
    """Build a fixed failure with no raw cause or context chain."""
    error = HandoverError("Unavailable")
    error.__suppress_context__ = True
    try:
        error.__cause__ = None
        error.__context__ = None
    except AttributeError:
        pass
    return error


def _scrub_fixed(error: HandoverError) -> HandoverError:
    """Suppress and clear any chained raw context while keeping identity."""
    error.__suppress_context__ = True
    try:
        error.__cause__ = None
        error.__context__ = None
    except AttributeError:
        pass
    return error


async def teardown_native_bus(
    bus: NativeTeardownBus,
    watch: Callable[..., Any] | None,
    *,
    release: bool,
    disconnect: bool,
) -> NativeCloseOutcome:
    """Attempt each requested step once; never raise; cache first failure.

    ``watch`` is the installed message handler or ``None``. ``release``
    controls the consumer-name release. Every requested native call runs
    exactly once even when an earlier step fails. The first ordinary
    failure is cached as a fixed ``HandoverError``; a directly raised
    ``HandoverError`` keeps its exact object identity.
    """
    outcome = NativeCloseOutcome()
    first: HandoverError | None = None

    def _capture(raw: BaseException) -> None:
        nonlocal first
        if first is not None:
            return
        if type(raw) is HandoverError or isinstance(raw, HandoverError):
            first = _scrub_fixed(raw)
        else:
            first = _fixed_unavailable()

    remove = bus.remove_message_handler
    if watch is not None:
        outcome.remove_attempted = True
        try:
            remove(watch)
            outcome.remove_ok = True
        except asyncio.CancelledError as cancelled:
            _capture(cancelled)
        except HandoverError as failure:
            _capture(failure)
        except Exception as failure:
            _capture(failure)

    if release:
        outcome.release_attempted = True
        try:
            await bus.release_name(CONSUMER_NAME)
            outcome.release_ok = True
        except asyncio.CancelledError as cancelled:
            _capture(cancelled)
        except HandoverError as failure:
            _capture(failure)
        except Exception as failure:
            _capture(failure)

    if disconnect:
        outcome.disconnect_attempted = True
        try:
            bus.disconnect()
            outcome.disconnect_ok = True
        except asyncio.CancelledError as cancelled:
            _capture(cancelled)
        except HandoverError as failure:
            _capture(failure)
        except Exception as failure:
            _capture(failure)

    outcome.error = first
    return outcome


async def join_teardown(task: asyncio.Task[NativeCloseOutcome]) -> NativeCloseOutcome:
    """Join an owned teardown task despite repeated caller cancellation.

    The owned task is non-throwing, so this always returns its outcome and
    never raises. Caller cancellation is swallowed here; the caller
    re-raises its own primary failure or cancellation afterwards.
    """
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            continue
    try:
        return task.result()
    except asyncio.CancelledError:
        outcome = NativeCloseOutcome()
        outcome.error = _fixed_unavailable()
        return outcome
    except HandoverError as failure:
        outcome = NativeCloseOutcome()
        outcome.error = failure
        return outcome
    except Exception:
        outcome = NativeCloseOutcome()
        outcome.error = _fixed_unavailable()
        return outcome


def scrub_primary(error: HandoverError) -> HandoverError:
    """Clear chained raw context from a fixed primary while keeping identity."""
    return _scrub_fixed(error)


def failed_outcome(
    watch: Callable[..., Any] | None, *, release: bool, disconnect: bool
) -> NativeCloseOutcome:
    """Build an attempted outcome for an unreachable teardown barrier."""
    outcome = NativeCloseOutcome()
    if watch is not None:
        outcome.remove_attempted = True
    if release:
        outcome.release_attempted = True
    if disconnect:
        outcome.disconnect_attempted = True
    outcome.error = _fixed_unavailable()
    return outcome


async def teardown_construction(
    bus: NativeTeardownBus,
    watch: Callable[..., Any] | None,
    *,
    release: bool,
    disconnect: bool,
) -> NativeCloseOutcome:
    """Owned construction cleanup: each native call exactly once, never raise."""
    try:
        return await teardown_native_bus(bus, watch, release=release, disconnect=disconnect)
    except asyncio.CancelledError:
        return failed_outcome(watch, release=release, disconnect=disconnect)
    except HandoverError as failure:
        outcome = failed_outcome(watch, release=release, disconnect=disconnect)
        outcome.error = _scrub_fixed(failure)
        return outcome
    except Exception:
        return failed_outcome(watch, release=release, disconnect=disconnect)


async def join_construction_teardown(
    bus: NativeTeardownBus,
    watch: Callable[..., Any] | None,
    *,
    release: bool,
    disconnect: bool,
) -> NativeCloseOutcome:
    """Run owned construction teardown to completion despite caller cancel."""
    task: asyncio.Task[NativeCloseOutcome] = asyncio.create_task(
        teardown_construction(bus, watch, release=release, disconnect=disconnect)
    )
    return await join_teardown(task)
