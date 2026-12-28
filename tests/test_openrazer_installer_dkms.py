"""A successful pacman transaction does not prove its DKMS hook succeeded."""

from pathlib import Path

import pytest

from tests.installer_app_fakes import (
    assert_private_cleanup,
    installed_image,
    seed_previous,
    stamp,
)
from tests.installer_openrazer_offer_fakes import make_arch_absent, offer_harness
from tests.openrazer_installer_fakes import TAG, harness

DKMS_STATUS = [
    "dkms",
    "status",
    "-m",
    "openrazer-driver",
    "-v",
    "3.12.1.pr2904.fix3",
    "-k",
    "fake-kernel",
    "-a",
    "x86_64",
]


def test_dkms_postflight_precedes_group_and_unit_changes(tmp_path: Path) -> None:
    fake = harness(tmp_path)
    fake.configure(groups="users")
    result, commands = fake.run("--yes", "--version", TAG, "--add-openrazer-group")
    assert result.returncode == 0, result.stderr
    transaction = next(c for c in commands if c[:3] == ["sudo", "pacman", "-U"])
    enable = ["systemctl", "--user", "enable", "openrazer-daemon.service"]
    assert commands.index(transaction) < commands.index(DKMS_STATUS) < commands.index(enable)
    addition = ["sudo", "usermod", "-aG", "openrazer", "desktop-user"]
    assert commands.index(DKMS_STATUS) < commands.index(addition)
    assert "Secure Boot trust and hardware readiness remain unverified" in result.stdout


@pytest.mark.parametrize(
    "status",
    [
        "",
        "openrazer-driver/3.12.1.pr2904.fix3: added",
        "openrazer-driver/3.12.1.pr2904.fix3, fake-kernel, x86_64: built",
        "openrazer-driver/3.12.1.pr2904.fix3, other-kernel-lts, x86_64: installed",
        "openrazer-driver/3.12.1.pr2904.fix1, fake-kernel, x86_64: installed",
        "openrazer-driver/3.12.1.pr2904.fix3, fake-kernel, x86_64: installed (WARNING! Diff between built and installed module!)",
    ],
)
def test_pacman_success_with_bad_dkms_status_fails_before_activation(
    tmp_path: Path, status: str
) -> None:
    fake = harness(tmp_path)
    fake.configure(dkms_status=status, groups="users")
    result, commands = fake.run("--yes", "--version", TAG, "--add-openrazer-group")
    assert result.returncode != 0
    assert "pacman can succeed despite a failed DKMS hook" in result.stderr
    assert "packages retained, no rollback or activation" in result.stderr
    assert "make.log" in result.stdout
    assert any(c[:3] == ["sudo", "pacman", "-U"] for c in commands)
    assert not any(c[:2] == ["sudo", "usermod"] for c in commands)
    assert not any(c[0] == "systemctl" and "enable" in c for c in commands)


def test_dkms_status_query_failure_is_not_success(tmp_path: Path) -> None:
    fake = harness(tmp_path)
    fake.configure(dkms_status_failure=1)
    result, commands = fake.run("--yes", "--version", TAG)
    assert result.returncode != 0
    assert "DKMS status query failed" in result.stderr
    assert not any(c[0] == "systemctl" and "enable" in c for c in commands)


def test_failed_dkms_hook_keeps_previous_naga_stopped_and_files_unchanged(tmp_path: Path) -> None:
    fake, script = offer_harness(tmp_path)
    make_arch_absent(fake)
    previous = seed_previous(fake)
    previous_tag = stamp(fake).read_bytes()
    fake.configure(dkms_status="openrazer-driver/3.12.1.pr2904.fix3: added")
    helper = fake.stage_openrazer(script.parent / "install_openrazer.sh")
    # Skip only the helper's summary; production manager prompts remain separate.
    helper.write_text(helper.read_text().replace("YES=0", "YES=1"))
    result, commands = fake.run(
        "--version", TAG, "--install-openrazer", "--restart-service", script=script
    )
    assert result.returncode != 0
    assert "pacman can succeed despite a failed DKMS hook" in result.stderr
    assert "Naga remains stopped" in result.stderr
    assert installed_image(fake).read_bytes() == previous
    assert stamp(fake).read_bytes() == previous_tag
    assert ["systemctl", "--user", "stop", "naga-control.service"] in commands
    assert not any("start" in c or "--now" in c for c in commands if c[0] == "systemctl")
    assert not (fake.root / "installed.rules").exists()
    assert_private_cleanup(fake)
