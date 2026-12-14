ACCEPT
family=claude model=claude-sonnet-5-5 built SHA=5ff1de9fe1a991858e7a5567cb10b3213112131d (the revision recorded in before.json for all three runs; I did not check it against git)

Line numbers are for the new tools/audit_challengers.py (builder.diff line minus 6).

**1. Source/recipe only: met.**
- The script imports only hashlib, json, pathlib, stat and sys. It makes no subprocess or network calls and writes nothing except stdout.
- criteria.json has runtime=false. `eligible` is hardcoded False (:197).
- The `pilot_gate` text requires a measured gap, reviewed terms and pins, and denied egress (:193-196).

**2. Reconciliation: met.**
- `register()` pins the register, index, owners, admission and prior ownership-map hashes (:99-103). It requires 24 rows with ids matching across all of them and HI-09 lane rows equal to GATE minus 04 and 06 (:113-115).
- Per row it checks owner, lane, disposition, `No new runtime admission`, runtime NOT_RUN and `tested_fallback` False (:119-125).
- `decision()` ties pin, ref, bytes, terms, advisory matches and rollback across receipt, report, recipe and prior-map row (:158-172).
- Archive handling:
  - Only 24 may be ARCHIVE (:123, :178).
  - The disposition map is {04: BLOCKED, 24: ARCHIVE, else DEFERRED} (:182).
  - 24's gate is `Archive only. Zero install, launch or pilot eligibility.` (:61).
- before-test.log lists exactly the 12 rows 10–16, 18–20, 23 and 24. 24 is ARCHIVE and every row has eligible=false and a conditional gate.

**3. Validation and negative cases: met, with limits.**
- `controls()` (:213-238) rejects mutants of pin, owner, rollback and disposition. It also rejects null fields, eligible=0 and True, an extra `launch` key, an empty evidence, malformed JSON and a duplicate key. Unsafe target paths are rejected too (:232-238).
- `read()` refuses links, reparse points, non-regular files, hardlinks and files over 1 MB (:81-88).
- All three runs exit 0.

**Limits:**
- Security stdout is byte-identical to test (sha 0b07…0c64), so the negative controls are evidenced only by exit 0.
- `controls()` never mutates the register-level checks (:113-125) or the pinned hashes. No negative case covers coverage, admission, runtime_check, `tested_fallback` or digest changes. This is a coverage gap, not a defect.
- I did not open before-contract.log, so the contract output is unsampled.
- I didn't read challengers.json or the other pinned inputs, so those checks are unconfirmed beyond the exit codes.

**Isolation:** Read tool only, on the named files. No shell, Git, network or writes.
