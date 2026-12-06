from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from buildpython.openrazer_packages import validation

SCRIPT = Path(__file__).parents[1] / "scripts/stage_openrazer_local.py"
SPEC = importlib.util.spec_from_file_location("stage_openrazer_local", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
stage_helper = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(stage_helper)

VERSION = "v0.6.1"
RECIPE_COMMIT = "b" * 40
SOURCE_COMMIT = "c" * 40
INSTALLED_COMMIT = "d" * 40
REQUIRED = stage_helper._FILES
PKG_FILES = (
    "openrazer-driver-dkms-local-3.12.1.pr2904.fix3-1-any.pkg.tar.zst",
    "openrazer-daemon-local-3.12.1.pr2904.fix3-1-any.pkg.tar.zst",
    "python-openrazer-local-3.12.1.pr2904.fix3-1-any.pkg.tar.zst",
)


class FakeCurl:
    def __init__(
        self,
        resolver_marker: Path,
        builder_marker: Path,
        *,
        failed_path: str | None = None,
    ) -> None:
        self.resolver_marker = resolver_marker
        self.builder_marker = builder_marker
        self.failed_path = failed_path
        self.tag_sha = RECIPE_COMMIT
        self.calls: list[tuple[list[str], dict[str, Any]]] = []
        self.files = self._files()

    def _files(self) -> dict[str, bytes]:
        files = {name: b"# staged release fixture\n" for name in REQUIRED}
        files["buildpython/__init__.py"] = b'"""Staged fixture package."""\n'
        files["buildpython/openrazer_packages/pin.conf"] = (
            'OPENRAZER_FORK_REPO="Rainexn0b/openrazer"\n'
            f'OPENRAZER_COMMIT="{SOURCE_COMMIT}"\n'
            'OPENRAZER_BRANCH="naga-v3-pro-compat"\n'
            'OPENRAZER_PKGVER="3.12.1.pr2904.fix3"\n'
            'OPENRAZER_PKGREL="1"\n'
        ).encode()
        files["buildpython/openrazer_packages/pin.py"] = (
            b"PACKAGE_NAMES = ('openrazer-driver-dkms-local', "
            b"'openrazer-daemon-local', 'python-openrazer-local')\n"
            b"def read_pin(path):\n"
            b"    return {'OPENRAZER_PKGVER': '3.12.1.pr2904.fix3', "
            b"'OPENRAZER_PKGREL': '1'}\n"
            b"def package_filenames(pin):\n"
            b"    return tuple(f'{name}-3.12.1.pr2904.fix3-1-any.pkg.tar.zst' "
            b"for name in PACKAGE_NAMES)\n"
        )
        files["buildpython/openrazer_packages/validation.py"] = (
            b"SIDECAR = 'openrazer-arch-packages.sha256'\n"
        )
        files["buildpython/openrazer_packages/local_source.py"] = (
            "from pathlib import Path\n"
            f"Path({str(self.resolver_marker)!r}).write_text('imported')\n"
            "def resolve_compat_target(installed_commit=None):\n"
            f"    Path({str(self.resolver_marker)!r}).write_text(str(installed_commit))\n"
            f"    return {SOURCE_COMMIT!r}\n"
        ).encode()
        files["buildpython/openrazer_packages/local_build.py"] = (
            "from pathlib import Path\n"
            "def stage_local_packages(workspace, source_commit):\n"
            f"    Path({str(self.builder_marker)!r}).write_text(str(workspace) + '|' + source_commit)\n"
            "    packages = workspace / 'packages'\n"
            "    packages.mkdir(mode=0o700)\n"
            f"    names = {PKG_FILES!r}\n"
            "    for name in names:\n"
            "        (packages / name).write_bytes(b'fixture archive')\n"
            "    sidecar = packages / 'openrazer-arch-packages.sha256'\n"
            "    sidecar.write_bytes(b'fixture checksum sidecar')\n"
            "    return tuple(packages / name for name in (*names, sidecar.name))\n"
        ).encode()
        return files

    def __call__(self, command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        self.calls.append((command, kwargs))
        assert command[0] == "/usr/bin/curl"
        assert command[1] == "--disable"
        assert "--location" not in command and "-L" not in command
        assert "--max-redirs" in command
        assert kwargs["timeout"] <= 17
        assert kwargs["stdin"] == subprocess.DEVNULL
        assert kwargs["cwd"] == "/"
        assert kwargs["env"] == {
            "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
            "HOME": "/nonexistent",
            "LC_ALL": "C",
            "LANG": "C",
        }
        url = command[command.index("--url") + 1]
        if url == stage_helper._API + VERSION:
            body = (self.tag_sha + "\n").encode()
        else:
            marker = stage_helper._RAW + RECIPE_COMMIT + "/"
            assert url.startswith(marker)
            relative = url.removeprefix(marker)
            if relative == self.failed_path:
                return subprocess.CompletedProcess(command, 22, b"", b"private fake stderr")
            body = self.files[relative]
        return subprocess.CompletedProcess(command, 0, body + b"\n200", b"private fake stderr")


def _workspace(path: Path) -> Path:
    path.mkdir(mode=0o700)
    path.chmod(0o700)
    return path


def _resolve(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    workspace: Path,
    *,
    failed_path: str | None = None,
) -> tuple[int, FakeCurl, Path, Path]:
    resolver_marker = workspace.parent / "resolver-called"
    builder_marker = workspace.parent / "builder-called"
    runner = FakeCurl(resolver_marker, builder_marker, failed_path=failed_path)
    monkeypatch.setattr(stage_helper, "_RUNNER", runner)
    code = stage_helper.main(
        [
            "resolve",
            "--version",
            VERSION,
            "--workspace",
            str(workspace),
            "--installed-commit",
            INSTALLED_COMMIT,
        ]
    )
    output = capsys.readouterr()
    assert code == 0, output.err
    assert output.out == SOURCE_COMMIT + "\n"
    assert output.err == ""
    return code, runner, resolver_marker, builder_marker


def test_resolve_uses_exact_tag_sha_and_allowlisted_raw_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = _workspace(tmp_path / "workspace")
    _, runner, resolver_marker, _ = _resolve(monkeypatch, capsys, workspace)
    urls = [command[command.index("--url") + 1] for command, _ in runner.calls]
    assert urls == [
        stage_helper._API + VERSION,
        *(stage_helper._RAW + RECIPE_COMMIT + "/" + path for path in REQUIRED),
    ]
    command, options = runner.calls[0]
    assert command[command.index("--header") + 1] == "Accept: application/vnd.github.sha"
    assert not any("Authorization" in item or "token" in item.lower() for item in command)
    assert options["env"]["HOME"] == "/nonexistent"
    assert resolver_marker.read_text() == INSTALLED_COMMIT
    receipt = json.loads((workspace / "receipt.json").read_text())
    assert receipt == {
        "files": {path: hashlib.sha256(runner.files[path]).hexdigest() for path in REQUIRED},
        "recipe_commit": RECIPE_COMMIT,
        "schema": 1,
        "source_commit": SOURCE_COMMIT,
        "version": VERSION,
    }
    assert (workspace / "receipt.sha256").read_text() == (
        hashlib.sha256((workspace / "receipt.json").read_bytes()).hexdigest() + "\n"
    )
    assert {
        path.name for path in (workspace / "code/buildpython/openrazer_packages").iterdir()
    } == {Path(path).name for path in REQUIRED[1:]} | {"local_dkms.py"}


@pytest.mark.parametrize(
    ("version", "installed"),
    [
        ("v0.6.0", INSTALLED_COMMIT),
        ("v0.6.01", INSTALLED_COMMIT),
        ("v0.6.1/refs", INSTALLED_COMMIT),
        (VERSION, "A" * 40),
        (VERSION, "z" * 40),
    ],
)
def test_invalid_refs_fail_before_network_or_workspace_changes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    version: str,
    installed: str,
) -> None:
    workspace = _workspace(tmp_path / "workspace")
    runner = FakeCurl(tmp_path / "resolver", tmp_path / "builder")
    monkeypatch.setattr(stage_helper, "_RUNNER", runner)
    result = stage_helper.main(
        [
            "resolve",
            "--version",
            version,
            "--workspace",
            str(workspace),
            "--installed-commit",
            installed,
        ]
    )
    output = capsys.readouterr()
    assert result == 1
    assert output.out == ""
    assert output.err.startswith("error:")
    assert runner.calls == []
    assert list(workspace.iterdir()) == []


def test_invalid_tag_sha_is_rejected_before_raw_source_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = _workspace(tmp_path / "workspace")
    runner = FakeCurl(tmp_path / "resolver", tmp_path / "builder")
    runner.tag_sha = "z" * 40
    monkeypatch.setattr(stage_helper, "_RUNNER", runner)
    result = stage_helper.main(["resolve", "--version", VERSION, "--workspace", str(workspace)])
    output = capsys.readouterr()
    assert result == 1
    assert output.out == ""
    assert output.err.startswith("error:")
    assert len(runner.calls) == 1
    assert list(workspace.iterdir()) == []


def test_build_uses_receipt_target_and_never_resolves_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = _workspace(tmp_path / "workspace")
    _, runner, resolver_marker, builder_marker = _resolve(monkeypatch, capsys, workspace)
    assert stage_helper.verify_staged_payload(VERSION, workspace) == (workspace / "code", RECIPE_COMMIT, SOURCE_COMMIT)  # fmt: skip
    resolver_marker.unlink()
    request_count = len(runner.calls)
    result = stage_helper.main(["build", "--version", VERSION, "--workspace", str(workspace)])
    output = capsys.readouterr()
    assert result == 0, output.err
    assert output.out == str(workspace / "build-stage/packages") + "\n"
    assert output.err == ""
    assert len(runner.calls) == request_count
    assert not resolver_marker.exists()
    assert builder_marker.read_text() == f"{workspace}/build-stage|{SOURCE_COMMIT}"
    assert {path.name for path in (workspace / "build-stage/packages").iterdir()} == {
        *PKG_FILES,
        "openrazer-arch-packages.sha256",
    }
    with pytest.raises(ValueError, match="resolved/build stage"):
        stage_helper.verify_staged_payload(VERSION, workspace)
    assert stage_helper.verify_staged_payload(VERSION, workspace, built=True) == (workspace / "code", RECIPE_COMMIT, SOURCE_COMMIT)  # fmt: skip


@pytest.mark.parametrize("tamper", ["code", "receipt", "symlink", "stale-version"])
def test_build_rejects_tampering_before_builder_import_or_execution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tamper: str,
) -> None:
    workspace = _workspace(tmp_path / "workspace")
    _, runner, resolver_marker, builder_marker = _resolve(monkeypatch, capsys, workspace)
    resolver_marker.unlink()
    if tamper == "code":
        with (workspace / "code/buildpython/openrazer_packages/PKGBUILD").open("ab") as output:
            output.write(b"# altered\n")
    elif tamper == "receipt":
        receipt = workspace / "receipt.json"
        receipt.write_bytes(receipt.read_bytes().replace(SOURCE_COMMIT.encode(), b"e" * 40))
    elif tamper == "symlink":
        target = workspace / "outside"
        target.write_text("# outside\n")
        code_file = workspace / "code/buildpython/openrazer_packages/PKGBUILD"
        code_file.unlink()
        code_file.symlink_to(target)
    version = "v0.6.2" if tamper == "stale-version" else VERSION
    result = stage_helper.main(["build", "--version", version, "--workspace", str(workspace)])
    output = capsys.readouterr()
    assert result == 1
    assert output.out == ""
    assert output.err.startswith("error:")
    assert len(runner.calls) == len(REQUIRED) + 1
    assert not builder_marker.exists()
    assert not (workspace / "build-stage").exists()


def test_nonobject_receipt_fails_as_value_error_before_key_access(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = _workspace(tmp_path / "workspace")
    _, _, resolver_marker, builder_marker = _resolve(monkeypatch, capsys, workspace)
    resolver_marker.unlink()
    raw = b"[]\n"
    (workspace / "receipt.json").write_bytes(raw)
    (workspace / "receipt.sha256").write_text(hashlib.sha256(raw).hexdigest() + "\n")
    result = stage_helper.main(["build", "--version", VERSION, "--workspace", str(workspace)])
    output = capsys.readouterr()
    assert result == 1
    assert output.out == ""
    assert "receipt must be a JSON object" in output.err
    assert "Traceback" not in output.err
    assert not builder_marker.exists()
    assert not (workspace / "build-stage").exists()


def test_failed_download_cleans_partial_stage_without_importing_staged_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = _workspace(tmp_path / "workspace")
    resolver_marker = tmp_path / "resolver-called"
    builder_marker = tmp_path / "builder-called"
    runner = FakeCurl(
        resolver_marker,
        builder_marker,
        failed_path="buildpython/openrazer_packages/local_build.py",
    )
    monkeypatch.setattr(stage_helper, "_RUNNER", runner)
    result = stage_helper.main(["resolve", "--version", VERSION, "--workspace", str(workspace)])
    output = capsys.readouterr()
    assert result == 1
    assert output.out == ""
    assert "private fake stderr" not in output.err
    assert output.err.startswith("error:")
    assert not resolver_marker.exists()
    assert not builder_marker.exists()
    assert list(workspace.iterdir()) == []


def test_workspace_symlink_and_root_are_rejected_before_curl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = _workspace(tmp_path / "workspace")
    link = tmp_path / "workspace-link"
    link.symlink_to(workspace, target_is_directory=True)
    runner = FakeCurl(tmp_path / "resolver", tmp_path / "builder")
    monkeypatch.setattr(stage_helper, "_RUNNER", runner)
    assert stage_helper.main(["resolve", "--version", VERSION, "--workspace", str(link)]) == 1
    capsys.readouterr()
    monkeypatch.setattr(stage_helper.os, "geteuid", lambda: 0)
    assert stage_helper.main(["resolve", "--version", VERSION, "--workspace", str(workspace)]) == 1
    capsys.readouterr()
    assert runner.calls == []
    assert list(workspace.iterdir()) == []


def test_isolated_import_probe_keeps_child_stdout_off_cli_stdout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pin = {"OPENRAZER_PKGVER": "3.12.1.pr2904.fix3", "OPENRAZER_PKGREL": "1"}
    minor = f"{sys.version_info.major}.{sys.version_info.minor}"
    site = f"usr/lib/python{minor}/site-packages/"

    def fake_validate(
        path: Path,
        name: str,
        _pin: dict[str, str],
        _reader: validation.ArchiveReader,
    ) -> tuple[str, dict[str, str]]:
        package = "openrazer_daemon" if name == "openrazer-daemon-local" else "openrazer"
        members = {site + package + "/__init__.py": "init"}
        if package == "openrazer":
            members[site + "openrazer/client.py"] = "client"
        return minor, members

    monkeypatch.setattr(validation, "validate_package", fake_validate)
    real_run = subprocess.run
    results: list[subprocess.CompletedProcess[bytes]] = []

    def capture_child(
        command: list[str], *, cwd: Path, env: dict[str, str], check: bool
    ) -> subprocess.CompletedProcess[bytes]:
        result = real_run(command, cwd=cwd, env=env, check=check, capture_output=True)
        results.append(result)
        return result

    monkeypatch.setattr(validation.subprocess, "run", capture_child)
    validation.check_imports(
        tmp_path,
        pin,
        minor,
        lambda _path, _member: b"# fake package\n",
        environment={"PATH": "/usr/bin:/bin", "TMPDIR": str(tmp_path)},
    )
    assert len(results) == 1
    assert results[0].stdout == b""
    assert b"Clean staged OpenRazer imports passed" in results[0].stderr
