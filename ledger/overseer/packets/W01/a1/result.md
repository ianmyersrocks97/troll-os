# W01 a1 | BUILT

Branch hive/W01-a1 at fc03e01f26974231f555479075f2cb61f3acb354
Changed reports/W01_OWNERSHIP.md and tools/check_ownership_map.py only.

1. Both map tables bind 26 owners and 80 qualified ranges, including runtime, runner, durability and transport.
2. Each row gives REUSE or EXTEND and its contract. The W02 handoff separates selection, execution, verdicts and derived views. No NEW owner.
3. The checker authenticates 65 HIVE symbols from the pinned capture and rechecks 15 continuation definitions by local raw hashes, AST and normalized ranges. All 13 negative controls rejected. External comparison remains with the coordinator. No runtime or production checks.

Commands below exited 0. Logs relative to ledger/overseer/packets/W01/a1/.
- python -IB tools/check_ownership_map.py test (builder-test.log)
- python -IB tools/check_ownership_map.py contract (builder-contract.log)
- python -IB tools/check_ownership_map.py security (builder-security.log)
- git -c core.whitespace=cr-at-eol diff --cached --check (clean, no output)

Measured wall 244.2 seconds since the first recorded clock sample during preflight. Total wall, actual token counts and peak RAM/VRAM unknown because builder telemetry is unavailable. Paid USD unknown for subscription, no paid API calls. No failure class.
