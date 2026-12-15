# HexGenieOS | Local session 10 | 15 December 2026

[JSON results](W28-session10.json) · [Evidence and test limits](../ledger/overseer/packets/W28/a1/evidence-map.md) · [Resume instructions](../ledger/overseer/HANDOFF.md) · [Checkpoint hashes](../ledger/overseer/packets/W28/a1/receipt-chain.json)

## 1. Local structure | Working on this PC, full acceptance partial

The accepted local builds are [W28](../ledger/overseer/packets/W28/a1/integration.json) at `19db9df` and [W32-UI](../ledger/overseer/packets/W32-UI/a1/integration.json) at `045c1d4` on `hx/next03-20261213`. Each has a different-family review and six passing groups before and after integration. The [W28 review](../ledger/overseer/packets/W28/a1/review-full.md) covered fixtures. The [second review](../ledger/overseer/packets/W32-UI/a1/review-full.md) covers the approved reports, controls and dashboard. Both changes started from the W27 continuation at `9464adc` through the same local branch.

| Saved job | Sources | Files |
| --- | --- | --- |
| Recovery and cancellation · `wo-859083e238638f6e` | Receipt reconciliation and lease release in docs/ | [Markdown](../runtime/w28-genie/local/wo-859083e238638f6e/saved/report.md) · [HTML](../runtime/w28-genie/local/wo-859083e238638f6e/saved/report.html) |
| CSV and PDF output contracts · `wo-a0f861060bc31a25` | W08 data and PDF reports in reports/ | [Markdown](../runtime/w28-genie/local/wo-a0f861060bc31a25/saved/report.md) · [HTML](../runtime/w28-genie/local/wo-a0f861060bc31a25/saved/report.html) |

**Edit a copy of the Markdown.** Changing an original makes verification fail. Each job has its own evidence and receipt next to the export. Documents and job state are local to this checkout. [Ian’s D1 approval](../ledger/overseer/packets/W32-UI/a1/D1.md) applies to these local reports. I chose Markdown and standalone printable HTML. The same CPU retrieval, rendering and verification paths extract exact passages from four pinned files. No model calls or open-ended synthesis. The earlier fixture profile stays separate.

[Launch the desk or viewer](../reports/W32_DASHBOARD.md) from `D:/hive-work/hx-resume-20261213/integration`. Use one foreground command at a time.

```powershell
$py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $py -IB scaffold/workspace/genie.py local desk
& $py -IB scaffold/workspace/genie.py local restart
& $py -IB scaffold/workspace/genie_dashboard.py web
```

I interrupted the controller and its worker after launch. The brief resumed once under the same ID and finished on attempt two. The comparison finished on attempt one. Resubmitting and restarting preserved both receipts. A separate live cancellation test exposed a stale status. The revised controller reconciled it. Live cancel, withdrawal and profile STOP prevented publication on disposable jobs. The [observations](../ledger/overseer/packets/W32-UI/a1/witness.md) preserve the failure and the later passes. Already accepted bundles retain their generation-time application digest.

The closed A2UI catalog and layout were validated separately. I checked two terminal sizes and a loopback viewer at desktop, 375 and 320 pixel widths. Keyboard focus, citation expansion, offline clearing, denied access and fallback passed. The [W15 desk](../ledger/overseer/packets/W32-UI/a1/rollback.json) still opens. Disposable output and in-place application restoration worked while retaining the database file identity. Restoration into a replacement database was refused. A clean cold user or VM install, uninstall, power loss, physical phone, screen reader and portable migration remain unverified.

[Timed reopens](../ledger/overseer/packets/W32-UI/a1/approved-timing.json) used fresh processes under mixed host load. Caches were already in use. All 12 returned the same accepted file identities and citations.

| Job | First open | Five warm opens, median | Warm range |
| --- | ---: | ---: | ---: |
| Brief | 4.21 s | 4.45 s | 4.12–5.43 s |
| Comparison | 4.51 s | 4.88 s | 4.79–4.99 s |

## 2. Acquisitions | No new runtime admitted

The [11 decisions](../ledger/overseer/packets/W28/a1/intake-report.md) and [artifact ledger](../ledger/overseer/packets/W28/a1/intake.json) cover five watch items and six screenshot items. The selected parts of SPECTER3, LangChain, Kanana, llama.cpp, LongCat DMDR, LayerGen, PicoClaw and Openjutsu were downloaded. DeerFlow was reverified locally. Origin Pilot and DeepSeek stayed at metadata only. [Readback](../ledger/overseer/packets/W28/a1/intake-recheck.json) separates transfer bytes from local lock files and duplicate references. No new install, trial, live model activation, redistribution or paid API use. The workflow comparison has no matched data or savings claim.

## 3. Queue | Original 105 of 129 unchanged

Twelve technical and twelve resource or owner items remain. [Each minimum next step](../ledger/overseer/packets/W28/a1/remaining.md) is grouped by engineering, hardware, data or decision. [Earlier target decisions](../ledger/overseer/packets/W28/a1/queue-crosswalk.json) still cover a separate 24 targets. W28 and W32-UI add two local completions, giving 107 of 131 in the extended ledger. No ready or running work remains.

The same 141 prior W01–W27 commands passed on the [first merge](../ledger/overseer/packets/W28/a1/g3-post.json) and [second merge](../ledger/overseer/packets/W28/a1/g3-post32.json). The initial baseline needed isolated repeats for four failures. A W06 stale reading on the first merge passed on isolated replay. All 141 passed on the first run of the final merge. Three [W28 controller groups](../ledger/overseer/packets/W32-UI/a1/after-legacy.json) also passed on the dashboard merge.

[Protected scope](../ledger/overseer/packets/W32-UI/a1/protected.json) matched across 160 repository or fixture checks, 29 paths and 185 manifest entries. The inherited VANTA location is unresolved. A [host sample](../ledger/overseer/packets/W28/a1/host-observation.json) showed only 248 MiB of spare GPU memory. There was no eligible alternative route. No incumbent model was evicted. Host and process-tree peaks, provider tokens, cache savings and remaining quota are unknown. Paid API spend was $0.

## 4. OS release | Blocked

The [reconciled release matrix](../ledger/overseer/packets/W28/a1/release-current.json) retains 10 blocked and 10 unrun journeys. The [builder inputs](../ledger/overseer/packets/W28/a1/w34-result.json) reproduced twice. Disposable update checks rejected older versions, a modified payload and a wrong signer. There is no chosen production base or common installable candidate. No OS image was built. VM boot, OS rollback, physical boot, production signing and deployment were not run. No push, public URL, launch or background scheduler.

The next evaluation step is to designate an independent custodian for sealed cases under the [frozen policy](../ledger/overseer/packets/W28/a1/evaluation-freeze.json). The separate OS path needs a [base choice and permitted disposable VM](../ledger/overseer/packets/W28/a1/image-options.md) before testing boot and recovery.
