"""Single-admission source-only GUI owner; no automatic reconnect or replay."""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass, replace
from typing import Literal, cast

from naga_control.config.candidate_polling import dump_candidate_polling
from naga_control.domain.candidate_polling import CandidatePollingConfiguration
from naga_control.domain.candidate_routes import CandidateRoute
from naga_control.gui.candidate_model import CandidateModel, CandidateToken, can_apply, can_restore
from naga_control.ipc.candidate_client import CandidateClient, CandidateClientError

type CandidateAction = Literal["refresh", "select", "read", "state", "apply", "restore", "export"]


@dataclass(frozen=True, slots=True)
class CandidateConnection:
    """Exclusive client plus joined bus/owner-watch cleanup, never service shutdown."""

    client: CandidateClient
    close: Callable[[], Awaitable[None]]


class CandidatePresenter:
    def __init__(
        self,
        model: CandidateModel,
        *,
        open_client: Callable[[Callable[[], None]], Awaitable[CandidateConnection]],
    ) -> None:
        self._model = model
        self._open = open_client
        self._connection: CandidateConnection | None = None
        self._pending: asyncio.Task[None] | None = None
        self._retiring: asyncio.Task[None] | None = None
        self._terminal = False
        self._close_failed = False
        self._quarantine: list[CandidateConnection] = []
        self._seen_generation: int | None = None

    async def connect(self) -> None:
        if self._terminal or self._close_failed or self._connection is not None:
            self._model.message("Disconnect the old candidate connection before connecting.")
            return
        if self._blocked():
            return
        self._retiring = None
        self._invalidate("Connecting to an existing candidate owner.")
        epoch = self._model.state.session
        await self._admit(lambda: self._connect(epoch), epoch)

    async def request(
        self, token: CandidateToken, action: CandidateAction, value: object = None
    ) -> None:
        if self._terminal or self._close_failed or self._blocked():
            return
        state = self._model.state
        if self._connection is None or token.session != state.session:
            self._model.message("Candidate connection changed. Connect or refresh explicitly.")
            return
        if action not in {"refresh", "export"} and (
            token.generation is None or token != state.token
        ):
            self._model.message("Candidate application generation changed. Refresh explicitly.")
            return
        if action == "apply" and not can_apply(state.view, value):
            self._model.message("Draft polling rate is not currently advertised and ready.")
            return
        if action == "restore" and not can_restore(state.view):
            self._model.message("Restore needs ready settings, known intent and all six rates.")
            return
        if action in {"read", "state"} and (state.view is None or state.view.dock is None):
            self._model.message("Select the dock settings route explicitly first.")
            return
        await self._admit(lambda: self._request(token, action, value), token.session)

    def _blocked(self) -> bool:
        if (self._pending is not None and not self._pending.done()) or (
            self._retiring is not None and not self._retiring.done()
        ):
            self._model.message("A candidate request or disconnect is still pending.")
            return True
        return False

    async def _admit(self, operation: Callable[[], Awaitable[None]], epoch: int) -> None:
        self._model.publish(replace(self._model.state, busy=True))
        self._pending = asyncio.create_task(self._owned(operation, epoch))
        self._pending.add_done_callback(self._observe)
        try:
            await asyncio.shield(self._pending)
        except asyncio.CancelledError:
            self._begin_disconnect("Request cancelled; hardware outcome may be unknown.")
            raise

    async def _owned(self, operation: Callable[[], Awaitable[None]], epoch: int) -> None:
        try:
            await operation()
        except Exception as error:
            if epoch == self._model.state.session:
                text = (
                    str(error)
                    if isinstance(error, CandidateClientError)
                    else "Candidate request failed; refresh or reconnect explicitly."
                )
                self._model.publish(
                    replace(self._model.state, view=None, document=None, message=text)
                )
        finally:
            retiring = self._retiring is not None and not self._retiring.done()
            self._model.publish(replace(self._model.state, busy=retiring))

    async def _connect(self, epoch: int) -> None:
        # Factory must observe this exact owner's replacement/broker loss before
        # transfer, deliver on this loop, and retire its callback during close.
        connection = await self._open(lambda: self._owner_lost(epoch))
        if epoch != self._model.state.session:
            await self._close_connection(connection)
            return
        self._connection = connection  # Own partial initial refresh before awaiting it.
        self._model.publish(replace(self._model.state, connected=True))
        view = await connection.client.snapshot()
        if epoch == self._model.state.session:
            self._seen_generation = view.generation
            self._model.publish(
                replace(
                    self._model.state,
                    view=view,
                    message="Connected. No route was selected automatically.",
                )
            )

    def _owner_lost(self, epoch: int) -> None:
        if epoch == self._model.state.session:
            self._begin_disconnect("Candidate service owner changed; reconnect explicitly.")

    async def _request(self, token: CandidateToken, action: CandidateAction, value: object) -> None:
        connection = self._connection
        assert connection is not None
        client, generation = connection.client, cast(int, token.generation)
        if action == "export":
            document = await client.configuration_document()
            if token.session == self._model.state.session:
                self._model.publish(
                    replace(
                        self._model.state,
                        document=document,
                        message="Cached requested intent exported; no hardware I/O.",
                    )
                )
            return
        if action == "refresh":
            view = await client.snapshot()
        elif action == "select":
            view = await client.select_route(generation, cast(CandidateRoute, value))
        elif action == "read":
            view = await client.read_polling(generation)
        elif action == "state":
            view = await client.get_polling_state(generation)
        elif action == "apply":
            document = dump_candidate_polling(CandidatePollingConfiguration(cast(int, value)))
            view = await client.apply_configuration(generation, document)
        elif action == "restore":
            view = await client.restore_polling(generation)
        else:
            raise CandidateClientError("InvalidConfiguration")
        if token.session != self._model.state.session:
            return
        if self._seen_generation is not None and view.generation < self._seen_generation:
            raise CandidateClientError("InvalidResponse")
        if token.generation is not None and (
            view.generation < token.generation
            or (action not in {"refresh", "select"} and view.generation != token.generation)
        ):
            raise CandidateClientError("InvalidResponse")
        self._seen_generation = view.generation
        self._model.publish(
            replace(
                self._model.state,
                view=view,
                document=None,
                message="Candidate response received. Requested, observed and pending state remain separate.",
            )
        )

    def _invalidate(self, text: str) -> None:
        self._seen_generation = None
        self._model.publish(
            replace(
                self._model.state,
                session=self._model.state.session + 1,
                connected=False,
                view=None,
                document=None,
                message=text,
            )
        )

    def _begin_disconnect(self, text: str) -> asyncio.Task[None]:
        if self._retiring is None:
            self._invalidate(text)
            self._model.publish(replace(self._model.state, busy=True))
            self._retiring = asyncio.create_task(self._drain())
            self._retiring.add_done_callback(self._observe)
        return self._retiring

    async def disconnect(self) -> None:
        await asyncio.shield(
            self._begin_disconnect("Disconnected; service settings and mappings are unchanged.")
        )

    async def close(self) -> None:
        self._terminal = True
        await self.disconnect()

    async def _drain(self) -> None:
        try:
            connection, self._connection = self._connection, None
            if connection is not None:
                await self._close_connection(connection)
            if self._pending is not None:
                with suppress(Exception, asyncio.CancelledError):
                    await self._pending
        finally:
            self._model.publish(replace(self._model.state, busy=False))

    async def _close_connection(self, connection: CandidateConnection) -> None:
        try:
            await connection.close()
        except (Exception, asyncio.CancelledError):
            self._close_failed = True
            self._quarantine.append(
                connection
            )  # A failed close is not proof of released transport.
            self._model.message("Candidate connection cleanup failed; a new connection is blocked.")

    @staticmethod
    def _observe(task: asyncio.Task[None]) -> None:
        if not task.cancelled():
            task.exception()
