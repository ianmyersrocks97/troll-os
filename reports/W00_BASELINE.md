# W00 Live baseline (AUDIT, read-only)

Checker: [check_live_baseline.py](../tools/check_live_baseline.py) (`test`, `contract`, `security`; stdlib only, no Git, network or process probes). It re-derives every fact below from the coordinator's measurements and fails closed on any mismatch. Snapshot time 2026-12-14T04:12Z.

## Hashed inventory and evidence map
| Input | Links to |
|---|---|
| [observed.json](../ledger/overseer/packets/W00/a1/observed.json) | pinned hash; `host_sha256` = [host.json](../ledger/overseer/packets/W00/a1/host.json); protection hashes = [baseline.json](../ledger/overseer/baseline.json), [baseline-supplement.json](../ledger/overseer/baseline-supplement.json), [resume-I-03.json](../ledger/overseer/resume-I-03.json) |
| `inventory_receipt` | S0-01 receipt hash listed in [sources.json](../ledger/overseer/sources.json) |
| `continuation_head` | equals `base` in [owner-release-20261213.json](../ledger/overseer/owner-release-20261213.json) |
| [frozen.json](../ledger/overseer/packets/W00/a1/frozen.json) | `source` = observed `historical_snapshot_sha256` |

Protection check: matched, validator exit 0, no manifest drift, no changed paths, 29 protected paths, coverage 160 repositories (= baseline entries). Drive-root repo HEAD stays unborn.

## Checkouts (measured)
| Branch | HEAD | State | vs baseline |
|---|---|---|---|
| hx/next03-20261213 (integration) | 16d92fdec628 | dirty | newer than baseline; equals owner release base |
| build/prototype | db59862b82d0 | dirty | unchanged |
| plan/owner-20261212 | bf4461ab92db | dirty | unchanged |
| ship-haunt-v7 (owner site repo) | 37e507d47c71 | clean | unchanged |
| armie-unlock-chain (Pages checkout) | 70f787b311fb | clean | unchanged |

Branch, HEAD and state are as observed at snapshot time (the checker compares this table to the measurements); the task branch hive/W00-a2 is separate from these rows.

Totals: 143 detected entries, 124 usable, 36 dirty (803 status lines). The owner site repository is distinct from the Pages checkout.

## Frozen runs
72 frozen hashes matched (63 in 3 directories + 9 named files). T4 present at 3261f5901bb0. b3 and b4 output folders absent at their two stated task paths only; no claim about unobserved historical activity. Historical completion is not current proof.

## Runtime and hardware
GPU RTX 5070 Ti: 16303 MiB total, 615 MiB free. RAM 64 GiB total, 31.6 GiB available. Listeners 1234, 4000, 4318, 8080, all loopback. Seven process names counted. Process and port presence are recorded only: no service health claim.

## Site route and feed base
Four route hashes (index, CNAME, sitemap, hive index) for host mominc.online from tracked source. No root RSS/Atom feed found in tracked source: a limited observation, no network or production check.

## Gaps (outstanding, not measured)
- VANTA location: UNRESOLVED.
- Sustained storage read speed: not measured (null with reason).
- Service health, live routes and live feeds: not checked.
- No production change was made or claimed.
