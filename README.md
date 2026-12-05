# Naga Control

Naga Control is a native Linux control service and Qt application for the
Razer Naga V3 Pro, limited to wired `1532:00E7` and HyperSpeed `1532:00E8`.
It uses OpenRazer for hardware operations plus evdev and uinput for button
remapping. It is not a generic Razer frontend.

A personal project, built for my own Razer Naga V3 Pro on Linux. Bug
reports, feedback, and contributions are welcome.

![Settings tab with DPI stages, polling rate, scroll behavior, and lighting](assets/screenshots/Settings.png)

<details>
<summary>More screenshots</summary>

![Device tab with connection status, profiles, and application controls](assets/screenshots/Device.png)

![Buttons tab with side-plate button mappings](assets/screenshots/Buttons.png)

</details>

## Features

- Button remapping across the 12-, 6-, and 2-button side plates with manual
  plate selection.
- DPI stages (F13/F14 stage up/down), polling rate, scroll modes, and power
  settings via OpenRazer.
- Per-zone lighting for the thumb grid, logo, and scroll wheel, exposing only
  supported effects.
- Application (software) profiles with manual selection; mappings keep working
  when the GUI is closed.
- User systemd service, or session service on non-systemd desktops, with
  session D-Bus control and a PySide6 panel. See
  [non-systemd sessions](docs/non-systemd.md).

## Install

Requires Linux x86_64, FUSE2 runtime support (`libfuse.so.2` plus
`/dev/fuse`), `curl`, and `sudo` for scoped operations only, plus a
desktop session with session D-Bus: either a user systemd manager
(systemd backend) or the session fallback (`dbus-send` plus `sleep` for
status checks, no `systemctl`/`busctl` required). See
[installer prerequisites](docs/troubleshooting.md#installer-prerequisites).
The AppImage targets the Ubuntu 22.04/glibc 2.35 floor on x86_64; this is a
build floor, not certification of every distribution.

Hardware use additionally needs a compatible custom OpenRazer kernel module,
daemon, and host Python client installed separately; the bundled runtime does
not include the backend. See
[required OpenRazer](docs/release-notes.md#required-openrazer).

### Recommended: Stable release

Download the installer to a file, then run it. Do not pipe it into bash:

```bash
curl -fsSL https://raw.githubusercontent.com/Rainexn0b/naga-control/main/install.sh -o install.sh && bash install.sh
```

This keeps the existing default: it installs the latest published stable
release, not unreleased `main` source. Rerunning this command resolves the
latest stable release again.

### Opt-in: Latest published prerelease

This selects the most recently published non-draft prerelease by GitHub's
RFC3339 UTC `published_at`. It requires `jq` (only this prerelease command
does); lookup is bounded to the 100 most recent releases (`per_page=100`), not
the complete history. Network/API errors, no candidate, or an unsafe selected
tag abort without falling back to Stable. Accepted tags start with `v` and a
digit, then contain only ASCII letters, digits, `.`, `+`, or `-`; `..` is
rejected. This permits standard `rc1` and build-metadata tags.

```bash
(
  set -euo pipefail; umask 077
  command -v jq >/dev/null 2>&1 || { echo 'jq is required for prerelease selection' >&2; exit 1; }
  d=$(mktemp -d "${TMPDIR:-/tmp}/naga-prerelease.XXXXXX")
  trap 'rm -rf "$d"' EXIT; trap 'exit 130' INT; trap 'exit 143' HUP TERM
  api='https://api.github.com/repos/Rainexn0b/naga-control/releases?per_page=100'
  if ! tag=$(curl -fsSL "$api" | jq -er 'if type != "array" then error("invalid releases response") else [.[] | select(.draft == false and .prerelease == true)] | if length == 0 then error("no prerelease") elif any(.[]; (.published_at | type) != "string" or (.published_at | test("^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$") | not)) then error("invalid published_at") else max_by(.published_at) | .tag_name end end'); then echo 'Prerelease lookup failed; no installer was run.' >&2; exit 1; fi
  [[ "$tag" =~ ^v[0-9][A-Za-z0-9.+-]*$ && "$tag" != *..* ]] || { echo 'Unsafe prerelease tag; no installer was run.' >&2; exit 1; }
  url="https://raw.githubusercontent.com/Rainexn0b/naga-control/${tag}/install.sh"; curl -fsSL "$url" -o "$d/install.sh"
  bash "$d/install.sh" --ref "$tag" --version "$tag"
)
```

Each command follows its own release channel on rerun; the prerelease command
resolves the latest published prerelease again. For an exact version pin, see
the [installation guide](docs/installation.md). Review the selected tag's
[release notes](docs/release-notes.md) and [GitHub release](https://github.com/Rainexn0b/naga-control/releases)
before installing.

OpenRazer installation is separate and never silent. With the stable default,
an entirely absent backend may trigger a consented first-install offer on
eligible hosts; add `--install-openrazer` to explicitly request setup where
supported. For the existing v0.6.x cohort, the matched automated backend route
is Arch/CachyOS; other distributions are app-only unless you manually provision
a matching backend. This is not a claim for future prereleases: check each
release's notes for its backend requirements. See
[required OpenRazer](docs/release-notes.md#required-openrazer).

For reproducible installation, updates, and recovery, see the
[installation guide](docs/installation.md) and [upgrades and
recovery](docs/troubleshooting.md#installer-upgrades-and-rollback).

Before upgrading, quit the GUI and release held controls; remapping pauses
briefly during a consented service stop. Never run the installer, GUI, or
service as root. For a managed install leave `APPIMAGE_EXTRACT_AND_RUN`
unset (or `0`).
Non-systemd desktops use the same managed installer with
`--service-manager session`; see [non-systemd sessions](docs/non-systemd.md).

A successful install runs the service but establishes no physical-button
checks by itself; finish with the snapshot and F13/F14/F17 checks in
[upgrades and recovery](docs/troubleshooting.md#installer-upgrades-and-rollback).

## Run

Start the panel from your app menu or from a terminal:

```bash
~/.local/bin/naga-control
```

`naga-control` alone works when `~/.local/bin` is in `PATH`. Closing the GUI
does not stop mappings; the background service keeps running. Under Device >
Application you can start at login (tray) or restart only the Naga background
service after confirmation; that restart never touches OpenRazer. See
[desktop startup controls](docs/desktop-startup-controls.md).

## Safety and limitations

- Connect only one transport at a time: wired `1532:00E7` or HyperSpeed
  `1532:00E8`. Attaching both causes an OpenRazer identity conflict.
- Select the attached side plate manually under Device > Profiles. The 6- and
  2-button plates are HyperSpeed-only signatures; wired 6/2 plates are
  uncaptured and not enabled.
- Natural sleep/wake acceptance on the exact pinned backend is still pending;
  see [hardware validation](docs/hardware-validation.md).
- Profiles are software profiles, not onboard slots; onboard binding upload
  is not supported. Desired settings are applied to the hardware through
  OpenRazer. Firmware/driver mode switching stays gated pending safety
  validation.
- Driver mode `3:0` is required for mapped events. uinput access is a
  security-sensitive permission. Design details: [architecture](docs/architecture.md).

## Documentation

- [Installation guide](docs/installation.md): detailed install, pinning,
  updates, FUSE references, AppImage integration, uninstall.
- [Development](docs/development.md): source setup, checks, builds, and safe
  diagnostics.
- [Troubleshooting](docs/troubleshooting.md): prerequisites, upgrades and
  recovery, service checks.
- [Non-systemd sessions](docs/non-systemd.md): session service manager,
  login entry, helper, and lifecycle notes.
- [Release notes](docs/release-notes.md): required OpenRazer baseline,
  hardware limits, and history ([changelog](changelog.md)).
- [Architecture](docs/architecture.md) and
  [implementation plan](docs/implementation-plan.md).
- [Hardware validation](docs/hardware-validation.md) and
  [integration findings](docs/integration-findings.md).

## Uninstall

Quit the GUI and release held controls first, then:

```bash
curl -fsSL https://raw.githubusercontent.com/Rainexn0b/naga-control/main/uninstall.sh -o uninstall.sh && bash uninstall.sh
```

Profiles stay unless `--purge-config` is passed; OpenRazer packages, group
membership, and daemon stay. Details: [installation guide](docs/installation.md).

## License

Naga Control is licensed under the [GNU General Public License v2.0 (GPL-2.0-only)](LICENSE),
matching OpenRazer which the project uses for all hardware operations, and is provided
without warranty as described in the license.
