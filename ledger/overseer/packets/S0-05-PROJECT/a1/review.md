ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=ce9fa904663fb5c41da55bbd191d83eac2b11693

**Criterion 1: PASS.**
- `ops/project_s0_05_routes.py:229-231` checks the original-byte digests before any parsing.
- Inspect identities come only from the host `Origin` (lines 108-115). Line 110-111 requires the outer run ID to differ from the Inspect IDs.
- `gateway_backend` comes from each sample's own metadata (lines 154, 169), not from response headers.
- The unchanged `audit.check` is called with reduced bytes hashed anew (lines 243-244). `check_s0_05_routes.py` is not in the diff.

**Criterion 2: PASS.**
- `test_s0_05_projection.py:346-388` builds real in-memory `EvalLog` objects.
- Tests cover the 5/11 switch (391-403), mixed and direct controls, and the 14-sample extract (405-411).
- Null usage is tested at 413-422. Cache-inclusive input uses `usage_input_tokens` (project:165-167).
- The original route test groups still pass in `before.json`: fallback, route-contract and route-security all have exit 0.

**Criterion 3: PASS.**
- Contract mutations cover stale, mismatched, reordered, partial, retry, invalidated and altered-deployment cases (test:436-507).
- Raw-JSON hazards (NaN, infinity, duplicate keys, oversize, nesting) are at 521-538.
- Canaries do not escape. The adapter re-raises a fixed `ValueError` outside the `except` block (project:245-248). The tests assert no canary in the error and `__context__` is None (540-556).
- Repeated checks return equal results and leave inputs unchanged (401-403).

**Isolation:** The adapter does no I/O. The test child runs with network, subprocess and out-of-scratch writes blocked (test:323-337).

**Objections (non-blocking):**
- `origin.task` is never compared with `host.suite`. The projection uses the host suite (project:241), so a wrong `Origin.task` would pass.
- Replay of an authentic old trial with its whole old manifest stays undetected. The docs state this.
- Strict `same()` may refuse int-versus-float values. That is conservative.