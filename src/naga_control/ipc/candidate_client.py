"""Qt-free Candidate1 calls, pinned to an existing unique owner without activation."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Literal, Protocol, cast

from dbus_next.constants import MessageType
from dbus_next.errors import DBusError
from dbus_next.message import Message
from dbus_next.validators import is_bus_name_valid

from naga_control.config.candidate_polling import dump_candidate_polling, parse_candidate_polling
from naga_control.domain.candidate_routes import CandidateRoute
from naga_control.ipc.candidate_service import (
    CANDIDATE_INTERFACE,
    CANDIDATE_OBJECT_PATH,
    ERROR_PREFIX,
)
from naga_control.ipc.candidate_state import CandidateView, parse_candidate_snapshot
from naga_control.ipc.service import BUS_NAME

type CandidateErrorKind = Literal[
    "Busy",
    "StaleGeneration",
    "NotSupported",
    "NotReady",
    "InvalidConfiguration",
    "Unavailable",
    "InvalidResponse",
]
_MESSAGES: dict[CandidateErrorKind, str] = {
    "Busy": "Candidate request is busy.",
    "StaleGeneration": "Candidate application generation changed. Refresh explicitly.",
    "NotSupported": "Candidate polling operation is unsupported.",
    "NotReady": "Candidate polling intent or readiness is unavailable.",
    "InvalidConfiguration": "Invalid candidate polling request.",
    "Unavailable": "Candidate service is unavailable. Reconnect explicitly.",
    "InvalidResponse": "Invalid candidate service response.",
}


class CandidateClientError(RuntimeError):
    def __init__(self, kind: CandidateErrorKind) -> None:
        self.kind = kind
        super().__init__(_MESSAGES[kind])


class CandidateCalls(Protocol):
    async def call_get_snapshot(self) -> str: ...
    async def call_get_polling_configuration(self) -> str: ...
    async def call_select_route(self, generation: int, route: str) -> str: ...
    async def call_read_polling(self, generation: int) -> str: ...
    async def call_get_polling_state(self, generation: int) -> str: ...
    async def call_apply_polling_configuration(self, generation: int, document: str) -> str: ...
    async def call_restore_polling(self, generation: int) -> str: ...
    async def call_prepare_shutdown(self) -> None: ...
    async def call_exit(self) -> None: ...


def _generation(value: int) -> None:
    if type(value) is not int or not 0 <= value < 2**64:
        raise CandidateClientError("InvalidConfiguration")


async def _call[T](operation: Callable[[], Awaitable[T]]) -> T:
    try:
        return await operation()
    except asyncio.CancelledError:
        raise
    except DBusError as error:
        name = getattr(error, "type", None)
        for kind in _MESSAGES:
            if kind != "InvalidResponse" and name == ERROR_PREFIX + "." + kind:
                raise CandidateClientError(kind) from None
        raise CandidateClientError("Unavailable") from None
    except Exception:
        raise CandidateClientError("Unavailable") from None


class CandidateClient:
    """No constructor I/O, retries, implicit state queries or direct-route fallback."""

    def __init__(self, calls: CandidateCalls) -> None:
        self._calls = calls

    async def _snapshot(self, operation: Callable[[], Awaitable[str]]) -> CandidateView:
        document = await _call(operation)
        try:
            return parse_candidate_snapshot(document)
        except ValueError:
            raise CandidateClientError("InvalidResponse") from None

    async def snapshot(self) -> CandidateView:
        return await self._snapshot(self._calls.call_get_snapshot)

    async def configuration_document(self) -> str:
        document = await _call(self._calls.call_get_polling_configuration)
        try:
            return dump_candidate_polling(parse_candidate_polling(document))
        except ValueError:
            raise CandidateClientError("InvalidResponse") from None

    async def select_route(self, generation: int, route: CandidateRoute) -> CandidateView:
        _generation(generation)
        if type(route) is not str or route not in {"direct", "dock_settings"}:
            raise CandidateClientError("InvalidConfiguration")
        return await self._snapshot(lambda: self._calls.call_select_route(generation, route))

    async def read_polling(self, generation: int) -> CandidateView:
        _generation(generation)
        return await self._snapshot(lambda: self._calls.call_read_polling(generation))

    async def get_polling_state(self, generation: int) -> CandidateView:
        _generation(generation)
        return await self._snapshot(lambda: self._calls.call_get_polling_state(generation))

    async def apply_configuration(self, generation: int, document: str) -> CandidateView:
        _generation(generation)
        try:
            if parse_candidate_polling(document).requested is None:
                raise ValueError
        except ValueError:
            raise CandidateClientError("InvalidConfiguration") from None
        return await self._snapshot(
            lambda: self._calls.call_apply_polling_configuration(generation, document)
        )

    async def restore_polling(self, generation: int) -> CandidateView:
        _generation(generation)
        return await self._snapshot(lambda: self._calls.call_restore_polling(generation))

    async def prepare_shutdown(self) -> None:
        await _call(self._calls.call_prepare_shutdown)

    async def exit(self) -> None:
        await _call(self._calls.call_exit)


class CandidateProxy(Protocol):
    def get_interface(self, name: str) -> CandidateCalls: ...


class CandidateClientBus(Protocol):
    async def call(self, message: Message) -> Message | None: ...
    async def introspect(self, name: str, path: str) -> object: ...
    def get_proxy_object(self, name: str, path: str, introspection: object) -> CandidateProxy: ...


async def _owner(bus: CandidateClientBus) -> str:
    reply = await bus.call(
        Message(
            destination="org.freedesktop.DBus",
            path="/org/freedesktop/DBus",
            interface="org.freedesktop.DBus",
            member="GetNameOwner",
            signature="s",
            body=[BUS_NAME],
        )
    )
    if (
        reply is None
        or reply.message_type != MessageType.METHOD_RETURN
        or reply.signature != "s"
        or len(reply.body) != 1
    ):
        raise ValueError
    owner = cast(object, reply.body[0])
    if type(owner) is not str or not owner.startswith(":") or not is_bus_name_valid(owner):
        raise ValueError
    return owner


async def connect_candidate_client(bus: CandidateClientBus) -> CandidateClient:
    """Caller owns the supplied bus, including failed connection/proxy acquisition.

    GetNameOwner never activates a service. All introspection/RPCs target that
    exact unique owner, never a later process with a reset outer generation.
    """
    try:
        owner = await _owner(bus)
        tree = await bus.introspect(owner, CANDIDATE_OBJECT_PATH)
        proxy = bus.get_proxy_object(owner, CANDIDATE_OBJECT_PATH, tree)
        calls = proxy.get_interface(CANDIDATE_INTERFACE)
        if await _owner(bus) != owner:
            raise ValueError
        return CandidateClient(calls)
    except asyncio.CancelledError:
        raise
    except Exception:
        raise CandidateClientError("Unavailable") from None
