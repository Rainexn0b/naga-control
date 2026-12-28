# Changelog

All notable changes to Naga Control are documented here. This is the
authoritative release history, following the
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format and
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Release dates below use UTC, not commit dates. Historical entries were
backfilled from the verified GitHub publication records.
See [release prerequisites and hardware limits](docs/release-notes.md) before
installing or upgrading.

## [Unreleased]

### Added

### Changed

### Fixed

## [0.6.3] - 2026-12-28

Stable release. Use the [standard installer](README.md#recommended-stable-release)
without `--prerelease` to upgrade from v0.5.1 or the v0.6.0-v0.6.2 testing
releases. Select **Quit** in the tray and release held buttons first.

### Fixed

- Back and Forward now emit the standard Linux navigation buttons, including
  when assigned to the DPI controls (#11, #12). New two-button profiles use
  front = Forward and rear = Back. Saved profiles retain their assignments.
  [Wheel tilt on passthrough](docs/navigation-and-wheel-tilt.md) scrolls
  horizontally on supported axes in software mode.
- The installer checks for a running GUI before upgrading and reports the
  final service state after a failed prerequisite change. Release builds test
  the packaged DKMS wrapper. It accepts `LLVM=1` on Clang kernels (#10).
  Updating the AppImage alone does not replace an older driver.
- When USB detects the mouse or receiver but OpenRazer has no match, the
  Device tab now identifies the transport and links to
  [diagnostic steps](docs/troubleshooting.md#usb-detected-but-no-openrazer-match)
  (#15). Ubuntu users can build matching packages with the explicit fix3 pin.

### Also new since v0.5.1

- Experimental [non-systemd desktop sessions](docs/non-systemd.md) with
  `--service-manager session` (#8), comma and period bindings, a tray charging
  indicator and protection against startup loops when disk space runs out.
- An explicitly opt-in local OpenRazer build on eligible Arch/CachyOS systems
  with user systemd, including a repair offer for a matching managed backend
  missing active-kernel DKMS modules.

### Hardware and upgrade notes

- Use only Naga V3 Pro wired `1532:00E7` or HyperSpeed `1532:00E8`, one
  transport at a time. Dock pairing and Bluetooth are not supported.
  Do not run the GUI or service as root.
- [OpenRazer is a separate prerequisite](docs/release-notes.md#required-openrazer).
  The CI baseline is `Rainexn0b/openrazer` branch `naga-v3-pro-compat`,
  commit `6af8abdce9fae433e53ac187615263b43a54e525`. Arch packages
  `3.12.1.pr2904.fix3-1` are not attached to this app-only release.
  The local build resolves the compatible branch at install time. Other
  distributions and session mode require manual backend setup.
- After backend changes, reboot and verify the loaded driver, daemon and
  Python client before testing input. No new physical hardware or Devuan
  validation is claimed for this release.

## [0.6.2] - 2026-12-06

This opt-in testing prerelease addresses the v0.6.1 Clang-DKMS install failure.
See [GitHub releases](https://github.com/Rainexn0b/naga-control/releases) for
publication status. Stable and the published v0.6.0/v0.6.1 releases are unchanged.

### Fixed

- Accepts vendor DKMS's optional `LLVM=1` argument for Clang kernels; the
  v0.6.1 wrapper rejected it and prevented module compilation.
- The pre-stop compile gate uses the exact validated OpenRazer source and
  active-kernel build tree. It now follows `CONFIG_CC_IS_CLANG` and passes
  `LLVM=1` to compile the `driver` target with the Clang/LLVM toolchain.
- On managed exact Arch/CachyOS installs, offers a default-no, same-source
  repair only when active-kernel DKMS is unambiguously missing, including a
  stale module-index entry that names absent files. A healthy matching install
  remains unchanged.

### Known Limitations

- This testing prerelease uses the appimage-only profile: only
  `Naga-Control-x86_64.AppImage` and its `.sha256` sidecar; stable and v0.6.0
  assets and behavior remain unchanged. Its managed backend path is explicitly
  opt-in on exact Arch/CachyOS identities with pacman and the systemd user
  manager. The `6af8abdce9fae433e53ac187615263b43a54e525` CI baseline is from
  `Rainexn0b/openrazer`, branch `naga-v3-pro-compat`; Arch packages
  `3.12.1.pr2904.fix3-1` are not attached to this app-only release.
- Only Naga V3 Pro wired `1532:00E7` or HyperSpeed `1532:00E8`, one transport
  at a time, is supported. Do not run the GUI or service as root. Dock pairing
  and automatic transport priority are out of scope.
- There is no automatic restart, retry, or rollback. After a completed package
  transaction, reboot and verify fresh DKMS/module state for the current kernel
  and matching source stamps before physical testing, using one transport at a
  time. App verification is not hardware readiness; no physical test pass is
  claimed.

## [0.6.1] - 2026-12-06

This is an opt-in testing prerelease. See
[GitHub releases](https://github.com/Rainexn0b/naga-control/releases) for
publication status.

### Changed

- Uses the appimage-only release profile: the AppImage and its SHA-256 sidecar
  only (`Naga-Control-x86_64.AppImage` plus `.sha256`). Stable releases and
  v0.6.0 retain their shipped assets and behavior.
- Adds an explicitly opt-in Arch/pacman local OpenRazer build path for exact
  Arch, Arch Linux, and CachyOS identities with the systemd user manager; the
  session-manager route remains app-only with a manual backend. The CI baseline
  is `6af8abdce9fae433e53ac187615263b43a54e525` from fork
  `Rainexn0b/openrazer`, branch `naga-v3-pro-compat`; Arch packages
  `3.12.1.pr2904.fix3-1` are not attached to this app-only release. The exact
  current branch head is resolved at install and need not equal the CI baseline.
- App-only and unverified-image messages are shortened; app-only status still
  identifies unchanged backend packages and does not imply hardware readiness.
  Existing AppImage verification and pre-stop validation safeguards remain in
  force.

### Known Limitations

- The optional backend path requires an interactive default-no consent, builds
  as the user with already-installed tools and kernel headers, validates before
  stopping Naga, and uses one reviewed pacman transaction. Under the normal
  app-only path, unsupported hosts, manual/partial/mixed/unknown backends,
  disabled opt-in, or declined consent leave OpenRazer unchanged; there is no
  forced downgrade or live daemon/module restart.
- Reboot/re-login, installed source/kernel/DKMS checks, and physical validation
  remain necessary. A prior verified package set is useful if available, but
  this pilot does not require one and provides no automatic backend rollback or
  rollback guarantee. Stop on failed package verification, retain evidence, and
  inspect before proceeding.
- Only Naga V3 Pro wired `1532:00E7` or HyperSpeed `1532:00E8`, one transport at
  a time, is supported; dual attachment is a conflict. Do not run the GUI or
  service as root. Dock pairing and automatic transport priority are out of
  scope.

## [0.6.0] - 2026-12-05

v0.6.x is an opt-in prerelease train; v0.7.0 is the next planned stable release.

### Added

- Button editing and recording now support comma and period keys, including
  chords. PR #14 and the follow-up complete punctuation handling; shifted comma
  and period recording is accepted only when the native scan matches the
  physical punctuation key, so unrelated `<`/`>` keys are not misidentified.
- The tray icon shows a lightning badge while the mouse is charging, without
  covering the battery percentage. The badge clears when charging is no longer
  reported or the device becomes unavailable.
- Carries forward the experimental non-systemd session mode from the unpublished
  v0.5.2 candidate. It remains experimental; no general non-systemd or Devuan
  certification is claimed.

### Changed

- The explicitly opt-in Arch/pacman OpenRazer cohort is pinned to commit
  `6af8abdce9fae433e53ac187615263b43a54e525` from fork
  `Rainexn0b/openrazer`, branch `naga-v3-pro-compat`, package version
  `3.12.1.pr2904.fix3-1`. The full SHA, not the package version string,
  identifies this source: a different source revision has also used the same
  fix3 version label. Do not substitute its packages or treat the version
  string alone as proof of the pin.
- Dock-pairing work on the phased source branch is excluded. This prerelease
  adds no Dock pairing and no automatic transport or receiver priority.

### Fixed

- AppImage startup reuses matching OpenRazer package-cache links without writes.
  Cache preparation failures now report exit status 75 before bundled Python
  starts; the packaged user service does not retry that status and limits other
  failures to three starts per five minutes with ten seconds between retries.
  This prevents persistent-failure mount storms while preserving
  `KillMode=mixed` shutdown ordering. Existing published AppImages and installed
  units are unchanged until upgraded.

### Known Limitations

- Only Razer Naga V3 Pro wired `1532:00E7` and HyperSpeed `1532:00E8` are
  supported, one transport at a time. Dual attachment is a conflict; the
  application does not choose a preferred transport. Do not run the GUI or
  service as root.
- The fix3 OpenRazer pin is an explicit opt-in Arch/pacman route. Arch/CachyOS
  is the designated route for full installer testing of this prerelease. For
  other distributions this test cohort is app-only or requires a manually
  provisioned matching backend; the existing automated native installer remains
  on fix2 and is not wired to this new pin. No installer or hardware acceptance
  is claimed here. The matching kernel module, daemon, Python client, udev
  rules, and metadata are required; no released upstream baseline replaces this
  custom build.
- v0.6.x is prerelease/opt-in only. Dock pairing, automatic priority, and
  unattended OpenRazer replacement are out of scope.

## [0.5.2] - 2026-10-22

This candidate prepares source-only non-systemd session support for attended
validation; no portable artifact, Devuan install, or hardware certification is
claimed. It needs a matching new build/release; older published AppImages such
as v0.5.1 lack the session integration. See
[non-systemd sessions](docs/non-systemd.md) and
[GitHub releases](https://github.com/Rainexn0b/naga-control/releases) for
current publication status.

### Added

- Candidate source-only non-systemd session support (needs a matching new
  build/release; older published AppImages such as v0.5.1 lack it): managed
  installer `--service-manager auto|systemd|session` (default `auto`,
  usable user systemd preferred on fresh installs, persisted mode wins,
  legacy missing mode means `systemd`, explicit mode change refused);
  unprivileged session process with direct session D-Bus activation plus
  service login entry `org.nagacontrol.Service.desktop`, no user unit and
  no root boot service; canonical `~/.local/share/naga-control/service-manager`
  and `session-service.sh status|start|stop|restart` controls with GUI
  restart branching and no fallback on malformed mode/missing helper; safe
  `PrepareShutdown`/`Exit` lifecycle on `org.nagacontrol.Service1` with the
  existing seven methods unchanged; install/update/removal fence with
  owned blocker and `ReloadConfig` before clean stop. Session mode needs a
  shared live session D-Bus, unchanged FUSE2/x86_64, verified seat ACLs,
  and manual matching OpenRazer with no automatic backend offer. Session
  D-Bus use requires the desktop-provided `DBUS_SESSION_BUS_ADDRESS` and
  fails closed before `dbus-send` on unset/empty/autolaunch; session
  removal keeps private unique recovery state files with logged paths for
  manual recovery, while trusted rollback v1 stays the original 4 files in
  both modes. No
  Devuan/hardware certification is claimed. See `docs/non-systemd.md`.

### Changed

- Fresh installs prefer a usable user systemd manager and otherwise use
  `session` when a live session D-Bus is available; a persisted mode wins over
  `auto`, legacy missing mode means `systemd`, and an explicit mode change is
  refused with manual-migration guidance. The GUI restart control branches on
  the canonical mode file with no fallback to the other manager. Architecture,
  installation, desktop-startup, development, and troubleshooting docs now
  distinguish systemd and session paths, including the `dbus-send` snapshot form
  and helper-owned metadata.

### Fixed

- Session D-Bus checks fail closed before `dbus-send` on unset/empty/autolaunch
  with no private-bus workaround; malformed mode files and missing helpers are
  reported with no fallback. Session removal preserves private unique recovery
  copies and fences on uncertain failure with logged paths for manual recovery;
  trusted rollback v1 stays the original 4 files in both modes.

### Known Limitations

- Requires the custom OpenRazer baseline at `26b0eeb5ed70d638fa3528851adcd5e58369a7f5` (fork `Rainexn0b/openrazer`, branch `naga-v3-pro-compat`, Arch packages `3.12.1.pr2904.fix2-1` attached to this release); no released upstream minimum replaces it. Use compatible kernel module, daemon, Python client, udev rules, and metadata. The temporary Arch prerequisite bridge is explicitly opt-in; source pinning is not an indefinite security freeze.
- Only Razer Naga V3 Pro wired `1532:00E7` and HyperSpeed `1532:00E8` are supported, one transport at a time. Bluetooth and other devices are excluded.
- Do not run the GUI or service as root.
- Session mode is experimental source-only, pending portable artifact checks and attended Devuan validation; no verified Devuan or general non-systemd claim is made. It needs a live session D-Bus shared with the GUI and OpenRazer, unchanged FUSE2/x86_64, verified seat ACLs, and manual matching OpenRazer with no automatic backend offer. There is no root SysV init or bootstrap service start, no crash-restart guarantee, and install success is not physical readiness.
- Evidence for this candidate is source validation only (fake suites); no portable artifact, Devuan install, or hardware pass is claimed. Attended Devuan handoff items remain pending; see `docs/non-systemd.md` and hardware validation for scope.

## [0.5.1] - 2026-10-17

This release adds an optional tray login-startup checkbox and a confirmed
Naga-only background-service restart to the GUI, records the key-recorder
coverage committed since v0.5.0, hardens evdev removal and reader-failure
handling, and extends build validation to the native installer helpers.
Owner HyperSpeed manual checks covered startup, receiver reconnect, UI
restart, and Shift+Tab/keypad recording; see hardware validation for scope
and limits.

### Added

- Committed installs keep one verified rollback after commit: the newest
  verified pair is retained and older verified pairs plus all owned
  quarantines are removed; failed installs still preserve recovery files
  and unsafe or unknown operator files are never automatically removed.
- Normal installation on eligible Arch/pacman and exact named Ubuntu/Debian,
  Fedora, and openSUSE hosts with an entirely absent OpenRazer backend now offers
  consented first-install setup of the pinned cohort `3.12.1.pr2904.fix2-1` from
  `26b0eeb5ed70d638fa3528851adcd5e58369a7f5` via local native builds (Arch uses
  prebuilt release assets; named Deb/RPM hosts build local unsigned
  `openrazer-*-local` packages from the same pinned source) with sudo/package/group
  and reboot/re-login implications; declining, EOF, or no TTY stays app-only with
  hardware prerequisites reported as not ready. Existing, partial, manual, or unknown
  backends are never automatically replaced, and native routes stay first-install only
  even when explicit. `NAGA_CONTROL_INSTALL_OPENRAZER` unset offers when entirely
  absent; `=1` is explicit opt-in; `=0` skips even with `--install-openrazer`; any
  other value is an error;
  explicit `--install-openrazer` selects the distro helper
  (`scripts/install_openrazer.sh` or `scripts/install_openrazer_native.sh`;
  Arch keeps a reviewed reinstall path). Other hosts use the manual matching-source route. Published v0.5
  scripts/body are unchanged.
- Eligible Arch/pacman pinned OpenRazer opt-in now offers missing `dkms`
  separately before helper preflight/Naga stop: present `dkms` needs no extra
  prompt; absent `dkms` needs a terminal default-no consent for interactive
  `sudo pacman -S --needed dkms` (DKMS only, pacman's prompts remain, no
  `--noconfirm`, no base-devel/headers/clang or kernel upgrades). Decline, EOF,
  non-TTY, pacman failure, or still-missing aborts before stop with Naga
  unchanged (pacman failures may leave partial package changes with no package
  rollback). `=0`, declined offer, present/partial/unknown backends, and
  native/ineligible routes never prompt DKMS; other preflight gates stay manual.
- Device > Application now offers an optional `Start Naga Control at login (tray)`
  checkbox, default off. It manages only the user-owned XDG autostart file
  `org.nagacontrol.NagaControl.desktop` (absolute `XDG_CONFIG_HOME/autostart`
  else `~/.config/autostart`, owned marker, mode 0600, atomic replace);
  foreign files, symlinks, and directories are never overwritten. The launcher
  is the stable current location (`$APPIMAGE gui --start-hidden` for AppImage
  runs, `sys.executable -m naga_control.gui.app --start-hidden` for source
  runs); `naga-control-gui --start-hidden` stays hidden only when the tray is
  available and otherwise shows the window so the app is never stranded.
  Background mapping-service enablement is unchanged.
- Device > Application now offers a confirmed `Restart background service`
  control that restarts only `naga-control.service` via the fixed command
  `systemctl --user restart naga-control.service`; OpenRazer is never restarted.
  Confirmation defaults to No and declining does nothing. Restart is refused
  while a profile, settings, or scroll apply is in flight (and applies refuse
  while a restart is pending) with drafts preserved and editing disabled;
  timeout or unverified cleanup reports outcome uncertain and never claims
  success. No new IPC method is added.

### Changed

- OpenRazer branch tracking now uses `naga-v3-pro-compat` (formerly
  `test-pr-2904-edualb`) for the active baseline and `naga-v3-pro-legacy`
  (formerly `add-razer-naga-v3-pro-support`) for the earlier custom baseline.
  The active source is tagged `naga-v3-pro-compat-v1`; its full commit pin
  `26b0eeb5ed70d638fa3528851adcd5e58369a7f5` and package version
  `3.12.1.pr2904.fix2-1` are unchanged. Historical release entries retain the
  names used at publication; this rename claims no new hardware validation.
- Build validation now includes `scripts/install_openrazer_native.sh` and
  `scripts/distro_report.sh` in ShellCheck and requires the eight native
  builder modules plus the native builder README in repo validation, with
  fake-only tests asserting each entry. No package upgrades, no new release
  binaries, and no release-asset layout change; installers are not bundled in
  the AppImage.

### Fixed

- Missing OpenRazer now reports an explicit prerequisite error instead of a
  generic mode error. The Device tab shows a setup notice and installation-guide
  button, distinguishes missing clients from broken or incompatible imports,
  and explains that the AppImage does not install OpenRazer. No automatic
  installation or new hardware acceptance is implied.
- Main bootstrap and checkout installer upgrades now replace an unverified
  previous image with the strictly verified new image instead of failing
  the old verification gate, holding the old bytes as a private
  unverified quarantine until the committed success (then automatically
  removed with other owned quarantines, never a trusted rollback or
  automatic resume).
  Only a failed replacement with an unverified previous image leaves Naga
  stopped and disabled for manual repair; verified rollback and resume
  behavior is unchanged.
- Buttons key handling committed since v0.5.0 (`e081598`/`ea84670`, refs #5/#7):
  recording shifted digit-row symbols resolves to the base key while Shift is
  held (for example Ctrl+Shift+8 arriving as `Key_Asterisk` records `8` with
  Shift retained; symbols without an emittable base, or pressed without Shift,
  still fail closed); Shift+Tab records as `tab` without losing focus to Qt
  traversal via an application event filter active only while recording;
  numeric-keypad keys record and emit with their own `kp_0`-`kp_9`, `kp_plus`,
  `kp_minus`, `kp_asterisk`, `kp_slash`, `kp_enter`, and `kp_dot` identity
  mapped to the real `KEY_KP*` codes instead of collapsing onto main-row tokens
  or failing; a complete modifier chord typed under `key` becomes `key_combo`
  with the selector kept in sync and literal `[`, `]`, `=`, `-` normalized to
  token names, and rejected input reports the row, value, and accepted syntax.
  Owner manual verification on HyperSpeed confirmed Shift+Tab recording
  without focus loss and keypad keys recording with correct Cancel/no Apply
  behavior; see hardware validation. This is owner-desktop HyperSpeed only,
  not full transport or distro certification.
- Single-instance reuse and Plasma taskbar identity shipped in v0.4.0 (`77adc9b`)
  were verified on the owner desktop with no new GUI patch in 0.5.1: a second
  launch reuses/restores the existing visible, minimized, or tray-hidden window
  with no second service client, and Plasma groups the app under Naga Control
  rather than `python3`. This verification is owner-desktop only and claims no
  new fix, no reporter-distro acceptance, and no general focus guarantee.
- Physically removed evdev nodes no longer latch recovery: `ungrab` ignores only
  `ENODEV` as disconnected input and the descriptor is still closed; other
  ungrab/close errors propagate unchanged and the close flag is set only after
  successful `device.close`. An owner-observed HyperSpeed receiver port move
  recovered eventually without restart after the fix; this proves eventual
  autonomous reconnect recovery by manual observation, not instantaneous or
  within-30-seconds latency, and claims no historical trigger.
- Any unexpected reader end (raised error, read-result error, clean end-of-file,
  unexpected cancel) is now a once-only session failure: the failing reader
  cleans up first, the session fences the worker synchronously before sibling
  and global teardown, releases held outputs, and stops through one owned
  shielded barrier. Intentional stop and startup rollback are not failures.
  Forwarder and source cleanup attempt every release despite one ordinary
  `Exception`, cache the first such failure with exact identity, and keep the
  session unsafe until operator recovery; ordinary errors with clean cleanup
  still autorecover through the existing poll path. Failure warnings carry only
  a fixed `00`/`01`/`02` interface, outcome `EOF`/`cancel`/`error`, class, and
  exact builtin `int` errno `1..4095`, with no identifiers, paths, or `eventN`.
- Evdev async readiness is now adapter-owned: one `loop.add_reader`
  registration per source whose callback only signals an owned guarded event
  while the reading coroutine performs the existing nonblocking `device.read`
  itself, with exactly one active iterator, no task per event, and no retained
  upstream futures. Detach retires with the stored fd/loop token before close,
  stays idempotent, ignores stale callbacks, never removes a fresh registration
  after fd reuse, wakes explicit close without manufacturing `EBADF`, rejects
  concurrent readers, and preserves the first detach identity with exact cause
  while keeping the primary read result or cancellation. Lazy `EAGAIN` rearms
  without busy loop or EOF; other errors keep identity. This avoids the
  cancelled lazy-callback `EBADF`/`InvalidStateError` race without vendoring
  the dependency or swallowing genuine `EBADF`. Owner manual verification on
  HyperSpeed covered normal startup and receiver-port reconnect with F17
  holds/releases plus pointer, click, scroll, and move and no
  `InvalidStateError`/`EBADF` burst; exact latency was not measured. Natural
  idle/wake remains open; no historical cause is claimed.
- Uninstall now removes only the owned GUI login-startup autostart entry
  (`org.nagacontrol.NagaControl.desktop` under absolute
  `XDG_CONFIG_HOME/autostart` else `~/.config/autostart`, `Type=Application`
  plus `X-NagaControl-Owned=true` in `[Desktop Entry]`), independent of
  `--purge-config`; profiles follow the existing preserve-unless-purge policy.
  Foreign files, symlinks, directories, and unsafe entries are preserved, the
  autostart directory and other apps are never removed, and an uncleanable
  owned entry reports incomplete without claiming success.

### Known Limitations

- Requires the custom OpenRazer baseline at `26b0eeb5ed70d638fa3528851adcd5e58369a7f5` (fork `Rainexn0b/openrazer`, branch `naga-v3-pro-compat`, Arch packages `3.12.1.pr2904.fix2-1` attached to this release); no released upstream minimum replaces it. Use compatible kernel module, daemon, Python client, udev rules, and metadata. The temporary Arch prerequisite bridge is explicitly opt-in; source pinning is not an indefinite security freeze.
- Only Razer Naga V3 Pro wired `1532:00E7` and HyperSpeed `1532:00E8` are supported, one transport at a time. Bluetooth and other devices are excluded.
- Do not run the GUI or service as root.
- Firmware/driver mode handoff stays UI-gated: held-output ordering, natural
  wireless sleep/wake, recovery from a real device-mode drift, exact reconnect
  latency, and representative distro install/upgrade/uninstall checks remain
  unverified. Wired 6- and 2-button plate signatures remain uncaptured and are
  not enabled. Manual AppImage extraction remains launch-only, not a managed
  FUSEless installation. The static gate plus Ubuntu 22.04 baseline and 24.04
  userspace launch checks do not certify installer, distro, desktop, or hardware
  support; native package builds prove build only, not live install, DKMS,
  Secure Boot, or runtime.
- Evidence for this release is fake suites plus owner-observed HyperSpeed
  manual startup, receiver reconnect, UI restart, and Shift+Tab/keypad checks;
  exact reconnect latency was not measured and no instant or 30-second latency
  is claimed. Natural idle/wake, held-output ordering beyond the checked holds,
  wired alternate-plate signatures, representative distro install/upgrade/
  uninstall, and portable certification remain open.

## [0.5.0] - 2026-10-10

This release improves installer portability, GUI profile/mode clarity,
button key handling and mapping artwork clarity, and release-pipeline safety.

### Added

- Read-only **Device mode** tray status distinguishes requested mode, observed
  hardware mode and software-remapping readiness, including offline and errors.
  Physical firmware/driver switching remains blocked pending interactive safety
  validation; this clarification does not enable it.
- Releases now include CI-built pinned OpenRazer Arch packages
  (driver-dkms/daemon/Python client from fork commit `26b0eeb5...`) plus a
  sha256 sidecar, installable as one pacman transaction.
- OpenRazer replacement is explicitly opt-in: the installer validates the
  release's pinned Arch packages before one interactive sudo pacman transaction;
  other distributions keep the manual matching-source procedure.
- Installer portability diagnostics check the actual capability first: a
  PATH-robust `ldconfig` lookup for an x86_64 `libfuse.so.2` cache entry, a
  usable `/dev/fuse` character device, and kernel FUSE support. Exact
  per-release manual package references live in the README and troubleshooting
  guide; the ordinary app-only path never installs distro dependencies and never
  guesses a package name from branding or `ID_LIKE` (the explicit Arch
  OpenRazer helper remains the only opt-in package path).
- Checkout-only `scripts/distro_report.sh` gives read-only offline distro
  advice with no network, device access, prompts, or filesystem changes and no
  host Python requirement. It parses `os-release` as data, reports reviewed
  manual FUSE2 rows only for Ubuntu 22.04, Ubuntu 24.04, and Arch, and stays a
  diagnostic: it is not installer integration, eligibility, or a support
  certificate, and it never checks prerequisite presence.
- Controlled portable build: `buildpython/steps/appimage/` pins an
  Ubuntu 22.04 (glibc 2.35) x86_64 toolchain with CPython 3.12.15
  (`Dockerfile.portable` plus `portable-build.sh`), alongside a finished static
  audit of the AppImage outer runtime and extracted bundled ELF/provider
  closure (inspection only, nothing executed). The static gate runs before any
  bundled execution or staging and keeps the private parent directory with
  fail-closed checks; the gate plus Ubuntu 22.04 baseline and 24.04 userspace
  checks are verified, which does not certify installer, distro, desktop, or
  hardware support.
- Interpreter-free safe uninstaller `scripts/uninstall.sh` needs no AppImage
  and no host Python. It reuses the stable per-user install lock, verifies HOME
  ownership and symlink safety, removes only known installer-owned files,
  refuses unsafe state with files retained, keeps profiles unless
  `--purge-config` is passed, retains OpenRazer packages/group/daemon, and
  still asks consent for udev rule removal.

### Changed

- Device > Software profiles now owns the single profile dropdown with
  New/Rename/Delete, an authoritative active indicator, and explicit Activate;
  the header shows only the mouse title. Dropdown selection edits the selected
  profile (stable IDs disambiguate duplicates) while Buttons/Settings/Power
  follow the active profile; per-profile plate drafts survive selection changes
  with concise pending feedback. The tray shows a bold disabled **Software
  controls** header with **Active software profile** plus **Scroll wheel**
  directly under it (no Software controls submenu), then read-only native
  behavior under Onboard / firmware with Device mode independently
  discoverable; software actions stay greyed and blocked unless driver mode is
  verified, and the closed gate reads **Switch mode (safety validation
  required)**, distinguishing software-mode readiness from switching safety.
  Requested policy, observed hardware mode,
  and remapping readiness are shown separately using existing snapshots; this
  presentation clarification opens no hardware gate and claims no new hardware
  validation.
- Profile selectors now say **Active software profile** and show names plus IDs;
  **Software profiles** management explains selection for editing versus activation.
  These are Naga Control saved profiles, not onboard slots. Device mode uses
  **Software / driver** and **Onboard / firmware**, separately from scroll mode.
- The project license changes from MIT to GPL-2.0-only to match OpenRazer,
  which the project uses for all hardware operations.
- AppImage staging trims unused Qt QML/SQL/WebEngine/tools and known static
  SDK files in AppDir staging only; required platforms, image, TLS/ICU, NumPy
  runtime, and metadata/licenses are retained. The gate keeps the singular GNU
  `contains 1 entry` parse fix, trusts only the limited baseline
  libc/loader/libm/libresolv identities as PRIVATE while bundled payload
  PRIVATE entries still reject, treats safe `$ORIGIN` separators
  as-is, and stages 24.04 smoke extraction under same-uid owned 0700 paths;
  sources and the local venv are unchanged.
- Checkout installer safety: exact-tag AppImage checksum verification before
  execution, replacement, service stop, or sudo; read-only desktop/FUSE/tool
  preflight; stable per-user install lock; private staging with atomic
  replacement; consent-based Naga-only upgrades with verified image/tag
  rollback pairs; and deferred activation without `--now`. App-only completion
  means a running service, not hardware readiness. Ordinary installation stays
  app-only and never offers or modifies OpenRazer; the experimental Arch helper
  remains a separate exact-pin opt-in cohort with isolated `/usr/bin/python3`
  checks, active-kernel preflight, and reboot/re-login activation.

### Fixed

- Buttons key handling now agrees across recorder, editor, and virtual-keyboard
  output: Shift+Tab records as `tab`, bracket keys record as `left_brace` and
  `right_brace`, literal `[`, `]`, `=`, `-` normalize to token names, a complete
  modifier chord typed under `key` becomes `key_combo` with the selector kept in
  sync, and rejected input reports the row, value, and accepted syntax.
  Unemittable tokens are rejected at save and load time instead of failing the
  remapping session on first press.
- Buttons mapping artwork downscales with smooth filtering instead of aliased
  nearest-neighbor sampling.
- The user service now signals the main process first during graceful shutdown,
  keeping the AppImage's FUSE filesystem alive until Python exits. Previously,
  stopping the whole control group could remove image-backed library pages
  during native cleanup and cause SIGBUS.
- Installer FUSE errors no longer assume `ldconfig` is on PATH and no longer
  guess per-release package names; missing-library, runtime, and kernel
  failures report the SONAME/capability check plus the README and
  troubleshooting references.
- Profile activation and tray scroll requests now gate on verified
  software/driver mode, reachability, and pending apply state, rechecking after
  confirmation and at deferred execution. Blocked requests fail cleanly without
  false success, preserve all drafts, and reconcile tray checkmarks.
- Runtime teardown hardening: session, reader, and hardware-worker teardown
  retains ownership and joins through cancellation and close failures;
  generated-output cleanup attempts each held release independently; and
  provisional input/capture plus OpenRazer/D-Bus acquisitions roll back on
  failure instead of leaving partial state.
- The service reserves the public D-Bus name before startup and gates wire
  calls on readiness; failed startup closes the gate with an unavailable error
  rather than entering uninitialized providers.
- Diagnostics preserve CLI failures while redacting identifier and I/O error
  payloads, lifecycle failures report without identifier payloads, and failed
  scroll reads invalidate cached state with bounded battery conversion so no
  stale readback is reported.
- Test-suite CI compatibility: Python 3.12-safe annotations avoid a runtime
  `CoroutineType` subscription, and offscreen Qt widget teardown uses
  deterministic close/deleteLater with strict deletion verification. This
  covers the test suite only and changes no product behavior.
- The controlled portable-build toolchain installs the `file` utility, so
  AppImage assembly no longer fails with `file command is missing`. The
  finished-artifact static gate leaves the extraction staging child absent for
  the trusted extractor while keeping the private parent directory and
  fail-closed checks.
- Bracket keys now record, normalize in the editor, and emit through the
  virtual keyboard as `left_brace`/`right_brace` with explicit
  `KEY_LEFTBRACE`/`KEY_RIGHTBRACE` aliases (#3).
- Qt `Key_Backtab` now records as `tab`, so Shift+Tab-family chords capture
  correctly (#4).
- Manually typed modifier chords under the `key` action now infer
  `key_combo`, sync the action selector on edit completion, and normalize
  literal keys (`=`, `-`, `[`, `]`); rejected input reports the offending
  row, value, and accepted syntax (#5).
- The domain now owns `OUTPUT_KEY_TOKENS` and rejects unemittable key tokens
  at construction (editor, TOML, IPC), so a saved-but-unusable binding can
  no longer tear down the remapping session on first press (#6).
- Recording shifted digit-row symbols (for example Ctrl+Shift+8 arriving as
  `Key_Asterisk`) now resolves to the base key instead of reporting an
  Unsupported key (#5).
- Recording no longer loses Shift+Tab alone to Qt focus traversal: the
  recorder installs an application event filter while active, which consumes
  key events before the window layer's traversal decision (#7).
- Numeric-keypad keys now record and emit with their own identity (`kp_0`-
  `kp_9`, `kp_plus`, `kp_minus`, `kp_asterisk`, `kp_slash`, `kp_enter`,
  `kp_dot`, mapped to the real `KEY_KP*` codes) instead of collapsing onto
  main-row tokens or failing (#7).

### Known Limitations

- Requires the custom OpenRazer baseline at
  `26b0eeb5ed70d638fa3528851adcd5e58369a7f5`
  (fork `Rainexn0b/openrazer`, branch `test-pr-2904-edualb`, Arch packages
  `3.12.1.pr2904.fix2-1` attached to this release); no released upstream
  minimum replaces it. Use compatible kernel module, daemon, Python client,
  udev rules, and metadata. The temporary Arch prerequisite bridge is
  explicitly opt-in; source pinning is not an indefinite security freeze.
- Only Razer Naga V3 Pro wired `1532:00E7` and HyperSpeed `1532:00E8` are
  supported, one transport at a time. Bluetooth and other devices are excluded.
- Do not run the GUI or service as root.
- Exact-pin natural idle/wake, held-output handoff, and interactive
  firmware/driver mode-switch checks remain unverified; firmware mode is not
  for daily use and the tray switch stays unavailable.
- Wired 6- and 2-button plate signatures remain uncaptured and are not enabled.
- Manual AppImage extraction remains launch-only; it is not a managed FUSEless
  installation.
- Representative distro install, upgrade, and uninstall checks are not
  verified; the static gate plus Ubuntu 22.04 baseline and 24.04 userspace
  launch checks are verified but do not certify installer, distro, desktop,
  or hardware support.

## [0.4.0] - 2026-10-05

This release adds direct key recording, cleaner button artwork, lighting color
editing, and profile/scroll tray shortcuts.

### Added

- The Buttons tab can record a key or shortcut without requiring manual token
  syntax. Direct entry remains available, and native Linux key information
  distinguishes right- and left-side modifiers when Qt provides it.
- A second GUI launch now activates the existing window, including when it is
  hidden in the tray or minimized, without creating a second service client.
- Each lighting zone now has a color swatch and hue/saturation wheel with a
  separate value control. The manual RGB field remains available for precise
  entry. Colors are staged per zone and only written on Apply Settings.
- The system tray now includes an Active profile submenu. It shows the
  service-selected profile and uses the same unsaved-edit confirmation as the
  window header before switching profiles.
- The tray's Scroll wheel submenu can change the active profile's saved scroll
  mode, acceleration, and Smart Reel settings. It distinguishes desired values
  from observed hardware status and displays scroll-related write failures.
- Experimental service-wide firmware/driver mode policy in configuration, with
  OpenRazer mode readback, fail-open input handoff, and desired/observed mode
  status. Software mode remains the default; no tray mode switch is exposed.

### Fixed

- KDE Plasma/Wayland can match the running GUI to its desktop launcher instead
  of treating a source launch as a generic `python3` window.
- The Buttons list and artwork use the same natural button-number order, with
  click regions matched to the aligned mask, preview, and sidecar assets.
- Buttons-tab action and binding editors now require a direct click before
  mouse-wheel gestures can change their values. Unarmed gestures scroll the
  binding list instead, and leaving the editor resets wheel editing.
- Profile switches only report success after readback confirms the new active
  profile; tray entries refresh when profiles are changed by another client.
- A rejected profile switch or tray scroll write no longer discards confirmed
  drafts. A successful tray scroll change reconciles only the Scroll editor,
  preserving unrelated Settings edits.
- An older background configuration refresh cannot overwrite a newer saved
  revision in the GUI.
- Remapping session teardown now closes grabbed readers even when their read
  tasks are cancelled before their first event-loop turn.

### Known Limitations

- The mode policy's held-output and wireless wake hardware checks remain
  inconclusive. Do not rely on firmware-mode persistence for daily use or
  enable a tray switch before those checks are complete.
- Wired 6- and 2-button signatures remain uncaptured, so those wired plate
  layouts are not enabled. Attached-plate selection remains manual.

## [0.3.0] - 2026-10-03

This release brings a simpler control panel, safer editing, and manual update
checks with pre-release support.

### Added

- A shared active-profile selector above all three tabs, with confirmation
  before discarding unsaved edits when switching profiles or deleting the
  active profile.
- One **Apply Settings** action for DPI stages, polling rate, scroll mode,
  acceleration, Smart Reel, and lighting. These edits are submitted as one
  revision-checked configuration update; this does not make separate OpenRazer
  hardware writes transactional.
- Explicit **Discard changes** actions for button bindings, Settings, and power
  drafts.
- Manual update checking under **Device > Updates**, showing the installed
  version, latest stable release, and latest prerelease. A persistent
  **Include pre-releases** preference selects the comparison channel, with
  proper version ordering rather than text or publication-date ordering.
  This is a version checker, not an automatic installer.
- A root changelog as the release-note source. The release workflow extracts
  only the tagged version's section for GitHub release notes and
  classifies future prerelease tags as prereleases, rather than publishing the
  entire release history for every tag.
- README screenshots showing Device, Buttons, and Settings.

### Changed

- Consolidated the seven-page GUI into **Device**, **Buttons**, and
  **Settings**. Device groups connection and battery status, power controls,
  profiles, and updates; Settings groups sensitivity, polling, scrolling, and
  lighting.
- Replaced grouped binding sections with a compact, flat numbered list matching
  illustration regions 1 through 30. Primary clicks and the wheel remain
  clearly marked as passthrough rather than editable bindings.
- Updated the mapping illustration with exact clickable polygon regions for
  the mouse and all three side plates. Every supported plate's bindings can
  be edited without first selecting that plate as attached.
- Moved the manual attached-plate selector to **Device > Profiles**, with an
  explicit **Apply plate** action for the selected profile. Editing an inactive
  plate's bindings does not change the plate used for input translation.
- Made forms more compact and responsive, with two-column sections that stack
  at narrow widths, screen-aware opening size, bounded field widths, and more
  room for the mapping artwork. Detailed service diagnostics are collapsible.
- Reduced the default launch width and height by 25% while preserving the
  window's aspect ratio and screen-aware sizing.
- Refresh observed hardware state through the service every 30 seconds,
  including battery and DPI, even while the window is hidden. This change was
  added after 0.2.0; GUI snapshot polling is separate from hardware reads.
- Reduced the tray battery overlay to text only, without the opaque background
  patch.

### Fixed

- Corrected physical side-plate numbering: the 12-button plate runs
  column-by-column from bottom to top, from 1 at bottom-left to 12 at top-right;
  the 6-button plate runs 1 through 3 left-to-right on top, then 4 through 6
  right-to-left below.
- Keep unsaved button, Settings, power, and plate drafts across unrelated saves,
  status refreshes, stale-revision responses, and remote configuration changes.
  Retained editor drafts stay associated with their original profile and show
  a warning when the service's active profile changes.
- Returning edits to their original values clears the dirty state and reloads
  the latest active profile, so the next Apply cannot target an obsolete draft.
- Freeze the profile selector and editors immediately during asynchronous
  profile switching, restoring them only after completion reaches the GUI.
  Unrelated notifications cannot re-enable editing during the switch.
- Anchor queued configuration writes to the revision used to build their
  document, so a later model refresh cannot silently bypass stale-write checks.
- Cancel pending GUI worker tasks cleanly on exit. A stalled update request
  runs in a daemon thread and cannot keep the application alive after quitting.
- Install application icon directories with world-readable traversal
  permissions so desktop environments can resolve the installed icons.
- Support repeat asset uploads to an existing GitHub release. New releases
  remain drafts until both the AppImage and its checksum have been uploaded.
- Keep older stable-release retries from replacing a newer release as GitHub's
  latest download, and use tag-pinned documentation links in release notes.

### Known Limitations

- The custom OpenRazer prerequisite is unchanged:
  `add-razer-naga-v3-pro-support` at
  `2416bfebf0175db6aae519a450f55fe9eba255e9`.
- Only Razer Naga V3 Pro wired `1532:00E7` and HyperSpeed `1532:00E8` are
  supported, one transport at a time. Bluetooth and other Razer devices are
  outside this scope.
- Do not run the GUI or service as root.
- Plate selection remains manual; making all plate bindings editable is not
  automatic plate detection. Wired 6- and 2-button signatures remain uncaptured
  and are not enabled in the wired translation table.
- Primary clicks and wheel scrolling are passthrough, not newly remappable
  controls. The 6- and 2-button plates are unlit by design.
- This release scope does not claim new hardware validation. Existing results
  and remaining checks are recorded in
  [Hardware Validation](docs/hardware-validation.md), including plate removal
  while held and broader passthrough coverage.

## [0.2.0] - 2026-09-29

[Published as v0.2.0](https://github.com/Rainexn0b/naga-control/releases/tag/v0.2.0).
Carries the cumulative functionality and fixes published in 0.1.4.

### Added

- System tray integration with a battery percentage overlay,
  status/transport/charging tooltip, click-to-toggle, and close-to-tray.
- An interactive Buttons-page illustration: clicking a highlighted control
  jumps to its binding row, with current-binding hover text and attached-plate
  availability cues.
- Application icons for the desktop entry and KDE start menu, installed in
  hicolor sizes 64 through 512 by `--install`.

### Fixed

- Bundled the unpublished 0.1.5 AppImage fix: expose only the host's OpenRazer
  Python package through an isolated symlink directory, avoiding host
  site-packages shadowing the bundled `evdev` build.

### Known Limitations

- The published notes describe the hardware-validated remapping milestone:
  F13/F14 change DPI stages, held F17 emits LEFTALT down/up, and teardown removes
  virtual devices and releases grabs. Earlier validation fixes and settings
  support are cumulative, not all newly introduced by the 0.2.0 tag.
- The custom OpenRazer baseline and device/plate limits remain unchanged. See
  [Hardware Validation](docs/hardware-validation.md) for dated evidence rather
  than treating the original release's remaining-work summary as current.

## [0.1.4] - 2026-09-28

[Published as v0.1.4](https://github.com/Rainexn0b/naga-control/releases/tag/v0.1.4).
First published release; includes the cumulative work previously labeled
0.1.0 through 0.1.3, which were not separately published releases.

### Added

- A Linux control panel exclusively for Razer Naga V3 Pro wired `1532:00E7`
  and HyperSpeed `1532:00E8`, using OpenRazer for hardware operations.
- Keyboard-key, held-modifier, key-combination, mouse-button, device-action,
  disabled, and passthrough bindings, with manual profiles and side-plate
  selection. The 12-button plate has translation tables for both transports;
  the 6- and 2-button tables are HyperSpeed-only.
- Hardware-backed DPI stages and X/Y settings, polling rate, scroll modes,
  acceleration, Smart Reel, idle timeout, low-battery threshold, and three
  lighting zones.
- Calibration passthrough that adopts observed DPI stages and scroll settings
  into the active profile.
- An unprivileged session D-Bus service with revision-checked configuration
  writes and a PySide6 GUI for overview, buttons, DPI, scroll, lighting, power,
  and profiles. Mappings continue without an open GUI.
- AppImage packaging and SHA-256 sidecars, a one-line installer,
  and host integration install/uninstall support.

### Fixed

- Start the AppImage service command correctly instead of exiting immediately
  without the service entrypoint's `__main__` guard.
- Bundle `dbus-python` so the AppImage can use the host's OpenRazer client.
- Sanitize `PYTHONHOME`, `PYTHONPATH`, and `LD_LIBRARY_PATH` for the host
  OpenRazer probe, and put the OpenRazer package's parent directory on
  `PYTHONPATH` so `import openrazer` succeeds.
- Refresh the installed AppImage when the resolved release version changes.
- Accept OpenRazer `dbus.Int32` device identifiers, translate numeric scroll
  modes correctly, and suppress physical repeats for held modifier mappings.

### Known Limitations

- Requires the custom OpenRazer baseline at
  `2416bfebf0175db6aae519a450f55fe9eba255e9`; no released upstream minimum
  replaces this prerequisite.
- Driver mode `3:0` is required for mapped events and can silently regress to
  `0:0` after idle, suppressing special-button and side-grid events until
  reasserted. Stale kernel pressed-state can block startup; physically tapping
  the affected control clears a lost release.
- Scroll acceleration and Smart Reel default to off. Automatic plate detection,
  wired alternate-plate mappings, and simultaneous wired/HyperSpeed attachment
  are not supported.
