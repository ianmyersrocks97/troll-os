ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=194469b6f9dc8e85621ccee9317e9f72a63d459f

C1 (advisories, ranges, fixes, paths): MET, with narrowed scope.
- The `affected()` ranges (builder.diff:91-98) match windows-advisories.json:10,18,26. The fixes at :6-9, :14-17 and :22-25 give the combined minimums 6.0.8 and 7.1.1.
- I checked the boundary cases by hand: 6.0.5 gives 2, 6.0.6 gives 3, 6.0.7 gives 1, 7.0.3 gives 2, 7.0.4 gives 3, 7.1.0 gives 1, and 7.1.1 gives 0. All agree with builder.diff:237-239.
- before-contract.log:1 lists 17 affected files across 10 targets, plus 10 clean files, for 27 in total. My recount matches.
- The paths are direct lock edges only. `limits` states this (builder.diff:229-230); no root-to-leaf chains are given.

C2 (evidence, digests, applicability): MET.
- builder.diff:20-21 and :39-48 pin the index, receipts, scans and manifests by sha256, and reject links and reparse points.
- builder.diff:83-84 checks blob and size against the receipts. :86-87 requires nothing unaccounted and 773 snapshots. before-test.log:1 shows 24 receipts, 26 scans and 773 snapshots.
- builder.diff:221-223 requires no tracked lock files. The log shows `tracked_js_locks: []` and `patches: []`, so no patch and no retest was needed.

C3 (clean, vulnerable and malformed tests): PARTIAL.
- Clean and vulnerable fixtures exist only for npm (builder.diff:237-244). The pnpm, yarn and bun readers get only malformed fixtures (:245); they are otherwise checked against real snapshots.
- There are no fixtures for digest mismatch, link rejection, or a missing parent.

Limits:
- The equality check against the pinned packet (builder.diff:215) is a regression oracle. It does not independently prove the inventory.
- A nested Bun `pkg/cross-spawn` entry would be silently missed (:172-174).
- The three before-*.log runs all report 0.59s, and I did not recompute the log hashes in before.json.
- Targets 02, 12 and 21 use weaker blob checks (:71-74, :81).
- `is_reserved` is version-sensitive.

Security/isolation: sound.
- `python -IB` is used, and the code only parses (json, regex, text). It never executes acquired code or hooks.
- Path traversal, reserved names and ADS colons are rejected (:31-36). Failures exit nonzero.
- The only subprocess is `git ls-files` in the builder's own tree (:221).
