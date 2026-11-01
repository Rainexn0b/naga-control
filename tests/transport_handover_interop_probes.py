# SPDX-License-Identifier: GPL-2.0-or-later
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
"""Native worker-ownership probes for the real producer WorkerHost.

Fake-only, no bus, no hardware. Loads REAL WorkerHost from
NAGA_HANDOVER_PRODUCER_SOURCE and proves the corrected barrier:
sync stop refuses a live owned child before any destructive hook,
async join/stop is the preferred native API, and control capacity
stays open for release while data is fenced.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import sys
from typing import Any

import pytest

pytestmark = pytest.mark.integration


def _producer_host() -> Any:
    root = os.environ.get("NAGA_HANDOVER_PRODUCER_SOURCE", "")
    assert root, "interop requires explicit env NAGA_HANDOVER_PRODUCER_SOURCE"
    real = os.path.realpath(root)
    for extra in (real, os.path.join(real, "daemon"), os.path.join(real, "pylib")):
        if extra not in sys.path:
            sys.path.insert(0, extra)
    import openrazer_daemon.misc.naga_handover_host as host_mod  # type: ignore

    path = os.path.realpath(str(getattr(host_mod, "__file__", "")))
    assert path.startswith(real + os.sep), path
    return host_mod.WorkerHost


def _loop_records() -> tuple[Any, list[Any], Any]:
    loop = asyncio.get_running_loop()
    recs: list[Any] = []
    old = loop.get_exception_handler()
    loop.set_exception_handler(lambda _l, ctx: recs.append(ctx))
    return loop, recs, old


async def test_native_stop_refuses_before_destructive() -> None:
    WorkerHost = _producer_host()
    loop, recs, old = _loop_records()
    worker = WorkerHost()
    worker.start()
    child: dict[str, Any] = {}

    async def _outer() -> str:
        async def _inner() -> str:
            await asyncio.sleep(10)
            return "done"

        inner = asyncio.get_running_loop().create_task(_inner())
        child["task"] = inner
        return await asyncio.shield(inner)

    async def _release() -> bool:
        inner = child.get("task")
        if inner is not None and not inner.done():
            inner.cancel()
            with contextlib.suppress(BaseException):
                await inner
        return True

    try:
        fut = worker.submit(_outer())
        await asyncio.sleep(0.2)
        with contextlib.suppress(Exception):
            fut.cancel()
        await asyncio.sleep(0.2)
        assert worker.pending_count() == 0
        inner = child.get("task")
        assert inner is not None and not inner.done()
        o_join, o_close = worker._thread.join, worker._loop.close
        seen: list[str] = []
        worker._thread.join = lambda *a, **k: seen.append("join")  # type: ignore
        worker._loop.close = lambda *a, **k: seen.append("close")  # type: ignore
        try:
            with pytest.raises(RuntimeError):
                worker.stop()
        finally:
            with contextlib.suppress(Exception):
                worker._thread.join, worker._loop.close = o_join, o_close  # type: ignore
        assert seen == []
        assert worker._thread.is_alive()
        with pytest.raises(Exception, match="Service unavailable"):
            worker.submit(_release(), is_control=False)
        worker.submit(_release(), is_control=True).result(timeout=5)
        await asyncio.sleep(0.1)
        assert inner.done()
        await worker.ajoin_then_stop(timeout=5)
        assert not worker._thread.is_alive()
    finally:
        with contextlib.suppress(Exception):
            await worker.ajoin_then_stop(timeout=2)
        with contextlib.suppress(Exception):
            loop.set_exception_handler(old)
    assert recs == []


async def test_native_async_join_preferred() -> None:
    WorkerHost = _producer_host()
    loop, recs, old = _loop_records()
    worker = WorkerHost()
    worker.start()
    try:

        async def _quick() -> str:
            await asyncio.sleep(0.01)
            return "ok"

        fut = worker.submit(_quick())
        assert fut is not None
        ok = await worker.ajoin(timeout=5)
        assert ok is True
        await worker.ajoin_then_stop(timeout=5)
        assert not worker._thread.is_alive()
    finally:
        with contextlib.suppress(Exception):
            await worker.ajoin_then_stop(timeout=2)
        with contextlib.suppress(Exception):
            loop.set_exception_handler(old)
    assert recs == []
