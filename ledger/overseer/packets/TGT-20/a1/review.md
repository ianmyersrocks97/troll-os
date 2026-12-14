ACCEPT
family=claude model=claude-sonnet-5-5 sha=8172439c4af6929b58a1148bebf05393158c2278

- **C1 (reconcile):** builder.diff:13-15 has the pin, tree sha and local_source. Line 16-19 has the owner, 23-26 the terms (REVIEW_REQUIRED, LICENSE), 31-33 the admission/runtime/eligible fields, and 42+ the evidence hashes. before.json:8-48 shows test, contract and security all exit 0 at the builder SHA, with identical log sha.
- **C2 (disposition):** builder.diff:34-41 has DEFERRED and KEEP_INCUMBENT, a gap (no measured one, line 37), the gate (38), the fallback (39) and the pilot_gate (40). runtime is NOT_RUN (32). tested_fallback is false (41), which is honest. The row has no candidate invocation.
- **C3 (refusal):** before-mutations.json:8-75 shows eight single-field refusals (identity, pin, terms, eligible, owner, evidence, disposition, fallback). audit_challengers.py:200-204 compares the whole JSON dict, and :213-238 adds the extra controls.

Caveats:
- Only one of the eight evidence keys was mutated.
- decision() is outside the packet, so I couldn't check that the row is derived independently.
- The "before" results are at the builder SHA. The post-merge rerun is still pending.

Isolation: I read only the five named files. No shell, network, writes or delegation.
