"""Bounded local admission and completion ownership; native failures are isolated."""

import asyncio
import os
import subprocess
import sys
import threading
import time
from contextlib import suppress
from pathlib import Path

import pytest

from naga_control.gui.pairing_worker import PairingWorker
from naga_control.ipc.candidate_preflight import CandidateStartupError


class Lifetime:
    def __init__(self) -> None:
        self.gate = threading.Event()
        self.gate.set()
        self.entered = threading.Event()
        self.calls = 0

    async def close(self) -> None:
        self.calls += 1
        self.entered.set()
        while not self.gate.is_set():
            await asyncio.sleep(0.001)


def test_worker_handles_are_noncancellable_bounded_and_close_is_reserved() -> None:
    runtime = Lifetime()

    async def initialize() -> Lifetime:
        return runtime

    worker = PairingWorker(initialize)
    ready = worker.start()
    assert not ready.cancel() and ready.result(3) is runtime
    runtime.gate.clear()
    inside = threading.Event()

    async def command() -> int:
        inside.set()
        while not runtime.gate.is_set():
            await asyncio.sleep(0.001)
        return 17

    first = worker.submit(command)
    assert inside.wait(3)
    second = worker.submit(command)
    assert not first.cancel() and not second.cancel()
    with pytest.raises(CandidateStartupError):
        worker.submit(command)
    closing = worker.request_close()
    assert not closing.cancel() and runtime.entered.wait(3)
    assert not closing.done() and not worker.joined()
    with pytest.raises(CandidateStartupError):
        worker.submit(command)
    runtime.gate.set()
    closing.result(3)
    assert first.result(3) == 17
    with suppress(CandidateStartupError):  # Queued work may retire before its first entry.
        second.result(3)
    deadline = time.monotonic() + 3
    while not worker.joined() and time.monotonic() < deadline:
        time.sleep(0.001)
    assert worker.joined() and runtime.calls == 1
    assert worker.request_close() is closing


@pytest.mark.parametrize("scenario", ["initialize", "cleanup", "native-start", "callback"])
def test_uncertain_worker_lifetimes_are_quarantined_in_isolated_fake_probe(scenario: str) -> None:
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, str(root / "tests/pairing_worker_probe.py"), scenario],
        env={**os.environ, "PYTHONPATH": str(root / "src"), "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        timeout=12,
    )
    assert result.returncode == 0, result.stdout + result.stderr
