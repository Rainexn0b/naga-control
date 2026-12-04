# Local Naga V3 Pro Dock Settings Candidate

Created: 2026-10-26. Updated: 2026-11-01. Status: identity/polling foundation,
opt-in runtime, application routing, configuration/IPC, source-only client/GUI,
passive lifecycle adapters and explicit service startup composition locally
validated with fakes/private buses. Source-only GUI/process embedding is now
software-validated with the exact constructed candidate dependency described
below, not the unchanged installed baseline. Installed orchestration and
remaining Phase 5 slices are pending. No activation, installation, input capture
or hardware acceptance is implied.

Native acquisition/signal adapters are source-only software-validated as of
2026-10-31 with the exact candidate payload and fake OS-signal/USB/hardware peers.
Their receipt and remaining ownership requirements are recorded below.

Candidate process owners, source-payload materialization and explicit runners are
software-validated as of 2026-11-01, conditional on that exact dependency. Real
candidate SIGINT/SIGTERM delivery is validated only in owned fake/private-bus
children. Installed orchestration and attended hardware acceptance remain pending.

The 2026-11-01 matched-cohort readiness review is blocked on producer package/
explicit-startup artifacts and an approved immutable Naga source reference. See
[candidate deployment and rollback review](naga-v3-pro-candidate-deployment.md).

## Authority And Scope

2026-11-02: native initial pairing is now a separately authorized milestone in
[the pairing plan](naga-v3-pro-pairing-plan.md), with hardware testing deferred.
This does not alter the settings-only composition or retrospectively remove its
pairing exclusions. Pairing activation/client/wizard remain separate software gates.

The published/direct v0.1 contract remains wired `1532:00E7` and HyperSpeed
`1532:00E8`. This user-requested local candidate adds a separate settings-only
boundary for a verified slot-1 Naga V3 Pro logical `00E8` behind Mouse Dock Pro
`1532:00A4`. The physical dock PID or display name alone never identifies a mouse.
Other mice, other relay slots, pairing, scans, automatic handovers, raw HID, and
uncaptured dock remapping are out of scope.

OpenRazer's local candidate provides the hardware boundary. Software source
checkpoint: `33bbaa28d3264a674eaf640214cf09b7a64143a1`; its kernel/passive-DPI
checkpoint is `f9a6e9fc669eec61dafd4c54df27e7f28b38c2cc`. These are local validated
revisions, not published package pins or permission to install/activate them.
The existing compat source pin remains
`26b0eeb5ed70d638fa3528851adcd5e58369a7f5`. Package recipes, versions, installer
guards and release manifests must not be changed for this foundation checkpoint.

## Delivery Slices

1. **Identity/polling foundation:** explicit USB-only dock topology, strict
   native metadata/setting validation, and a separate generation-bound polling
   adapter. Construction/selection never writes settings, changes mode, opens
   input, pairs, restores or creates a background monitor.
2. **Runtime/settings integration:** keep settings readiness distinct from
   remapping and direct-route mode verification. Reuse the bounded worker and
   lifecycle fences without widening input discovery. No implicit dock profile
   application on startup/reconnect or after uncertain failures.
3. **Configuration/IPC/GUI:** preserve requested polling intent independently of
   observed polling; support the six candidate rates through transport capability
   checks. Unsupported requests stay visibly pending/rejected, never clamped.
   Keep old TOML valid, GUI hardware-free, and mode controls explicitly unsupported.
4. **Input/remapping:** separately blocked on sanitized dock captures and an
   explicit readiness design. No guessed direct-route signatures or mode bypass.
5. **Packages/hardware:** coordinated immutable candidate cohorts and an announced,
   attended acceptance checkpoint only after software gates. No deployment here.

## Foundation Ownership And Contract

- Pure candidate state/topology belongs in `domain/`, its small synchronous port
  in `ports/`, and USB/OpenRazer integration in `adapters/openrazer/`.
- Keep the default service factory, direct backend, evdev discovery, signature
  tables, forwarding state machine, udev permissions and mode gate unchanged.
- An explicit candidate topology call may inventory the physical dock's USB
  ancestor and real dock serial, but must never include its event nodes as input
  candidates. No identity heuristic based on `eventN`, names or virtual devices.
- Require exactly one eligible physical route. Multiple docks/mice or direct/dock
  ambiguity fail closed before a mutation; no automatic preferred-route selection.
- Require complete native `transport_info`, `dock_settings`, and supported-poll-rate
  capabilities. Strictly match schema 1, physical `1532:00A4`, logical
  `1532:00E8`, slot 1, mouse serial, physical parent serial and nonzero generation.
  Mode-control and remapping declarations must both be false. Reject unknown or
  inconsistent metadata rather than relaxing the direct-device path.
- Retain the native `.dock_settings` handle. It binds the unique OpenRazer bus
  owner, serial and registration generation. Never silently reacquire it during
  a write/restore, follow a new bus owner, or retry an uncertain mutation.
- Before each explicit read/write/restore, verify the same ready transport
  metadata. Bookkeeping state requests may use the retained handle while the
  child is unknown. Every response must retain that exact identity/schema and
  use strict native types and polling values.
- Known rates are `125, 500, 1000, 2000, 4000, 8000`; only the advertised subset
  is writable. Absence of supported-rate advertisement is unsupported, not a
  reason to guess 8 kHz support or fall back to a direct-device setter.
- Polling requested/observed values, revision, pending state and remembered
  persistence stay separate. A hardware read cannot acknowledge pending intent.
  Persistence is requested-only and owned by OpenRazer's explicitly selected
  candidate file; Naga Control must not migrate or rewrite that file.
- Restore is explicit and requires existing supported requested intent. Missing
  intent has no default. Startup, rescan, reconnect, errors and close never apply
  requests. A native write result is confirmed by OpenRazer's kernel readback
  contract, not by the GUI or the mere fact that an RPC returned.
- Version-1 native restore applies the daemon's current request at admission, not
  a client-side expected intent revision. The polling wrapper therefore permits
  restore only with the complete known six-rate advertisement; a restricted
  advertisement can still accept an explicit supported write, but cannot use a
  racy state probe to authorize restore. No revision compare-and-swap is invented.
- Topology invalidation promptly fences queued/late work. A retired binding cannot
  publish a late result into a replacement. Blocking calls run only on an owned
  worker, never on input forwarding, Qt, or the service event-loop callback.
- Public errors/logs must not include serials, USB paths, raw exceptions or
  connected-device data. Runtime topology/serials are not persisted.

The polling adapter consumes the native client's ten-field settings snapshot,
not the twelve-field raw D-Bus reply. Requested/observed polling values are native
one-element tuples or `None`; metadata and state integers/flags are not coerced.
Native parser rejection retires the binding just like an invalid returned value.
Availability errors clear published observations but retain the handle for an
explicit bookkeeping query. A bookkeeping query cannot establish new readiness.
Stale failures suppress the raw native exception's displayed traceback context.

The synchronous polling boundary requires one serialized blocking-worker owner;
it does not create a worker, queue, monitor or task. Invalidation and close are query-free
and may fence blocked work from another thread. They prevent later admission and
publication, not recall a native call already dispatched. Native unique-owner,
registration and kernel session guards remain necessary around physical I/O.

The foundation is intentionally not a `HardwareBackend` accepted by today's
mode/remapping-coupled runtime. Integrating it by pretending that dock mode is
`3:0`, exposing physical dock mode as mouse mode, or constructing an empty input
session would be a safety defect, not compatibility.

## Acceptance And Limits

Run focused fake tests, then `.venv/bin/ruff check .`,
`.venv/bin/ruff format --check .`, `.venv/bin/pyright`, and the complete default
`.venv/bin/pytest -q` suite. Keep every Python file at most 400 physical lines.
Retain entry/final source manifests, logs and named guard-sensitivity evidence.
Do not waive unrelated failures or optional skips as new feature acceptance.

Prove exact parent/child correlation, wrong model/slot/schema rejection,
duplicate/ambiguous routes, native type validation, stale generation/owner
rejection, unknown child bookkeeping, explicit-only restore, no write retry,
supported-rate enforcement, query-free close and late-completion fencing.
Direct discovery must continue to exclude the dock and all virtual input.

Default activation, runtime routing, TOML/IPC/GUI delivery and every dock physical
scenario remain pending until their own slice is implemented and validated.
No passing fake test authorizes input grabs or establishes effective polling
frequency, wireless atomicity, visual effects or firmware routing.

## Foundation Software Receipt (2026-10-26)

Work remained on the existing `main` checkout at
`db431929825216317a3817f60f1ff751d54858fa`, without staging, commits, branch changes
or pushes. All files tracked at entry remain byte-identical. The candidate files
are additive and uncommitted; existing investigation notes and package pins are
unchanged.

Implemented owners:

- `src/naga_control/domain/dock_settings.py`: pure physical-parent and separate
  requested/observed polling values.
- `src/naga_control/ports/dock_settings.py`: standalone synchronous candidate port.
- `src/naga_control/adapters/openrazer/dock_discovery.py`: explicit physical USB
  inventory, without widening default evdev discovery.
- `src/naga_control/adapters/openrazer/dock_identity.py`: exact metadata,
  capabilities and retained native registration.
- `src/naga_control/adapters/openrazer/dock_polling_state.py`: strict native-state
  validation.
- `src/naga_control/adapters/openrazer/dock_polling.py`: explicit operations,
  local epoch/exact-binding fences and sanitized failures.

Focused command:

```bash
.venv/bin/pytest -q tests/test_dock_settings_identity.py \
  tests/test_dock_polling.py tests/test_dock_settings_discovery.py \
  tests/test_dock_settings_ownership.py tests/test_dock_settings_failures.py
```

The five test files use `tests/dock_settings_fakes.py` and injected synthetic USB
records. No native manager, live bus, udev stream or device node is contacted.

Accepted corrected-source results:

| Check | Result |
| --- | --- |
| `.venv/bin/ruff check .` | PASS |
| `.venv/bin/ruff format --check .` | PASS, 542 files |
| `.venv/bin/pyright` | 0 errors/warnings |
| Focused command above | 194 passed |
| Focused repeats | 25 x 194 passed |
| `.venv/bin/pytest -q` | 4,806 passed in 833.59 seconds |
| Existing direct backend/discovery/worker/runtime selection | 250 passed |
| Python physical-line limit | PASS, at most 400 per file |

The full local suite retained two existing optional `coverage`-unavailable skips,
five hardware deselections and nine dependency deprecation warnings. Its total
includes file-inventory line-limit cases for the new modules/tests and local
validation scripts; these are not additional dock behavior tests. The recorded
source manifest was unchanged throughout the corrected quality/repeat/full run.

A separate fake-only smoke exercised the actual OpenRazer candidate
`DockSettingsClient` source from the checkpoint above using a synthetic D-Bus
module/RPC peer: inert selection, bookkeeping-only first-write negotiation, all
six explicit rates, retained unknown-child state, explicit restore and query-free
close passed. This is native-contract coverage, not live D-Bus or hardware proof.

Fourteen counterfactual guard removals in private temporary source copies caused
the expected assertion failures, with an unmodified 194-test control passing:

- `wrong-logical-pid`, `parent-correlation`, `no-remapping-authority`;
- `physical-route-ambiguity`, `supported-write-rate`, `restricted-restore`;
- `restore-probe-retirement`, `exact-native-vector`, `response-generation`;
- `mutation-confirmation`, `retire-invalid-binding`, `late-error-redaction`;
- `epoch-and-exact-binding`, `selection-retirement`.

Local manifests, exact commands, log hashes, repeats, smoke and counterfactual
logs are retained beneath
`.git/opencode-validations/naga-v3-pro-dock-8k/2026-10-26/`. The accepted final
receipt is `corrected/phase5-final-checks.json`; guard receipts are
`corrected/phase5-guard-sensitivity.json` and
`corrected/phase5-ownership-sensitivity.json`. The earlier 4,799-test run passed
pytest but failed source-integrity acceptance because the late-error redaction
fix was made during that run. It is superseded, not the final source gate.
This receipt section was added after validation; no product/test source changed.

Next is settings-only runtime/worker composition with bounded admission and
lifecycle fencing, still separate from remapping. Profile/TOML rates, IPC, GUI,
default activation, packages and attended hardware acceptance are not delivered
by this foundation. No installation, module load, production restart, connected
device operation, pairing, scan, handover or input grab occurred.

## Settings Runtime Slice (2026-10-27)

`service/dock_settings_runtime.py` now supplies an explicit async owner for an
exclusively transferred `DockPollingPort`. Its constructor/start do no device
discovery or settings I/O. The embedding owner must supply the complete physical
topology to `rescan`, and call `mark_topology_stale` synchronously on physical,
logical-child or bus-owner changes. That hook fences immediately; it does not
schedule discovery, reacquisition, restore, handover or another task.

The existing `HardwareWorker` is coupled to mode/remapping `HardwareBackend`.
Rather than weaken that contract or fake its mode methods, the candidate uses the
same bounded single-thread ownership pattern with the settings-only port and
existing queue/stale/closed error types. Neither the direct worker/runtime nor
default factories are changed. There is no concurrent direct/dock composition,
new CLI option, live monitor registration or default activation in this slice.

- One owned runner and one executor thread serialize selection, explicit
  read/state/write/restore and final close. `queue_size` bounds waiting requests
  (default 16); at most one more is dispatched. Full queues fail immediately,
  without waiting for drain or retrying mutations. Cancelled in-flight work stays
  owned/admitted until completion; queued cancellations do no backend I/O.
- Startup requires an explicit selection before settings calls. Invalidation
  retires the backend query-free and rejects queued old work promptly. Admission,
  worker execution and event-loop completion carry the runtime epoch, so old
  selection/success/failure cannot publish or reopen readiness. Returned snapshot
  generations are runtime epochs; daemon registration generations stay separate.
- Readiness is independent of mode, configuration and input. A bookkeeping state
  query may expose retained intent after an availability/cancellation error but
  cannot establish new settings readiness. Only a successful explicit selection
  or live operation can do so. No periodic recovery or profile application runs.
- Cancelling a dispatched mutation does not recall it or promise rollback. Its
  eventual completion cannot publish into the cancelled request. Observations
  become unknown until explicit state/read/recovery; nothing retries the write.
- Stop fences before waiting, rejects queued work, drains the dispatched call,
  then closes once on the owned thread. Cancelling stop waiters cannot cancel the
  owned shutdown. A cleanup failure is sanitized and retained for every later
  stop waiter; it is not silently cleared or retried. A failed invalidate is a
  terminal admission barrier but cannot prevent an attempted owned close.
- Public operation/cleanup exceptions use fixed messages, without raw backend
  exception chains. Unsupported rates and missing restore intent retain their
  port error categories and do not revoke otherwise verified readiness.

The four port errors now live beside `DockPollingPort`; their original adapter
imports remain re-exported for existing callers. There are no Qt, evdev or
OpenRazer imports in the service runtime. Fake-only runtime acceptance covers
thread confinement, queue bounds, cancellation, rapid explicit rescans, stale
owner/epoch completion, unknown intent queries, no implicit writes, and joined
shutdown failures.

### Runtime Software Receipt

Entry matched every hash from the accepted foundation inventory. The checkout
remains `main` at `db431929825216317a3817f60f1ff751d54858fa`. No previously tracked
file was modified; the only revised foundation files are this plan, the candidate
polling adapter's error re-exports, and the settings port's error/lifetime contract.
The new runtime and four test/helper files are additive and uncommitted.

```bash
.venv/bin/pytest -q tests/test_dock_settings_runtime.py \
  tests/test_dock_settings_runtime_races.py \
  tests/test_dock_settings_runtime_shutdown.py
```

These three files add 46 runtime cases, using `tests/dock_runtime_fakes.py` around
the real candidate adapter and synthetic native client. The focused command from
the foundation receipt plus these files ran 240 candidate cases. Including the
existing hardware-worker tests ran 262 cases before the final gate.

| Check | Accepted result |
| --- | --- |
| `.venv/bin/ruff check .` | PASS |
| `.venv/bin/ruff format --check .` | PASS, 547 files |
| `.venv/bin/pyright` | 0 errors/warnings |
| Complete candidate selection | 240 passed |
| Candidate repeats | 25 x 240 passed |
| Existing direct backend/discovery/worker/runtime selection | 250 passed |
| `.venv/bin/pytest -q` | 4,859 passed in 893.51 seconds |
| Python physical-line limit | PASS, at most 400 per file |

The full run retained the two existing optional `coverage` skips, five hardware
deselections and nine dependency warnings. Product/test source was unchanged
through the quality, repeat and full checks. As before, local suite totals include
Python-file line-limit inventory cases, not just new behavior tests. The receipt
text was finalized afterward without changing product/test source.

A fake-only RPC smoke with the actual pinned OpenRazer `DockSettingsClient`
passed through the async runtime: inert startup/selection, all six explicit rates,
retained intent during unknown readiness, explicit restore and query-free close.
Every synthetic RPC ran on one non-event-loop thread. No live bus was contacted.

Ten counterfactual runtime safety mutations were detected in temporary source
copies, against a passing unmodified 240-case control: `off-event-loop`,
`bounded-admission`, `predispatch-epoch`, `late-completion`,
`cancelled-publication`, `bookkeeping-readiness`, `backend-retirement`,
`shutdown-shield`, `terminal-fence-failure`, and `unexpected-error-redaction`.
Removing the explicit shutdown-exception observation callback did not fail its
probe because `asyncio.shield` already observes the abandoned inner exception.
That callback remains as defense in depth; this redundant probe is recorded
separately, not counted as a detected mutation or a missing shutdown guarantee.

Accepted local receipts and hash-verified logs are beneath
`.git/opencode-validations/naga-v3-pro-dock-8k/2026-10-27/`:
`runtime-entry.json`, `runtime-final-checks.json`, `runtime-native-client.json`,
and `guards-verified/runtime-guard-sensitivity.json`. The original guard-probe
logs are retained too; the verified matrix explicitly distinguishes the redundant
observation callback from the ten independently sensitive guards.

The next application slice must compose exactly one candidate settings route
without concurrent direct ownership, then deliver capability-aware configuration,
IPC and GUI access. Default routing/activation, monitor wiring, profile/TOML
changes, input/remapping, packages and attended hardware acceptance remain gated.
No deployment, connected-device action or Git mutation occurred in this slice.

## Application Routing Slice (2026-10-27)

The separate source-only factory
`src/naga_control/application/candidate_factory.py` requires the exact boolean
`candidate=True`. Construction and `CandidateApplication.start()` do not discover
devices, load configuration, create a child, open input or query hardware. The
embedding caller must own the ordinary public service singleton before entering
hardware. This slice does not publish IPC or bypass the installed service; no
running legacy service can be adopted as a candidate child.

`select_route("direct" | "dock_settings", complete_topology)` is an explicit
request, not automatic transport preference or an OpenRazer daemon handover.
Validate exactly one supported physical route before constructing the selected
child. Direct/dock conflicts, duplicate parents, wrong-route requests, virtual
parents and incomplete direct input topology construct no destination. Lifecycle
callbacks only fence; they cannot discover, choose a replacement or restore.
If a child fence callback fails, the application still revokes its lease and
starts one owned cleanup attempt; the failure remains a replacement barrier.

The application owns fresh children through startup and teardown. It retires the
source lease synchronously, joins old worker/input cleanup, then and only then
constructs the destination. At most one route transition is admitted; a concurrent
request gets a fixed busy error rather than an unbounded queue. Cancellation of
a selection/stop waiter cannot abandon the owned startup or shutdown. Failed or
cancelled cleanup remains a terminal replacement barrier, including when a later
legacy `stop()` would otherwise return without repeating its original failure.

The direct candidate still uses `NagaService`, its mode readback gate, original
profile application, and normal proxy-before-grab/held-key checks. A candidate-only
backend lease fences each hardware operation before and after execution, and the
input factory/source opener check that same lease. Retirement during blocked
selection cannot proceed into mode writes, profile application or a new input
session. Already admitted physical operations are drained, not recalled or
retried. The existing default factory, direct runtime, backend, input readers,
forwarders, signature tables, permissions and CLI remain unchanged.

The dock child composes the validated `DockSettingsRuntime` and polling adapter,
with no input/session factory, configuration load, mode call or implicit setting
read/write/restore. Application snapshots retain separate direct hardware and
dock polling payloads. Direct hardware availability is not proof that its mode or
remapping gate passed. Outer application epochs, child runtime epochs and native
daemon registration generations are separate lifetimes. Old polling outcomes
cannot publish into a new route, and cancellation/availability errors clear old
application observations without letting a bookkeeping query establish readiness.

This is a fresh-owner, same-application exclusivity boundary, not a global process
lock, automatic daemon receiver/dock handover, route migration, or permission to
run beside an installed hardware-owning service. Service-singleton IPC wiring,
capability-aware configuration, GUI delivery, packaging and attended hardware
acceptance remain separate gates.

### Routing Software Receipt

The entry manifest matched all 608 files in the accepted runtime inventory. Work
remained on `main` at `db431929825216317a3817f60f1ff751d54858fa`, with no staging,
commits, branch changes or pushes. All pre-existing product/test files stayed
byte-identical; only this plan changed. New routing code is in
`src/naga_control/domain/candidate_routes.py` and the application modules
`candidate_factory.py`, `candidate_routes.py`, `candidate_topology.py`,
`candidate_owners.py`, and `route_lease.py`.

```bash
.venv/bin/pytest -q tests/test_candidate_routes.py \
  tests/test_candidate_route_ownership.py tests/test_candidate_direct_factory.py \
  tests/test_candidate_route_polling.py
```

These four test files add 50 routing cases, using `tests/candidate_route_fakes.py`
and the existing synthetic OpenRazer/input helpers. Real `NagaService`, hardware
worker, direct mode readback and candidate polling composition run against fakes;
no live bus, input descriptor, udev stream or connected device is used.

| Check | Accepted result |
| --- | --- |
| `.venv/bin/ruff check .` | PASS |
| `.venv/bin/ruff format --check .` | PASS, 558 files |
| `.venv/bin/pyright` | 0 errors/warnings |
| Routing cases above | 50 passed |
| Complete candidate selection | 290 passed |
| Candidate repeats | 25 x 290 passed |
| Existing direct backend/discovery/worker/runtime/factory selection | 251 passed |
| `.venv/bin/pytest -q` | 4,922 passed in 863.66 seconds |
| Python physical-line limit | PASS, at most 400 per file |

The full suite retained two existing optional `coverage` skips, five hardware
deselections and nine dependency warnings. Its count includes local Python-file
line-limit inventory cases. Product/test source was unchanged through all final
checks; only this receipt text was finalized afterward.

Thirteen safety mutations in temporary source copies were detected against an
unmodified 290-case control: `explicit-opt-in`, `complete-topology`,
`physical-parent`, `source-drain`, `cleanup-quarantine`, `startup-rollback-barrier`,
`direct-hardware-lease`, `application-epoch`, `late-application-polling`,
`retire-before-callback`, `shutdown-shield`, `no-fabricated-mode`, and
`inert-dock-selection`. The last two deliberately introduce forbidden mode/implicit
read behavior. The initial integration-only lease-removal probe remained green
because the worker topology fence also prevented the next operation; the verified
matrix uses the existing lower-level lease test to independently detect that
removal. The original probe logs are retained, not counted as a detected mutation.

A separate fake-only smoke passed the actual pinned native `DockSettingsClient`
through application routing, runtime and polling adapter: inert startup/selection,
six explicit rates, explicit restore, one off-event-loop RPC thread, and no extra
RPC during explicit dock-to-direct source cleanup. It did not contact a live bus
or establish hardware/daemon handover acceptance.

Accepted manifests, commands and hash-verified logs are beneath
`.git/opencode-validations/naga-v3-pro-dock-8k/2026-10-27/routing/`:
`routing-entry.json`, `routing-final-checks.json`, `routing-native-client.json`,
and `guards-verified/routing-guard-sensitivity.json`. All new files remain
uncommitted. No installation, module load, production restart, pairing, scan,
native daemon handover, input grab or connected-device action occurred.

Next: capability-aware configuration and IPC/singleton composition, then GUI
access. Preserve explicit-only dock intent and restore, reject unsupported direct
rates without clamping, and do not turn GUI startup or topology events into route
selection or writes. Default activation and attended hardware remain gated.

## Candidate Configuration And IPC Slice (2026-10-27)

The source-only `CandidateControl` owns a fresh application and a single off-loop
topology executor. Only an explicit `SelectRoute` inventories topology. One owned,
shielded selection may be pending; competing requests fail busy. Cancellation,
lifecycle invalidation and shutdown fence the epoch before a late inventory can
construct a child. Shutdown joins discovery and application cleanup; cancelling
a caller does not abandon that work. Native calls retain the existing bounded
settings worker, registration/lease checks and no-retry policy.

### Requested-Only Command/Export TOML

`config/candidate_polling.py` is a strict in-memory codec, not a storage adapter,
profile migration or daemon configuration overlay. Its entire schema is:

```toml
schema_version = 1

[polling]
requested = 8000
```

The UTF-8 document limit is 4,096 bytes. Exactly `schema_version` and the `polling`
table are required. The only optional table key is `requested`, a native integer
in `125, 500, 1000, 2000, 4000, 8000`. Unknown fields, observations, revisions,
identity, persistence flags, malformed TOML and coercions are rejected. Omitting
`requested` exports unknown/unqueried intent; applying that document is invalid,
never a default or reset. Normal `Profile.poll_rate`, the legacy TOML codec and
the direct service remain capped at `125/500/1000` and otherwise unchanged.

`GetPollingConfiguration` reads cached native requested intent only. Selection
does not fetch intent, so an empty table is valid until an explicit read/state
operation has returned it. A bookkeeping query can expose loaded or pending
intent without making settings ready or confirming a write. Applying an explicit
rate requires the selected ready dock and its advertised rate; direct routes
reject this candidate polling format. Restore remains explicit, without a
missing-value default, and requires the complete native six-rate advertisement.

This TOML is only an explicit command/export document. No Naga default file,
path API, file read/write, migration, automatic apply or automatic restore is
introduced. OpenRazer alone owns durable requested intent through its separately
selected candidate file. Observations remain memory-only.

### Candidate1 Session Contract

`CandidateSessionHost` claims the ordinary `org.nagacontrol.Service1` singleton
with `DO_NOT_QUEUE` before entering controller/fence startup. A fresh dedicated
bus connection must receive `PRIMARY_OWNER`; `ALREADY_OWNER`, queued and incumbent
replies are rejected. It exports only `/org/nagacontrol/Candidate1` with interface
`org.nagacontrol.Candidate1`, not the legacy Service1 interface or object path.
There is no private singleton that would allow competing with the installed service.

| Method | Input signature | Output signature | Meaning |
| --- | --- | --- | --- |
| `GetSnapshot` | empty | `s` | Whitelisted snapshot JSON, no discovery or native I/O |
| `GetPollingConfiguration` | empty | `s` | Cached requested-only TOML |
| `SelectRoute` | `ts` | `s` | Expected application generation, explicit `direct` or `dock_settings`; snapshot JSON |
| `ReadPolling` | `t` | `s` | Current application generation; explicit observed read |
| `GetPollingState` | `t` | `s` | Current application generation; native bookkeeping only |
| `ApplyPollingConfiguration` | `ts` | `s` | Current application generation, requested-only TOML; explicit write |
| `RestorePolling` | `t` | `s` | Current application generation; explicit native restore |
| `PrepareShutdown` | empty | empty | Close admission and join cached owned cleanup before ACK |
| `Exit` | empty | empty | Allowed only after a successful prepare; request host exit |

The unsigned-64 generation is the outer application's epoch, **not an intent
revision CAS**, native registration generation, or proof of hardware readiness.
No expected intent revision is invented for version-1 native restore. Requests
using stale epochs fail before discovery/native admission. The default 16-call
RPC bound includes startup waiters. Startup is gated until all required fences
are active; failure/shutdown terminally closes ordinary RPC admission. Pending
native work remains owned by its underlying worker after caller cancellation.

Snapshot schema 1 explicitly separates route, outer epoch, direct hardware state,
dock runtime/native registration generations, supported rates and settings
readiness. Polling requested/revision/observed/status/pending/persistence fields
stay separate. Serials, USB paths, raw error messages and lease objects are not
serialized. Dock mode/remapping flags remain false; direct input readiness is
`not_exposed`, never inferred from hardware availability.

Errors use `org.nagacontrol.Candidate1.Error` with fixed `Busy`,
`StaleGeneration`, `NotSupported`, `NotReady`, `InvalidConfiguration` or
`Unavailable` messages. Raw backend/document details are not returned.

The host watches broker loss even during blocked fence startup, owns partial
startup rollback, and shields/joins finalization and the name-release roundtrip
against caller cancellation. Failed resource cleanup remains cached and blocks
`Exit`; an uncertain cleanup retains a still-live singleton connection. The host
object must stay owned for quarantine: there is no force-release/recovery API.
Broker/transport loss inherently cannot retain a name while old work drains,
so this is not a universal cross-process hardware lock.

Both bus and lifecycle-fence factories are **required explicit ports**. An
embedding bus factory must supply a fresh dedicated connected bus and clean up
failed acquisition before transfer. Fence factories own construction failures;
returned fence owners must tolerate interrupted startup, join stop, deliver
callbacks on the owning event loop, and retire callbacks before stop completes.
Fences cover physical USB topology, OpenRazer owner and logical-device changes;
they invalidate only, never scan, select, hand over, restore or mutate hardware.
There is no production bus/monitor default, optional/no-op fencing policy, new
CLI switch, service activation or candidate client/GUI in this slice. Live fence
adapters and installed startup wiring must be implemented and separately
validated before any connected-device use. GUI, packaging and announced attended
hardware acceptance remain separate gates.

### Configuration/IPC Software Receipt

Entry matched all 619 files in the accepted routing inventory. The checkout
remains `main` at `db431929825216317a3817f60f1ff751d54858fa`, with no staging,
commits, branch changes or pushes. All pre-existing product/test files remain
byte-identical; only this plan changed. Six new modules are additive:
`domain/candidate_polling.py`, `config/candidate_polling.py`,
`application/candidate_control.py`, and `ipc/candidate_snapshot.py`,
`ipc/candidate_service.py`, `ipc/candidate_server.py`, under `src/naga_control/`.

```bash
.venv/bin/pytest -q tests/test_candidate_polling_configuration.py \
  tests/test_candidate_control.py tests/test_candidate_ipc_service.py \
  tests/test_candidate_ipc_host.py tests/test_candidate_ipc_private_bus.py
```

These five files add 120 cases using `tests/candidate_ipc_fakes.py` and existing
route/native/input doubles. Two tests use an owned isolated `dbus-daemon`
session broker at an explicit private socket beneath `/tmp/opencode`, never the
host session bus. They exercise actual exported RPCs and incumbent singleton
rejection, with all hardware, input and topology boundaries fake. No device
nodes, host udev streams or running services were contacted.

| Check | Accepted result |
| --- | --- |
| `.venv/bin/ruff check .` | PASS |
| `.venv/bin/ruff format --check .` | PASS, 570 files |
| `.venv/bin/pyright` | 0 errors/warnings |
| Complete candidate selection | 410 passed |
| Candidate repeats | 25 x 410 passed |
| Existing direct backend/discovery/worker/runtime/factory selection | 251 passed |
| `.venv/bin/pytest -q` | 5,056 passed in 703.80 seconds |
| Python physical-line limit | PASS, at most 400 per file |

The full run retained two existing optional `coverage`-unavailable skips and five
hardware deselections. Its 24 dependency deprecation warnings comprise 18
`dbus_next.service` decorator warnings and six `asyncio.iscoroutinefunction`
warnings exercised by the private-bus RPC test. The total includes dynamically
discovered Python-file line-limit cases, including local validation scripts;
it is not a count of new behavior tests alone. All 631 repository-file hashes
were unchanged through the quality, repeated, direct and full gates. Only this
receipt text/status was finalized afterward, without product/test changes.

Sixteen safety counterfactuals in temporary source copies were detected against
a passing unmodified 410-case control:

- `document-byte-bound`, `requested-only-schema`, `native-generation`,
  `outer-generation`, `off-loop-topology`, `late-topology-fence`;
- `cancelled-selection-fence`, `advertised-capability`, `bounded-rpc-admission`,
  `startup-readiness`, `fresh-primary-singleton`, `cleanup-name-quarantine`;
- `prepare-shield`, `no-input-ack`, `snapshot-privacy`, `fixed-public-error`.

The removed call bound and weakened singleton guard fail bounded response
deadlines instead of returning the required immediate rejection. Every mutation
failed its named tests, not import/collection; all 17 control/mutation log hashes
and the unchanged checkout sources were verified.

A separate fake-only smoke passed the actual pinned native `DockSettingsClient`
through the exported Candidate1 methods, host, controller, routing, runtime and
adapter: inert startup/selection, all six explicit rates, cached requested intent
during unknown readiness, explicit read/recovery then restore, and query-free
prepare/exit. All synthetic native RPCs ran on one non-event-loop thread. No
live OpenRazer bus or device was involved.

Accepted local receipts and hash-verified logs are retained beneath
`.git/opencode-validations/naga-v3-pro-dock-8k/2026-10-27/ipc/`:
`ipc-entry.json`, `ipc-final-checks.json`, `ipc-guard-sensitivity.json`,
`ipc-native-client.json`, `ipc-review.json`, and `ipc-final-inventory.json`.
All candidate files remain uncommitted. No installation, module load, production
restart, pairing, scan, native handover, input grab or connected-device action
occurred.

Next is source-only candidate client/GUI integration, without making startup a
route selection or settings apply. Production physical/OpenRazer fencing and
installed startup wiring remain mandatory separate work before live use. Default
activation, package promotion, dock input/remapping and attended hardware
acceptance remain gated; passing this software checkpoint grants none of them.

## Source-Only Candidate Client And GUI Slice (2026-10-28)

This additive slice leaves `gui/app.py`, the default launcher, legacy IPC/client,
service factories, direct input/backend, native package pins and permissions
unchanged. It supplies an embeddable candidate panel, not a new installed GUI
entry point or permission to connect to hardware.

### Existing-Owner Client And Wire Views

`ipc/candidate_client.py` accepts an explicitly supplied bus. Connection first
uses the bus daemon's `GetNameOwner` (which cannot activate a service), requires
an existing unique owner, introspects Candidate1 on that unique name, and
rechecks ownership before returning. All subsequent RPCs use that same proxy;
there is no well-known-name fallback, legacy-interface fallback, activation,
automatic reconnect or replay. A replacement service can reset its application
generation to zero without becoming the old client's destination.

The client exposes the nine existing Candidate1 methods with strict native
generation/document admission, typed results and fixed errors. It preserves
cancellation and never retries a call or negotiates hardware implicitly. Exported
TOML is reparsed and canonically serialized as requested-only data, so arbitrary
comments/formatting are not passed through to widgets.

`ipc/candidate_state.py` validates at most 8,192 UTF-8 bytes of snapshot JSON,
rejects duplicate/unknown keys, private identity, unsupported schemas, coerced
scalars and inconsistent route/status/flags. It reuses the domain polling
invariants: requested/revision, observed/status, pending and persistence remain
separate. Outer application, dock runtime and native registration generations
are not interchangeable. Dock mode/remapping must remain false; direct input
readiness must be exactly `not_exposed`. Direct polling remains limited to the
three legacy rates. Malformed responses never become apply acknowledgement.

### Explicit Presentation And Lifetime Ownership

The Qt-free `gui/candidate_model.py` stores immutable presentation snapshots and
exact session/generation tokens. `gui/candidate_presenter.py` admits only one
owned command, without an unbounded GUI queue. Connection fetches a cached
snapshot only; construction, display, refresh and draft edits cannot select a
route, read hardware, apply settings or restore intent. Each such hardware action
requires its own explicit request, captured against the displayed generation.
The service remains authoritative and repeats its own capability/epoch checks.

Only advertised ready dock rates are applicable. Restore additionally needs known
requested intent and the complete six-rate advertisement. Empty intent and direct
routes do not choose a rate or bypass mode/remapping. Bookkeeping can retain
requested intent while readiness is unknown, but cannot enable Apply. A remote
failure clears the displayed hardware authority without automatic refresh/retry.
The same-owner generation high-water mark survives that error; a later response
cannot silently go backwards. Explicit disconnect/reconnect begins a separate
client session, not an intent-revision CAS or acknowledgement.

The required `open_client(invalidate)` factory transfers one `CandidateConnection`
with an async joined close callback. Before transfer it must establish owner and
broker-loss observation for the exact client, clean up failed acquisition, and
deliver invalidation on the presenter's owning asyncio loop. Close retires those
callbacks and joins the bus/observer resources, never the service. No production
opener, bus address, owner-watch implementation or no-op default is supplied.
The tests inject those ports; live wiring remains separately gated.

Invalidation, disconnect, cancelled command waiters and terminal GUI close revoke
the client session immediately. Late factory results are closed without an initial
query; late successes/errors cannot repopulate the view. Disconnect owns close
and joins the pending command before allowing a fresh connection. Cancelling a
disconnect waiter cannot cancel that drain. A failed close is remembered, retains
the connection in quarantine and blocks reconnect; there is no force-recovery
API. The embedding owner must retain the presenter until cleanup is joined or
its failure is explicitly handled. Cancellation cannot recall a dispatched native
mutation or prove hardware rollback.

### Candidate Panel Boundaries

`gui/candidate_window.py` renders the immutable model via queued Qt signals and
submits intent through the existing `Runner` port. No widget imports a hardware
adapter, opens a device or calls OpenRazer. It contains explicit Connect,
Disconnect, snapshot Refresh, route Select, observed Read, intent State, Apply,
Restore and cached TOML Export actions. No timer, automatic startup request,
service start/stop/restart, installation or autostart preference is added.

The route and rate boxes start with no selection. The six known rates remain
visible, with unadvertised choices disabled; there is no 1,000/8,000 Hz default or
clamping. Same-epoch unsupported drafts stay visible but cannot apply. A changed
session/generation clears the rate draft rather than carrying it into a replacement.
Requested intent/revision, observed rate/status, pending and remembered persistence
have separate labels. Persistence is not advertised as current file freshness or
hardware confirmation. Mode control remains disabled; dock remapping is unsupported
and direct input readiness is explicitly not exposed.

Window closure detaches its model listener and submits terminal presenter close
only; it never calls `PrepareShutdown` or `Exit`. Already active service settings
and mappings therefore survive GUI closure. The caller must keep the runner alive,
retain the presenter, and join its close **before** stopping the worker loop.
Failure to submit close emits `cleanup_failed` without raw exception details and
does not establish successful resource release. Repeated window close is inert.
There is intentionally no candidate `main`, installed launcher or default bus
connection in this checkpoint. Physical/OpenRazer service fences, real client
owner observation and production startup integration still require their own
review and validation before an announced attended hardware checkpoint.

### Client/GUI Software Receipt (2026-10-29)

The original entry matched all 631 files in the accepted IPC inventory. Work
remained on `main` at `db431929825216317a3817f60f1ff751d54858fa`, without staging,
commits, branch changes or pushes. New product modules are
`src/naga_control/ipc/candidate_client.py`, `ipc/candidate_state.py`,
`gui/candidate_model.py`, `gui/candidate_presenter.py` and `gui/candidate_window.py`
(the shortened paths share the same `src/naga_control/` prefix).

```bash
.venv/bin/pytest -q tests/test_candidate_client_state.py \
  tests/test_candidate_client.py tests/test_candidate_client_private_bus.py \
  tests/test_candidate_presenter.py tests/test_candidate_window.py
```

These five files add 119 cases with `tests/candidate_gui_fakes.py` and
`tests/candidate_client_bus_fakes.py`. The panel runs offscreen, including one
actual background-loop/queued-main-thread delivery test. Three typed-client
integration tests use a dedicated private broker configured without standard
service directories or activation includes. Absent service, real wire roundtrip,
and replacement-owner generation reset are covered, with all topology, hardware,
native operations and input owners fake. The host session bus is never used.

The checkout changed during the first full run because another agent was adding
the separate transport-handover candidate. All 643 files in the original GUI
freeze remained byte-identical, but the new paths invalidated repository-wide
source integrity. The 5,189-test pass is retained as **rejected**, not final
acceptance. The user subsequently confirmed that agent had finished and pointed
to [its receipt](transport-handover-interoperability.md). No handover file was
edited, adopted into the candidate GUI, or promoted by this slice.

The first shared-tree retry preserved source integrity but failed one unchanged
installer test: `test_dpkg_malformed_rows_unknown` used truncated randomized
hashes for temporary directory names, and two malformed rows collided before
installer assertions executed. With explicit user approval, only that test's
directory naming was changed to unique enumerated cases, and
`tests/test_installer_inventory_case_names.py` added a forced-collision regression.
All existing assertions are AST-identical; installer product code is unchanged.
The regression failed against the original in-memory test body with
`FileExistsError`, then the corrected installer selection passed 28 tests. A
missing annotation in the new regression helper was caught by Pyright before
the next full suite started; its corrected typed version passed all gates below.
Earlier failure/quality logs remain retained, not relabelled as green.

| Check | Accepted corrected shared-tree result |
| --- | --- |
| `.venv/bin/ruff check .` | PASS |
| `.venv/bin/ruff format --check .` | PASS, 607 files |
| `.venv/bin/pyright` | 0 errors/warnings |
| Complete candidate selection | 529 passed |
| Candidate repeats | 25 x 529 passed |
| Existing direct backend/discovery/worker/runtime/factory selection | 251 passed |
| Legacy GUI/model/presenter/worker/IPC client selection | 55 passed |
| Default handover coexistence selection | 79 passed, 17 opt-in interop skips |
| `.venv/bin/pytest -q` | 5,295 passed in 884.80 seconds |
| Python physical-line limit | PASS, at most 400 per file |

The accepted gate retained the usual HOME, removed inherited `DBUS_*` variables
and did not set `NAGA_HANDOVER_PRODUCER_SOURCE`. The full suite had 19 skips:
two existing optional `coverage`-unavailable cases and 17 explicitly opted-in
handover producer/consumer interop cases. Five hardware tests stayed deselected.
The 35 dependency warnings were 18 service-decorator deprecations plus 17
`asyncio.iscoroutinefunction` deprecations from the candidate private-bus tests.
There were no unawaited-coroutine warnings in the accepted checks. Suite totals
include dynamically discovered Python line-limit cases, including retained local
validation scripts, not just new behavior tests.

All 668 shared repository-file hashes were unchanged throughout the accepted
quality, focused, repeated, direct, legacy, coexistence and full gates. Only this
plan's receipt/status was finalized afterward. The only modified pre-existing
tracked file is the user-approved installer test correction; all earlier
candidate files, unrelated investigation notes, handover files and package pins
are otherwise preserved. This complete default regression pass does not resolve
the separate handover receipt's provider quarantine/release-proof, production
adapter, native interop or hardware acceptance limits.

Eighteen isolated safety mutations were detected against an unmodified 529-case
control; checkout product/test files were never mutated by the probes:

- `wire-whitelist`, `wire-duplicates`, `no-dock-mode-authority`,
  `unique-owner-proxy`, `owner-acquisition-race`, `canonical-export`;
- `no-implicit-selection`, `displayed-epoch`, `late-view-publication`,
  `generation-high-water`, `apply-readiness`, `restore-advertisement`;
- `disconnect-shield`, `cleanup-quarantine`, `owner-loss-fence`,
  `gui-close-not-service-stop`, `queued-intent-capture`, `no-rate-default`.

Each failed its named tests rather than import/collection. All 19 control/mutation
log hashes were verified, and the product hashes remain exactly those exercised
by the accepted shared-tree gates.

A separate offscreen fake-only smoke passed the actual pinned native
`DockSettingsClient` through the panel, presenter, typed client, exported Candidate1,
host, controller, routing, runtime and adapter. Construction/connect/selection
were settings-I/O-free; six explicit GUI rates, retained requested intent during
unknown readiness, explicit read then restore, and canonical identity-free export
passed. All synthetic native RPCs ran on one non-event-loop thread. GUI close
made no native RPC and left the fake service running; no live OpenRazer or device
was involved.

Original GUI entry, probes, native smoke and rejected source-integrity evidence
are under `.git/opencode-validations/naga-v3-pro-dock-8k/2026-10-28/gui/`.
The shared retry and approved installer correction evidence are under
`2026-10-29/gui-shared/`, relative to that validation root. The accepted receipt
and finalized inventory are `corrected-v2/gui-final-checks.json` and
`corrected-v2/gui-final-inventory.json`; earlier `gui-final-checks.json` and
`corrected/gui-final-checks.json` are not acceptance. No Git checkpoint,
installation, module loading, live service/daemon restart, pairing, scan,
handover, input grab or connected-device action was performed by this slice.

Next is reviewed production lifecycle/owner observation and explicit candidate
startup composition, preserving required fences and singleton ownership. This
source-only panel is not installed or wired into the default GUI. Default
activation, package promotion, dock input/remapping and announced attended
hardware acceptance remain separate gates. No automatic next hardware wave or
permission to run alongside an installed hardware-owning service is implied.

## Passive Lifecycle Adapter Slice (2026-10-29)

This slice supplies actual passive subscription/reader adapters on explicit ports,
not an installed service or GUI entry point. Existing factories, default monitors,
CLI/launchers, input discovery/forwarding, package pins, configuration and the
separate transport-handover candidate remain unchanged. No native owner is
adopted, scanned, handed over or restored automatically.

### D-Bus Observation And Ownership

`ipc/candidate_watch.py` supports exactly two watched names. It installs the
message handler and bounded fixed match-rule set before `GetNameOwner`, which
cannot activate either service. Replies must come from the bus daemon. Owner
signals require the daemon sender, exact path/interface/member/signature and
three native strings; device signals require the current unique Razer owner,
exact root path/interface/member and empty payload. No display-name or serial
heuristic is used, and no `getDevices`, settings or mode method is called.

- For `org.razer`, absence at startup is valid bookkeeping, not settings readiness.
  Owner changes update only the watched unique-name record and invalidate the
  application. `device_added`/`device_removed` invalidate only. No event schedules
  inventory, creates an OpenRazer client, selects a route or performs RF traffic.
- For `org.nagacontrol.Service1`, an existing unique owner is required. Any owner
  change permanently retires that client's watch, including loss/reacquisition by
  the same unique connection. No fresh lookup can silently reopen it.
- Ownership is rechecked across resolution/introspection. Broker loss invalidates
  the binding and notifies its outer owner. No callbacks can revive a retired
  watch, and normal teardown cannot be mistaken for a new loss/recovery event.

`ipc/candidate_watch_owner.py` owns one dedicated bus plus its subscriptions.
Close retires callbacks/admission synchronously, joins subscription startup,
attempts handler removal and every entered match removal, then disconnects the
bus and joins its disconnect notification. Subscription cleanup does not cancel
the bus library's shared disconnect future. After confirmed broker loss there
are no remote remove-match calls on the dead transport. An uncertain match may
be absent; only the exact `MatchRuleNotFound` removal result is harmless.

Close is one retained attempt. Ordinary teardown failures do not skip later
steps; the fixed cleanup outcome is cached and replayed without retry. A failed
disconnect is not represented as clean release. Ownership must remain retained
for operator/process recovery when cleanup is uncertain. Error messages and
displayed tracebacks contain no raw transport/device payload.

The small `service/candidate_tasks.py` completion-only join waits on retained
tasks without propagating waiter cancellation into them or creating abandoned
error-bearing futures. This also avoids Python 3.14's `shield` diagnostics for an
owned startup error after its waiter was cancelled. It does not modify private
asyncio attributes, suppress loop errors or change the existing runtimes. New
tests assert zero loop exception-handler records across startup/cancel/teardown.

### USB Observation And Fail-Closed Service Composition

`adapters/evdev/candidate_usb_fence.py` borrows an explicitly supplied pyudev
monitor and owns only its asyncio reader registration. The explicit monitor
constructor requires a context and uses the public `udev` event source, not the
early kernel source. No default context or initial inventory is created.

**Every USB topology event conservatively invalidates the selected route.**
This deliberately includes unrelated USB changes: they can require explicit
route reselection. The adapter does not infer identities from removal-time
sysfs attributes, names, transient input paths or partially removed ancestors.
An event grants no hardware/input authority and does not widen device discovery.
No input node, settings endpoint or physical mouse is opened or queried.

Each readiness callback drains at most 32 nonblocking monitor events, with no
task per event or unbounded queue. Stop retires callbacks first and removes the
stored fd registration once, rather than calling `fileno` again after possible
reuse. A failed removal is retained. The embedding owner must keep the borrowed
context/monitor alive until stop completes, and retain them on failed cleanup.
It must not close pyudev's fd behind libudev or release the monitor early; no
private pyudev unref API or raw fd close is used here.

`ipc/candidate_fences.py` combines that USB fence with a separately owned passive
Razer bus watch. Its constructor requires all of:

- the application invalidation hook;
- `close_admission`, wired to the host interface's terminal readiness gate;
- the same `asyncio.Event` passed to `CandidateSessionHost.run(stop_event)`;
- a dedicated connected-bus factory, with no production/session default;
- a borrowed USB monitor kept alive by the embedding owner.

Normal topology/owner/device events invalidate only. An observation-source fault
synchronously closes RPC admission, invalidates the old application lease, then
sets the host stop event. Merely invalidating once while permitting fresh route
selection with broken fences would be unsafe. The actual host composition is
tested: source loss cannot admit `SelectRoute`, all owned worker/input cleanup
joins, and failed source cleanup retains the still-live service singleton.

Partial startup is owned before its first await. Cancellation retires callbacks
and joins a bus factory that returns late before releasing the singleton. Already
admitted subscription bookkeeping may finish and is undone; it is not recalled,
and cannot proceed to hardware discovery or mutation. Both sources receive their
cleanup attempt despite an ordinary error in either one. The embedding bus
factory owns failures before returning its connection.

### Source-Only Watched GUI Opener

`ipc/candidate_client_connection.py` supplies a long-lived
`CandidateClientConnector`. It observes the service before resolution and
introspection, pins the unique proxy, verifies ownership again and fences every
RPC before admission and after both success and failure. Old in-flight outcomes
cannot become readiness after an owner change or same-unique reacquisition.
No address selection, activation, automatic reconnect, legacy fallback, route
selection, settings query, apply or restore belongs to construction.

The connector permits one pending acquisition/owned connection. Interrupted
construction joins teardown despite repeated caller cancellation. If cleanup
fails before any connection was returned, the connector still retains that
owner and blocks another open. A successful transferred connection retains its
bound close owner; only successful close clears it. There is no force-release or
cleanup retry API. Calling final connector close while acquisition is still
active reports busy, not a false clean ACK.

`gui/candidate_connection.py` is the Qt-free `CandidateGuiConnector` glue for the
existing presenter's required `open_client(invalidate)` port. Its bus factory is
mandatory. Broker/owner loss immediately clears the presented authority and drains
the old client without reconnect/replay; service mappings/settings continue.
The embedding owner must retain both connector and presenter, join presenter
acquisition/close first, then join connector close **before** stopping the worker
loop. Constructor-failure quarantine must not be discarded merely because no
`CandidateConnection` was returned to the presenter.

No default GUI/service now invokes these adapters. Explicit candidate startup
composition, root/user/session preflight, borrowed-monitor lifetime ownership,
and installed shutdown orchestration remain the next reviewed source-only gate.
The default service singleton and direct mode/input checks are not bypassed.
Live bus/udev observation was not run as validation; all events and hardware
boundaries were fake, except owned activation-free private-bus framing tests.

### Lifecycle Software Receipt (2026-10-30)

The original lifecycle entry matched all 668 files in the accepted client/GUI
inventory. Work stayed on `main` at
`db431929825216317a3817f60f1ff751d54858fa`, without staging, commits, branch changes
or pushes. Eight new product modules are additive under `src/naga_control/`:

- `domain/candidate_lifecycle.py` and `service/candidate_tasks.py`;
- `adapters/evdev/candidate_usb_fence.py`;
- `ipc/candidate_watch.py`, `ipc/candidate_watch_owner.py`,
  `ipc/candidate_fences.py` and `ipc/candidate_client_connection.py`;
- `gui/candidate_connection.py`.

```bash
.venv/bin/pytest -q tests/test_candidate_bus_watch.py \
  tests/test_candidate_usb_fence.py tests/test_candidate_client_connection.py \
  tests/test_candidate_service_fences.py \
  tests/test_candidate_lifecycle_private_bus.py \
  tests/test_candidate_lifecycle_tasks.py
```

These six files add 56 lifecycle cases using `tests/candidate_lifecycle_fakes.py`
and existing candidate helpers. Three integration cases use owned activation-free
private brokers: actual Razer device-signal routing, candidate service replacement,
and same-unique loss/reacquisition. USB readiness, topology, native hardware and
input boundaries are fake. Tests require zero loop exception-handler records;
no host bus, live udev stream or device node was used.

The initial global preflight was rejected because another agent was finishing
transport-handover release tests/helpers; its temporary Pyright failures were not
waived or edited. No full lifecycle gate started against that moving tree. After
the user confirmed completion and froze the checkout, global quality passed and
a new 685-file shared manifest preserved the finished handover work. Its changed
receipt/server helper and two new release test/helper files remain separate from
this slice and are not integrated into the dock candidate.

| Check | Accepted frozen shared-tree result |
| --- | --- |
| `.venv/bin/ruff check .` | PASS |
| `.venv/bin/ruff format --check .` | PASS, 624 files |
| `.venv/bin/pyright` | 0 errors/warnings |
| Lifecycle cases above | 56 passed |
| Complete candidate selection | 585 passed |
| Candidate repeats | 25 x 585 passed |
| Existing direct backend/discovery/worker/runtime/factory selection | 251 passed |
| Legacy GUI/model/presenter/worker/IPC client selection | 55 passed |
| Default handover coexistence selection | 79 passed, 22 opt-in interop skips |
| `.venv/bin/pytest -q` | 5,371 passed in 708.96 seconds |
| Python physical-line limit | PASS, at most 400 per file |

Validation retained the usual HOME, stripped inherited `DBUS_*` variables and
`NAGA_HANDOVER_PRODUCER_SOURCE`, and used offscreen Qt with temporary private
resources beneath `/tmp/opencode`. The full suite retained 24 skips: two existing
optional `coverage`-unavailable cases and 22 explicit producer/consumer interop
cases. Five hardware tests stayed deselected. All 37 warnings were dependency
deprecations: 18 service-decorator warnings and 19 `asyncio.iscoroutinefunction`
warnings from private-bus RPC tests. No unawaited-coroutine or unobserved-task
warning was accepted. Totals include dynamically discovered Python-file line-limit
cases, including retained validation scripts, not only behavior tests.

All 685 repository-file hashes were unchanged throughout the accepted quality,
candidate, repeated, direct, legacy, coexistence and full gates. All 33 gate logs
and the independent probe/smoke evidence were hash-verified. Only this plan's
receipt/status was finalized afterward; product/test files were not changed.
Previously accepted candidate files, direct/default code, permissions and package
pins remain unchanged. The only modified pre-existing tracked file remains the
earlier user-approved installer test correction. All candidate files are still
uncommitted.

Sixteen isolated guard removals were detected against an unmodified 585-case
control, without mutating checkout product/test sources:

- `strict-daemon-reply`, `strict-owner-signal`, `terminal-client-owner`;
- `pre-rpc-binding`, `late-rpc-result`, `late-rpc-error`,
  `post-introspection-owner`;
- `synchronous-fault-gate`, `source-fault-stop`, `retired-usb-callback`;
- `stored-usb-fd`, `bounded-usb-drain`, `joined-owned-task`;
- `subscription-cleanup`, `failed-close-barrier`, `pretransfer-owner-retention`.

Each failed its named tests rather than import/collection. All 17 control/probe
log hashes and the exact exercised lifecycle source hashes match the accepted
shared freeze.

A separate offscreen fake-only smoke passed the pinned native
`DockSettingsClient` through the panel, presenter, watched connector, exported
Candidate1 methods, actual service-fence composition, controller and runtime.
Construction/connect/selection were settings-I/O-free; six explicit GUI rates
and explicit restore succeeded. Synthetic native RPCs were exactly `state`, six
`write` calls, `state`, then `restore`, all on one non-event-loop thread. USB
invalidation performed no discovery/native I/O; a stale displayed apply failed
before native admission. Client owner loss disconnected only the GUI, and service
observation loss closed the host without a native query. Disconnect waiters were
joined, not cancelled. This is not physical polling or live-service acceptance.

Evidence is retained beneath
`.git/opencode-validations/naga-v3-pro-dock-8k/`. Original entry, rejected concurrent
preflight and the 16-mutation receipt/logs are under `2026-10-29/lifecycle/`.
Accepted shared entry, `lifecycle-final-checks.json`, `lifecycle-native-client.json`,
`lifecycle-evidence-review.json`, `lifecycle-review.json` and finalized
`lifecycle-final-inventory.json` are under `2026-10-30/lifecycle-shared/`.
The default coexistence pass does not replace the separate handover receipt's
explicit producer interop evidence or resolve its broader production/hardware
limits. Broker loss still cannot guarantee a cross-process hardware lock while
old work drains.

Next is reviewed **explicit candidate startup composition**, including real
user/session/root preflight, retained borrowed-monitor lifetime and joined shutdown
ownership. It is not default activation or permission for connected-device use.
Installed wiring, package promotion, dock input/remapping and announced attended
hardware acceptance remain separately gated. No installation, module loading,
live service/daemon restart, pairing, scan, native handover, input grab or
connected-device action occurred in this lifecycle slice.

## Explicit Service Startup Composition (2026-10-30)

This is an embeddable source-only service owner, not a new `main`, CLI switch,
launcher, activation file or installed startup path. Candidate GUI process/worker
embedding and signal/installed-session orchestration remain separate work. No
default application, connected-bus or USB-resource factory is provided. The caller
must supply all three explicitly and request the exact boolean `candidate=True`.
Factories own failures before returning resources; retain the factory and startup
owner on uncertainty. No existing service or transport-handover owner is adopted.

### Process And Connected-Session Preflight

`ipc/candidate_preflight.py` reads only real/effective/saved user IDs and process
environment. All three IDs must be the same native positive integer. Root,
setuid/saved-root, sudo and pkexec launch contexts are rejected. An explicit
address must exactly match `DBUS_SESSION_BUS_ADDRESS`; there is no discovery or
fallback to a default, system or remote bus. Only a single local `unix:path` or
`unix:abstract` address, optionally carrying a valid broker GUID, is admitted.
Duplicate/unknown fields, fallback address lists and malformed escapes fail with
fixed errors. Addresses are not printed or persisted. This validates process
intent, not socket ownership or the trustworthiness of arbitrary same-user peers.

`ipc/candidate_startup_bus.py` owns exactly two one-shot acquisition slots: host
and observation. The required factory receives the explicit address and must
return a fresh dedicated **already connected** bus, owning pre-transfer failure
and interruption itself. No raw constructor, authentication, implicit bus address,
service activation, reconnect or acquisition retry is introduced here.

Each returned connection is owned before credential queries. The bus daemon must
confirm that both its own connection and this client's unique connection belong
to the admitted user. Replies require the exact daemon sender, method-return
shape and native UID. `GetId` must identify the same broker for both connections;
duplicate raw objects or unique connections cannot become the observer. Process
identity/address are checked again around acquisition. These are daemon-only
bookkeeping RPCs, not OpenRazer/device queries or hardware authority.

The wrapper owns one native disconnect waiter. Host/watch waiter cancellation
never cancels the library's shared disconnect future. Confirmed transport loss
rejects later calls, including the host's best-effort name-release flush, before
native I/O. Normal disconnect is attempted once and joined; uncertain failure is
retained, sanitized and replayed without a retry. Interrupted acquisition joins a
late factory return and its rollback before returning cancellation. Final close
also joins pending acquisition and cannot acknowledge clean release prematurely.

### Singleton, Monitor And Shutdown Ownership

`application/candidate_startup.py` provides `CandidateServiceStartup` and the
explicit `CandidateUsbResources(context, monitor)` lifetime pair. Construction is
inert. Run performs process preflight before invoking any supplied factory, then
composes the accepted controller, public `CandidateSessionHost` and actual passive
`CandidateServiceFences`. USB resource construction occurs only after the ordinary
`org.nagacontrol.Service1` singleton has been claimed with `DO_NOT_QUEUE`.
Incumbent refusal never creates a context/monitor or route. The factory supplies
fresh context/monitor resources without enumerating; their public pyudev lifetime
stays owned until joined cleanup, never by closing a libudev-owned fd manually.

The exact stop event passed to host run is wired into the service fences, and
their admission-closure hook is the actual host interface gate. Source cleanup
also includes failed observer-connection acquisition, so an uncertain failed
disconnect cannot disappear merely because the factory never returned a bus to
`CandidateServiceFences`. Such source/resource failures retain the still-live
singleton and all needed resource references.

Only explicit `SelectRoute` invokes the existing complete settings topology
inventory on the controller's worker. The resource pair survives reader removal
and pending topology/child-worker drain; it is not dropped when fence stop alone
finishes. Successful completion joins host cleanup and both disconnect owners
before releasing the startup resource pair. Cleanup failure retains it. No event,
startup, stop or rollback selects a route, changes mode, applies a profile,
queries settings, restores intent, pairs, scans or opens an input node. Explicit
direct selection retains the existing direct mode/profile/input safety behavior.

`request_stop()` is an owning-loop callback: it closes RPC admission and fences
the lease before setting the shared event. Run-waiter cancellation requests that
same stop and joins the owned run despite repeated cancellation. Close-waiter
cancellation cannot abandon the retained run. A later join observes its cached
outcome, never a restart. Wrong-loop access is rejected before mutating the owner.
Keep the owner, factory and event loop alive until successful joined close or
operator/process recovery; no force-release API is supplied.

Resource cleanup precedes explicit name release, but a later transport-disconnect
failure cannot retroactively retain a name already released after clean resource
drain. Broker loss also cannot retain a cross-process lock. Quarantine means
retained ownership/uncertainty, not universal physical exclusion or RF atomicity.
This slice does not implement a Qt process entry point, OS signal handlers,
session-manager activation, package promotion or attended hardware acceptance.

### Service Startup Software Receipt (2026-10-30)

Entry matched all 685 files in the accepted lifecycle inventory. Work remained on
`main` at `db431929825216317a3817f60f1ff751d54858fa`, without staging, commits,
branch changes or pushes. Three new product modules are additive:
`src/naga_control/application/candidate_startup.py`,
`src/naga_control/ipc/candidate_preflight.py` and
`src/naga_control/ipc/candidate_startup_bus.py`. Earlier candidate, default/direct,
handover, package-pin and permission files are unchanged; only this plan was
extended. All candidate changes remain uncommitted. The earlier approved installer
test correction is still the only modified pre-existing tracked file.

```bash
.venv/bin/pytest -q tests/test_candidate_preflight.py \
  tests/test_candidate_startup_bus.py tests/test_candidate_startup.py \
  tests/test_candidate_startup_races.py tests/test_candidate_startup_private_bus.py
```

These five files add 73 cases, using `tests/candidate_startup_fakes.py` and existing
helpers. Coverage includes strict root/session/address checks, daemon/client UID
and broker identity, fresh connection ownership, singleton-before-USB ordering,
inert startup, explicit off-loop topology, synchronous stop admission, late factory
return, repeated cancellation, failed acquisition/resource cleanup quarantine,
wrong-loop rejection, and context lifetime through reader detachment/worker drain.

Two cases use an owned activation-free private broker and the real unprivileged
process identity. Actual daemon credential checks, exported typed-client RPC,
incumbent refusal and native disconnect completion pass; all USB, topology,
OpenRazer and input resources remain fake. The tests assert zero loop
exception-handler records. No host session bus, live udev stream or device node
was used. This verifies process/session admission, not active-seat permissions,
native package compatibility or connected-device readiness.

An initial private transport-loss test exposed a dead-bus name-release write and
an unobserved dependency `BrokenPipeError`. The new wrapper now fences that call
before native I/O; the accepted host/default service were not edited. Earlier
development failures and corrected new-test assumptions/annotations are recorded
as superseded findings, not acceptance. In particular, a failed disconnect after
successful resource drain/name release retains objects, not the already released
singleton name; the test and contract explicitly preserve that limit.

| Check | Accepted frozen-source result |
| --- | --- |
| `.venv/bin/ruff check .` | PASS |
| `.venv/bin/ruff format --check .` | PASS, 633 files |
| `.venv/bin/pyright` | 0 errors/warnings |
| Startup cases above | 73 passed |
| Complete candidate selection | 658 passed |
| Candidate repeats | 25 x 658 passed |
| Existing direct backend/discovery/worker/runtime/factory selection | 251 passed |
| Legacy GUI/model/presenter/worker/IPC client selection | 55 passed |
| Default handover coexistence selection | 79 passed, 22 opt-in interop skips |
| `.venv/bin/pytest -q` | 5,455 passed in 913.88 seconds |
| Python physical-line limit | PASS, at most 400 per file |

The gate retained the usual HOME, stripped inherited `DBUS_*` variables and
`NAGA_HANDOVER_PRODUCER_SOURCE`, and used offscreen Qt/private temporary resources
beneath `/tmp/opencode`. Its 24 skips were two optional `coverage`-unavailable
cases and 22 explicit producer interop cases; five hardware tests stayed
deselected. All 39 warnings were dependency deprecations: 18 service decorators
and 21 `asyncio.iscoroutinefunction` warnings. No unawaited-coroutine or unobserved
task/future diagnostics were accepted. Totals include dynamically discovered
Python-file line-limit cases, including retained validation scripts, not just
new behavior tests.

All 694 source-file hashes were unchanged throughout the accepted quality,
candidate, repeated, direct, legacy, coexistence and full gates. All 33 gate logs,
17 control/probe logs and exercised source hashes were verified. Only this plan's
receipt/status was finalized afterward; product/test source stayed unchanged.

Sixteen isolated guard removals failed their named tests against an unmodified
658-case control, not import/collection:

- `exact-opt-in`, `non-root-identity`, `exact-session-intent`;
- `bus-user-credentials`, `credential-reply-sender`, `dedicated-raw-bus`,
  `same-broker`, `native-disconnect-waiter`, `dead-bus-flush`;
- `late-acquisition-retirement`, `synchronous-stop-admission`,
  `failed-observer-acquisition`, `resource-lifetime-completion`;
- `cancelled-run-join`, `owning-loop`, `pretransfer-owner-retention`.

A separate offscreen fake-only smoke passed the actual pinned native
`DockSettingsClient` through this startup/preflight/fence composition, exported
Candidate1, runtime and watched GUI. All process IDs, bus credentials/RPC peers,
USB records and devices in that smoke were synthetic. Startup/connect/selection
performed no native settings I/O; six explicit GUI rates and restore produced
exactly `state`, six `write` calls, `state`, `restore`, on one non-event-loop
thread. USB invalidation/stale apply performed no further inventory/native I/O;
GUI owner loss left the service running. Observation loss joined service/source
cleanup and native disconnect waiters without extra RPC or loop-error records.
This does not establish a production GUI entry point or physical acceptance.

Receipts, exact commands and hash-verified evidence are retained beneath
`.git/opencode-validations/naga-v3-pro-dock-8k/2026-10-30/startup/`:
`startup-entry.json`, `startup-freeze.json`, `startup-final-checks.json`,
`startup-guard-sensitivity.json`, `startup-native-client.json`,
`startup-evidence-review.json`, `startup-review.json` and
`startup-final-inventory.json`. `startup-development-findings.json` is explicitly
not acceptance. The separate handover producer interop/hardware limits remain
unchanged; default coexistence does not promote or integrate that candidate.

Next is reviewed candidate GUI/worker process embedding and explicit process-level
shutdown ownership, still source-only. Native connected-bus/USB factory
acquisition boundaries, OS signals, installed activation/orchestration, package
promotion, dock remapping and announced attended hardware acceptance remain
separate gates. No Git mutation, installation, module loading, live service/daemon
restart, connected-device action, pairing, scan, native handover or input grab
occurred in this startup slice.

## Candidate GUI/Worker Process Embedding (2026-10-30)

This additive slice supplies an explicit owner around the accepted panel,
presenter and watched client, not a new `main`, installed GUI, autostart path or
permission for hardware use. The existing `gui/app.py`, legacy `LoopWorker`,
CLI/launchers, service/default factories, direct input/backend, permissions,
package pins and separate handover candidate remain unchanged. No automatic
connection, route selection, settings query, profile apply or restore is added.

### Checked GUI Bus And Runtime Lifetime

`ipc/candidate_gui_bus.py` requires an explicit connected-bus factory and the
admitted process session. It reuses the accepted startup connection's daemon/client
UID, broker and process/address checks without claiming the service singleton.
Its GUI proxy adds introspection/proxy creation to that owned transport, and
rejects introspection after confirmed loss before a native write. An extra
completion-only observer joins the already protected disconnect task; it does
not create or cancel another native shared disconnect waiter.

Only an explicit presenter Connect requests a connection. After a clean explicit
disconnect, another explicit Connect may dispose the old completed owner and
acquire one fresh connection; there is no automatic reconnect or replay. Failed
factory/credential acquisition remains retained even if no GUI connection was
returned. Uncertain cleanup blocks replacement. Pre-transfer factory failure and
native connection/authentication construction remain the embedding factory's
responsibility, not a hidden default connection path.

`gui/candidate_runtime.py` constructs the existing model/presenter/watched
connector on the owned worker loop without connecting. Its one retained close
first joins presenter closure and pending acquisition, then connector closure,
then retained bus ownership. Every entered owner receives its cleanup attempt
despite ordinary failure; the fixed failed outcome is cached and replayed. A
presenter swallowing a displayed close error does not become cleanup proof: the
connector and factory owners still expose the retained uncertainty. Closing this
runtime never invokes service `PrepareShutdown`/`Exit` or changes mappings.

### Candidate-Only Thread And Shutdown Proof

The existing legacy worker cancels all loop tasks during stop; it is deliberately
not changed or used for this candidate's resource-release boundary.
`gui/candidate_worker.py` supplies a one-shot `CandidateGuiWorker` that owns its
loop/thread, initialization, runtime and submitted work. Two public reservations
bound one ordinary action plus a disconnect interrupt. Final shutdown has its own
retained slot and cannot be crowded out. Public concurrent Futures are already
running/non-cancellable handles: cancelling a waiter is not authority to abandon
the worker's admitted coroutine or a remote mutation.

Shutdown closes public admission first, joins late initialization, closes the GUI
runtime, and joins admitted commands. Remaining live loop tasks prevent a clean
result; they are not cancelled to manufacture success. Only successful ownership
proof permits stopping the loop, joining async-generator/default-executor
finalization, closing the loop and joining the actual thread. Timeout reports
pending and retains the thread/reference; it is not a false stop ACK and a later
join may succeed. Failed runtime or uncertain initialization cleanup retains the
live loop and its owners, with no retry, cancel-all or force-release API.

The caller must retain the worker and keep its embedding process alive until a
successful join or explicit operator/process recovery. Process termination is not
claimed to undo an already dispatched remote mutation. A thread/loop finalization
failure is also not success, even after application resources have drained.

### Explicit Signal Leases And Qt Main-Thread Embedding

`application/candidate_signals.py` owns exactly two explicit registrar leases,
SIGINT and SIGTERM. Its required registrar must reject incumbents, own partial
construction failure, deliver callbacks on the embedding thread/loop and release
only the exact returned registration token. It must never clear or restore over
a replacement handler. No native OS registrar or global signal mutation is
provided or run by this slice. The first signal requests the same joined close;
repeats cannot force exit. Close retires callbacks, attempts both token releases
once, and retains/replays any fixed cleanup failure.

`gui/candidate_embedding.py` supplies `CandidateGuiEmbedding` with required
explicit address, connected-bus factory, signal registrar and exact boolean
`candidate=True`. The caller owns QApplication. Construction is inert; start
checks real/effective/saved UID, advertised local session address and owning Qt
thread before claiming signals or creating its worker/window. The worker checks
the same process session again before constructing the runtime. These checks do
not retroactively own a caller-created QApplication, certify active-seat access
or authorize an installed entry point. Start returns an unshown panel and performs
no connection or snapshot query. Display and draft changes remain hardware-free.

The embedded window detaches its model listener and clears displayed hardware
authority immediately on close, then disables controls and ignores final Qt close
until cleanup **and the thread join** succeed. Presenter-close submission may be
crowded out by the bounded public slots; the separate runtime shutdown reservation
still admits and joins final cleanup. A queued main-thread completion finishes
window close only after successful worker and signal-lease cleanup. No widget is
updated directly by the worker.

The embedding caller must continue pumping Qt and retain the embedding/window
until `finished(True)`, not merely a close event or `finished(False)`. A pending
bounded close wait leaves Qt and signal ownership alive and may later complete.
A cached failure keeps an inert visible window and retained owners for recovery;
it does not call QApplication.quit or falsely announce success. Closing the GUI
or receiving one of its process signals disconnects only that GUI client. The
independent candidate service and active mappings/settings remain owned by the
service. Service-process OS signal wiring, native resource acquisition adapters,
installed activation and announced attended hardware remain separate gates.

### GUI Process Investigation Checkpoint - Not Accepted (2026-10-30)

The new GUI/process source passes its 42 focused cases and repository-wide Ruff,
formatting (644 files) and Pyright preflight. Five source modules and six
test/helper files are additive; the 694 accepted startup-entry files are preserved
except this extended plan. No default launcher, accepted startup module, direct
backend/input path, package pin or handover file changed. Work remains uncommitted
on `main` at `db431929825216317a3817f60f1ff751d54858fa`.

The corrected isolated guard matrix detects 17 removals against a passing
700-case candidate control. Earlier matrices are explicitly rejected: a missing
presenter join exposed an unbounded negative fake-readiness wait; the initial
external-waiter assertion ran before its cancellation bridge; and the driver
mistook a trailing negative teardown diagnostic for pytest's summary. Test-only
teardown/cancellation assertions and result parsing were strengthened. No product
hash changed during those corrections. The complete receipt is
`guards-v4/gui-process-guard-sensitivity.json`, not the incomplete root, v2 or v3
receipts. Positive controls require zero loop exception records; unsafe negative
worlds are not relabelled as accepted behavior.

Strict end-to-end acceptance found an installed dependency defect. With
`dbus-next 0.2.3`, a stale-generation Apply returns the correct fixed D-Bus error,
performs no extra native I/O, and clears GUI authority, but the service loop also
records that handled `DBusError` as a callback exception. A standalone private-bus
service reproduces the defect without any Naga GUI/worker. In the dependency's
`BaseMessageBus._send_reply`, `SendReply._exit` returns true after replying to an
ordinary or D-Bus exception, but `SendReply.__exit__` discards that result. The
async method's completion callback consequently re-raises an already handled
exception. This diagnostic was not filtered out or waived as GUI acceptance.

With explicit user approval, investigation changed only an isolated dependency
copy beneath `/tmp/opencode`, never `.venv` or package pins. The proposed fix is:

```diff
 def __exit__(self, exc_type, exc_value, tb):
-    self._exit(exc_type, exc_value, tb)
+    return self._exit(exc_type, exc_value, tb)
```

The same regression verifies that both expected D-Bus and ordinary error replies
remain intact, successful replies are unchanged, and non-ordinary base exceptions
are not consumed. Baseline emits two callback errors and fails the zero-error
check; the isolated correction emits none. An initial diagnostic used an assumed
freedesktop error name; it was rejected and corrected to the actual dependency's
`ErrorType.SERVICE_ERROR`, with its earlier logs retained.

The identical complete offscreen GUI/native-client smoke was then run in separate
baseline and patched processes. Both prove inert startup/display/connect/route
selection, six explicit rates, explicit restore, USB invalidation and stale Apply
without extra inventory/native traffic, GUI-only signal shutdown, and joined
service observation-loss cleanup. Native RPCs are exactly `state`, six `write`
calls, `state`, `restore`, on one thread separate from Qt and the GUI worker.
Only the baseline records the stale-generation callback exception; the isolated
correction passes with zero main/worker loop records. All buses are owned
activation-free private brokers; USB, OpenRazer/native RPC and input boundaries
are fake, and signal registration uses fake explicit leases. No host bus or
connected hardware is involved. The patched dependency also passes all 700
candidate cases with 42 dependency warnings. This is conditional fix evidence,
not proof that the installed baseline was repaired.

Evidence is beneath
`.git/opencode-validations/naga-v3-pro-dock-8k/2026-10-30/gui-process/`:
the four freeze/guard attempts, rejection records, `gui-process-dependency-blocker.json`,
and `dependency-fix/`. The latter retains the exact one-line patch, original and
isolated source hashes, standalone error regressions, both complete native smoke
receipts/logs, and patched candidate-control receipt. Baseline smoke receipts are
rejected; patched receipts apply only to the isolated import origin. Installed
dependency source hashes are verified unchanged.

**At this investigation checkpoint, the GUI/process slice remained unaccepted.**
Its full default suite, repeats and final acceptance inventory had not started
while the installed error-path gate was blocked. The last accepted complete
software checkpoint was explicit service startup (5,455 tests), not this
investigation. The smallest recommended
integration is a reviewed, hash-pinned dependency build carrying the one-line fix
(or an upstream release containing it), rather than GUI exception filtering,
event-loop error suppression or an in-place `.venv` edit. A candidate-only build
path would need its own approval and validation; the existing AppImage dependency
installation in `buildpython/steps/appimage/build.py` is unchanged. No dependency
integration, release/pin promotion, installation, live restart, input grab or
hardware acceptance is authorized by the isolated proof.

## Candidate Dependency Construction (2026-10-30)

After the investigation above, the user approved continuing with an additive,
source-only candidate dependency build path. This does not authorize installation,
default-build integration or pin promotion. The investigation receipts remain
historical; the new constructed-artifact gates are recorded separately beneath
`.git/opencode-validations/naga-v3-pro-dock-8k/2026-10-30/candidate-dependency/`.

`buildpython/candidate_dbus_next/` owns this opt-in path. It accepts only the local
PyPI `dbus_next-0.2.3-py3-none-any.whl`, 57,885 bytes, SHA256
`58948f9aff9db08316734c0be2a120f6dc502124d9642f55e90ac82ffb16a18b`.
The upstream URL, complete 30-member inventory and license/metadata/source hashes
are pinned separately from all existing requirements. Input size/hash, archive
bounds, safe regular member paths, exact inventory, metadata and every RECORD
entry are verified before patching or output creation. The source is never
imported, extracted or executed by the builder; there is no network/subprocess
or installer path. Tests use only small synthetic wheels with explicitly
test-local provenance substitutions, not downloads or real device nodes.

The sole behavior change is the exact previously proven one-line reply fix.
`send-reply.patch` is also pinned by SHA256
`c439bb039cb43f04f74857e3995555d6a04acaf78edb5e56a4fd66cf7822cea3`.
The candidate is identified as `0.2.3+naga.candidate.1` in its filename, dist-info,
METADATA and version module. The original MIT license and all other code bytes
are preserved. Embedded provenance records upstream member hashes, the patch,
declared identity changes and builder hashes. RECORD is regenerated and checked.
Sorted ZIP_STORED entries, fixed timestamps and regular member modes make output
reproducible without relying on a zlib version.

Construction requires exact boolean opt-in (or the required CLI `--candidate`),
an explicit input path and a fresh output directory under a trusted existing
parent. Exclusive directory/file creation never overwrites, reuses or recursively
cleans existing paths. Final symlinks are not followed. A failed write leaves a
partial owned directory for inspection; the completion receipt is written last.
This is not a hostile-parent filesystem sandbox or signed attestation. The
generated hash-pinned requirements file is local build output, not an installed
or promoted dependency pin. See the builder's [README](../buildpython/candidate_dbus_next/README.md).

Two real builds in separate temporary directories produced identical wheel,
requirements and receipt bytes. The candidate wheel SHA256 is
`6e2b65a8d9da7b41b862e73d6838df0d191e79df012f449893a74279bb3bd880`
(232,684 bytes). Verified payload was materialized only in isolated temporary
validation storage; import origin, code version and distribution metadata were
checked before use. No pip install or site-package edit occurred.

The same standalone error regression and complete GUI/native-client smoke now
pass using the constructed wheel, not the earlier manually patched copy. Both
unchanged-baseline rejections are retained again. Main/worker loops are clean
only for the candidate; exact native RPC order and all prior no-extra-I/O,
GUI-only shutdown and query-free observation-loss assertions are preserved.
Full frozen quality/regression/repeat gates are pending at this construction
checkpoint. This section does not yet accept the GUI/process slice, deployed
dependency, default package, native resource acquisition or hardware behavior.

### Rejected Full Gate And GUI Boundary Correction

The first complete-suite attempt rejected this source: 5,602 passed and one
failed, with 24 skips, five hardware deselections and 42 dependency warnings.
`test_architecture_rules_cover_the_actual_project` correctly found a direct GUI
import of the service's task-joining helper. The earlier 25 x 775 candidate
repeats and focused/direct/legacy/handover controls passed, but do not override
the architecture failure. The candidate full-suite run was not started after
that baseline failure. Its rejected receipt remains `gates-v2/software-checks.json`.

The correction is confined to the unaccepted `gui/candidate_runtime.py` and its
owned runtime test. GUI cleanup now retains its own completion-only Event and
observes its retained close task's outcome. It does not import service code,
create shield error futures, cancel cleanup with a caller, or hide a forbidden
import behind a re-export. New success/failure cases cancel an external close
waiter and verify that one owned close continues and replays its exact outcome.
The architecture rule and accepted service helper remain unchanged. Architecture
plus the GUI/process selection passes 45 tests, and quality checks pass again.
No builder or candidate wheel byte changed. New frozen strict/full/repeat gates
must complete before acceptance; all earlier receipts remain historical.

### Accepted Source-Only Candidate Software Cohort

The corrected frozen gate is `gates-v3/software-checks.json`, not either rejected
preflight/full-gate attempt. All Python/source hashes stayed unchanged throughout
this final run. The exact candidate artifact above is unchanged by the GUI
boundary correction. Results:

- `.venv/bin/ruff check .`: pass.
- `.venv/bin/ruff format --check .`: pass, 652 files formatted.
- `.venv/bin/pyright`: zero errors/warnings. Explicit builder type checking also
  passed with `.venv/bin/pyright buildpython/candidate_dbus_next`.
- Builder plus unchanged AppImage contracts: 111 passed.
- Architecture preflight: one passed; no rule waiver or configuration change.
- Candidate selection: 777 passed, repeated 25 times with the constructed wheel.
- Direct regression: 251 passed. Legacy GUI/IPC: 55 passed. Handover coexistence:
  79 passed, 22 explicitly unconfigured producer-interop cases skipped.
- Full default suite with unchanged installed dependency: 5,610 passed, 24
  skipped, five hardware deselected, 42 dependency deprecation warnings.
- The identical full suite with verified constructed-wheel import origin:
  5,610 passed, 24 skipped, five hardware deselected, 42 dependency warnings.

The command receipts retain the exact Python invocations, sanitized environment,
import origins, source/payload manifests and complete log hashes. Standard checks
use the existing `.venv/bin/` tools; test commands use that interpreter's
`-m pytest -q`. Inherited `DBUS_*` and optional producer-source opt-in are removed;
normal HOME and default hardware exclusion remain. No positive gate reports
callback exceptions, unobserved futures/tasks, destroyed pending tasks or runtime
warnings. The 42 warnings are dependency deprecations, not waived loop failures.

The final isolated guard matrices detect nine builder guard removals and eighteen
GUI guard removals against passing controls. The extra GUI probe checks that
waiting for its retained close cannot cancel that close. Old matrices and both
rejected gates remain retained, not relabelled. `strict-review-v3.json` rechecks
standalone replies and the complete GUI/private-bus/native-client smoke after the
boundary correction: the exact candidate passes with zero main/worker loop
exceptions, while the unchanged dependency's two strict rejections are preserved.
A passing default suite does **not** repair or waive that baseline error-path bug.

The source-only candidate dependency construction and GUI/process embedding
software gates are accepted **only with**
`dbus_next-0.2.3+naga.candidate.1-py3-none-any.whl`, SHA256
`6e2b65a8d9da7b41b862e73d6838df0d191e79df012f449893a74279bb3bd880`,
and the frozen reviewed source. `final-inventory.json` records the final source
and evidence hashes; only this plan's final receipt text changes after the gate.
This is conditional source-cohort acceptance, not installed/default-dependency
acceptance or permission to activate a candidate on connected hardware.

Default AppImage assembly, existing project/OpenRazer pins, launchers, installed
dependencies/services, accepted startup/direct code and completed handover work
remain unchanged. No staging, commit, push, installation, module loading, live
restart, pairing, scanning, handover, input capture/grab or connected-device action
occurred. Native acquisition adapters, native OS-signal registration, installed
activation/orchestration, dependency promotion, and separately announced attended
hardware acceptance remain later gates. Dock remapping still requires sanitized
captures and its own readiness design; no empty/direct session is fabricated.

## Source-Only Native Acquisition And Signal Adapters (2026-10-31)

This additive slice supplies explicit native factories to the accepted embedding
ports. It adds no CLI, installed entry point, default factory wiring, startup
profile action or permission for connected-device use. The dependency builder,
exact candidate wheel, package pins, launchers, input paths, accepted startup and
handover code remain unchanged. New code is under `ipc/` and
`application/`; Qt stays out of acquisition and process ownership.

### Pinned, Nonblocking Bus Construction

`ipc/candidate_native_transport.py` verifies the materialized candidate's complete
31-member payload against `ipc/candidate_dbus_next.json`, including code, license,
metadata, provenance and RECORD, with matching distribution/module roots. It
rejects the installed baseline before allocating a socket. The artifact remains
`0.2.3+naga.candidate.1`, SHA256
`6e2b65a8d9da7b41b862e73d6838df0d191e79df012f449893a74279bb3bd880`.
This is a reviewed materialized-wheel contract, not a signed installation or an
allowance for same-version changed files. A pip-rewritten RECORD is not silently
accepted. Candidate packaging must later include this JSON and review its exact
installed/materialized payload; default package data is deliberately unchanged.

The reviewed dbus-next constructor otherwise connects a blocking socket before
returning an object, and its public disconnect waiter cannot finalize failed
authentication. The new adapter instead owns a nonblocking UNIX socket and stream
before construction, uses the loop's asynchronous socket connect, and supplies
them through a per-acquisition subclass's `_setup_socket` seam. Its `_finalize`
seam guards re-entry and repeated removal after fd reuse. Its bounded
`_auth_readline` seam rejects EOF immediately and limits one authentication line
to 4,096 bytes; the upstream implementation otherwise busy-loops on EOF and has
no line bound. Authentication itself remains dbus-next's authenticator, not a
second D-Bus implementation. There is no global monkeypatch, loop-exception
filter, extra wheel patch, bus-address fallback or hardware transport command.

These narrow private-library seams are tied to the reviewed bytes and need fresh
review for any dependency change. Source hashing belongs to acquisition, never
the evdev read/forwarding path. Public socket/stream close is attempted once for
each entered handle, including after partial construction. A failed close stays
a fixed retained cleanup failure; repeated close does not retry or certify it.

### Factory Ownership And Physical-Close Barrier

`ipc/candidate_native_bus.py` requires exact boolean opt-in and the explicit
advertised user-session address. Construction is inert. Process/session checks
run before native resources, after asynchronous acquisition and again in the
accepted credential-checking consumer. The factory bounds pending acquisitions
to two, and connect/auth/Hello to three seconds. It does not activate a service,
claim a name, discover devices, reconnect automatically or replay operations.
Existing consumers still validate peer UID/broker identity and enforce the
ordinary singleton before hardware resources.

Cancellation of a connect waiter retires its acquisition and joins rollback
before returning cancellation, including a completion/transfer race. Factory
close retires admission and joins untransferred attempts. Successful return
transfers the connection's close authority to its consumer; factory close must
never disconnect that consumer's live/quarantined service singleton behind it.
The transferred wrapper owns exactly one native disconnect waiter, protects it
from caller cancellation and closes its stream/socket after confirmed loss.
The single native disconnect observer is established before connect/auth/Hello,
so failed Hello cannot leave its completion/error future unobserved. Rollback
joins that observer after finalization, without cancelling the library future.

**Retain and join the native factory after consumer cleanup before declaring
process shutdown successful.** The accepted startup's raw transport observers
intentionally treat exceptional disconnect completion as connection loss. Native
descriptor-close failures therefore also report into a separate retained factory
barrier; they cannot disappear merely because an observer consumed a loss error.
Later factory close replays that failure even after a previously clean factory
admission close. It does not force-release transferred authority. Unknown cleanup
requires retaining factory/consumer/loop ownership for operator recovery; there
is no universal cross-process exclusion or force-exit guarantee.

### USB References And Conditional Native Signal Leases

`application/candidate_native_usb.py` is an inert, one-transfer factory for an
explicit pyudev Context and the existing udev-source USB monitor. The accepted
startup invokes it only after the service singleton. It performs no enumeration,
input open, filter/start, reader registration, settings query or library-fd close.
It transfers context/monitor references to startup through control drain and
quarantine. Pre-transfer failure retires the factory; public pyudev refcount and
destructor lifetime, never manual libudev fd manipulation, owns native release.

`application/candidate_native_signals.py` implements the required signal registrar
with public Python signal APIs. Opt-in, process/session checks and main-thread
registration are required. It accepts only default SIGINT/SIGTERM ownership;
custom, ignored, asyncio Runner or other incumbent handlers are rejected rather
than overwritten. A required dispatcher queues delivery to the embedding's owning
thread/loop; there is no hidden Qt dispatcher or asyncio private-registry access.
Signal storms queue at most one delivery per lease. Retired/replaced callbacks
are inert. Release restores the prior default only while the exact owned token
is current, attempts once, and caches any dispatch/release failure.

The existing source-only `CandidateSignalScope` now also preserves a registrar's
fixed cleanup-failure subtype when partial acquisition rollback fails. It still
retires and attempts every already returned lease, but caches that uncertainty so
neither scope close nor the GUI embedding's startup rollback can relabel it as
an ordinary clean startup error. This narrow boundary correction is the only
pre-existing product-source change in this slice; no rule or cleanup assertion
is weakened.

This assumes cooperative main-thread registration, not adversarial reentrant
mutation or an atomic OS compare-and-swap. No cleanup runs inside the Python
signal handler. A dispatcher failure is retained uncertainty, not proof that a
stop request ran or permission to force exit. A future process owner must pump
the correct dispatcher and join service/GUI/factory and signal cleanup before
dropping their loops. No native handlers were installed on the working session
during this validation: registry operations and deliveries are fake.

### Native Adapter Validation History

The focused selection passes 64 cases with the exact constructed wheel,
including owned private-broker startup/client RPC, explicit fake 8 kHz Apply,
singleton conflict before USB acquisition, absent sockets, rejected/stalled/EOF/
oversized authentication and physical descriptor closure. GUI/client closure
leaves the service route alive; later service shutdown performs only expected
fence/stop/close lifecycle work, with no extra native settings calls or inventory.
USB contexts, monitors, input and OpenRazer peers are fake; no host bus or connected
devices are used. Baseline-dependency runs must skip the nine native integration
cases (including failed Hello), not disable the payload guard. Candidate runs
must exercise them.

An early focused harness used a synchronous fixture without a running loop and
the wrong fake-monitor attribute; those helpers were corrected. A later helper
incorrectly expected service lifecycle events to stay unchanged after explicit
service shutdown; it now distinguishes legitimate joined route teardown from
forbidden extra settings/inventory I/O. Earlier logs remain historical, not
acceptance. Quality preflight passes; frozen full/repeat/guard gates are pending.
Evidence is under
`.git/opencode-validations/naga-v3-pro-dock-8k/2026-10-31/native-acquisition/`.

### Accepted Native Adapter Software Gate

`software-checks.json` accepts the frozen product/test source and exact reviewed
candidate payload. The only pre-existing product-source change is the signal
scope's retained partial-registration cleanup barrier; there are eleven additive
source/data/test files. No product or test definition changed during the gates.
Results:

- Ruff: pass. Formatting: pass, 662 files. Pyright: zero errors/warnings.
- Builder/AppImage contracts: 111 passed. Architecture preflight: one passed.
- Candidate control: 841 passed, with all 25 repeats passing 841 cases each.
- Direct regression: 251 passed. Legacy GUI/IPC: 55 passed. Handover coexistence:
  79 passed, 22 explicitly unconfigured producer-interop cases skipped.
- Unchanged-baseline full suite: 5,678 passed, 33 skipped, five hardware
  deselected, 42 dependency deprecation warnings.
- Exact-candidate full suite: 5,690 passed, 24 skipped, five hardware deselected,
  46 dependency deprecation warnings.

The baseline skips nine native integrations because its dependency is not the
reviewed candidate. The other three additional candidate-suite cases are line
limits for ignored validation helpers added while the product-source gate ran:
the native GUI smoke, its retained rejected version and the final inventory
helper. `test_source_limits.py` deliberately includes these ignored Python files.
The complete current 676-case line-limit selection was separately rerun and its
entire Python corpus hashed in `complete-python-limits-v2.json`; no line-limit
assertion, exclusion or architecture rule was relaxed. Full-suite totals are not
presented as identical collection counts. The additional candidate warnings are
four expected dbus-next coroutine-function deprecations from the native private-
bus RPC cases, not loop errors or waived cleanup failures.

The isolated native guard matrix detects fifteen removals against a passing
64-case control. The refreshed GUI matrix detects eighteen removals against a
passing 841-case control, including signal retirement and GUI close ownership.
No timeout, collection error or missing test is counted as a verified removal.
Positive gates require zero callback exceptions, unobserved futures/tasks,
destroyed pending tasks and runtime warnings. Logs, commands, source hashes and
the unchanged installed-dependency/candidate-payload manifests are retained.

`native-client-smoke.json` also passes with all three concrete native transports
and the exact OpenRazer native-client checkpoint. Test-only embedding glue joins
the native GUI factory after its consumer; it is not a shipped process owner.
The native USB factory receives fake pyudev peers, and the native signal registrar
receives a fake signal API and queued dispatcher without mutating the OS registry.
The smoke proves inert GUI start/show/connect and route selection, six explicit
rates and restore, stale Apply rejection before extra native I/O, joined GUI-only
signal shutdown with the service still alive, then query-free service shutdown
on observation loss. Native RPC order remains exactly `state`, six `write` calls,
`state`, `restore`, on one thread separate from Qt and the GUI worker. All three
sockets and streams are physically closed, their native disconnect futures were
never cancelled, owning loops join, and both loop-error lists are empty.

The first smoke harness incorrectly equated USB-factory entry with allocation of
both service buses. That rejected script/log is retained. The corrected helper
checks zero GUI-thread acquisitions before explicit Connect, then exactly three
connections after the gated snapshot; no product source changed for the fix.
Only `native-client-smoke-v2.log` and its reviewed PASS receipt are acceptance.

`final-inventory.json` verifies the final source/evidence inventory and preserves
the prior cohort's evidence unchanged. Only this plan's receipt text changes
after the frozen gate. This accepts **source-only native adapters conditional on
the exact candidate dependency**, not installed orchestration, a promoted pin,
real OS-signal behavior or hardware readiness.

Next gates remain explicit: candidate packaging must include and verify the JSON
payload guard; a process owner must join native factories after their consumers
and preserve failed cleanup ownership; the owning-thread dispatcher and real OS
signal leases need coordinated validation without replacing incumbents; installed
entry points and activation require review. Connected-device acceptance still
requires a separately announced, attended checkpoint. Dock remapping remains
blocked on sanitized captures and its own readiness contract. No installation,
live service/daemon restart, kernel module load, real signal registry mutation,
connected-device operation, input grab or Git mutation occurred in this slice.

## Candidate Process Ownership And Source Payload (2026-11-01)

This slice is candidate-only and additive. The entry receipt verifies all 726
previous source hashes and 99 native-acquisition evidence hashes before edits.
Default requirements, package data, AppImage assembly, launchers, installed venv,
OpenRazer pins, direct/input paths and handover code are unchanged. Nothing is
installed, promoted, staged or activated. Evidence lives under
`.git/opencode-validations/naga-v3-pro-dock-8k/2026-11-01/candidate-process-payload/`.

### Explicit Process Lifetime Owners

`application/candidate_process.py` composes the existing service startup, native
bus/USB factories and native signal registrar/scope. Construction is inert and
requires exact boolean opt-in, an explicit application factory and a caller-owned
queued signal dispatcher. No route, scan, profile, restore, GUI or loop is chosen
automatically. `run()` joins consumer shutdown first, the native factory's
physical-close barrier next, then conditional signal leases. Repeated caller
cancellation cannot abandon that shutdown. `close()` uses the same owned outcome;
closing before run retires without starting anything. Failed cleanup is cached,
all cleanup owners are attempted, and a quarantined transferred singleton is
never force-disconnected by the factory. Only an exact replay of the ordinary
startup primary is exempted from cleanup-failure classification; unrelated close
errors cannot become a clean result. Callers retain and pump the loop on failure.

`gui/candidate_process.py` composes the existing Qt embedding with a retained
native registrar/factory. Its runtime extends the existing completion-only close
barrier: presenter/acquisition/connector/bus cleanup precedes native factory
cleanup, which precedes worker/loop/thread join and signal-scope release. Startup
rollback also joins an initialized runtime's factory. A physical-close failure
keeps the worker/window owned and reports failure, not a hidden window or success.
Construction/start/show do not connect; only explicit Connect does. GUI closure
does not stop the service. Qt remains outside application/service/adapter owners.

These are embedding APIs, not installed entry points or standalone event-loop
runners. The dispatcher must queue to the owning main thread/loop and remain
available through cleanup. Native signal registration still rejects incumbents,
including asyncio Runner SIGINT; no private signal registry or forced replacement
is introduced. Real OS-handler validation remains a separate gate. The combined
software smoke uses independent fake service/GUI signal peers to represent their
separate process registries without registering candidate handlers with the OS.
Ordinary asyncio test-harness signal ownership is not candidate OS-signal
validation; no real signal was delivered to exercise the candidate registrar.

### Candidate-Only Materialization

`buildpython/candidate_payload/` creates a fresh source payload from a trusted
local checkout and the exact previously accepted dependency wheel. No network,
pip install, subprocess, payload import or extraction helper runs in the builder.
It includes project Python sources and GUI assets, explicitly includes the JSON
guard missing from default packaging, preserves all 31 dependency members and
their original RECORD/metadata/MIT license/provenance, and includes the project
license and unchanged project metadata. The wheel stays
`0.2.3+naga.candidate.1`, SHA256
`6e2b65a8d9da7b41b862e73d6838df0d191e79df012f449893a74279bb3bd880`.

The materializer validates inputs before claiming output, uses bounded regular-
file reads and fd-relative no-symlink descent, rejects case-colliding paths and
special/executable files, and creates output exclusively. No existing directory
is reused and failed output is never recursively removed. A completion receipt
is written last; existence alone is not success. The verifier requires an
externally retained receipt digest and checks the complete payload without any
imports, rejecting drift and unexpected files, including bytecode. Use
`PYTHONDONTWRITEBYTECODE=1`. Trusted cooperative parent directories and protected
payload storage are required; this is not a hostile-filesystem sandbox, signature
or lock against later edits. Source provenance records bytes, not authorization.

This source materialization is not a pip-installed distribution, AppImage,
portable dependency bundle or release artifact. It adds no console script,
activation file, user unit, desktop entry or automatic launcher. Other runtime
dependencies remain caller-owned. See
[candidate payload usage](../buildpython/candidate_payload/README.md).

### Validation Status

Two real materializations already have identical receipts, preserve the exact
runtime guard and pass its reviewed-dependency probe. The process smoke passes
from the materialized import root using product process owners, not the prior
test-only lifetime subclasses. It proves six explicit fake rates, restore,
query-free stale Apply rejection, joined GUI signal closure/service survival,
then query-free service observation-loss shutdown, three physically closed
transports and zero loop errors. All imported product modules are under the
verified payload. Native-client checkpoint and exact nine-RPC sequence remain
unchanged. USB/settings/input/signal peers are fake; only owned private brokers
are contacted. The first new focused harness omitted the private-broker fixture
import; its failed log is retained, not counted as acceptance.

Focused tests cover process cancellation, late acquisition, partial signal/window
startup, consumer/factory/signal failures, quarantined singleton retention,
physical-close errors consumed by existing loss observers, output collisions,
concurrent builders, partial writes, receipt forgery and payload drift. The first
unit preflight also exposed a close-before-run admission bug, corrected before
freezing: an inert process that has been closed cannot later report a successful
run. No pre-existing product code needed changes. An early partial-write test
assumed Python files were written before licenses; its assertion now checks any
retained partial regular file, without weakening exclusive-output ownership.

### Accepted Process/Materialization Software Gate

`software-checks.json` accepts the frozen 739-file source inventory and verified
materialized candidate import root. There are thirteen additive files (twelve
Python modules/tests plus the payload README); the only changed pre-existing
source path is this plan. All four validation Python helpers existed before the
long gates. Results:

- Ruff: pass. Formatting: pass, 675 files. Pyright: zero errors/warnings.
- Builder/AppImage contracts: 111 passed. Architecture preflight: one passed.
- Candidate control: 899 passed, with all 25 repeats passing 899 cases each.
- Direct regression: 251 passed. Legacy GUI/IPC: 55 passed. Handover coexistence:
  79 passed, 22 explicitly unconfigured producer-interop cases skipped.
- Unchanged-baseline full suite: 5,753 passed, 35 skipped, five hardware
  deselected, 42 dependency deprecation warnings.
- Verified-materialized-candidate full suite: 5,764 passed, 24 skipped, five
  hardware deselected, 46 dependency deprecation warnings.

The full suites use the same source and complete 692-case Python line-limit
corpus, including ignored validation helpers. Their eleven-test difference is
the nine earlier native integrations plus two new process/private-bus cases that
deliberately skip on the baseline dependency. The 815-case focused preflight
includes the complete line-limit corpus and architecture check. The isolated
guard control passes 58 cases; all thirteen counterfactual removals are detected
by failed assertions, not timeout/collection failures. No exclusion, architecture
rule or safety assertion was relaxed. Positive gates contain no callback
exceptions, unobserved futures/tasks, destroyed pending tasks or runtime warnings.
The warning totals are dependency deprecations, not waived loop failures.

The two real payloads have identical completion-receipt SHA256
`5a184f4eef2d4fba1168f4df6720b84897c3d86ae2556808e01c2db940803be8`.
`process-smoke.json` and its reviewed log verify product import origins, the
unchanged native-client checkpoint, exact `state`, six `write`, `state`, `restore`
RPC sequence, physically closed sockets/streams, uncancelled native disconnect
futures, GUI worker/loop/thread join and zero main/worker loop errors. Native
factory cleanup now belongs to product process owners rather than smoke-only
lifetime subclasses. The smoke still supplies fake signal/USB/settings peers;
it is not proof of real OS-signal integration or connected-device readiness.

`final-inventory.json` verifies all source/payload/evidence hashes, both complete
materializations, unchanged installed dependency and prior evidence. Only this
plan's final receipt text changes after the frozen gate. Accepted scope is
**candidate-only source materialization and explicit process lifetime ownership**,
not an installed package, promoted dependency or default activation path.

Next gates are coordinated real OS-signal dispatcher/process-entry validation,
reviewed installed entry points/default activation and dependency promotion, then
a separately announced attended hardware checkpoint. Native signal incumbents
must still be rejected rather than overwritten. Dock remapping remains blocked
on sanitized captures and its own readiness contract. No installation, default
wiring, module loading, live service/daemon restart, candidate native OS-handler
registration, real signal delivery, connected-device operation, input capture or
Git mutation occurred in this slice.

## Candidate Runners And Real Child-Process Signals (2026-11-01)

This source-only slice adds explicit service/Qt module runners, not installed
activation or permission for connected-device operation. Entry verifies the
previous 739 source hashes and 67 evidence hashes. Default launchers, project
scripts, package data, AppImage assembly, pins, installed services/dependencies,
direct/input code and completed handover work stay unchanged. Evidence is under
`.git/opencode-validations/naga-v3-pro-dock-8k/2026-11-01/native-runners/`.

`service/candidate_runner.py` owns a fresh main-thread loop without asyncio.Runner
or changing a default loop. Its native signal dispatcher uses the public
`call_soon_threadsafe` wakeup: merely queuing a callback can leave an idle selector
blocked after Python restarts its syscall. `gui/candidate_runner.py` owns a new
QApplication, disables quit-on-last-window, and queues native signal delivery to
Qt. A 50 ms timer enters Python so idle Qt can dispatch Python signal callbacks;
it never polls devices or settings. Existing QApplication/running asyncio loop
and custom/ignored/Runner incumbent signal handlers are rejected, not replaced.
Both modules require `--candidate` plus explicit matching `--address`; neither is
wired into default console scripts, desktop entries or user units.

`application/candidate_runner_signals.py` retains native OS leases while lending
logical leases to the process scopes. The two existing candidate process owners
accept an optional explicit borrowed registrar; their default native registrar
behavior is unchanged. Logical release disables further process notifications
without restoring OS defaults prematurely. The runner restores only its exact
owned native tokens after consumer/factory cleanup and loop/thread proof. Thus a
second ordinary stop signal cannot accidentally force-exit failed cleanup after
the consumer scope has retired. Lease registration/rollback/release failures are
cached uncertainty, never a clean result. No incumbent is overwritten.

Service cleanup also joins async generators/default executor and rejects remaining
tasks without cancel-all. Unexpected loop stop fences the process on re-entry and
retains quarantine; it does not close an unjoined loop. Qt quit/window closure
cannot abandon its worker: Qt may reject Quit through the existing closeEvent;
otherwise the runner requests joined cleanup and re-enters Qt until proof. Failed
cleanup retains the owner, live loop/app and native leases, logs a fixed error
and cannot return success. Operator/process recovery remains necessary. This is
not protection against SIGKILL, replacement handlers or OS/dispatcher/release
failure, and introduces no automatic retry or force-release API.

Real SIGINT/SIGTERM are exercised only against fresh Popen-owned children in
separate sessions, never the parent, a process group, host service or connected
hardware. USB, settings, evdev/uinput and OpenRazer peers remain fake. Exact-
candidate integrations use owned activation-free private brokers and concrete
native buses. Separate GUI/service children prove GUI signal closure leaves the
service alive and query-free, then service signal closure physically joins both
transports. Fault-injected physical-close failure remains quarantined with real
native signal leases owned; repeated stop signals do not manufacture success.

Coverage also includes signal during late service/GUI startup, idle loops without
test heartbeat callbacks, blocked cleanup, cleanup failure, unjoined tasks,
unexpected loop stop, partial incumbent rollback and preservation of custom,
ignored and asyncio Runner incumbents. Only test-owned synthetic quarantines are
killed during test disposal. No real device nodes or host bus are used.

Early preflight corrected a harness assumption that every Qt Quit must exit the
Qt loop: the existing ignored closeEvent can reject Quit while cleanup is pending.
The helper now records actual exec returns and accepts either protected path,
while still requiring retained ownership before release and joined cleanup after
it. Type/format checks remain enforced. An early materialized payload predates a
two-line runner hardening that fences after unexpected loop stop; it is retained
as superseded preflight evidence, not final acceptance. Frozen source/payload,
full/repeat/guard gates and final receipts are pending.

The first runner guard harness also encountered Qt's ignored-Quit path when a
counterfactual falsely claimed clean closure with a failed worker still alive.
It now observes that exact unsafe closed/live-worker state and fails immediately,
rather than counting a bounded wait failure. The rejected harness/receipt remains
preserved; the complete v2 matrix detects all ten removals by direct assertions.

### Accepted Native Runner Software Gate

`software-checks.json` accepts the frozen 750-file source inventory and the
verified materialized candidate import root. Eleven additive Python files supply
three product modules and eight test/helper modules. The two existing candidate
process modules change only to accept explicit borrowed signal registrars, keeping
their default behavior unchanged; the payload README and this plan describe the
new source-only entry points. All four validation Python helpers existed before
the full gates, and no product/test/helper changed during them. Results:

- Ruff: pass. Formatting: pass, 686 files. Pyright: zero errors/warnings.
- Builder/AppImage contracts: 111 passed. Architecture preflight: one passed.
- Candidate control: 949 passed, with all 25 repeats passing 949 cases each.
- Direct regression: 251 passed. Legacy GUI/IPC: 55 passed. Handover coexistence:
  79 passed, 22 explicitly unconfigured producer-interop cases skipped.
- Unchanged-baseline full suite: 5,815 passed, 38 skipped, five hardware
  deselected, 42 dependency deprecation warnings.
- Verified-materialized-candidate full suite: 5,829 passed, 24 skipped, five
  hardware deselected, 46 dependency deprecation warnings.

The identical 707-case Python line-limit corpus includes all ignored validation
helpers. The fourteen-case full-suite difference is the eleven earlier exact-
dependency native integrations plus three new runner/private-bus integrations;
only those deliberately skip on the baseline dependency. The final focused
preflight passes 786 cases including that complete line-limit corpus and the
architecture check. The v2 isolated guard control passes 50 cases and detects all
ten removals with direct assertion failures, not a timeout or collection error.
No safety assertion, architecture rule, limit or hardware exclusion was relaxed.
Positive gates contain no callback exceptions, unobserved futures/tasks,
destroyed pending tasks or runtime warnings; dependency deprecations remain
reported rather than hidden.

The final two materializations have identical completion-receipt SHA256
`b175141d196134e1cf1519387c32a59c06a38ea344149101ae9312c52f122908`.
They preserve the exact 31-member dependency/JSON guard, metadata, licenses,
provenance and RECORD; no dependency pin or wheel changed. The refreshed
`process-smoke.json` also retains the exact native-client checkpoint and nine-RPC
sequence (`state`, six `write`, `state`, `restore`) from the process-owner slice.
This fake-signal regression is distinct from the new real-signal runner tests.

`real-signal-audit.json` records nine further observed signal/lifecycle scenarios
from the final payload: idle SIGINT/SIGTERM for service and GUI, repeated signals
through blocked cleanup, failed-cleanup quarantine with native leases still owned,
and separate concrete-native GUI/service children on a private broker. The GUI's
SIGINT shutdown leaves the service alive for a fresh snapshot; subsequent service
SIGTERM shutdown closes its two transports, with three physical closes total and
no inventory or native settings calls. Clean children report restored handlers,
no GUI worker threads and empty loop-error lists. Parent signal handlers remain
unchanged. Candidate native signal registration/delivery is restricted to those
owned children; none targets a host service, device or process group. Killing a
synthetic failed child after its assertions is test disposal, not a production
recovery mechanism or clean-shutdown claim.

`final-inventory.json` verifies the final source, evidence, both payloads, unchanged
installed dependency and prior evidence. Only this plan's final receipt text
changes after the frozen gate. Acceptance is **source-only candidate runners and
real OS signals with fake hardware/private buses**, not installed orchestration,
physical 8 kHz confirmation or full dock-remapping readiness.

Next is a matched installable candidate cohort with reviewed startup, rollout and
rollback, preserving immutable baseline pins until separately approved. Actual
installation, live activation/restarts, module loading and connected-device tests
still require their own approval and a separately announced attended hardware
checkpoint. Dock input/remapping remains blocked on sanitized captures and its
readiness contract. No installation, default launcher/pin change, live service or
daemon restart, module load, device operation, input capture/grab or Git mutation
occurred in this slice.

## Matched Cohort Readiness And Rollback Review (2026-11-01)

The next packaging review verified the accepted 750 source hashes and 81 runner
evidence hashes before guidance changes. It inspected the producer's clean source
at `617c686a6cbc40d83c4cce5590ae57a90e2e1397`, confirmed the native-client bytes
match checkpoint `33bbaa28d3264a674eaf640214cf09b7a64143a1`, and found no driver
diff from `f9a6e9fc669eec61dafd4c54df27e7f28b38c2cc`. The immutable compat tag/pin
still resolves to `26b0eeb5ed70d638fa3528851adcd5e58369a7f5`.

**The matched installable cohort is blocked, not complete.** No candidate package
archives were present in the reviewed producer worktree or its dock-validation
evidence directory. The producer plan leaves the three-package candidate build
pending, and its ordinary CLI deliberately does not select the private settings
opt-ins or candidate intent path. Copying the source or packaging its default
daemon launcher would not supply the required settings child.

That plan also requires complete committed candidate source SHAs for both repos.
The Naga candidate is still uncommitted under the existing no-Git-mutation
constraint; current HEAD does not contain it. A local checkpoint needs explicit
authorization, or the cross-repository source contract must explicitly accept a
content-addressed archive. No commit, push, mutable overlay or silent contract
change was used to bypass this prerequisite.

[Candidate deployment and rollback review](naga-v3-pro-candidate-deployment.md)
records the exact producer handoff, prospective isolated Naga layout, offline
artifact/ABI/metadata guards and attended rollout/rollback requirements. It
requires the actual complete prior package/app cohort, preserves OpenRazer-only
requested-intent ownership, and distinguishes on-disk packages from loaded kernel
modules. It is a review document, not an installer or approval for deployment.

This is guidance-only work. No product/test/build code, pin, default launcher,
installed file, producer source, live service/daemon, module or device changed.
No new Python/full-suite run is claimed; the preceding runner slice's accepted
results remain unchanged. Review evidence is under
`.git/opencode-validations/naga-v3-pro-dock-8k/2026-11-01/matched-cohort-review/`.
