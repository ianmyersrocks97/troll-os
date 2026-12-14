ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=3446d497da1dc3cbca27dd72134bad72dca66221

**Criterion 1 (reconcile): met.** The diff adds only `receipts/targets/TGT-05.json` (+56).
- The pin `fb7e1b67…` and ref v0.1.8 match s9-longhorizon.json and scan.json.
- The 504 advisory matches and 11 manifests match scan.json.
- The MIT terms with `REVIEW_REQUIRED` fit the registry.
- The owners, `closure` and `admission` fields (lines 19–21, 35–36) are consistent with each other.
- **Zero root scan coverage is preserved.** Line 43 says the main pyproject attributed zero packages and root build/extras are unresolved. This matches the packages 0 / matches 0 entry in the manifest map, the hatchling build, and the root dependencies missing from the lock.
- "All 504 matches are evaluation dependencies" holds: 407+1+96=504, all from eval manifests. The seven frontend packages have zero matches.

**Criterion 2 (decision and gate): met.**
- `KEEP_INCUMBENT`, `BLOCKED`, the gate (line 44), the fallback (line 45) and `pilot_gate` (line 46) are all present.
- The DBOS control is the surviving-supervisor crash with two contexts, zero repeated steps and one receipt. It matches the `before.test` trial in observations.json.
- The candidate stays unrun. The receipt has `runtime` `NOT_RUN` (line 38), `eligible` false (line 39), `tested_fallback` false (line 47) and "No candidate fallback measurement" (line 43). Nothing is claimed as executed.
- Admission and scheduling stay separate.

**Criterion 3 (checker): met.**
- `before.json` shows test, contract and security exiting 0 with matching hashes, and all/strict also exit 0.
- before-identity.log shows the projection matches and 3 mismatched requests were refused.

**Security/isolation:** No egress or credentials are used, and the source is quarantined in place.

**Objections:** None blocking. I did not read the license files themselves, so the license evidence rests on the receipt and the 05 scan.