"""Fake-only same-source DKMS repair routing for canonical v0.6.2+ tags."""

import os
import pty
import subprocess
from pathlib import Path

from tests.installer_app_fakes import (
    ASSET,
    assert_private_cleanup,
    installed_image,
    seed_previous,
)
from tests.installer_openrazer_offer_fakes import offer_harness, write_os
from tests.openrazer_installer_fakes import ROLES, InstallerHarness
from tests.openrazer_installer_fakes import VERSION as PACKAGE_VERSION

TAG = "v0.6.2"
CACHYOS = 'NAME="CachyOS"\nID=cachyos\nID_LIKE=arch\n'
TARGET = "e" * 40

STAGE_HELPER = r"""import json, os, sys
from pathlib import Path

root = Path(os.environ["FAKE_ROOT"])
args = sys.argv[1:]
def record():
    with (root / "commands.jsonl").open("a") as log:
        log.write(json.dumps(["stage-helper", *args]) + "\n")

assert len(args) >= 5 and args[1] == "--version" and args[3] == "--workspace", args
operation, version, workspace = args[0], args[2], Path(args[4]).resolve()
assert version == "v0.6.2"
assert workspace.name == "openrazer-workspace" and workspace.is_dir()
state_path = root / "state.json"
state = json.loads(state_path.read_text())
if len(args) == 7:
    installed = args[6]
    assert args[5] == "--installed-commit" and len(installed) == 40
else:
    assert len(args) == 5
    installed = None
if operation == "resolve":
    assert not list(workspace.iterdir())
    record()
    if installed is not None:
        assert installed in ("571c9ae3544e411dcdc9bab6a2780b1c66e4f5b3",
                             "6af8abdce9fae433e53ac187615263b43a54e525")
    sys.stdout.write(state.get("target_commit", "e" * 40) + "\n")
elif operation == "build":
    assert installed is None
    record()
    sys.exit(state.get("build_failure", 0))
else:
    raise AssertionError(args)
"""

APPLY_HELPER = r"""import json, os, sys
from pathlib import Path

root = Path(os.environ["FAKE_ROOT"])
args = sys.argv[1:]
def record():
    with (root / "commands.jsonl").open("a") as log:
        log.write(json.dumps(["apply-helper", *args]) + "\n")

assert len(args) == 9 and args[1] == "--version" and args[3] == "--workspace", args
assert args[5] == "--state-dir" and args[7] == "--installed-commit", args
operation, version = args[0], args[2]
workspace, state_dir, installed = Path(args[4]).resolve(), Path(args[6]).resolve(), args[8]
assert version == "v0.6.2"
assert workspace.name == "openrazer-workspace" and workspace.is_dir()
assert state_dir == (root / "home/.local/share/naga-control").resolve()
assert len(installed) == 40
state_path = root / "state.json"
state = json.loads(state_path.read_text())
if operation == "probe":
    record()
    if state.get("probe_failure") or state.get("probe_mismatch"):
        sys.exit(1)
    response = state.get("probe_response", "ready\n")
    if isinstance(response, bytes):
        sys.stdout.buffer.write(response)
    else:
        sys.stdout.write(response)
    sys.exit(0)
if operation == "preflight":
    record()
    state["preflight_ok"] = True
    state_path.write_text(json.dumps(state))
    sys.exit(state.get("preflight_failure", 0))
if operation == "apply":
    assert state.get("preflight_ok")
    record()
    sys.exit(state.get("apply_failure", 0))
raise AssertionError(args)
"""


def _setup(tmp_path: Path, *, probe_response: str = "ready\n") -> tuple[InstallerHarness, Path]:
    fake, script = offer_harness(tmp_path)
    write_os(fake, CACHYOS)
    source = script.read_text().replace("/usr/share/doc/", str(fake.root / "usr/share/doc") + "/")
    script.write_text(source)
    (fake.remote / "stage_openrazer_local.py").write_text(STAGE_HELPER)
    (fake.remote / "apply_openrazer_local.py").write_text(APPLY_HELPER)
    fake.configure(
        target_commit=TARGET,
        probe_response=probe_response,
        installed=dict.fromkeys(ROLES, PACKAGE_VERSION),
        stamps=dict.fromkeys(ROLES, TARGET),
        python_root=False,
        python_client=False,
        python_daemon=False,
    )
    for role in ROLES:
        stamp = fake.root / "usr/share/doc" / role / "source-commit"
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.write_text(TARGET + "\n")
    return fake, script


def _run_tty(
    fake: InstallerHarness, script: Path, answer: bytes, *args: str
) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
    master, slave = pty.openpty()
    try:
        if answer:
            os.write(master, answer)
        return fake.run(*args, script=script, input_fd=slave)
    finally:
        os.close(master)
        os.close(slave)


def _local_events(commands: list[list[str]]) -> list[list[str]]:
    return [command for command in commands if command[0] in {"stage-helper", "apply-helper"}]


def test_ready_probe_with_new_exact_pin_keeps_backend_app_only(tmp_path: Path) -> None:
    fake, script = _setup(tmp_path)
    previous = seed_previous(fake, active=False)

    result, commands = _run_tty(fake, script, b"", "--version", TAG)

    assert result.returncode == 0, result.stderr + result.stdout
    output = result.stdout + result.stderr
    assert "active-kernel DKMS state is ready" in output
    assert "Rebuild and reinstall" not in output
    assert [event[1] for event in _local_events(commands)] == ["resolve", "probe"]
    probe = next(event for event in commands if event[:2] == ["apply-helper", "probe"])
    assert probe[-2:] == ["--installed-commit", TARGET]
    assert not any(command[:2] == ["sudo", "pacman"] for command in commands)
    assert not any(command[0] == "stage-helper" and command[1] == "build" for command in commands)
    assert not any(command[0] == "apply-helper" and command[1] != "probe" for command in commands)
    assert installed_image(fake).read_bytes() != previous
    assert_private_cleanup(fake)


def test_missing_probe_consent_builds_preflights_stops_then_applies(tmp_path: Path) -> None:
    fake, script = _setup(tmp_path, probe_response="missing\n")
    previous = seed_previous(fake, active=True)

    result, commands = _run_tty(fake, script, b"y\n", "--version", TAG, "--restart-service")

    assert result.returncode == 0, result.stderr + result.stdout
    output = result.stdout + result.stderr
    assert "active kernel DKMS module is missing" in output
    assert "same package version is legitimate" in output
    events = _local_events(commands)
    assert [event[1] for event in events] == ["resolve", "probe", "build", "preflight", "apply"]
    for event in events:
        if event[0] != "apply-helper":
            continue
        assert event[-2:] == ["--installed-commit", TARGET]
    stop = commands.index(["systemctl", "--user", "stop", "naga-control.service"])
    apply = commands.index(events[-1])
    app = next(index for index, command in enumerate(commands) if command[0] == ASSET)
    assert commands.index(events[3]) < stop < apply < app
    helper_urls = [
        arg
        for command in commands
        if command[0] == "curl"
        for arg in command
        if arg.startswith("https://") and "apply_openrazer_local.py" in arg
    ]
    assert helper_urls == [
        f"https://raw.githubusercontent.com/Rainexn0b/naga-control/refs/tags/{TAG}/scripts/apply_openrazer_local.py"
    ]
    assert installed_image(fake).read_bytes() != previous
    assert_private_cleanup(fake)


def test_declined_or_eof_repair_leaves_app_service_and_packages_unchanged(
    tmp_path: Path,
) -> None:
    for name, answer in (("declined", b"n\n"), ("eof", b"\x04")):
        fake, script = _setup(tmp_path / name, probe_response="missing\n")
        previous = seed_previous(fake, active=True)

        result, commands = _run_tty(fake, script, answer, "--version", TAG)

        assert result.returncode == 0, result.stderr + result.stdout
        assert "same-source DKMS repair not accepted" in result.stdout
        assert installed_image(fake).read_bytes() == previous
        assert ["systemctl", "--user", "stop", "naga-control.service"] not in commands
        assert ["systemctl", "--user", "start", "naga-control.service"] not in commands
        assert ["systemctl", "--user", "enable", "naga-control.service"] not in commands
        assert not any(
            command[0] == "stage-helper" and command[1] == "build" for command in commands
        )
        assert not any(
            command[0] == "apply-helper" and command[1] != "probe" for command in commands
        )
        assert_private_cleanup(fake)


def test_probe_errors_and_invalid_results_fail_closed_before_mutations(tmp_path: Path) -> None:
    failures: tuple[tuple[str, dict[str, object]], ...] = (
        ("extra-output", {"probe_response": "ready\nextra\n"}),
        ("missing-newline", {"probe_response": "missing"}),
        ("unknown", {"probe_response": "unknown\n"}),
        ("lookup-failure", {"probe_failure": 1}),
        ("mismatch", {"probe_mismatch": True}),
        ("missing-helper", {}),
    )
    for name, changes in failures:
        fake, script = _setup(tmp_path / name)
        previous = seed_previous(fake, active=True)
        if name == "missing-helper":
            (fake.remote / "apply_openrazer_local.py").unlink()
        fake.configure(**changes)

        result, commands = _run_tty(fake, script, b"y\n", "--version", TAG)

        assert result.returncode != 0
        assert "same-source OpenRazer DKMS probe" in result.stderr
        assert installed_image(fake).read_bytes() == previous
        assert ["systemctl", "--user", "stop", "naga-control.service"] not in commands
        assert ["systemctl", "--user", "enable", "naga-control.service"] not in commands
        assert not any(
            command[0] == "stage-helper" and command[1] == "build" for command in commands
        )
        assert not any(
            command[0] == "apply-helper" and command[1] in {"preflight", "apply"}
            for command in commands
        )
        assert_private_cleanup(fake)
