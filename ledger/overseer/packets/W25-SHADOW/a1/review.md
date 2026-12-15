ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=0d165893099d3abb43da0fd913d4fb0e37e48076

**C1 pass.**
- D1's first-value answer is a valid quote at 6–8 (test:108-110).
- Selection is the unique top score, otherwise `first` (shadow:211). It is frozen before evaluation (test:89), with IDs and texts disjoint (shadow:148-155).
- Order is counterbalanced. The log matches the report: exact 4→10, 6 wins, 0 regressions. The independent-docs log gives 2/2/6.

**C2 pass.**
- The diff adds three files only. The host is hash-pinned and executed unchanged (shadow:46).
- HMAC covers identities, costs and raw completions (shadow:253-257, 283-301). E08's right content at the wrong offset scores wrong. The rollback control (test:150) reproduces the original error.
- `can_promote` is false (shadow:233), and the W11 capability file is checked (shadow:134).

**C3 pass.**
- STOP and cancel are honored (shadow:107-115). Cancellation after a real second handshake kills the child (test:238). Tests assert reaping, descriptors and scratch removal.
- Replay never calls `_produce`.

**Objections:**
- Replay trusts the sealed choice and never recomputes the pure `_choose` (shadow:298).
- Tamper tests never re-seal, so they exercise only the HMAC, not the inner checks (test:126).
- Timeout is simulated.
- Cases are builder-authored, so correction wins by construction.

**Unviewed:** `extractcheck.py`, W03 tests, builder logs, unlisted before logs.

**Isolation:** Read-only; I read only the listed files.