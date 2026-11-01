# Transport-Handover Interop (Real Peers, Fake Ownership)

## Supervisor-reviewed checkpoint 2026-10-29 (accepted bounded gate)

Supervisor-reviewed and accepted for the BOUNDED fake-only
quarantine-resource-proof gate only (not global API, lifecycle, or
hardware acceptance).

- Interop: `.venv/bin/pytest -q tests/test_transport_handover*.py
  tests/transport_handover_interop_probes.py` => 103 passed, exit 0,
  with explicit producer checkout, stripped bus env, private bus,
  fake owners only (real exporter plus real native client).
- Style: Ruff check PASS, format check PASS (624 files, whole-worktree
  count, not an ownership claim), pyright 0 errors. Default hardware
  markers excluded, unchanged.
- The supervisor-owned bounded 1200s full-suite run COMPLETED:
  `env -u DBUS_SESSION_BUS_ADDRESS -u DBUS_SYSTEM_BUS_ADDRESS -u
  DBUS_STARTER_ADDRESS -u DBUS_STARTER_BUS_TYPE
  NAGA_HANDOVER_PRODUCER_SOURCE=<explicit producer checkout>
  PYTHONDONTWRITEBYTECODE=1 timeout --signal=TERM --kill-after=15s
  1200s .venv/bin/pytest -q --durations=15` => verbatim `5392
  passed, 2 skipped, 5 deselected, 37 warnings in 722.91s (0:12:02)`,
  exit 0. The 2 skips are coverage-unavailable
  (`tests/test_buildpython_safety.py:26`, no coverage module); 5
  hardware deselected by default (unchanged); 37 dbus_next
  deprecation warnings, not errors. This is the full CURRENT shared
  worktree fake Naga suite including explicit private-bus real
  producer with fake providers, not a pure our-changes ownership or
  snapshot commit claim. Earlier 120/600s timeouts remain historical
  incomplete runs (no hang proved); this 12-minute pass within the
  1200s bound SUPERSEDES the pending full-Naga result. No fix is
  claimed for the earlier early untriaged isolated-HOME failure: it
  was uninvestigated while other-owner concurrent work was in flight.
- Resulting gate statement: Naga FULL fake gate passed; ONLY the
  bounded quarantine-resource gate is accepted. OpenRazer full
  discover still shows the 1 KNOWN preexisting effect_sync edge
  case 3 TypeError, exit 1 (NOT all-projects-green). Focused 103
  Naga plus Ruff format (624 files) and pyright 0 results above are
  unchanged.
- Tracked-tree state: Naga tracked diff is only the other-owner
  `tests/test_installer_inventory_safety.py` 14-line hunk (8+/6-).
  All task handover code and docs stay untracked and UNCOMMITTED
  with no staged paths. Nothing new pushed, packaged, installed, or
  activated; physical dual-guard priority unchanged; Dock excluded.
  Real provider/input adapters, mode/proxy/held-key/grab checks,
  production composition, and attended hardware remain FUTURE gates.
- Prior worker-only pass claims are superseded only for this gate;
  history below retained.
- Recommendation: stop the phase after this receipt; no auto
  additional work, product edits, Git operations, or deployment.

## Second correction 2026-10-29 (final gate hardenings)

Producer-only hardening; no Naga product, wire, or helper changes.
Pin-failure shutdowns now always revoke/fence and unblock the remote
gate before failing; proofs bind the exact per-attempt closed set and
a fenced version counter; final bookkeeping requires published-`None`
plus pinned claim with join-before-proof and no post-final awaits.
The five release interop cases plus the 98-test base are re-verified
at 103 passed with zero helper relaxations; negative fixtures still
force-kill only the expected failed quarantine. No hardware
acceptance is claimed. If a future finding needs a cross-owner
contract, stop and rebrief instead of spinning.

## First correction 2026-10-29 (supersedes clean-without-proof PASS)

The release-proof checkpoint below is SUPERSEDED wherever it claims
shutdown-clean without an exact resource proof. Independent review
reproed verify-ignored, async-verify-mutates-epoch, and
failed-activation-leaves-nothing bugs plus a revision-instead-of-
resource-version gap; the producer now requires sync exact-`None`
verification, pin-before-join identity with post-verify version
equality, dispatch-unknown lifecycle, and FINAL post-close version
binding with exact closed-set checks. Interop accuracy fixes in this
wave: shutdown-detail carries actual worker `loop_errors` (asserted,
never literal), every positive path joins-or-force-kills the fixture
child, the orphan test covers a real gated-loss provisional (no
inject), and negative force-kills stay documented failed-quarantine
containment, never a physical release claim. Evidence below is
re-verified at 103 passed; no hardware acceptance is claimed.

## Release-proof checkpoint 2026-10-29 (provider-quarantine cleanup gate, FAKE-ONLY)

Bounded shutdown release-proof extension of the checkpoint below. No
global API/lifecycle/hardware acceptance. No product source edits.

- Interop: same isolated env plus `NAGA_HANDOVER_PRODUCER_SOURCE=/home/cyril/Projects/openrazer`
  `.venv/bin/pytest -q tests/test_transport_handover*.py tests/transport_handover_interop_probes.py`
  => 103 passed (98 prior + 5 new release), exit 0. New
  `tests/test_transport_handover_interop_release.py` proves gated
  provisional peer-loss/abort then API shutdown is clean only with
  diagnostic proof of zero held resources (held 0, provisional cleared,
  published none, release/verify calls, zero late publish), and that
  unknown/failed release reports error never clean. Negative fixtures
  force-kill only the expected failed-quarantine child and document it
  as recovery, not a physical release; ordinary `clean_harness` stays
  strict and is used for every clean case.
- Naga helpers: `transport_handover_interop_server.py` (396 lines)
  helper-extracted control marshaling with release gates, inject
  controls, and shutdown-detail proof diagnostics; new
  `transport_handover_interop_release_helpers.py` (127 lines, stdlib
  only) for pure control/proof assertions; new release test
  (283 lines). Scoped `ruff check` PASS, `ruff format --check` PASS,
  `py_compile` OK. `transport_handover_interop_fakes.py` (328) and
  `transport_handover_interop_probes.py` (129) unchanged (no new
  diagnostics needed there).
- OpenRazer producer: `test_naga_handover*.py` => 118 OK
  (53 core + 65 API incl. 14 new release); 80 package gate OK; scoped
  autopep8 diff empty, isolated ruff PASS, py_compile PASS, all files
  at or below 400 lines. Shutdown now fences/drains even with current
  `None`, retires once, closes only known owned fake resources, and
  returns clean only on an exact release proof plus fresh final check;
  failures keep the first fixed `Unavailable`, preserve
  current/provisional/claim, and retain quarantine.
- Limits: fake-only release proof for quarantined provider resources.
  No hardware effect recall, no exhaustive concurrent ingress/shutdown,
  no real provider/input adapters, production composition, or
  deployment. Installed guard/priority unchanged; Dock reserved
  inactive; new candidate APIs/tests untracked and uninstalled; no
  Git/release/activation implied.
- Next: stop at this gate. No new public schema or cross-owner
  contract without authorization; no autocommit.

## Final reviewed checkpoint 2026-10-29

Bounded native SHUTDOWN recovery only. Not global API/lifecycle/hardware acceptance.
Historical blocked checkpoint below is explicitly SUPERSEDED only for the four
recovery regressions, not for global API acceptance.

- Interop: `env -u DBUS_SESSION_BUS_ADDRESS -u DBUS_SYSTEM_BUS_ADDRESS -u DBUS_STARTER_ADDRESS -u DBUS_STARTER_BUS_TYPE NAGA_HANDOVER_PRODUCER_SOURCE=<explicit producer checkout> PYTHONDONTWRITEBYTECODE=1 .venv/bin/pytest -q tests/test_transport_handover*.py tests/transport_handover_interop_probes.py` => 98 passed, 6.98s, exit 0 (79 consumer + 17 native interop + 2 explicit probes; private bus real producer vs native client with fake owners only; module origins asserted).
- Naga: `.venv/bin/ruff check .` PASS; `.venv/bin/ruff format --check .` PASS (606 files); `.venv/bin/pyright` 0 errors. Full `pytest` NOT passed/waived: 120s isolated-HOME run had early untriaged F with no summary; 600s usual-HOME stripped-DBUS run timed out near 63 percent at installer archive params with no summary; not rerun for this bounded scope. No active test/server processes at last check.
- OpenRazer: `/usr/bin/python3 -m unittest discover -s daemon/tests -p 'test_naga_handover*.py'` => 104 OK (53 core + 51 API); existing 9-module 80 gate => 80 OK. Full discover => 201 tests with exactly 1 PREEXISTING TypeError test_notify_run_effect_edge_case_3 (test_effect_sync.py:143), exit 1. Scoped: Ruff --isolated E9,F63,F7,F82 PASS; autopep8 --max-line-length 500 --ignore E402 --diff empty; py_compile PASS. 47 scoped Python files at or below 400 physical lines.
- Fixed: exporter timeout no longer cancels worker future; reply-drain wait is async so heartbeat runs; Worker.stop refuses live owned child then joins; native close attempts all steps, tracks attempted vs confirmed disconnect, replays SAME fixed failure object. Worker-refusal probe corrected (was cleaning child before stop; now checks while alive, destructive hook only for failed-probe safety, then release/join). Cancel/timeout native IO cannot be recalled; no fallback/retry.
- Limits: producer may still complete API shutdown with published None plus quarantined provisional resources retained; no release proof or clean physical ACK for that state. Strict provider teardown and pending-claim verification stay GATE; do not label released or hardware-atomic. Concurrent ingress/shutdown beyond the 4 repros is not exhaustive. Real provider/input adapters, mode/proxy/held-key/grab checks, production composition, attended hardware, and full Naga suite are UNFINISHED. Installed guard/priority unchanged; Dock reserved inactive excluded; new candidate APIs/tests untracked, uncommitted, not pushed/packaged/installed/deployed (only prior fix3 baseline installed); no Git/release/activation implied; other candidate/dock files untouched.
- Next: stop bounded recovery at this checkpoint. Recommendation: evaluate provider quarantine release proof and complete the full fake gate before any new integration or deployment; not an automatic next wave, no autocommit.

TEST-ONLY. No product edits. No hardware. No deployment.
Product files stay frozen for this wave.

## Supervisor blocked checkpoint 2026-10-29 (HISTORICAL - explicitly SUPERSEDED only for four recovery regressions not global API acceptance)

Supersedes broad acceptance claims. Current gate is UNACCEPTED.
No acceptance or activation is implied.

- Interop with explicit producer env: 3 failed, 12 passed. The 3 red
  cases stay red with no skips or xfails: exporter close cancels
  future with raised RuntimeError and cancelled True; worker stop
  with live child shows tracked zero and alive true with stop
  refused false; heartbeat with tiny timeout shows raised
  RuntimeError and beats zero. The 12 pass are the 7 original plus
  timeout contract, NULL source, same-unique reacquire, gated
  provisional peer loss, and abort revokes.
- Earlier consumer plus 7 interop: 76 passed. The 69 consumer subset
  is unchanged product; the 76 run includes it. Do not claim a full
  new 84 green.
- Style and types: ruff check pass, ruff format check pass on 603
  files, pyright zero errors, all new scoped Python files at or
  below 400 lines.
- Full suite: first attempt with isolated HOME and XDG timed out
  with one early untriaged failure and no summary; second attempt
  with usual HOME and stripped bus env timed out near two thirds
  with no summary. Progress reached installer archive
  parametrization; hang not proved. No full suite pass is claimed
  and only 3 failures globally is not claimed. No leftover test
  processes remained. Do not run more full suite unrequested.
- Producer: 97 OK for handover scope with 53 core plus 44 API, and
  80 OK for the existing gate. Full set shows exactly one known
  preexisting failure in effect sync edge case 3 with TypeError.
  Scoped runtime checks pass and diff check passes; no Pylint pass
  on this host.
- Fourth behavior, docs only: native consumer close with a raising
  disconnect returns success twice. Masked cleanup failure is a
  separate consumer blocker. It is not covered by the 3 red
  exporter tests and awaits a dedicated failing test and recovery.
- Baseline unchanged: installed fix3 baseline unchanged; new
  candidate APIs and interop helpers stay untracked and not pushed,
  packaged, installed, or deployed; physical priority not deployed;
  Dock inactive; stable bus names and service unchanged; other
  candidate and dock work preserved.
- Next: human checkback decides fresh shutdown-focused recovery
  versus leave paused. No further product retry is authorized in
  this wave. Native inflight work cannot be recalled.

## Scope

- Real producer from explicit env root: Exporter plus Broker plus
  WorkerHost. Origin asserted by file path under the requested root.
  No installed fallback. Fake provider and fake cleanup only.
- Real consumer in venv: explicit-bus client plus coordinator plus
  strict JSON codec. Fake cleanup owner tracks held outputs, grabs,
  and worker admission. Synthetic USB ancestors only. No sysfs.
  No device nodes. No GUI, service, daemon, root, or permissions work.
- Private bus only. Dedicated daemon bus with explicit address.
  System python3 child for producer (dbus-python plus GLib) and venv
  client (dbus-next). All inherited bus env stripped. HOME and XDG
  and TMPDIR isolated under the shared temp root. Skip with clear
  reason when the explicit env is unset. No session bus use.
  No hardcoded external checkouts in default runs.

## Harness closure

- Server helper runs GLib MainLoop in a thread and WorkerHost in its
  own thread. Shutdown runs exporter close then worker join-then-stop,
  then quits the GLib loop, joins its thread, then closes the server
  bus. Worker join runs off the loop. This order is explicit in code.
- Ledger exposes provider ledger plus drain, retire, provisional,
  and publish counts, plus pending ticket, quarantine flag,
  published-empty flag, per-RPC counts, worker pending count,
  active RPC count, and loop error records.
- Test side validates child stderr after clean shutdown. Markers
  checked case-insensitively: never retrieved, unraisable, destroyed,
  shielded. Any marker fails the test. It does not normalize a
  dirty shutdown as pass. On failed cleanup the test force-kills
  only as failed-cleanup recovery and then fails. Child start
  failure reaps the child process before reporting.

## What is proven

Original file, all pass, each with a fresh bus and fresh server:

- Happy owned plus noop plus replay. Both routes present. Published
  matches the initial owner. Zero provider drain and zero provisional
  before ACK. Final provider ledger order is drain, retire-unpublish,
  reverify, single activate, publish. Owned result has remapping_ready
  false. Fresh snapshot published lease equals the owned lease and
  resolves to the wired route. Second transfer is a local noop with
  zero new cleanup and zero new publish. Duplicate Complete with the
  same ticket and source returns the identical owned lease with zero
  new publish. GetOutcome and Abort on the same ticket return the
  same owned outcome with zero new publish.
- Unauthorized separate connection denied before provider work.
  RPC snapshot count stays zero. No drain and no publish.
- Malformed rejected with InvalidRequest and zero publish. Cases are
  duplicate JSON keys, non-int schema_version (boolean true), and an
  oversize document over 64 KiB. No other malformed shapes are
  claimed here.
- Stale and unknown blocked with Stale and zero publish. Cases are
  stale incarnation, stale revision, wrong source on a fake ticket,
  and unknown tickets for Complete, GetOutcome, and Abort. Pending
  stays empty. Eviction is not proven here because it needs 17
  genuine outcomes.
- Name loss blocks the old ticket. After close, the server shows
  quarantine. A new connection with a new unique name gets Stale on
  the old ticket Complete, and a new Begin is Stale or Quarantined.
- Peer loss before ACK shows no publish and quarantine. An unrelated
  private connection close does not revoke the active client.
- Cancel before ACK during gated consumer cleanup finishes owned
  cleanup, clears held outputs and grabs, shows zero publish, and
  close replays the first Stale error.

New shutdown file, fresh server per case:

- Timeout contract without blind retry: PASS. Drain gate set, short
  Complete timeout, transfer fails, RPC shows exactly one Complete
  and at least one GetOutcome, pending remains, close replays error.
  No second Complete is sent.
- Abort revokes with no publish: PASS. Begin then Abort before
  Complete returns aborted, zero publish, pending empty.
- Valid-ticket NULL source: PASS. Empty published setup, Begin with
  NULL source, Complete with NULL source returns owned. Wrong
  non-NULL source on the same valid ticket is Stale.
- Same unique reacquire blocks old ticket: PASS. Same D-Bus
  connection releases the well-known name and reacquires it, so the
  unique name is unchanged. Old ticket Complete is Stale and the
  server shows quarantine. This proves same-connection loss and
  reacquire, not a reconnect requirement.
- Gated provisional peer loss with no publish: PASS. Provisional
  gate set, Begin, Complete started in background, client close
  before gate release, gate cleared, Complete fails, zero publish.

## Confirmed blockers, expected red

Three tests fail as intended and must not be weakened:

- Exporter close cancels the owned RPC future. Setup uses
  object.__new__ with a pending future, drained set, tiny timeout.
  Result is raised RuntimeError and cancelled True. Correct barrier
  must not cancel. Actual is cancel. FAIL proves wait_for wrapping
  cancels the worker RPC future instead of a clean ownership
  barrier.
- Worker stop with a live owned child. Setup creates one owned
  async child under shield, cancels the outer future, observes zero
  tracked futures with one live child. Correct stop must refuse
  while the child is alive. Actual stop does not refuse. FAIL
  proves stop checks only futures and can halt with a child
  abandoned. The probe releases and joins the child safely so no
  loop is leaked; the failure is the missing refusal, not cleanup.
- Heartbeat blocked by drain wait. Setup uses a done future with
  drained clear and a tiny timeout plus a concurrent beat task.
  Correct wait must let beats run. Actual beats are zero during the
  blocking Event wait. FAIL proves threading Event wait stalls the
  event loop and can stall bus and owner readiness.

Additional blocker, docs only:

- Consumer double close with a disconnect that raises currently
  returns success twice instead of caching fixed Unavailable and
  replaying exact identity without retrying disconnect. The existing
  consumer focused test expects non-throwing close, so no interop
  change is made here. Do not present double close as false proof
  of clean close.

## Not proven

- Evicted-ticket future-mutation block needs 17 genuine outcomes.
- No hardware atomicity. No mode, proxy, held-key, or grab gates.
  Owned is ownership-ready only, never remapping-ready.
- One transport at a time. Default dual guard unchanged. Dock work
  excluded. Other owner candidate, dock, and route files untouched.

## Files

- tests/test_transport_handover_interop.py
- tests/transport_handover_interop_server.py
- tests/transport_handover_interop_fakes.py
- tests/test_transport_handover_interop_shutdown.py
- docs/transport-handover-interoperability.md

All Python files stay at or below 400 lines.
