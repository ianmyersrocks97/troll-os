ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=fd0a8082676225888b41345d5dfbdab96f44e6b3

**C1 – pass.** `main` in `tools/audit_challengers.py` accepts `all` or a single ID. `check_all` and `check_scans` cover scan paths, hashes, scope, and manifest and input provenance. Totals reconcile to 26 scans, 773 inputs, 22,329 packages and 3,624 matches. before-raw-output.log re-verifies the 52 scan outputs. Each row has `eligible=False` and `runtime=NOT_RUN`. `state_at_inventory` keeps historical disposition separate from current eligibility. No approval, activation or gate removal. HARNESS_ADMISSION.md:1-18 says this.

**C2 – pass.** The ten new GATE entries are measurable, and each is bound to its source record by exact commit, receipt hash and ref. Ruflo 3.87.0 vs 3.88.0 is handled in `baseline("02")` and the doc's HI-03 section. The LongHorizon blind spot is checked in `baseline("05")`, together with the DBOS control. Terms discrepancies are in the doc. Gas Town (24) stays archive-only. before-individual.log confirms the 14 earlier decisions and their stdout digests are preserved, and the legacy 12-row HI-09 aggregate still runs.

**C3 – pass.** `controls` and `check_all` reject changed pin, owner, rollback, license lead, scan count, disposition, scan list/scope/hash/path, fixture `invoked`, evidence substitution, target-path substitution, and duplicate or missing IDs. `read()` refuses links, enforces a size limit and re-checks the file. `reject` catches only ValueError. Any other exception exits non-zero, so it still fails closed. The code opens no network connection and installs nothing.

**Limits (not objections).**
- The ten new proposals have no filed targets and need independent acceptance.
- No candidate ran, and no fallback was measured.
- Terms and advisories remain REVIEW_REQUIRED.
- I did not run the checks myself. I relied on the logs.