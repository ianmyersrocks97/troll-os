ACCEPT
family=claude model=claude-sonnet-5-5 sha=5854396470b11883c53c8833db5b409bb759d3f9
- C1 (criteria.json:4, builder.diff:7): the pin, the 64-hex tree hash, the owner pair, the licence (Apache-2.0, REVIEW_REQUIRED) and the 8 evidence hashes are all present. before.json:11-47 shows test, contract and security each exit 0.
- C2 (criteria.json:5, builder.diff:7): the row is statically DEFERRED / KEEP_INCUMBENT, with eligible=false, runtime NOT_RUN and no admission. The gate, fallback and pilot_gate are consistent with that, and nothing invokes the candidate.
- C3 (audit_challengers.py:203-204, 216-225, before-mutations.json:8-67): all 8 field changes are refused as "18 target mismatch". That covers identity, source pin, terms, admission, owner, evidence, decision and rollback. The check is a whole-row comparison, and controls also null every field.
- Note: the evidence refusal records a single hash as old/new, although the field is a dict. This is a reporting oddity only, and `evidence={}` is separately refused at line 225.
- Not verified: `parse()` duplicate-key handling, `decision()` and `register()` sit outside the allowed lines.

Isolation: I read only the five permitted files. I made no writes, shell calls or network calls, and I didn't delegate.
