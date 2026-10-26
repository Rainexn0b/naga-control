# F17 Investigation, 2026-10-14

Docs-only record. Initial incident observation at HEAD `d960f69`;
current HEAD is `e081598` (committed other-owner GUI key-recorder fix
in `src/naga_control/gui/key_recorder.py` and
`tests/test_gui_key_recorder.py`, preserved and untouched). Uncommitted
reviewed source work in 6 product files plus 2 modified and 4 new test
files and docs is preserved; source and snapshot contracts unchanged.

## Environment

- Installed v0.5.0; kernel 7.2.9-2-cachyos; one HyperSpeed `1532:00E8`,
  12-button plate.
- Consistent installed OpenRazer 3.12.1.pr2904.fix2-1 cohort with DKMS
  listed for the running kernel (inventory only, not fresh hardware
  acceptance).

## Reported failure

- User set `ring_finger` to Right Ctrl, default profile active, software
  mode, revision 17; no effect. Not an Alt-mapping error.

## Incumbent service observations

- Naga process up since Oct 13 login; initial journal unsupported, but
  latest snapshots showed desired/observed software, mode ready true,
  calibrating false, no errors or settings failures. Generation rose
  2355 to 2362: rescans, NOT proof of a 30s loop or exact trigger.
- A read-only 40s snapshot sample stayed available, so a perpetual
  30s loop was not established.

## Read-only input observation

- Proc-owned handles plus sysfs corroborated 3 physical USB interfaces
  plus 5 virtuals; only user-authorized read-only observation of the
  service-owned virtual keyboard and interface-01 proxy (O_RDONLY, no
  grabs, no writes).
- First and third captures aborted when service virtual-device handles
  disappeared before F17/RightCtrl was recorded; the second refused at
  setup with virtuals missing. Devices were present again afterward.
- Supports remapping-session loss/rebuild; NOT proof physical F17 was
  missing, nor proof a user press caused teardown.

## Investigator limits

- The observer opened no physical event nodes, and the investigator
  issued no explicit mode write, daemon restart, permission change,
  raw HID, or hardware pytest. Only GetSnapshot/GetConfiguration with
  `--auto-start=no`; journals read-only until approved recovery. The
  approved normal service startup itself established normal grabs and
  may reapply mode/profile; no-grab/no-write covers only the observer.

## User-approved recovery

- User approved temporary Naga-only debug stop/start and normal
  restoration (GUI quit, backup keyboard, released keys). Closing the
  window left the tray running and reactivated the normal service after
  the stop; actual tray Quit resolved it. No evidence linked GUI
  reactivation to the initial failure.

## Post-recovery evidence

- Temporary installed AppImage debug transient unit (KillMode=mixed);
  startup available; user confirmed F17/RightCtrl works again.
- Read-only virtual capture exit 0: 6 KEY_RIGHTCTRL (97) down and 6 up,
  no F17 leak, no repeats/SYN_DROPPED. Debug frames recognized
  `ring_finger`; no failures in that short run.
- Debug unit stopped; normal service restored 21:30 local: available,
  generation 2, software/software, mode ready true, no errors.
  OpenRazer daemon process unchanged; saved configuration fingerprint
  identical. No product code, configuration, or image changes by this
  investigation.
- After normal restoration the user rechecked F17: still working. The
  debug unit was inactive and all observers gone; no additional
  hardware tests were run.

## Safe checks (supervisor-provided, exit 0)

- `.venv/bin/pytest -q tests/test_action_dispatcher.py tests/test_frame_planner.py tests/test_source_frame_consumer.py tests/test_virtual_keyboard.py` -> 25 passed.
- `.venv/bin/pytest -q tests/test_service_mode.py tests/test_service_mode_recovery.py tests/test_service_state_poll.py tests/test_first_slice_session.py` -> 23 passed.
- 48 total safe tests. Temporary observer `/tmp/opencode/naga-f17-observe.py`
  reviewed and compiled; not a repo product path.

## Conclusion (cautious)

- Live remapping/forwarding lifetime failure, not a bad binding or an
  unemittable RightCtrl. Initiating exception/trigger not captured: old
  process ran a normal journal, not debug.
- Mode drift/idle wake are hypotheses, not confirmed today. See
  [binding recurrence](binding-recurrence-2026-10-06.md),
  [troubleshooting](troubleshooting.md), [hardware validation](hardware-validation.md).
- Snapshot readiness checks session presence, not all reader health
  (`src/naga_control/service/snapshot.py`,
  `src/naga_control/application/remapping.py`); see [architecture](architecture.md).
- No speculative root-cause code fix was made.

## Next if it recurs

- Collect timestamp, non-activating snapshot, and focused
  lifecycle/reader failure details BEFORE restart. Permanent fix needs
  better evidence or a fake repro; idle/wake gate still pending with no
  new acceptance claimed here.

## Followup: failure-propagation fix (fake-verified, not deployed)

- Preserves all history above. No claim proven about the Oct 14 trigger;
  natural idle/wake remains unverified. This fixes a confirmed
  current-source gap, not a guessed historical OpenRazer cause.
- Gap: `FirstSliceSession` collected reader errors but ignored EOF and
  unexpected cancel, kept `running` true while one reader was done, and
  had no production consumer; `NagaService` poll checked session
  presence, not reader health. A partial reader exit could leave a
  phantom healthy service with no recovery or logging. `SourceReader`
  also lost a stop cleanup failure on second stop, risking unverified
  regrab.
- Fix (routine internal wiring, no public/schema/required-protocol change):
  any unexpected reader end (raised error, `SourceReadResult.error`,
  clean EOF, unexpected cancel) is a once-only session failure.
  Intentional stop/startup rollback is not failure. The failing
  reader local cleanup runs first; the session then fences the worker
  synchronously before sibling/global teardown, releases held outputs,
  and stops via one owned shielded barrier (`_request_stop`, no extra
  wrapper). `SourceReader.stop` caches its first cleanup failure and
  re-raises it; ordinary read errors with clean cleanup still allow
  autorecovery. `NagaService.record_input_failure` is once per active
  session and rebuilds only via bounded poll/rescan/mode-verification/
  proxy-before-grab. Logs use fixed `00`/`01`/`02` (else `unknown`),
  fixed `EOF`/`cancel`/`error`, class only, and integer errno 1..4095
  only (bool/subclass rejected). No exc_info, raw message, chain,
  serial, USB path, or eventN in new logs or snapshot error.
- Changed paths only:
  `src/naga_control/application/remapping.py`,
  `src/naga_control/application/service_factory.py`,
  `src/naga_control/service/runtime.py`,
  `src/naga_control/service/source_reader.py`,
  `tests/test_session_reader_failure.py`,
  `tests/test_service_reader_failure.py`,
  `tests/reader_failure_fakes.py`,
  `tests/test_source_reader.py`,
  plus this doc and [architecture](architecture.md).
  `src/naga_control/service/session_lifecycle.py` untouched.
- Fake verification (no hardware, no live bus/service/GUI/daemon):
  behavioral RED used OLD-API (no `on_failure`) against baseline
  `e081598` in `/tmp/opencode/naga-reader-baseline-red` (git archive,
  new fakes/tests overlaid, real root fixed, import asserted under
  baseline `src`). `test_old_api_fails_open_without_callback` fails
  with `AssertionError: strict health must fail when one reader ends,
  assert not True` (phantom healthy, siblings keep running), not
  `TypeError`. GREEN after fix covers OSError/result-error/EOF/cancel,
  F17 held RightCtrl then fault via real `create_service` factory with
  real `FirstSliceSession`/`SourceReader`/`FrameParser`/`Forwarder`
  and fake queues, sibling/global teardown, fenced worker, poll
  recovery, duplicate-once, old-ignore, and sanitized warnings.
  See [hardware validation](hardware-validation.md) for pending
  physical checks.
- Status: NOT DEPLOYED. Installed product files match `e081598` and
  were not changed, restarted, upgraded, or rebuilt by this wave. No
  hardware acceptance claimed. Needs guided natural sleep/wake and
  reconnect checks before release.

## Followup: forwarding cleanup barrier (fake-verified, not deployed)

- Preserves all history above. No claim proven about the Oct 14 trigger;
  this fixes a confirmed current-source blindspot found during review,
  not a guessed historical cause.
- Gap: `SourceForwarder._cleanup` suppressed release, ungrab,
  source-close, and proxy-close errors, cleared flags, and made later
  `stop` a silent no-op. `SourceFrameConsumer.consume` calls
  `forwarder.stop` before `SourceReader.run` finally `stop`, so the
  existing reader stop cache could not observe an earlier forwarder
  cleanup failure. A failed physical close could then report success
  and allow unsafe auto-regrab. `SourceReader.start` also set started
  only after `sink.start`, so a startup failure left no owned stop.
- Fix (routine internal wiring, no public/schema/required-protocol change):
  forwarder attempts all releases despite one ordinary `Exception`,
  caches the first such failure, and every later `stop` re-raises the
  same object without retrying operations. Start and forward preserve
  their primary activation or forwarding error and cause identity;
  cleanup collection itself never masks the primary. Consumer preserves
  its active emit, parse, unsafe, or write primary while retaining the
  cached cleanup for the later explicit stop. Reader preserves a raised
  primary and a read-error result while still caching the one-shot
  stop; clean EOF with a cleanup failure raises the cleanup. Reader
  owns stop after entered `sink.start` even when `start` raises, and
  blocks restart after a cached stop failure. Group stop therefore
  keeps `SessionLifecycle.unsafe` true as a per-service failed-cleanup
  barrier requiring operator recovery/restart after resources are safe.
  This barrier does not claim a failed close freed the kernel descriptor
  and does not autoretry itself clear. Ordinary errors with clean
  cleanup still autorecover through the existing poll path. No new logs
  carry raw messages, chains, serials, USB paths, or eventN.
- Changed paths only:
  `src/naga_control/service/source_forwarding.py`,
  `src/naga_control/service/source_reader.py`,
  `src/naga_control/service/source_frame_consumer.py`,
  `tests/test_forwarding_cleanup_failure.py`,
  `tests/test_source_cleanup_failures.py`,
  `tests/reader_failure_fakes.py`,
  `tests/test_source_reader.py`,
  plus [architecture](architecture.md) and this doc.
- Fake verification (no hardware, no live bus/service/GUI/daemon):
  behavioral RED for all three new tests is `Failed: DID NOT RAISE
  OSError` (silent success where a barrier is required), not a missing
  API. GREEN covers active read fault plus ungrab/source/proxy faults,
  consume emit failure plus forwarder faults inside `consume`/`forward`,
  clean EOF plus cleanup fault, and post-grab held-keys startup failure
  plus cleanup fault, each with real `SourceForwarder`/`SourceReader`/
  `FirstSliceSession`/`SessionLifecycle`, three-proxy proof,
  all-resource attempts, primary versus cleanup identity kept separate,
  blocked replacement, cached rethrow without duplicate operations,
  and sanitized logs. Direct consumer double-fault checks cover emit,
  proxy write, and unsafe plans. See
  [hardware validation](hardware-validation.md) for pending physical
  checks.
- Status: NOT DEPLOYED. No hardware acceptance claimed. No masking is
  accepted before deployment. Needs guided natural sleep/wake and
  reconnect checks before release.

## Post-review receipts (2026-10-14, docs-only wave)

- Scope: this wave edited only `docs/architecture.md` (cleanup-barrier
  wording fix above) and this doc (receipts). No product, test, config,
  or other-doc edits. No app executions, tests, or Python checks by this
  wave; ASCII and local-link check only. No live bus/service/GUI/device,
  root, daemon, network, hardware, or Git mutations. User-approved
  Naga-side fixes and local patched AppImage install only; no OpenRazer
  upgrade, release, or Git mutations.
- State preserved: HEAD `e081598` plus uncommitted reviewed overlays in
  6 product files (`application/remapping.py`,
  `application/service_factory.py`, `service/runtime.py`,
  `service/source_forwarding.py`, `service/source_frame_consumer.py`,
  `service/source_reader.py`), 2 modified tests
  (`test_source_cleanup_failures.py`, `test_source_reader.py`), 4 new
  tests (`reader_failure_fakes.py`,
  `test_forwarding_cleanup_failure.py`, `test_service_reader_failure.py`,
  `test_session_reader_failure.py`), and docs. Source and snapshot
  contracts unchanged. Earlier phantom-health behavioral RED against
  baseline `e081598` PASS repro; subsequent cleanup RED `DID NOT RAISE`
  before fix. No historical Oct 14 trigger proof.

### Final source verification (supervisor-provided)

- Focused fake suite, exact supervisor command:

  ```bash
  .venv/bin/pytest -q tests/test_source_cleanup_failures.py tests/test_forwarding_cleanup_failure.py tests/test_source_reader.py tests/test_source_forwarding.py tests/test_source_frame_consumer.py tests/test_session_reader_failure.py tests/test_service_reader_failure.py tests/test_first_slice_session.py tests/test_service_factory.py tests/test_session_ownership.py tests/test_session_teardown.py tests/test_service_session_barrier.py tests/test_service_session_lifecycle.py tests/test_service_worker_fencing.py tests/test_service_mode.py tests/test_service_mode_recovery.py tests/test_service_state_poll.py tests/test_action_dispatcher.py tests/test_frame_planner.py tests/test_virtual_keyboard.py
  ```

  Result: 270 passed in 1.82s.
- `ruff check .`: pass. `ruff format --check .`: pass (473 files).
  `pyright`: all pass.
- Changed docs: ASCII and local links pass. All Python files at or below
  400 physical lines (supervisor pass).
- Earlier whole-suite run for the FIRST fix only: 4094 passed,
  2 coverage-skips, 5 hardware deselected in 575.95s. That run predates
  the cleanup barrier and is NOT final acceptance.
- FINAL full suite for the combined source is already running in the
  background; the parent will receive it. Currently PENDING; no pass
  claimed here. Covers `test_source_cleanup_failures.py`,
  `test_forwarding_cleanup_failure.py`, `test_source_reader.py`,
  `test_source_forwarding.py`, `test_source_frame_consumer.py`, and the
  session/service tests listed in the command above; see
  [architecture](architecture.md) for the barrier contract.

### Local candidate build (prepared, not installed or released)

- Built by the standard builder from `git archive HEAD`
  `e0815987631f6dc9b5d4843df02fff7e342fa2fb` plus the exact 6 reviewed
  product overlays (tests/docs overlaid for build context only;
  unrelated mods not shipping). Stage:
  `/tmp/opencode/naga-reader-local-20261014.17EoNd`.
- Build step shape (`<stage>` is the path above, `<repo>` is the repo
  root):

  ```bash
  PYTHONPATH=<stage> PIP_CONSTRAINT=<stage>/LOCAL-RUNTIME-CONSTRAINTS.txt <repo>/.venv/bin/python -m buildpython --run-steps AppImage --verbose
  ```

  Result: PASS in 17.3s under local CPython 3.14.7.
- Runtime: all packaged distribution versions matched baseline;
  committed GUI fix preserved; no OpenRazer package bundled or changed.
- Candidate: `dist/Naga-Control-0.5.0-x86_64.AppImage`, 107158008 bytes,
  sha256 `961029b8507d5317610bbef725766a9a516bc2817df3076263e7f38138cc37fb`.
  Labeled LOCAL UNRELEASED 0.5.0 patch, not a canonical release. No Git
  commit, tag, publish, or installed-tag change.
- `LOCAL-BUILD-PROVENANCE.json` in the stage records base, overlays,
  hashes, and rollback.

### Extracted-image smoke validation (supervisor-provided, localhost only)

- Supervisor extracted the ACTUAL image with `--appimage-extract` to
  `smoke-extracted/squashfs-root`; every Python product file is
  byte-equal to the reviewed source; all dependency versions match the
  installed baseline.
- Runtime imports verified FROM the bundle: `dbus`, `dbus_next`,
  `evdev`, `numpy`, `pyudev`, `tomli_w`, `packaging`, `naga_control`;
  `openrazer.client`/`openrazer_daemon` host-bridge imports PASS (no
  DeviceManager); Qt `QApplication` offscreen PASS (no app main);
  `service`/`capture`/`integration` `--help` PASS; temporary integration
  payload (8 files, KillMode=mixed) PASS.
- Same 270 fake tests using the EXTRACTED site (`PYTHONPATH` plus
  `-o pythonpath=`) PASS in 2.00s with an import-origin assertion (not
  the editable tree).
- `docker` and `unsquashfs` are not installed, so no portable
  clean-distro or Ubuntu 22.04 ABI gate is claimed; localhost-only
  validation.

### Deployment status (not yet done)

- Deployment is NOT YET DONE; source final full suite is pending (see
  above). No live hardware events or mutations by this wave.
- Persistent rollback baseline
  `e42ffda18a0662c151123ce02f49ec48642f92d5f4b50106982d071c3dc8c212`
  saved at `~/.local/share/naga-control/rollback.pre-reader-fix-20261014.AppImage`.
  Installed v0.5.0 image is unchanged. Saved configuration at latest
  revision 24 (`ring_finger` -> `right_ctrl`) intentionally preserved.
- Parent will ask the operator for GUI quit, backup keyboard, and
  buttons released before a Naga-only restart and a manual F17 check
  after final gates. Natural idle wake/reconnect remain pending; see
  [hardware validation](hardware-validation.md). No new hardware
  acceptance claimed here.

## Final local deployment receipt (2026-10-14, supersedes status above)

- Status: LOCAL DEPLOYED MANUAL USER CONFIRMED. Earlier `NOT DEPLOYED` / `NOT YET DONE` notes above are phase-time facts, retained unchanged and superseded by this receipt.
- Final source checks PASS: `.venv/bin/pytest -q` exit 0 with 4102 passed, 2 coverage-unavailable skips, 5 hardware deselected, 7 dbus_next deprecation warnings, 540.85s. The 270 focused fake tests, `ruff check .`, `ruff format --check .`, and `pyright` PASS as already recorded. All Python at or below 400 physical lines; changed docs ASCII and local links PASS. Product bytes unchanged since checks.
- Local candidate is `e081598` plus 6 reviewed product overlays: sha256 `961029b8507d5317610bbef725766a9a516bc2817df3076263e7f38138cc37fb`, 107158008 bytes. Source hashes proven on the extracted image AND on the actual mounted running normal service. All packaged dependency versions match the prior installed baseline; committed GUI fix preserved; no OpenRazer packages changed. Host-only CPython 3.14.7 build, not canonical; Docker/unsquashfs absent so no portable clean-distro/ABI gate. Version/tag stay 0.5.0/v0.5.0 with NO commit, tag, or publish.
- While waiting for the final suite on the OLD installed image (Naga PID 239992, OpenRazer PID 1390), the operator reported awake-but-mapping-fails. Cached snapshot first showed unavailable generation 15 with no observed mode and hardware-unavailable mode error, then available generation 29 software/software mode-ready true without restart. Saved config revision 24 (`ring_finger` KeyAction `right_ctrl`, sha `5504df68ae1c465dc25649cc185cdd39d03aa107012ecad2b5c3491a8a0923e`) unchanged.
- Old PID 239992 journal shows 21:40:27 asyncio ReadIterator `next_batch_ready` OSError EBADF followed by InvalidStateError, just after another session startup at 21:40:26. That is EVIDENCE, not proof of the initiating cause, and our patch does NOT fix external python-evdev upstream code. OpenRazer journal shows 22:35:32 idle, 22:43:34 verified driver-mode restoration, 22:43:42 resume/settings driver mode, plus 22:30:35 screensaver-suspend brightness TimeoutError. Chronology correlation is not causal proof.
- Two timed virtual-observer windows (old 35s, new 40s) each reported READY then ZERO events (no F17, RightCtrl, or SYN_DROPPED). The user answered prompts, but precise press-vs-window alignment was NOT established, so this instrumentation is INCONCLUSIVE. It MUST NOT be read as proof the pipeline was broken, nor as captured post-patch CTRL pairs. Manual failure before and manual success after remain the explicit observations.
- The user explicitly approved extra read-only physical capture plus an OpenRazer mode read BEFORE install, with no grabs, writes, mode change, daemon restart, or permission change. Reads used only `getDevices`/`getVidPid`/`getDeviceMode` against the exact single `1532:00E8` target (mode 3:0). The old Naga unit then stopped NORMAL (exit 0 / Result success under KillMode=mixed; FUSE helper kill was normal unit cleanup, not Python SIGBUS) inside the already-approved Naga-only stop window. GUI absent, one HyperSpeed transport, backup keyboard available, all buttons released, other installer stopped.
- With Naga STOPPED, a new read-only physical capture (no EVIOCGRAB; USB ancestor and opened-FD identity validated by the existing capture_cli/open_sources path) ran 40s over all 3 interfaces: interface 01 KEY_F17 down 3 / up 3 / repeat 44, ending on duration elapsed with identities redacted. No RightCtrl appeared, as expected for raw physical input. No explicit mode writes and no OpenRazer restart occurred; driver read stayed 3:0. This confirms F17 reaches Linux AFTER Naga stopped, not that it had reached the running reader at the earlier failed instant. Raw file stays OUT of the repo at `/tmp/opencode/naga-reader-local-20261014.17EoNd/physical-f17-before-install.json`.
- Rollback baseline `e42ffda18a0662c151123ce02f49ec48642f92d5f4b50106982d071c3dc8c212` verified at `~/.local/share/naga-control/rollback.pre-reader-fix-20261014.AppImage`. Candidate copied adjacent, hash-verified, fsynced, then atomically installed with os.replace (no in-place inode overwrite/truncation); config and installed tag unchanged. Installed-image import, host-bridge, and new runtime checks PASSED before start.
- Only the normal `naga-control.service` was started once. The first non-activating GetSnapshot raced bus-name registration (Destination does not exist); the next snapshot was available, with NO second restart and NO retry hardware writes. New PID 563850 on the normal unit with KillMode=mixed; all 6 actual mounted product files hash-match the reviewed candidate. Startup may reapply the existing profile/desired mode through NORMAL existing startup (user-approved), so do NOT claim zero hardware writes in total.
- Final post-check snapshot: available generation 2, desired software / observed software, mode_ready true, mode_error None, settings_failures []. Five owned uinput handles; new-process journal had ZERO warning/error entries; OpenRazer PID 1390 unchanged and config SHA above unchanged. After requested RightCtrl taps, hold, release, and pointer/click/scroll checks, the user explicitly confirmed Works and mouse feels normal. This is MANUAL post-install acceptance, not instrumented paired-output proof, and NOT natural idle/wake or reconnect acceptance. See [architecture](architecture.md) and [hardware validation](hardware-validation.md) for pending gates.
- What this fixes, and what stays open: the patch fixes phantom-healthy reader-end and cleanup-masking gaps found in current source; it does not prove the Oct 14 trigger, which was never captured. The upstream evdev EBADF/InvalidStateError path remains possible and unfixed by us. Natural idle/wake and reconnect acceptance remain pending.
- Provenance kept at `~/.local/share/naga-control/local-reader-fix-20261014.json`, plus staging `LOCAL-BUILD-PROVENANCE.json` and `candidate.sha256`. Installed patch is LOCAL UNRELEASED, not a release. GUI left closed with no observers or debug service left; the parent does the final read-only confirmation after docs.
