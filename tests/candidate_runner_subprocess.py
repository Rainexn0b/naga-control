"""Own only test subprocesses; real signals never target the parent or host services."""

import json
import os
import selectors
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from typing import cast

from private_bus_temp_fakes import private_temp_directory

ROOT = Path(__file__).resolve().parents[1]

_MODEL_STATUSES = {
    "Source-only candidate. Connect explicitly; no service will be started.": "idle",
    "Connecting to an existing candidate owner.": "connecting",
    "Connected. No route was selected automatically.": "connected",
    "Candidate request failed; refresh or reconnect explicitly.": "request-failed",
    "Candidate polling intent or readiness is unavailable.": "client-not-ready",
    "Invalid candidate polling request.": "client-invalid-configuration",
    "Candidate service is unavailable. Reconnect explicitly.": "client-unavailable",
    "Invalid candidate service response.": "client-invalid-response",
}
_FAILURE_CLASSES = {
    "CandidateClientError",
    "CandidateStartupError",
    "CandidateStartupCleanupError",
    "CancelledError",
    "OSError",
    "RuntimeError",
    "TimeoutError",
}


def model_status(message: object) -> str:
    return _MODEL_STATUSES.get(message, "other") if isinstance(message, str) else "other"


def safe_failure_class(error: BaseException) -> str:
    name = type(error).__name__
    return name if name in _FAILURE_CLASSES else "OtherError"


class Child:
    def __init__(self, kind: str, scenario: str, *, address: str) -> None:
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith("DBUS_") and k != "NAGA_HANDOVER_PRODUCER_SOURCE"
        }
        self._temporary_directory = ExitStack()
        scratch = self._temporary_directory.enter_context(
            private_temp_directory("naga-candidate-runner-")
        )
        env.update(
            DBUS_SESSION_BUS_ADDRESS=address,
            PYTHONDONTWRITEBYTECODE="1",
            QT_QPA_PLATFORM="offscreen",
            TMPDIR=str(scratch.parent),
        )
        # Retain a validated materialized import root if present, ahead of source.
        env["PYTHONPATH"] = os.pathsep.join(
            [env.get("PYTHONPATH", ""), str(ROOT / "src"), str(ROOT / "tests"), str(ROOT)]
        )
        try:
            with tempfile.TemporaryFile(dir=scratch) as temporary:
                self._stderr = os.dup(temporary.fileno())
            self.process = subprocess.Popen(
                [sys.executable, str(ROOT / "tests/candidate_runner_child.py"), kind, scenario],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=self._stderr,
                text=False,
                env=env,
                start_new_session=True,
            )
        except BaseException:
            if hasattr(self, "_stderr"):
                os.close(self._stderr)
            self._temporary_directory.close()
            raise
        assert self.process.stdout is not None
        self.selector = selectors.DefaultSelector()
        self.selector.register(self.process.stdout, selectors.EVENT_READ)
        self.buffer = b""
        self.records: list[dict[str, object]] = []

    def stage(self, stage: str, timeout: float = 8) -> dict[str, object]:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            while b"\n" in self.buffer:
                line, self.buffer = self.buffer.split(b"\n", 1)
                item = cast(dict[str, object], json.loads(line))
                self.records.append(item)
                if item["stage"] == stage:
                    return item
                if item["stage"] == "done":
                    raise AssertionError(f"Child returned before lifecycle barrier {stage}: {item}")
                if item["stage"] == "unsafe-closed":
                    raise AssertionError("Runner claimed closed with a live owned worker.")
            if not self.selector.select(max(0, end - time.monotonic())):
                break
            assert self.process.stdout is not None
            data = os.read(self.process.stdout.fileno(), 65536)
            if not data:
                break
            self.buffer += data
        raise AssertionError(
            f"Child did not reach {stage}; records={self.records}; {self._stderr_text()}"
        )

    def _stderr_text(self) -> str:
        os.lseek(self._stderr, 0, os.SEEK_SET)
        return os.read(self._stderr, 1024 * 1024).decode("utf-8", errors="replace")

    def send(self, number: signal.Signals) -> None:
        assert self.process.poll() is None
        self.process.send_signal(number)  # Only this Popen-owned child, never a process group.

    def command(self, command: str) -> None:
        assert self.process.stdin is not None and self.process.poll() is None
        self.process.stdin.write((command + "\n").encode("ascii"))
        self.process.stdin.flush()

    def finish(self) -> dict[str, object]:
        result = self.stage("done")
        assert self.process.wait(timeout=5) == 0
        text = self._stderr_text()
        for forbidden in (
            "RuntimeWarning",
            "Exception in callback",
            "Task was destroyed",
            "Future exception was never retrieved",
            "Task exception was never retrieved",
            "Traceback (most recent call last)",
        ):
            assert forbidden not in text, text
        assert result["handlers_restored"] and not result["loop_errors"]
        assert not result["gui_threads"] and result["transports_closed"]
        return result

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.kill()  # Dispose only the test-owned synthetic quarantine/process.
        self.process.wait(timeout=5)
        for stream in (self.process.stdin, self.process.stdout):
            if stream is not None:
                stream.close()
        self.selector.close()
        text = self._stderr_text()
        os.close(self._stderr)
        self._temporary_directory.close()
        for forbidden in (
            "RuntimeWarning",
            "Exception in callback",
            "Task was destroyed",
            "Future exception was never retrieved",
            "Task exception was never retrieved",
            "Traceback (most recent call last)",
        ):
            assert forbidden not in text, text
