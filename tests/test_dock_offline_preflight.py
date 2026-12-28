"""Synthetic Linux trees only. Never inventory the test host."""

import os
import sys
from pathlib import Path
from unittest.mock import call, patch

import pytest

from scripts import dock_offline_preflight as preflight

RELEASE = "6.18.69-1-PRIVATE"
BUILD = f"lib/modules/{RELEASE}/build"
CONFIG = """CONFIG_CC_IS_CLANG=y
# CONFIG_CC_IS_GCC is not set
CONFIG_MODULES=y
CONFIG_MODULE_SIG=y
# CONFIG_MODULE_SIG_FORCE is not set
CONFIG_CC_VERSION_TEXT="PRIVATE"
"""


def put(file: Path, value: str | bytes) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(value.encode() if isinstance(value, str) else value)


@pytest.fixture
def laptop(tmp_path: Path) -> Path:
    put(tmp_path / "proc/sys/kernel/osrelease", RELEASE + "\n")
    put(tmp_path / "proc/sys/kernel/modules_disabled", "0\n")
    put(tmp_path / "sys/module/module/parameters/sig_enforce", "Y\n")
    put(tmp_path / "sys/kernel/security/lockdown", "none [integrity] confidentiality\n")
    tree = tmp_path / "usr/src" / RELEASE
    put(tree / "Makefile", "PRIVATE")
    put(tree / ".config", CONFIG)
    put(tree / "include/config/kernel.release", RELEASE + "\n")
    put(tree / "include/generated/utsrelease.h", f'#define UTS_RELEASE "{RELEASE}"\n')
    (tmp_path / BUILD).parent.mkdir(parents=True)
    (tmp_path / BUILD).symlink_to(tree)
    return tmp_path


def report(root: Path) -> str:
    result = preflight.software_report(root)
    assert "PRIVATE" not in result and "/" not in result and "\x1b" not in result
    assert "ready" not in result.lower()
    assert result.endswith("Module acceptance, staging, hardware and recovery remain unverified.")
    return result


def test_matching_clang_and_separate_signing_indicators(laptop: Path) -> None:
    text = report(laptop)
    assert "Running kernel (numeric version only): 6.18.69\n" in text
    assert "Build directory: found" in text
    assert "Build Makefile: readable" in text
    assert "Build config: readable" in text
    assert "kernel.release vs running: match" in text
    assert "UTS_RELEASE vs running: match" in text
    assert "Compiler for matching headers: Clang (LLVM=1)" in text
    assert "CONFIG_MODULES: yes" in text
    assert "CONFIG_MODULE_SIG: yes" in text
    assert "CONFIG_MODULE_SIG_FORCE: no" in text
    assert "Runtime modules_disabled: no" in text
    assert "Runtime sig_enforce: yes" in text
    assert "Runtime lockdown: integrity" in text


def test_report_opens_only_expected_metadata_read_only(laptop: Path) -> None:
    files = (
        "proc/sys/kernel/osrelease",
        "proc/sys/kernel/modules_disabled",
        "sys/module/module/parameters/sig_enforce",
        "sys/kernel/security/lockdown",
        f"{BUILD}/Makefile",
        f"{BUILD}/.config",
        f"{BUILD}/include/config/kernel.release",
        f"{BUILD}/include/generated/utsrelease.h",
    )
    expected = [call((laptop / name).resolve(), "rb") for name in files]
    with patch.object(Path, "open", autospec=True, side_effect=Path.open) as opened:
        report(laptop)
    assert opened.call_count == len(expected)
    opened.assert_has_calls(expected, any_order=True)


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        ("CONFIG_CC_IS_GCC=y", "GCC"),
        ("CONFIG_CC_IS_GCC=y\nCONFIG_CC_IS_CLANG=n", "GCC"),
        ("CONFIG_CC_IS_CLANG=y", "Clang (LLVM=1)"),
        ("CONFIG_CC_IS_GCC=y\nCONFIG_CC_IS_CLANG=y", "unknown"),
        ("CONFIG_CC_IS_GCC=y\nCONFIG_CC_IS_GCC=y", "unknown"),
        ("CONFIG_CC_IS_GCC=y\nCONFIG_CC_IS_CLANG=PRIVATE", "unknown"),
        ("CONFIG_CC_IS_GCC=y\n CONFIG_CC_IS_CLANG=y", "unknown"),
        ("# CONFIG_CC_IS_CLANG is not set", "unknown"),
        ("CONFIG_CC_VERSION_TEXT=gcc", "unknown"),
        (b"CONFIG_CC_IS_GCC=y\n\xff", "unknown"),
        (b"CONFIG_CC_IS_GCC=y\n\0", "unknown"),
        ("", "unknown"),
    ],
)
def test_compiler_requires_unambiguous_config(
    laptop: Path, config: str | bytes, expected: str
) -> None:
    put(laptop / BUILD / ".config", config)
    assert f"Compiler for matching headers: {expected}" in report(laptop)


@pytest.mark.parametrize(
    ("file", "value", "observation"),
    [
        (
            "include/config/kernel.release",
            "6.18.69-2-PRIVATE",
            "kernel.release vs running: mismatch",
        ),
        (
            "include/config/kernel.release",
            RELEASE + "\nPRIVATE",
            "kernel.release vs running: unknown",
        ),
        ("include/config/kernel.release", None, "kernel.release vs running: unknown"),
        (
            "include/generated/utsrelease.h",
            '#define UTS_RELEASE "6.18.69"',
            "UTS_RELEASE vs running: mismatch",
        ),
        ("include/generated/utsrelease.h", "PRIVATE", "UTS_RELEASE vs running: unknown"),
        ("include/generated/utsrelease.h", None, "UTS_RELEASE vs running: unknown"),
        ("Makefile", None, "Build Makefile: unknown"),
        (".config", None, "Build config: unknown"),
    ],
)
def test_incomplete_or_mismatched_tree_withholds_selection(
    laptop: Path, file: str, value: str | None, observation: str
) -> None:
    path = laptop / BUILD / file
    if value is None:
        path.unlink()
    else:
        put(path, value)
    text = report(laptop)
    assert observation in text
    assert "Compiler for matching headers: unknown" in text


@pytest.mark.parametrize(
    "release",
    [
        "",
        "../PRIVATE",
        "6.18/PRIVATE",
        "6.18..PRIVATE",
        "6.18\nPRIVATE",
        "6.18\x1b",
        "6." + "1" * 256,
    ],
)
def test_invalid_release_never_used_as_a_directory(
    laptop: Path, release: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(root: Path, release: str) -> None:
        pytest.fail("invalid release reached build lookup")

    monkeypatch.setattr(preflight, "_build", forbidden)
    put(laptop / "proc/sys/kernel/osrelease", release)
    assert "Running kernel (numeric version only): unknown" in report(laptop)


def test_empty_tree_does_not_fall_back_to_the_host(tmp_path: Path) -> None:
    text = report(tmp_path)
    for label in (
        "Build directory",
        "CONFIG_MODULE_SIG_FORCE",
        "modules_disabled",
        "sig_enforce",
        "lockdown",
    ):
        assert f"{label}: unknown" in text
    assert "make: missing" in text and "gcc: missing" in text


def test_build_and_metadata_links_cannot_redirect_to_unrelated_files(laptop: Path) -> None:
    config = laptop / BUILD / ".config"
    config.unlink()
    foreign = laptop / "PRIVATE"
    put(foreign / ".config", CONFIG)
    config.symlink_to(foreign / ".config")
    assert "Build config: unknown" in report(laptop)
    build = laptop / BUILD
    build.unlink()
    build.symlink_to(foreign)
    assert "Build directory: unknown" in report(laptop)


def test_unreadable_and_oversize_metadata_are_unknown(
    laptop: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    put(laptop / "proc/sys/kernel/modules_disabled", b"1" + b" " * 256)
    put(laptop / "sys/kernel/security/lockdown", "none [integrity] [confidentiality]")
    original = Path.lstat
    sig = laptop / "sys/module/module/parameters/sig_enforce"

    def denied(path: Path) -> os.stat_result:
        if path == sig:
            raise PermissionError("PRIVATE")
        return original(path)

    monkeypatch.setattr(Path, "lstat", denied)
    text = report(laptop)
    for key in ("modules_disabled", "sig_enforce", "lockdown"):
        assert f"Runtime {key}: unknown" in text


@pytest.mark.parametrize(
    ("disabled", "signature", "lockdown", "expected"),
    [
        ("1", "N", "[none] integrity confidentiality", ("yes", "no", "none")),
        ("0", "1", "none integrity [confidentiality]", ("no", "yes", "confidentiality")),
        ("2", "0", "none", ("unknown", "no", "unknown")),
        ("PRIVATE", "N\nPRIVATE", "PRIVATE", ("unknown", "unknown", "unknown")),
    ],
)
def test_only_recognized_runtime_values_are_reported(
    laptop: Path, disabled: str, signature: str, lockdown: str, expected: tuple[str, str, str]
) -> None:
    put(laptop / "proc/sys/kernel/modules_disabled", disabled)
    put(laptop / "sys/module/module/parameters/sig_enforce", signature)
    put(laptop / "sys/kernel/security/lockdown", lockdown)
    text = report(laptop)
    for key, value in zip(("modules_disabled", "sig_enforce", "lockdown"), expected, strict=True):
        assert f"Runtime {key}: {value}" in text


def test_fixed_tool_locations_only_and_no_execution(
    laptop: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def executable(path: Path, mode: int) -> bool:
        assert mode == os.X_OK and path.is_relative_to(laptop)
        return bool(path.stat().st_mode & 0o111)

    monkeypatch.setattr(os, "access", executable)
    monkeypatch.setenv("PATH", str(laptop / "PRIVATE"))
    for name in ("usr/bin/make", "bin/clang", "PRIVATE/gcc"):
        tool = laptop / name
        put(tool, "PRIVATE invalid executable")
        tool.chmod(0o755)
    put(laptop / "usr/bin/ld.lld", "PRIVATE")
    (laptop / "usr/bin/llvm-ar").mkdir()
    text = report(laptop)
    assert "make: found" in text and "clang: found" in text
    assert "gcc: missing" in text
    assert "ld.lld: not executable" in text
    assert "llvm-ar: not executable" in text
    for name in ("llvm-nm", "llvm-objcopy", "llvm-objdump", "llvm-readelf", "llvm-strip"):
        assert f"{name}: missing" in text


@pytest.fixture
def ordinary_user(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sys, "argv", ["PRIVATE"])
    monkeypatch.setattr(os, "getresuid", lambda: (1000, 1000, 1000))
    monkeypatch.setattr(os, "getresgid", lambda: (100, 100, 100))
    for key in ("SUDO_UID", "SUDO_USER", "DOAS_USER", "PKEXEC_UID"):
        monkeypatch.delenv(key, raising=False)


@pytest.mark.parametrize(
    "reason", ["args", "platform", "root", "saved", "setuid", "setgid", "SUDO_UID", "PKEXEC_UID"]
)
def test_refusals_do_not_collect_or_echo(
    ordinary_user: None,
    reason: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def forbidden(root: Path) -> str:
        pytest.fail("refused invocation must not read metadata")

    monkeypatch.setattr(preflight, "software_report", forbidden)
    if reason == "args":
        monkeypatch.setattr(sys, "argv", ["PRIVATE", "--root=/PRIVATE"])
    elif reason == "platform":
        monkeypatch.setattr(sys, "platform", "PRIVATE")
    elif reason == "root":
        monkeypatch.setattr(os, "getresuid", lambda: (0, 0, 0))
    elif reason == "saved":
        monkeypatch.setattr(os, "getresuid", lambda: (1000, 1000, 0))
    elif reason == "setuid":
        monkeypatch.setattr(os, "getresuid", lambda: (1000, 1001, 1001))
    elif reason == "setgid":
        monkeypatch.setattr(os, "getresgid", lambda: (100, 101, 101))
    else:
        monkeypatch.setenv(reason, "PRIVATE")
    assert preflight.main() == 2
    out, err = capsys.readouterr()
    assert not out and err and "PRIVATE" not in err


def test_success_only_means_a_report_was_printed(
    ordinary_user: None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    unknown = report(tmp_path)

    def synthetic(root: Path) -> str:
        assert root == Path("/")
        return unknown

    monkeypatch.setattr(preflight, "software_report", synthetic)
    assert preflight.main() == 0
    assert capsys.readouterr() == (unknown + "\n", "")
