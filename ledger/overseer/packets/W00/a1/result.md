# W00 a1 result

Status: BUILT
Branch: hive/W00-a1, commit f7cdb0214cd9efbfbfc8df5338b299e0a4e4eed5 (parent 0d51794b5044f3c7e45a6f752fd39c86c9843cdc)
Changed files: tools/check_live_baseline.py, reports/W00_BASELINE.md

## Commands
| Command | Exit | Log |
|---|---|---|
| python -IB tools/check_live_baseline.py test | 0 | builder-test.log |
| python -IB tools/check_live_baseline.py contract | 0 | builder-contract.log |
| python -IB tools/check_live_baseline.py security | 0 | builder-security.log |
| git -c core.whitespace=cr-at-eol diff --cached --check | 0 | - |

## Criteria
1. Hashed inventory, checkouts, evidence refs, protected roots: `test` checks the 3 pinned packet hashes, the host/baseline/supplement/resume hash links, the S0-01 receipt in sources.json, continuation head = owner release base = integration HEAD, 5 repo heads and branches against baseline, dirty flags against status bytes and hashes, 29 protected paths, coverage 160, drive-root HEAD unborn.
2. Runtime, hardware, frozen runs, site: 72 frozen hashes, T4 3261f590 present, b3/b4 absent only at their stated paths, GPU 615 MiB free, loopback-only listeners (no health claim), site repo distinct from the Pages checkout, 4 route hashes, limited "no root feed" observation. Gaps in the report: VANTA UNRESOLVED, storage read speed not measured, service and live route health not checked, no production change.
3. Fail-closed: 12 synthetic negative controls on in-memory copies are rejected (tampered hash, baseline drift, 71 frozen files, missing T4, b3 present, VANTA resolved, head drift, dirty-flag lie, GPU drift, public listener, site = Pages, missing receipt). `contract` checks that the report states the facts and that all 9 relative links resolve. `security` rejects raw absolute paths, secret patterns, process/network imports, and path traversal (2 negatives). No source evidence was modified.

Failure class: none.
Tokens: unknown (no counter available to the builder). Wall time: about 15 min. Peak RAM/VRAM: unknown, not measured.
