"""Classify exact OpenRazer DKMS rows and installed module files."""

from __future__ import annotations

import re
import stat
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

_MODULE_EXTENSIONS = (".ko", ".ko.xz", ".ko.gz", ".ko.zst")
_KERNEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,127}")
_ARCH = re.compile(r"[A-Za-z0-9_+-]+")
_RUN = Callable[[list[str]], subprocess.CompletedProcess[bytes]]


def _need(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def _entries(current: str, run: _RUN, version: str) -> tuple[str | None, list[str]]:
    result = run(["/usr/bin/dkms", "status"])
    _need(
        result.returncode == 0 and len(result.stdout) <= 256 * 1024,
        "DKMS inventory is unavailable",
    )
    try:
        output = result.stdout.decode("ascii", "strict").splitlines()
    except UnicodeDecodeError:
        raise ValueError("DKMS inventory is not ASCII") from None

    rows: list[str] = []
    for row in output:
        if "openrazer-driver" in row:
            _need(
                row.startswith("openrazer-driver/"),
                "malformed OpenRazer DKMS record",
            )
            rows.append(row)
    prefix = re.escape(f"openrazer-driver/{version}, ")
    record = re.compile(prefix + r"([^,]+), ([^:]+): installed")
    kernels: set[str] = set()
    active: str | None = None
    for row in rows:
        match = record.fullmatch(row)
        _need(match is not None, "malformed or unknown OpenRazer DKMS record")
        assert match is not None
        kernel, arch = match.groups()
        _need(
            _KERNEL.fullmatch(kernel) is not None and _ARCH.fullmatch(arch) is not None,
            "malformed OpenRazer DKMS record",
        )
        _need(kernel not in kernels, "duplicate OpenRazer DKMS record")
        kernels.add(kernel)
        if kernel == current:
            active = row
    return active, rows


def _safe_directory(path: Path, owner: int) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    _need(
        stat.S_ISDIR(info.st_mode)
        and info.st_uid == owner
        and not stat.S_IMODE(info.st_mode) & 0o022,
        "unsafe OpenRazer module directory",
    )
    return True


def _parents(root: Path, parent: Path, owner: int) -> bool:
    relative = parent.relative_to(root)
    current = root
    if not _safe_directory(root, owner):
        raise ValueError("current-kernel module root is missing")
    for part in relative.parts:
        current /= part
        if not _safe_directory(current, owner):
            return False
    return True


def _module_file(path: Path, root: Path, owner: int) -> dict[str, Any] | None:
    _parents(root, path.parent, owner)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    except OSError as error:
        raise ValueError("unable to inspect OpenRazer module file") from error
    _need(
        stat.S_ISREG(info.st_mode)
        and info.st_nlink == 1
        and info.st_uid == owner
        and info.st_size > 0
        and not stat.S_IMODE(info.st_mode) & 0o022,
        "unsafe installed OpenRazer module file",
    )
    return {
        "path": str(path),
        "dev": info.st_dev,
        "ino": info.st_ino,
        "size": info.st_size,
        "mtime_ns": info.st_mtime_ns,
        "ctime_ns": info.st_ctime_ns,
    }


def _module(
    name: str, current: str, run: _RUN, module_root: Path, owner: int
) -> dict[str, Any] | None:
    root_info = module_root.lstat()
    _need(
        stat.S_ISDIR(root_info.st_mode)
        and root_info.st_uid == owner
        and not stat.S_IMODE(root_info.st_mode) & 0o022,
        "unsafe OpenRazer module root",
    )
    root = module_root.resolve(strict=True)
    directory = root / current / "updates/dkms"
    candidates = [directory / f"{name}{extension}" for extension in _MODULE_EXTENSIONS]
    existing = [stamp for path in candidates if (stamp := _module_file(path, root, owner))]
    result = run(["/usr/bin/modinfo", "-k", current, "-n", name])

    if result.returncode:
        error = result.stderr.decode("utf-8", "replace")
        _need(
            not result.stdout
            and re.fullmatch(rf"modinfo: ERROR: Module {re.escape(name)} not found\.?\n?", error)
            is not None,
            f"modinfo could not verify {name}",
        )
        _need(not existing, f"module files exist although modinfo cannot find {name}")
        return None

    try:
        raw = result.stdout.decode("utf-8", "strict")
    except UnicodeDecodeError:
        raise ValueError(f"invalid modinfo path for {name}") from None
    _need(raw.endswith("\n") and raw.count("\n") == 1, f"invalid modinfo path for {name}")
    value = raw[:-1]
    path = Path(value)
    _need(
        path.is_absolute()
        and ".." not in path.parts
        and str(path) == value
        and not any(ord(char) < 32 or ord(char) == 127 for char in value),
        f"unsafe module path: {name}",
    )
    accepted_paths = {str(candidate): candidate for candidate in candidates}
    if module_root == Path("/usr/lib/modules"):
        accepted_paths.update(
            {
                str(Path("/lib/modules") / current / "updates/dkms" / candidate.name): candidate
                for candidate in candidates
            }
        )
    matched = [
        candidate
        for raw_path, candidate in accepted_paths.items()
        if value == raw_path and path.resolve(strict=False) == candidate
    ]
    _need(len(matched) == 1, f"{name} is not under current-kernel updates/dkms")
    selected = _module_file(matched[0], root, owner)
    _need(
        len(existing) <= 1 and (not existing or selected is not None),
        f"conflicting current-kernel module files: {name}",
    )
    return selected


def _snapshot(
    current: str,
    cohort: dict[str, Any],
    *,
    run: _RUN,
    module_root: Path,
    module_owner: int,
    version: str,
    allow_missing: bool,
) -> dict[str, Any]:
    managed = cohort["state"] == "managed"
    active, rows = _entries(current, run, version)
    if not managed:
        _need(not rows, "unowned OpenRazer DKMS state conflicts with absent packages")
    elif active is None and not allow_missing:
        raise ValueError("exact running-kernel OpenRazer DKMS record is not installed")

    modules = {
        name: _module(name, current, run, module_root, module_owner)
        for name in ("razerkbd", "razermouse", "razerkraken", "razeraccessory")
    }
    if not allow_missing:
        _need(
            all(modules.values()) if managed else not any(modules.values()),
            "module files conflict with the installed cohort",
        )
        return {"dkms": active, "inventory": cohort, "kernel": current, "modules": modules}

    _need(managed, "repair probing requires an exact installed OpenRazer cohort")
    if active is None:
        _need(bool(rows), "no exact OpenRazer DKMS record establishes a known missing cohort")
        _need(
            not any(modules.values()),
            "module files exist without the exact running-kernel DKMS record",
        )
        state = "missing"
    else:
        _need(all(modules.values()), "running-kernel DKMS record has incomplete module files")
        state = "ready"
    return {
        "dkms": active,
        "dkms_rows": rows,
        "inventory": cohort,
        "kernel": current,
        "modules": modules,
        "state": state,
    }


def snapshot(
    current: str,
    cohort: dict[str, Any],
    *,
    run: _RUN,
    module_root: Path,
    module_owner: int,
    version: str,
) -> dict[str, Any]:
    return _snapshot(
        current,
        cohort,
        run=run,
        module_root=module_root,
        module_owner=module_owner,
        version=version,
        allow_missing=False,
    )


def probe_snapshot(
    current: str,
    cohort: dict[str, Any],
    *,
    run: _RUN,
    module_root: Path,
    module_owner: int,
    version: str,
) -> dict[str, Any]:
    return _snapshot(
        current,
        cohort,
        run=run,
        module_root=module_root,
        module_owner=module_owner,
        version=version,
        allow_missing=True,
    )


def modules_fresh(before: dict[str, Any], after: dict[str, Any], since: int) -> bool:
    for name in ("razerkbd", "razermouse", "razerkraken", "razeraccessory"):
        old, new = before["modules"][name], after["modules"][name]
        if new is None or new["ctime_ns"] < since:
            return False
        if old is not None and old["ctime_ns"] >= new["ctime_ns"]:
            return False
    return True
