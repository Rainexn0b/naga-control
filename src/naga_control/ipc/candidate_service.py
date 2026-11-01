"""Bounded, readiness-gated candidate RPCs; legacy Service1 is not impersonated."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import cast

from dbus_next.errors import DBusError
from dbus_next.service import ServiceInterface, method

from naga_control.application.candidate_control import CandidateControl
from naga_control.domain.candidate_polling import (
    CandidateNotReadyError,
    CandidateStaleGenerationError,
    CandidateUnsupportedError,
)
from naga_control.domain.candidate_routes import (
    CandidateRoute,
    CandidateRouteBusyError,
    CandidateRouteRetiredError,
    CandidateRouteSnapshot,
)
from naga_control.domain.errors import ConfigValidationError
from naga_control.ipc.candidate_snapshot import candidate_snapshot_document
from naga_control.ports.dock_settings import MissingDockIntentError, UnsupportedDockPollRateError
from naga_control.service.hardware_worker import HardwareQueueFullError

CANDIDATE_OBJECT_PATH = "/org/nagacontrol/Candidate1"
CANDIDATE_INTERFACE = "org.nagacontrol.Candidate1"
ERROR_PREFIX = CANDIDATE_INTERFACE + ".Error"


class CandidateControlInterface(ServiceInterface):
    def __init__(
        self,
        control: CandidateControl,
        *,
        prepare_shutdown: Callable[[], Awaitable[None]],
        request_exit: Callable[[], None],
        call_limit: int = 16,
    ) -> None:
        if type(call_limit) is not int or call_limit < 1:
            raise ValueError("candidate call limit must be a positive integer")
        super().__init__(CANDIDATE_INTERFACE)
        self._control = control
        self._prepare_shutdown = prepare_shutdown
        self._request_exit = request_exit
        self._limit = call_limit
        self._admitted = 0
        self._ready = asyncio.Event()
        self._unavailable = False
        self._prepare_task: asyncio.Task[None] | None = None
        self._prepared = False

    def mark_ready(self) -> None:
        if not self._unavailable:
            self._ready.set()

    def mark_unavailable(self) -> None:
        self._unavailable = True
        self._ready.set()

    async def _guarded[T](
        self, operation: Callable[[], Awaitable[T]], *, shutdown: bool = False
    ) -> T:
        if self._admitted >= self._limit:
            raise DBusError(ERROR_PREFIX + ".Busy", "Candidate request limit reached.") from None
        self._admitted += 1
        try:
            await self._ready.wait()
            if self._unavailable and not (shutdown and self._prepare_task is not None):
                raise DBusError(ERROR_PREFIX + ".Unavailable", "Candidate service is unavailable.")
            return await operation()
        except asyncio.CancelledError:
            raise
        except Exception as error:
            raise _wire_error(error) from None
        finally:
            self._admitted -= 1

    async def _snapshot(self) -> str:
        return candidate_snapshot_document(self._control.snapshot)

    async def _configuration(self) -> str:
        return self._control.configuration_document()

    @staticmethod
    async def _result(operation: Awaitable[CandidateRouteSnapshot]) -> str:
        return candidate_snapshot_document(await operation)

    async def _prepare(self) -> None:
        if self._prepare_task is None:
            self.mark_unavailable()
            self._prepare_task = asyncio.create_task(self._prepare_owned())
            self._prepare_task.add_done_callback(
                lambda task: None if task.cancelled() else task.exception()
            )
        await asyncio.shield(self._prepare_task)
        self._prepared = True

    async def _prepare_owned(self) -> None:
        await self._prepare_shutdown()

    async def _exit(self) -> None:
        if not self._prepared:
            raise DBusError(ERROR_PREFIX + ".Unavailable", "Candidate service is unavailable.")
        self._request_exit()

    @method()
    async def GetSnapshot(  # pyright: ignore[reportUnknownParameterType]
        self,
    ) -> "s":  # noqa: F821  # pyright: ignore[reportUndefinedVariable, reportUnknownParameterType]
        return await self._guarded(self._snapshot)

    @method()
    async def GetPollingConfiguration(  # pyright: ignore[reportUnknownParameterType]
        self,
    ) -> "s":  # noqa: F821  # pyright: ignore[reportUndefinedVariable, reportUnknownParameterType]
        return await self._guarded(self._configuration)

    @method()
    async def SelectRoute(  # pyright: ignore[reportUnknownParameterType]
        self,
        generation: "t",  # noqa: F821  # pyright: ignore[reportUndefinedVariable, reportUnknownParameterType]
        route: "s",  # noqa: F821  # pyright: ignore[reportUndefinedVariable, reportUnknownParameterType]
    ) -> "s":  # noqa: F821  # pyright: ignore[reportUndefinedVariable, reportUnknownParameterType]
        return await self._guarded(
            lambda: self._result(
                self._control.select_route(cast(int, generation), cast(CandidateRoute, route))
            )
        )

    @method()
    async def ReadPolling(  # pyright: ignore[reportUnknownParameterType]
        self,
        generation: "t",  # noqa: F821  # pyright: ignore[reportUndefinedVariable, reportUnknownParameterType]
    ) -> "s":  # noqa: F821  # pyright: ignore[reportUndefinedVariable, reportUnknownParameterType]
        return await self._guarded(
            lambda: self._result(self._control.read_polling(cast(int, generation)))
        )

    @method()
    async def GetPollingState(  # pyright: ignore[reportUnknownParameterType]
        self,
        generation: "t",  # noqa: F821  # pyright: ignore[reportUndefinedVariable, reportUnknownParameterType]
    ) -> "s":  # noqa: F821  # pyright: ignore[reportUndefinedVariable, reportUnknownParameterType]
        return await self._guarded(
            lambda: self._result(self._control.get_polling_state(cast(int, generation)))
        )

    @method()
    async def ApplyPollingConfiguration(  # pyright: ignore[reportUnknownParameterType]
        self,
        generation: "t",  # noqa: F821  # pyright: ignore[reportUndefinedVariable, reportUnknownParameterType]
        document: "s",  # noqa: F821  # pyright: ignore[reportUndefinedVariable, reportUnknownParameterType]
    ) -> "s":  # noqa: F821  # pyright: ignore[reportUndefinedVariable, reportUnknownParameterType]
        return await self._guarded(
            lambda: self._result(
                self._control.apply_configuration(cast(int, generation), cast(str, document))
            )
        )

    @method()
    async def RestorePolling(  # pyright: ignore[reportUnknownParameterType]
        self,
        generation: "t",  # noqa: F821  # pyright: ignore[reportUndefinedVariable, reportUnknownParameterType]
    ) -> "s":  # noqa: F821  # pyright: ignore[reportUndefinedVariable, reportUnknownParameterType]
        return await self._guarded(
            lambda: self._result(self._control.restore_polling(cast(int, generation)))
        )

    @method()
    async def PrepareShutdown(self) -> None:
        await self._guarded(self._prepare, shutdown=True)

    @method()
    async def Exit(self) -> None:
        await self._guarded(self._exit, shutdown=True)


def _wire_error(error: Exception) -> DBusError:
    if isinstance(error, (CandidateRouteBusyError, HardwareQueueFullError)):
        return DBusError(ERROR_PREFIX + ".Busy", "Candidate request limit reached.")
    if isinstance(error, (CandidateStaleGenerationError, CandidateRouteRetiredError)):
        return DBusError(
            ERROR_PREFIX + ".StaleGeneration", "Candidate application generation changed."
        )
    if isinstance(error, (CandidateUnsupportedError, UnsupportedDockPollRateError)):
        return DBusError(
            ERROR_PREFIX + ".NotSupported", "Candidate polling operation is unsupported."
        )
    if isinstance(error, (CandidateNotReadyError, MissingDockIntentError)):
        return DBusError(
            ERROR_PREFIX + ".NotReady", "Candidate polling intent or readiness is unavailable."
        )
    if isinstance(error, (ConfigValidationError, ValueError)):
        return DBusError(
            ERROR_PREFIX + ".InvalidConfiguration", "Invalid candidate polling request."
        )
    return DBusError(ERROR_PREFIX + ".Unavailable", "Candidate service is unavailable.")
