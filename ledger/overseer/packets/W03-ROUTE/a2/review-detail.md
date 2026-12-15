ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=22f0fd86a2b149676c122652b796ae474b5da0c8

**Criterion 1: pass.**
- The route runs the real WSL child through the original `_produce` (verified_city_route.py:723) and scores it with the original `inspect.verify` (:920).
- The log shows case 0 at offset 11 scoring 1.0 and case 1 at offset 12 scoring 0.0 (before-test.log:2-3). The same quote earns 1.0 at the right position and 0.0 at the wrong one.
- The invalid case (`{"city":null}`) yields None, kept separate from the measured negative (test file:202).
- No verdict is supplied.

**Criterion 2: pass.**
- The child only receives the projection, which is pinned by SHA-256 (:881, :686).
- The key, scoring and attempt stay on the host.
- Source and dependency pins are rechecked before and after launch (:616-631, :832).
- Cancellation at readiness is reaped (security log:9).
- The pinned-file drift test (test file:490-506) covers `_PINS`, `_SELF`, the Python binary and `wsl.exe`.
- The relay is bound by the `_SELF` hash, so a producer change is detected.

**Criterion 3: pass.**
- The HMAC covers the source, pins, projection, job, attempt, completion and score (:901-905).
- A rehashed wrong span still loses on rescore (contract test:280).
- Tests cover stale, wrong-job, wrong-key, null and field-altered evidence.
- Replay launches only the scorer, with `_transport` called 0 times and `Popen` once (test:275-276).
- Unsupported policies return None (test:353).

**Receipt loss and deadlines: pass.** Early EOF, lost reply, a bad receipt and expiry each launched zero scorers (security log:3-6). Fragmented 7-byte frames succeed.

**Repeatability: pass.** Nine productions, each about 5.4 s (repeated-observations log:1). assertions.json shows 80 assertions before and 99 after, with none missing.

**Not viewed:**
- extract_host.py and inspect_verification.py (optional).
- before-fallback.log and the other logs outside my list.

**Objections:**
- The a1 failure is still unexplained, so it is not shown to be fixed.
- The test double for the relay's Linux side runs only through the Windows harness.
- Scope is two public documents and one extractor, with no hostile-peer claim.