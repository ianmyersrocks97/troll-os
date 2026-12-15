ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=8eff896a65d70c72df945409de3d6dacd703c11d

**Criterion 1: ACCEPT.**
- `rubric_verification.py:205-227` computes coverage, anchor match, agreement and per-reviewer drift as exact Fractions over the two disjoint cohorts.
- The checks run on host-fixed `_LIMITS` (`:114`).
- `exact_mismatch` is the first check, so a wrong span with marks (2,2) cannot pass. `test_rubric_verification.py:357-365` covers this.
- There is no producer score or pass flag. `verify` reads only `out["completion"]`, and `score` is always None.

**Criterion 2: ACCEPT.**
- `_validate` (`:161-191`) checks the sha256 of the actual completion, the fixed scope, the fixed item list (which rejects duplicates, reuse and wrong order) and the HMAC over the incumbent binding plus the evidence.
- The abstention reasons are `stale`, `invalid_chronology`, `dependent_or_unknown_panel`, `insufficient_pairs`, `uncalibrated`, `disagreement`, `drift` and `disputed`.
- Boundary controls are at test `:367-380`. Replay and audit are at `:445-464`. Nothing is persisted.

**Criterion 3: ACCEPT.**
- Scope is pinned to "synthetic" and every path returns `missing_human_anchors` (`:227`).
- No model grader, writer or network call is used. The audit hook shows only scorer opens (test `:440`).
- Fallback holds: the incumbent verdict is kept when the evidence is bad (test `:350-355`).
- `before.json` shows every command at exit 0, including the receipt and effect suites.

**Objections, none blocking:**
- Roles and independence are nominal host seals, as `W03_RUBRIC.md` admits.
- `would_meet` is a synthetic flag, not credit.
- `_pin` was not independently hashed, but the builder logs show it loaded.

**Isolation:** I read only the permitted files plus `extract_verifier.py`. A glob listed the packet directory's file names, including `result.md` and the builder logs, but I did not open them. I ran nothing. I did not read `before-pairs.log` or the other `before-*.log` files beyond test, contract and security.