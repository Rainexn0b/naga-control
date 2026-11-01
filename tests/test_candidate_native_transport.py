"""Pinned per-instance transport seam; fake constructors and owned handles only."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest
from candidate_lifecycle_fakes import no_lifecycle_loop_errors as no_lifecycle_loop_errors
from candidate_native_fakes import Raw, Socket
from candidate_startup_fakes import ADDRESS
from candidate_startup_fakes import candidate_process as candidate_process

from naga_control.ipc import candidate_native_transport as module
from naga_control.ipc import candidate_preflight
from naga_control.ipc.candidate_native_transport import NativeRawBus, NativeTransport
from naga_control.ipc.candidate_preflight import CandidateStartupCleanupError, CandidateStartupError


@pytest.fixture
async def transport(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> tuple[NativeTransport, Socket, list[bytes]]:
    sock = Socket()
    targets: list[bytes] = []
    Raw.made.clear()
    monkeypatch.setattr(Raw, "error", None)
    monkeypatch.setattr(module, "reviewed_bus_class", lambda: cast(type[NativeRawBus], Raw))

    def create_socket(*_args: object) -> Socket:
        return sock

    monkeypatch.setattr(module.socket, "socket", create_socket)

    async def connected(_sock: object, target: bytes) -> None:
        targets.append(target)

    monkeypatch.setattr(asyncio.get_running_loop(), "sock_connect", connected)
    return NativeTransport(), sock, targets


@pytest.mark.parametrize(
    "address,target",
    [
        ("unix:path=/owned/bus%20socket", b"/owned/bus socket"),
        ("unix:abstract=owned-test,guid=" + "a" * 32, b"\0owned-test"),
    ],
)
async def test_socket_is_owned_nonblocking_before_library_auth(
    transport: tuple[NativeTransport, Socket, list[bytes]],
    monkeypatch: pytest.MonkeyPatch,
    address: str,
    target: bytes,
) -> None:
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", address)
    owner, sock, targets = transport
    assert not sock.trace and owner.raw is None
    raw = await owner.connect(address)
    assert targets == [target] and raw.unique_name == ":1.60"
    assert sock.trace == [("blocking", False), ("makefile", "rwb")]
    assert type(raw) is not Raw  # Only a private per-acquisition subclass is adapted.
    owner.close(abort=True)
    owner.close(abort=True)
    assert sock.closes == sock.stream.closes == 1 and Raw.made[-1].finalizes == 1


@pytest.mark.parametrize("phase", ["blocking", "makefile", "constructor", "connect"])
async def test_partial_transport_failure_has_explicit_handle_cleanup(
    transport: tuple[NativeTransport, Socket, list[bytes]],
    monkeypatch: pytest.MonkeyPatch,
    phase: str,
) -> None:
    owner, sock, _targets = transport
    if phase in {"blocking", "makefile"}:
        sock.fail = phase
    elif phase == "constructor":
        monkeypatch.setattr(Raw, "error", RuntimeError("synthetic library constructor"))
    else:

        async def failed(_socket: object, _address: bytes) -> None:
            raise OSError("synthetic nonblocking connect")

        monkeypatch.setattr(asyncio.get_running_loop(), "sock_connect", failed)
    with pytest.raises((OSError, RuntimeError)):
        await owner.connect(ADDRESS)
    owner.close(abort=True)
    owner.close(abort=True)
    assert sock.closes == 1
    assert sock.stream.closes == (0 if phase in {"blocking", "makefile"} else 1)


async def test_stream_close_error_still_closes_socket_once_and_replays_error(
    transport: tuple[NativeTransport, Socket, list[bytes]],
) -> None:
    owner, sock, _targets = transport
    await owner.connect(ADDRESS)
    sock.stream.error = OSError("NAGATEST /private failed stream close")
    with pytest.raises(CandidateStartupCleanupError) as first:
        owner.close(abort=True)
    with pytest.raises(CandidateStartupCleanupError) as second:
        owner.close(abort=True)
    assert first.value is second.value and sock.closes == sock.stream.closes == 1


async def test_dependency_rejection_precedes_native_socket_construction(
    candidate_process: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sockets: list[bool] = []

    def reject() -> type[NativeRawBus]:
        raise CandidateStartupError("Unreviewed dependency.")

    monkeypatch.setattr(module, "reviewed_bus_class", reject)

    def create_socket(*_args: object) -> None:
        sockets.append(True)

    monkeypatch.setattr(module.socket, "socket", create_socket)
    owner = NativeTransport()
    with pytest.raises(CandidateStartupError):
        await owner.connect(ADDRESS)
    owner.close(abort=True)
    assert sockets == []


@pytest.mark.parametrize("change", ["version", "source", "metadata-root", "module-origin"])
def test_reviewed_dependency_guard_rejects_changed_provenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    root = tmp_path / "payload"
    source = root / "dbus_next/message_bus.py"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"reviewed fake source")
    pin = {
        "version": "fake.candidate",
        "members_sha256": {
            "dbus_next/message_bus.py": module.hashlib.sha256(source.read_bytes()).hexdigest()
        },
    }
    (tmp_path / "candidate_dbus_next.json").write_text(json.dumps(pin))
    monkeypatch.setattr(module, "__file__", str(tmp_path / "adapter.py"))
    package = SimpleNamespace(__file__=str(root / "dbus_next/__init__.py"))
    aio = SimpleNamespace(__file__=str(root / "dbus_next/aio/message_bus.py"), MessageBus=Raw)
    base = SimpleNamespace(__file__=str(source))
    imports = {
        "dbus_next": package,
        "dbus_next.aio.message_bus": aio,
        "dbus_next.message_bus": base,
    }

    def imported(name: str) -> SimpleNamespace:
        return imports[name]

    def located(name: str) -> Path:
        return root / name

    distribution = SimpleNamespace(version="fake.candidate", locate_file=located)

    def loaded(_name: str) -> SimpleNamespace:
        return distribution

    monkeypatch.setattr(module, "import_module", imported)
    monkeypatch.setattr(module.metadata, "distribution", loaded)
    if change == "version":
        distribution.version = "unreviewed"
    elif change == "source":
        source.write_bytes(b"unreviewed source")
    elif change == "metadata-root":

        def wrong_location(name: str) -> Path:
            return tmp_path / "other" / name

        distribution.locate_file = wrong_location
    else:
        aio.__file__ = str(tmp_path / "other.py")
    with pytest.raises(CandidateStartupError, match="reviewed dependency"):
        module.reviewed_bus_class()


def test_candidate_dependency_manifest_is_the_reviewed_31_member_cohort() -> None:
    pin = json.loads(Path(module.__file__).with_name("candidate_dbus_next.json").read_text())
    assert pin["version"] == "0.2.3+naga.candidate.1"
    assert (
        pin["artifact_sha256"] == "6e2b65a8d9da7b41b862e73d6838df0d191e79df012f449893a74279bb3bd880"
    )
    assert len(pin["members_sha256"]) == 31
    assert (
        pin["members_sha256"]["dbus_next/message_bus.py"]
        == "b1d5609f39cf84e9c22031acd48114a90e040309c591c8da9090caab8670643e"
    )


def test_loaded_dependency_is_either_verified_candidate_or_rejected_without_resources() -> None:
    if module.metadata.version("dbus-next") == "0.2.3+naga.candidate.1":
        assert module.reviewed_bus_class().__name__ == "MessageBus"
    else:
        with pytest.raises(CandidateStartupError, match="reviewed dependency"):
            module.reviewed_bus_class()


async def test_native_transport_rechecks_process_before_dependency_or_socket_creation(
    candidate_process: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    checked: list[bool] = []

    def dependency() -> type[NativeRawBus]:
        checked.append(True)
        return cast(type[NativeRawBus], Raw)

    monkeypatch.setattr(module, "reviewed_bus_class", dependency)
    monkeypatch.setattr(candidate_preflight.os, "getresuid", lambda: (0, 0, 0))
    owner = NativeTransport()
    with pytest.raises(CandidateStartupError):
        await owner.connect(ADDRESS)
    owner.close(abort=True)
    assert not checked and owner.socket is None
