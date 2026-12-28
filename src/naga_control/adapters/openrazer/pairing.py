"""Explicit, owner-pinned OpenRazer pairing RPCs; no discovery, retry or activation."""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import replace
from typing import cast

from dbus_next.constants import MessageFlag, MessageType
from dbus_next.message import Message

from naga_control.adapters.openrazer.pairing_wire import (
    PAIRING_INTERFACE,
    pairing_capabilities,
    pairing_methods,
    pairing_state,
)
from naga_control.domain.dock_pairing import (
    MAX_PAIRING_TOKEN,
    PairingAction,
    PairingError,
    PairingState,
    PairingTarget,
)
from naga_control.ipc.candidate_watch import CandidateBusWatch, CandidateWatchBus
from naga_control.ipc.candidate_watch_owner import CandidateWatchOwner
from naga_control.service.candidate_tasks import join_candidate_task


def _observe[T](task: asyncio.Task[T]) -> None:
    if not task.cancelled():
        task.exception()


class OpenRazerPairing:
    def __init__(
        self,
        target: PairingTarget,
        *,
        bus_factory: Callable[[], Awaitable[CandidateWatchBus]],
        invalidated: Callable[[], None],
        timeout: float = 45,
    ) -> None:
        if type(timeout) not in (int, float) or not 0.1 <= timeout <= 120:
            raise ValueError("Pairing requires a bounded RPC timeout.")
        self.target, self._factory, self._invalidated = target, bus_factory, invalidated
        self._timeout = timeout
        self._bus: CandidateWatchBus | None = None
        self._watch: CandidateBusWatch | None = None
        self._owner: CandidateWatchOwner | None = None
        self._snapshot: PairingState | None = None
        self._retired = False
        self._cancel_epoch = 0
        self._opening: asyncio.Task[PairingState] | None = None
        self._active: asyncio.Task[PairingState] | None = None
        self._cancelling: asyncio.Task[PairingState] | None = None
        self._close: asyncio.Task[None] | None = None

    def _lost(self) -> None:
        self._retired = True
        self._invalidated()

    def _current(self) -> None:
        if self._retired or self._watch is None:
            raise PairingError("Unavailable")
        try:
            self._watch.check(self.target.owner)
        except Exception:
            raise PairingError("Unavailable") from None

    async def connect(self) -> PairingState:
        if self._opening is not None or self._retired:
            raise PairingError("Unavailable")
        self._opening = asyncio.create_task(self._connect())
        self._opening.add_done_callback(_observe)
        return await join_candidate_task(self._opening)

    async def _connect(self) -> PairingState:
        try:
            self._bus = await self._factory()  # Factory owns failed pre-transfer acquisition.
            self._watch = CandidateBusWatch(
                self._bus,
                "org.razer",
                invalidate=self._lost,
                lost=self._lost,
            )
            self._owner = CandidateWatchOwner(self._bus, self._watch)
            if self._retired:
                raise PairingError("Unavailable")
            await self._watch.start()
            self._current()
            xml = await self._rpc(
                "Introspect", "", [], "s", interface="org.freedesktop.DBus.Introspectable"
            )
            pairing_methods(xml)
            pairing_capabilities(await self._rpc("getPairingCapabilities", "", [], "a{sv}"))
            state = await self._state()
            await self._watch.verify_owner(self.target.owner)
            self._current()
            return state  # No RF scan, readiness refresh, selection or reconciliation.
        except PairingError:
            raise
        except Exception:
            raise PairingError("Unavailable") from None

    async def _rpc(
        self,
        member: str,
        signature: str,
        body: list[object],
        output: str,
        *,
        interface: str = PAIRING_INTERFACE,
    ) -> object:
        self._current()
        assert self._bus is not None
        try:
            async with asyncio.timeout(self._timeout):
                reply = await self._bus.call(
                    Message(
                        destination=self.target.owner,
                        path=self.target.path,
                        interface=interface,
                        member=member,
                        signature=signature,
                        body=body,
                        flags=MessageFlag.NO_AUTOSTART,
                    )
                )
        except Exception:
            raise PairingError("Uncertain" if signature else "Unavailable") from None
        self._current()
        if reply is None:
            raise PairingError("InvalidResponse")
        if reply.message_type == MessageType.ERROR:
            if reply.sender != self.target.owner:
                raise PairingError("Unavailable")
            code = (reply.error_name or "").removeprefix("org.razer.Error.")
            try:
                raise PairingError(code)
            except ValueError:
                raise PairingError("Unavailable") from None
        if (
            reply.message_type != MessageType.METHOD_RETURN
            or reply.sender != self.target.owner
            or reply.signature != output
            or len(reply.body) != 1
        ):
            raise PairingError("InvalidResponse")
        return cast(object, reply.body[0])

    def _accept(self, raw: object, expected_operation: int | None = None) -> PairingState:
        state = pairing_state(raw, self.target)
        previous = self._snapshot
        if previous is not None and (
            state.generation != previous.generation or state.operation < previous.operation
        ):
            raise PairingError("StaleRegistration")
        if expected_operation is not None and state.operation != expected_operation:
            raise PairingError("StaleRegistration")
        self._snapshot = state
        return state

    async def _state(self) -> PairingState:
        return self._accept(await self._rpc("getPairingState", "", [], "a{sv}"))

    async def request(
        self,
        action: PairingAction,
        expected: PairingState,
        *,
        acknowledged: bool = False,
    ) -> PairingState:
        self._current()
        if any(task is not None and not task.done() for task in (self._active, self._cancelling)):
            raise PairingError("Busy")
        snapshot = self._snapshot
        if snapshot is None or expected.generation != snapshot.generation:
            raise PairingError("StaleRegistration")
        # A successful RPC can advance the adapter before a cached settle read fails.
        # Only explicit recovery may bridge that single unreported operation.
        if expected.operation != snapshot.operation and not (
            expected.phase == "uncertain"
            and action in {"status", "reconcile"}
            and snapshot.operation == expected.operation + 1
        ):
            raise PairingError("StaleRegistration")
        if action not in {"status", "refresh", "scan", "pair", "reconcile"}:
            raise PairingError("InvalidArgument")
        if action in {"scan", "pair"} and acknowledged is not True:
            raise PairingError("InvalidArgument")
        if action != "status" and expected.operation >= MAX_PAIRING_TOKEN - 1:
            raise PairingError("Unavailable")
        self._active = asyncio.create_task(self._request(action, expected, self._cancel_epoch))
        self._active.add_done_callback(_observe)
        return await join_candidate_task(self._active)

    def _check_epoch(self, epoch: int) -> None:
        if epoch != self._cancel_epoch:
            raise PairingError("Uncertain")

    async def _request(
        self, action: PairingAction, expected: PairingState, epoch: int
    ) -> PairingState:
        self._check_epoch(epoch)
        if action == "status":
            state = await self._state()
            self._check_epoch(epoch)
            return state
        if action == "reconcile":
            current = (
                await self._state()
            )  # Explicit reconciliation only, never error recovery polling.
            self._check_epoch(epoch)
            if current.operation not in {expected.operation, expected.operation + 1}:
                raise PairingError("StaleRegistration")
            if current.busy:
                raise PairingError("Busy")
            if current.operation >= MAX_PAIRING_TOKEN - 1:
                raise PairingError("Unavailable")
            expected = current
        method, signature, tail = {
            "refresh": ("refreshPairing", "tt", []),
            "scan": ("scanNearby", "ttb", [True]),
            "pair": ("pairNearby", "ttqb", [0xE8, True]),
            "reconcile": ("reconcilePairing", "tt", []),
        }[action]
        raw = await self._rpc(
            method, signature, [expected.generation, expected.operation, *tail], "a{sv}"
        )
        self._check_epoch(epoch)
        state = self._accept(raw, expected.operation + 1)
        # Successful commitment can precede backend callback drain. This bounded
        # cached-only settle is never entered after an error/timeout/cancellation.
        for _ in range(40):
            if not state.busy:
                return state
            await asyncio.sleep(0.05)
            self._check_epoch(epoch)
            current = await self._state()
            self._check_epoch(epoch)
            if replace(current, busy=state.busy) != state:
                raise PairingError("Uncertain")
            state = current
        raise PairingError("Uncertain")

    def fence_pending(self) -> None:
        self._cancel_epoch += 1

    async def cancel(self, expected: PairingState, *, pending: bool) -> PairingState:
        self._current()
        if self._cancelling is not None and not self._cancelling.done():
            raise PairingError("Busy")
        self.fence_pending()
        self._cancelling = asyncio.create_task(self._cancel(expected, pending))
        self._cancelling.add_done_callback(_observe)
        return await join_candidate_task(self._cancelling)

    async def _cancel(self, expected: PairingState, pending: bool) -> PairingState:
        state = await self._state()  # Explicit cancel intent may query cached admission.
        if state.generation != expected.generation or state.operation not in {
            expected.operation,
            expected.operation + int(pending),
        }:
            raise PairingError("StaleRegistration")
        raw = await self._rpc("cancelPairing", "tt", [state.generation, state.operation], "a{sv}")
        return self._accept(raw, state.operation)

    def retire(self) -> None:
        self._retired = True
        if self._watch is not None:
            self._watch.retire()

    async def close(self) -> None:
        self.retire()
        if self._close is None:
            self._close = asyncio.create_task(self._shutdown())
            self._close.add_done_callback(_observe)
        await join_candidate_task(self._close)

    async def _shutdown(self) -> None:
        for task in (self._opening, self._active, self._cancelling):
            if task is not None:
                with suppress(Exception, asyncio.CancelledError):
                    await join_candidate_task(task)
        if self._owner is not None:
            await self._owner.close()
