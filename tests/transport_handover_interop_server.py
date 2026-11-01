# SPDX-License-Identifier: GPL-2.0-or-later
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false, reportMissingImports=false
"""Private-bus producer harness."""

from __future__ import annotations

import argparse
import asyncio
import concurrent.futures as cf_futures
import contextlib
import json
import os
import sys
import threading
from typing import Any


def _fail(text: str) -> None:
    sys.stderr.write(text + "\n")
    sys.stderr.flush()
    sys.exit(2)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bus-address", required=True)
    parser.add_argument("--setup-json", required=True)
    parser.add_argument("--producer-root", required=True)
    return parser.parse_args(argv)


def check_origin(module: Any, root: str, label: str) -> str:
    path = os.path.realpath(str(getattr(module, "__file__", "")))
    if not path.startswith(root + os.sep):
        _fail(f"wrong origin for {label}: {path}")
    return path


def main() -> None:
    args = parse_args(sys.argv[1:])
    root = os.path.realpath(args.producer_root)
    for extra in (root, os.path.join(root, "daemon"), os.path.join(root, "pylib")):
        if extra not in sys.path:
            sys.path.insert(0, extra)
    address = str(args.bus_address)
    if not address.startswith("unix:"):
        _fail("explicit private bus address required")
    try:
        setup = json.loads(str(args.setup_json))
    except Exception:
        _fail("bad setup json")
        return
    import openrazer_daemon.dbus_services.naga_handover_candidate as exporter_mod
    import openrazer_daemon.misc.naga_handover_api as api_mod
    import openrazer_daemon.misc.naga_handover_broker as broker_mod
    import openrazer_daemon.misc.naga_handover_host as host_mod

    try:
        from daemon.tests import naga_handover_fakes as fakes
    except Exception as exc:
        _fail(f"cannot import producer fakes: {exc}")
        return
    for mod, label in (
        (api_mod, "api"),
        (broker_mod, "broker"),
        (exporter_mod, "exporter"),
        (host_mod, "host"),
        (fakes, "fakes"),
    ):
        check_origin(mod, root, label)
    serial = str(setup.get("serial", "SN100001"))
    revision = int(setup.get("revision", 2))
    generation = int(setup.get("generation", 7))
    routes_cfg = list(setup.get("routes", ["hyperspeed", "wired"]))
    published_cfg = setup.get("published", "hyperspeed")
    _receiver, _wired, incarnation = fakes.wired_pair(serial, generation)
    kinds = {"hyperspeed": _receiver, "wired": _wired}
    try:
        routes = tuple(kinds[str(t)] for t in routes_cfg)
    except KeyError:
        _fail("bad transport in setup")
        return
    lease = None if published_cfg is None else fakes.make_lease(kinds[str(published_cfg)])
    ledger: list[str] = []
    provider = fakes.FakeProviderOwner(
        ledger,
        incarnation=incarnation,
        revision=revision,
        routes=routes,
        removals=(),
        published=lease,
        claim=serial,
    )

    def _allow(_sender: str) -> bool:
        return True

    broker = broker_mod.HandoverBroker(provider=provider, auth_fn=_allow)
    rpc_counts: dict[str, int] = {
        "get_snapshot": 0,
        "begin": 0,
        "complete": 0,
        "get_outcome": 0,
        "abort": 0,
    }
    _orig_get = broker.get_snapshot
    _orig_begin = broker.begin
    _orig_complete = broker.complete
    _orig_outcome = broker.get_outcome
    _orig_abort = broker.abort

    async def _counted_get(sender: str) -> str:
        rpc_counts["get_snapshot"] += 1
        return await _orig_get(sender)

    async def _counted_begin(sender: str, payload: str) -> str:
        rpc_counts["begin"] += 1
        return await _orig_begin(sender, payload)

    async def _counted_complete(sender: str, payload: str) -> str:
        rpc_counts["complete"] += 1
        return await _orig_complete(sender, payload)

    async def _counted_outcome(sender: str, payload: str) -> str:
        rpc_counts["get_outcome"] += 1
        return await _orig_outcome(sender, payload)

    async def _counted_abort(sender: str, payload: str) -> str:
        rpc_counts["abort"] += 1
        return await _orig_abort(sender, payload)

    broker.get_snapshot = _counted_get  # type: ignore[method-assign]
    broker.begin = _counted_begin  # type: ignore[method-assign]
    broker.complete = _counted_complete  # type: ignore[method-assign]
    broker.get_outcome = _counted_outcome  # type: ignore[method-assign]
    broker.abort = _counted_abort  # type: ignore[method-assign]
    worker = host_mod.WorkerHost()
    worker.start()
    loop_errors: list[str] = []

    def _loop_handler(_loop: Any, context: Any) -> None:
        try:
            exc = context.get("exception")
            name = type(exc).__name__ if exc is not None else str(context.get("message", "x"))
        except Exception:
            name = "loop-error"
        loop_errors.append(name[:80])

    with contextlib.suppress(Exception):
        worker._loop.call_soon_threadsafe(  # type: ignore[attr-defined]
            lambda: worker._loop.set_exception_handler(_loop_handler)  # type: ignore[attr-defined]
        )
    import dbus
    import dbus.mainloop.glib
    from gi.repository import GLib

    dbus.mainloop.glib.threads_init()
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    main_loop = GLib.MainLoop()
    loop_thread = threading.Thread(target=main_loop.run, daemon=True)
    loop_thread.start()
    os.environ["DBUS_SESSION_BUS_ADDRESS"] = address
    try:
        server_bus = dbus.SessionBus(private=True)
    except Exception as exc:
        _fail(f"server bus connect failed: {type(exc).__name__}")
        return
    try:
        exporter = exporter_mod.NagaHandoverExporter(server_bus, broker, worker)
    except Exception as exc:
        _fail(f"export failed: {type(exc).__name__}")
        return
    broker._auth = exporter._is_authorized  # type: ignore[attr-defined]
    sys.stdout.write(json.dumps({"ready": True, "api": api_mod.__file__}) + "\n")
    sys.stdout.flush()

    import transport_handover_interop_release_helpers as _rel

    def run_on_worker(coro: Any, timeout: float = 8.0) -> Any:
        fut = worker.submit(coro)
        return fut.result(timeout=timeout)

    async def _make_gate(name: str) -> bool:
        event = asyncio.Event()
        if name == "drain":
            provider.drain_gate = event
        elif name == "provisional":
            provider.provisional_gate = event
        elif name == "release":
            provider.release_gate = event
        else:
            raise ValueError("bad gate")
        return True

    async def _release_gate(name: str) -> bool:
        if name == "drain":
            gate = provider.drain_gate
        elif name == "provisional":
            gate = provider.provisional_gate
        else:
            gate = provider.release_gate
        if gate is not None:
            gate.set()
        return True

    async def _do_shutdown() -> dict[str, Any]:
        await exporter.aclose(timeout=10)
        try:
            held = int(provider.held_count())
        except Exception:
            held = -1
        try:
            provisional_held = provider._provisional is not None
        except Exception:
            provisional_held = True
        detail: dict[str, Any] = {
            "clean": True,
            "joined": True,
            "held": held,
            "provisional_held": bool(provisional_held),
            "published_none": provider.published is None,
            "release_calls": getattr(provider, "release_calls", -1),
            "verify_calls": getattr(provider, "verify_calls", -1),
            "publish_calls": provider.publish_calls,
            "loop_errors": list(loop_errors),
        }
        await worker.ajoin_then_stop(timeout=10)
        return detail

    async def _exporter_cancel_probe() -> dict[str, Any]:
        exp = object.__new__(exporter_mod.NagaHandoverExporter)
        fut: cf_futures.Future[Any] = cf_futures.Future()
        exp._close_future = fut  # type: ignore[attr-defined]
        exp._close_done = False  # type: ignore[attr-defined]
        exp._close_error = None  # type: ignore[attr-defined]
        exp._guard = threading.Lock()  # type: ignore[attr-defined]
        exp._ingress = 0  # type: ignore[attr-defined]
        exp.begin_close = lambda: fut  # type: ignore[method-assign]
        raised = ""
        try:
            await exp.aclose(timeout=0.01)  # type: ignore[attr-defined]
        except Exception as exc:
            raised = type(exc).__name__
        return {"raised": raised, "cancelled": bool(fut.cancelled())}

    async def _worker_child_probe() -> dict[str, Any]:
        child: dict[str, Any] = {"task": None}

        async def _outer() -> Any:
            async def _child():
                await asyncio.sleep(10)

            inner = asyncio.get_running_loop().create_task(_child())
            child["task"] = inner
            return await asyncio.shield(inner)

        async def _cleanup_inner():
            inner = child.get("task")
            if inner is not None and not inner.done():
                inner.cancel()
                with contextlib.suppress(BaseException):
                    await inner

        pw = host_mod.WorkerHost()
        pw.start()
        tracked = -1
        try:
            fut = pw.submit(_outer())
            await asyncio.sleep(0.2)
            fut.cancel()
            await asyncio.sleep(0.2)
            with contextlib.suppress(Exception):
                tracked = pw.pending_count()
            inner_task = child.get("task")
            alive = bool(inner_task is not None and not inner_task.done())
            o_stop, o_join, o_close, attempted = pw._loop.stop, pw._thread.join, pw._loop.close, []
            try:
                pw._loop.stop = lambda *a, **k: attempted.append("stop")  # type: ignore
                pw._thread.join = lambda *a, **k: attempted.append("join")  # type: ignore
                pw._loop.close = lambda *a, **k: attempted.append("close")  # type: ignore
                try:
                    pw.stop()
                    stop_raised = False
                except Exception:
                    stop_raised = True
            finally:
                pw._loop.stop, pw._thread.join, pw._loop.close = o_stop, o_join, o_close  # type: ignore
            with contextlib.suppress(Exception):
                pw.submit(_cleanup_inner(), is_control=True).result(timeout=5)
                await pw.ajoin_then_stop(timeout=5)
            return {
                "tracked": tracked,
                "child_alive": alive,
                "stop_raised": stop_raised,
                "destructive": attempted,
            }
        finally:
            with contextlib.suppress(Exception):
                await pw.ajoin_then_stop(timeout=5)

    async def _heartbeat_probe() -> dict[str, Any]:
        exp2 = object.__new__(exporter_mod.NagaHandoverExporter)
        done_fut: cf_futures.Future[Any] = cf_futures.Future()
        done_fut.set_result(None)
        exp2._close_future = done_fut  # type: ignore[attr-defined]
        exp2._close_done = False  # type: ignore[attr-defined]
        exp2._close_error = None  # type: ignore[attr-defined]
        exp2._guard = threading.Lock()  # type: ignore[attr-defined]
        exp2._ingress = 1  # type: ignore[attr-defined]
        exp2.begin_close = lambda: done_fut  # type: ignore[method-assign]
        beats: list[int] = []

        async def _beat() -> None:
            for _ in range(20):
                beats.append(1)
                await asyncio.sleep(0.01)

        beat_task = asyncio.create_task(_beat())
        raised2 = ""
        try:
            await exp2.aclose(timeout=0.05)  # type: ignore[attr-defined]
        except Exception as exc:
            raised2 = type(exc).__name__
        mid_beats = len(beats)
        with contextlib.suppress(BaseException):
            beat_task.cancel()
        with contextlib.suppress(BaseException):
            await asyncio.wait_for(beat_task, timeout=1.0)
        return {"raised": raised2, "beats": mid_beats}

    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            cmd = json.loads(line)
        except Exception:
            sys.stdout.write(json.dumps({"id": None, "error": "bad-command"}) + "\n")
            sys.stdout.flush()
            continue
        cid = cmd.get("id")
        op = cmd.get("op")
        try:
            if op == "ledger":
                reply = _rel.build_ledger_reply(
                    cid, broker, worker, provider, ledger, rpc_counts, loop_errors
                )
            elif op == "set_gate":
                gate = str(cmd.get("gate"))
                state = str(cmd.get("state"))
                if state == "set":
                    run_on_worker(_make_gate(gate))
                elif state == "clear":
                    run_on_worker(_release_gate(gate))
                else:
                    raise ValueError("bad gate state")
                reply = {"id": cid, "ok": True}
            elif op == "set_fail":
                _rel.apply_set_fail(provider, str(cmd.get("target")), cmd.get("value"))
                reply = {"id": cid, "ok": True}
            elif op == "inject_unknown":
                detail = _rel.apply_inject(provider, "inject_unknown")
                reply = {"id": cid, "ok": True, "detail": detail}
            elif op == "clear_provisional":
                detail = _rel.apply_inject(provider, "clear_provisional")
                reply = {"id": cid, "ok": True, "detail": detail}
            elif op == "shutdown":
                outcome = asyncio.run(_do_shutdown())
                reply = {"id": cid, "shutdown": "clean", "detail": outcome}
                sys.stdout.write(json.dumps(reply) + "\n")
                sys.stdout.flush()
                break
            elif op == "exporter_cancel_probe":
                probe = asyncio.run(_exporter_cancel_probe())
                reply = {"id": cid, "probe": probe}
            elif op == "worker_child_probe":
                probe_w = asyncio.run(_worker_child_probe())
                reply = {"id": cid, "probe": probe_w}
            elif op == "heartbeat_probe":
                probe_h = asyncio.run(_heartbeat_probe())
                reply = {"id": cid, "probe": probe_h}
            else:
                reply = {"id": cid, "error": "unknown-op"}
        except Exception as exc:
            reply = {"id": cid, "error": type(exc).__name__}
        sys.stdout.write(json.dumps(reply) + "\n")
        sys.stdout.flush()
    with contextlib.suppress(Exception):
        main_loop.quit()
    loop_thread.join(timeout=5)
    with contextlib.suppress(Exception):
        server_bus.close()


if __name__ == "__main__":
    main()
