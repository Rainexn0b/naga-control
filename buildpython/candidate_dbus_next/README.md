# Candidate-only dbus-next wheel

This **local-input, opt-in** builder repacks the exact PyPI `dbus-next 0.2.3`
wheel as `0.2.3+naga.candidate.1`. It is not referenced by default build steps,
AppImage assembly, project requirements, launchers or installers. It neither
downloads nor installs dependencies and never imports input wheel code.

The sole behavior change is the reviewed `send-reply.patch`: return the result
of `SendReply._exit` from `SendReply.__exit__`. The version module, metadata
Version and dist-info directory also change to identify the candidate honestly.
The original MIT license and all other payload bytes are preserved.

## Explicit construction

Obtain the upstream wheel separately, verifying its provenance. Then, from the
repository root, with a **trusted, existing output parent** and a fresh child:

```bash
.venv/bin/python -m buildpython.candidate_dbus_next.build \
  --candidate \
  --upstream-wheel /path/to/dbus_next-0.2.3-py3-none-any.whl \
  --output /trusted/parent/new-candidate-directory
```

The required input is 57,885 bytes, SHA256
`58948f9aff9db08316734c0be2a120f6dc502124d9642f55e90ac82ffb16a18b`.
`pin.py` records the exact PyPI URL. The builder verifies that digest, the full
member inventory in `upstream-members.json`, metadata, license and every RECORD
entry **before** applying the patch or claiming output. It rejects symlinks,
unsafe/duplicate paths, nonregular or executable archive members, inconsistent
RECORDs and bounded-size violations. Nothing is extracted.

The new mode-0700 directory contains:

- `dbus_next-0.2.3+naga.candidate.1-py3-none-any.whl`
- `requirements-candidate.txt`: exact candidate version and wheel SHA256
- `provenance.json`: upstream, patch, builder and output/member hashes

The wheel embeds the same input provenance in its dist-info directory and has
a regenerated SHA256 RECORD. Output uses sorted, uncompressed ZIP entries,
fixed timestamps and regular 0644 member permissions for reproducibility without
a zlib-version dependency. The three filesystem outputs are private mode 0600.
Rebuilding in another fresh directory produces identical bytes for the same
reviewed builder/input. Existing output is never reused, overwritten or cleaned.
On write failure, retain the partial directory for inspection and choose a fresh
path. The completion receipt is written last; its presence alone is not trust:
verify its wheel hash against the frozen reviewed build receipt. Parent-directory
ownership must prevent concurrent hostile renaming; this is not an adversarial
filesystem sandbox or a signed supply-chain attestation.

The generated requirements file is **not** an instruction or authorization to
install. Candidate acceptance must prove import origin, version, strict error
paths and Naga regressions from these exact wheel bytes in isolated storage.
The baseline dependency remains known to leak handled service errors into its
loop exception handler. Candidate success does not repair the installed baseline.
Deployment, default-build integration and release promotion remain separate gates.
