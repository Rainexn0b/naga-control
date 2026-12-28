# Installation

Detailed install, update, and removal notes for Naga Control. For
prerequisite failures and recovery procedures, see
[Troubleshooting](troubleshooting.md#installer-prerequisites) and
[upgrades and recovery](troubleshooting.md#installer-upgrades-and-rollback).
For the required backend revision, see
[required OpenRazer](release-notes.md#required-openrazer).

## Install and update

Download the installer to a file, then run it. Do not pipe it into bash:

```bash
curl -fsSL https://raw.githubusercontent.com/Rainexn0b/naga-control/main/install.sh -o install.sh && bash install.sh
```

Rerun the same command to update. With no `--version`, the installer
resolves the latest published release and installs only the fixed
`Naga-Control-x86_64.AppImage` plus its `.sha256` sidecar; it never installs
unreleased `main` source. From a checkout, run `./install.sh` for the same
default.

To resolve the latest published prerelease instead, pass `--prerelease`:

```bash
curl -fsSL https://raw.githubusercontent.com/Rainexn0b/naga-control/main/install.sh -o install.sh && bash install.sh --prerelease
```

This prerelease-only path requires `curl` and Python 3's standard library. It
selects the most recently published non-draft prerelease by UTC `published_at`
from a bounded `per_page=100` GitHub Releases response. The selected tag is
used for both the raw installer bootstrap and `--version`, including when
invoked from a checkout. Network/API errors, no candidate, malformed release
data, or an unsafe tag abort without falling back to Stable. Explicit
`--ref` and `--version` pins are rejected before network access for this
channel; the selected tag supplies both. `NAGA_CONTROL_BOOTSTRAP_REF` and
`NAGA_CONTROL_VERSION` environment overrides are ignored so source and app
version cannot diverge. To pin either channel, omit `--prerelease` and use
the explicit tags below.

### v0.6.3 stable

To upgrade from v0.6.0, v0.6.1 or v0.6.2, select **Quit** in the tray
and use the stable command above without `--prerelease`. Check the
[published releases](https://github.com/Rainexn0b/naga-control/releases)
before pinning a tag. A previous testing release can still be the newest
prerelease even after a newer stable build ships.

### Pin a specific release

For a reproducible install, download the outer bootstrap from the same
published tag, then pin both the bootstrap and the artifact:

```bash
curl -fsSL https://raw.githubusercontent.com/Rainexn0b/naga-control/<tag>/install.sh -o install.sh && bash install.sh --ref <tag> --version <tag>
```

Flags alone do not pin the bootstrap: running with `--ref <tag>
--version <tag>` on a file downloaded from `main` is not a pinned
bootstrap. Native helper/builder source follows `--ref`, resolved to a full
commit before download, independently of the AppImage release selected by
`--version`.

The app installer also accepts `--version <tag>`, `--install-openrazer`,
and `--restart-service`. `--restart-service` only consents to a graceful
Naga-only stop and resume during upgrade; it does not make the install fully
noninteractive or sudo-free.

Before upgrading, quit the GUI and release held controls; remapping pauses
briefly during a consented service stop. The installer verifies the exact
release's canonical `.sha256` sidecar and AppImage bytes before execution,
replacement, or `sudo`, and keeps at most one verified rollback pair. See
[upgrades and recovery](troubleshooting.md#installer-upgrades-and-rollback).

If the installer deferred activation, complete the prerequisite steps
and reboot first. Replug the target mouse after any udev reload, then
verify with a read-only snapshot (it can D-Bus-activate the service; the
installer only prints it). On systemd backends:

```bash
busctl --user call org.nagacontrol.Service1 /org/nagacontrol/Service1 org.nagacontrol.Service1 GetSnapshot
```

On the session fallback without `busctl` (likewise may activate):

```bash
dbus-send --session --print-reply --dest=org.nagacontrol.Service1 /org/nagacontrol/Service1 org.nagacontrol.Service1.GetSnapshot
```

Require `status` = `available` with one transport attached. Check the active
profile under **Buttons** before testing. The defaults are F13/F14 DPI-stage
up/down and F17 (ring finger) held Left Alt. For a customized profile, verify
the saved actions instead. See [physical checks](troubleshooting.md#physical-button-checks).

## Service manager selection

The managed installer accepts:

```text
--service-manager auto|systemd|session   (default: auto)
```

On a fresh install, `auto` prefers a usable user systemd manager and
otherwise uses `session` when a live session D-Bus is available.
Executable `systemctl` or shim presence alone is not enough. A persisted
mode wins over `auto`. A legacy existing image or unit with a missing mode
file means `systemd` with no silent migration; an explicit mode change
across a known install is refused with manual-migration guidance.
Existing systemd stop/restart, `KillMode=mixed`, and rollback handling are
unchanged. Details: [non-systemd sessions](non-systemd.md).

The flag is installer/integration only. The core service CLI has no new
`--service-manager` flag and AppImage `service`/`gui` commands are
unchanged. Raw AppImage integration accepts `systemd|session` (default
`systemd`) but does not install manager/helper metadata; the managed shell
installer owns that metadata.

Session mode is an unprivileged logged-in desktop process with direct
session D-Bus activation plus the service login entry
`org.nagacontrol.Service.desktop`; it uses no systemd user unit. It needs
a live session D-Bus shared with the GUI/OpenRazer, unchanged FUSE2/x86_64
support, and verified seat ACLs for evdev/uinput. There is no automatic
backend offer in session mode. Installer-owned canonical files are
`~/.local/share/naga-control/service-manager` (exactly `systemd` or
`session` plus newline) and
`~/.local/share/naga-control/session-service.sh` with
`status|start|stop|restart` controls. Older published AppImages (for
example v0.5.1) may lack this support; the installer fails clearly rather
than pretending an old binary supports it.

## App-only default and backend opt-in

v0.6.3 is an app-only release with an AppImage and checksum. Ubuntu, Debian, Fedora,
openSUSE, other distributions and session-mode users need a compatible
manual backend. See [Required OpenRazer](release-notes.md#required-openrazer)
for the source revision and Ubuntu build steps.

On Arch/CachyOS with pacman and user systemd, the ordinary command can offer
an unprivileged local build for an absent or recognized managed backend.
Install build tools and matching kernel headers first. Review the resolved
source commit and pacman transaction. Manual, partial or unknown installations
stay unchanged. `--install-openrazer` explicitly requests this path and
fails on ineligible hosts. `NAGA_CONTROL_INSTALL_OPENRAZER=1` also requests it;
`=0` skips backend setup even with the flag.

If all three local packages report `3.12.1.pr2904.fix2-1` or `fix2-2` with
matching fix2 source stamps, the app can upgrade while OpenRazer stays on
fix2. The original v0.6.3 installer groups these older builds under the
generic inventory warning. This alone does not indicate missing packages.
Keep the three matching rollback archives and review the
[manual fix3 upgrade](release-notes.md#required-openrazer) before changing
the backend. `--install-openrazer` cannot migrate fix2.

A healthy matching backend stays unchanged. If its active-kernel DKMS
installation is clearly missing, declining the repair leaves both the app
and backend unchanged. On acceptance, the installer compiles the staged
source before stopping Naga, passing `LLVM=1` on Clang kernels. After a
package change, reboot and verify DKMS, source stamps and the daemon.
There is no automatic backend rollback or live module reload.

## FUSE2 runtime (manual per-release references)

Managed service and desktop integration always require FUSE: an x86_64
`libfuse.so.2` in the `ldconfig` cache, a usable `/dev/fuse`, kernel FUSE
support, and a desktop session with session D-Bus plus either a user
systemd manager (systemd backend) or the session fallback. FUSE 3
alone does not satisfy the FUSE 2 library check. Leave
`APPIMAGE_EXTRACT_AND_RUN` unset (or `0`); extraction is manual launch-only,
not a supported FUSEless managed installation.

Install the library yourself with your distribution's package management;
the installer never installs FUSE packages. Only these four package
references are verified (2026-10-08); they are package names, not a claim of
complete prerequisites, AppImage launch, install, or hardware support:

| Release | Package (repository) | Manual command | Reference |
| --- | --- | --- | --- |
| Ubuntu 22.04 | `libfuse2` (universe) | `sudo apt install libfuse2` | https://packages.ubuntu.com/jammy/libfuse2 |
| Ubuntu 24.04 | `libfuse2t64` (universe) | `sudo apt install libfuse2t64` | https://packages.ubuntu.com/noble/libfuse2t64 |
| Arch (rolling) | `fuse2` (extra) | `sudo pacman -S fuse2` | https://archlinux.org/packages/extra/x86_64/fuse2/ |
| Fedora 44 | `fuse-libs` | `sudo dnf install fuse-libs` | https://packages.fedoraproject.org/pkgs/fuse/fuse-libs/fedora-44.html |

The Fedora 44 package provides `libfuse.so.2()(64bit)` as version
`2.9.9-25.fc44` on x86_64. Enable `universe` manually if your Ubuntu setup
needs it; the installer never configures repositories. Other releases and
derivatives need their official native package context for the exact
release; release branding or `ID_LIKE` alone never selects a package.

## Portable build target

The approved portable build target is Ubuntu 22.04 (glibc 2.35) on x86_64.
Dated validation evidence is tracked in the
[portability tracker](distro-portability-plan.md); see
[GitHub releases](https://github.com/Rainexn0b/naga-control/releases) for
current publication status. Scope is bundled runtime imports, offscreen
QApplication, CLI `--help`, and temporary integration payload only; no full
install, upgrade, remove, FUSE, user units, D-Bus, sudo, udev, desktop,
service, or hardware certification is claimed.

## AppImage integration

Usage for a downloaded AppImage:

```bash
./Naga-Control-*.AppImage                 # GUI (default)
./Naga-Control-*.AppImage service         # D-Bus remapping service
./Naga-Control-*.AppImage capture         # hardware capture CLI
./Naga-Control-*.AppImage --install       # install udev rule (sudo), user unit,
                                          # D-Bus activation, desktop entry;
                                          # unit/D-Bus Exec point back into the AppImage
./Naga-Control-*.AppImage --uninstall     # remove all integration files
./Naga-Control-*.AppImage integration status
```

`--install` asks for sudo only for
`/etc/udev/rules.d/70-naga-control.rules`; the systemd user unit, D-Bus
activation file, and desktop entry install under `~/.config` and
`~/.local/share`. After installing, run
`systemctl --user daemon-reload && systemctl --user enable --now naga-control`.
Under Device > Application, enable start at login (tray) to launch the GUI
at login without changing mapping-service startup; see
[desktop startup controls](desktop-startup-controls.md).
`./Naga-Control-*.AppImage --install --service-manager session` supports
session mode but does not install manager/helper metadata (the managed
shell installer owns `service-manager` and `session-service.sh`). A
source/manual user can run the service in the foreground and use the
checked-out `bash scripts/session_service.sh` controls after direct
activation is configured. See [non-systemd sessions](non-systemd.md).

## Uninstall

Checkout-free removal of a standalone install (needs no AppImage and no host
Python). It removes installer-owned app and user integration files. The
session branch needs only generic coreutils plus `mktemp`/`mv` and
`dbus-send`/`sleep`, with no `systemctl`, `busctl`, Python, or image
execution:

```bash
curl -fsSL https://raw.githubusercontent.com/Rainexn0b/naga-control/main/uninstall.sh -o uninstall.sh && bash uninstall.sh
```

From a checkout:

```bash
./uninstall.sh --yes
```

Quit the GUI and release held controls first. Removal prompts before udev
rule deletion, which needs `sudo`. `--yes` only skips that udev-removal
confirmation; `sudo` authentication is still required and all ownership and
service checks remain. Profiles stay unless `--purge-config` is passed.
OpenRazer packages, group membership, and daemon stay. Unsafe or
unverifiable service state refuses with files retained for manual recovery;
see [upgrades and
recovery](troubleshooting.md#installer-upgrades-and-rollback).
