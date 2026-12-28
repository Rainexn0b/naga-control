# Local Initial Dock Pairing

Created 2026-11-02. User-authorized software implementation, fake/offline tests
only. Hardware testing is explicitly deferred. This is separate from the accepted
settings-only Naga `01faa78d11964ce1a005b597446221398d522d22` / OpenRazer
`cb31d2417cceeec28509f361be7f81f3706eca94` cohort. No default activation, packaging,
pins, dependency replacement, service restart or module load is part of this work.

## Laptop Trial Tracker

Track the Naga frontend and OpenRazer producer together here. They remain
separate repositories. The operator chose a spare Linux laptop for the
attended trial; the daily installation and its rollback stay untouched.

| Component | Development source | Last verified |
| --- | --- | --- |
| Naga frontend | `Rainexn0b/naga-control` at `5ba263c0c9302fb6ad4b9e9a68c6cca65572c3ff` on `dev/transport-063` | Includes `dock-pairing-dev` (`ab19cc1`) with follow-up fixes in `2910d64` and the software preflight in `8399b07`. The latest private-bus run used the integrated source. |
| OpenRazer driver and producer | [`Rainexn0b/openrazer` at `3974d36f`](https://github.com/Rainexn0b/openrazer/tree/3974d36fb29266672a80b3d35df1fec4f7de097a), branch `naga-v3-pro-compat-dock-dev` | 745 tests passed, including 19 foreground runner tests. The runner uses GLib and real private D-Bus with synthetic USB and kernel files in tests. |

The v0.6.3 integration checks covered explicit launcher flags, ineligible scan
results, cancellation before dispatch, and explicit recovery after a failed
cached read without repeating pairing. Ordinary entry points remain unchanged.

**2026-12-28 offline integration:** The reviewed wheel was rebuilt from the
pinned upstream file. The verified source payload receipt SHA-256 was
`941783e4558273b2a278ca497cc8b8f78abd7c3e1154ea954dbbd9f034fdda1b`.
Both import origins and the candidate bus class were verified. All 263 tests
in the combined run at `4e8d0e3` passed: 123 pairing (including eight against
the real producer on private buses with fake hardware), 14 candidate runtime,
101 transport handover and 25 Bluetooth metadata tests. The two additional
pairing tests confirmed that a lost pair acknowledgement requires explicit
reconciliation without a second selection, and that connecting a simulated
wired mouse after scanning blocks selection. Two worker probes passed under
system Python with GLib. For repeat runs set
`NAGA_PAIRING_PRODUCER_SOURCE` to the `3974d36f` checkout above and
`NAGA_HANDOVER_PRODUCER_SOURCE` to a **separate** `6af8abdce9fae433e53ac187615263b43a54e525`
checkout. The dock branch lacks the direct handover test modules.

All 745 OpenRazer tests passed on the isolated bus. With `W=1 KCFLAGS=-Werror`,
all four dock development modules compiled against `7.4.0-4-cachyos` (Clang)
and `6.18.69-1-cachyos-lts` (GCC), with matching vermagic. No modules were
installed or loaded. These checks do not establish laptop readiness. Rebuild
and verify against the selected laptop before any approved trial.

The foreground entries are `openrazer_daemon.local_pairing_runner` and
`naga_control.gui.pairing_runner`. Review them as source-only candidates, not
installed launchers. The producer requires attended terminal output and hands
the frontend its actual unique bus owner and registered dock serial. Keep the
serial private. Neither entry starts a scan automatically.

- [x] Pairing-only driver, producer, and wizard implemented and software-tested.
- [x] Spare Linux laptop selected. The ordinary v0.6.3 installation and
  matching `3.12.1.pr2904.fix2-2` packages are a separate baseline. Preserve
  the existing configuration and rollback copies; the installed driver
  does not establish pairing support.
- [x] [Offline software inventory](naga-v3-pro-pairing-staging-review.md#laptop-software-preflight)
  added at `8399b07`; 46 tests passed on synthetic files. The
  [laptop build and import checks](naga-v3-pro-pairing-staging-review.md#spare-laptop-software-review-2026-12-28)
  cover the running kernel and private-bus software only.
- [x] The operator chose the current spare laptop and confirmed the keyboard
  and touchpad work independently. Wired data and ordinary reconnection
  worked. A child-only primary group rehearsal passed.
- [ ] Verify a known-good boot and recovery path, module acceptance and
  exclusion of other owners. **No physical dock checks have been performed.**
  See the [proposed one-boot trial](naga-v3-pro-pairing-staging-review.md#dedicated-laptop-proposed-one-boot-trial).
- [ ] Prepare and approve the exact laptop staging/rollback plan. Build against
  that laptop's exact target headers; prior desktop builds do not substitute.
  Verify runtime imports and the exact reviewed `dbus-next` payload. The
  [candidate wheel builder](../buildpython/candidate_dbus_next/README.md) and
  [source materializer](../buildpython/candidate_payload/README.md) describe
  reproducible, non-installing preparation on a machine without the old
  temporary payload. The candidate wheel SHA256 is
  `6e2b65a8d9da7b41b862e73d6838df0d191e79df012f449893a74279bb3bd880`.
- [ ] Approve passive admission separately, then one attended scan and one
  separately confirmed pair, only if the dock is empty and all gates pass.
- [ ] Record joined cleanup and separately approved wired and original-receiver
  recovery outcomes. Software rollback does not undo firmware pairing.

Start with the [staging review](naga-v3-pro-pairing-staging-review.md) and use the
[attended handoff](naga-v3-pro-pairing-hardware-handoff.md) for stop conditions
and the evidence record. No scanning, pairing, firmware changes, default
activation, or release is authorized by these development branches.

## Scope And Evidence

OpenRazer owns every hardware command; Naga Control owns presentation and explicit
user intent. The ordinary GUI/service and settings-only launchers remain unchanged.
First implement the backend and prove its protocol/lifecycle with fakes, then add
the native client and source-only Naga pairing presentation. Finish each software
slice before proceeding. No fake result establishes Naga V3 hardware compatibility.

Reference: [OpenRazer PR #2817](https://github.com/openrazer/openrazer/pull/2817),
head `35696749a372c96693885ae95de21357fcbc905d`, by Dennis/karaktaka, built on
mekwall's dock support. Existing local reference
`8b1b4099c5c2e5b1264001daa56f50c90c1bb154` also contains pairing code. Preserve
attribution; do not replace our guarded transport/lifecycle with either tree.

[Public Synapse captures](https://github.com/openrazer/openrazer/pull/2817#issuecomment-4534430023)
show discovery `00/46 [01]`, PID-only `05 37` announcements after approximately
ten seconds, pair `00/41 [01,pid_hi,pid_lo]`, status `00/86`, and unpair `00/42`.
Captured mouse PID is Basilisk `00ab`, not Naga V3. The later `00/b9` receives
NOT_SUPPORTED in both pairing traces: it must not manufacture pairing success.
The reference's fixed transaction IDs/timing are implementation evidence, not a
byte-for-byte match to Synapse's variable IDs or proof for Naga V3 firmware.

## Safety Contract

- Target only an exact physical Dock Pro `1532:00a4` control/notification pair.
  Only logical Naga V3 `00e8` is eligible for pairing in this candidate.
- Initially support **empty docks only**. Query the full bounded stored-slot
  inventory before scanning and again before pairing. Any occupied/stored slot,
  unsupported inventory or unknown precondition rejects before mutation. Do not
  automatically unpair, replace, hand over, switch modes or restore settings.
- One explicit scan followed by explicit selection/confirmation. Never scan at
  startup, show time, refresh, notification, reconnect or retry. Warn that input
  may be interrupted for about ten seconds; use a separate keyboard later.
- Results identify model PIDs, not individual serials. A single PID is **not**
  proof of a single nearby physical mouse. Require an explicit isolation
  acknowledgement; reject duplicate/multiple reported entries. Do not describe
  this as serial-addressed or cryptographically authenticated pairing.
- Bind results to a fresh scan generation and physical instance; reject stale,
  expired, malformed, interrupted or foreign-session results. No cached fallback.
- Serialize the complete operation against physical dock commands. Block ordinary
  logical mouse settings/verification while pairing is unresolved. Pairing-only
  composition must not start the normal automatic child verifier or remapping.
- Send mutations once. A lost ACK, BUSY, timeout, failed verification or caller
  cancellation after dispatch is not safe to retry, undo or report successful.
- Success requires a verified live slot-1 Naga PID and stable valid serial using
  the existing guarded identity verification, not a requested PID or an ACK.
  Uncertainty remains explicit until an independently requested reconciliation.
- Cancellation closes local admission promptly, but cannot recall USB already in
  flight or promise firmware abort/rollback. Retain and join all entered work,
  pins, callbacks and native exports through shutdown; never query during cleanup.
- Original-receiver recovery and firmware cancellation are unvalidated. Do not
  promise that reconnecting the original receiver will recover a changed pairing.
- Keep raw captures/identifiers out of committed fixtures, GUI errors and logs.
  Offline fixtures contain only sanitized protocol facts and synthetic identities.

## Sequential Software Gates

1. Guarded OpenRazer protocol/state/session primitives and actual-source C
   failure-injection tests (both compilers, ASan/UBSan). No production activation.
2. Bounded asynchronous OpenRazer pairing owner, initial-only composition and
   strict native client, exercised on activation-free private buses with fakes.
3. Naga adapter and source-only nonblocking wizard; exact owner/session/scan
   fencing, capability detection, no automatic actions or direct raw hardware.
4. Full affected producer checks and Naga Ruff/format/Pyright/default pytest.
   Preserve exact source receipts and explicitly list incomplete gates.
5. **Deferred:** renewed approval/readiness for an attended Naga V3 scan/pair
   experiment, with wired recovery and receiver-recovery verification. Subsequent
   dock settings/input/rate acceptance is separate. No hardware pass is implied.

The earlier settings-only documents' pairing exclusions continue to describe
those unchanged compositions. This new opt-in scope does not silently widen them.

## Current Software Slice

The first OpenRazer protocol/state/session foundation is implemented in source,
not advertised as a runnable feature. It includes initial-only empty-dock
preconditions, strict PID announcements, generation/expiry/lifetime fencing,
one-shot pair dispatch, bounded status polling, verified stable identity and
explicit read-only reconciliation. Actual-source fake C tests include sanitizer
coverage with both compilers. Final validation receipts are recorded separately.

2026-11-02 follow-up: the source now includes balanced kernel sysfs publication
(`pairing_state`, explicit `pairing_scan`/`pairing_select`/`pairing_reconcile`) and
raw-notification routing with a scan token captured before decoding. Actual-source
parser/sysfs/probe tests cover stale raw work and removal. Passive state reads do
not issue RF commands; publication alone never scans or pairs.

The internal Python owner and pinned transport now have fake regressions for
single admission, strict status parsing, explicit acknowledgement, cancellation,
bounded cached polling, stable parent identity, callback-held lifetime, lock order,
uncertain native starts and sticky query-free cleanup. A cancelled/failed operation
cannot become verified or idle through passive refresh: only a new explicit
reconciliation can restore authority. Cancellation after a completion has already
committed returns that observation; it does not claim to abort completed firmware
work. This is still internal code, not a runnable pairing feature.
Admitted futures cannot be abandoned using `Future.cancel()`; explicit owner
cancellation fences the job while retaining worker and callback ownership.

The internal-owner checkpoint subsequently passed 675 producer tests, five repeats
of the 53-test focused set, seven counterfactual guards, 276 byte-equal regenerated
fixtures and both offline module builds. Naga's frozen-source default run passed
5,823 tests with 38 skips and five hardware deselections; Ruff/format/Pyright and
the combined-source integrity checks passed. Those receipts accept that internal
slice, not later integration changes. The earlier 5,821-test run whose integrity
gate failed remains unaccepted history, not relabelled evidence.

## Pairing-Only Backend Integration

2026-11-02 follow-up: separate OpenRazer modules now provide:

- An explicit `LocalPairingProcess`/`LocalPairingOptions` source embedding, retaining
  the existing singleton-first process/publication lifetime without invoking the
  settings-only or legacy daemon constructors. Both candidate and pairing opt-ins
  are mandatory; configuration must disable legacy startup features. There is no
  default path, intent storage, settings restore, input node access or remapping.
- A USB/HID monitor queued before inventory. One exact physical Dock Pro USB
  ancestor/control HID/notification HID tuple is required and pinned. Interface
  zero must be mouse protocol; interface one must have its single interrupt-IN
  `82` endpoint. Direct `00e7`/`00e8` USB presence, multiple docks, missing/unbound
  siblings, unknown inventory and reusable-path replacements fail closed.
  All four fixed kernel pairing files must exist as regular nonsymlink nodes
  before serial queries or capability publication; older kernels are not advertised.
- An exact parent registration in the existing lifecycle/collection/claim system,
  not a second identity map. Its deliberately small service inherits no ordinary
  accessory lighting/mode APIs or child verifier. Topology is checked before and
  after explicit hardware operations; every physical USB/HID change retires the
  entire cohort, with no reconnect-driven restart or retry.
- Generation/operation-bound asynchronous `razer.device.dock.pairing` methods,
  passive capabilities/state and bounded native reply ownership. Cancellation is
  local only. Queued replies become inert on retirement; entered native delivery,
  workers and pins drain before unpublication. Scheduling/delivery/cleanup failures
  retain a sticky quarantine and claims rather than report clean release.
- A standalone `openrazer.client.dock_pairing.DockPairingClient` that requires an
  explicitly unique-owner proxy, complete method signatures, exact safety
  capabilities and strict versioned state. It does not auto-negotiate a mutation,
  follow a replacement owner/registration, retry or re-query after failed writes.

The new focused tests use synthetic pyudev records, temporary files and
activation-free private buses. Native tests exercise the actual source embedding,
daemon, service and client; no fake result proves physical pairing. The producer
API contract is documented in `docs/naga-v3-pro-pairing-api.md` in OpenRazer.
Final integration receipts are retained separately from the internal-owner ones.

## Naga Source-Only Frontend

2026-11-03: source now includes the capability-detected asynchronous OpenRazer
adapter, immutable presentation/controller, nonblocking Qt wizard, retained worker
and explicit source-only launcher. This does not enable pairing in the ordinary
GUI, service, desktop entry or installed cohort. The launcher connects to an
**already managed producer**; it never discovers, starts, replaces or stops it.
There is no automatic connect, readiness refresh, scan, candidate selection,
pairing, reconciliation, settings restore, mode write or input ownership.

The source module is `naga_control.gui.pairing_runner`. Its required arguments
are `--candidate --pairing --address ADDRESS --producer-owner UNIQUE_NAME
--dock-serial SERIAL`. All values must be explicit; no session-address or owner
fallback is provided. The address must match the unprivileged caller's advertised
Unix session bus. The producer is pinned by unique name, dock object path and
registration generation, with same-user connection/broker credential checks.
Only the preserved reviewed candidate dependency payload is admitted; the normal
development environment's baseline dependency deliberately fails before sockets.
Do not replace that dependency or activate this launcher against hardware as a
software validation step.

The wizard requires an interruption acknowledgement for each scan, an explicit
selection (initial index is always unselected) and a separate isolation
acknowledgement before pairing. Only its own current scan can authorize a pair.
Foreign results, duplicate/multiple/unsupported candidates, changed cached state,
stale tokens, owner loss and late/cancelled results cannot create selection or
verification authority. The producer remains responsible for expiry, empty-slot
preconditions and guarded stable identity verification. Model-PID discovery is
never described as unique physical identification.

Cancel has independent bounded local admission. It fences current selection
immediately without cancelling the entered request or promising firmware abort.
Cancellation uncertainty remains latched: after work drains, use **Cached status**
explicitly to observe the cleared busy flag, then **Reconcile explicitly**.
Lost ACKs may consume a producer operation; an explicit reconciliation may read
cached admission and reconcile that one consumed operation, but never repeats a
scan or pair. Only a successful RPC may enter bounded cached-only settling.
Failed writes/timeouts never trigger automatic follow-up queries or retries.

Close terminally fences local admission, suppresses late results, joins entered
requests, closes the watched connection/factories and joins the worker thread.
It issues no readiness, state, cancel or reconciliation RPC. Pending cleanup
keeps Qt responsive and the disabled window alive; failed/ambiguous cleanup keeps
owners quarantined, not a clean exit. Runner OS signal leases remain owned until
joined cleanup, including repeated stop signals. External force-exit, SIGKILL,
dispatcher failure or an independently replaced signal handler cannot be made safe
by the frontend.

Coverage includes strict raw wire/domain validation, controller ownership,
adapter one-shot/error boundaries, offscreen wizard intent/responsiveness, worker
native-start/callback/cleanup failures, source-only runner flags and signal
lifetime. The activation-free private-bus tests optionally run the **actual**
OpenRazer pairing source fixture (temporary fake USB/kernel files), with native
consumer transport, controller and real offscreen wizard. They require explicit
`NAGA_PAIRING_PRODUCER_SOURCE` and the exact reviewed candidate dependency;
ordinary default tests skip these native cases rather than replace dependencies
or contact a desktop producer. Frozen-source receipts are recorded separately.

**Still deferred:** attended hardware pairing, discovery PID, input interruption,
cancellation, original-receiver recovery and normal activation. Packaging,
publication, compatibility pins and the accepted settings-only cohort remain
unchanged. Fake/native-bus software success does not establish hardware support.

The [attended hardware handoff](naga-v3-pro-pairing-hardware-handoff.md) prepares
future approval gates, staging prerequisites and recovery boundaries only. It
does not authorize device traffic, installation changes or an initial pairing
attempt; the physical steps remain deferred.
