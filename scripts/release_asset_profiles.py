"""Stdlib-only release asset profile selection."""

from __future__ import annotations

from typing import Literal

SIX_ASSET_PROFILE = "six-assets"
APPIMAGE_ONLY_PROFILE = "appimage-only"
AssetProfile = Literal["six-assets", "appimage-only"]


def release_asset_profile(epoch: int, release: tuple[int, ...]) -> AssetProfile:
    patch = release[2] if len(release) > 2 else 0
    if epoch == 0 and release[:2] == (0, 6) and patch >= 1:
        return APPIMAGE_ONLY_PROFILE
    return SIX_ASSET_PROFILE
