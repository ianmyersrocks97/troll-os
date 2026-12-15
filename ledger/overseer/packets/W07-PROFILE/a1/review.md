ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=4251b8fc79834cbdecc6352ce4ef52375e6a1dc7

**Criterion 1 (identity and inventory): met.**
- `check_model_profiles.py:111-121` binds each pin's path, filename, status, size, sha256 and revision to the historic S0-02 record and the W07 observation.
- Lines 288-296 stream the complete SHA-256 and check the first-24-byte hash. The bounded parser is at lines 159-259.
- `before-test.log:2` reports Nanbeige as nanbeige, 524288 context, file type 15, tensors Q4_K 88, Q5_K 12, Q6_K 52, Q8_0 4, F32 45. It reports gpt-oss as 131072 context, file type 38, tensors MXFP4 72, Q8_0 98, F32 289.
- The independent byte scans in `before-typed-fields.log` and `before-whole-files.log` agree with the parser and the pins.
- Gateway order, aliases, LM Studio versus llama-swap b12977, and the 4096/1 slot/reasoning-off settings are fixed projections (lines 301-314). Incumbent thinking and context stay null, and `reports/W07_PROFILES.md` states the limits.

**Criterion 2 (separation): met.**
- `controls` (lines 124-150) requires a distinct second sha256 and reuses `routes.historical`, which rejects any change to the six S0-05 runs.
- Token counts, TTFT and the `current.*` fields stay null, and execution is `NOT_RUN`.

**Criterion 3 (tests): met.** The contract and security groups cover the cases listed below.
- Swapped artifact, alias, `:alias`, bool or float sizes and a missing or identical alternate all raise.
- Malformed GGUF headers, truncations and bad tensor offsets raise.
- In-memory edits to the controls fail with "artifact binding".
- Reparse points, link-count changes and stat drift raise.
- All three test groups exit 0.

**Weight bindings:** both are verified by hash, size and revision, and are held open through the comparison.

**Isolation:** read-only. There are no writes, network calls, processes or model loads. The tests read the real weights only as bytes.

**Objections (minor):**
- `pre["observed"][1]` (line 144) is positional and brittle.
- `EXPECTED` hardcodes the profile facts.