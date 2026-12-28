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
