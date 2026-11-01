# Dock Candidate Deployment And Rollback Review

Reviewed: 2026-11-01. Status: **blocked before matched package construction**.
This is a prospective packaging/handoff plan, not an installer, deployment
approval, installed-cohort receipt or hardware acceptance. Nothing was installed,
activated, loaded, restarted or committed for this review.

## What Is Ready And What Is Missing

| Component | Reviewed evidence | Remaining prerequisite |
| --- | --- | --- |
| Naga service/GUI, process owners and runners | Source-only software gates; 5,829 exact-candidate tests and real SIGINT/SIGTERM in owned fake/private-bus children | Approved immutable source reference and installable runtime/launcher layout |
| Candidate dbus-next | `0.2.3+naga.candidate.1`; exact wheel and 31 materialized members verified | Preserve exact metadata, license, provenance and RECORD in the installable runtime |
| OpenRazer source | Clean producer checkout at `617c686a6cbc40d83c4cce5590ae57a90e2e1397` | Matching driver/daemon/client archives, distinct candidate version and receipts |
| OpenRazer dock-settings activation | Existing private constructor opt-ins only; normal CLI deliberately does not select them | Separately reviewed explicit candidate launcher and lifecycle validation |
| Rollback | Immutable compat baseline remains available as source | Preserve and verify the actual previous three-package/app cohort before deployment |

No candidate package archives were found in the reviewed producer worktree or
its dock-validation evidence directory. This is not a claim about every cache or
other session. The producer's own coordinated-package plan still marks package
construction and installed activation as pending.

The reviewed OpenRazer client file matches the accepted native-client SHA256
`2832b841bb8e04119458654add2b51d6330bce3789dce37637297a71b81aacef`.
Its driver tree has no diff from the validated kernel checkpoint
`f9a6e9fc669eec61dafd4c54df27e7f28b38c2cc`. These checks establish source continuity,
not installable artifacts, loaded-module provenance or device behavior.

## Immutable Source Gate

Naga Control remains on `main` at
`db431929825216317a3817f60f1ff751d54858fa`. Its candidate modules are uncommitted;
that HEAD alone does **not** contain the candidate. The validated source manifest
and materialized payload are useful local evidence, not a committed package pin.

The producer's coordinated-package plan requires complete committed candidate
SHAs for both repositories. Existing instructions prohibit creating Naga commits,
branches, staging or pushes without separate authorization. Do not bypass this
by building the old HEAD, silently overlaying mutable working-tree files, or
describing a payload receipt as a Git commit.

Before artifact construction, obtain either:

1. Explicit authorization for a reviewed local immutable Naga checkpoint, with
   the exact intended files and unrelated work excluded; or
2. An explicitly agreed revision to the cross-repository packaging contract that
   accepts a content-addressed source archive plus complete manifest and evidence.

Neither decision has been made by this review. A commit would not authorize a
push, tag, default pin update, installation or activation.

The immutable rollback source remains `naga-v3-pro-compat-v1` /
`26b0eeb5ed70d638fa3528851adcd5e58369a7f5`. Existing public pins, tags and the
`3.12.1.pr2904.fix2-1` baseline package identity must not be repurposed.

## OpenRazer Producer Handoff

For separately authorized producer-side work, return the following before Naga
can accept a matched installable cohort:

- A local-only, immutable-source package build path. Do not push a candidate just
  to satisfy the existing network-source recipe; do not use working-tree overlays.
- All three matching driver-DKMS, daemon and Python-client archives with a
  distinct candidate version, exact inter-package dependency links, checksums,
  `.PKGINFO`, `.BUILDINFO`, source stamps and build/test logs. Declare the Python
  minor/ABI and supported kernel/header/toolchain cohort.
- Deliberately extended shared regression manifests for both package-recipe
  consumers. Retain compat tests, strict counts/no-skip checks and compiler guards;
  do not change the existing baseline recipe or pin merely to accept the candidate.
- A separately reviewed explicit candidate startup entry. The current ordinary
  daemon CLI does not expose `_candidate_docks`, `_candidate_dock_settings` or
  `_candidate_dock_intent_path`. Packaging those source files alone will **not**
  enable the settings child. Do not invent CLI flags or silently change defaults.
- The entry must retain ownership through failed startup/drain, respect singleton
  admission before hardware work, reject root, use the selected matching daemon
  and client, and avoid automatic handover, pairing, active scans or settings
  restore. Existing `--respawn`/pidfile force-stop behavior is not an approved
  candidate lifecycle/rollback mechanism.
- An explicitly supplied absolute candidate intent path in an existing private,
  daemon-owned directory, with the producer's exclusive file/lock policy. OpenRazer
  remains sole writer. No default path, legacy migration or automatic restore is
  introduced; only requested intent persists and observations remain memory-only.
- Isolated fake/private-bus validation of that exact entry/package cohort,
  including partial startup, signal shutdown, failed cleanup, intent-file conflict
  and query-free teardown. Package scripts/hooks must not unexpectedly activate
  a service or load/unload a module.

Source/API changes invalidate affected earlier evidence and require appropriate
revalidation. This handoff does not authorize changes in the producer repository,
building/installing a package, changing firmware/pairing, or touching devices.

## Naga Installable Layout And Offline Acceptance

Once immutable sources and producer artifacts exist, prepare an opt-in candidate
layout separate from default project scripts, AppImage output and installed
launchers. Candidate-specific entry names must not overwrite the working app.
The service must still claim the ordinary `org.nagacontrol.Service1` singleton
with `DO_NOT_QUEUE`; a different bus name must not permit a second hardware owner.

Preserve the reviewed dependency wheel SHA256
`6e2b65a8d9da7b41b862e73d6838df0d191e79df012f449893a74279bb3bd880`
and exact materialized RECORD. Ordinary pip installation rewrites RECORD and is
not accepted by the current guard. Include the JSON guard, licenses, source
provenance, GUI assets and both runner modules. Freeze all other runtime/native
dependencies and interpreter ABI; the current source payload alone does not
bundle them. Launch resolution must reject ambient-path/import substitution and
must not activate an installed baseline service or daemon as a fallback.

Offline acceptance must verify:

- Exact artifact/source/build-recipe manifests for both projects and all runtime
  dependencies, externally retained completion digests and no reused output.
- A coherent three-package source/version/ABI cohort; valid/mixed/stale/tampered,
  duplicate-path, symlink, malformed-metadata and partial-output cases. The current
  published installer correctly rejects an unrecognized candidate; do not weaken
  its baseline guard to bypass this gate.
- Package contents and scripts/hooks without installation, plus a staged or
  otherwise isolated candidate-runtime smoke on private buses/fake peers. Assert
  import origins rather than relying on displayed version strings.
- Both existing compat/direct/input regressions and candidate settings/signal/
  shutdown tests. Startup/connect/close must not select a route or restore intent.
- An installation/rollback transaction plan and exact retained rollback artifacts,
  reviewed before requesting any privilege or live service/device action.

Do not label the cohort end-to-end installable until these artifacts and startup
contracts have passed together. No installer implementation or package mutation
is supplied by this review.

## Attended Rollout And Rollback Checklist

The following is a future attended gate, **not authorization to run it now**.

1. Obtain explicit operator approval and a visible checkpoint. Keep a backup
   keyboard, one supported physical transport, no held buttons, and other
   remappers stopped. Do not perform scans, pairing, handover or input capture as
   incidental installation steps.
2. Record the actual installed three-package source/version/ABI cohort, current
   kernel and loaded-module provenance, app bytes/launcher/unit configuration,
   and user-configuration hashes. Preserve all three exact previous package
   archives plus the actual working app and integration files. A source tag or
   download URL alone is not a usable rollback set.
3. Preserve user configuration and permissions. Keep the selected OpenRazer
   candidate intent file separate, explicitly chosen and owned by OpenRazer.
   Do not migrate, merge, delete or automatically restore either intent or legacy
   state. Record only redacted/hash evidence; do not publish serials or port paths.
4. Close clients and join the existing service/daemon through their reviewed
   lifecycle. Unknown cleanup/quarantine blocks the transaction; do not force-kill
   a live owner to manufacture safe installation proof.
5. Install only the complete reviewed driver/daemon/client and app cohort through
   the visible package-manager procedure. No root GUI/service or raw `make
   install`. Treat DKMS/install hooks as part of the reviewed transaction.
6. Prefer a coordinated reboot over unattended live module unload/reload. Check
   installed stamps and the **actually loaded** module cohort afterward; package
   replacement alone does not replace an already loaded module. Start the exact
   explicit candidate entries only at the separately approved hardware checkpoint.
7. Verify settings-only identity/readiness, explicit supported rates/readback,
   persistence/restore semantics, sleep/reconnect and failure cleanup on that
   packaged cohort. Recheck supported direct-route behavior. Dock remapping stays
   disabled pending sanitized captures and its own readiness contract.
8. On failure, first establish safe joined shutdown or operator recovery. Restore
   the entire previous three-package and app/integration cohort, not one library
   or module. Retain candidate evidence/intent separately; do not overwrite user
   configuration. Reboot when needed to return the loaded kernel cohort too.
9. Verify restored source stamps, loaded-module provenance, ordinary input and
   existing Naga behavior. A successful package transaction alone is not rollback
   acceptance. A later candidate change requires affected gates to be rerun.

## Current Decision

Packaging readiness is **blocked**, not accepted. The immediate inputs needed are
an approved immutable Naga source reference and the producer's matching package
archives plus explicit candidate startup contract. After those exist, implement
and test candidate-only cohort/installer guards without altering baseline pins.
Actual deployment and physical acceptance remain separately approved operations.

See the [integration plan and accepted software receipts](naga-v3-pro-dock-settings-plan.md)
and the existing [hardware safeguards](hardware-validation.md).
