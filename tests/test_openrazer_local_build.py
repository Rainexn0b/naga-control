"""Fake-only tests for the local Arch package staging contract."""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from buildpython.openrazer_packages import local_build
from buildpython.openrazer_packages.pin import (
    PACKAGE_NAMES,
    package_filenames,
    package_version,
    read_pin,
)
from tests.release_assets_fakes import ROOT

RECIPE = ROOT / "buildpython/openrazer_packages"
COMMIT = "abcdef0123456789abcdef0123456789abcdef01"
FORBIDDEN = {
    "--syncdeps",
    "--install",
    "--noconfirm",
    "--nocheck",
    "--nodeps",
    "sudo",
}


def _recipe_fixture(path: Path) -> Path:
    path.mkdir(mode=0o700)
    for name in ("PKGBUILD", "pin.py", "check_tests.py", "dkms-make", "openrazer.conf", "pin.conf"):
        shutil.copyfile(RECIPE / name, path / name)
    return path


def _fixture_packages(
    directory: Path, pin: dict[str, str], *, bad_stamp: bool = False
) -> dict[str, dict[str, bytes]]:
    version = package_version(pin)
    minor = f"{sys.version_info.major}.{sys.version_info.minor}"
    contents: dict[str, dict[str, bytes]] = {}
    for index, (name, filename) in enumerate(
        zip(PACKAGE_NAMES, package_filenames(pin), strict=True)
    ):
        dependencies = (
            ["dkms"]
            if index == 0
            else [
                f"python>={minor}",
                f"python<{sys.version_info.major}.{sys.version_info.minor + 1}",
                (f"{PACKAGE_NAMES[index - 1]}={version}" if index > 0 else "dbus-python"),
            ]
        )
        if index == 1:
            dependencies.append("dbus-python")
        info = [
            f"pkgname = {name}",
            f"pkgver = {version}",
            "arch = any",
            *(f"depend = {item}" for item in dependencies),
        ]
        members: dict[str, bytes] = {
            ".PKGINFO": ("\n".join(info) + "\n").encode(),
            ".BUILDINFO": b"fixture build metadata\n",
            f"usr/share/doc/{name}/source-commit": (
                ("0" * 40 if bad_stamp else pin["OPENRAZER_COMMIT"]) + "\n"
            ).encode(),
        }
        if index in (1, 2):
            package = "openrazer_daemon" if index == 1 else "openrazer"
            root = f"usr/lib/python{minor}/site-packages/{package}"
            members[f"{root}/__init__.py"] = b"# fixture package\n"
            if index == 2:
                members[f"{root}/client.py"] = b"# fixture client\n"
        contents[filename] = members
        (directory / filename).write_bytes(f"fixture {name}\n".encode())
    return contents


def _archive_reader(contents: dict[str, dict[str, bytes]]) -> local_build.validation.ArchiveReader:
    def read(path: Path, member: str | None) -> bytes:
        entries = contents[path.name]
        if member is None:
            return ("\n".join(entries) + "\n").encode()
        normalized = member.removeprefix("./")
        return entries[normalized]

    return read


def _prepare_fakes(
    monkeypatch: pytest.MonkeyPatch,
    recipe: Path,
    *,
    build_failure: bool = False,
    missing_archives: bool = False,
    bad_stamp: bool = False,
) -> tuple[list[tuple[list[str], Path, dict[str, str]]], dict[str, dict[str, bytes]]]:
    monkeypatch.setattr(local_build, "_RECIPE_DIR", recipe)

    def find_tool(_tool: str, path: str | None = None) -> str:
        return f"{path or ''}/fake"

    monkeypatch.setattr(local_build.shutil, "which", find_tool)
    calls: list[tuple[list[str], Path, dict[str, str]]] = []
    contents: dict[str, dict[str, bytes]] = {}

    def run(
        command: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        check: bool,
        capture_output: bool,
        text: bool,
    ) -> subprocess.CompletedProcess[str]:
        calls.append((command, cwd, env))
        assert check and capture_output and text
        if command == ["makepkg", "--verifysource"]:
            return subprocess.CompletedProcess(command, 0, "", "")
        assert command == ["makepkg", "--cleanbuild", "--log", "--check"]
        if build_failure:
            raise subprocess.CalledProcessError(1, command, stderr="fixture build failure")
        if not missing_archives:
            pin = read_pin(cwd / "pin.conf")
            contents.update(_fixture_packages(Path(env["PKGDEST"]), pin, bad_stamp=bad_stamp))
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(local_build, "_RUNNER", run)
    monkeypatch.setattr(local_build, "_ARCHIVE_READER", _archive_reader(contents))
    return calls, contents


def _private_stage(path: Path) -> Path:
    path.mkdir(mode=0o700)
    return path


def test_build_returns_exact_validated_cohort_and_scrubs_ambient_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recipe = _recipe_fixture(tmp_path / "trusted-recipe")
    stage = _private_stage(tmp_path / "stage")
    calls, content = _prepare_fakes(monkeypatch, recipe)
    ambient = {
        "DBUS_SESSION_BUS_ADDRESS": "unix:path=/ambient",
        "GIT_CONFIG_GLOBAL": "/ambient/gitconfig",
        "GIT_DIR": "/ambient/git",
        "MAKEFLAGS": "-j99",
        "MAKEPKG_CONF": "/ambient/makepkg.conf",
        "LD_PRELOAD": "",
        "PYTHONPATH": "/ambient/python",
        "PYTHONHOME": "/ambient/python-home",
    }
    for key, value in ambient.items():
        monkeypatch.setenv(key, value)

    monkeypatch.setattr(local_build, "_ARCHIVE_READER", None)
    fixture_reader = _archive_reader(content)
    real_run = subprocess.run
    validation_calls: list[tuple[list[str], Path | None, dict[str, str] | None]] = []

    def safe_validation_run(
        command: list[str],
        *,
        check: bool,
        capture_output: bool = False,
        cwd: Path | None = None,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[bytes]:
        validation_calls.append((command, cwd, env))
        assert check and env == calls[0][2]
        assert env is not None and set(env).isdisjoint(ambient)
        assert env["PATH"] == "/usr/bin:/bin:/usr/sbin:/sbin"
        if command[0] == "bsdtar":
            assert capture_output and cwd == stage / "tmp"
            member = None if "-tf" in command else command[-1]
            archive_path = Path(command[2])
            return subprocess.CompletedProcess(
                command, 0, stdout=fixture_reader(archive_path, member), stderr=b""
            )
        assert command[0] == sys.executable
        assert cwd is not None and cwd.parent == stage / "tmp"
        assert stat.S_IMODE(cwd.stat().st_mode) == 0o700
        return real_run(command, check=check, capture_output=capture_output, cwd=cwd, env=env)

    monkeypatch.setattr(local_build.validation.subprocess, "run", safe_validation_run)
    result = local_build.stage_local_packages(stage, COMMIT)

    pin = read_pin(stage / "recipe/pin.conf")
    expected_archives = tuple(stage / "packages" / filename for filename in package_filenames(pin))
    assert result == (*expected_archives, stage / "packages/openrazer-arch-packages.sha256")
    assert all(path.is_file() and not path.is_symlink() for path in result)
    assert [path.name for path in result[:3]] == list(package_filenames(pin))
    assert pin["OPENRAZER_COMMIT"] == COMMIT
    assert package_version(pin) == "3.12.1.pr2904.fix3-1"
    assert (recipe / "pin.conf").read_bytes() == (RECIPE / "pin.conf").read_bytes()
    canonical_pin = read_pin(RECIPE / "pin.conf")
    assert {key: value for key, value in pin.items() if key != "OPENRAZER_COMMIT"} == {
        key: value for key, value in canonical_pin.items() if key != "OPENRAZER_COMMIT"
    }
    assert {path.name for path in (stage / "recipe").iterdir()} == {
        "PKGBUILD",
        "pin.py",
        "check_tests.py",
        "dkms-make",
        "openrazer.conf",
        "pin.conf",
    }
    assert "OPENRAZER_COMMIT" in (stage / "recipe/PKGBUILD").read_text()
    assert "#commit=$_commit" in (stage / "recipe/PKGBUILD").read_text()
    assert len(calls) == 2
    assert any(command[0] == "bsdtar" for command, _, _ in validation_calls)
    assert any(command[0] == sys.executable for command, _, _ in validation_calls)
    assert [call[0] for call in calls] == [
        ["makepkg", "--verifysource"],
        ["makepkg", "--cleanbuild", "--log", "--check"],
    ]
    for command, cwd, environment in calls:
        assert cwd == stage / "recipe"
        assert not (set(command) & FORBIDDEN)
        assert set(environment).isdisjoint(ambient)
        assert environment["PATH"] == "/usr/bin:/bin:/usr/sbin:/sbin"
        assert environment["HOME"] == str(stage / "home")
        assert environment["PKGDEST"] == str(stage / "packages")
        assert environment["SRCDEST"] == str(stage / "sources")
        assert environment["BUILDDIR"] == str(stage / "build")
        assert environment["TMPDIR"] == str(stage / "tmp")
        for key in ("HOME", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "TMPDIR"):
            assert stat.S_IMODE(Path(environment[key]).stat().st_mode) == 0o700
    for _filename, members in content.items():
        stamp = next(value for key, value in members.items() if key.endswith("/source-commit"))
        assert stamp == f"{COMMIT}\n".encode()
        metadata = members[".PKGINFO"].decode()
        assert f"pkgver = {package_version(pin)}" in metadata
    sidecar = result[-1].read_text(encoding="ascii").splitlines()
    assert len(sidecar) == 3
    for line, archive in zip(sidecar, result[:3], strict=True):
        digest, filename = line.split("  ", 1)
        assert filename == archive.name
        assert digest == hashlib.sha256(archive.read_bytes()).hexdigest()


@pytest.mark.parametrize("bad_commit", ["A" * 40, "f" * 39, "g" * 40, ""])
def test_invalid_source_sha_rejected_before_stage_changes(tmp_path: Path, bad_commit: str) -> None:
    stage = _private_stage(tmp_path / "stage")
    with pytest.raises(ValueError, match="lowercase 40-hex"):
        local_build.stage_local_packages(stage, bad_commit)
    assert list(stage.iterdir()) == []


@pytest.mark.parametrize("problem", ["nonempty", "insecure"])
def test_bad_stage_fails_before_builder_is_invoked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, problem: str
) -> None:
    recipe = _recipe_fixture(tmp_path / "trusted-recipe")
    stage = _private_stage(tmp_path / "stage")
    if problem == "nonempty":
        (stage / "foreign").touch()
    else:
        stage.chmod(0o755)
    calls, _ = _prepare_fakes(monkeypatch, recipe)
    with pytest.raises(ValueError, match=r"empty|private"):
        local_build.stage_local_packages(stage, COMMIT)
    assert calls == []


def test_recipe_symlink_fails_before_builder_is_invoked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recipe = _recipe_fixture(tmp_path / "trusted-recipe")
    victim = tmp_path / "outside"
    victim.write_text("untrusted\n")
    (recipe / "dkms-make").unlink()
    (recipe / "dkms-make").symlink_to(victim)
    stage = _private_stage(tmp_path / "stage")
    calls, _ = _prepare_fakes(monkeypatch, recipe)
    with pytest.raises(ValueError, match="trusted recipe file"):
        local_build.stage_local_packages(stage, COMMIT)
    assert calls == []


def test_recipe_fifo_is_rejected_without_blocking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recipe = _recipe_fixture(tmp_path / "trusted-recipe")
    (recipe / "dkms-make").unlink()
    os.mkfifo(recipe / "dkms-make")
    stage = _private_stage(tmp_path / "stage")
    calls, _ = _prepare_fakes(monkeypatch, recipe)
    with pytest.raises(ValueError, match="Unsafe trusted recipe file"):
        local_build.stage_local_packages(stage, COMMIT)
    assert calls == []


def test_builder_failure_never_returns_a_package_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recipe = _recipe_fixture(tmp_path / "trusted-recipe")
    stage = _private_stage(tmp_path / "stage")
    calls, _ = _prepare_fakes(monkeypatch, recipe, build_failure=True)
    with pytest.raises(subprocess.CalledProcessError):
        local_build.stage_local_packages(stage, COMMIT)
    assert len(calls) == 2
    assert not (stage / "packages/openrazer-arch-packages.sha256").exists()


def test_missing_archive_set_never_returns_a_package_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recipe = _recipe_fixture(tmp_path / "trusted-recipe")
    stage = _private_stage(tmp_path / "stage")
    calls, _ = _prepare_fakes(monkeypatch, recipe, missing_archives=True)
    with pytest.raises(ValueError, match="exactly the three"):
        local_build.stage_local_packages(stage, COMMIT)
    assert len(calls) == 2
    assert not (stage / "packages/openrazer-arch-packages.sha256").exists()


def test_canonical_validation_failure_removes_sidecar_and_never_returns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recipe = _recipe_fixture(tmp_path / "trusted-recipe")
    stage = _private_stage(tmp_path / "stage")
    _prepare_fakes(monkeypatch, recipe, bad_stamp=True)
    with pytest.raises(ValueError, match="source stamp"):
        local_build.stage_local_packages(stage, COMMIT)
    assert not (stage / "packages/openrazer-arch-packages.sha256").exists()


def test_missing_build_tool_fails_without_running_makepkg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recipe = _recipe_fixture(tmp_path / "trusted-recipe")
    stage = _private_stage(tmp_path / "stage")
    calls, _ = _prepare_fakes(monkeypatch, recipe)

    def missing_makepkg(tool: str, path: str | None = None) -> str | None:
        return None if tool == "makepkg" else f"{path or ''}/fake"

    monkeypatch.setattr(local_build.shutil, "which", missing_makepkg)
    with pytest.raises(RuntimeError, match="makepkg"):
        local_build.stage_local_packages(stage, COMMIT)
    assert calls == []


def test_root_never_invokes_makepkg_or_changes_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recipe = _recipe_fixture(tmp_path / "trusted-recipe")
    stage = _private_stage(tmp_path / "stage")
    calls, _ = _prepare_fakes(monkeypatch, recipe)
    monkeypatch.setattr(local_build.os, "geteuid", lambda: 0)
    with pytest.raises(ValueError, match="non-root"):
        local_build.stage_local_packages(stage, COMMIT)
    assert calls == []
    assert list(stage.iterdir()) == []
