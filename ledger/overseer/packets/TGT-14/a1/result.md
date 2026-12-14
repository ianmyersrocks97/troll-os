Status: BUILT
Branch: hive/TGT-14-a1
Commit: 0302069874b1bc65e2a9f2281c9cb02572971386
Changed: receipts/targets/TGT-14.json only

1. HI-09, HI-00, HX-NEXT-06, ownership map S0-06/W05 and acquisition receipt, report, recipe, index and scan agree on LangGraph 1.3.3 at 288f4046d72b2af31b1c5a9b3b8f5ce6a97ed0db. MIT leads require review. 40 manifests, 18 advisory matches, no S0-02 runtime pin.
2. DEFERRED, NOT_RUN. DBOS pipeline and run_job retain restart and cancellation. No measured inner branch replay gap. If demonstrated, compare cancelled fork/join branches for fewer replays with one join receipt and one ledger. Source stays quarantined. No activation or tested fallback.
3. Offline controls rejected altered pin, ownership, rollback, evidence, activation, eligibility, duplicate keys and unsafe paths.

Commands, each exit 0: checkout and base guards, Python stdlib evidence checks and exclusive UTF-8 write, python -IB tools/audit_challengers.py contract 14 and {test,contract,security} 14 receipts/targets/TGT-14.json, git add -f, git diff --cached --check, guarded git commit, diff and status. Logs: console only.
Failure class: none. Tokens and peak resources unknown. Measured wall time from evidence inspection: 46s.
