ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=8042c21dee3da1585880011c56230d0b153b7643

**C1, reconciliation: pass.** The diff adds only `receipts/targets/TGT-17.json` (+53).
- `TGT-17.json:2-18` matches `receipts/17.json:23,28,32`: pin 720355c9, ref v1.54.0, tree hash, 12 pinned evidence hashes.
- Terms are MIT for the open edition with `REVIEW_REQUIRED` and four term files (`:24-32`). Owners are run_order and eligible_discovered (`:19-22`).
- 4 manifests and 4 advisory matches agree with `scan.json` (537 packages, 4 matches). The scope log attributes them to `package-lock.json`.
- cross-spawn 7.0.6 at `package-lock.json` line 9130 agrees with `before-windows-locks.log`.
- Unmet runtime checks are recorded at `:35-39`.
- Nit: the row doesn't name the lifecycle hooks (postinstall, prepare), Electron, the fixture manifest or the 4 container indicators. Those are only in the receipt.

**C2, decision: pass.**
- The gate (`:44`), `pilot_gate` (`:46`) and fallback (`:45`) are static: incumbent kept, no activation.
- Admission is separate from scheduling: `admission` says no admission, `eligible:false`, `runtime:NOT_RUN`, `tested_fallback:false`. There are no execution claims.
- Sandbox ownership is listed as unverified, not asserted.

**C3, rejection: pass.** `before.json` shows exit 0 for the test, contract and security runs, and the identity run refused 3 mismatched requests. Security covers pin, owner, terms, scan, evidence, eligible and runtime substitutions.

No objections. I read only the permitted files, executed nothing, and the check logs came from the packet.