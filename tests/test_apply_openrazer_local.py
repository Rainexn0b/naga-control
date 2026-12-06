from __future__ import annotations

import fcntl
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace as NS
from typing import Any

import pytest

ROOT, SOURCE = Path(__file__).parents[1], "c" * 40
RECIPE, OLD = "b" * 40, "571c9ae3544e411dcdc9bab6a2780b1c66e4f5b3"
VERSION = "v0.6.1"
KERNEL = "7.2.4-1-cachyos"


def _load(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


stage = _load("stage_local_apply_test", ROOT / "scripts/stage_openrazer_local.py")
apply = _load("apply_local_test", ROOT / "scripts/apply_openrazer_local.py")


class TTY(io.StringIO):
    def isatty(self) -> bool:
        return True


@contextmanager
def _hold_fd9(path: Path) -> Generator[None, None, None]:
    fd = os.open(path, os.O_RDWR)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        prior = os.dup(9)
    except OSError:
        prior = None
    os.dup2(fd, 9)
    try:
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
        if prior is None:
            os.close(9)
        else:
            os.dup2(prior, 9)
            os.close(prior)


class Pilot:
    def __init__(
        self,
        root: Path,
        *,
        installed: bool = True,
        fail_compile: bool = False,
        stale_modules: bool = False,
        group: bool = True,
        pacman_exit: int = 0,
    ) -> None:
        self.root = root
        self.source = SOURCE
        self.installed = installed
        self.fail_compile = fail_compile
        self.stale_modules = stale_modules
        self.group = group
        self.pacman_exit = pacman_exit
        self.sudo: list[list[str]] = []
        self.calls: list[list[str]] = []
        self.options: list[dict[str, Any]] = []
        self.home = root / "home"
        self.state = self.home / ".local/share/naga-control"
        self.state.mkdir(parents=True, mode=0o755)
        (self.home / ".local").chmod(0o755)
        (self.home / ".local/share").chmod(0o755)
        self.lock = self.state / "install.lock"
        self.lock.touch(mode=0o644)
        self.lock.chmod(0o644)
        self.stage_dir = root / "stage"
        self.stage_dir.mkdir(mode=0o700)
        self.workspace = self.stage_dir / "openrazer-workspace"
        self.workspace.mkdir(mode=0o700)
        self._write_stage()
        self.stamps = root / "installed-doc"
        self.modules = root / "modules"
        self.kernel_root = self.modules / KERNEL
        self.dkms_dir = self.kernel_root / "updates/dkms"
        self.dkms_dir.mkdir(parents=True)
        self._module_paths: dict[str, Path] = {}
        if installed:
            self._write_stamps(OLD)
            self._write_modules()
        self.archive_members = self._write_packages()
        self.app_path = self.stage_dir / "apply_openrazer_local.py"
        self.stage_path = self.stage_dir / "stage_openrazer_local.py"
        shutil.copyfile(ROOT / "scripts/apply_openrazer_local.py", self.app_path)
        shutil.copyfile(ROOT / "scripts/stage_openrazer_local.py", self.stage_path)
        self.app_path.chmod(0o600)
        self.stage_path.chmod(0o600)

    def _write_stage(self) -> None:
        code = self.workspace / "code"
        for directory in (code, code / "buildpython", code / "buildpython/openrazer_packages"):
            directory.mkdir(mode=0o700)
        files: dict[str, str] = {}
        for relative in stage._FILES:
            data = (ROOT / relative).read_bytes()
            target = code / relative
            target.write_bytes(data)
            target.chmod(0o600)
            files[relative] = hashlib.sha256(data).hexdigest()
        receipt = stage._receipt(VERSION, RECIPE, SOURCE, files)
        (self.workspace / "receipt.json").write_bytes(receipt)
        (self.workspace / "receipt.json").chmod(0o600)
        (self.workspace / "receipt.sha256").write_text(hashlib.sha256(receipt).hexdigest() + "\n")
        (self.workspace / "receipt.sha256").chmod(0o600)
        build = self.workspace / "build-stage"
        for directory in (build, build / "home", build / "tmp", build / "packages", build / "build", build / "build/openrazer-local", build / "build/openrazer-local/src", build / "build/openrazer-local/src/openrazer"):  # fmt: skip
            directory.mkdir(mode=0o700)

    def _write_stamps(self, source: str) -> None:
        for role in ("openrazer-driver-dkms-local", "openrazer-daemon-local", "python-openrazer-local"):  # fmt: skip
            path = self.stamps / role / "source-commit"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source + "\n")
            path.chmod(0o644)

    def _write_modules(self) -> None:
        for name in ("razerkbd", "razermouse", "razerkraken", "razeraccessory"):
            path = self.dkms_dir / f"{name}.ko.zst"
            temporary = path.with_suffix(".replacement")
            temporary.write_bytes(("fresh-" + name).encode())
            temporary.chmod(0o644)
            temporary.replace(path)
            self._module_paths[name] = path

    def _write_packages(self) -> Callable[[Path, str | None], bytes]:
        package_dir = self.workspace / "build-stage/packages"
        names = (
            "openrazer-driver-dkms-local-3.12.1.pr2904.fix3-1-any.pkg.tar.zst",
            "openrazer-daemon-local-3.12.1.pr2904.fix3-1-any.pkg.tar.zst",
            "python-openrazer-local-3.12.1.pr2904.fix3-1-any.pkg.tar.zst",
        )
        minor = f"{sys.version_info.major}.{sys.version_info.minor}"
        site = f"usr/lib/python{minor}/site-packages/"
        contents: dict[str, dict[str, bytes]] = {}
        rows: list[str] = []
        for index, name in enumerate(names):
            role = name.removesuffix("-3.12.1.pr2904.fix3-1-any.pkg.tar.zst")
            deps: list[str] = ["dkms"] if index == 0 else [f"python>={minor}", f"python<{sys.version_info.major}.{sys.version_info.minor + 1}", f"{names[index - 1].split('-3.12.1.')[0]}=3.12.1.pr2904.fix3-1"]  # fmt: skip
            if index == 1:
                deps.append("dbus-python")
            if index == 2:
                deps.append("python-numpy")
            metadata = [f"pkgname = {role}", "pkgver = 3.12.1.pr2904.fix3-1", "arch = any"]
            metadata.extend(f"depend = {dep}" for dep in deps)
            members = {".PKGINFO": ("\n".join(metadata) + "\n").encode(), ".BUILDINFO": b"fake build provenance\n", f"usr/share/doc/{role}/source-commit": (SOURCE + "\n").encode()}  # fmt: skip
            if index == 1:
                members[site + "openrazer_daemon/__init__.py"] = b""
            if index == 2:
                members[site + "openrazer/__init__.py"] = b""
                members[site + "openrazer/client.py"] = b"class DeviceManager: pass\n"
            contents[name] = members
            archive = package_dir / name
            archive.write_bytes(("fixture:" + name).encode())
            archive.chmod(0o644)
            rows.append(f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {name}")
        sidecar = package_dir / "openrazer-arch-packages.sha256"
        sidecar.write_text("\n".join(rows) + "\n")
        sidecar.chmod(0o644)

        def reader(path: Path, member: str | None) -> bytes:
            members = contents[path.name]
            return ("\n".join(members) + "\n").encode() if member is None else members[member]

        return reader

    def configure_host(self, host: Any) -> None:
        def getpwuid(_uid: int) -> Any: return NS(pw_dir=str(self.home), pw_name="pilot")  # fmt: skip

        host.pwd.getpwuid = getpwuid
        host.STAMP_ROOT, host.STAMP_OWNER = self.stamps, os.geteuid()
        host.MODULE_OWNER = os.geteuid()
        host.MODULE_ROOT, host.KERNEL_BUILD_ROOT = self.modules, self.root / "kernel-build"

        def verify_headers(_kernel: str) -> bool: return True  # fmt: skip

        host.verify_headers = verify_headers
        host.RUNNER = self.run

    def run(self, command: list[str], **_options: Any) -> subprocess.CompletedProcess[bytes]:
        self.calls.append(command)
        self.options.append(_options)
        if command[0] == "/usr/bin/python3":
            if "PathFinder" in command[-1]:
                data = b"True True\n" if self.installed else b"False False\n"
            else:
                data = f"3.{sys.version_info.minor}\n".encode()
            return subprocess.CompletedProcess(command, 0, data, b"")
        if command[:2] == ["/usr/bin/uname", "-r"]:
            return subprocess.CompletedProcess(command, 0, (KERNEL + "\n").encode(), b"")
        if command[:2] == ["/usr/bin/pacman", "-Q"]:
            rows = ""
            if self.installed:
                rows = "".join(
                    f"{role} 3.12.1.pr2904.fix3-1\n"
                    for role in (
                        "openrazer-driver-dkms-local",
                        "openrazer-daemon-local",
                        "python-openrazer-local",
                    )
                )
            return subprocess.CompletedProcess(command, 0, rows.encode(), b"")
        if command[:2] == ["/usr/bin/dkms", "status"]:
            row = (
                f"openrazer-driver/3.12.1.pr2904.fix3, {KERNEL}, x86_64: installed\n"
                if self.installed
                else ""
            )
            return subprocess.CompletedProcess(command, 0, row.encode(), b"")
        if command[0] == "/usr/bin/modinfo":
            name = command[-1]
            if not self.installed or name not in self._module_paths:
                return subprocess.CompletedProcess(command, 1, b"", f"modinfo: ERROR: Module {name} not found.\n".encode())  # fmt: skip
            return subprocess.CompletedProcess(
                command, 0, f"{self._module_paths[name]}\n".encode(), b""
            )
        if command[0] == "/usr/bin/git":
            return subprocess.CompletedProcess(command, 0, (SOURCE + "\n").encode(), b"")
        if command[:2] == ["/bin/sh", str(self.workspace / "code/buildpython/openrazer_packages/dkms-make")]:  # fmt: skip
            return subprocess.CompletedProcess(command, int(self.fail_compile or command[2:] != [KERNEL, "LLVM=1"]), b"", b"")  # fmt: skip
        if command[:3] == ["/usr/bin/systemctl", "--user", "show"]:
            return subprocess.CompletedProcess(command, 0, b"inactive\n", b"")
        if command[0] == "/usr/bin/id":
            groups = b"pilot wheel openrazer\n" if self.group else b"pilot wheel\n"
            return subprocess.CompletedProcess(command, 0, groups, b"")
        if command[:4] == ["/usr/bin/sudo", "/usr/bin/pacman", "-U", "--"]:
            self.sudo.append(command)
            self.installed = True
            self._write_stamps(SOURCE)
            if not self.stale_modules:
                self._write_modules()
            return subprocess.CompletedProcess(command, self.pacman_exit, b"", b"")
        if command[:4] == ["/usr/bin/sudo", "/usr/bin/usermod", "-aG", "openrazer"]:
            self.sudo.append(command)
            return subprocess.CompletedProcess(command, 0, b"", b"")
        if command[:3] == ["/usr/bin/systemctl", "--user", "daemon-reload"]:
            return subprocess.CompletedProcess(command, 0, b"", b"")
        if command[:3] == ["/usr/bin/systemctl", "--user", "enable"]:
            return subprocess.CompletedProcess(command, 0, b"", b"")
        raise AssertionError(f"unexpected fake command: {command}")


def _call(
    pilot: Pilot, monkeypatch: pytest.MonkeyPatch, *args: str, answer: str = "", tty: bool = True
) -> int:
    monkeypatch.setattr(apply, "__file__", str(pilot.app_path))
    monkeypatch.setattr(apply, "_RUNNER", pilot.run)
    monkeypatch.setattr(apply, "_ARCHIVE_READER", pilot.archive_members)
    monkeypatch.setattr(apply, "_HOST_CONFIGURE", pilot.configure_host)
    test_sys: Any = NS(executable="/usr/bin/python3", modules=sys.modules, stderr=sys.stderr)
    test_sys.stdin = TTY(answer) if tty else io.StringIO(answer)
    test_sys.stdout = TTY() if tty else io.StringIO()
    monkeypatch.setattr(apply, "sys", test_sys)
    monkeypatch.setattr(apply, "input", lambda _prompt="": test_sys.stdin.readline(), raising=False)
    return apply.main([*args, "--version", VERSION, "--workspace", str(pilot.workspace), "--state-dir", str(pilot.state), *(["--installed-commit", OLD] if pilot.installed else [])])  # fmt: skip


def _find_call(calls: list[list[str]], prefix: list[str]) -> int:
    return next(i for i, command in enumerate(calls) if command[: len(prefix)] == prefix)


def test_same_version_replacement_is_one_exact_ordered_interactive_transaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pilot = Pilot(tmp_path, installed=True)
    with _hold_fd9(pilot.lock):
        assert _call(pilot, monkeypatch, "preflight") == 0
        assert _call(pilot, monkeypatch, "apply") == 0
    assert len(pilot.sudo) == 1
    command = pilot.sudo[0]
    assert command[:4] == ["/usr/bin/sudo", "/usr/bin/pacman", "-U", "--"]
    assert [Path(path).name for path in command[4:]] == ["openrazer-driver-dkms-local-3.12.1.pr2904.fix3-1-any.pkg.tar.zst", "openrazer-daemon-local-3.12.1.pr2904.fix3-1-any.pkg.tar.zst", "python-openrazer-local-3.12.1.pr2904.fix3-1-any.pkg.tar.zst"]  # fmt: skip
    assert "--needed" not in command and "--noconfirm" not in command
    assert all(path.startswith(str(pilot.workspace) + "/") for path in command[4:])
    options = pilot.options[pilot.calls.index(command)]
    assert options["timeout"] is None and options["close_fds"] is True
    assert options["stdin"] is None and options["stdout"] is None and options["stderr"] is None
    evidence = next(pilot.state.glob("openrazer-local-*.json"))
    record = json.loads(evidence.read_text())
    assert record["result"] == "verified" and str(evidence) not in capsys.readouterr().err
    assert record["old_source"] == OLD and record["new_source"] == SOURCE
    assert len(record["archives"]) == 3 and record["attempted"] is True
    assert record["post"]["dkms"].endswith("installed")


def test_failed_compile_and_tampering_both_prevent_sudo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pilot = Pilot(tmp_path / "compile", installed=False, fail_compile=True)
    with _hold_fd9(pilot.lock):
        assert _call(pilot, monkeypatch, "preflight") == 1
        receipt = json.loads((pilot.workspace / "build-stage/naga-dkms-preflight.json").read_text())
        assert receipt["compile"] == "failed"
        assert _call(pilot, monkeypatch, "apply") == 1
    assert pilot.sudo == []

    changed = Pilot(tmp_path / "tamper", installed=False)
    with _hold_fd9(changed.lock):
        assert _call(changed, monkeypatch, "preflight") == 0
        archive = next((changed.workspace / "build-stage/packages").glob("*.pkg.tar.zst"))
        archive.write_bytes(b"tampered")
        assert _call(changed, monkeypatch, "apply") == 1
    assert changed.sudo == []


def test_pretransaction_stamp_drift_blocks_sudo_and_apply_requires_tty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pilot = Pilot(tmp_path, installed=True)
    with _hold_fd9(pilot.lock):
        assert _call(pilot, monkeypatch, "preflight") == 0
        (pilot.stamps / "openrazer-driver-dkms-local/source-commit").write_text("d" * 40 + "\n")
        assert _call(pilot, monkeypatch, "apply") == 1
    assert pilot.sudo == []

    no_tty = Pilot(tmp_path / "no-tty", installed=False)
    assert _call(no_tty, monkeypatch, "apply", tty=False) == 1
    assert no_tty.sudo == []


def test_pacman_success_with_stale_dkms_module_files_fails_and_keeps_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pilot = Pilot(tmp_path, installed=True, stale_modules=True)
    with _hold_fd9(pilot.lock):
        assert _call(pilot, monkeypatch, "preflight") == 0
        assert _call(pilot, monkeypatch, "apply") == 1
    assert len(pilot.sudo) == 1
    evidence = next(pilot.state.glob("openrazer-local-*.json"))
    record = json.loads(evidence.read_text())
    assert record["result"] == "failed-verification"
    assert record["pacman_returncode"] == 0
    assert record["post"]["modules"] == record["dkms_before"]["modules"]
    assert list(pilot.state.glob("*.pkg.tar*")) == []


def test_pacman_error_leaves_durable_evidence_without_retry_or_rollback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pilot = Pilot(tmp_path, installed=False, pacman_exit=1)
    with _hold_fd9(pilot.lock):
        assert _call(pilot, monkeypatch, "preflight") == 0
        assert _call(pilot, monkeypatch, "apply") == 1
    assert [command[1:4] for command in pilot.sudo] == [
        ["/usr/bin/pacman", "-U", "--"],
    ]
    evidence = next(pilot.state.glob("openrazer-local-*.json"))
    record = json.loads(evidence.read_text())
    assert record["attempted"] is True
    assert record["pacman_returncode"] == 1
    assert record["result"] == "failed-verification"
    assert f"transaction receipt: {evidence}" in capsys.readouterr().err
    assert not any(
        command[:3] == ["/usr/bin/systemctl", "--user", "enable"] for command in pilot.calls
    )


def test_openrazer_group_is_a_separate_consent_and_enable_never_starts_daemon(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pilot = Pilot(tmp_path, installed=False, group=False)
    with _hold_fd9(pilot.lock):
        assert _call(pilot, monkeypatch, "preflight") == 0
        assert _call(pilot, monkeypatch, "apply", answer="yes\n") == 0
    transaction = _find_call(pilot.calls, ["/usr/bin/sudo", "/usr/bin/pacman", "-U"])
    group = _find_call(pilot.calls, ["/usr/bin/sudo", "/usr/bin/usermod", "-aG", "openrazer"])
    enable = _find_call(pilot.calls, ["/usr/bin/systemctl", "--user", "enable"])
    assert transaction < group < enable
    assert pilot.calls[enable] == [
        "/usr/bin/systemctl",
        "--user",
        "enable",
        "openrazer-daemon.service",
    ]
    assert "--now" not in pilot.calls[enable]
