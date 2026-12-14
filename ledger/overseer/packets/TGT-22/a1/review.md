ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=cbb3f0f92bad5d56f6a79f72b1dec7b30cb42906

Method: I read the allowed files only. I ran nothing, so the checker results below come from the before-*.log files.

**C1, reconcile.** The target's ref, pin `5706d0c…`, tree hash, 69 term files, MIT/MIT with `REVIEW_REQUIRED`, 104 manifests and 0 matches agree with receipts/22.json (`:23-32`, `:657-1182`) and scan.json (`:557-558`). The checker's `decision()` and `check_scans()` (audit_challengers.py:283-327, 194-227) enforce this, and all three before-*.log runs exit 0 with the same stdout digest. The owners, the closure/admission "no new runtime pin" and the unmet runtime checks agree with HARNESS_ADMISSION.md:162-166.
- Objection: `cross_spawn_affected:false` and `advisory_matches:0` carry no scan-limit text. scan.json:5 says the scan covers a manifest subset only, and before-scope.log shows 100 unattributed packages and only 4 attributed inputs. Zero is not evidence of safety.
- Objection: the row omits the static indicators (29 plugins, 4 telemetry, 2 containers; receipt:1185-1189) and the Cargo/npm build closure. HARNESS_ADMISSION.md:163 names that closure as unresolved.

**C2, decision.** `DEFERRED` with `KEEP_INCUMBENT`, `eligible:false` and `runtime:NOT_RUN`. The gate (TGT-22.json:109) is a measurable comparison: more W25 cases pass capcontract with zero invalid grants, execution or publication. The fallback is no activation, with the incumbent unchanged. `tested_fallback:false`. Admission and scheduling stay separate, and there is no execution claim.

**C3, rejection.** `controls()` (audit_challengers.py:373-396) rejects altered pin, owner, terms, evidence, eligibility and path. The identity log shows 3 mismatched requests refused and the filed row matching the projection.