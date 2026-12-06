from __future__ import annotations

import fcntl
import os
import subprocess
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from buildpython.openrazer_packages import local_host as host

KERNEL = "7.2.4-1-cachyos"
OLD = "571c9ae3544e411dcdc9bab6a2780b1c66e4f5b3"
TARGET = "a" * 40


@contextmanager
def _fd9(path: Path, *, locked: bool) -> Generator[None, None, None]:
    fd = os.open(path, os.O_RDWR)
    if locked:
        fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        previous = os.dup(9)
    except OSError:
        previous = None
    os.dup2(fd, 9)
    try:
        yield
    finally:
        if locked:
            fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
        if previous is None:
            os.close(9)
        else:
            os.dup2(previous, 9)
            os.close(previous)


def _user_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    home = tmp_path / "home"
    state = home / ".local/share/naga-control"
    state.mkdir(parents=True, mode=0o755)
    state.chmod(0o755)
    (home / ".local").chmod(0o755)
    (home / ".local/share").chmod(0o755)

    def getpwuid(_uid: int) -> Any:
        return SimpleNamespace(pw_dir=str(home))

    monkeypatch.setattr(host.pwd, "getpwuid", getpwuid)
    return home, state


def test_user_state_and_inherited_lock_accept_installer_modes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _home, state = _user_state(tmp_path, monkeypatch)
    lock = state / "install.lock"
    lock.touch(mode=0o644)
    lock.chmod(0o644)
    uid, actual_home = host.verify_user_state(state)
    assert uid == os.geteuid()
    assert actual_home == _home
    with lock.open("rb"), _fd9(lock, locked=True):
        host.verify_installer_lock(state, uid)


def test_unlocked_fd9_and_wrong_inode_are_refused_without_proc_lock_assumptions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _home, state = _user_state(tmp_path, monkeypatch)
    lock = state / "install.lock"
    other = state / "other.lock"
    lock.touch()
    other.touch()
    with _fd9(other, locked=True), pytest.raises(ValueError, match="exact installer lock"):
        host.verify_installer_lock(state, os.geteuid())
    with _fd9(lock, locked=False), pytest.raises(ValueError, match="not held"):
        host.verify_installer_lock(state, os.geteuid())


def test_inventory_accepts_only_absent_or_exact_expected_trio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_imports() -> tuple[bool, bool]:
        return False, False

    monkeypatch.setattr(host, "_imports", no_imports)

    def empty_run(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(command, 0, b"", b"")

    monkeypatch.setattr(host, "_run", empty_run)
    assert host.inventory(None) == {"source": None, "state": "absent"}
    with pytest.raises(ValueError, match="partial"):

        def partial_run(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[bytes]:
            return subprocess.CompletedProcess(
                command, 0, b"openrazer-daemon-local 3.12.1.pr2904.fix3-1\n", b""
            )

        monkeypatch.setattr(host, "_run", partial_run)
        host.inventory(None)

    def managed_run(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        rows = "\n".join(f"{role} {host.PACKAGE_VERSION}" for role in host.ROLES) + "\n"
        return subprocess.CompletedProcess(command, 0, rows.encode(), b"")

    monkeypatch.setattr(host, "_run", managed_run)
    stamp_root = tmp_path / "doc"
    for role in host.ROLES:
        path = stamp_root / role / "source-commit"
        path.parent.mkdir(parents=True)
        path.write_text(OLD + "\n")
        path.chmod(0o644)
    monkeypatch.setattr(host, "STAMP_ROOT", stamp_root)
    monkeypatch.setattr(host, "STAMP_OWNER", os.geteuid())
    monkeypatch.setattr(host, "MODULE_OWNER", os.geteuid())

    def yes_imports() -> tuple[bool, bool]:
        return True, True

    monkeypatch.setattr(host, "_imports", yes_imports)
    for known in host.OLD_SOURCES:
        for role in host.ROLES:
            (stamp_root / role / "source-commit").write_text(known + "\n")
        assert host.inventory(known) == {"source": known, "state": "managed"}
    for role in host.ROLES:
        (stamp_root / role / "source-commit").write_text(TARGET + "\n")
    assert host.inventory(TARGET, require_managed=True) == {"source": TARGET, "state": "managed"}
    (stamp_root / host.ROLES[-1] / "source-commit").write_text(OLD + "\n")
    with pytest.raises(ValueError, match="mixed"):
        host.inventory(OLD)


def test_snapshot_requires_all_four_modules_in_current_dkms_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    modules = tmp_path / "modules"
    root = modules / KERNEL
    dkms = root / "updates/dkms"
    dkms.mkdir(parents=True)
    paths: dict[str, Path] = {}
    for module in host.MODULES:
        path = dkms / f"{module}.ko.zst"
        path.write_bytes(module.encode())
        path.chmod(0o644)
        paths[module] = path
    monkeypatch.setattr(host, "MODULE_ROOT", modules)
    monkeypatch.setattr(host, "MODULE_OWNER", os.geteuid())
    cohort = {"source": OLD, "state": "managed"}

    def run(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        if command[:2] == ["/usr/bin/dkms", "status"]:
            row = f"openrazer-driver/3.12.1.pr2904.fix3, {KERNEL}, x86_64: installed\n"
            return subprocess.CompletedProcess(command, 0, row.encode(), b"")
        path = paths[command[-1]]
        return subprocess.CompletedProcess(command, 0, f"{path}\n".encode(), b"")

    monkeypatch.setattr(host, "RUNNER", run)
    snapshot = host.snapshot(KERNEL, cohort)
    assert snapshot["dkms"].endswith("x86_64: installed")
    before = snapshot
    assert host.modules_fresh(before, before, 0) is False
    for _module, path in paths.items():
        replacement = path.with_suffix(".new")
        replacement.write_bytes(path.read_bytes() + b"new")
        replacement.replace(path)
    after = host.snapshot(KERNEL, cohort)
    assert host.modules_fresh(before, after, 0) is True


def test_module_outside_dkms_tree_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "modules" / KERNEL
    (root / "updates/dkms").mkdir(parents=True)
    outside = root / "kernel/razerkbd.ko"
    outside.parent.mkdir()
    outside.write_bytes(b"module")
    monkeypatch.setattr(host, "MODULE_ROOT", tmp_path / "modules")
    monkeypatch.setattr(host, "MODULE_OWNER", os.geteuid())

    def run(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        if command[:2] == ["/usr/bin/dkms", "status"]:
            row = f"openrazer-driver/3.12.1.pr2904.fix3, {KERNEL}, x86_64: installed\n"
            return subprocess.CompletedProcess(command, 0, row.encode(), b"")
        return subprocess.CompletedProcess(command, 0, f"{outside}\n".encode(), b"")

    monkeypatch.setattr(host, "RUNNER", run)
    with pytest.raises(ValueError, match="updates/dkms"):
        host.snapshot(KERNEL, {"source": OLD, "state": "managed"})


def test_repair_probe_distinguishes_stale_index_from_real_active_modules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    modules = tmp_path / "modules"
    root = modules / KERNEL
    dkms = root / "updates/dkms"
    dkms.mkdir(parents=True)
    paths = {name: dkms / f"{name}.ko.zst" for name in host.MODULES}
    monkeypatch.setattr(host, "MODULE_ROOT", modules)
    monkeypatch.setattr(host, "MODULE_OWNER", os.geteuid())
    row = "openrazer-driver/3.12.1.pr2904.fix3, 6.18.60-2-cachyos-lts, x86_64: installed\n"

    def run(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        if command[:2] == ["/usr/bin/dkms", "status"]:
            return subprocess.CompletedProcess(command, 0, row.encode(), b"")
        return subprocess.CompletedProcess(command, 0, f"{paths[command[-1]]}\n".encode(), b"")

    monkeypatch.setattr(host, "RUNNER", run)
    cohort = {"source": TARGET, "state": "managed"}
    result = host.probe_snapshot(KERNEL, cohort)
    assert result["state"] == "missing"
    assert result["dkms"] is None and result["dkms_rows"] == [row.rstrip("\n")]
    assert result["modules"] == dict.fromkeys(host.MODULES)

    paths["razermouse"].write_bytes(b"stale real module")
    with pytest.raises(ValueError, match="module files exist"):
        host.probe_snapshot(KERNEL, cohort)


def test_repair_probe_rejects_unknown_dkms_rows_and_foreign_module_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    modules = tmp_path / "modules"
    dkms = modules / KERNEL / "updates/dkms"
    dkms.mkdir(parents=True)
    monkeypatch.setattr(host, "MODULE_ROOT", modules)
    monkeypatch.setattr(host, "MODULE_OWNER", os.geteuid())
    foreign = tmp_path / "razerkbd.ko"
    row = b"openrazer-driver/3.12.1.pr2904.fix4, 6.18.60-2-cachyos-lts, x86_64: installed\n"

    def run(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        if command[:2] == ["/usr/bin/dkms", "status"]:
            return subprocess.CompletedProcess(command, 0, row, b"")
        return subprocess.CompletedProcess(command, 0, f"{foreign}\n".encode(), b"")

    monkeypatch.setattr(host, "RUNNER", run)
    with pytest.raises(ValueError, match="unknown OpenRazer DKMS"):
        host.probe_snapshot(KERNEL, {"source": TARGET, "state": "managed"})

    def exact_row(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        if command[:2] == ["/usr/bin/dkms", "status"]:
            valid = (
                b"openrazer-driver/3.12.1.pr2904.fix3, 6.18.60-2-cachyos-lts, x86_64: installed\n"
            )
            return subprocess.CompletedProcess(command, 0, valid, b"")
        return subprocess.CompletedProcess(command, 0, f"{foreign}\n".encode(), b"")

    monkeypatch.setattr(host, "RUNNER", exact_row)
    with pytest.raises(ValueError, match="current-kernel updates/dkms"):
        host.probe_snapshot(KERNEL, {"source": TARGET, "state": "managed"})

    alias = tmp_path / "module-alias"
    alias.symlink_to(modules, target_is_directory=True)

    def aliased_row(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        if command[:2] == ["/usr/bin/dkms", "status"]:
            valid = (
                b"openrazer-driver/3.12.1.pr2904.fix3, 6.18.60-2-cachyos-lts, x86_64: installed\n"
            )
            return subprocess.CompletedProcess(command, 0, valid, b"")
        path = alias / KERNEL / "updates/dkms" / f"{command[-1]}.ko.zst"
        return subprocess.CompletedProcess(command, 0, f"{path}\n".encode(), b"")

    monkeypatch.setattr(host, "RUNNER", aliased_row)
    with pytest.raises(ValueError, match="current-kernel updates/dkms"):
        host.probe_snapshot(KERNEL, {"source": TARGET, "state": "managed"})


def test_repair_probe_rejects_symlinked_module_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    modules = tmp_path / "modules"
    dkms = modules / KERNEL / "updates/dkms"
    dkms.mkdir(parents=True)
    external = tmp_path / "external"
    external.mkdir()
    dkms.rmdir()
    dkms.symlink_to(external, target_is_directory=True)
    monkeypatch.setattr(host, "MODULE_ROOT", modules)
    monkeypatch.setattr(host, "MODULE_OWNER", os.geteuid())

    def run(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        if command[:2] == ["/usr/bin/dkms", "status"]:
            row = b"openrazer-driver/3.12.1.pr2904.fix3, 6.18.60-2-cachyos-lts, x86_64: installed\n"
            return subprocess.CompletedProcess(command, 0, row, b"")
        path = dkms / f"{command[-1]}.ko.zst"
        return subprocess.CompletedProcess(command, 0, f"{path}\n".encode(), b"")

    monkeypatch.setattr(host, "RUNNER", run)
    with pytest.raises(ValueError, match="unsafe OpenRazer module directory"):
        host.probe_snapshot(KERNEL, {"source": TARGET, "state": "managed"})


def test_verify_headers_adds_llvm_tools_for_clang_kernel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tree = tmp_path / "headers/build"
    tree.mkdir(parents=True)
    (tree / ".config").touch()
    (tree / "Makefile").touch()
    monkeypatch.setattr(host, "KERNEL_BUILD_ROOT", tmp_path)
    config = [b"CONFIG_CC_IS_CLANG=y\n"]

    def read_header_file(path: Path, _owner: int, _limit: int) -> bytes:
        return config[0] if path.name == ".config" else b""

    monkeypatch.setattr(host, "_file", read_header_file)
    tools: list[str] = []

    def which(tool: str) -> bool:
        tools.append(tool)
        return True

    monkeypatch.setattr(host, "_which", which)

    assert host.verify_headers("headers") is True
    assert set(
        (
            "clang",
            "ld.lld",
            "llvm-ar",
            "llvm-nm",
            "llvm-objcopy",
            "llvm-objdump",
            "llvm-readelf",
            "llvm-strip",
        )
    ) <= set(tools)
    tools.clear()
    config[0] = b"CONFIG_CC_IS_GCC=y\n"
    assert host.verify_headers("headers") is False
    assert set(tools) == {"make", "cc", "dkms", "git", "grep"}
