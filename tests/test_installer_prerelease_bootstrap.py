"""Hermetic prerelease dispatcher selection and channel-isolation contracts."""

import os
import pty
import shutil
from pathlib import Path

import pytest

from tests.openrazer_installer_fakes import ROOT, InstallerHarness, harness

TAG = "v0.6.1-rc1+build.2"
API_URL = "https://api.github.com/repos/Rainexn0b/naga-control/releases?per_page=100"
README_COMMAND = (
    "curl -fsSL https://raw.githubusercontent.com/Rainexn0b/naga-control/main/install.sh "
    "-o install.sh && bash install.sh --prerelease"
)


def published_release(
    tag: str = TAG, published_at: str = "2026-12-04T10:20:30Z"
) -> dict[str, object]:
    return {
        "draft": False,
        "prerelease": True,
        "published_at": published_at,
        "tag_name": tag,
    }


def stage_dispatchers(fake: InstallerHarness, response: object | None = None) -> Path:
    fake.configure(releases_response=[published_release()] if response is None else response)
    shutil.copyfile(ROOT / "install.sh", fake.remote / "install.sh")
    (fake.remote / "install_user.sh").write_text(
        'printf "args: %s\\n" "$*"\nif read -r reply; then printf "stdin: %s\\n" "$reply"; fi\n'
    )
    (fake.remote / "uninstall.sh").write_text("exit 0\n")

    checkout = fake.root / "checkout"
    scripts = checkout / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "install_user.sh").write_text('echo "LOCAL CHECKOUT INSTALLER RAN"\n')
    (scripts / "uninstall.sh").write_text("exit 0\n")
    dispatcher = checkout / "install.sh"
    shutil.copyfile(ROOT / "install.sh", dispatcher)
    return dispatcher


def command_urls(commands: list[list[str]]) -> list[str]:
    return [
        argument for command in commands for argument in command if argument.startswith("https://")
    ]


def test_readme_prerelease_command_selects_latest_and_uses_tagged_bootstrap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = harness(tmp_path)
    stage_dispatchers(
        fake,
        [
            published_release("v0.6.0-rc1", "2026-11-01T10:20:30Z"),
            {
                **published_release("v9.0.0-rc1", "2026-12-05T10:20:30Z"),
                "draft": True,
            },
            {**published_release("v0.6.1", "2026-12-05T10:20:30Z"), "prerelease": False},
            published_release(TAG, "2026-12-04T10:20:30Z"),
        ],
    )
    matches = [
        line.strip()
        for line in (ROOT / "README.md").read_text().splitlines()
        if line.strip() == README_COMMAND
    ]
    assert matches == [README_COMMAND]

    work = fake.root / "work"
    work.mkdir()
    command_script = work / "documented-prerelease.sh"
    command_script.write_text(matches[0] + "\n")
    monkeypatch.chdir(work)
    result, commands = fake.run(script=command_script)

    assert result.returncode == 0, result.stderr
    urls = command_urls(commands)
    assert urls[0] == "https://raw.githubusercontent.com/Rainexn0b/naga-control/main/install.sh"
    assert API_URL in urls
    assert f"https://raw.githubusercontent.com/Rainexn0b/naga-control/{TAG}/install.sh" in urls
    assert (
        f"https://raw.githubusercontent.com/Rainexn0b/naga-control/{TAG}/scripts/install_user.sh"
        in urls
    )
    assert not any("/main/scripts/" in url for url in urls)
    assert not any("releases/latest" in url for url in urls)
    assert not list((fake.root / "temporary").iterdir())


def test_prerelease_from_checkout_uses_remote_tag_and_forces_env_overrides(
    tmp_path: Path,
) -> None:
    fake = harness(tmp_path)
    dispatcher = stage_dispatchers(fake)
    fake.environment["NAGA_CONTROL_BOOTSTRAP_REF"] = "main"
    fake.environment["NAGA_CONTROL_VERSION"] = "v0.1.0"
    result, commands = fake.run("--prerelease", script=dispatcher)

    assert result.returncode == 0, result.stderr
    assert "LOCAL CHECKOUT INSTALLER RAN" not in result.stdout
    assert f"args: --version {TAG}" in result.stdout
    urls = command_urls(commands)
    assert API_URL in urls
    assert any(url.endswith(f"/{TAG}/install.sh") for url in urls)
    assert any(url.endswith(f"/{TAG}/scripts/install_user.sh") for url in urls)
    assert not any("/main/scripts/" in url for url in urls)
    assert not list((fake.root / "temporary").iterdir())


@pytest.mark.parametrize(
    ("response", "api_failure", "error_text"),
    [
        ([], False, "no published non-draft prerelease"),
        ("not json", False, "prerelease selection failed"),
        ([published_release(TAG, "not-a-timestamp")], False, "invalid UTC published_at"),
        ([published_release("../unsafe")], False, "unsafe prerelease tag"),
        ([published_release("main")], False, "unsafe prerelease tag"),
        ([published_release(TAG + "\n")], False, "unsafe prerelease tag"),
        ([], True, "could not fetch the latest published prereleases"),
    ],
)
def test_prerelease_lookup_failures_do_not_download_installer(
    tmp_path: Path, response: object, api_failure: bool, error_text: str
) -> None:
    fake = harness(tmp_path)
    dispatcher = stage_dispatchers(fake, response)
    if api_failure:
        fake.configure(releases_api_failure=True)

    result, commands = fake.run("--prerelease", script=dispatcher)

    assert result.returncode != 0
    assert error_text in result.stderr
    urls = command_urls(commands)
    assert urls == [API_URL]
    assert not list((fake.root / "temporary").iterdir())


@pytest.mark.parametrize(
    "pin_args",
    [
        ("--ref", TAG),
        ("--version", TAG),
        ("--ref", TAG, "--version", TAG),
    ],
)
def test_explicit_pins_fail_before_network_with_prerelease(
    tmp_path: Path, pin_args: tuple[str, ...]
) -> None:
    fake = harness(tmp_path)
    dispatcher = stage_dispatchers(fake)
    result, commands = fake.run("--prerelease", *pin_args, script=dispatcher)
    assert result.returncode != 0
    assert "explicit --ref/--version pins cannot be combined" in result.stderr
    assert commands == []


def test_optional_flags_and_terminal_stdin_are_forwarded(tmp_path: Path) -> None:
    fake = harness(tmp_path)
    dispatcher = stage_dispatchers(fake)
    master, slave = pty.openpty()
    try:
        os.write(master, b"prerelease-answer\n")
        result, commands = fake.run(
            "--prerelease",
            "--install-openrazer",
            script=dispatcher,
            input_fd=slave,
        )
    finally:
        os.close(master)
        os.close(slave)

    assert result.returncode == 0, result.stderr
    assert f"args: --version {TAG} --install-openrazer" in result.stdout
    assert "stdin: prerelease-answer" in result.stdout
    assert "--prerelease" not in result.stdout
    assert any(url.endswith(f"/{TAG}/scripts/install_user.sh") for url in command_urls(commands))
