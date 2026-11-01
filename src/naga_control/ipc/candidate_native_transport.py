"""Narrow pinned dbus-next seam: own the socket before library construction."""

import asyncio
import hashlib
import json
import socket
from collections.abc import Callable
from contextlib import suppress
from importlib import import_module, metadata
from pathlib import Path
from typing import Protocol, cast
from urllib.parse import unquote_to_bytes

from naga_control.ipc.candidate_gui_bus import ConnectedCandidateGuiBus
from naga_control.ipc.candidate_preflight import (
    CandidateStartupCleanupError,
    CandidateStartupError,
    candidate_process_preflight,
)
from naga_control.service.candidate_tasks import join_candidate_task


class NativeRawBus(ConnectedCandidateGuiBus, Protocol):
    async def connect(self) -> object: ...


class _Closeable(Protocol):
    def close(self) -> None: ...


def reviewed_bus_class() -> type[NativeRawBus]:
    """Reject the installed baseline before sockets; no dependency monkeypatch.

    The private socket/finalization/auth-reader seams apply only to these reviewed
    bytes. This verifies the materialized wheel, not a signed installation.
    """
    try:
        pin: dict[str, object] = json.loads(
            Path(__file__).with_name("candidate_dbus_next.json").read_text("ascii")
        )
        package = import_module("dbus_next")
        assert package.__file__ is not None
        root = Path(package.__file__).resolve().parent.parent
        distribution = metadata.distribution("dbus-next")
        if distribution.version != pin["version"]:
            raise ValueError
        members = cast(dict[str, str], pin["members_sha256"])
        for name, digest in members.items():
            path = root / name
            if Path(str(distribution.locate_file(name))).resolve() != path:
                raise ValueError
            if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise ValueError
        aio = import_module("dbus_next.aio.message_bus")
        base = import_module("dbus_next.message_bus")
        if (
            Path(aio.__file__ or "").resolve() != root / "dbus_next/aio/message_bus.py"
            or Path(base.__file__ or "").resolve() != root / "dbus_next/message_bus.py"
        ):
            raise ValueError
        return cast(type[NativeRawBus], aio.MessageBus)
    except Exception:
        raise CandidateStartupError(
            "Candidate requires the exact reviewed dependency payload."
        ) from None


class NativeTransport:
    """Inert until connect. Never call dbus-next's blocking socket constructor.

    Its _setup_socket is replaced only on a per-acquisition subclass, with an
    already owned nonblocking UNIX socket/stream. Its original _finalize is
    guarded against re-entry/fd reuse; auth reads reject EOF/oversized lines.
    No global library or loop hook changes.
    """

    def __init__(self) -> None:
        self.raw: NativeRawBus | None = None
        self.socket: socket.socket | None = None
        self.stream: _Closeable | None = None
        self._abort: Callable[[], None] | None = None
        self._finalize_started = False
        self._closed = False
        self._error: CandidateStartupCleanupError | None = None
        self._entered = False
        self._disconnected: asyncio.Task[None] | None = None

    async def connect(self, address: str) -> NativeRawBus:
        if self._entered or self._closed:
            raise CandidateStartupError("Candidate native transport cannot be reopened.")
        self._entered = True
        candidate_process_preflight(address)
        base = reviewed_bus_class()  # Before allocating any native resource.
        fields = dict(part.split("=", 1) for part in address[5:].split(","))
        target = unquote_to_bytes(fields.get("path", fields.get("abstract", "")))
        if "abstract" in fields:
            target = b"\0" + target
        self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.socket.setblocking(False)
        self.stream = self.socket.makefile("rwb")
        fd = self.socket.fileno()
        loop, sock = asyncio.get_running_loop(), self.socket

        def setup(raw: object) -> None:
            vars(raw).update(_sock=self.socket, _stream=self.stream, _fd=fd)

        base_finalize = cast(Callable[[object, object], None], vars(base)["_finalize"])

        async def auth_readline(_raw: object) -> str:
            # Upstream loops forever on EOF and has no line bound. Keep its
            # authenticator, but bound this owned socket's pre-transfer reads.
            line = bytearray()
            for _ in range(4096):
                part = await loop.sock_recv(sock, 1)
                if not part:
                    raise CandidateStartupError("Candidate authentication transport closed.")
                line.extend(part)
                if line.endswith(b"\r\n"):
                    return line[:-2].decode("ascii")
            raise CandidateStartupError("Candidate authentication response exceeds its bound.")

        def finalize(raw: object, error: object = None) -> None:
            if self._finalize_started:
                return
            self._finalize_started = True
            try:
                base_finalize(raw, error)
            except Exception:
                self._error = CandidateStartupCleanupError("Candidate native finalization failed.")
                raise self._error from None

        owned = cast(
            type[NativeRawBus],
            type(
                "CandidateMessageBus",
                (base,),
                {
                    "_setup_socket": setup,
                    "_finalize": finalize,
                    "_auth_readline": auth_readline,
                },
            ),
        )
        # Base construction now only binds the already owned socket; no connect.
        self.raw = cast(Callable[..., NativeRawBus], owned)(bus_address=address)
        self._abort = lambda: finalize(self.raw)
        self._disconnected = asyncio.create_task(self._wait_native())
        self._disconnected.add_done_callback(
            lambda task: None if task.cancelled() else task.exception()
        )
        await asyncio.get_running_loop().sock_connect(self.socket, target)
        if await self.raw.connect() is not self.raw:
            raise CandidateStartupError("Candidate native connection identity changed.")
        return self.raw

    async def _wait_native(self) -> None:
        assert self.raw is not None
        with suppress(Exception):  # An exceptional completion also confirms transport loss.
            await self.raw.wait_for_disconnect()

    async def wait_for_disconnect(self) -> None:
        if self._disconnected is not None:
            await join_candidate_task(self._disconnected)

    def close(self, *, abort: bool = False) -> None:
        """One attempt per handle; abort finalizes entered auth/Hello first."""
        if not self._closed:
            self._closed = True
            if abort and self._abort is not None and not self._finalize_started:
                try:
                    self._abort()
                except Exception:
                    self._error = CandidateStartupCleanupError(
                        "Candidate native finalization failed."
                    )
            for handle in (self.stream, self.socket):
                if handle is not None:
                    try:
                        handle.close()
                    except Exception:
                        self._error = self._error or CandidateStartupCleanupError(
                            "Candidate native descriptor cleanup failed."
                        )
        if self._error is not None:
            raise self._error from None
