ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=1055de947e7f4337138b80bbbe91bf8a50802e0b (before.json matches this SHA on branch hive/A-01-a1, exit 0 for all three modes)

Per criterion:
1. **Core/plugin split, 41 direct, version paths: met.**
   - builder.diff:149-157 require exactly 41 direct declarations and compare them to the pyproject and lock metadata.
   - builder.diff:166-171 exclude the workspace plugins from the core set.
   - builder.diff:85-113 walk the closure per (name, version, extras) and keep markers without evaluating them.
   - builder.diff:263-272 exercise a marker/version split in memory.
   - before-contract.log:2-6 shows 41 direct, 125 core versions, four plugins excluded and the marker union.
2. **Python, wheels, advisories, terms, isolation, admission: met, with weak spots.**
   - Python: builder.diff:226 checks that 3.11.9 fails and 3.12.3 passes.
   - Wheels: builder.diff:116-129 check wheel presence, hash format and the sdist hash.
   - Advisories: builder.diff:185-221 reconcile scope, severity and fix metadata against the pinned packet (before-security.log:3-21).
   - Admission: builder.diff:229-230 require BLOCKED/"unsafe installation" and mark the toolhive and srt entries `PINNED_NOT_INSTALLED`. Exit 0 verifies the snapshot only (diff:1, :313-316).
3. **Offline repeatable, negative tests, no launch: met.**
   - The script uses only stdlib file reads with SHA pins (diff:22-24, :32-37), no network or subprocess, and runs under `python -IB`.
   - before-test.log shows 9 rejections: digest, constraint, direct declaration, transitive, wheels, wheel hash, advisory, admission and version.

Limits (non-blocking):
- Wheel checks cover count, hash format and filename prefix. They do not check ABI or platform coverage, as diff:315 says.
- Marker-less union closure over-approximates per-platform installs.
- Terms and isolation checks are packet assertions: the SHA is format-checked only (diff:235) and the pins are not re-verified. Legal terms stay unresolved.
- Negative tests catch only `ValueError`, not the specific reason. There are no negative tests for the Python floor, plugin leakage or terms.
- Advisories carry no reachability analysis.

Security/isolation: no installs, launches or writes. Every evidence file is hash-checked and symlinks are rejected (diff:33). The critical advisories (pillow, anyio, pyjwt) stay open and must be resolved before any runtime admission.

I did not read static-closure.json, scan.json, uv.lock or the report. I also did not recompute the log hashes, so I judged the logs as printed.
