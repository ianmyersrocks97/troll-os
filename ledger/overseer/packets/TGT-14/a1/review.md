ACCEPT
family=claude model=claude-sonnet-5-5 sha=0302069874b1bc65e2a9f2281c9cb02572971386
- Criterion 1: owner, pin, tree_sha256 and 8 evidence hashes are all recorded. `eligible:false`, `terms_status:REVIEW_REQUIRED` and "No new runtime admission" agree with each other. Decision is `DEFERRED` / `KEEP_INCUMBENT`.
- Criterion 2: `receipts/targets/TGT-14.json:44-48` gives the reason, baseline gap, gate, fallback ("no activation") and pilot_gate. `runtime:NOT_RUN` and `tested_fallback:false` mean no candidate was invoked.
- Criterion 3: `before-mutations.json` refuses all 8 single-field changes (id, pin, terms, eligible, owner, evidence, disposition, fallback). `audit_challengers.py:203` compares the whole row, so unlisted fields such as gate are also refused. `controls()` (:223-225) nulls every field.
- Not checked: the hashes behind the evidence, the manifest/advisory counts (40, 18) and `api_terms` "MIT" (restrictions say no other reads). The three before logs share one sha256, which fits one identical printed row.
- Isolation: I read only the five allowed files and wrote or ran nothing.
