"""Malformed inventory cases cannot collide through randomized/truncated hashes."""

from pathlib import Path

import pytest

from tests import test_installer_inventory_safety as cases


def test_malformed_rows_have_distinct_cases_even_when_hashes_collide(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def colliding_hash(_value: object) -> int:
        return 0

    monkeypatch.setattr(cases, "hash", colliding_hash, raising=False)
    cases.test_dpkg_malformed_rows_unknown(tmp_path)
    assert {child.name for child in tmp_path.iterdir()} == {f"case-{index}" for index in range(4)}
