ACCEPT
family=claude model=claude-sonnet-5-5 sha=79ffedb4a1f645fb5a63f63f92c29d312d194ea4

- criteria.json:4: builder.diff:7 carries the pin, tree_sha256, owner pair, terms_status REVIEW_REQUIRED, eligible false, and 8 evidence hashes. Nit: no explicit build-order field.
- criteria.json:5: DEFERRED with KEEP_INCUMBENT, runtime NOT_RUN, a measured-gap gate, a no-activation fallback, and tested_fallback false. No candidate invocation.
- criteria.json:6: before-mutations.json:9-67 refuses all 8 mutations (id, pin, terms, eligible, owner, evidence, disposition, fallback) with "13 target mismatch". audit_challengers.py:203 compares canonical sorted JSON to the decision() row, so any single-field change fails. The evidence mutation changes only one hash.
- before.json: test, contract and security all exit 0 with identical output hash.

Isolation: read only the five named files. No writes, shell, network or delegation.
