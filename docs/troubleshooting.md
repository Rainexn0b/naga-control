# Troubleshooting

## Installer prerequisites

The new checkout installer is app-only by default with a consented first-install
offer on eligible Arch/pacman and exact named Ubuntu/Debian/Fedora/openSUSE hosts.
On those hosts with an entirely absent backend it prompts with the pinned cohort,
sudo/package/group and reboot/re-login implications; declining, EOF, or no TTY stays
app-only with hardware prerequisites reported as not ready. Existing, partial, manual,
or unknown backends are never automatically replaced. Native routes are first-install
only even when explicit. `NAGA_CONTROL_INSTALL_OPENRAZER` unset offers when entirely
absent; `=1` is explicit opt-in; `=0` skips even with `--install-openrazer`; any
other value is an error. It requires a **non-root
Linux x86_64 desktop user**, writable HOME/`.local`/user integration trees, and
no symlink file destinations or installation ancestors. Do not run the panel
as root or fix this by broadening device permissions. The systemd backend
checks a reachable user systemd manager and session D-Bus with read-only
manager/bus status queries; the session fallback checks only a live session
D-Bus (`dbus-send` plus `sleep`), with no `systemctl`/`busctl` requirement.
Neither path calls Naga/OpenRazer or automatically activates a bus name
during preflight.

Install missing prerequisites yourself using your distribution's normal package
management; the installer never invokes apt/pacman for an ordinary app install:

- Common tools: `bash`, `curl`, `sudo`, coreutils (`sha256sum`, `mktemp`, `stat`,
  `install`, `cp`, `mv`, etc.), `grep`, `cmp` (diffutils), `flock` (util-linux),
  udev (`udevadm`), `ldconfig` (glibc/libc-bin), and session D-Bus checks
  (`busctl` plus `systemctl` on systemd backends; `dbus-send` plus `sleep`
  on the session fallback).
- Log in to a real desktop user session with session D-Bus: either a reachable
  user systemd manager plus session D-Bus (Debian/Ubuntu: systemd user support
  and `dbus-user-session`; Arch/Fedora: systemd and dbus desktop session
  integration) or the session fallback with a live session bus. Do not use sudo
  for the installer or borrow another user's bus credentials.
- FUSE2: an x86_64 `libfuse.so.2` library. Use the
  [exact-release package references](installation.md#fuse2-runtime-manual-per-release-references), not package guesses
  inherited from another release or derivative. Also provide FUSE runtime/kernel
  support and access to `/dev/fuse` through your normal distribution/session policy.
  Preflight discovers the library and checks runtime **metadata only**; it never
  opens/mounts `/dev/fuse`. Containers may lack usable FUSE even with the library.
  Managed installation always requires normal FUSE2/runtime support. Leave
  `APPIMAGE_EXTRACT_AND_RUN` unset (or `0`); any other set value is rejected before
  changes. Extraction is manual launch-only: the managed unit, desktop entry,
  D-Bus activation and wrapper do not persist a caller shell's extraction
  environment. Do not use it to bypass managed-install FUSE checks.

Optional Arch OpenRazer replacement also needs system `/usr/bin/python3` 3.9+
for parsing, the package builder's matching Python minor, `bsdtar` (libarchive),
`base-devel`, `dkms`, active-kernel headers/build Makefile/`.config`, and, for
Clang kernels, `clang llvm lld` tools. These checks cover **only the running
kernel**. Supply headers/toolchains for all other intended kernels yourself;
Secure Boot signing and DKMS hook success remain operator responsibilities.
See [exact prerequisites](release-notes.md#experimental-archpacman-installer).
On eligible Arch/pacman pinned opt-in, missing `dkms` alone has a separate
default-no terminal consent for interactive `sudo pacman -S --needed dkms`
before helper `--preflight` and before any Naga stop (DKMS only, pacman's
prompts remain, no `--noconfirm`, no base-devel/headers/clang or kernel
upgrades). Present `dkms` needs no extra prompt; decline, EOF, non-TTY, pacman
failure, or still-missing aborts before stop with Naga unchanged (possible
partial package changes, no package rollback). Other headers/toolchain gates
stay manual.
Standalone default/`--check` remains read-only inventory without build gating.
For a separate read-only install-environment check, use
`bash scripts/install_openrazer.sh --preflight`. It checks the Python minimum,
active-kernel metadata/tools and session connectivity without networking,
lock/state writes, confirmation, group/package changes or unit configuration.
It overrides install flags/`=1`; `=0` still hard-skips everything, and invalid
environment values fail. It does not establish release archive/Python-minor
compatibility or hardware readiness. Actual installation repeats these gates.

Local native setup on exact named Ubuntu/Debian, Fedora, and openSUSE Leap/TW
needs system Python >= 3.10 (Leap 15.6 default 3.6 is not ready and is never
replaced automatically), plus the distro package manager and its normal build and
runtime prerequisites; see [local native installer](release-notes.md#local-native-installer-ubuntudebian-fedora-opensuse).
Mint, RHEL, SLES, and unknown-ID derivatives get no automated native install.
For a separate read-only install-environment plan, use
`bash scripts/install_openrazer_native.sh --family debian --preflight`; for
inventory use `bash scripts/install_openrazer_native.sh --family debian --check`.
`--preflight` is only an environment plan, not proof of replacement, and
`--install` repeats first-only detection. Both stay read-only except `--install`,
read no hardware, system daemon, or session owner, and `--yes` skips only the
summary. Native package builds passed on exact Ubuntu 22.04.5, Fedora 44, and
openSUSE TW 20261009 (see the native table in
[local native installer](release-notes.md#local-native-installer-ubuntudebian-fedora-opensuse));
live install, DKMS, service, desktop, and hardware passes are not claimed, and named
Debian/Leap were not smoked.

## Session mode

If a Devuan/SysVinit `systemctl` shim rejects `--value`, use a matching
installer and AppImage with experimental [session support](non-systemd.md)
(included in the v0.6.2 prerelease). On a fresh install, `auto` can fall
back to the desktop session bus, or pass `--service-manager session` to
the managed installer to skip the systemd probe. v0.5.1 lacks this
integration and the `PrepareShutdown`/`Exit` API. Existing systemd
installs require manual migration; do not hand-edit the mode file.

- A malformed `~/.local/share/naga-control/service-manager` file or a
  missing `~/.local/share/naga-control/session-service.sh` helper is
  reported with no fallback to the other manager. Check the helper with:

```bash
bash ~/.local/share/naga-control/session-service.sh status
```

  `status` does not activate the service. `start` reports ownership,
  not hardware readiness.
- Session mode needs a live session D-Bus shared with the GUI and
  OpenRazer, not only a system bus. Use the existing desktop-provided
  `DBUS_SESSION_BUS_ADDRESS`. The helper fails closed before `dbus-send`
  when the address is unset or empty, or when any autolaunch fallback
  would apply; autolaunch would start a private bus through libdbus, so
  no private bus is fabricated as a workaround. A missing or private bus, an
  external `HOME` root rejected by path-ownership checks, or missing
  seat ACLs for evdev/uinput leaves the service unable to start or
  grab. On Devuan-class sessions verify the elogind/uaccess seat
  setup; installing a systemctl shim does not provide it.
- There is no automatic backend offer in session mode. Install a
  matching custom OpenRazer module, daemon, and client manually; an
  explicit backend opt-in fails with manual guidance.
- A session `udev-pending` state does not start the service now.
  Install success is not physical readiness. After login, require
  `available` from `GetSnapshot`, then do the F13/F14/F17 checks with
  one transport attached.
- Session removal keeps private unique backups
  (`.session-uninstall.activation.SUFFIX` and
  `.session-uninstall.autostart.SUFFIX`) plus fences on uncertain failure;
  logged paths support manual operator recovery. Only the current
  invocation backups are deleted on success; older unknown copies are
  preserved. See
  [non-systemd sessions](non-systemd.md#install-update-and-removal-fence).
- Never run the GUI or service as root and do not widen permissions
  with the broad `input` group, chmod, or raw HID to fix a seat
  problem.

## Installer checksums and older releases

The new installer requires the selected exact release tag's
`Naga-Control-x86_64.AppImage.sha256`: one lowercase 64-hex digest, two spaces,
the exact AppImage basename, and a newline, with no extra rows or paths. Both
downloaded and reused local bytes must match before execution, service stop,
sudo or image replacement. `installed-tag` alone is never trusted. An existing
previous image/tag must also verify before a rollback pair can be retained.

For the SELECTED new release, a missing or malformed sidecar, an empty
image, or a digest mismatch is always a hard failure before any execution,
service stop, privilege, or replacement, not a reason to fall back to an
unchecked download. A previous old checksum is not a prerequisite: an old
mismatch or a missing old sidecar quarantines while the strictly verified
new image still replaces it. An unverified previous image does not block a verified upgrade: a
mismatched, empty, or sidecar-missing old image is replaced by the strictly
verified new image and preserved as a private unverified quarantine, not a
verified rollback pair; only a previously verified old image keeps a
`rollback.*` pair. A selected release without its canonical sidecar still
cannot be installed, but a previous tag without a sidecar can be upgraded
from. Preserve the installed image on selected-release failures; use a
reviewed release that supplies the canonical sidecar, or arrange a separately
reviewed manual recovery. Do not bypass the
check by running the new installer as root or editing the hash to match.
GitHub HTTPS hashes detect corruption/mismatch but are not signatures or an
independent authenticity guarantee.

Matching outer bootstrap, `--ref`, and `--version` from the same published
tag is the only reproducible selection; older tags keep their original
behavior and checkout `main` fixes are not retroactive to the published
v0.5.0 tag. Review the actual tagged script; no unpublished future version
is recommended.

## Installer upgrades and rollback

Before an upgrade, **quit the GUI and release held controls**. The new installer
validates app bytes and all required app/rule/helper downloads first, runs the
optional helper's read-only `--preflight` when opted in or when the Arch or named
native absent offer is accepted, then asks
before gracefully stopping an active **Naga-only** user service. Remapping stops
temporarily. Default refusal or non-TTY execution cancels without replacement;
`--restart-service` is explicit consent, not consent to package conflict prompts.
It never kills GUI/OpenRazer processes. A synchronous stop must finish with
`ActiveState=inactive`; active/deactivating/failed remnants abort replacement.

App-only success starts/enables Naga. Opt-in or an accepted absent offer checks
the helper's install-environment
prerequisites before stop consent, so blocking missing Python/session/manager or
unsupported native flavor leaves the old running Naga and its files unchanged with
no automatic app stop until opt-in. Planned missing matched headers/build tools are
provisioned only after consented Naga stop. A helper lacking
`--preflight` support fails closed with no legacy fallback; only explicit opt-in
needs that helper. The actual package/helper install runs after consented Naga
stop and verified app bytes, then enables **without starting**.
Package/helper failure can leave partial package changes: Naga remains stopped,
with no automatic restart of the previous app against that state. Inspect the
cohort and arrange reboot/re-login/runtime verification before activation.
A failed udev reload is explicitly **staged**, not ready: ask your administrator
to reload rules, then replug only the target mouse. No broad trigger is run.

A stable per-user `~/.local/share/naga-control/install.lock` serializes the new
app installer and standalone opt-in helper through integration/activation and
package completion. A second invocation fails rather than waits. Never delete
or recreate this inode to bypass a lock; retry after the owner exits. Downloads
and integration are privately staged and cleaned on ordinary failure/signals;
SIGKILL/power loss cannot run shell cleanup.

Atomic replacement preserves the old image inode for already-running readers.
Verified rollback pairs are published as private
`~/.local/share/naga-control/rollback.XXXXXX/` directories containing
`naga-control.AppImage`, `installed-tag`, `image.sha256`, and an installer ownership
marker. Forced same-version
downloads retain a pair too; unchanged reinstalls keep the newest existing
pair. After a successful install only the newest verified pair is kept;
older verified pairs are removed and owned quarantines are cleaned.
Backups do not persist indefinitely across successful upgrades; failed
installs preserve all prior snapshots. This is **not full-system
or package rollback**: profiles are never rewritten/backed up here, and udev/
OpenRazer package changes require separate operator recovery. User integration
and wrapper files are restored best effort on failed replacement/activation;
`RESTORATION FAILED` is a distinct error requiring inspection, not success.

An unverified previous image is held as a private
`~/.local/share/naga-control/quarantine.XXXXXX/` directory containing the
exact old bytes, tag, and an `UNVERIFIED` marker (never `image.sha256` or a
restore pair). It is not a verified backup and has no restore command; a
failed replacement leaves Naga stopped and disabled with new files partial
where the failure happened, so inspect and repair manually without resuming
an unverified image. A held quarantine is removed after a successful
install with other owned quarantines. A failure quarantine survives
uninstall for manual cleanup; remove it only after a verified replacement
is confirmed and working.

Manual image/tag restore (choose the remaining verified backup, quit the GUI, release
controls, and do not start Naga after a partial OpenRazer transaction):

```bash
systemctl --user stop naga-control.service
systemctl --user show naga-control.service --property=ActiveState --value
# Continue ONLY if the result is inactive. Substitute your retained backup.
backup="$HOME/.local/share/naga-control/rollback.XXXXXX"
(cd "$backup" && sha256sum -c image.sha256)
# Continue ONLY if verification succeeds. Use unique siblings on each target FS.
(umask 077; image=$(mktemp "$HOME/.local/bin/.naga-restore.XXXXXX") && tag=$(mktemp "$HOME/.local/share/naga-control/.tag-restore.XXXXXX") && trap 'rm -f "$image" "$tag"' EXIT && cp -p "$backup/naga-control.AppImage" "$image" && cp -p "$backup/installed-tag" "$tag" && mv -fT "$image" "$HOME/.local/bin/naga-control.AppImage" && mv -fT "$tag" "$HOME/.local/share/naga-control/installed-tag")
systemctl --user daemon-reload
# Inspect/repair user unit, D-Bus entry and wrapper if restoration reported failure.
# Only after the app and OpenRazer prerequisites are coherent/activated:
systemctl --user start naga-control.service
```

Do not run another installer concurrently with manual recovery. Stop and inspect
any failing step rather than continuing the snippet blindly. If the second move
fails, finish the image/tag pair while Naga remains stopped. The backup remains
available; user integration may need a reviewed reinstall. Uninstall removes
installer rollback pairs/stamp, retains failure quarantines for manual cleanup,
retains
the lock inode and OpenRazer, and preserves profiles
unless `--purge-config` is explicitly requested.

Completion distinguishes running service from staged prerequisites, cancellation
and failure/rollback. A running service is **not hardware readiness**. The
installer prints, but does not execute, a read-only application snapshot
command (it can D-Bus-activate Naga, so use only after prerequisites are
ready). On systemd backends:

```bash
busctl --user call org.nagacontrol.Service1 /org/nagacontrol/Service1 org.nagacontrol.Service1 GetSnapshot
```

On the session fallback without `busctl` (likewise may activate):

```bash
dbus-send --session --print-reply --dest=org.nagacontrol.Service1 /org/nagacontrol/Service1 org.nagacontrol.Service1.GetSnapshot
```

Require `status` = `available`, then perform physical F13/F14 DPI-stage and F17
held-ALT down/up checks with one transport and the precautions in
[Hardware Validation](hardware-validation.md). Installation never proves them.

## AppImage cache failure, ENOSPC, or repeated startup attempts

The unreleased launcher reuses matching links in
`${XDG_CACHE_HOME:-$HOME/.cache}/naga-control/host-openrazer` without rewriting
them. Creating or replacing a link still requires writable cache storage. A
preparation failure prints the cache path and exits with status **75 before
bundled Python starts**. This can reflect full storage, exhausted filesystem
metadata, permissions, or an obstructing directory, not mouse availability.
The bridge still exposes only `openrazer` and `openrazer_daemon`, not the whole
host Python package directory. Reuse is not a guarantee that later application
writes will succeed on a full filesystem.

The matching packaged user unit keeps `KillMode=mixed`, uses `RestartSec=10s`,
allows at most three starts per five minutes, and prevents automatic restart
for status 75. Other failures can retry within that limit. These changes do
**not** patch previously published images or already-installed units; inspect
`systemctl --user cat naga-control.service` to see the effective policy.
Do not change `KillMode` or raise `TasksMax` to work around a startup loop; see
[AppImage shutdown ordering](appimage-shutdown-investigation.md).

For recovery, first stop Naga and inspect without D-Bus activation:

```bash
systemctl --user stop naga-control.service
systemctl --user status naga-control.service
journalctl --user -u naga-control.service -b -n 100 --no-pager
df -h "$HOME" "${XDG_CACHE_HOME:-$HOME/.cache}"
df -i "$HOME" "${XDG_CACHE_HOME:-$HOME/.cache}"
```

Quit the GUI and avoid snapshot/bus calls that can activate the service while
repairing storage. On Btrfs, free bytes alone do not exclude metadata ENOSPC;
have an administrator inspect filesystem allocation as well. Repair free space
and cache permissions without running Naga as root or deleting profiles.
For an older installed unit, a user-unit drop-in with the limits above can
bound retries without replacing the image; it cannot give the old launcher
status-75 behavior. Reload the user manager after a reviewed unit update.
Only after storage, application files, and OpenRazer prerequisites are coherent,
release held controls and manually recover with:

```bash
systemctl --user reset-failed naga-control.service
systemctl --user start naga-control.service
```

Old restart storms may leave disconnected AppImage FUSE mounts. Inspect mount
identity and confirm `Transport endpoint is not connected` with no live Naga
process before unmounting each exact affected path normally with `fusermount -u`.
Do not bulk-delete `/tmp/.mount_*`, unmount live images, or use force/lazy cleanup
as a default. Multiple mounts are views of one image, not duplicate disk copies.

## USB detected but no OpenRazer match

If `lsusb` shows `1532:00e8`, Linux sees the HyperSpeed receiver even when
the mouse is asleep. With **USB detected, no OpenRazer match**, Naga Control
found the physical USB connection and input nodes, but the OpenRazer Python
client listed no device with the same vendor and product IDs. The snapshot
reports `unsupported` / `matching_device_not_found`; older builds may say
`No matching OpenRazer Naga device was found.` with `transport: null`.
The mode error follows from that failure. Changing profiles cannot fix it.

1. Wake the mouse, check its charge and wireless connection, and leave only
   the receiver attached. For wired `1532:00e7`, remove the receiver first.
   Allow time for OpenRazer to publish the device. Check the Device tab or
   [GetSnapshot](#service-says-absent-or-mappings-do-nothing) again. The
   snapshot query can activate the Naga service.
2. If it persists, check the backend **for the running kernel**. On Ubuntu,
   run these read-only checks as the desktop user:

   ```bash
   uname -r
   dpkg-query -W -f='${Package} ${Version} ${Status}\n' '*openrazer*'
   dkms status -k "$(uname -r)"
   modinfo -k "$(uname -r)" -F filename razermouse
   modinfo -k "$(uname -r)" -F alias razermouse | grep -Ei 'v00001532p000000e[78]'
   lsmod | grep '^razermouse '
   ```

   For a DKMS install, look for `installed` on this kernel. `modinfo` shows
   the module on disk; `lsmod` shows whether a module of that name is
   loaded. If missing, check the matching kernel headers and DKMS build
   result. The project's driver advertises HID aliases ending in `00E7`
   and `00E8`. A missing alias suggests checking the driver source;
   a matching alias alone cannot establish runtime support. If present
   but unloaded, check kernel logs for module-load or Secure Boot signature
   failures.
3. Check the desktop session. Start here for `backend_unavailable`, which
   means the service could not read the device list. From the same desktop
   session, ask the bus whether OpenRazer owns its name without starting it:

   ```bash
   dbus-send --session --print-reply --dest=org.freedesktop.DBus \
     /org/freedesktop/DBus org.freedesktop.DBus.NameHasOwner string:org.razer
   ```

   `false` means there is no owner on this bus now. `true` still allows an
   empty device list. On Ubuntu with a user unit, inspect
   `journalctl --user -b -u openrazer-daemon.service` for probe, permission
   or startup failures. Check the package's udev rules and required group
   membership in the current login (`id -nG`). Log out and back in after
   group changes. Never run the GUI or daemon as root.
4. On Ubuntu, check the **running daemon's** model list without activating
   it or printing device serials:

   ```bash
   busctl --user --auto-start=no --timeout=5s call org.razer /org/razer \
     razer.devices supportedDevices | grep -oE 'RazerNagaV3Pro(Wireless|Wired)'
   ```

   The project's daemon lists `RazerNagaV3ProWireless` for `00e8` and
   `RazerNagaV3ProWired` for `00e7`. A successful call with neither class
   suggests a different or older daemon. A call error is inconclusive.
   These are supported models; an awake mouse and successful driver probe
   are still needed for a connected device to appear.
5. Verify the loaded driver, daemon and Python client come from a compatible
   build with Naga V3 Pro support. The AppImage alone supplies none of
   these. Check [the prerequisites for your release](release-notes.md#required-openrazer)
   before changing packages. Reboot after driver replacement to avoid using
   an older loaded module. Confirm `status: available` and `mode_ready: true`
   before testing mappings.

For a support request, include the distribution, kernel, app tag, backend
source/version, USB ID, module and bus check results, and snapshot status
and error code. Redact serials, USB paths, user/host names and unrelated
devices. Avoid posting raw device lists or full journals.

## Service says `absent` or mappings do nothing

If the mouse is detected but the OpenRazer Python client is missing, the Device
tab shows **OpenRazer not installed** with an installation-guide button. This
means the service cannot find `openrazer.client`, not that the mouse is unplugged.
The AppImage includes Naga Control only; install the compatible OpenRazer
driver, daemon and Python client separately. A broken dependency or incompatible
client instead shows **OpenRazer client needs repair**. Neither notice installs
packages automatically. Follow [required OpenRazer](release-notes.md#required-openrazer)
for the experimental Arch opt-in or matching-source native packages on other
distributions, then reboot/re-login and verify runtime readiness. Older services
without the optional snapshot `error_code` retain their existing error display.

1. Check the receiver/cable: `busctl --user call org.nagacontrol.Service1
   /org/nagacontrol/Service1 org.nagacontrol.Service1 GetSnapshot` - `status`
   must be `available`. Without `busctl`, use the session `dbus-send` form
   in [upgrades and recovery](#installer-upgrades-and-rollback).
2. Start with read-only installed inventory:
   `bash scripts/install_openrazer.sh --check`. `KNOWN PINNED COHORT` means
   consistent installed versions/source stamps, not hardware acceptance.
   `UNVERIFIED` means unknown/older/partial builds, not necessarily unsupported.
   Check host imports separately:
   `/usr/bin/python3 -I -B -c 'import openrazer.client; import openrazer_daemon'`.
   Inventory/minor checks always use this system interpreter, not an activated
   virtualenv or PATH alias. Explicit opt-in reinstalls all three selected
   archives even at the same version; pacman's own prompts are not skipped.
   Missing imports, a sleeping mouse, permissions, an old loaded module, or an
   unavailable daemon can all prevent runtime discovery; no PID grep/version
   string proves support. Inspect `systemctl --user status
   openrazer-daemon.service` and its user journal. Do not blindly restart a new
   daemon against a module left loaded from an older package cohort.
3. Ordinary app installation never repairs/replaces an existing OpenRazer backend.
   On eligible Arch/pacman and exact named Ubuntu/Debian/Fedora/openSUSE hosts
   with an entirely absent backend it offers consented first-install setup;
   declining or ineligible hosts stay app-only with hardware prerequisites
   reported as not ready. Native routes stay first-install only even when explicit.
   Experimental Arch/pacman users can explicitly permit replacement with
   `bash scripts/install_openrazer.sh --version <release-tag> --install` or the
   app installer's `--install-openrazer`. Named Deb/RPM/Fedora/openSUSE hosts use
   `bash scripts/install_openrazer_native.sh --family fedora --check` for inventory
   and the same helper with `--preflight` or `--install` from a checkout; if no
   backend is present, retry the compact normal command or add `--install-openrazer`,
   and with `=0` the result stays app-only. See
   [prerequisites and rollback](release-notes.md#required-openrazer) and
   [local native installer](release-notes.md#local-native-installer-ubuntudebian-fedora-opensuse) first.
   Package/Python validation and user-unit failures are non-success; after a
   post-transaction failure, inspect inventory before activation. Group consent
   is separate; reboot/re-login and runtime verification remain required. Other
   hosts need matching-source native packages, not pacman or native-helper commands.
4. Driver mode regression: clicks working without special-button mappings can
   indicate mode `0:0`, but this is not proof of its cause. Capture the app
   snapshot/journal before recovery. With compatible activated OpenRazer and no
   held mouse keys, a coordinated Naga-only restart may rebuild mappings; do not
   replace OpenRazer or restart it as the default response. See
   [dated recurrence evidence](binding-recurrence-2026-10-06.md) and
   [hardware gates](hardware-validation.md) for still-unverified idle/wake cases.

## Startup fails with "physical keys are held before grab"

A release event was lost earlier and the kernel still reports a pressed key.
Tap the affected button (usually the one last held, e.g. a side button or
left click) once; restart the service. The journal names the node.

## Mapped buttons emit digits instead of their mapping

The active profile's bindings are the defaults. Open the GUI Buttons page
and apply the desired bindings, or activate another profile using the
**Activate** button in **Device > Software profiles** or the tray's
**Active software profile** directly under the **Software controls**
header. Choosing a profile in the
Software profiles dropdown only selects it for editing; editors follow the
active profile. Entries show the display name and identifier, so identical
names remain distinguishable.

## Software profiles versus device mode

Naga Control profiles are saved application/software profiles with desired
hardware settings, not onboard mouse slots. **Onboard / firmware** device mode
uses the mouse's native behavior and does not apply the selected software
profile. No onboard-slot enumeration or binding upload is provided.

The tray shows a non-clickable **Software controls** header with **Active
software profile** and **Scroll wheel** directly under it, plus **Onboard /
firmware** read-only native-behavior status, with
**Device mode** independently discoverable offline. Software mutations require
verified driver mode plus saved software policy; unverified, offline,
mismatched, calibrating, or legacy states leave those actions greyed and their
handlers blocked with saved values reconciled. The **Device mode** submenu is
read-only and stays accessible offline. It separates the requested service-wide
policy, observed hardware mode, and software-remapping readiness, plus a neutral
disabled **Switch mode (safety validation required)**. **Software /
driver** readback alone is
not proof that mappings are active: readiness, matching modes, calibration and
errors also matter. Disconnected retained snapshots show unknown/offline
observations rather than current verified mode or activity. Scroll wheel mode
is a separate setting.

Firmware/driver switching is still unavailable pending the remaining interactive
held-output, wake, failure and reconnect safety checks in
[Device-Mode Handoff](hardware-validation.md#device-mode-handoff-ui-06-not-yet-validated).
This UI clarification does not open that gate or authorize live hardware tests.

## Inputs behave oddly while another remapper runs

Input Remapper and similar tools race for the same evdev nodes. Stop them:
`systemctl --user stop input-remapper.service`.

## Debug bundle

Inspect the diagnostic capture options with:

```bash
naga-control-capture --help   # from a pip install; or:
./dist/Naga-Control-*.AppImage capture --help
```

By default, captures redact explicit serial, physical-path, `phys`, and `uniq`
metadata fields. `--include-identifiers` opts those fields back in. Normal input
error diagnostics and application-generated read-error `end_reason` values show
only source/operation, exception class, and validated errno information, not
exception messages, filenames, or chains. Identifier opt-in does not enable raw
error text. Output-write diagnostics retain the destination you requested.

This is not whole-capture anonymization: frames can contain incidental keys,
scans, motion, and timestamps; device names and environment strings are retained.
Live event paths are printed to the terminal but not persisted in normal metadata.
Review captures and terminal transcripts before sharing. Older captures are not
rewritten, and library callers can still inspect original exceptions and causes.
For service logs use `journalctl --user -u naga-control.service -b`; capture-local
error formatting is not a sanitizer for those logs.

## Emergency release

If generated keys stick, press the GUI "Release generated outputs" button or
run `busctl --user call org.nagacontrol.Service1 /org/nagacontrol/Service1
org.nagacontrol.Service1 ReleaseAll`. Unplugging the receiver also releases
everything; SIGKILL drops all grabs via the kernel.
