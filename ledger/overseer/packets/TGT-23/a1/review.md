ACCEPT
family=claude model=claude-sonnet-5-5 sha=3cb1b93d185421d2eba6278ecdc825ca16227e2c

- **Criterion 1** (criteria.json:4): the pin is 40 hex and `tree_sha256` is 64 hex (builder.diff:7). That line carries all 8 evidence hashes, the owner pair, the terms files and the `manifests`/`advisory_matches` counts. I did not open the sources, so I could not check those values against them.
- **Criterion 2** (criteria.json:5): builder.diff:7 records the decision as DEFERRED, KEEP_INCUMBENT, `eligible` false, runtime NOT_RUN and terms REVIEW_REQUIRED. It also records the gate (restart injection, zero lost callbacks) and the rollback ("no activation, quarantine"). Nothing in it invokes a candidate. `tested_fallback` is false, so the rollback is declared but not exercised. `source_terms` says the SPDX id is still to verify while `api_terms` says MIT, which is a minor tension.
- **Criterion 3** (criteria.json:6): audit_challengers.py:200-204 compares the whole record by sorted JSON, so any changed field is refused. before-mutations.json:8-75 shows 8 refusals: id, pin, terms, admission, owner, evidence, disposition and rollback. Controls at lines 213-238 cover the unsafe target paths. Every refusal gives the same "23 target mismatch" text, so the reason doesn't say which field changed.

**Isolation:** I read only the files you listed. I did not read the `before-*.log` files or `decision()`. Before results come from the builder, and the after rerun is still to do.
