# SPDX-License-Identifier: GPL-2.0-or-later
"""Shared harness for real-producer/real-consumer handover interop.

Spawns a dedicated private bus plus a system-python3 producer child that
loads REAL Exporter/Broker/WorkerHost from NAGA_HANDOVER_PRODUCER_SOURCE
with fake provider/cleanup only. No user session bus, no hardcoded
external paths, no installed fallback. Synthetic USB ancestors only.
"""

from __future__ import annotations

import json
import os
import select
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

PRODUCER_ENV = "NAGA_HANDOVER_PRODUCER_SOURCE"
PREFERRED_ROOT = "/tmp/opencode"
SETUP_TIMEOUT = 15.0
COMMAND_TIMEOUT = 10.0


def require_producer_root() -> str:
    import pytest

    root = os.environ.get(PRODUCER_ENV, "")
    if not root:
        pytest.skip(f"interop requires explicit env {PRODUCER_ENV} (supervisor sets it)")
    real = os.path.realpath(root)
    for rel in (
        "daemon/openrazer_daemon/misc/naga_handover_api.py",
        "daemon/openrazer_daemon/misc/naga_handover_broker.py",
        "daemon/openrazer_daemon/dbus_services/naga_handover_candidate.py",
        "daemon/tests/naga_handover_fakes.py",
    ):
        if not os.path.isfile(os.path.join(real, rel)):
            raise AssertionError(f"producer root missing {rel}: {real}")
    return real


def clean_env(base: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("DBUS_")}
    env["HOME"] = os.path.join(base, "home")
    env["XDG_RUNTIME_DIR"] = os.path.join(base, "run")
    env["XDG_CONFIG_HOME"] = os.path.join(base, "config")
    env["XDG_CACHE_HOME"] = os.path.join(base, "cache")
    env["XDG_DATA_HOME"] = os.path.join(base, "data")
    env["TMPDIR"] = os.path.join(base, "tmp")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    for key in (
        "HOME",
        "XDG_RUNTIME_DIR",
        "XDG_CONFIG_HOME",
        "XDG_CACHE_HOME",
        "XDG_DATA_HOME",
        "TMPDIR",
    ):
        os.makedirs(env[key], exist_ok=True)
    return env


def outer_parent() -> str:
    override = os.environ.get("NAGA_API_DBUS_PARENT", "")
    if override:
        return override
    if os.path.isdir(PREFERRED_ROOT):
        return PREFERRED_ROOT
    return tempfile.gettempdir()


def readline_timeout(file: Any, timeout: float) -> str:
    fileno: int = file.fileno()
    ready, _, _ = select.select([fileno], [], [], timeout)
    if not ready:
        raise TimeoutError("timed out waiting for producer line")
    line: Any = file.readline()
    if not line:
        raise EOFError("producer closed stdout")
    return str(line)


class PrivateBus:
    def __init__(self, process: subprocess.Popen[str], address: str, tmpdir: str) -> None:
        self.process = process
        self.address = address
        self.tmpdir = tmpdir

    def close(self) -> None:
        try:
            self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=3)
        except Exception:
            pass
        try:
            if self.process.stdout is not None:
                self.process.stdout.close()
            if self.process.stderr is not None:
                self.process.stderr.close()
        except Exception:
            pass
        shutil.rmtree(self.tmpdir, ignore_errors=True)


def spawn_private_bus() -> PrivateBus:
    executable = shutil.which("dbus-daemon") or "/usr/bin/dbus-daemon"
    if not os.path.isfile(executable):
        raise AssertionError("dbus-daemon required for interop")
    tmpdir = tempfile.mkdtemp(prefix="naga-interop-bus-", dir=outer_parent())
    base = os.path.join(tmpdir, "env")
    os.makedirs(base, exist_ok=True)
    clean_env(base)
    socket = os.path.join(tmpdir, "bus")
    process: subprocess.Popen[str] = subprocess.Popen(
        [executable, "--session", "--nofork", "--print-address=1", "--address=unix:path=" + socket],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env={k: v for k, v in os.environ.items() if not k.startswith("DBUS_")},
    )
    assert process.stdout is not None
    ready, _, _ = select.select([process.stdout], [], [], 5.0)
    if not ready:
        process.terminate()
        raise TimeoutError("dbus-daemon did not print address")
    address = process.stdout.readline().strip()
    if not address.startswith("unix:path="):
        process.terminate()
        raise AssertionError(f"bad private address: {address!r}")
    return PrivateBus(process, address, tmpdir)


class Producer:
    def __init__(self, process: subprocess.Popen[str], base: str) -> None:
        self.process = process
        self.base = base
        self._next = 1
        self.killed = False

    def command(
        self, payload: dict[str, object], timeout: float = COMMAND_TIMEOUT
    ) -> dict[str, object]:
        assert self.process.stdin is not None and self.process.stdout is not None
        payload = dict(payload)
        payload["id"] = self._next
        self._next += 1
        self.process.stdin.write(json.dumps(payload) + "\n")
        self.process.stdin.flush()
        line = readline_timeout(self.process.stdout, timeout)
        reply = json.loads(line)
        assert reply.get("id") == payload["id"]
        return reply  # type: ignore[return-value]

    def ledger(self) -> dict[str, object]:
        return self.command({"op": "ledger"})

    def set_gate(self, gate: str, state: str) -> None:
        reply = self.command({"op": "set_gate", "gate": gate, "state": state})
        assert reply.get("ok") is True, reply

    def set_fail(self, target: str, value: bool) -> None:
        reply = self.command({"op": "set_fail", "target": target, "value": value})
        assert reply.get("ok") is True, reply

    def shutdown_clean(self, timeout: float = SETUP_TIMEOUT) -> dict[str, object]:
        reply = self.command({"op": "shutdown"}, timeout=timeout)
        assert reply.get("shutdown") == "clean", reply
        assert self.process.stdout is not None
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired as exc:
            raise AssertionError(f"producer did not exit after clean shutdown: {reply}") from exc
        err_text = ""
        try:
            if self.process.stderr is not None:
                err_text = self.process.stderr.read() or ""
        except Exception:
            err_text = ""
        lowered = err_text.lower()
        for marker in ("never retrieved", "unraisable", "destroyed", "shielded"):
            assert marker not in lowered, f"child stderr shows {marker}: {err_text[-2000:]}"
        shutil.rmtree(self.base, ignore_errors=True)
        return reply

    def force_kill(self) -> None:
        self.killed = True
        try:
            self.process.kill()
            self.process.wait(timeout=5)
        except Exception:
            pass
        shutil.rmtree(self.base, ignore_errors=True)


def spawn_producer(bus_address: str, setup: dict[str, object], producer_root: str) -> Producer:
    server_path = str(Path(__file__).with_name("transport_handover_interop_server.py"))
    if not os.path.isfile(server_path):
        raise AssertionError(f"missing server helper: {server_path}")
    base = tempfile.mkdtemp(prefix="naga-interop-prod-", dir=outer_parent())
    env = clean_env(base)
    env["DBUS_SESSION_BUS_ADDRESS"] = bus_address
    pythonpath = os.pathsep.join(
        (
            producer_root,
            os.path.join(producer_root, "daemon"),
            os.path.join(producer_root, "pylib"),
            env.get("PYTHONPATH", ""),
        )
    )
    env["PYTHONPATH"] = pythonpath
    process: subprocess.Popen[str] = subprocess.Popen(
        [
            "/usr/bin/python3",
            server_path,
            "--bus-address",
            bus_address,
            "--setup-json",
            json.dumps(setup),
            "--producer-root",
            producer_root,
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        cwd=outer_parent(),
    )
    assert process.stdout is not None and process.stdin is not None
    try:
        line = readline_timeout(process.stdout, SETUP_TIMEOUT)
        ready = json.loads(line)
        assert ready.get("ready") is True, ready
        api_path = os.path.realpath(str(ready.get("api", "")))
        assert api_path.startswith(os.path.realpath(producer_root) + os.sep), api_path
    except Exception as exc:
        import contextlib

        try:
            _, err = process.communicate(timeout=2)
        except Exception:
            err = ""
            with contextlib.suppress(Exception):
                process.kill()
            with contextlib.suppress(Exception):
                process.wait(timeout=5)
        else:
            with contextlib.suppress(Exception):
                process.wait(timeout=5)
        shutil.rmtree(base, ignore_errors=True)
        raise AssertionError(f"producer failed to start (stderr tail): {err[-2000:]}") from exc
    return Producer(process, base)


def default_setup(
    published: str | None = "hyperspeed",
    revision: int = 2,
    serial: str = "SN100001",
) -> dict[str, object]:
    return {
        "serial": serial,
        "revision": revision,
        "generation": 7,
        "routes": ["hyperspeed", "wired"],
        "published": published,
    }


def harness(setup: dict[str, object], root: str) -> tuple[PrivateBus, Producer]:
    bus = spawn_private_bus()
    try:
        producer = spawn_producer(bus.address, setup, root)
    except Exception:
        bus.close()
        raise
    return bus, producer


def clean_harness(bus: PrivateBus, producer: Producer) -> None:
    try:
        reply = producer.shutdown_clean()
        assert reply.get("shutdown") == "clean", reply
    except Exception:
        producer.force_kill()
        raise
    finally:
        bus.close()


def wired_id(snapshot: Any) -> str:
    return next(r.route_id for r in snapshot.routes if r.transport == "wired")


def call_message(destination: str, member: str, body: list[str], signature: str) -> Any:
    from dbus_next.message import Message as _Message

    from naga_control.domain.transport_handover import INTERFACE as _IFACE
    from naga_control.domain.transport_handover import OBJECT_PATH as _PATH

    return _Message(
        destination=destination,
        path=_PATH,
        interface=_IFACE,
        member=member,
        signature=signature,
        body=body,
    )


async def raw_consumer(address: str) -> Any:
    from dbus_next.aio.message_bus import MessageBus as _Bus
    from dbus_next.constants import NameFlag as _Flag
    from dbus_next.constants import RequestNameReply as _Reply

    from naga_control.domain.transport_handover import CONSUMER_NAME as _Name

    bus = _Bus(bus_address=address)
    await bus.connect()
    reply = await bus.request_name(_Name, _Flag.DO_NOT_QUEUE)
    assert reply is _Reply.PRIMARY_OWNER
    return bus
