"""Hidden GUI listeners must be caught without connecting or activating D-Bus."""

import json
import os
from pathlib import Path

import pytest

from tests.installer_app_fakes import (
    HELPER_OK,
    USER_FILES,
    app_harness,
    assert_private_cleanup,
    installed_image,
    mutations,
    seed_previous,
    stamp,
)
from tests.installer_openrazer_offer_fakes import write_os
from tests.openrazer_installer_fakes import TAG


def listener(name: str) -> str:
    return f"000000: 00000002 00000000 00010000 0001 01 1234 @{name}\n"


@pytest.mark.parametrize("opt_in", [False, True])
@pytest.mark.parametrize("active", [False, True])
def test_hidden_gui_refused_before_download_stop_or_packages(
    tmp_path: Path, opt_in: bool, active: bool
) -> None:
    fake, script = app_harness(tmp_path, helper=HELPER_OK)
    previous = seed_previous(fake, active=active)
    (fake.root / "unix-sockets").write_text(
        listener(f"org.nagacontrol.NagaControl-gui-{os.getuid()}")
    )
    arguments = ["--version", TAG, "--restart-service"]
    if opt_in:
        arguments.append("--install-openrazer")
    result, commands = fake.run(*arguments, script=script)
    assert result.returncode != 0
    assert "possibly hidden in the tray" in result.stderr
    assert "closing the window only hides it" in result.stderr
    assert mutations(commands) == []
    assert not any(c[0] in {"curl", "installer-helper"} for c in commands)
    assert installed_image(fake).read_bytes() == previous
    assert not (fake.root / "home/.local/share/naga-control/install.lock").exists()
    assert_private_cleanup(fake)


@pytest.mark.parametrize(
    "name",
    [
        "org.nagacontrol.NagaControl-gui-99999999",
        f"org.nagacontrol.NagaControl-gui-{os.getuid()}-other",
        f"prefix-org.nagacontrol.NagaControl-gui-{os.getuid()}",
        f"orgXnagacontrolXNagaControl-gui-{os.getuid()}",
    ],
)
def test_other_user_and_similar_names_do_not_block_install(tmp_path: Path, name: str) -> None:
    fake, script = app_harness(tmp_path)
    (fake.root / "unix-sockets").write_text(listener(name))
    result, _ = fake.run("--version", TAG, script=script)
    assert result.returncode == 0, result.stderr
    assert_private_cleanup(fake)


def test_missing_listener_inventory_is_unknown_not_gui_absence(tmp_path: Path) -> None:
    fake, script = app_harness(tmp_path)
    (fake.root / "unix-sockets").unlink()
    result, commands = fake.run("--version", TAG, script=script)
    assert result.returncode != 0
    assert "could not read GUI listener inventory" in result.stderr
    assert mutations(commands) == []


@pytest.mark.parametrize("gui", [False, True])
def test_reactivation_during_helper_never_replaces_image_and_cleanup_reads_state(
    tmp_path: Path, gui: bool
) -> None:
    fake, script = app_harness(tmp_path, helper=HELPER_OK)
    write_os(fake, "ID=arch\n")
    previous = seed_previous(fake)
    previous_tag = stamp(fake).read_bytes()
    fake.configure(reactivate_during_helper=True, gui_appears_during_helper=gui)
    result, commands = fake.run(
        "--version", TAG, "--install-openrazer", "--restart-service", script=script
    )
    assert result.returncode != 0
    assert ("possibly hidden in the tray" if gui else "became active again") in result.stderr
    assert "later D-Bus/GUI activation is not blocked" in result.stderr
    assert "stopped at final cleanup readback only" in result.stderr
    assert installed_image(fake).read_bytes() == previous
    assert stamp(fake).read_bytes() == previous_tag
    for relative in USER_FILES:
        assert (fake.root / "home" / relative).read_text() == "previous integration\n"
    assert not (fake.root / "installed.rules").exists()
    stop = ["systemctl", "--user", "stop", "naga-control.service"]
    assert commands.count(stop) == 2
    assert json.loads((fake.root / "state.json").read_text())["service_state"] == "inactive"
    assert not any("start" in c or "--now" in c for c in commands if c[0] == "systemctl")
    assert_private_cleanup(fake)


def test_cleanup_reactivation_is_reported_as_not_safely_stopped(tmp_path: Path) -> None:
    fake, script = app_harness(tmp_path, helper=HELPER_OK)
    write_os(fake, "ID=arch\n")
    previous = seed_previous(fake)
    fake.configure(reactivate_during_helper=True, reactivate_after_cleanup=True)
    result, commands = fake.run(
        "--version", TAG, "--install-openrazer", "--restart-service", script=script
    )
    assert result.returncode != 0
    assert "RESTORATION FAILED: final Naga service state is active" in result.stderr
    assert "stopped at final cleanup readback only" not in result.stderr
    assert json.loads((fake.root / "state.json").read_text())["service_state"] == "active"
    assert installed_image(fake).read_bytes() == previous
    assert not any("start" in c or "--now" in c for c in commands if c[0] == "systemctl")
    assert_private_cleanup(fake)
