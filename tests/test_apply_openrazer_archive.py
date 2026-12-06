from __future__ import annotations

import importlib.util
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from buildpython.openrazer_packages import pin, validation

ROOT = Path(__file__).parents[1]
SOURCE = "c" * 40


def _load_apply() -> Any:
    path = ROOT / "scripts/apply_openrazer_local.py"
    spec = importlib.util.spec_from_file_location("apply_archive_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_default_archive_reader_uses_private_environment_and_package_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    apply = _load_apply()
    monkeypatch.setattr(apply, "_ARCHIVE_READER", None)
    workspace = tmp_path / "openrazer-workspace"
    build = workspace / "build-stage"
    packages = build / "packages"
    for directory in (
        workspace,
        build,
        *(
            build / name
            for name in (
                "home",
                "runtime",
                "config",
                "cache",
                "data",
                "tmp",
                "packages",
                "sources",
                "build",
                "logs",
            )
        ),
    ):
        directory.mkdir(mode=0o700)

    base = {
        "OPENRAZER_FORK_REPO": "Rainexn0b/openrazer",
        "OPENRAZER_COMMIT": apply._BASE_SOURCE,
        "OPENRAZER_BRANCH": "naga-v3-pro-compat",
        "OPENRAZER_PKGVER": "3.12.1.pr2904.fix3",
        "OPENRAZER_PKGREL": "1",
    }
    names = pin.package_filenames(base)
    for name in names:
        (packages / name).write_bytes(name.encode())
        (packages / name).chmod(0o644)
    (packages / "openrazer-arch-packages.sha256").write_text("sidecar\n")
    (packages / "openrazer-arch-packages.sha256").chmod(0o644)

    observed: dict[str, Any] = {}

    def run(command: list[str], **options: Any) -> subprocess.CompletedProcess[bytes]:
        observed.update(command=command, **options)
        return subprocess.CompletedProcess(command, 0, b"archive members\n", b"")

    monkeypatch.setattr(validation.subprocess, "run", run)

    def validate(
        directory: Path,
        _pin: dict[str, str],
        *,
        imports: bool,
        reader: Any,
        environment: dict[str, str],
    ) -> tuple[Path, ...]:
        assert imports
        assert reader(directory / names[0], None) == b"archive members\n"
        assert environment == apply._build_env(build)
        return (*(directory / name for name in names), directory / "openrazer-arch-packages.sha256")

    validation_module = SimpleNamespace(
        read_archive=validation.read_archive,
        validate_packages=validate,
    )

    def read_pin(_path: Path) -> dict[str, str]:
        return base

    pin_module = SimpleNamespace(
        read_pin=read_pin,
        package_filenames=pin.package_filenames,
    )
    checked, hashes = apply._package_set(
        tmp_path / "code", SOURCE, pin_module, validation_module, workspace, os.geteuid()
    )

    expected_env = apply._build_env(build)
    assert checked[-1] == packages / "openrazer-arch-packages.sha256"
    assert len(hashes) == 3
    assert observed["cwd"] == packages
    assert observed["env"] == expected_env
    assert observed["env"]["XDG_RUNTIME_DIR"] == str(build / "runtime")
    assert observed["env"]["XDG_CONFIG_HOME"] == str(build / "config")
    assert observed["env"]["XDG_CACHE_HOME"] == str(build / "cache")
    assert observed["env"]["XDG_DATA_HOME"] == str(build / "data")
    assert not {"DBUS_SESSION_BUS_ADDRESS", "DISPLAY", "PYTHONPATH"} & observed["env"].keys()
