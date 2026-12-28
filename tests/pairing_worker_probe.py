"""Isolated fake-only failure probe: quarantined daemon loop intentionally retained."""

import asyncio
import sys
import threading
import time

from naga_control.gui import pairing_worker as module
from naga_control.gui.pairing_worker import PairingWorker
from naga_control.ipc.candidate_preflight import CandidateStartupCleanupError


class Lifetime:
    def __init__(self, *, fail: bool = False) -> None:
        self.calls = 0
        self.fail = fail

    async def close(self) -> None:
        self.calls += 1
        if self.fail:
            raise RuntimeError("PRIVATE")


def run(scenario: str) -> None:
    runtime = Lifetime(fail=scenario == "cleanup")

    async def initialize() -> Lifetime:
        if scenario == "initialize":
            raise CandidateStartupCleanupError("PRIVATE partial initialization")
        return runtime

    if scenario == "native-start":

        class AmbiguousThread(threading.Thread):
            def start(self) -> None:
                super().start()
                raise RuntimeError("Entered before raise")

        module.threading.Thread = AmbiguousThread
    worker = PairingWorker(initialize)
    ready = worker.start()
    try:
        ready.result(3)
    except Exception:
        assert scenario in {"initialize", "native-start"}
    if scenario == "callback":
        gate = threading.Event()

        async def command() -> None:
            while not gate.is_set():
                await asyncio.sleep(0.001)

        future = worker.submit(command)

        def callback(_future: object) -> None:
            raise KeyboardInterrupt("Synthetic failed completion")

        future.add_done_callback(callback)
        gate.set()
        future.result(3)
    closing = worker.request_close()
    try:
        closing.result(3)
    except CandidateStartupCleanupError:
        pass
    else:
        raise AssertionError("Uncertain cleanup cannot be clean")
    try:
        worker.joined()
    except CandidateStartupCleanupError:
        pass
    else:
        raise AssertionError("Quarantine cannot join cleanly")
    deadline = time.monotonic() + 3
    while runtime.calls == 0 and scenario != "initialize" and time.monotonic() < deadline:
        time.sleep(0.001)
    assert runtime.calls == (0 if scenario == "initialize" else 1)
    assert worker.running
    assert worker.request_close() is closing


if __name__ == "__main__":
    run(sys.argv[1])
