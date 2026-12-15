# W32 | Genie research desk

**EXTEND** W28. The approved profile contains two local reports. This Windows viewer uses the same HIVE status and verified open paths as the desk. Only the controller can start or change work.

## Open the reports

From `D:/hive-work/hx-resume-20261213/integration`, use the pinned interpreter. Choose one viewer at a time.

```powershell
$py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $py -IB scaffold/workspace/genie_dashboard.py desk
& $py -IB scaffold/workspace/genie_dashboard.py web
```

- For the keyboard desk, press Enter after each key. **1** and **2** select the brief and comparison. **P** shows progress, **S** sources, **A** commands and **O** the verified preview. **N** and **B** page through text. **R** refreshes. **Q** exits. Each key checks access again. Earlier terminal scrollback may remain.
- For the browser, open the printed `http://127.0.0.1:<port>/` on this computer. Choose **Connect to this computer**. Match the six-digit reference in both windows, then enter `yes` in the terminal within 60 seconds. Enter `no` for any unexpected request. Use Tab, Enter and the section links at desktop or phone width. Expand a source or citation for the query or byte range and file hash. **Resources and connectivity** shows viewer CPU time, disk and memory availability. Accepted reports also show receipt tools, the generation-time app hash and model calls. Token counts are unknown.
- **Disconnect** clears the browser view. **Q** and Enter in the terminal close the listener. No service starts at login. Closing or reloading a tab discards its session. A new approved pairing replaces the old one. The browser bearer lasts at most 30 minutes. It stays in memory and goes only to the exact local origin.
- For the separate W28 fixture viewer, insert `fixtures` before `desk` or `web`. This profile has no D1 work.

## Controller and fallback

A missing profile needs an initial controller launch. The viewer never creates a W28 profile. A broken layout or unavailable browser leaves the keyboard controller and CLI usable.

```powershell
& $py -IB scaffold/workspace/genie.py local desk
& $py -IB scaffold/workspace/genie.py local status
& $py -IB scaffold/workspace/genie.py local open wo-859083e238638f6e
& $py -IB scaffold/workspace/genie.py local open wo-a0f861060bc31a25
```

The IDs above come from the coordinator's approved profile. Find each job's `report.md`, `report.html`, `evidence.json` and `receipt.json` under `runtime/w28-genie/local/<job>/saved/`. Edit a copy. To open the original fixture jobs, omit `local` and use their own IDs from `status`.

For a fresh profile use **1**, **M**, **2**, **M**, **D** on the controller desk, or `local submit brief`, `local submit compare` and `local drain`. Drain and restart process all runnable jobs. **H** holds and **U** resumes. **C** cancels unfinished work and **W** withdraws access. Type `cancel` or `withdraw` to confirm. Direct CLI commands with an explicit job ID remain effective immediately. These terminal actions remove matching managed bytes and preserve edited originals, receipts and audit history. They cannot restore consent. Never clear someone else's STOP.

## Scope and implementation

D1 covers only the four W28 byte-pinned inputs for these two recipes. The brief uses `docs/RECEIPT_RECONCILIATION.md` and `docs/REPAIR_LEASE_RELEASE.md`. The comparison uses `reports/W08_DATA.md` and `reports/W08_PDF.md`. The owner scope, capability permissions and source pins enter the intent. Markdown and HTML identify D1 and the job. The same extractive BM25 operator, two S05 references, export verifier, file pack and DBOS workflow serve both profiles. Fault switches remain confined to W28 temporary fixture trials. D1 tests use separate disposable `check-` profiles without fault authority.

W28's LF-normalized application digest was `0fb01a66512d6f537d6a77effbb25640284ccdb46dd472aab23532ad93695267`. Its document module digest was `a61417c42b744015645c53093a87f24a1c8e2170b22eb3108031f0de4c51f124`. The first approved D1 runs used app `1ce843dfc66f5856d47f2de7c7a74824d633938f24215d0c3496e15476219a5e`. The control fix brought the app to `92395e9b8a3b2cd2a0cabe3d20c193b0c615696c72391e1e50b60e5f4223c791`. Prior deliveries reopen only in their original profile against the exact prior spec and rechecked inputs, artifacts, authority and receipts. D1 duplicate lookup verifies before returning the existing job. Explicit withdrawal remains available. No cross-version claims, automatic migrations or changes to accepted evidence occur.

Staging now reuses an identity derived from the job, with an exact manifest and create-only publication. If a worker advances while HIVE applies a stop, the controller retries only the delivery checkpoint up to six times. It checks the same job, spec, inputs, database identity and revision. A still-contended stop reports that the operator must retry the control.

The separate `runtime/w32-genie/<profile>/research.a2ui.json` stores a v1.0 `createSurface` and `updateComponents` stream. The offline client accepts one `Research` root and any permutation of four unique leaves with fixed zero-argument events. The final child gets the wide desktop reader. The first is the keyboard default. No free text, remote catalog, functions, path bindings, URLs, arbitrary fields or extra graph edges are valid. Invalid files fail closed and remain untouched. The schema reference is the W28 packet at A2UI commit `3ffa7d47d6b3877e06dc3c2a1047664e962a21e1`. This is a closed client subset.

The foreground web viewer serves an empty shell and requires same-origin POST, exact Host, Origin and Fetch Metadata checks for data, plus terminal-approved authorization. Only report reads and session operations exist. CSP restricts scripts and styles to the embedded hashes. Preview text uses DOM text nodes. The active page checks again six seconds after each response and clears on unavailable reads, revoked access, timeout, disconnect or tab hiding. A refresh starts by removing the previous preview. Revocation is observed at the next check. Browser scheduling and the 12-second fetch timeout can delay this. The terminal revalidates on input. Neither surface can erase copies already seen. No LAN access, phone pairing, OS controls, remote models, external fonts, settings, telemetry or paid service are provided. A trusted Windows account and private runtime are assumed.

## Checks

```powershell
foreach ($group in 'test','contract','security','fallback','no_duplicate_effects','no_duplicate_receipts') {
    & $py -IB -u scaffold/workspace/test_genie_dashboard.py $group
    if ($LASTEXITCODE) { throw $group }
}
```

The test groups create distinct temporary profiles. They drive keys at 80×24 and 62×20, check 22 malformed payloads, measure a minimum tested text contrast of 5.86:1, exercise the real loopback handshake and denied requests, withdraw access, refuse drift, reopen after restart, recover the direct controller from an invalid layout, and compare receipt identity, accepted events, attempts and DBOS file size. The browser uses visible focus and no motion.

Local evidence is in `ledger/overseer/packets/W32-UI/a1/`. `controls.log` captured the live cancellation race. `control-race-1.log` exposed an additional stale-owner fence. Both paths are covered by the repeatable checks. `live-cancel.json` and `live-withdraw.json` record successful terminal outcomes after DBOS launch without publication. `local-interruption.json` and `local-fixed-verified.json` record a full controller interruption, a brief accepted on attempt two and a comparison accepted on attempt one. The coordinator separately checked both original fixture reopens and the persisted stream against publisher schemas. Responsive browser checks are desktop and phone-width tests on this PC. Physical phone access, a general A2UI renderer, power-loss behavior, independent Inspect grading and release approval remain outside these builder checks.

All six builder groups passed on the final dashboard. The `builder-*-2.log` files record contract in under a second, fallback in 28.09 s, security in 29.17 s, no_duplicate_effects in 32.78 s, no_duplicate_receipts in 51.22 s and test in 81.33 s. The last five ran concurrently. The comparison retained one result, one delivery and the same receipt file identity. The original `test_genie.py` checks remain separate.
