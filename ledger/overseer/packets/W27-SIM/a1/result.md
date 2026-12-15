BUILT | hive/W27-SIM-a1 | 87abca0b34bcb275af4d2929472cf3d07759c883

Changed tools/check_contribution_scenarios.py, tools/test_contribution_scenarios.py and reports/W27_SIM.md. Clean branch. Independent integration and review pending.

Builder logs under ledger/overseer/packets/W27-SIM/a1/

- python -IB tools/test_contribution_scenarios.py test | exit 0 | builder-test.log
- python -IB tools/test_contribution_scenarios.py contract | exit 0 | builder-contract.log
- python -IB tools/test_contribution_scenarios.py security | exit 0 | builder-security.log

1. test verifies W02, capsule, both ACCEPT and protection records, 36 command records and 12 allowed raw logs. Coordinator owns other log and ancestry checks. Both phases repeat two checksum inputs. W26 quarantine withdrawn.
2. test and contract reconcile direct/copy totals of 81/219 invented ticks per equal arm, 1,210 exhaustive cases and 108 boundaries. Recovery retains measured attempts and input. Missing copy counter leaves total unknown.
3. security rejects substitutions, incomplete records, duplicate ownership, altered counters, bad links and signed but unadmitted claims. Zero credit and attribution. Activation and release NOT_RUN.

Failure class none. Wall 466 seconds from first clock sample to commit, full elapsed unknown. Token counters and peak RAM/VRAM unknown, unavailable in this session. Subscription cost unmetered.
