BUILT | EXTEND | hive/REC-05-LAUNCH-a1
7243634192faf238ef0a59740c44b2e0f0a3f6ba

Changed tools/scoped_collector.py, tools/tests/test_scoped_collector.py and docs/SCOPED_COLLECTOR.md.

Evidence paths relative to ledger/overseer/packets/REC-05-LAUNCH/a1/.

- python -IB tools/tests/test_scoped_collector.py test — exit 0, builder-test.log, 9.328 s
- python -IB tools/tests/test_scoped_collector.py contract — exit 0, builder-contract.log, 9.292 s
- python -IB tools/tests/test_scoped_collector.py security — exit 0, builder-security.log, 22.634 s

1. Both positive logs record pinned archive/binary, generated config hash, successful validation and unique owned loopback ports. Read-only owner listener checks unchanged.
2. Synthetic data only. Both role orders measured 40 input / 16 output through runner markers and independently reopened ledger files. Hashes, exact paths and attempts recorded in positive logs for builder-forward-m8hr_tih and builder-reverse-p7dukwql. No canary found. No live CLI or provider.
3. Eight security checks passed including config drift after validation, identity and unsafe path rejection, unknown receipts, early loss, startup error and interrupted scope. builder-exception-fop09ngi confirmed teardown, reopen and routing restoration. An earlier smoke trial hit an immediate file lock and builder-test-probe1.log caught Windows listener lag after exit. Added bounded listener release confirmation and retained earlier trials.

Final test wall 41.254 s. Builder wall, actual subscription token counters and peak RAM/VRAM unknown because no builder instrumentation was available. No remaining test failure.
