# Initial Dock Pairing: Staging Review

**Offline readiness only.** This supplements the
[attended hardware handoff](naga-v3-pro-pairing-hardware-handoff.md). No candidate
kernel or driver was installed or loaded, and no device, desktop bus or service
was contacted. This is not a live execution checklist.

## Laptop software preflight

From the source checkout on the spare Linux laptop, as an ordinary user
with Python 3.12 or newer, run:

```sh
python3 -I -B -S scripts/dock_offline_preflight.py
```

This optional inventory takes no arguments. The flags isolate Python, suppress
bytecode writes and skip site startup. The script reads local OS metadata and
prints to the terminal. It runs no tools, builds or loads no modules, and
does not query devices, services, D-Bus, boot entries or firmware. Exit `0`
means a report was printed, even when every field is unknown. Exit `2` means
the invocation was refused (arguments, non-Linux or elevated launch).

- The report shows the numeric kernel version only. It compares the **full**
  running release, including any private suffix, with both `kernel.release`
  and `UTS_RELEASE` in the running kernel's build tree. Keep the exact release
  in the private staging record. Resolve any mismatch or `unknown` before
  relying on these headers. Missing, inaccessible or unrecognized metadata
  can produce `unknown`.
- Compiler selection requires both matches, a readable Makefile and one
  unambiguous GCC or Clang selection in the build config. For Clang review
  the LLVM tools and `LLVM=1`; for GCC review the GNU tools. Both inventories
  check executable files in `/usr/bin` and `/bin` only. Confirm exact versions
  and build compatibility separately.
- Build configuration and runtime `modules_disabled`, `sig_enforce` and
  lockdown are independent observations. A permissive value or missing field
  cannot establish module acceptance. Review signing requirements, trusted
  keys, Secure Boot and any restrictions manually. Stop on a conflict; keep
  enforcement intact.

The report grants no staging or hardware approval. Review the exact laptop
build, provenance, runtime imports and rollback plan, prove a known-good boot,
confirm independent keyboard and wired recovery, and exclude other owners.
Keep separate approvals for staging, passive admission, an attended scan and
pairing. Record joined cleanup and separately authorized wired and original
receiver recovery as described in the [trial tracker](naga-v3-pro-pairing-plan.md#laptop-trial-tracker).

## Spare laptop software review (2026-12-28)

The operator confirmed that initial pairing is required. Treat the physical
dock and its stored slots as **unchecked**. Nothing here authorizes opening
the dock, starting the producer, scanning or pairing.

- Running kernel `7.4.0-4-cachyos`: both release markers matched, the Makefile
  and build config were readable, and the configured compiler was Clang.
  Clang/LLVM/LLD `23.1.7-4`, make `4.4.1-3.1` and DKMS `3.5.1-1` were present.
  `CONFIG_MODULES` and `CONFIG_MODULE_SIG` were enabled, `CONFIG_MODULE_SIG_FORCE`
  was off, `modules_disabled` and `sig_enforce` were false, lockdown was `none`.
  These observations do not establish signing trust or successful loading.
- The installed fix2 driver source contained none of the four pairing attribute
  names. A fresh disposable build of `3974d36f` with `LLVM=1 W=1 KCFLAGS=-Werror`
  produced all four modules with matching release in `vermagic`. Kbuild warned
  about shared objects used in several modules. The unsigned `razeraccessory.ko`
  included all four names and had SHA-256
  `48e05fc7e8077277176824785944136295587631ade4b71d65c5beb4ad0d66ef`.
  The binaries were discarded. Build and verify the actual staging bytes
  separately; do not assume this hash applies to a new build.
- Frontend `5ba263c` produced receipt SHA-256
  `dae94fd7c153feb7fa73aa1c9f9172233edaa93a17eff2e3852b32f3dbbb3fe7`
  twice with the reviewed wheel. The isolated frontend used Python 3.13.13,
  PySide6 6.12.0 and `tomli-w` 1.2.0; both import origins and the candidate
  bus class passed. System Python 3.14.10 could import the pinned OpenRazer
  producer but lacked `tomli_w` for the Naga frontend. Keep the two runtimes
  separate. All 231 selected tests passed, including eight pairing integrations
  against that producer with fake hardware. The payload verified again after
  the tests. No runtime was installed.
- All three installed `fix2-2` packages reported zero altered files. The
  installed AppImage matched the v0.6.3 digest. Private rollback material
  included one prior AppImage and the `fix2-2` and `fix2-1` package sets.
  The presence of these files does not prove restoration.
- The current account has `openrazer` as a supplementary group.
  The [producer preflight](https://github.com/Rainexn0b/openrazer/blob/3974d36fb29266672a80b3d35df1fec4f7de097a/daemon/openrazer_daemon/misc/local_pairing_config.py)
  requires the existing device-access group to be the process's real and
  effective primary group. An approved identity-only child launched through
  `newgrp openrazer -c` confirmed both GIDs, the unchanged non-root UID and
  unchanged parent credentials. No password prompt, permission change or
  producer launch occurred. The ordinary shell still lacks the required
  primary group.

### Dedicated laptop: proposed one-boot trial

The operator chose the spare laptop's current installation and confirmed
independent typing and touchpad movement. The USB data cable worked for the
ordinary wired → Bluetooth → wired check. Post-pair recovery remains untested.
The sequence below is for review before staging approval.

1. **Prove recovery first.** EFI reported Secure Boot off; the regular and
   LTS kernels and initramfs files were present. GRUB's menu was not readable
   by the unprivileged account. Verify the actual normal entry and boot it
   with the dock and receiver disconnected. Confirm wired recovery and both
   independent inputs. Do not change boot defaults or rely on an untested LTS
   entry. A kernel change invalidates the earlier build check.
2. **Prepare privately.** Rebuild from the pinned sources for the running
   kernel, verify the actual hashes, vermagic, load policy and import origins,
   and retain the receipt privately. Use a fresh private, user-owned config
   disabling legacy startup features. Repeat the identity check in the
   staging environment. Require the same non-root real/effective UID and
   both real/effective GIDs equal to the existing access group. Stop on any
   password prompt or mismatch. No account or group membership edits.
3. **Exclude existing owners after staging approval.** Both user units were
   enabled and active, with session D-Bus activation through `dbus-broker`.
   Preserve service states, launch modes and config digests privately. Quit
   the GUI, release held controls and join normal Naga shutdown before
   stopping OpenRazer. Use reviewed, temporary unit conditions under the
   user runtime directory to prevent both units starting, leaving installed
   files alone. A runtime mask alone can lose to the higher-priority user
   Naga unit. Verify the effective conditions, absence of bus owners, no
   pending jobs, no other sessions or remappers and no direct launches.
   Stop if activation cannot be excluded. Keep the same login session.
4. **Stage one transient module only.** Inventory found `razermouse` loaded,
   `razeraccessory` absent and no other Razer USB device besides the wired
   Naga. Recheck after disconnecting the mouse with the dock still unplugged;
   reject any accessory or incumbent `razeraccessory`. The installed udev
   helper can load the old module on attachment. Before attaching anything,
   use a separately reviewed administrator step to load only the exact
   freshly verified `razeraccessory.ko` from a protected staging location.
   Verify the loaded build identity independently of the installed disk file.
   Never replace DKMS files, unload a live incumbent, install other modules,
   rebuild initramfs, change signing policy or edit udev rules. Keep the
   normal boot and installed mouse driver intact.
5. **Stop for passive-admission approval.** Only then attach the dock, check
   binding and access, and use the two foreground processes on an
   activation-free private bus. The [attended handoff](naga-v3-pro-pairing-hardware-handoff.md)
   requires separate approvals for one scan and one initial pair. An unknown
   or occupied slot stops the trial.
6. **Recovery requires its own approval.** Require joined frontend and
   producer cleanup. Disconnect the dock before a normal reboot clears the
   transient driver and runtime conditions. Verify the preserved package,
   service and configuration state and the absence of the candidate module.
   Check wired operation and the original receiver separately. A software
   rollback cannot restore a firmware association. If cleanup is uncertain,
   keep the owners isolated and obtain operator review before any change.

## Earlier offline checks

The table records the earlier staging review. For the 2026-12-28 builds and
the freshly reconstructed dependency, see the
[laptop trial tracker](naga-v3-pro-pairing-plan.md#laptop-trial-tracker).
Neither set of desktop builds can be reused as a laptop build receipt.

| Prerequisite | Evidence | What it does not prove |
| --- | --- | --- |
| Driver build on current host | All four OpenRazer modules built for `7.3.4-1-cachyos` with Clang/LLVM, the kernel reported by `uname -r` during review. | Neither the currently loaded module nor the candidate's ability to load or bind was checked. |
| Alternate kernel build | All four also built for the available `6.18.60-2-cachyos-lts` headers with GCC. | Having headers and a successful build does not prove a boot entry is usable or make LTS the rollback choice. |
| Reviewed Python dependency | The old temporary materialization was missing. All 31 dependency members were recovered as byte-identical copies from the preserved settings-only source payload. The import-origin and `reviewed_bus_class()` checks passed; all six offscreen/private-bus tests passed against the actual producer with fake hardware. | The check did not alter or launch the preserved cohort. Its old Naga application code was not used. The ordinary development environment still rejects the baseline dependency. |
| Vendor discovery guidance | Razer's current [Mouse Dock Pro product page](https://www.razer.com/gaming-mice-accessories/razer-mouse-dock-pro) lists Naga V3 Pro and says to remove its dongle and use 2.4 GHz. Its [official dock pairing video](https://www.youtube.com/watch?v=evL43E3Ghhg) also says to disconnect wired USB and hold a button on the nearby mouse to keep it discoverable while scanning. | These are Synapse instructions, not a Linux hardware pass, a model-specific button chord, or an original-receiver recovery procedure. The older [support FAQ](https://mysupport.razer.com/app/answers/detail/a_id/6228) has a compatibility list predating this model. |

The kernel builds used the accepted producer source copied into disposable
directories, with `W=1 KCFLAGS=-Werror`. The kernel release in each module's
`vermagic` matched the intended target; the binaries were discarded. The
November kernel build receipts cover different kernel releases and must not
be used as today's loadable artifact provenance. Keep the next approved build's
module hashes, exact headers/toolchain and available load/signing policy with
its staging record. Never force a mismatch or disable signing enforcement as
a workaround.

For a future isolated session, verify a fresh copy of the exact
`dbus-next 0.2.3+naga.candidate.1` dependency against the member receipt and
assert both Python import origins again. Do not use the preserved settings-only
payload as the pairing application or rewrite its files, and do not install
over the normal dependency. The scratch copy used for this review was removed.

## Recommended Staging Route

Prefer a spare Linux host. If none is available, use a separately booted test
environment on the same machine, with its own root filesystem and private
configuration. Its boot selection must be explicit and must not replace or
become the default for the known-good installation. Leave the normal disks
unmounted in the test environment where practical; otherwise keep them
read-only. Do not live-swap modules on the daily system for the first trial.

Before requesting staging approval, choose the test environment and record its
exact kernel/headers, intended module source and provenance, version-matched
runtime, safe boot/recovery method and the actual known-good boot choice. Prove
the return to known-good boot and independent keyboard access before letting
the candidate touch the dock. If only in-place replacement of the daily
installation is possible, stop and review a different plan rather than treating
this recommendation as approval.

Use an activation-free, same-user private Unix D-Bus for the two candidate
processes. This blocks desktop activation on that bus, but does **not** exclude
other processes from the physical device. The test environment must have no
other OpenRazer owner or remapper able to act on the dock, including by
autostart. Keep the production installation and its rollback artifacts intact.

## Foreground Producer

The pairing producer is `LocalPairingProcess`, not the ordinary daemon, and the
offscreen fixture is not a hardware launcher. The new source module
`openrazer_daemon.local_pairing_runner` owns this process in the foreground.
It was rehearsed with actual GLib/D-Bus and synthetic USB and kernel files,
not on hardware. Its use remains subject to the staging and passive-admission
approvals. Runner and operator responsibilities:

- Start the exact producer source as an unprivileged user, with the existing
  device-access group already primary, and the same explicitly supplied Unix
  bus address as Naga. No permission changes or fallback to a desktop bus.
- Require both opt-ins, and a separate owned private config file with legacy
  startup policy disabled; no reuse of installed settings or intent files.
  The producer entry requires `--candidate`, `--pairing`, `--address`,
  `--config` and `--access-group`. These are not ordinary OpenRazer options.
- Retain `LocalPairingProcess` while pumping its GLib context through startup
  and shutdown. Hand off the actual unique producer owner and the exact dock
  registration locally only after readiness; the default handoff requires
  terminal stdout and must not be logged to a shared receipt. It reads these
  values from the current registration; it does not issue an extra device query.
- Map ordinary stop requests to `request_stop()`. Treat `done` as notification,
  not proof: require a successful `join()` and no quarantine, and distinguish
  startup failure with clean teardown from ambiguous cleanup. Keep pumping on
  pending cleanup; report failure without starting another owner, issuing
  pairing RPCs, or force-stopping as a substitute for clean teardown.
- Fake/private-bus checks exercise stop during startup and an entered scan,
  repeated stop, broker/topology loss, failed cleanup, and refusal to displace
  an incumbent. The operator's Naga frontend must still close and join
  separately; its close does not shut down the producer.

## Next Decision

A spare Linux laptop is selected. Confirm an independent keyboard and a
data-capable wired recovery cable are available. Review its staging/rollback plan
before requesting approval to stage, then request passive-admission approval
separately. A live scan and a pair are separate later decisions. Returning to
known-good software cannot undo a firmware pairing or guarantee the original
receiver works. Track the two repositories together in the
[laptop trial tracker](naga-v3-pro-pairing-plan.md#laptop-trial-tracker).
