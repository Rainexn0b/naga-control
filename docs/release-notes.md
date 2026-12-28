# Release Notes

The root [changelog.md](../changelog.md) is the authoritative versioned release
history. It contains Unreleased and the dated 0.6.3, 0.6.2, 0.6.1, 0.6.0, 0.5.2,
0.5.1, 0.5.0, 0.4.0, 0.3.0, 0.2.0, and 0.1.4 entries. See GitHub releases for
current publication status.
Release publishing extracts only the
matching version section via `scripts/prepare_release.py`, not this overview
or the entire changelog. The v0.5.1 and v0.5.0 GitHub bodies use their matching
`## [0.5.1]` and `## [0.5.0]` sections of the root changelog.

## v0.6.3 (stable)

Use the [stable command](../README.md#recommended-stable-release) for this
release. `--prerelease` can select an older build. The two downloads are the
x86_64 AppImage and its SHA-256 sidecar. Close the GUI with **Quit** in the
tray before updating; closing its window leaves the GUI running.

See [Required OpenRazer](#required-openrazer) for the optional Arch/CachyOS
build and the manual Ubuntu route. The AppImage does not include an OpenRazer
driver. [Session mode](non-systemd.md) supports desktops without a systemd
user manager. Use one wired or HyperSpeed transport at a time.

## v0.6.2 (testing prerelease)

See [GitHub releases](https://github.com/Rainexn0b/naga-control/releases) for
publication status. The generated body is the matching
[`## [0.6.2]` changelog section](../changelog.md#062---2026-12-06).

### Candidate scope and repair

- Root cause of the v0.6.1 Clang-DKMS install failure: vendor DKMS passed its
  optional `LLVM=1` argument to the packaged wrapper, which rejected it. The
  corrected wrapper accepts it, and the pre-stop compile check now tests the
  same argument for a Clang-configured kernel. It selects Clang mode from
  `CONFIG_CC_IS_CLANG=y` and invokes
  `make KERNELDIR="$kerneldir" LLVM=1 driver` (or without `LLVM=1` for GCC).
- On a managed exact Arch/CachyOS host with pacman and the systemd user
  manager only, the candidate offers default-no same-source repair when
  active-kernel DKMS is unambiguously missing, even when a stale module index
  names files that are absent. A healthy matching installation remains unchanged.
- The appimage-only prerelease profile has just
  `Naga-Control-x86_64.AppImage` and its `.sha256` sidecar. Stable releases and
  v0.6.0/v0.6.1 notes and behavior are unchanged. This candidate adds no Dock
  pairing or automatic transport priority.
- No automatic restart, retry, or rollback is provided. After a completed
  package transaction, reboot and verify fresh current-kernel DKMS/module state
  and matching source stamps before physical testing, one transport at a time.
  App verification is not hardware readiness; no physical test pass is claimed.

## v0.6.1 (testing prerelease)

See [GitHub releases](https://github.com/Rainexn0b/naga-control/releases) for
publication status. The generated release body is the matching
[`## [0.6.1]` changelog section](../changelog.md#061---2026-12-06).

### Candidate scope and assets

- v0.6.1 is an opt-in prerelease with only
  `Naga-Control-x86_64.AppImage` and its `.sha256` sidecar. Stable releases and
  v0.6.0 keep their shipped assets and behavior.
- The optional local OpenRazer setup is limited to Arch, Arch Linux, and CachyOS
  with pacman and the systemd user manager; session-manager installs remain
  app-only with a manual backend. Under the normal app-only path, other or
  unsupported hosts stay app-only. Only Naga V3 Pro wired `1532:00E7` or
  HyperSpeed `1532:00E8`, one transport at a time, is supported; dual attachment
  is a conflict. The GUI and service must not run as root. Dock pairing and
  automatic transport priority are out of scope.

### Optional local OpenRazer build

The CI package-build baseline is commit
`6af8abdce9fae433e53ac187615263b43a54e525` from fork
`Rainexn0b/openrazer`, branch `naga-v3-pro-compat`. This is not a claim that
the branch head at a later install is identical to the CI baseline. With
explicit opt-in on an eligible host, the installer resolves the exact current
branch commit at install time and checks it against that baseline and any
recognized compatible installed cohort before building.

The local build uses already-installed build tools and matching kernel headers;
it does not run a general system upgrade or promise to provision build
prerequisites. The pilot host already has its required tools and headers;
other hosts must verify their own prerequisites. Source building and package
validation happen unprivileged and before Naga is stopped. After validation,
the operator reviews one interactive pacman transaction; no forced downgrade
or unattended conflict acceptance is used. Failed package verification is a
stop condition. The normal command leaves manual, partial, mixed, or unknown
backends unchanged. It also stays app-only on unsupported hosts or when the
offer is disabled or declined. An explicit backend request still cannot
bypass a host or inventory check.

App-only and unverified-image messages are shortened: app-only status still
states that backend packages are unchanged and does not imply hardware
readiness. AppImage verification and pre-stop package validation safeguards
remain in force.

The backend path does not restart OpenRazer or reload a kernel module live.
After the package transaction, reboot and re-login, then inspect the installed
source stamps and package cohort, active-kernel DKMS/module status, system-Python
imports, and the user daemon before relying on the backend. Physical
capability/recovery and input validation remain required; no runtime or
hardware pass is claimed here.

A verified previous package set is useful to retain if available, but this
local-only pilot does not require previous package archives. There is no
automatic backend rollback or rollback guarantee. Preserve build/transaction
evidence; if package verification fails, stop and inspect before proceeding.

## v0.6.0 (testing prerelease)

v0.6.0 through v0.6.2 were opt-in prereleases. v0.6.3 starts stable delivery.
Prepare any release from CI-green GitHub `main`, and check
[GitHub releases](https://github.com/Rainexn0b/naga-control/releases) for
publication status. The matching `## [0.6.0]` section in
[changelog.md](../changelog.md) is the generated release body; this overview is
not the release body.

### Changes in 0.6.0 (candidate summary)

- Comma and period key bindings and chords, including shifted punctuation
  recording guarded by matching native scan codes (PR #14 and follow-up).
- The tray icon shows a lightning badge alongside the battery percentage while
  the mouse is charging.
- Carries forward experimental non-systemd session support from unpublished
  v0.5.2; it remains uncertified.
- AppImage cache preparation now fails with status 75 before bundled Python
  starts, and the user unit avoids retrying that failure while bounding other
  retries.

### Test-cohort limits and installation

- Only Naga V3 Pro wired `1532:00E7` or HyperSpeed `1532:00E8`, one transport at
  a time; dual attachment is a conflict, not an automatic transport choice.
  Never run the GUI or service as root.
- The explicitly opt-in Arch/pacman OpenRazer cohort is commit
  `6af8abdce9fae433e53ac187615263b43a54e525`
  (`3.12.1.pr2904.fix3-1`). The SHA identifies the source: a different source
  revision has used the same package version string, so version-only matching
  is insufficient. Arch/CachyOS is the designated route for full installer
  testing. For this test cohort, other distributions are app-only or require a
  manually provisioned matching backend; the existing native installer still
  targets fix2 and is not wired to this pin. This is not installer or hardware
  acceptance.
- The tag-pinned app installer command is:

  ```bash
  (umask 077; d=$(mktemp -d) && trap 'rm -rf "$d"' EXIT && trap 'exit 130' INT && trap 'exit 143' HUP TERM && curl -fsSL https://raw.githubusercontent.com/Rainexn0b/naga-control/v0.6.0/install.sh -o "$d/install.sh" && bash "$d/install.sh" --ref v0.6.0 --version v0.6.0)
  ```

  This does not opt into `--install-openrazer`, Dock pairing, or a live daemon
  restart. No privilege escalation is automatic. On eligible hosts the
  installer may make a separate consented OpenRazer offer; nothing is installed
  silently. Keep the Arch/pacman backend path explicit and interactive.
- Dock-pairing work from the phased source branch is excluded. No Dock pairing,
  automatic transport/receiver priority, or unattended pairing is included.

## v0.5.2 (candidate, pending artifact and attended validation)

Candidate v0.5.2 is prepared in source and changelog only, pending portable
artifact checks and attended Devuan/hardware validation. It is not published;
see [GitHub releases](https://github.com/Rainexn0b/naga-control/releases) for
current publication status. The candidate body would be the matching
`## [0.5.2]` section in [changelog.md](../changelog.md), extracted by
`scripts/prepare_release.py`. This overview is not the release body, and the
checkout installer notes below are not retroactive to already published tags.

### Changes in 0.5.2 (candidate summary)

- Non-systemd session support (source-only, experimental, pending attended
  Devuan validation): managed installer `--service-manager auto|systemd|session`
  (default `auto`, usable user systemd preferred on fresh installs, persisted
  mode wins, legacy missing mode means `systemd`, explicit mode change refused
  with manual-migration guidance); unprivileged session process with direct
  session D-Bus activation plus service login entry
  `org.nagacontrol.Service.desktop`, no user unit and no root boot service;
  canonical `~/.local/share/naga-control/service-manager` and
  `session-service.sh status|start|stop|restart` controls with GUI restart
  branching and no fallback on malformed mode/missing helper; safe
  `PrepareShutdown`/`Exit` lifecycle on `org.nagacontrol.Service1` with the
  existing seven methods unchanged; install/update/removal fence with owned
  blocker and `ReloadConfig` before clean stop.
- Fresh installs prefer systemd else explicit live bus; docs distinguish
  systemd/session paths, including the `dbus-send` snapshot form. No root SysV
  init or bootstrap service start is used.

### Known limits for 0.5.2 (candidate summary)

- Requires the custom OpenRazer baseline at
  `26b0eeb5ed70d638fa3528851adcd5e58369a7f5`
  (fork `Rainexn0b/openrazer`, branch `naga-v3-pro-compat`,
  `3.12.1.pr2904.fix2-1`); only `1532:00E7`/`1532:00E8` one transport at a
  time; do not run the GUI or service as root. See the matching changelog
  section for the full prerequisite and limitation list.
- Session mode is experimental, pending attended Devuan validation; no verified
  Devuan or general non-systemd claim is made. It needs a shared live session
  D-Bus, unchanged FUSE2/x86_64, verified seat ACLs, and manual matching
  OpenRazer with no automatic backend offer.
- Evidence is source validation only (fake suites); no portable artifact,
  Devuan install, or hardware pass is claimed. These notes will be reviewed
  after human checks by the primary.

## v0.5.1

The release body is the matching
`## [0.5.1]` section in [changelog.md](../changelog.md),
extracted by `scripts/prepare_release.py`. This overview is not the release
body, and the checkout installer notes below are not retroactive to already
published tags. See
[GitHub releases](https://github.com/Rainexn0b/naga-control/releases) for
current publication status.

### Changes in 0.5.1 (summary)

- GUI Application controls on Device: optional login-startup tray checkbox
  (user-owned XDG file, default off, mapping-service enablement unchanged,
  stable AppImage/source launcher, hidden fallback when no tray) and a
  confirmed Naga-only background-service restart (never OpenRazer, with
  draft-preserving pending guard and uncertain-outcome reporting).
- Key-recorder coverage committed since v0.5.0 (`e081598`/`ea84670`):
  shifted digit-row recording, Shift+Tab without focus theft, keypad
  `kp_*` identity with real `KEY_KP*` output, and key-chord agreement;
  owner manual verification on HyperSpeed confirmed Shift+Tab and keypad
  recording with correct Cancel/no Apply behavior. Owner-desktop
  verification of the v0.4.0 single-instance and Plasma identity fixes is
  noted with no new code.
- Input hardening: `ENODEV` on ungrab after close recovers cleanly with
  ordinary barriers intact; unexpected reader ends trigger once-only
  fail-open recovery with held-output release; true cleanup failures stay
  latched; adapter-owned async fd readiness avoids the cancelled
  lazy-callback race without vendoring or `EBADF` swallowing. Owner manual
  verification on HyperSpeed covered startup and receiver reconnect; natural
  idle/wake remains open and no historical cause is claimed.
- Build validation now covers the native installer and distro-report
  ShellCheck plus the required native payload; no package upgrades, no new
  release binaries, and no asset-layout change. The existing Unreleased
  installer items (verified-upgrade quarantine, one verified rollback,
  missing-OpenRazer diagnostics, absent-backend consented first-install,
  DKMS default-no, branch rename with exact SHA/version unchanged) move
  unchanged into `## [0.5.1]`. Source/tag helper fetch versus AppImage
  payload stays distinct; installers are not bundled in the image.

### Known limits for 0.5.1 (summary)

- Requires the custom OpenRazer baseline at
  `26b0eeb5ed70d638fa3528851adcd5e58369a7f5`
  (fork `Rainexn0b/openrazer`, branch `naga-v3-pro-compat`,
  `3.12.1.pr2904.fix2-1`); only `1532:00E7`/`1532:00E8` one transport at a
  time; do not run the GUI or service as root. See the matching changelog
  section for the full prerequisite and limitation list.
- Mode handoff stays UI-gated; natural idle/wake, exact reconnect latency,
  and representative distro install checks remain unverified. Evidence is
  fake suites plus owner-observed HyperSpeed manual startup, receiver
  reconnect, UI restart, and Shift+Tab/keypad checks (no instant/30s claim);
  exact latency was not measured.

## v0.5.0

The release body is the matching
`## [0.5.0]` section in [changelog.md](../changelog.md),
extracted by `scripts/prepare_release.py`. This overview is not the release
body, and the checkout installer notes below are not retroactive to already
published tags. See
[GitHub releases](https://github.com/Rainexn0b/naga-control/releases) for
current publication status. By user decision
the current codebase state is the new v0.5.0 canonical snapshot (`4f14ed3`,
includes key/chord, README, artwork, and all approved runtime fixes) and
further feature code is FROZEN until the image is published.

Validation-only receipt (canonical `4f14ed3`, 2026-10-10 UTC): source run `38050625614`
SUCCESS and validation-only run `38050625832`
(https://github.com/Rainexn0b/naga-control/actions/runs/38050625832) SUCCESS.
Metadata, OpenRazer build/metadata/cohort/imports/hashes, and full-profile
source checks passed; controlled Ubuntu 22.04 build plus static gate plus
22.04 baseline passed 12:12:17-12:15:50Z, 24.04 smoke passed 12:15:50-12:16:18Z,
one-image checksum staging passed 12:16:18Z, then upload passed. Publisher was
SKIPPED by dispatch design as of this run, so this receipt is not published;
the tag-only pipeline will validate/publish afterward under user auth. Finished
artifact `Naga-Control-0.5.0-x86_64.AppImage` is 123202040 bytes, squashFS
offset 944632, sha256
`57e4fa76520c5a75b08d98969d2ce4700f2d85ef51edb875f0adc53126febddf`; static gate
checked 208, providers checked, errors empty, baseline Ubuntu 22.04 / glibc
2.35 / x86_64. Baseline markers are `runtime-imports-ok`, `qt-offscreen-ok`,
`integration-payload-ok`, and `portable artifact verified`; 24.04 smoke covers
the same imports, version 0.5 metadata, offscreen QApplication plus GUI app
import only, CLI service/capture/integration `--help`, and temporary
integration assets, with no live hardware, root GUI/service, or device access.
Smoke staging uses same-uid owned 0700 paths. The validation receipt SHA is
not the published identity: a tagged rebuild may differ, so do not treat it as
published until the publisher and GitHub verify it. This overview claims no
full install, desktop, sudo, udev, service, or hardware validation, and no
support certification. A tagged build still runs the same pipeline CI.

Tag-run receipt (2026-10-10 UTC, `9789f54`, run `38054026464`): build, static gate
(208 objects), 22.04 baseline, 24.04 smoke, staging, and upload PASS; publisher
FAILED on draft tag lookup. Empty draft `408962506` has no assets and no published
binaries; tag endpoint 404s while ID lookup works. User-approved recovery is retag
of ONLY the unpublished tag after the ID fix and green CI, then rerun all CI via
the tag; feature code stays frozen and the v0.5.0 body from the root changelog stays
unchanged. See [GitHub releases](https://github.com/Rainexn0b/naga-control/releases)
for status; v0.4 remains latest public. Env probe blocker (UID 1000, missing private
bus, exit 1) is not an installer pass; hardware gates stay open with tray disabled.

### Historical run receipts (labelled history)

On source `7e59003`: source run `38044500620` SUCCESS; validation-only run
`38044500744`
(https://github.com/Rainexn0b/naga-control/actions/runs/38044500744) passed the
controlled Ubuntu 22.04 build plus the finished-artifact static gate (208
objects) and the 22.04 baseline userspace checks, then FAILED at the Ubuntu
24.04 smoke step with `runuser: failed to execute /work/squashfs-root/AppRun:
Permission denied`. Staging and upload were unreached and publication was
skipped by dispatch design.

On source `8bf093c`: source run `38043242149` SUCCESS and validation-only run
`38043242656`
(https://github.com/Rainexn0b/naga-control/actions/runs/38043242656) observed
the first real static pass plus 22.04 baseline pass, with 24.04 FAILED without
recorded diagnostic output; the later `7e59003` rerun exposed the
permission-denied cause. Those pre-canonical passes do not certify the
canonical payload.

On committed `7661eb4`, validation-only run `38040471477`
(https://github.com/Rainexn0b/naga-control/actions/runs/38040471477)
passed AppImage assembly but the static finished-artifact gate FAILED after
auditing 208 objects with 70 missing normal desktop runtime dependency
errors; the 22.04 baseline and 24.04 smoke checks, staging, and upload were
not reached, and publication was skipped by dispatch design. The bounded
validation-image plus trusted-baseline fix was reviewed at that time; later
canonical validation passed the static gate plus 22.04 baseline and 24.04
smoke on `4f14ed3`.

### Changes in 0.5.0

- GUI profile and mode clarity: Device > Software profiles owns the single
  dropdown with explicit Activate; selectors distinguish editing selection from
  activation and show names plus IDs; the tray shows a bold disabled
  **Software controls** header with **Active software profile** plus
  **Scroll wheel** directly under it (no Software controls submenu), then
  read-only Onboard / firmware status and an independently discoverable
  read-only Device mode. Requested policy, observed mode, and remapping
  readiness stay separate; software mutations require verified driver mode.
  The closed gate reads **Switch mode (safety validation required)** and
  firmware/driver switching stays blocked pending interactive held-output,
  wake, failure, and reconnect checks.
- Installer portability: PATH-robust `ldconfig` discovery, x86_64
  `libfuse.so.2` capability checks with exact per-release manual references,
  `/dev/fuse` and kernel FUSE gates, and an interpreter-free safely locked
  uninstaller. Source safety keeps checksums before execution, read-only
  preflight, stable locks, private staging with atomic replacement,
  consent-based Naga-only upgrades with verified rollback pairs, and deferred
  activation. Ordinary installs stay app-only; the experimental OpenRazer path
  stays a separate exact-pin Arch-only opt-in cohort at
  `26b0eeb5ed70d638fa3528851adcd5e58369a7f5` (`3.12.1.pr2904.fix2-1`).
- Portability target and staging: strict gate floor stays Ubuntu 22.04 /
  glibc 2.35 on x86_64 with CPython 3.12.15 and unpinned PySide6 `>=6.8,<7`;
  no ABI floor raise, pin change, or gate skip is claimed. AppImage staging
  trims unused Qt QML/SQL/WebEngine/tools and known static SDK files in AppDir
  staging only (589 native objects and 269670904 bytes in the earlier untrimmed
  real run against 208 objects and 123202040 bytes in the trimmed real run,
  including the canonical `4f14ed3` validation); a tagged rebuild may differ.
  The stable gate keeps the singular GNU `contains 1 entry` parse fix, trusts
  libm and libresolv baseline entries as PRIVATE only while bundled payload
  entries still reject, and treats safe `$ORIGIN` separators as-is.
- Button key handling (canonical): recorder maps Shift+Tab to `tab` and bracket
  keys to `left_brace`/`right_brace` with modifiers preserved; the editor
  normalizes literal `[`, `]`, `=`, `-` to token names, infers `key_combo` when
  a complete modifier chord is completed under `key`, keeps the action selector
  in sync, and reports the offending row, value, and accepted syntax; the
  domain owns the single output vocabulary and rejects unemittable tokens at
  save and load time; the virtual keyboard emits the same tokens.
- Buttons mapping artwork (canonical): the 1448px preview downscales with
  smooth pixmap filtering instead of aliased nearest-neighbor sampling.
- Runtime robustness: teardown retains ownership and joins through cancellation
  and close failures, held-output cleanup attempts each release independently,
  provisional input/capture and OpenRazer/D-Bus acquisitions roll back, the
  D-Bus name is reserved before startup with a readiness gate, diagnostics
  redact identifiers, and failed scroll/power reads never report stale values.
  No new hardware acceptance is claimed.
- Checkout-only `scripts/distro_report.sh` remains a read-only offline
  diagnostic, not installer integration and not a support certificate.
- Test-suite CI compatibility: Python 3.12-safe annotations and deterministic
  offscreen Qt widget teardown with strict deletion verification. Test-only
  improvement; no product behavior change.

### Known limits for 0.5.0

- Exact-pin natural idle/wake, held-output handoff, and interactive mode-switch
  tests are unverified; wired 6- and 2-button signatures remain uncaptured.
- Manual extraction is launch-only, not managed FUSEless installation.
- Representative Debian, Fedora, Arch, openSUSE, and derivative install,
  upgrade, and remove paths are unverified despite fake successes and package
  references; no full Ubuntu install, desktop, sudo, udev, service, or hardware
  pass is claimed. The read-only `bwrap --unshare-all /usr/bin/true` presence
  probe (exit 0) is not installer acceptance, and a throwaway HOME alone is
  unsafe without isolated HOME, user units, bus, sudo, and udev context.
- The static gate plus Ubuntu 22.04 baseline and 24.04 userspace launch checks
  are verified; the validation-only run staged/uploaded candidate assets. See
  [GitHub releases](https://github.com/Rainexn0b/naga-control/releases) for
  publication status. No full install, desktop, sudo, udev, service, or
  hardware pass is claimed.
- Safety pins and the exact-pin OpenRazer cohort are unchanged; see the
  matching changelog section for the full prerequisite and limitation list.

## Checkout installer safety

The current checkout installer adds exact-tag AppImage checksum verification,
read-only desktop/FUSE/tool preflight, a stable per-user install lock, private
staging and atomic replacement, consent-based Naga-only upgrades, and verified
image/tag rollback pairs. These changes are **not retroactive** to installer
scripts at already published tags. The README points to GitHub releases for
current publication status with matched script/ref/version selection, not a
claim that a future tag has been published.

The new installer rejects older releases missing the canonical AppImage
`.sha256` sidecar; it never falls back to unverified bytes. HTTPS sidecars are
corruption checks, not signatures or independent authentication. App-only
completion distinguishes a running service (not hardware readiness) from
staged udev/OpenRazer prerequisites. Backups preserve the previous verified
AppImage and installed tag, not packages/system state or application profiles.
Read [installer recovery](troubleshooting.md#installer-upgrades-and-rollback)
before upgrading; a partial opt-in transaction leaves Naga stopped.

## Required OpenRazer

**v0.6.3:** The Naga V3 Pro must be visible to OpenRazer on the same desktop
session bus. `lsusb` can see a receiver without the driver or daemon recognizing
the mouse. Use a compatible driver, daemon, Python client and udev rules from
one build. The CI baseline is `Rainexn0b/openrazer` at
`6af8abdce9fae433e53ac187615263b43a54e525` (`3.12.1.pr2904.fix3-1`).
Check the source stamps: different commits have used that package version.
Upstream [PR #2904](https://github.com/openrazer/openrazer/pull/2904) was
still open on 2026-12-28.

**Arch/CachyOS with user systemd:** The [optional local build](#optional-local-openrazer-build)
resolves the current compatible fork commit at install time. It can differ
from the CI baseline. The installer can also offer the [active-kernel
repair](#candidate-scope-and-repair) for a matching managed installation.
An old `fix2` installation needs a reviewed migration; it is never silently
replaced. Keep all three old archives and hashes for rollback, and follow the
[Arch recipe](../buildpython/openrazer_packages/README.md) for a manual build.

**Ubuntu/Debian:** Package setup is manual. The legacy first-install helper
targets fix2 and refuses this release. To build the three matching local
packages, use a clean v0.6.3 Naga Control checkout on the target host. You
need Git, make, dpkg-dev, system Python 3.10+ and python3-setuptools. Run
as your desktop user from the checkout root:

```bash
(
  set -eu
  source_dir=$(mktemp -d)
  output=$(mktemp -d)
  git -C "$source_dir" init
  git -C "$source_dir" fetch --depth=1 https://github.com/Rainexn0b/openrazer.git 6af8abdce9fae433e53ac187615263b43a54e525
  git -C "$source_dir" checkout --detach FETCH_HEAD
  /usr/bin/python3 -B -m buildpython.openrazer_native --family debian \
    --pin buildpython/openrazer_packages/pin.conf --source "$source_dir" --output "$output"
  cd "$output"
  sha256sum --strict --check openrazer-native-packages.sha256
  printf 'Review packages in %s; source checkout: %s\n' "$output" "$source_dir"
)
```

The [Ubuntu 24.04 CI build](https://github.com/Rainexn0b/naga-control/actions/runs/52265587105/job/161629693296)
passed the package audits and checksum checks for all three packages.
This covers building only. Before installing, review `native-build.json`,
dependencies and conflicts, preserve your existing packages, and ensure DKMS,
matching kernel headers and toolchain are available. Quit the GUI and stop
the mapping service before a backend change. Review all three local packages
together in your package manager. Do not mix them with distribution packages
or force conflicts. Verify DKMS for the running kernel, group membership
(`openrazer`) and signing policy, reboot, then check the user daemon and
[service snapshot](installation.md#install-and-update). A successful build
does not establish module loading, device detection or physical input.

**Other distributions:** See the [manual build notes](#other-distributions-manual-matching-source-native-build).

### Historical v0.5.x and v0.6.0 packaging

The prebuilt Arch and automated fix2 native installation instructions below
describe earlier release paths. They do not apply to the v0.6.3 AppImage.

Earlier v0.5.x candidate documentation below records the then-current custom
baseline at commit
`26b0eeb5ed70d638fa3528851adcd5e58369a7f5` (fork branch
`naga-v3-pro-compat`, source tag
[`naga-v3-pro-compat-v1`](https://github.com/Rainexn0b/openrazer/tree/naga-v3-pro-compat-v1)),
packaged as `3.12.1.pr2904.fix2-1`. No released
upstream OpenRazer minimum replaces this baseline. The kernel module, daemon,
Python client, udev rules, and metadata must come from a compatible build; a
daemon version string alone is not proof of support.

The branch was formerly `test-pr-2904-edualb`; the earlier custom baseline is
retained as `naga-v3-pro-legacy` (formerly `add-razer-naga-v3-pro-support`).
The source tag labels this exact OpenRazer baseline, not a Naga Control release.
The full commit pin and package versions are unchanged; use the SHA rather than
a moving branch tip for builds. Historical release entries retain their original
branch names. See [Integration Findings](integration-findings.md#openrazer-baseline)
for the branch mapping and earlier baseline evidence.

Release packaging provides an optional set of three experimental Arch packages
(`openrazer-driver-dkms-local`, `openrazer-daemon-local`, and
`python-openrazer-local`) and `openrazer-arch-packages.sha256`. Older releases
may lack these assets or the helper, and no published Deb/RPM assets or signatures
are introduced. Ordinary installation on main/checkouts offers consented first-install
setup only when the backend is entirely absent on eligible Arch/pacman hosts and on
exact named Ubuntu/Debian/Fedora/openSUSE hosts via local native builds from the same
pinned source; existing, partial, manual, or unknown backends are left unchanged and
other hosts stay app-only. `NAGA_CONTROL_INSTALL_OPENRAZER` unset offers when
entirely absent; `=1` is explicit opt-in; `=0` skips even with `--install-openrazer`;
any other value is an error. Native routes
are first-install only even when explicit; only Arch keeps a reviewed explicit reinstall
path. Explicit opt-in
to a release lacking prerequisites fails visibly; it does not report success.
Published v0.5 scripts/body are immutable; the new default applies to main/checkouts only.

### Experimental Arch/pacman installer

This path requires Linux x86_64 Arch-compatible pacman packaging, `bash`, `curl`, `/usr/bin/python3`,
`bsdtar` (libarchive), `sha256sum`, `sudo`, `flock` (util-linux), and a working
user systemd/session D-Bus (`systemctl`, `busctl`). Opt-in checks their read-only
status before its package downloads/changes. The data parser requires host Python 3.9+ even before
package minor compatibility is checked.
The daemon/client packages declare the builder's Python minor bounds (for
example `python>=3.14` and `python<3.15`). The helper rejects other host minors
**before sudo**, using the isolated system interpreter `/usr/bin/python3 -I -B`
for inventory, data parsing, and minor checks. An activated virtualenv or PATH
`python` alias cannot alter acceptance. This is narrow experimental support,
not a compatibility promise for every Arch derivative. Never use these packages or pacman
instructions on Debian, Fedora, or another packaging system.

From a checkout, a read-only inventory needs no network, device access, or
running daemon:

```bash
bash scripts/install_openrazer.sh --check
```

The helper's default is the same read-only inventory. Consistent exact source
stamps and package versions are labeled `KNOWN PINNED COHORT`; older fix1,
partial, mixed, upstream, and unstamped builds are `UNVERIFIED`, not declared
unsupported. Host import **discoverability** is reported separately. A PID in
source files, a daemon version, or a successful import is not runtime support.
The app's actual capabilities and recovery checks remain authoritative.

The separate `bash scripts/install_openrazer.sh --preflight` mode checks install
environment prerequisites read-only: Python minimum, active-kernel headers/build
metadata/tools and user systemd/session D-Bus. It needs no terminal and makes no
network calls, lock/state writes, group/package changes or unit configuration.
It takes precedence over install flags/`=1`; `=0` remains a hard skip and invalid
environment values remain errors. Default/`--check` inventory is unchanged and
has no install-environment gate. Preflight is not release manifest/Python-minor
validation, DKMS success, or hardware acceptance; actual install repeats the gates.

For an explicitly permitted replacement, first close the GUI and coordinate
stopping Naga and other OpenRazer clients. Save a version list and **all three
previous package archives** outside disposable caches before replacing them:

```bash
pacman -Q | grep -E '^(openrazer-|python-openrazer)' > openrazer-before.txt
# Copy the matching previous driver/daemon/client archives from your package
# cache or build output to a backup directory; abort if rollback is unavailable.
bash scripts/install_openrazer.sh --version <release-tag> --install
```

Alternatively `./install.sh --version <release-tag> --install-openrazer`
from a reviewed checkout verifies the AppImage and obtains the local or tagged helper,
runs its read-only `--preflight`, then obtains consent to stop an active Naga
service before the actual package install and app execution/activation.
Missing helper downloads, failed install-environment preflight, or older helpers
without `--preflight` make opt-in fail closed before stopping Naga, with no unchecked fallback.
Only explicit opt-in requires this helper support; app-only/older bootstrap
operation remains independent of the optional helper. Setting
`NAGA_CONTROL_INSTALL_OPENRAZER=1` opts in but does **not** bypass confirmation.
`=0` overrides install flags as a hard skip; any other set value is invalid.
Standalone `--check` stays read-only even with install flags or explicit opt-in.
Standalone `--yes` opts in and skips **only** the helper's summary confirmation,
never pacman's conflict/replacement prompts. Group addition requires separate
consent (`--add-openrazer-group` or its separate terminal prompt) and uses the
actual `id -un` user, not inherited `$USER`. A fresh login is required for new
group membership.

The entire sidecar is validated before using its filenames: exactly three
canonical sha256sum rows, one safe basename per role, one pinned version.
All three checksums, archive `.PKGINFO` names/versions/architecture, required
`.BUILDINFO`, exact driver-to-daemon-to-client dependency links, embedded source
stamps, and system Python bounds must agree. All archive paths must be safe and
unique after optional `./` and directory-suffix normalization. Daemon/client
payloads must include their actual Python package `__init__.py` at the declared
minor's `usr/lib/python<minor>/site-packages/`, with no other-minor site-packages
payloads. Selection uses the sidecar, not API asset order;
unused older assets on the release cannot be selected accidentally. The expected
five-field source repo/SHA/branch/pkgver/pkgrel pin comes from the
**same release tag's**
`buildpython/openrazer_packages/pin.conf`, parsed only as data and checked against
the fixed authorized repo/SHA/version baseline. All five fields are required
and checked against the canonical safe data grammar. A future canonical pin
update requires deliberate review/update of the installer's fixed baseline
guard; changing only `pin.conf` will not permit an unreviewed new cohort.
Neither fetched shell configuration nor package contents are executed during validation.

Hashes detect corruption and manifest mismatch; they do **not** authenticate
the publisher independently of the GitHub/tag trust boundary. Source stamps
and metadata assert build provenance, not a reproducible-build or signed-source
proof. Review the tagged recipe, CI evidence, and source pin before trusting
packages. Package installation itself runs normal privileged pacman hooks.

The only replacement operation is one visible interactive
`sudo pacman -U <driver-archive> <daemon-archive> <client-archive>`.
Explicit opt-in deliberately reinstalls **all three**, even if the version and
source stamp already match: same-version archives can differ in recipe metadata,
DKMS wrapper, or builder Python minor. No skip flag is used; pacman's own
transaction/replacement prompts remain visible and interactive.
No blind removal, forced overwrite, dependency bypass, or unattended conflict
acceptance is used. Read the transaction and cancel if it would remove unrelated
software. The helper does not save rollback archives for you. Roll back with
one equivalent `pacman -U` transaction containing the **three backed-up
matching archives**, reviewing conflicts again, then reboot and verify. Keep the
saved version list and logs; a failed hook/transaction requires inventory before
any activation, not an assumption that everything rolled back.

Install matching headers for **each intended kernel**, DKMS, and that kernel's
required toolchain before proceeding. The new helper checks only the **active
kernel** (`uname -r`): readable build tree, Makefile and `.config`, `cc`, `make`,
and `dkms`; `CONFIG_CC_IS_CLANG=y` additionally requires `clang`, `ld.lld`,
`llvm-ar`, `llvm-nm`, `llvm-objcopy`, `llvm-objdump`, `llvm-readelf`, and
`llvm-strip` (Arch: `base-devel dkms`, matching headers, and `clang llvm lld`).
Preflight only discovers metadata/tools; it never compiles or probes devices.
It does not cover other installed kernels, guess derivative-specific header
package names, check Secure Boot signing, or guarantee DKMS hook success.
Supply all other intended kernels' headers/toolchains yourself and inspect
pacman's DKMS hook output and native DKMS status/logs. `--check`/default inventory
does not require these build prerequisites.

On eligible Arch/pacman pinned opt-in (explicit `--install-openrazer`/`=1` or
an accepted absent-backend offer), a missing `dkms` executable now has a
separate default-no terminal consent for interactive
`sudo pacman -S --needed dkms` before helper `--preflight` and before any Naga
stop (DKMS only, pacman's prompts remain, no `--noconfirm`, no
base-devel/headers/clang or kernel upgrades; no hardware acceptance). Present
`dkms` needs no extra prompt. Decline, EOF, non-TTY, pacman failure, or
still-missing aborts before stop with Naga unchanged; pacman failures may leave
partial package changes with no package rollback. `=0`, a declined offer,
present/partial/unknown backends, and native/ineligible routes never prompt
DKMS. Other active-kernel headers/toolchain gates stay manual and read-only.

The helper configures only `systemctl --user daemon-reload` and
`systemctl --user enable openrazer-daemon.service`, never a system daemon or a
live restart. Configuration failure exits nonzero even after packages install.
The app opt-in path also enables Naga **without `--now`**. The new app installer
stops active Naga only with consent; GUI/OpenRazer processes and loaded modules
are never killed or restarted. Reboot is the conservative
driver/daemon activation; re-login refreshes group/session permissions. Do not
restart the new daemon against an old loaded module. Reloading udev rules alone
does not prove permissions on existing nodes.

### Local native installer (Ubuntu/Debian, Fedora, openSUSE)

This route covers only exact named Ubuntu/Debian with apt/dpkg, Fedora with
dnf/rpm, and openSUSE Leap/TW with zypper/rpm, using system Python >= 3.10.
Leap 15.6 default 3.6 is not ready and is never replaced automatically. Manager
or `ID_LIKE` alone never proves binary compatibility: Mint, RHEL, SLES, and
unknown-ID derivatives get no automated native install; Arch-compatible
derivatives keep the existing conditional Arch path. Other hosts stay app-only
and continue generically when capabilities are present. Backend system-Python
need is separate from the bundled Naga Python 3.12; the broad AppImage distro
range and this narrow backend matrix are different, with no universal Linux claim.
Arch prebuilt assets and their System Python 3.14 cohort are unchanged.

The offer runs only when the backend is confidently entirely absent: successful
DB lookup plus system-Python path-finder absence of root/client/daemon modules
plus no OpenRazer daemon launcher. Existing, partial, manual, or unknown backends
stay app-only with no automatic replacement. Native install is first-install only,
even when explicit; an existing or partial backend needs operator manual migration
to a matching cohort, not a one-command reinstall. Only Arch keeps a reviewed
explicit reinstall path. Decline, EOF, or no TTY stays app-only with a success
report that hardware prerequisites are not ready. `--install-openrazer` selects
the distro helper; `NAGA_CONTROL_INSTALL_OPENRAZER` unset offers when entirely
absent; `=1` is explicit opt-in; `=0` skips even with `--install-openrazer`;
any other value is an error.

Local packages are built on the host OS for its target minor from an exact fresh
clean pinned GIT checkout at `26b0eeb5ed70d638fa3528851adcd5e58369a7f5`
(branch `naga-v3-pro-compat`, tag `naga-v3-pro-compat-v1`,
`3.12.1.pr2904.fix2-1`), as three local roles `openrazer-driver-dkms-local`,
`openrazer-daemon-local`, and `python-openrazer-local`. No published Deb/RPM
assets or signatures are introduced; local checksums are corruption checks, not
signed-release authentication. Distro version, cohort, or daemon version alone
never proves mouse capability; actual OpenRazer, runtime, and hardware checks in
[Hardware Validation](hardware-validation.md) stay authoritative.

OS prerequisites, group consent, and package-manager prompts stay separate.
Prerequisite and local-package transactions are separately previewed/consented;
group addition has separate consent. The summary plans active-kernel headers/build
tools and shows the cohort; headers are installed only if missing, and the manager
can no-op already-installed runtime (no kernel upgrade, external repos, module
autoload, old-backend removal, or Secure Boot key changes). Source building stays
unprivileged. Native `--yes` skips only the summary, never prerequisite/package/group
prompts; avoid automation. Preflight runs before any Naga stop; a running GUI must
quit and a graceful Naga-only stop needs consent (`--restart-service` keeps its
app-only meaning). No automatic app stop happens until opt-in. Opt-in success or
failure leaves Naga stopped with deferred activation and never enables user daemon
units with `--now`, starts daemons, restarts modules, or activates on unsafe failure.
Partial prerequisite/package failure needs manual inventory; profiles are left
alone and system packages have no automatic rollback. Naga uninstall retains
OpenRazer.

From a checkout, read-only inventory and environment plan need no network,
device, daemon, or session-owner access:

```bash
bash scripts/install_openrazer_native.sh --family debian --check
bash scripts/install_openrazer_native.sh --family debian --preflight
```

`--check` is backend inventory; `--preflight` is only an environment plan, not
proof of first-install replacement. `--install` repeats first-only detection
before any change. Outer `install.sh --ref` or `NAGA_CONTROL_BOOTSTRAP_REF`
selects the Naga helper/builder source; standalone helper uses `--code-ref`,
and `--version` only selects the AppImage release tag separately (native packages
stay on the fixed OpenRazer SHA/cohort). If no backend is present, retry the
compact normal command or add `--install-openrazer`; with `=0` the result stays
app-only. The helper reads no hardware, system daemon, or session owner.

Bootstrap and pinning: with no `--version`, the installer resolves the latest
published AppImage release separately from the code checkout. Default `main`
bootstrap/help plus native builder scripts are trusted HTTPS code; the native
helper/builder source follows the effective `--ref` or
`NAGA_CONTROL_BOOTSTRAP_REF` by fetching the resolved full Naga source commit
when remote (not AppImage v0.5.0 release assets, which have no native payload).
`main` claims no reproducibility; a local checkout runs its local helper/builder.
Historical published scripts are unchanged. For reproducible native code, fetch the
outer bootstrap from the full Naga code commit containing the change and pass `--ref`
for that same full code SHA, plus `--version` for the published AppImage tag
separately; published v0.5 has no native helper/builder. The Arch prebuilt path still uses
the selected AppImage release; published v0.5 tag/body/assets stay immutable
history. Externally fetched code runs only with consent and claims no
SLSA/signed-native proof.

Native package builds passed rootless from pinned source
`26b0eeb5ed70d638fa3528851adcd5e58369a7f5` (`3.12.1.pr2904.fix2-1`); no OpenRazer
install, DKMS compile/load, service, GUI, device, or hardware run:

| Environment | Python | Native build |
| --- | --- | --- |
| Ubuntu 22.04.5 | 3.10.12 (dpkg-deb 1.21.1) | PASS |
| Fedora 44 | 3.14.8 (RPM 6.0.2) | PASS |
| openSUSE TW 20261009 | 3.13.15 (RPM 4.20.1) | PASS |

This proves native package build only, not live install, kernel/DKMS, Secure Boot,
runtime, or blanket distro certification. Named Debian and Leap were not smoked;
the table records the exact three tested environments. Debian uses concrete
`dbus-user-session`; SUSE `python3-*` names are evidenced only on TW, not on Leap
with default 3.6.

### Verification, upgrades, and removal

After reboot/re-login, repeat `--check` and an actual host import check:

```bash
/usr/bin/python3 -I -B -c 'import openrazer.client; import openrazer_daemon; print("imports OK")'
systemctl --user status openrazer-daemon.service
journalctl --user -u openrazer-daemon.service -b
```

These do not prove hardware recovery. With one transport only, no held mouse
keys, and the precautions in [Hardware Validation](hardware-validation.md),
verify the app's runtime capabilities/status, F13/F14 DPI-stage actions, and
held F17-to-LEFTALT down/up. Then perform an **interactive** natural idle/wake
and reconnect/recovery check on this exact pin. Fix2's idle/wake gate is still
open; the [recurrence recovery](binding-recurrence-2026-10-06.md) is not a
natural sleep/wake pass. Do not run opt-in hardware tests unattended.

Review upgrades as a complete matching package cohort and repeat Python/module
activation and recovery checks. Do not indefinitely freeze security updates via
`IgnorePkg`; re-evaluate the custom baseline as upstream and host Python/kernel
change. Naga uninstall retains OpenRazer packages, its group membership, and
its user daemon; dependency removal is a separate operator decision using native
package management. Migrate back to an upstream **matching driver/daemon/client
set** only after its released capabilities and recovery behavior for `00E7` and
`00E8` have been validated. A version bump or PID listing alone is insufficient.

### Other distributions: manual matching-source native build

For v0.6.3, use the [Ubuntu instructions](#required-openrazer) above for
Debian-family packages. For other distributions, including Fedora and openSUSE,
start with the same fix3 source.
Obtain your distribution's OpenRazer source-package recipe and adapt **all**
components to the same immutable source. Start with this concrete source and
unprivileged staging route (not a root installation command):

```bash
git clone https://github.com/Rainexn0b/openrazer.git openrazer-naga-pinned
cd openrazer-naga-pinned
git checkout --detach 6af8abdce9fae433e53ac187615263b43a54e525
git rev-parse HEAD   # must equal the SHA above
stage="$PWD/package-stage"
mkdir -p "$stage"
make DESTDIR="$stage" PREFIX=/usr DKMS_VER=3.12.1.pr2904.fix3 setup_dkms udev_install appstream_install
make -C daemon DESTDIR="$stage" PREFIX=/usr install
make -C pylib DESTDIR="$stage" PREFIX=/usr install
```

Use that pinned source/staged payload in the native `.deb`/`.rpm` (or other)
recipe, not `sudo make install` or an overlay onto upstream files. Consult the
pinned Makefiles and [reference recipe](../buildpython/openrazer_packages/README.md)
for DKMS version/compiler-wrapper setup; adapt paths, group/udev policy, user
unit/session D-Bus assets, native dependency metadata, and Python minor install
locations to your distribution. Build with its installed Python and matching
kernel headers/toolchain, stamp each component with the SHA, and retain the
previous native packages/version list. Install the matching native set in one
reviewed package-manager transaction, then reboot/re-login and perform the same
runtime/hardware verification. Staging alone neither builds/loads the kernel
module nor establishes distribution compatibility; a packager/operator must
complete and validate the native recipe.

See [Integration Findings](integration-findings.md) for the custom-build context
and [Hardware Validation](hardware-validation.md) for dated test environments
and results. Run neither the GUI nor the service as root.

## Hardware Limits

- Only Razer Naga V3 Pro wired `1532:00E7` and HyperSpeed `1532:00E8` are
  supported. Use one transport at a time; simultaneous attachment causes an
  OpenRazer serial-identity conflict. Bluetooth and other devices are excluded.
- The 12-button plate has captured signatures for both transports. The 6- and
  2-button tables are HyperSpeed-only; wired alternate-plate signatures remain
  uncaptured and are not enabled.
- Attached-plate selection is manual under **Device > Profiles** in 0.4.0.
  Editing every plate's bindings does not detect the attached plate or enable
  an uncaptured wired mapping. The 6- and 2-button plates are unlit by design.
- Primary clicks and wheel scrolling remain passthrough, not editable bindings.
- Driver mode `3:0` is required for mapped events. Idle can silently revert it
  to `0:0`, suppressing special-button and grid events until it is reasserted.
- Stale kernel pressed-state can block the held-key startup gate. Physically
  tapping the affected control clears a lost release.
- Scroll acceleration and Smart Reel default to off; enable them in Settings
  if wanted. Settings Apply is atomic for the configuration document, not for
  the sequence of OpenRazer hardware writes.
- v0.4.0 includes an experimental service-wide firmware/driver mode policy in
  configuration, but no tray switch. Held-output and wireless wake safety
  checks are inconclusive; do not rely on firmware-mode persistence for daily
  use until those checks pass. Software mode remains the default.
- Guided source-only mode handoffs passed on wired and HyperSpeed, but held-output
  ordering, natural wireless sleep/wake, and recovery from a real device-mode
  drift remain unverified. Consult [Hardware Validation](hardware-validation.md)
  for dated evidence and safety instructions; v0.4.0 does not claim full
  hardware validation.

## Historical Notes

GitHub publication dates in UTC are **2026-09-28** for
[v0.1.4](https://github.com/Rainexn0b/naga-control/releases/tag/v0.1.4) and
**2026-09-29** for
[v0.2.0](https://github.com/Rainexn0b/naga-control/releases/tag/v0.2.0).
These historical releases and tags were verified before preparing 0.3.0.

Earlier versions of this document, also copied into GitHub release bodies,
listed development iterations 0.1.0 through 0.1.3 as separate headings. Those
changes are now consolidated into the first published release, 0.1.4. The
unpublished 0.1.5 fix that isolates the host OpenRazer Python package from
bundled `evdev` is recorded under 0.2.0, where it was actually shipped.
Removing duplicated history here does not change the existing GitHub release
bodies or imply that those intermediate versions were published.
