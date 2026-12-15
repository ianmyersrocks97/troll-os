ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=82285f7a72f9e5fd4b62f8c29d1918e5984776fc

**C1 pass.** `test_engine_choice.py:93` (`preflight`) pins the drivers, tools, catalog, Python and DLL, plus the accepted packets by SHA. I recomputed the figures from before-test.log:
- Sample-level rounding: 24,580 differences in six cases, 132,096 in the separate probe (lines 131–176), so the media gate is FAIL.
- Scalar fallback and NumPy meshes: same three meshes, with NumPy 1,243 ms against scalar 982 ms, so the verdict is "slower" (177).
- Pair ordering: sound (196–245).

**C2 pass.** Rules are fail-closed and incumbent-first. Wrong output is checked before speed. Ties go to the incumbent. Cold and warm figures and dependency costs are reported. Nothing selects a default.

**C3 pass.** The 38 mutations plus synthetic tie, slower and fast-wrong cases (345) and the security controls (404) refuse with `Popen` patched out, so no children launch. Fallback, authority and receipt logs are in before.json.

**Objections (non-blocking):**
- `refused` (line 337) accepts any of four exception types, so it can't tell which check refused.
- Security-result counts are hard-coded literals (446).
- Budget controls cover only an expired deadline. The 150 s upper bound, 80 s kill and stderr paths are untested.
- The nonce binding (260–290) is only a hash the harness computes on its own capture, so it isn't independent attestation. The report discloses this.
- The report's timing run `ea768aa4f39a` differs from the before-test.log run, so its table was not reproduced from that log.

Isolation: read-only; I read only the permitted files.