"""Consent-gated v0.6.1+ local OpenRazer path using fixture-only helpers."""

import os
import pty
import subprocess
from pathlib import Path

from tests.installer_app_fakes import ASSET, assert_private_cleanup, installed_image, seed_previous
from tests.installer_openrazer_offer_fakes import offer_harness, write_os
from tests.openrazer_installer_fakes import ROLES, InstallerHarness
from tests.openrazer_installer_fakes import VERSION as PACKAGE_VERSION

TAG = "v0.6.1"
TARGET = "c" * 40
OLDER_PC = "571c9ae3544e411dcdc9bab6a2780b1c66e4f5b3"
OLDER_V060 = "6af8abdce9fae433e53ac187615263b43a54e525"
CACHYOS = 'NAME="CachyOS"\nID=cachyos\nID_LIKE=arch\n'

STAGE_FIXTURE = r"""import json, os, sys
from pathlib import Path

root = Path(os.environ["FAKE_ROOT"])
temporary = Path(os.environ["TMPDIR"]).resolve()
helper = Path(sys.argv[0]).resolve()
assert helper.is_relative_to(temporary) and helper.name == "stage_openrazer_local.py"
state_path = root / "state.json"
state = json.loads(state_path.read_text())
args = sys.argv[1:]
def record():
    with (root / "commands.jsonl").open("a") as log: log.write(json.dumps(["stage-helper", *args]) + "\n")

assert len(args) >= 5 and args[1] == "--version" and args[3] == "--workspace", args
operation, version, workspace = args[0], args[2], Path(args[4]).resolve()
assert version == "v0.6.1"
assert workspace.is_relative_to(temporary) and workspace.name == "openrazer-workspace"
assert workspace.is_dir()
if len(args) == 5:
    installed = None
else:
    assert len(args) == 7 and args[5] == "--installed-commit", args
    installed = args[6]
if operation == "resolve":
    assert not list(workspace.iterdir()), "resolve requires an empty workspace"
    record()
    if state.get("resolve_failure"):
        sys.exit(1)
    state["resolved_workspace"] = str(workspace)
    state_path.write_text(json.dumps(state))
    if installed is not None:
        assert installed in ("571c9ae3544e411dcdc9bab6a2780b1c66e4f5b3",
                             "6af8abdce9fae433e53ac187615263b43a54e525")
    response = state.get("target_response")
    if response is None:
        response = state.get("target_commit", "c" * 40) + "\n"
    if isinstance(response, bytes):
        sys.stdout.buffer.write(response)
    else:
        sys.stdout.write(str(response))
elif operation == "build":
    assert installed is None and state.get("resolved_workspace") == str(workspace)
    record()
    sys.exit(state.get("build_failure", 0))
else:
    raise AssertionError(args)
"""

APPLY_FIXTURE = r"""import json, os, sys
from pathlib import Path

root = Path(os.environ["FAKE_ROOT"])
temporary = Path(os.environ["TMPDIR"]).resolve()
helper = Path(sys.argv[0]).resolve()
assert helper.is_relative_to(temporary) and helper.name == "apply_openrazer_local.py"
state_path = root / "state.json"
state = json.loads(state_path.read_text())
args = sys.argv[1:]
def record():
    with (root / "commands.jsonl").open("a") as log: log.write(json.dumps(["apply-helper", *args]) + "\n")

assert len(args) >= 7 and args[1] == "--version" and args[3] == "--workspace"
assert args[5] == "--state-dir", args
operation, version = args[0], args[2]
workspace, state_dir = Path(args[4]).resolve(), Path(args[6]).resolve()
assert version == "v0.6.1"
assert workspace.is_relative_to(temporary) and workspace.name == "openrazer-workspace"
assert state_dir == (root / "home/.local/share/naga-control").resolve()
if len(args) == 7:
    installed = None
else:
    assert len(args) == 9 and args[7] == "--installed-commit", args
    installed = args[8]
if operation == "preflight":
    record()
    state["preflight_ok"] = True
    state_path.write_text(json.dumps(state))
    sys.exit(state.get("preflight_failure", 0))
elif operation == "apply":
    assert state.get("preflight_ok")
    record()
    sys.exit(state.get("apply_failure", 0))
else:
    raise AssertionError(args)
"""


def _stage_local_helpers(fake: InstallerHarness, script: Path) -> None:
    (fake.remote / "stage_openrazer_local.py").write_text(STAGE_FIXTURE)
    (fake.remote / "apply_openrazer_local.py").write_text(APPLY_FIXTURE)
    source = script.read_text()
    source = source.replace("/usr/share/doc/", str(fake.root / "usr/share/doc") + "/")
    script.write_text(source)
    fake.configure(
        target_commit=TARGET,
        installed={},
        stamps={},
        python_root=False,
        python_client=False,
        python_daemon=False,
    )


def _managed_cohort(
    fake: InstallerHarness, commit: str, *, versions: dict[str, str] | None = None
) -> None:
    package_versions = versions or dict.fromkeys(ROLES, PACKAGE_VERSION)
    fake.configure(installed=package_versions, stamps=dict.fromkeys(ROLES, commit))
    for role in ROLES:
        stamp = fake.root / "usr/share/doc" / role / "source-commit"
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.write_text(commit + "\n")


def _run_tty(
    fake: InstallerHarness, script: Path, answer: bytes, *args: str
) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
    master, slave = pty.openpty()
    try:
        os.write(master, answer)
        return fake.run(*args, script=script, input_fd=slave)
    finally:
        os.close(master)
        os.close(slave)


def _local_events(commands: list[list[str]]) -> list[list[str]]:
    return [command for command in commands if command[0] in {"stage-helper", "apply-helper"}]


def _helper_urls(commands: list[list[str]]) -> list[str]:
    return [
        argument
        for command in commands
        if command[0] == "curl"
        for argument in command
        if argument.startswith("https://")
        and ("stage_openrazer_local.py" in argument or "apply_openrazer_local.py" in argument)
    ]


def test_cachyos_offer_build_preflight_stop_apply_then_app(tmp_path: Path) -> None:
    fake, script = offer_harness(tmp_path)
    write_os(fake, CACHYOS)
    _stage_local_helpers(fake, script)
    previous = seed_previous(fake)
    result, commands = _run_tty(fake, script, b"y\n", "--version", TAG, "--restart-service")
    assert result.returncode == 0, result.stderr + result.stdout
    output = result.stdout + result.stderr
    assert f"installed=absent target={TARGET}" in output
    assert "built locally" in output
    events = _local_events(commands)
    assert [event[:2] for event in events] == [
        ["stage-helper", "resolve"],
        ["stage-helper", "build"],
        ["apply-helper", "preflight"],
        ["apply-helper", "apply"],
    ]
    resolve = events[0]
    assert resolve[1:5] == ["resolve", "--version", TAG, "--workspace"]
    assert "--installed-commit" not in resolve
    stop = commands.index(["systemctl", "--user", "stop", "naga-control.service"])
    preflight = commands.index(events[2])
    apply = commands.index(events[-1])
    app = next(i for i, command in enumerate(commands) if command[0] == ASSET)
    assert all(commands.index(event) < stop for event in events[:3])
    assert preflight < stop < apply < app
    assert _helper_urls(commands) == [
        f"https://raw.githubusercontent.com/Rainexn0b/naga-control/refs/tags/{TAG}/scripts/stage_openrazer_local.py",
        f"https://raw.githubusercontent.com/Rainexn0b/naga-control/refs/tags/{TAG}/scripts/apply_openrazer_local.py",
    ]
    assert installed_image(fake).read_bytes() != previous
    assert ["systemctl", "--user", "enable", "naga-control.service"] in commands
    assert not any("--now" in command for command in commands)
    assert_private_cleanup(fake)


def test_known_older_same_version_cohort_is_resolved_before_consent(tmp_path: Path) -> None:
    fake, script = offer_harness(tmp_path)
    write_os(fake, CACHYOS)
    _stage_local_helpers(fake, script)
    _managed_cohort(fake, OLDER_PC)
    result, commands = _run_tty(fake, script, b"y\n", "--version", TAG)
    assert result.returncode == 0, result.stderr + result.stdout
    resolve = next(c for c in commands if c[:2] == ["stage-helper", "resolve"])
    assert resolve[-2:] == ["--installed-commit", OLDER_PC]
    prompt = result.stdout + result.stderr
    assert f"installed={OLDER_PC} target={TARGET}" in prompt
    assert "built locally" in prompt
    apply = next(c for c in commands if c[:2] == ["apply-helper", "apply"])
    assert apply[-2:] == ["--installed-commit", OLDER_PC]
    assert_private_cleanup(fake)


def test_exact_current_cohort_is_app_only_without_prompt_or_package_writes(
    tmp_path: Path,
) -> None:
    fake, script = offer_harness(tmp_path)
    write_os(fake, CACHYOS)
    _stage_local_helpers(fake, script)
    _managed_cohort(fake, TARGET)
    result, commands = _run_tty(fake, script, b"", "--version", TAG)
    assert result.returncode == 0, result.stderr
    assert f"already matches exact target source commit {TARGET}" in result.stdout
    events = _local_events(commands)
    assert len(events) == 1
    assert events[0][1:5] == ["resolve", "--version", TAG, "--workspace"]
    assert not any(c[:2] == ["sudo", "pacman"] for c in commands)
    assert not any(c[:2] == ["sudo", "usermod"] for c in commands)
    assert not any(c[0] == "stage-helper" and c[1] == "build" for c in commands)
    assert not any(c[0] == "apply-helper" for c in commands)
    assert_private_cleanup(fake)


def test_explicit_flag_still_requires_local_build_consent_and_hard_skip_wins(
    tmp_path: Path,
) -> None:
    fake, script = offer_harness(tmp_path)
    write_os(fake, CACHYOS)
    _stage_local_helpers(fake, script)
    result, commands = _run_tty(fake, script, b"n\n", "--version", TAG, "--install-openrazer")
    assert result.returncode == 0, result.stderr
    assert "build declined" in result.stdout
    assert not any(c[0] == "stage-helper" and c[1] == "build" for c in commands)
    assert not any(c[0] == "apply-helper" for c in commands)
    assert_private_cleanup(fake)

    skipped, skipped_script = offer_harness(tmp_path / "skip")
    write_os(skipped, CACHYOS)
    _stage_local_helpers(skipped, skipped_script)
    skipped.environment["NAGA_CONTROL_INSTALL_OPENRAZER"] = "0"
    result, commands = skipped.run("--version", TAG, "--install-openrazer", script=skipped_script)
    assert result.returncode == 0, result.stderr
    assert "hard skip" in result.stdout
    assert not any(c[0] == "pacman" for c in commands)
    assert not any(c[0] == "system-python3" and "PathFinder" in " ".join(c) for c in commands)
    assert not _helper_urls(commands)


def test_implicit_no_tty_and_decline_stay_app_only(tmp_path: Path) -> None:
    fake, script = offer_harness(tmp_path)
    write_os(fake, CACHYOS)
    _stage_local_helpers(fake, script)
    result, commands = fake.run("--version", TAG, script=script)
    assert result.returncode == 0, result.stderr
    assert "implicit local-build offer requires a terminal" in result.stdout
    assert not _helper_urls(commands)
    assert not _local_events(commands)

    declined, decline_script = offer_harness(tmp_path / "declined")
    write_os(declined, CACHYOS)
    _stage_local_helpers(declined, decline_script)
    result, commands = _run_tty(declined, decline_script, b"n\n", "--version", TAG)
    assert result.returncode == 0, result.stderr
    assert "build declined" in result.stdout
    assert [c[1] for c in _local_events(commands)] == ["resolve"]
    assert_private_cleanup(declined)


def test_local_inventory_rejects_manual_incomplete_and_conflicting_states(
    tmp_path: Path,
) -> None:
    for state in ("manual", "mixed-stamps", "unstamped", "version", "conflict", "error"):
        case = tmp_path / state
        fake, script = offer_harness(case)
        write_os(fake, CACHYOS)
        _stage_local_helpers(fake, script)
        if state == "manual":
            fake.configure(python_root=True)
        elif state == "mixed-stamps":
            _managed_cohort(fake, OLDER_PC)
            (fake.root / "usr/share/doc" / ROLES[2] / "source-commit").write_text(OLDER_V060 + "\n")
        elif state == "unstamped":
            _managed_cohort(fake, OLDER_PC)
            (fake.root / "usr/share/doc" / ROLES[0] / "source-commit").unlink()
        elif state == "version":
            _managed_cohort(fake, OLDER_PC, versions={ROLES[0]: "3.12.1-1"})
        elif state == "conflict":
            _managed_cohort(fake, OLDER_PC)
            fake.configure(
                installed={**dict.fromkeys(ROLES, PACKAGE_VERSION), "openrazer-meta": "1"}
            )
        else:
            fake.configure(pacman_inventory_error=1)
        result, commands = fake.run("--version", TAG, script=script)
        assert result.returncode == 0, result.stderr
        assert (
            "inventory is partial, mixed, manual, unstamped, conflicting, or unknown"
            in result.stdout
        )
        assert not _helper_urls(commands)
        assert_private_cleanup(fake)


def test_nonarch_and_mixed_inventory_never_fetch_local_helpers(tmp_path: Path) -> None:
    fake, script = offer_harness(tmp_path)
    write_os(fake, "ID=ubuntu\nID_LIKE=debian\n")
    _stage_local_helpers(fake, script)
    result, commands = fake.run("--version", TAG, script=script)
    assert result.returncode == 0, result.stderr
    assert "explicit setup is refused on this host" in result.stdout
    assert not _helper_urls(commands)

    mixed, mixed_script = offer_harness(tmp_path / "mixed")
    write_os(mixed, CACHYOS)
    _stage_local_helpers(mixed, mixed_script)
    _managed_cohort(mixed, OLDER_PC, versions={ROLES[0]: PACKAGE_VERSION})
    result, commands = mixed.run("--version", TAG, "--install-openrazer", script=mixed_script)
    assert result.returncode != 0
    assert "partial, mixed, manual, unstamped, conflicting, or unknown" in result.stderr
    assert not any(c[0] == "systemctl" and c[1:3] == ["--user", "stop"] for c in commands)
    assert not _helper_urls(commands)
    assert_private_cleanup(mixed)


def test_malformed_target_missing_helper_build_and_preflight_fail_before_stop(
    tmp_path: Path,
) -> None:
    for name, changes in (
        ("malformed", {"target_response": "not-a-commit\n"}),
        ("missing", {}),
        ("build", {"build_failure": 1}),
        ("preflight", {"preflight_failure": 1}),
    ):
        case = tmp_path / name
        fake, script = offer_harness(case)
        write_os(fake, CACHYOS)
        _stage_local_helpers(fake, script)
        previous = seed_previous(fake, active=name in {"build", "preflight"})
        fake.configure(**changes)
        if name == "missing":
            (fake.remote / "stage_openrazer_local.py").unlink()
        args = ["--version", TAG]
        if name in {"build", "preflight"}:
            args.append("--restart-service")
        result, commands = _run_tty(fake, script, b"y\n", *args)
        if name == "malformed":
            assert result.returncode == 0, result.stderr
            assert "did not return one canonical commit" in result.stdout
        elif name == "missing":
            assert result.returncode == 0, result.stderr
            assert "could not fetch the tagged local-build helper" in result.stdout
        else:
            assert result.returncode != 0
        assert not any(c[0] == "systemctl" and c[1:3] == ["--user", "stop"] for c in commands)
        if name in {"build", "preflight"}:
            assert installed_image(fake).read_bytes() == previous
            assert not any(c[0] == ASSET for c in commands)
        else:
            assert installed_image(fake).read_bytes() != previous
            assert any(c[0] == ASSET for c in commands)
        assert_private_cleanup(fake)


def test_apply_failure_keeps_naga_stopped_and_app_unchanged(tmp_path: Path) -> None:
    fake, script = offer_harness(tmp_path)
    write_os(fake, CACHYOS)
    _stage_local_helpers(fake, script)
    previous = seed_previous(fake)
    fake.configure(apply_failure=1)
    result, commands = _run_tty(fake, script, b"y\n", "--version", TAG, "--restart-service")
    assert result.returncode != 0
    assert "Naga remains stopped" in result.stderr
    assert installed_image(fake).read_bytes() == previous
    assert ["systemctl", "--user", "stop", "naga-control.service"] in commands
    assert ["systemctl", "--user", "start", "naga-control.service"] not in commands
    assert not any(c[0] == ASSET for c in commands)
    assert_private_cleanup(fake)


def test_v060_and_stable_tags_do_not_enter_local_helper_route(tmp_path: Path) -> None:
    for tag in ("v0.6.0", "v0.5.1"):
        case = tmp_path / tag.replace(".", "_")
        fake, script = offer_harness(case)
        write_os(fake, CACHYOS)
        _stage_local_helpers(fake, script)
        result, commands = fake.run("--version", tag, script=script)
        assert result.returncode == 0, result.stderr
        assert not _helper_urls(commands)
        assert not _local_events(commands)
        assert_private_cleanup(fake)
