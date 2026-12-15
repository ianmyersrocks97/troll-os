# BUILT | HI-03-SCOPE a1

Branch `hive/HI-03-SCOPE-a1` at `a84bdfefac963c4f89beee76a9cc757b4b029249`.
Changed `scaffold/runner/scoped_recall.py`, `scaffold/runner/test_scoped_recall.py` and `reports/HI03_SCOPE.md`.
Logs under `ledger/overseer/packets/HI-03-SCOPE/a1/`.

| Command | Exit | Log |
| --- | ---: | --- |
| python -IB scaffold/runner/test_scoped_recall.py test | 0 | builder-test.log |
| python -IB scaffold/runner/test_scoped_recall.py contract | 0 | builder-contract.log |
| python -IB scaffold/runner/test_scoped_recall.py security | 0 | builder-security.log |

1. Test and report show one labelled synthetic query after restart. Global recall@5 was 0/2 with five cross-scope hits. Scoped recall was 2/2 with zero. Verified provenance and 448-byte in-memory export.
2. Contract and security cover four namespaces, 19 invalid inputs, 62 denials without payload reads, STOP, revocation, altered artifacts, audit and index faults.
3. Test verified exact-key fallback, withdrawal and zero replay changes. Nine index entries, eleven receipts and ten artifacts remained. Security forced child exit 73 inside deindex and refused ambiguous restart. Cleanup confirmed in each group.

Wall time about 10 minutes including development. Final checks took 18.624 seconds total. Token counters and peak RAM/VRAM unknown, no instrumentation. Subscription cost unmetered. No paid API or inference in trial. No live route or semantic claim. Independent review pending.
