# Candidate-only source payload

This opt-in materializer is separate from the default Python/AppImage build and
does **not** install, activate or launch anything. Supply a trusted cooperative
checkout, the exact reviewed candidate wheel, and a fresh output under a trusted
parent. No downloads, pip, wheel imports or automatic cleanup are used.

```bash
.venv/bin/python -m buildpython.candidate_payload.build --candidate \
  --source . --wheel /path/to/dbus_next-0.2.3+naga.candidate.1-py3-none-any.whl \
  --output /fresh/parent/candidate-payload
```

The result contains `python/naga_control` (including GUI assets and the JSON
dependency guard), the exact 31 dependency members under `python/`, the project
license and original project metadata. The dependency's MIT license, provenance,
metadata and `RECORD` remain byte-exact. No console scripts, D-Bus activation,
desktop entries, systemd units or venv are created. Other runtime dependencies
remain the caller's responsibility; this is not a portable release bundle.

Retain the printed `receipt_sha256` **outside** the payload. Before isolated use,
call `verify_candidate_payload(root, receipt_sha256=..., candidate=True)` from
this module. It reads the entire bounded regular-file inventory without importing
payload code. Extra files (including bytecode), modified code/data/licenses,
symlinks and special files fail. Use `PYTHONDONTWRITEBYTECODE=1` during validation.
A digest proves integrity against that receipt, not a signature, approved source
revision, immutable storage or permission for hardware access. Protect the payload
against later edits; verification is not a filesystem lock or sandbox.

Publication is exclusive: existing outputs are never reused or overwritten;
failure leaves evidence in the claimed output, never recursively deletes it.
The completion receipt is written last. A receipt's existence alone is not
success: the command must succeed and the external digest must verify.

`CandidateServiceProcess` and `CandidateGuiProcess` are explicit embedding APIs,
not installed launchers. They retain native factories through consumer cleanup;
the GUI also joins its worker/thread before releasing signal leases. Callers
must supply a dispatcher that queues signal delivery onto the owning main
thread/loop and retain/pump owners on uncertain cleanup. The native registrar
rejects incumbent handlers, including asyncio Runner SIGINT; do not replace them
to make a launch succeed. Standalone loop/dispatcher ownership belongs to the
separate source-only runners below; installed deployment and attended hardware
acceptance remain separate gates. Construction/start/show never select a route,
scan hardware, restore settings or automatically connect the GUI.

## Explicit source-only runners

Candidate payloads contain separate module entry points (not installed console
scripts). Both require **both** `--candidate` and the exact advertised `--address`;
there is no environment-address fallback:

```text
python -m naga_control.service.candidate_runner --candidate --address <session-address>
python -m naga_control.gui.candidate_runner --candidate --address <session-address>
```

These are API/entry examples, not instructions to activate them on connected
hardware before an attended checkpoint. They leave default launchers, project
scripts, user units and dependency pins unchanged. The service owns a fresh main-
thread asyncio loop without asyncio.Runner or replacing a default loop. The GUI
owns a new QApplication, queued dispatcher and 50 ms Python-signal pulse (no
device polling). It rejects an existing Qt application; use the process embedding
API to cooperate with one. Both reject a running asyncio loop and incumbent OS
signal handlers instead of taking them over.

Runners lend logical signal leases to the process owners and retain the native
leases until all consumer/factory and owning-loop/thread work is joined. Failed
cleanup leaves a fixed diagnostic, owned live loop/app and native leases pumping;
it cannot return success or automatically force-release ownership. Repeated stop
signals cannot bypass that quarantine. Native API/release/dispatcher failures,
replacement handlers and SIGKILL still require operator/process recovery; this
is not an OS exclusion guarantee or a retry API. An unexpected loop stop/Qt quit
is not cleanup proof, and no cancel-all is used to manufacture one.
