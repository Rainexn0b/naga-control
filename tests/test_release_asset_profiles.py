from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

import pytest
from packaging.version import Version

from buildpython.openrazer_packages.pin import package_version, read_pin
from scripts import prepare_release as preparation
from scripts import publish_release_assets as publisher
from scripts import release_asset_profiles as profiles
from scripts import validate_release_assets as validation
from tests.release_assets_fakes import ROOT, write_project
from tests.release_publication_fakes import FakeGh


def write_appimage_assets(directory: Path) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    image = directory / validation.APPIMAGE
    image.write_bytes(b"fake AppImage")
    sidecar = directory / (validation.APPIMAGE + ".sha256")
    digest = hashlib.sha256(image.read_bytes()).hexdigest()
    sidecar.write_text(f"{digest}  {image.name}\n", encoding="ascii")
    return image, sidecar


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0.6", profiles.SIX_ASSET_PROFILE),
        ("0.6.0", profiles.SIX_ASSET_PROFILE),
        ("0.6.1", profiles.APPIMAGE_ONLY_PROFILE),
        ("0.6.9", profiles.APPIMAGE_ONLY_PROFILE),
        ("0.6.1.dev1", profiles.APPIMAGE_ONLY_PROFILE),
        ("0.7.0", profiles.SIX_ASSET_PROFILE),
        ("1.6.1", profiles.SIX_ASSET_PROFILE),
        ("1!0.6.1", profiles.SIX_ASSET_PROFILE),
        ("1.2.3", profiles.SIX_ASSET_PROFILE),
    ],
)
def test_asset_profile_is_limited_to_patch_one_and_later_in_epoch_zero_06(
    value: str, expected: str
) -> None:
    version = Version(value)
    assert profiles.release_asset_profile(version.epoch, version.release) == expected


@pytest.mark.parametrize(
    ("version", "attachment"),
    [
        ("0.6.0", "attached to this release"),
        ("0.6.1", "are not attached to this app-only release"),
    ],
)
def test_prepared_prerequisite_matches_asset_profile(
    tmp_path: Path, version: str, attachment: str
) -> None:
    write_project(tmp_path, version)
    _, notes = preparation.prepare_release(f"v{version}", tmp_path)
    assert attachment in notes
    if version == "0.6.1":
        assert "CI exercised the exact OpenRazer package-build baseline" in notes
        assert "not an exact SHA requirement for every app-only install" in notes
        assert "resolves and verifies the current `naga-v3-pro-compat` commit" in notes


@pytest.mark.parametrize(
    ("tag", "project_version"),
    [
        ("v0.6.1rc1", "0.6.1rc1"),
        ("v0.6.1-rc.1", "0.6.1rc1"),
        ("v0.6.1.dev1", "0.6.1.dev1"),
        ("v0.6.01", "0.6.1"),
        ("v0.6.1+local", "0.6.1+local"),
        ("v0.6.1", "0.6.1+local"),
    ],
)
def test_appimage_only_release_rejects_suffixed_or_noncanonical_versions(
    tmp_path: Path, tag: str, project_version: str
) -> None:
    write_project(tmp_path, project_version)

    with pytest.raises(ValueError, match=r"canonical|unsuffixed"):
        preparation.prepare_release(tag, tmp_path)


def test_legacy_six_asset_prerequisite_markers_do_not_need_attachment_sentence(
    tmp_path: Path,
) -> None:
    write_project(tmp_path, "0.6.0")
    pin = read_pin(tmp_path / "buildpython/openrazer_packages/pin.conf")
    body = (
        f"CI pin `{pin['OPENRAZER_COMMIT']}` from `{pin['OPENRAZER_FORK_REPO']}`, "
        f"branch `{pin['OPENRAZER_BRANCH']}`, package `{package_version(pin)}`; "
        "explicitly opt-in.\n"
        "Only `1532:00E7` and `1532:00E8`, one transport at a time. "
        "Do not run the GUI or service as root."
    )
    (tmp_path / "changelog.md").write_text(f"## [0.6.0] - 2026-10-07\n\n{body}\n", encoding="utf-8")

    _, notes = preparation.prepare_release("v0.6.0", tmp_path)

    assert notes == body + "\n"


def test_asset_validator_help_and_import_boundary_work_without_site_packages() -> None:
    script = ROOT / "scripts/validate_release_assets.py"
    help_result = subprocess.run(
        [sys.executable, "-S", str(script), "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert help_result.returncode == 0, help_result.stderr
    assert "--packages-only" in help_result.stdout

    code = (
        "import sys; "
        f"sys.path.insert(0, {str(ROOT)!r}); "
        "import scripts.validate_release_assets; "
        "assert 'scripts.prepare_release' not in sys.modules; "
        "assert 'packaging' not in sys.modules"
    )
    boundary_result = subprocess.run(
        [sys.executable, "-S", "-c", code],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert boundary_result.returncode == 0, boundary_result.stderr

    packages_code = (
        "import sys; "
        f"sys.path.insert(0, {str(ROOT)!r}); "
        "import scripts.validate_release_assets as validator; "
        "assert 'packaging' not in sys.modules; "
        "validator.validate_packages = lambda directory, pin, **kwargs: (); "
        f"raise SystemExit(validator.main([{str(ROOT / 'buildpython/openrazer_packages')!r}, "
        "'--packages-only']))"
    )
    packages_result = subprocess.run(
        [sys.executable, "-S", "-c", packages_code],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert packages_result.returncode == 0, packages_result.stderr
    assert "Validated assets:" in packages_result.stdout


def test_metadata_profile_is_opt_in_and_does_not_change_legacy_output(tmp_path: Path) -> None:
    write_project(tmp_path, "0.6.1")
    notes = tmp_path / "notes.md"
    output = tmp_path / "github-output"
    args = [
        "v0.6.1",
        "--project-root",
        str(tmp_path),
        "--notes-output",
        str(notes),
        "--github-output",
        str(output),
    ]

    assert preparation.main(args) == 0
    assert output.read_text() == "version=0.6.1\nprerelease=true\nlatest=false\n"
    output.write_text("", encoding="utf-8")
    assert preparation.main([*args, "--asset-profile-output"]) == 0
    assert output.read_text().endswith("asset_profile=appimage-only\n")


@pytest.mark.parametrize(
    "corruption",
    ["missing-image", "missing-checksum", "extra", "wrong-checksum", "symlink"],
)
def test_appimage_only_validator_requires_exact_guarded_asset_set(
    tmp_path: Path, corruption: str
) -> None:
    assets = tmp_path / "assets"
    image, sidecar = write_appimage_assets(assets)
    if corruption == "missing-image":
        image.unlink()
    elif corruption == "missing-checksum":
        sidecar.unlink()
    elif corruption == "extra":
        (assets / "extra.pkg.tar.zst").write_bytes(b"not expected")
    elif corruption == "wrong-checksum":
        sidecar.write_text(f"{'0' * 64}  {image.name}\n", encoding="ascii")
    else:
        target = assets / "real-image"
        image.rename(target)
        image.symlink_to(target)
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        sidecar.write_text(f"{digest}  {image.name}\n", encoding="ascii")

    with pytest.raises((OSError, ValueError)):
        validation.validate_release_assets(
            assets,
            ROOT / "buildpython/openrazer_packages/pin.conf",
            profiles.APPIMAGE_ONLY_PROFILE,
        )


def test_appimage_only_cli_derives_profile_from_validated_tag(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project = tmp_path / "project"
    write_project(project, "0.6.1")
    assets = tmp_path / "assets"
    write_appimage_assets(assets)

    assert (
        validation.main(
            [
                str(assets),
                "--tag",
                "v0.6.1",
                "--project-root",
                str(project),
            ]
        )
        == 0
    )
    output = capsys.readouterr().out
    assert validation.APPIMAGE in output
    assert "openrazer-" not in output


def prepared_app_only_release(tmp_path: Path) -> tuple[Path, Path, Path]:
    project = tmp_path / "project"
    write_project(project, "0.6.1")
    assets = tmp_path / "assets"
    write_appimage_assets(assets)
    notes = tmp_path / "notes.md"
    notes.write_text(preparation.prepare_release("v0.6.1", project)[1], encoding="utf-8")
    return project, assets, notes


def test_publisher_uploads_only_the_appimage_pair_for_v061(tmp_path: Path) -> None:
    project, assets, notes = prepared_app_only_release(tmp_path)
    fake = FakeGh("v0.6.1", None)

    assert "verified and published" in publisher.publish(
        "v0.6.1",
        project,
        assets,
        notes,
        "Rainexn0b/naga-control",
        event="push",
        call=fake,
    )

    expected = {validation.APPIMAGE, validation.APPIMAGE + ".sha256"}
    assert set(fake.remote) == expected
    upload = next(command for command in fake.commands if command[:2] == ["release", "upload"])
    assert {Path(path).name for path in upload[3:-2]} == expected


@pytest.mark.parametrize("divergence", ["extra-asset", "missing-asset"])
def test_app_only_public_reruns_are_immutable(tmp_path: Path, divergence: str) -> None:
    project, assets, notes = prepared_app_only_release(tmp_path)
    remote = {path.name: path.read_bytes() for path in assets.iterdir()}
    if divergence == "extra-asset":
        remote["openrazer-extra.pkg.tar.zst"] = b"unexpected"
    else:
        remote.pop(validation.APPIMAGE + ".sha256")
    fake = FakeGh("v0.6.1", False, remote)

    with pytest.raises(ValueError, match="immutable; use a new tag"):
        publisher.publish(
            "v0.6.1",
            project,
            assets,
            notes,
            "Rainexn0b/naga-control",
            event="push",
            call=fake,
        )
    assert fake.mutations() == []


def test_identical_app_only_public_rerun_is_verified_noop(tmp_path: Path) -> None:
    project, assets, notes = prepared_app_only_release(tmp_path)
    fake = FakeGh(
        "v0.6.1",
        False,
        {path.name: path.read_bytes() for path in assets.iterdir()},
    )
    assert fake.release is not None
    fake.release["prerelease"] = True

    assert "no changes made" in publisher.publish(
        "v0.6.1",
        project,
        assets,
        notes,
        "Rainexn0b/naga-control",
        event="push",
        call=fake,
    )
    assert fake.mutations() == []
