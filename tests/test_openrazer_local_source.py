from __future__ import annotations

import json
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from buildpython.openrazer_packages import local_source
from buildpython.openrazer_packages.pin import read_pin

BASELINE = "6af8abdce9fae433e53ac187615263b43a54e525"
ONE_COMMIT_BASE = "26b0eeb5ed70d638fa3528851adcd5e58369a7f5"
LEGACY = "571c9ae3544e411dcdc9bab6a2780b1c66e4f5b3"
NEWER = "a" * 40
BRANCH_URL = "https://api.github.com/repos/Rainexn0b/openrazer/git/ref/heads/naga-v3-pro-compat"


@dataclass
class Reply:
    payload: object
    status: int = 200
    returncode: int = 0


class FakeCurl:
    def __init__(self, replies: Sequence[Reply]) -> None:
        self.replies = list(replies)
        self.calls: list[tuple[list[str], dict[str, object]]] = []

    def __call__(self, command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        self.calls.append((command, kwargs))
        if not self.replies:
            raise AssertionError("Unexpected additional curl request")
        reply = self.replies.pop(0)
        body = reply.payload if isinstance(reply.payload, str) else json.dumps(reply.payload)
        return subprocess.CompletedProcess(
            command,
            reply.returncode,
            f"{body}\n{reply.status:03d}",
            "private fake stderr",
        )


def branch_ref(sha: str) -> dict[str, object]:
    return {
        "ref": "refs/heads/naga-v3-pro-compat",
        "object": {"type": "commit", "sha": sha},
    }


def compare(
    base: str,
    *,
    status: str = "ahead",
    merge_base: str | None = None,
    ahead_by: object = 1,
    behind_by: object = 0,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "status": status,
        "base_commit": {"sha": base},
        "merge_base_commit": {"sha": merge_base if merge_base is not None else base},
    }
    if ahead_by is not ...:
        payload["ahead_by"] = ahead_by
    if behind_by is not ...:
        payload["behind_by"] = behind_by
    return payload


def fake_curl(monkeypatch: pytest.MonkeyPatch, *replies: Reply) -> FakeCurl:
    runner = FakeCurl(replies)
    monkeypatch.setattr(local_source, "_RUNNER", runner)
    return runner


def request_urls(runner: FakeCurl) -> list[str]:
    return [command[command.index("--url") + 1] for command, _ in runner.calls]


def compare_url(base: str, target: str) -> str:
    return (
        f"https://api.github.com/repos/Rainexn0b/openrazer/compare/"
        f"{base}...{target}?per_page=1&page=2"
    )


def test_absent_stamp_at_ci_baseline_only_reads_branch(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = fake_curl(monkeypatch, Reply(branch_ref(BASELINE)))

    assert local_source.resolve_compat_target() == BASELINE
    assert request_urls(runner) == [BRANCH_URL]
    assert runner.replies == []


def test_installed_baseline_skips_all_compare_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = fake_curl(monkeypatch, Reply(branch_ref(BASELINE)))

    assert local_source.resolve_compat_target(BASELINE) == BASELINE
    assert request_urls(runner) == [BRANCH_URL]


def test_already_current_newer_target_checks_ci_baseline_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = fake_curl(
        monkeypatch,
        Reply(branch_ref(NEWER)),
        Reply(compare(BASELINE)),
    )

    assert local_source.resolve_compat_target(NEWER) == NEWER
    assert request_urls(runner) == [
        BRANCH_URL,
        compare_url(BASELINE, NEWER),
    ]


def test_known_legacy_stamp_must_be_ancestor_of_baseline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = fake_curl(
        monkeypatch,
        Reply(branch_ref(BASELINE)),
        Reply(compare(LEGACY, ahead_by=28)),
    )

    assert local_source.resolve_compat_target(LEGACY) == BASELINE
    assert request_urls(runner) == [
        BRANCH_URL,
        compare_url(LEGACY, BASELINE),
    ]


def test_page_two_accepts_one_commit_comparison_with_empty_commits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pin = read_pin(Path(local_source.__file__).with_name("pin.conf"))
    pin["OPENRAZER_COMMIT"] = ONE_COMMIT_BASE

    def altered_pin(_path: Path) -> dict[str, str]:
        return pin

    monkeypatch.setattr(local_source, "read_pin", altered_pin)
    one_commit = compare(ONE_COMMIT_BASE)
    one_commit["ahead_by"] = 1
    one_commit["commits"] = []
    runner = fake_curl(
        monkeypatch,
        Reply(branch_ref(LEGACY)),
        Reply(one_commit),
    )

    assert local_source.resolve_compat_target(ONE_COMMIT_BASE) == LEGACY
    assert request_urls(runner) == [BRANCH_URL, compare_url(ONE_COMMIT_BASE, LEGACY)]


def test_newer_target_checks_baseline_and_distinct_installed_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = fake_curl(
        monkeypatch,
        Reply(branch_ref(NEWER)),
        Reply(compare(BASELINE)),
        Reply(compare(LEGACY, ahead_by=29)),
    )

    assert local_source.resolve_compat_target(LEGACY) == NEWER
    assert request_urls(runner) == [
        BRANCH_URL,
        compare_url(BASELINE, NEWER),
        compare_url(LEGACY, NEWER),
    ]
    assert request_urls(runner).count(BRANCH_URL) == 1


@pytest.mark.parametrize("installed", ["", "a" * 39, "A" * 40, "g" * 40])
def test_invalid_installed_stamp_fails_before_any_query(
    monkeypatch: pytest.MonkeyPatch, installed: str
) -> None:
    runner = fake_curl(monkeypatch)

    with pytest.raises(ValueError, match="installed source"):
        local_source.resolve_compat_target(installed)

    assert runner.calls == []


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        (
            {"ref": "refs/heads/other", "object": {"type": "commit", "sha": NEWER}},
            "unexpected",
        ),
        (
            {"ref": "refs/heads/naga-v3-pro-compat", "object": {"type": "tag", "sha": NEWER}},
            "commit",
        ),
        (
            {
                "ref": "refs/heads/naga-v3-pro-compat",
                "object": {"type": "commit", "sha": "A" * 40},
            },
            "invalid branch target SHA",
        ),
    ],
)
def test_bad_branch_payload_fails_before_comparison(
    monkeypatch: pytest.MonkeyPatch, payload: object, message: str
) -> None:
    runner = fake_curl(monkeypatch, Reply(payload))

    with pytest.raises(ValueError, match=message):
        local_source.resolve_compat_target(LEGACY)

    assert request_urls(runner) == [BRANCH_URL]


@pytest.mark.parametrize(
    "payload",
    [
        compare(BASELINE, status="behind"),
        compare(BASELINE, status="diverged"),
        compare(BASELINE, merge_base=LEGACY),
        compare(BASELINE, ahead_by=True),
        compare(BASELINE, ahead_by=0),
        compare(BASELINE, behind_by=1),
        compare(BASELINE, behind_by=False),
        compare(BASELINE, ahead_by=..., behind_by=...),
    ],
)
def test_baseline_comparison_rejects_downgrade_divergence_or_bad_shape(
    monkeypatch: pytest.MonkeyPatch, payload: object
) -> None:
    runner = fake_curl(
        monkeypatch,
        Reply(branch_ref(NEWER)),
        Reply(payload),
    )

    with pytest.raises(ValueError):
        local_source.resolve_compat_target()

    assert request_urls(runner) == [
        BRANCH_URL,
        compare_url(BASELINE, NEWER),
    ]


@pytest.mark.parametrize(
    "payload",
    [
        {"status": "ahead"},
        {
            **compare(BASELINE),
            "base_commit": {"sha": LEGACY},
        },
    ],
)
def test_missing_or_mismatched_compare_payload_fails_closed(
    monkeypatch: pytest.MonkeyPatch, payload: object
) -> None:
    runner = fake_curl(
        monkeypatch,
        Reply(branch_ref(NEWER)),
        Reply(payload),
    )

    with pytest.raises(ValueError):
        local_source.resolve_compat_target()

    assert request_urls(runner) == [
        BRANCH_URL,
        compare_url(BASELINE, NEWER),
    ]


def test_installed_source_comparison_rejects_non_descendant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = fake_curl(
        monkeypatch,
        Reply(branch_ref(BASELINE)),
        Reply(compare(LEGACY, status="diverged")),
    )

    with pytest.raises(ValueError, match="descendant"):
        local_source.resolve_compat_target(LEGACY)

    assert request_urls(runner) == [
        BRANCH_URL,
        compare_url(LEGACY, BASELINE),
    ]


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        (Reply(branch_ref(BASELINE), status=302), "invalid response"),
        (Reply(branch_ref(BASELINE), status=401), "invalid response"),
        (Reply(branch_ref(BASELINE), returncode=28), "request failed"),
        (Reply("{not json"), "invalid JSON"),
        (Reply("x" * 65_537), "invalid response"),
    ],
)
def test_api_status_network_and_json_errors_fail_closed(
    monkeypatch: pytest.MonkeyPatch, reply: Reply, message: str
) -> None:
    runner = fake_curl(monkeypatch, reply)

    with pytest.raises(ValueError, match=message):
        local_source.resolve_compat_target()

    assert request_urls(runner) == [BRANCH_URL]


@pytest.mark.parametrize(
    "field,value",
    [
        ("OPENRAZER_FORK_REPO", "other/repo"),
        ("OPENRAZER_BRANCH", "other-branch"),
    ],
)
def test_canonical_repo_and_branch_are_locked(
    monkeypatch: pytest.MonkeyPatch, field: str, value: str
) -> None:
    pin = read_pin(Path(local_source.__file__).with_name("pin.conf"))
    pin[field] = value
    runner = fake_curl(monkeypatch)

    def altered_pin(_path: Path) -> dict[str, str]:
        return pin

    monkeypatch.setattr(local_source, "read_pin", altered_pin)
    with pytest.raises(ValueError, match="changed"):
        local_source.resolve_compat_target()

    assert runner.calls == []


def test_curl_invocation_is_bounded_and_sanitized(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = fake_curl(monkeypatch, Reply(branch_ref(BASELINE)))

    local_source.resolve_compat_target()

    command, options = runner.calls[0]
    assert command[0] == "/usr/bin/curl"
    assert command[1] == "--disable"
    assert command[command.index("--connect-timeout") + 1] == "5"
    assert command[command.index("--max-time") + 1] == "10"
    assert command[command.index("--max-filesize") + 1] == "65536"
    assert command[command.index("--max-redirs") + 1] == "0"
    assert "--location" not in command and "-L" not in command
    assert not any("Authorization" in item or "token" in item.lower() for item in command)
    assert options == {
        "check": False,
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": 12,
        "stdin": subprocess.DEVNULL,
        "cwd": "/",
        "env": {
            "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
            "HOME": "/nonexistent",
            "LC_ALL": "C",
            "LANG": "C",
        },
    }


def test_curl_timeout_fails_closed_without_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def timeout(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        raise subprocess.TimeoutExpired(command, 12)

    monkeypatch.setattr(local_source, "_RUNNER", timeout)
    with pytest.raises(ValueError, match="request failed"):
        local_source.resolve_compat_target()

    assert len(calls) == 1
    assert calls[0][0] == "/usr/bin/curl"
