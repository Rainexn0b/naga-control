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

### v0.6.2 testing prerelease

Check [GitHub releases](https://github.com/Rainexn0b/naga-control/releases)
first. Once v0.6.2 is published, retest with the same public README command,
from outside both checkouts and as the normal desktop user:

```bash
curl -fsSL https://raw.githubusercontent.com/Rainexn0b/naga-control/main/install.sh -o install.sh && bash install.sh --prerelease
```

Confirm that the prerelease selector chose v0.6.2; if it did not, stop rather
than pinning a different channel or release. Do not add `--install-openrazer`
or set `NAGA_CONTROL_INSTALL_OPENRAZER`; the ordinary command exercises the
default-no repair consent on the qualifying managed exact Arch/CachyOS state
where active-kernel DKMS is unambiguously missing. A healthy matching backend
stays unchanged.

The candidate compiles the exact staged source for the active kernel before
stopping Naga, passing `LLVM=1` for a Clang-configured kernel. There is no
automatic restart, retry, or rollback. After a completed package transaction,
reboot and verify fresh current-kernel DKMS/module state and consistent source
stamps before physical testing, one transport at a time. App verification does
not establish hardware readiness. See the
[v0.6.2 notes](release-notes.md#v062-testing-prerelease);
the two-asset appimage-only profile does not alter stable or v0.6.0/v0.6.1
behavior.

### v0.6.1 testing prerelease

Check [GitHub releases](https://github.com/Rainexn0b/naga-control/releases) for
publication status first. To test v0.6.1 once it is published, run the README
command from outside both checkouts. It follows the latest published
prerelease, so verify that it selects v0.6.1:

```bash
curl -fsSL https://raw.githubusercontent.com/Rainexn0b/naga-control/main/install.sh -o install.sh && bash install.sh --prerelease
```

This candidate uses only `Naga-Control-x86_64.AppImage` and its `.sha256`
sidecar; stable and v0.6.0 assets and behavior are unchanged. Its optional
local OpenRazer build is limited to exact Arch, Arch Linux, and CachyOS
identities with pacman and the systemd user manager; session-manager installs
stay app-only with a manual backend. It uses the current exact
`naga-v3-pro-compat` branch commit resolved
at install, which may differ from CI baseline
`6af8abdce9fae433e53ac187615263b43a54e525`. Builds use installed tools and
matching kernel headers; the pilot host has them, but this path does not perform
a general system upgrade or promise to install build prerequisites.

Backend setup requires interactive default-no consent. With the normal command,
unsupported hosts, manual, partial, mixed or unknown backends, disabled opt-in,
and declined consent remain app-only with packages unchanged. An explicit
backend request is refused on unsupported hosts, session mode, or unknown and
non-cohesive inventory rather than bypassing those checks. The source build and
package validation complete before Naga is stopped; then review one pacman transaction.
There is no forced downgrade, live OpenRazer/module restart, automatic backend
rollback, or rollback guarantee. A previous verified package set is useful if
available but is not required for this local pilot. Stop if package verification
fails, keep the evidence, and inspect before proceeding. Reboot/re-login and
installed source, kernel/DKMS, daemon, runtime, and physical checks are still
required; no hardware pass is claimed. App-only and unverified-image messages
are shorter; app-only status still says the backend is unchanged and does not
imply hardware readiness. Existing AppImage verification and pre-stop package
validation safeguards remain in force. Use only one `1532:00E7` or `1532:00E8`
transport at a time, and never run the GUI or service as root. See the
[v0.6.1 candidate notes](release-notes.md#v061-testing-prerelease) for limits.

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

A successful install enables and starts the mapping service, which is not
hardware readiness: replug the target mouse after any udev reload, then
verify with a read-only snapshot (it can D-Bus-activate the service; the
installer only prints it). On systemd backends:

```bash
busctl --user call org.nagacontrol.Service1 /org/nagacontrol/Service1 org.nagacontrol.Service1 GetSnapshot
```

On the session fallback without `busctl` (likewise may activate):

```bash
dbus-send --session --print-reply --dest=org.nagacontrol.Service1 /org/nagacontrol/Service1 org.nagacontrol.Service1.GetSnapshot
```

Require `status` = `available`, then perform physical F13/F14 DPI-stage and
F17 held-ALT down/up checks with one transport attached. Installation alone
establishes none of these checks.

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

The ordinary install is app-only by default. On eligible Arch/pacman and
exact named Ubuntu/Debian/Fedora/openSUSE hosts with an entirely absent
backend, it offers consented first-install setup of the pinned cohort:
Arch/pacman uses optional prebuilt release assets, while exact named
Ubuntu/Debian/Fedora/openSUSE hosts build local unsigned
`openrazer-*-local` packages from the same pinned source. Existing, partial,
manual, or unknown backends are left unchanged and other hosts stay
app-only. Declining, EOF, or no TTY stays app-only with hardware
prerequisites reported as not ready.
`NAGA_CONTROL_INSTALL_OPENRAZER` unset offers when entirely absent; `=1` is
explicit opt-in; `=0` skips even with `--install-openrazer`; any other value
is an error. Native routes are first-install only even when explicit; only
Arch keeps a reviewed explicit reinstall path. Activation is deferred (units
are enabled without starting them), so reboot or re-login and verify
OpenRazer first. Never fetch and execute a helper directly
(`scripts/install_openrazer.sh` or `scripts/install_openrazer_native.sh`).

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
