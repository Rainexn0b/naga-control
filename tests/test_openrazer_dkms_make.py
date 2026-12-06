from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
HELPER = ROOT / "buildpython/openrazer_packages/dkms-make"
LLVM_TOOLS = (
    "clang",
    "ld.lld",
    "llvm-ar",
    "llvm-nm",
    "llvm-objcopy",
    "llvm-objdump",
    "llvm-readelf",
    "llvm-strip",
)


def _fixture(
    tmp_path: Path, config: str, *, missing_tool: str | None = None
) -> tuple[Path, dict[str, str], Path, Path]:
    modules = tmp_path / "modules"
    headers = modules / "fixture/build"
    headers.mkdir(parents=True)
    (headers / ".config").write_text(config)

    script = tmp_path / "dkms-make"
    script.write_text(HELPER.read_text().replace("/lib/modules", str(modules)))
    script.chmod(0o755)

    tools = tmp_path / "tools"
    tools.mkdir()
    for tool in ("make", *LLVM_TOOLS):
        if tool == missing_tool:
            continue
        path = tools / tool
        if tool == "make":
            path.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$MAKE_ARGS_FILE"\n')
        else:
            path.write_text("#!/bin/sh\nexit 0\n")
        path.chmod(0o755)

    grep = tools / "grep"
    grep.write_text(
        "#!/bin/sh\n"
        '[ "$#" -eq 3 ] && [ "$1" = "-q" ] && '
        '[ "$2" = "^CONFIG_CC_IS_CLANG=y" ] || exit 2\n'
        "while IFS= read -r line; do\n"
        '  [ "$line" = "CONFIG_CC_IS_CLANG=y" ] && exit 0\n'
        'done < "$3"\n'
        "exit 1\n"
    )
    grep.chmod(0o755)
    make_args = tmp_path / "make-args"
    environment = {"PATH": str(tools), "MAKE_ARGS_FILE": str(make_args)}
    return script, environment, make_args, headers


def _invoke(
    script: Path, environment: dict[str, str], arguments: tuple[str, ...]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["/bin/sh", str(script), *arguments],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    ("config", "arguments", "uses_llvm"),
    [
        ("CONFIG_CC_IS_CLANG=y\n", ("fixture", "LLVM=1"), True),
        ("CONFIG_CC_IS_CLANG=y\n", ("fixture",), True),
        ("CONFIG_CC_IS_GCC=y\n", ("fixture", "LLVM=1"), True),
        ("CONFIG_CC_IS_GCC=y\n", ("fixture",), False),
    ],
)
def test_dkms_marker_and_header_select_only_sanctioned_make_args(
    tmp_path: Path, config: str, arguments: tuple[str, ...], uses_llvm: bool
) -> None:
    script, environment, make_args, headers = _fixture(tmp_path, config)
    result = _invoke(script, environment, arguments)

    assert result.returncode == 0, result.stderr
    expected = [f"KERNELDIR={headers}"]
    if uses_llvm:
        expected.append("LLVM=1")
    expected.append("driver")
    actual = make_args.read_text().splitlines()
    assert actual == expected
    assert actual.count("LLVM=1") == int(uses_llvm)


@pytest.mark.parametrize(
    "arguments",
    [
        (),
        ("",),
        ("fixture", "CC=clang"),
        ("fixture", "LLVM=0"),
        ("fixture", "--verbose"),
        ("fixture", "LLVM=1", "LLVM=1"),
        ("fixture", "LLVM=1", "CC=clang"),
        ("../fixture",),
    ],
)
def test_dkms_rejects_invalid_arguments_before_make(
    tmp_path: Path, arguments: tuple[str, ...]
) -> None:
    script, environment, make_args, _headers = _fixture(tmp_path, "CONFIG_CC_IS_CLANG=y\n")
    result = _invoke(script, environment, arguments)

    assert result.returncode == 1
    assert "Usage: dkms-make KERNEL_VERSION [LLVM=1]" in result.stderr
    assert not make_args.exists()


def test_explicit_dkms_llvm_marker_still_requires_the_toolchain(tmp_path: Path) -> None:
    script, environment, make_args, _headers = _fixture(
        tmp_path, "CONFIG_CC_IS_GCC=y\n", missing_tool="llvm-ar"
    )
    result = _invoke(script, environment, ("fixture", "LLVM=1"))

    assert result.returncode == 1
    assert "Clang kernel requires llvm-ar (install clang, llvm and lld)." in result.stderr
    assert not make_args.exists()
