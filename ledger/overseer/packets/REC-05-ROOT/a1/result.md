BUILT | EXTEND | hive/REC-05-ROOT-a1 | 6470c2c078010c1ee9cee55120503d1a733cb2da

Changed scaffold/runner/run_workorder.py, tools/telemetry.py, tools/scoped_collector.py, tools/tests/test_scoped_reader.py and docs/SCOPED_COLLECTOR.md.

Run from the integration root. All commands exited 0. Logs and fresh synthetic trials are relative to ledger/overseer/packets/REC-05-ROOT/a1/.

* python -IB tools/tests/test_scoped_reader.py test ? builder-test.log
* python -IB tools/tests/test_scoped_reader.py contract ? builder-contract.log
* python -IB tools/tests/test_scoped_reader.py security ? builder-security.log
* git -c core.whitespace=cr-at-eol diff --cached --check ? clean

1. Each reader enumeration checks the live binding, sender, endpoint, listener, child identity, directory identities and expected file. Both role-order trials guarded protected_path, with zero checkout attempts and unchanged ROOT. W01 runner definition bytes and AST ranges preserved.
2. Both real pinned private collectors measured synthetic 37/14 then 40/16 after the late log. Independent raw checks matched all three work and role events, exactly one marker pair and no canary. Logs give paths, hashes and attempt IDs.
3. Security covered changed directories, wrong work and run, incomplete roles, surplus files, sender mismatch, stale contexts, private STOP and interruption. Unusable evidence returned nulls with reasons. Child handles closed, listeners released, prior context restored, owner listener table unchanged. No CLI or live route tested.

Builder input/output tokens and peak RAM/VRAM unknown, no instrumentation. Wall time 316.2s from first recorded timestamp, including 41.95s for the three suites. Paid USD unknown for subscription, no paid API.
