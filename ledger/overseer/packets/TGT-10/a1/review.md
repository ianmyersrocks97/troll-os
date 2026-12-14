REJECT
family=claude model=claude-sonnet-5-5 sha=f3b7bc0717dcbc25ce048f7610380c1f9bedf9a4

- **C1 (pin, receipt, owner, terms, order):** Pass on the packet's face. `TGT-10.json:12-13` has the pin and ref, `:16-19` the owners, `:21-23` MIT with REVIEW_REQUIRED, and `:56-58` the 252 manifests, 76 advisories and cross-spawn flag. I did not check the evidence hashes at `:71-80` against their files, which were outside my read list.
- **C2:** Pass. `:61-70` has NOT_RUN, DEFERRED, KEEP_INCUMBENT, gate, fallback and tested_fallback=false. The fallback "Quarantine… in place" is asserted, not proven.
- **C3:** Fail. In `before-mutations.json:9-16`, all eight controls (identity, source, terms, admission, owner, evidence, decision, rollback) were refused with the same text, "10 target mismatch". They were stopped by a shared target-id check and never reached their own field checks. That does not show that unsupported admission or altered evidence is rejected.
- **Scope:** Pass. One file, +75, no other changes.
- **Gate:** `before.json` has test, contract and security all at exit 0 with the same log hash. All three ran at f3b7, the reviewed revision itself, so they are not a true before/after.

Isolation: I read only the five listed files.
