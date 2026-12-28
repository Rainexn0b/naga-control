# Initial Dock Pairing: Attended Hardware Handoff

See the [staging review](naga-v3-pro-pairing-staging-review.md) for current
offline build evidence, vendor discovery guidance and outstanding setup work.

Prepared 2026-11-03. **Procedure planning only; not permission to execute.**
No live inventory, device query, scan, pair, service restart, module staging or
installation change was performed to prepare this document. Hardware support and
original-receiver recovery remain unverified. Read the
[pairing safety contract](naga-v3-pro-pairing-plan.md#safety-contract) first.

## Current Gate

Software acceptance covers the source-only OpenRazer composition and Naga
frontend with fakes, offscreen Qt and activation-free private buses. Use the
[laptop trial tracker](naga-v3-pro-pairing-plan.md#laptop-trial-tracker)
for the current source revisions, dependency receipt and validation results.
The November runs (5,954 Naga tests and 726 OpenRazer tests) covered earlier
snapshots. Hardware acceptance remains open.

**Do not launch the candidate against hardware yet.** These prerequisites still
need an independently reviewed, explicitly approved staging plan:

- A reversible way to run the matching candidate kernel driver. Offline module
  builds are not installed or loaded modules, and a successful build is not a
  hardware pass. Verify the intended running kernel, module provenance and known-good
  boot/recovery choice later; do not assume the installed driver has pairing APIs.
- Review the source-only foreground owner for OpenRazer's `LocalPairingProcess`
  against the selected test environment before approving its use. It is not
  the ordinary daemon CLI, and Naga's pairing launcher does not start or stop
  it. The fake producer fixture is **not** a hardware launcher. Require joined
  cleanup from both processes before restoring other owners or moving devices.
- An exact source/dependency cohort matching accepted receipts, including the
  preserved reviewed `dbus-next 0.2.3+naga.candidate.1` payload. The ordinary
  development dependency is intentionally rejected. Do not replace it to bypass
  admission, or change package pins/default launchers as a staging shortcut.
- A reviewed plan to exclude all other hardware-owning daemons/remappers during
  the test, including automatic activation/restart. A private D-Bus alone does not
  isolate physical hardware from a desktop daemon on another bus. Stopping or
  inhibiting installed services requires separate approval and a restoration plan.
- A confirmed vendor/operator procedure for putting this exact Naga into its
  intended 2.4 GHz pairing mode. No physical button sequence, reset, Bluetooth
  procedure or firmware recovery sequence is established by the software tests.

Do not fill a missing prerequisite with raw HID, direct sysfs writes, an ordinary
OpenRazer daemon constructor, the settings-only launcher, or a guessed command.

## Permission And Readiness Record

Complete this record with the operator before requesting any live activity.
An approval for one row does not authorize later rows or repeat attempts.

| Gate | Separate authorization required | Stop condition |
| --- | --- | --- |
| Preparation | This document only | No hardware activity authorized |
| Staging | Exact candidate kernel/process setup and rollback steps | Any unreviewed install, module swap or service change |
| Passive admission | Candidate producer start, capability negotiation and readiness check | Missing API, conflict, occupied/unknown slots or stale owner |
| Scan | One explicit scan with interruption acknowledgement | No unique eligible result, uncertainty, expiry or input trouble |
| Pair | One initial pair with selection and isolation acknowledgement | Missing current owned scan proof or any changed precondition |
| Recovery checks | Each proposed transport change, query and software restoration | Uncertain cleanup or an unreviewed firmware action |

Required operator confirmations:

- An attentive operator and interactive terminal are available for the entire
  attempt. Do not run attended hardware pytest through a command channel that
  hides prompts. Any future hardware tests must be marked `hardware`, explicitly
  opted in and excluded from default tests.
- A tested independent keyboard is connected **before** producer startup and
  remains usable without the Naga, Dock Pro or generated modifiers. Prefer an
  independent pointing device too. Release all physical/generated held controls
  before stopping ordinary remapping; never force teardown to skip cleanup.
- Only one intended Dock Pro and one intended Naga participate. The dock must
  be empty, including stored slots. Do not unpair or replace an occupied slot to
  make this test eligible.
- The Naga's wired transport and original receiver will be disconnected before
  candidate producer startup, with no direct `1532:00e7`/`00e8` USB transport
  present. Do not leave both connected for convenience. Record the starting
  physical arrangement locally, without committing serials or USB port paths.
- Only the intended Naga will be put into pairing mode nearby. A single `00e8`
  result identifies a model, not a uniquely identified or authenticated mouse.
- The operator accepts possible input interruption during discovery and accepts
  that pairing can change a firmware association. Original-receiver recovery is
  not proven; reconnecting it or restoring software is not a promised undo.
- A wired cable, independent input, known-good software/boot recovery materials
  and a way to retain logs without relying on this mouse are available. A cable
  is a proposed recovery path, not an already accepted pairing-recovery result.

## Future Minimal Trial

These are gated operator actions, **not instructions to execute now**. Prefer
one happy-path trial; do not deliberately inject timeouts, lost ACKs, unplugging
or cancellation of an entered pair into the first physical experiment.

1. **Record and stage only after staging approval.** Identify the accepted
   settings-only cohort, preserved installation rollback, configuration digest,
   service states and known-good boot/module set in a private local record.
   Review the exact restoration steps before changing anything. The historical
   accepted settings-only source pair is Naga `01faa78` / OpenRazer `cb31d24`;
   it does not by itself identify the new pairing candidate or its module bytes.
2. **Establish exclusive ownership after passive-admission approval.** Use the
   separately approved source producer owner, explicit matching Unix session-bus
   address, private owned configuration disabling legacy startup policy, and the
   existing device-access group as the primary group. Neither GUI nor producer
   runs as root. Do not broaden permissions or alter group membership.
3. **Admit the exact dock.** The producer must own `org.razer` without replacement
   or queueing before initialization. Require its pinned physical `1532:00a4`
   USB/control/notification tuple and regular nonsymlink kernel files
   `pairing_state`, `pairing_scan`, `pairing_select`, `pairing_reconcile`.
   A display name, `eventN`, serial path guess or daemon version is insufficient.
   Any USB/HID change retires this cohort; do not plug/unplug equipment while
   treating the existing connection as authoritative.
4. **Open Naga explicitly.** Use the reviewed interpreter/payload and source
   module `naga_control.gui.pairing_runner`, with all five required arguments:
   `--candidate`, `--pairing`, `--address`, `--producer-owner`, `--dock-serial`.
   Obtain the producer's unique owner and dock serial from the approved local
   handoff, not a replacement owner or automatic discovery fallback. Merely
   opening the window must not connect, scan or select anything.
5. **Connect and check readiness explicitly.** Use **Connect to explicit managed
   owner**, then **Check readiness (no scan)**. An `idle` presentation is not a
   substitute for the producer's full empty-slot precondition checks around
   scan/pair. Unexpected state, unsupported API, owner loss or any occupied or
   unknown inventory means stop; no fallback or automatic unpairing.
6. **Pause for one-scan approval.** Confirm the independent keyboard again and
   the interruption warning, set the scan acknowledgement, then press **Scan
   once** once. Record the result and real interruption duration; do not assume
   ten seconds is a bound. Accept only the current session's single eligible
   `00e8` result. Duplicate/multiple/unsupported, missing, expired or interrupted
   results end this attempt; another scan needs new explicit approval.
7. **Pause for one-pair approval.** Select the displayed Naga explicitly and
   separately acknowledge isolation. Confirm the intended physical mouse and
   the receiver-recovery risk again. Press **Confirm initial pairing of selected
   Naga once** once. Do not double-submit or retry after BUSY, a timeout or error.
8. **Observe, do not infer success.** Only `verified` with a positive identity
   generation and a valid stable Naga serial from the guarded slot-1 check is
   pairing success. An ACK, elapsed time, discovery PID or ordinary cursor motion
   is insufficient. Keep raw serials private. No settings, mode, remapping,
   polling-rate, sleep/wake or normal-startup acceptance follows from this result.
   The wizard intentionally does not display serials; its adapter admits
   `verified` only after validating those identity fields. Do not add ad-hoc
   serial queries to this trial to compensate for that presentation choice.
9. **Close the frontend and then its separate producer owner.** Wait for joined
   frontend cleanup; this does not stop OpenRazer. The approved producer owner
   must independently stop and join its query-free teardown. Keep loops/resources
   retained on pending or failed cleanup. Do not unload drivers, restart another
   owner, swap transports or claim clean rollback across a failed-cleanup barrier.

## Cancellation And Uncertain Outcomes

- **Cancel locally** fences local admission but cannot abort an entered USB
  command or restore the previous receiver association. A late firmware success
  may have changed the dock even though the UI correctly remains uncertain.
- Close is query-free local teardown, not remote cancellation. Do not interpret
  a closed GUI, elapsed timeout or terminated process as proof of firmware abort.
- After an error/cancel, do not press Scan or Pair again. With a live current
  owner and separately approved read-only recovery, use **Cached status** to
  observe admission drain, then **Reconcile explicitly**. Neither action is an
  authorized retry, and neither guarantees recovery. Owner/topology loss ends
  authority; do not follow a replacement automatically.
- A future cancellation-only scan trial is an alternative experiment. Cancelling
  discards its selection proof; using a later scan requires a new grant. Testing
  cancellation of an entered pair is a separate higher-risk experiment, not a
  checkbox to run after the happy path.
- Once pairing succeeds, the dock is occupied and no longer eligible for another
  initial-pairing trial. Do not automatically unpair/reset it to repeat tests.

## Recovery And Rollback Boundaries

**Software rollback and firmware receiver recovery are different outcomes.**
Preserve the accepted settings-only cohort and its rollback files unchanged.
The earlier desktop inventory recorded `3.12.1.pr2904.fix3-1`. The spare laptop
has a separate `3.12.1.pr2904.fix2-2` baseline. Recheck the actual running
module and rollback materials on the selected test system before staging.

After clean frontend **and producer** teardown, review recovery approval before
moving transports or restoring any software. Under a separately approved recovery
plan, test a wired-only arrangement with the dock/original receiver disconnected
first. Do not create dual-transport ambiguity. Failure is a stop, not permission
to try a factory reset or arbitrary pairing sequence.

An original-receiver check requires its own agreed procedure and approval after
candidate teardown. Record the physical result separately from installed software
restoration. Do not promise that the original receiver still works, or attempt
automatic unpair/re-pair/handover to make that claim true.

Restore only the exact approved known-good driver/boot/service/configuration
state, after proving candidate cleanup. Do not overwrite rollback copies, change
compatibility pins, publish packages, auto-enable services or apply settings from
the pairing wizard. If configuration was supposed to stay unchanged, verify its
digest under the recovery plan rather than silently rewriting it. An ordinary
restored service may apply its existing profile through its normal startup path;
that requires the normal startup approval and a safe single transport too.

## Evidence And Exit Record

Keep private raw logs/serials outside committed fixtures. Share only sanitized
observations with timestamps and exact source/module/dependency receipts:

```text
operator and backup-input readiness:
scope granted (staging / passive / one scan / one pair / recovery):
candidate source manifests, module/kernel identity and dependency receipt:
starting software/configuration/transport state and preserved rollback:
passive admission, capability and empty-slot result:
scan count, reported model candidates and observed input interruption:
explicit selection/isolation confirmation and pair count:
outcome: verified / uncertain / unavailable / not attempted:
guarded identity verification result (serial redacted):
frontend cleanup: joined / pending / failed:
producer cleanup: joined / pending / failed:
wired-only recovery: not attempted / passed / failed:
original-receiver recovery: not attempted / passed / failed:
software/configuration restoration and final input state:
remaining unknowns and required next authorization:
```

No overall hardware pass is recorded while recovery or cleanup is unverified.
Do not convert this handoff or a successful individual pair into permission for
daily/default activation. Broader input/settings/rate validation, packaging and
publication remain separate work.

Related source owners: [Naga launcher](../src/naga_control/gui/pairing_runner.py),
[native lifetime](../src/naga_control/application/pairing_native.py), and
[hardware safety record](hardware-validation.md). Producer options, lifecycle and
API are documented in OpenRazer's `docs/naga-v3-pro-pairing-api.md`; consult that
matching source tree, not the ordinary daemon's reported version.
