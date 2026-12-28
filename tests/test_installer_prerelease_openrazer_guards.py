"""Narrow host, no-TTY, and stamp-file safety guards for the local route."""

import os
from pathlib import Path

from tests.installer_openrazer_offer_fakes import offer_harness, write_os
from tests.openrazer_installer_fakes import ROLES, InstallerHarness
from tests.openrazer_installer_fakes import VERSION as PACKAGE_VERSION

TAG = "v0.6.1"
OLD_COMMIT = "571c9ae3544e411dcdc9bab6a2780b1c66e4f5b3"
CACHYOS = 'NAME="CachyOS"\nID=cachyos\nID_LIKE=arch\n'


def _managed_cohort(fake: InstallerHarness, script: Path) -> None:
    source = script.read_text()
    script.write_text(source.replace("/usr/share/doc/", str(fake.root / "usr/share/doc") + "/"))
    fake.configure(
        installed=dict.fromkeys(ROLES, PACKAGE_VERSION),
        python_root=False,
        python_client=False,
        python_daemon=False,
    )
    for role in ROLES:
        stamp = fake.root / "usr/share/doc" / role / "source-commit"
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.write_text(OLD_COMMIT + "\n")


def _local_helper_urls(commands: list[list[str]]) -> list[str]:
    return [
        arg
        for command in commands
        if command[0] == "curl"
        for arg in command
        if arg.startswith("https://")
        and ("stage_openrazer_local.py" in arg or "apply_openrazer_local.py" in arg)
    ]


def test_local_route_rejects_arch_like_derivative_identity(tmp_path: Path) -> None:
    fake, script = offer_harness(tmp_path)
    write_os(fake, 'NAME="EndeavourOS"\nID=endeavouros\nID_LIKE=arch\n')

    result, commands = fake.run("--version", TAG, script=script)

    assert result.returncode == 0, result.stderr
    assert "exact Arch/archlinux/CachyOS identities" in result.stdout
    assert ["pacman", "-Q"] not in commands
    assert not _local_helper_urls(commands)


def test_stable_ubuntu_directs_to_matching_backend_without_package_changes(tmp_path: Path) -> None:
    for explicit in (False, True):
        fake, script = offer_harness(tmp_path / str(explicit))
        write_os(fake, 'ID=ubuntu\nVERSION_ID="24.04"\n')
        flags = ["--install-openrazer"] if explicit else []
        result, commands = fake.run("--version", "v0.6.3", *flags, script=script)
        assert (result.returncode != 0) == explicit, result.stderr
        assert "/blob/v0.6.3/docs/release-notes.md#required-openrazer" in (
            result.stderr if explicit else result.stdout
        )
        assert not _local_helper_urls(commands)
        assert not any(
            token in {"apt-get", "pacman", "installer-helper"} for cmd in commands for token in cmd
        )


def test_implicit_managed_cohort_without_tty_skips_helper_downloads(
    tmp_path: Path,
) -> None:
    fake, script = offer_harness(tmp_path)
    write_os(fake, CACHYOS)
    _managed_cohort(fake, script)

    result, commands = fake.run("--version", TAG, script=script)

    assert result.returncode == 0, result.stderr
    assert "implicit local-build offer requires a terminal" in result.stdout
    assert not _local_helper_urls(commands)
    assert not any(
        command[0] == "system-python3" and str(command[1:]).find("stage_openrazer") >= 0
        for command in commands
    )


def test_stamp_fifo_is_rejected_without_blocking(tmp_path: Path) -> None:
    fake, script = offer_harness(tmp_path)
    write_os(fake, CACHYOS)
    _managed_cohort(fake, script)
    stamp = fake.root / "usr/share/doc" / ROLES[0] / "source-commit"
    stamp.unlink()
    os.mkfifo(stamp)

    result, commands = fake.run("--version", TAG, script=script)

    assert result.returncode == 0, result.stderr
    assert (
        "inventory is partial, mixed, manual, unstamped, conflicting, or unknown" in result.stdout
    )
    assert not _local_helper_urls(commands)
