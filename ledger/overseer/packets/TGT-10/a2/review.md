ACCEPT
family=claude model=claude-sonnet-5-5 built=ef465c84bdfe95df312144cac769172e1d328103

**Objection:** It doesn't hold. `audit_challengers.py:203-204` compares whole sorted-JSON dicts, so any field change prints `10 target mismatch`. The text is shared, but the cause isn't. In the seven non-identity cases `before-mutations.json` shows `id_preserved:true` (identity is `false`), so the mismatch can only come from the one changed field.

**Criterion 1:** `builder.diff:8-79` pins the source, tree hash, owner, terms, 8 evidence hashes and lane. `before.json:11-48` shows test, contract and security all exit 0 at ef465c8. For test and contract that means `verify` (`:252`) matched the file to the computed row. For security, `controls` (`:213-238`) also ran.

**Criterion 2:** `builder.diff:63-70` records DEFERRED, KEEP_INCUMBENT, `eligible:false`, `runtime:NOT_RUN`, gate and fallback. `tested_fallback:false` is honest, and nothing is invoked.

**Criterion 3:** The eight mutations (`before-mutations.json:9-67`) cover identity, pin, terms, admission, owner, evidence, decision and rollback. `controls` (`:216-231`) additionally rejects changed pin, owner, rollback and disposition, and it also rejects malformed rows, bad paths and None fields.

**Isolation:** One field is changed per case. I couldn't read `parse` (before line 199), so I haven't confirmed it adds no other rejection. I also didn't re-run anything, so the mutation results are the packet's own report.

Merge locally after this. Then run the after checks.
