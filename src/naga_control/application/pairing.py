"""Qt-free explicit wizard state authority; failed/cancelled outcomes never replay."""

import asyncio
import threading
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import replace

from naga_control.domain.dock_pairing import (
    PairingAction,
    PairingError,
    PairingState,
    PairingToken,
    PairingView,
)
from naga_control.ports.dock_pairing import PairingPort
from naga_control.service.candidate_tasks import join_candidate_task


class PairingModel:
    def __init__(self) -> None:
        self._view = PairingView()
        self._lock = threading.Lock()
        self._listeners: list[Callable[[], None]] = []

    @property
    def view(self) -> PairingView:
        with self._lock:
            return self._view

    def listen(self, callback: Callable[[], None]) -> Callable[[], None]:
        with self._lock:
            self._listeners.append(callback)

        def remove() -> None:
            with self._lock:
                if callback in self._listeners:
                    self._listeners.remove(callback)

        return remove

    def publish(self, view: PairingView) -> None:
        with self._lock:
            self._view = view
            listeners = tuple(self._listeners)
        for callback in listeners:
            callback()


class PairingController:
    def __init__(self, model: PairingModel, port: PairingPort) -> None:
        self.model, self.port = model, port
        self._pending: asyncio.Task[None] | None = None
        self._cancel: asyncio.Task[None] | None = None
        self._close: asyncio.Task[None] | None = None
        self._proof: PairingToken | None = None
        self._uncertain = False
        self._revision = 0
        self._terminal = False

    def _publish(self, **changes: object) -> None:
        view = replace(self.model.view, **changes)
        state = view.state
        self.model.publish(
            replace(
                view,
                pair_ready=bool(
                    not self._terminal
                    and not self._uncertain
                    and view.connected
                    and not view.working
                    and not view.cancelling
                    and state is not None
                    and not state.busy
                    and state.phase == "results"
                    and state.candidates == (0xE8,)
                    and view.token == self._proof
                ),
            )
        )

    def invalidate(self) -> None:
        self._revision += 1
        self._proof = None
        self._uncertain = True
        self.port.retire()
        self._publish(
            session=self.model.view.session + 1,
            connected=False,
            state=None,
            message="Pairing owner or topology changed. Close and reconnect explicitly.",
        )

    async def connect(self) -> None:
        if self._terminal or self.model.view.session != 0:
            raise PairingError("Unavailable")
        self._publish(
            session=1, working=True, message="Connecting to the explicitly managed owner."
        )
        await self._admit(self._connect)

    async def _connect(self) -> None:
        revision = self._revision
        state = await self.port.connect()
        if revision != self._revision or self._terminal:
            return
        self._uncertain = state.phase not in {"uninitialized", "idle"} or state.busy
        self._publish(
            connected=True,
            state=state.uncertain() if self._uncertain else state,
            message="Connected. Check readiness explicitly; no scan or pairing was started.",
        )

    def can_pair(self, token: PairingToken) -> bool:
        view, state = self.model.view, self.model.view.state
        return bool(
            not self._terminal
            and not self._uncertain
            and not view.working
            and not view.cancelling
            and state is not None
            and not state.busy
            and state.phase == "results"
            and state.candidates == (0xE8,)
            and token == view.token == self._proof
        )

    async def request(
        self,
        token: PairingToken,
        action: PairingAction,
        *,
        acknowledged: bool = False,
        selected: bool = False,
    ) -> None:
        view, state = self.model.view, self.model.view.state
        if (
            self._terminal
            or view.closing
            or not view.connected
            or state is None
            or token != view.token
        ):
            raise PairingError("StaleRegistration")
        if view.working or view.cancelling:
            raise PairingError("Busy")
        if action == "scan" and (
            self._uncertain or state.phase != "idle" or state.busy or acknowledged is not True
        ):
            raise PairingError("NotReady")
        if action == "pair" and (
            not self.can_pair(token) or acknowledged is not True or selected is not True
        ):
            raise PairingError("NotReady")
        if state.busy and action != "status":
            raise PairingError("Busy")
        if action != "status":
            self._proof = None
        self._publish(working=True, message="Explicit pairing request in progress.")
        await self._admit(lambda: self._request(action, state, acknowledged))

    async def _request(self, action: PairingAction, expected: PairingState, ack: bool) -> None:
        revision = self._revision
        state = await self.port.request(action, expected, acknowledged=ack)
        if revision != self._revision or self._terminal:
            return
        if state.phase in {"uncertain", "unavailable"} or (
            action == "status" and replace(state, busy=expected.busy) != expected
        ):
            self._uncertain = True
            self._proof = None
        if action == "reconcile":
            self._uncertain = state.phase not in {"idle", "verified"}
        if (
            action in {"refresh", "scan", "pair"}
            and state.phase
            != {
                "refresh": "idle",
                "scan": "results",
                "pair": "verified",
            }[action]
        ):
            self._uncertain = True
        if self._uncertain:
            state = state.uncertain()
        self._publish(
            state=state,
            message="Outcome uncertain. Reconcile explicitly; do not retry."
            if self._uncertain
            else {
                "scan": (
                    "Scan completed. Model PID only: select explicitly and acknowledge isolation."
                    if state.candidates == (0xE8,)
                    else "Pairing blocked. The scan must report exactly one Naga V3 Pro entry."
                ),
                "pair": "Verified Naga identity received. No settings, remapping or receiver recovery applied.",
                "reconcile": "Explicit reconciliation completed; no pairing mutation was retried.",
                "refresh": "Readiness checked without scanning. Existing selection was cleared.",
                "status": "Cached status received. Uncertainty is never cleared by status alone.",
            }[action],
        )
        if action == "scan" and state.phase == "results" and state.candidates == (0xE8,):
            self._proof = self.model.view.token

    async def _admit(self, operation: Callable[[], Awaitable[None]]) -> None:
        if self._pending is not None and not self._pending.done():
            raise PairingError("Busy")
        revision = self._revision
        self._pending = asyncio.create_task(self._owned(operation, revision))
        self._pending.add_done_callback(self._observe)
        try:
            await join_candidate_task(self._pending)
        except asyncio.CancelledError:
            self.invalidate()  # Waiter cancellation is not cancellation authority over work.
            raise

    async def _owned(self, operation: Callable[[], Awaitable[None]], revision: int) -> None:
        # _connect/_request also fence their post-await publication by revision.
        try:
            if revision != self._revision:
                raise PairingError("Uncertain")
            await operation()
        except Exception as error:
            if revision == self._revision and not self._terminal:
                self._uncertain = True
                self._proof = None
                state = self.model.view.state
                self._publish(
                    state=None if state is None else state.uncertain(),
                    message=str(error)
                    if isinstance(error, PairingError)
                    else "Dock pairing: Unavailable",
                )
        finally:
            self._publish(working=False)

    async def cancel(self) -> None:
        view, state = self.model.view, self.model.view.state
        if self._terminal or not view.connected or state is None:
            raise PairingError("NotReady")
        if self._cancel is not None and not self._cancel.done():
            raise PairingError("Busy")
        # The adapter may already have queued a pair. Fence it before yielding to
        # the separate task that performs the producer's local cancellation.
        self.port.fence_pending()
        self._revision += 1
        self._proof = None
        self._uncertain = True
        self._publish(
            cancelling=True,
            state=state.uncertain(),
            message="Local cancellation requested; USB may already be in flight. No rollback promised.",
        )
        self._cancel = asyncio.create_task(self._cancel_owned(state, view.working))
        self._cancel.add_done_callback(self._observe)
        await join_candidate_task(self._cancel)

    async def _cancel_owned(self, expected: PairingState, pending: bool) -> None:
        session = self.model.view.session
        try:
            result = await self.port.cancel(expected, pending=pending)
            if session == self.model.view.session and not self._terminal:
                self._publish(state=result.uncertain())
        except Exception:
            pass  # Retain uncertainty and entered ordinary work; never query/retry.
        finally:
            self._publish(cancelling=False)

    async def close(self) -> None:
        if self._close is None:
            self._terminal = True
            self._revision += 1
            self._proof = None
            self.port.retire()  # Query-free. Closing is not a remote abort request.
            self._publish(
                session=self.model.view.session + 1,
                closing=True,
                state=None,
                message="Closing local connection; waiting for entered work, not aborting firmware.",
            )
            self._close = asyncio.create_task(self._shutdown())
            self._close.add_done_callback(self._observe)
        await join_candidate_task(self._close)

    async def _shutdown(self) -> None:
        for task in (self._pending, self._cancel):
            if task is not None:
                with suppress(Exception, asyncio.CancelledError):
                    await join_candidate_task(task)
        await self.port.close()
        self._publish(connected=False, working=False, cancelling=False)

    @staticmethod
    def _observe(task: asyncio.Task[None]) -> None:
        if not task.cancelled():
            task.exception()
