# Transport-Handover Consumer Candidate (Isolated, Opt-In, Fake-Only)

Consumer side of the frozen v1 contract in
`/home/cyril/Projects/openrazer/docs/naga-handover-api-candidate.md`
(SHA256 `3b8bb74dae50afa65230145d65b660e25dfb45febd8a2509d9c9eebd99e39507`).
Default installed guard, service, GUI, and routing are unchanged; no real
input or hardware adapter is touched. No `candidate_*` or `dock_*` imports.

## Owned Paths

- `src/naga_control/domain/transport_handover.py`: pure states, priority,
  no-op rule, typed errors with fixed sanitized text (`repr` carries no
  serials, paths, or tokens). Ancestor check is a strict canonical-subset
  lexical check (`/sys/devices/...`, ASCII, no whitespace/NUL, no
  `virtual`/`input`/`event` prefixes, ≤256 bytes, USB component plus
  dashed final component), never provenance. This is intentionally
  stricter than the historical prototype lexicon (which allows
  non-ASCII, `usbfoo`, and CR whitespace); it is not claimed as exact
  parity. Real USB canonical records interoperate; no source core change
  is authorized. Golden vectors pin the subset boundary.
- `src/naga_control/ports/transport_handover.py`: `HandoverPeer` and
  `CleanupOwner` protocols only; `stop` is documented local-only evidence.
- `src/naga_control/adapters/openrazer/transport_handover_wire.py`: strict
  JSON codec (exact closed keys, native `int` never `bool`, generations and
  revisions `1..2^64-1`, 32 lowercase hex opaque IDs, 64 KiB UTF-8 bound;
  duplicate keys, NaN, Infinity, missing, extra, and coercions rejected).
- `src/naga_control/adapters/openrazer/transport_handover_client.py`:
  native explicit private-bus `dbus-next` peer. The factory requires an
  explicit bus address, installs the owner watch and subscription before
  resolving anything, owns `org.nagacontrol.TransportHandoverCandidate1`
  with `DO_NOT_QUEUE`, pins the server unique owner across
  resolve/introspect/re-resolve plus a consumer-lease check, and never
  follows a new owner or re-acquires a handle. Every reply is revalidated
  after its await (closed/invalid state plus bound sender). Ordinary
  `connect` failures are sanitized to `Unavailable` from `None` (raw OS
  text never surfaces); `CancelledError` is preserved. Factory teardown
  runs one owned barrier to completion despite repeated caller cancel
  via the native close helper: remove/release/disconnect exactly once
  each, primary fixed error or caller cancel preserved, secondary
  failures never mask the primary and carry no raw context. `close`
  immediately blocks RPC admission and post-reply use, then joins one
  owned non-throwing task via `shield`: remove, release, and disconnect
  are each attempted once despite ordinary errors, the first fixed
  `Unavailable` is cached, and every later `close` replays the same
  error object with no retry. Attempted versus confirmed state is
  tracked; `disconnected` is true only after a successful disconnect.
- `src/naga_control/adapters/openrazer/transport_handover_close.py`:
  cohesive native teardown barrier. `teardown_native_bus` attempts each
  requested native call exactly once, preserves a directly raised
  `HandoverError` identity, maps ordinary failures to fixed
  `Unavailable`, and scrubs `__cause__`/`__context__` so `str`/`repr` and
  formatted tracebacks carry no raw serials, paths, or OS causes.
  `join_teardown`/`join_construction_teardown` join the owned task
  despite repeated cancellation; the caller then re-raises its primary.
- `src/naga_control/adapters/openrazer/transport_handover_connection.py`:
  explicit construction handshake (name resolution, export verification,
  owner subscription, bounded watch with two flags plus a generation
  counter, fixed error mapping). Any server change, or any consumer
  lease glimpse away from the claimed name (even if it reads back as
  owned at the end, e.g. loss plus reacquire during introspection),
  fails closed as `Stale`. Only the initial acquisition with
  `new == me` is allowed; no unbounded per-event storage.
- `src/naga_control/application/transport_handover.py`: owned
  cleanup/transaction coordinator on injected ports only. Exact
  port-boundary gates (`Snapshot`, `BeginReply`, `Outcome`, `CleanupAck`
  checked with `type(x) is T` before any field access) run before fence
  and `Complete`; a malformed peer object such as `None` maps to fixed
  `Unavailable` without re-accessing the invalid snapshot and without
  escaping an owned exception. First fixed error is cached across
  join and close; failed cleanup stays terminal.
- `src/naga_control/application/transport_handover_operation.py`: owned
  operation state (one ticket, cached outcome, first-fixed-error retention,
  local-only nonce minting).
- `tests/transport_handover_fakes.py` plus `test_transport_handover_*`:
  fake-only gates with strict zero loop-error records. Fakes track real
  held-output/grab/worker state cleared only by `stop`.

## Order And Barriers

```text
snapshot validation -> fence -> Begin -> owned cleanup stop (ACK)
  -> Complete -> strict bound Outcome proof (historical, ownership-only)
```

- No-op when the exact current published route is already the highest
  verified target: no `Begin`, fence, or cleanup.
- Unresolved published IDs, mixed serials, duplicate USB ancestors, dock
  transports, and quarantine all fail closed with no effects.
- Once the local fence is attempted, every failure path (Begin failure,
  malformed reply, binding mismatch, stale cancel, fence partial-failure)
  still runs exactly one owned local stop — with the server ticket when
  one arrived, else a locally minted nonce never sent remotely — and
  never Completes. No false ACK is produced for unknown tickets.
- Wrong ACK or failed cleanup never reaches `Complete`; the pending ticket
  is aborted query-free and the client barrier is held. Failed cleanup
  blocks replacement transfers; close replays the first fixed error.
- Caller cancellation retires the exact ticket and requests `Abort` when
  known, but the owned cleanup continues and stays joinable. Late results
  after a stale mark are rejected, never treated as new readiness.
- `Complete` timeout or uncertain reply queries read-only `GetOutcome` for
  the exact bound ticket; `Complete` is never blindly retried.
- Pending or unknown outcomes report `Unconfirmed`/`Unavailable`/`Stale`;
  owned outcomes carry `remapping_ready=False` and never imply grab or
  remapping readiness. Later bridges own mode, proxy, held-key, and grabs.
- Close owns one non-throwing task that joins the operation, closes the
  peer exactly once, then replays the first fixed error. Close while idle
  invents no remote ACK or cleanup session.

## Validation

```bash
.venv/bin/pytest -q tests/test_transport_handover_wire.py \
  tests/test_transport_handover_client.py \
  tests/test_transport_handover_client_races.py \
  tests/test_transport_handover_client_shutdown.py \
  tests/test_transport_handover_coordinator.py \
  tests/test_transport_handover_races.py \
  tests/test_transport_handover_admission.py \
  tests/test_transport_handover_private_bus.py
.venv/bin/ruff check <owned files>
.venv/bin/ruff format --check <owned files>
.venv/bin/pyright <owned new src files>
wc -l <owned files>; git diff --check
```

Current receipt (worker-run, supersedes the 69-pass claim):
`79 passed`, `ruff check` clean, `ruff format --check` clean,
`pyright` 0 errors on owned src and owned tests, `git diff --check`
clean, every owned Python file at or below 400 physical lines.
New coverage: truthful native close (disconnect/remove/release failures
raise the same fixed `Unavailable` with exact identity, one native
attempt each, redacted `str`/`repr`/traceback, attempted vs confirmed
disconnect); gated release with two waiter cancels plus third join;
factory primary preserved when release/disconnect fail; second-handler
construction failure disconnects exactly once; factory repeat cancel
joins owned teardown; native close failure propagates through the
existing coordinator `close` port with no false ACK; successful close
remains idempotent.
Non-private-bus tests scrub `DBUS_*` from the environment; private-bus
tests strip `DBUS_*` and spawn an explicit bus only.

No hardware markers are overridden and no live operations run.
Cross-pointer validation against the actual producer exporter happens after
both sides finish, owned by the supervisor.
