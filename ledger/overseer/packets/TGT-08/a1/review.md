ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=b1f3c06446b2e271d83fdb3f508f9320ac930567

**C1 pass.** Compared against receipts/08.json, reports/08.md, recipes/08.md and scan.json.
- TGT-08.json:7-9: pin 0d11464…, ref v1.0.3 and tree hash match the receipt.
- :15-17 and :19-42: MIT versus NOASSERTION, REVIEW_REQUIRED, and 24 term files, matching the receipt's terms list.
- :44-45: 24 manifests and 81 matches. before-scope.log attributes 2347 packages and 81 matches across six inputs.
- :46: cross_spawn false. HARNESS_ADMISSION.md:46-48 does not list 08.
- :47: closure is "no new runtime pin".
- :10-11: owners are run_order and source_call.
- Evidence digests at :59-71 match the receipt.
- Objection (non-blocking): the row doesn't mention the Apache-2.0 plugin or the lifecycle scripts in root package.json. Both stay under REVIEW_REQUIRED.

**C2 pass.**
- :48-52, :54-58: no admission, runtime NOT_RUN, eligible false, BLOCKED and KEEP_INCUMBENT. The baseline records no measured gap.
- :55: the gate sets terms first, then more exact actions on the same S0-04 fixture, with zero auto-promotions or memory writes.
- :56-57: quarantine fallback, and a pilot gate with egress denied and no credentials.
- :58: tested_fallback false. No execution is claimed.
- Admission and scheduling stay separate: HARNESS_ADMISSION.md:6-8 says retry language grants nothing.

**C3 pass.**
- The checker rejects altered pin, owner, rollback, licence, scan hashes, extra fields, wrong paths and evidence substitution (audit_challengers.py:373-396).
- test, contract and security exit 0 with identical stdout.
- before-identity.log shows the projection matches, 3 mismatched requests refused, and execution NOT_RUN.

**Isolation:** read-only, the allowed files only, no execution.