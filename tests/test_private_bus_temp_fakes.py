from pathlib import Path

from private_bus_temp_fakes import private_temp_directory


def test_temp_directory_uses_healthy_preferred_root(tmp_path: Path) -> None:
    with private_temp_directory("naga-preferred-", preferred_root=tmp_path) as directory:
        assert directory.parent == tmp_path


def test_temp_directory_falls_back_when_preferred_root_is_missing(tmp_path: Path) -> None:
    missing_root = tmp_path / "not-created"
    with private_temp_directory("naga-fallback-", preferred_root=missing_root) as directory:
        assert directory.parent == Path("/tmp")
        assert directory.is_dir()
    assert not directory.exists()
