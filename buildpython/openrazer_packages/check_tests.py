"""Run the pinned focused suite with compiler preflight and no silent skips."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

TEST_MODULES = (
    "daemon.tests.test_daemon_hotplug",
    "daemon.tests.test_mouse_monitor",
    "daemon.tests.test_keyboard_probe",
    "daemon.tests.test_mouse_activity",
    "daemon.tests.test_mouse_scroll_wheel",
    "pylib.tests.test_mouse_scroll_mode",
    "daemon.tests.test_serial_identity",
    "daemon.tests.test_serial_handover",
    "daemon.tests.test_serial_dbus",
)
EXPECTED_TESTS = 81


@contextmanager
def _isolated_test_environment() -> Iterator[None]:
    with tempfile.TemporaryDirectory(prefix="openrazer-package-tests-") as temporary:
        root = Path(temporary)
        paths = {
            "HOME": root / "home",
            "XDG_RUNTIME_DIR": root / "run",
            "XDG_CONFIG_HOME": root / "config",
            "XDG_CACHE_HOME": root / "cache",
            "XDG_DATA_HOME": root / "data",
            "TMPDIR": root / "tmp",
        }
        for path in paths.values():
            path.mkdir(mode=0o700)

        original_environment = os.environ.copy()
        original_tempdir = tempfile.tempdir
        environment = {
            key: value for key, value in original_environment.items() if not key.startswith("DBUS_")
        }
        environment.update({key: str(path) for key, path in paths.items()})
        environment["NAGA_SERIAL_DBUS_PARENT"] = str(paths["TMPDIR"])
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        try:
            os.environ.clear()
            os.environ.update(environment)
            tempfile.tempdir = str(paths["TMPDIR"])
            yield
        finally:
            os.environ.clear()
            os.environ.update(original_environment)
            tempfile.tempdir = original_tempdir


def main() -> int:
    for compiler in ("cc", "clang"):
        if shutil.which(compiler) is None:
            print(f"Required regression compiler missing: {compiler}", file=sys.stderr)
            return 1
    with _isolated_test_environment():
        loader = unittest.TestLoader()
        suite = loader.loadTestsFromNames(TEST_MODULES)
        result = unittest.TextTestRunner(verbosity=2).run(suite)
    if result.skipped:
        print(f"Required focused suite skipped tests: {result.skipped}", file=sys.stderr)
    if result.testsRun != EXPECTED_TESTS:
        print(f"Expected {EXPECTED_TESTS} tests, ran {result.testsRun}", file=sys.stderr)
    return int(
        not result.wasSuccessful() or bool(result.skipped) or result.testsRun != EXPECTED_TESTS
    )


if __name__ == "__main__":
    raise SystemExit(main())
