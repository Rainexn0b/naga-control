"""Resolve the latest compatible OpenRazer source without mutating the system."""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import cast

from .pin import read_pin

_REPO = "Rainexn0b/openrazer"
_BRANCH = "naga-v3-pro-compat"
_API_ROOT = f"https://api.github.com/repos/{_REPO}"
_PIN_PATH = Path(__file__).with_name("pin.conf")
_SYSTEM_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
_SHA_PATTERN = r"[0-9a-f]{40}"
_MAX_RESPONSE_BYTES = 65_536
_RUNNER: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run


def _require_sha(value: object, field: str) -> str:
    if not isinstance(value, str) or re.fullmatch(_SHA_PATTERN, value) is None:
        raise ValueError(f"GitHub returned an invalid {field} SHA")
    return value


def _as_mapping(value: object) -> Mapping[str, object] | None:
    if not isinstance(value, dict):
        return None
    untyped_dict = cast(dict[object, object], value)
    if not all(isinstance(key, str) for key in untyped_dict):
        return None
    return cast(Mapping[str, object], value)


def _request_json(url: str) -> object:
    command = [
        "/usr/bin/curl",
        "--disable",
        "--silent",
        "--show-error",
        "--connect-timeout",
        "5",
        "--max-time",
        "10",
        "--max-filesize",
        str(_MAX_RESPONSE_BYTES),
        "--max-redirs",
        "0",
        "--proto",
        "=https",
        "--output",
        "-",
        "--write-out",
        "\n%{http_code}",
        "--header",
        "Accept: application/vnd.github+json",
        "--header",
        "X-GitHub-Api-Version: 2022-11-28",
        "--user-agent",
        "naga-control-local-source/0.6.1",
        "--url",
        url,
    ]
    try:
        result = _RUNNER(
            command,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=12,
            stdin=subprocess.DEVNULL,
            cwd="/",
            env={
                "PATH": _SYSTEM_PATH,
                "HOME": "/nonexistent",
                "LC_ALL": "C",
                "LANG": "C",
            },
        )
    except (OSError, subprocess.SubprocessError):
        raise ValueError("GitHub API request failed") from None

    if result.returncode != 0:
        raise ValueError("GitHub API request failed")
    try:
        body, status = result.stdout.rsplit("\n", 1)
        size = len(body.encode("utf-8"))
    except (UnicodeError, ValueError):
        raise ValueError("GitHub API returned an invalid response") from None
    if status != "200" or size > _MAX_RESPONSE_BYTES:
        raise ValueError("GitHub API returned an invalid response")
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        raise ValueError("GitHub API returned invalid JSON") from None


def _compare(base: str, target: str) -> None:
    payload = _as_mapping(_request_json(f"{_API_ROOT}/compare/{base}...{target}?per_page=1&page=2"))
    if payload is None or payload.get("status") != "ahead":
        raise ValueError("OpenRazer target is not a clean descendant of its baseline")

    base_commit = _as_mapping(payload.get("base_commit"))
    merge_base = _as_mapping(payload.get("merge_base_commit"))
    if (
        base_commit is None
        or base_commit.get("sha") != base
        or merge_base is None
        or merge_base.get("sha") != base
    ):
        raise ValueError("GitHub compare response does not match the requested base")

    ahead_by = payload.get("ahead_by")
    behind_by = payload.get("behind_by")
    if type(ahead_by) is not int or ahead_by <= 0:
        raise ValueError("GitHub compare response has an invalid ahead count")
    if type(behind_by) is not int or behind_by != 0:
        raise ValueError("GitHub compare response has an invalid behind count")


def resolve_compat_target(installed_commit: str | None = None) -> str:
    """Return a verified descendant of the pinned Naga-compatible source."""
    if installed_commit is not None:
        _require_sha(installed_commit, "installed source")

    pin = read_pin(_PIN_PATH)
    if pin["OPENRAZER_FORK_REPO"] != _REPO or pin["OPENRAZER_BRANCH"] != _BRANCH:
        raise ValueError("Canonical OpenRazer repository or branch changed")
    baseline = _require_sha(pin["OPENRAZER_COMMIT"], "pinned baseline")

    payload = _as_mapping(_request_json(f"{_API_ROOT}/git/ref/heads/{_BRANCH}"))
    if payload is None or payload.get("ref") != f"refs/heads/{_BRANCH}":
        raise ValueError("GitHub returned an unexpected OpenRazer branch ref")
    branch_object = _as_mapping(payload.get("object"))
    if branch_object is None or branch_object.get("type") != "commit":
        raise ValueError("OpenRazer branch ref does not identify a commit")
    target = _require_sha(branch_object.get("sha"), "branch target")

    if target != baseline:
        _compare(baseline, target)
    if installed_commit is not None and installed_commit not in (baseline, target):
        _compare(installed_commit, target)
    return target
