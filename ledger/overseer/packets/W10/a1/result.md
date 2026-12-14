BUILT | W10 a1 | hive/W10-a1 | bd4c9395149c324b9e9c5f1f14c5f129762eda28

Files: tools/provision_syft.py, tools/tests/test_provision_syft.py, reports/W10_PROVISIONER.md

Logs under ledger/overseer/packets/W10/a1/

- python -IB tools/tests/test_provision_syft.py test → 0, builder-test.log
- python -IB tools/tests/test_provision_syft.py contract → 0, builder-contract.log
- python -IB tools/tests/test_provision_syft.py security → 0, builder-security.log

1. Verified S0-02 capture, pins, ZIP and members, license, installed and staged bytes. Private Syft 1.57.2 scanned four locked Python rows in 2.390 s. Exit 0. Verified trial-bee3b445483a8904/sbom.json (11,064 bytes, SHA-256 8ed29c65804f04bb52fdbc4d1a25fd2b9b9379e2891078069af7536e8f0daf11).
2. Removed private install after scan, interrupted 4 KiB write and cancellation. Verified fallback digest and prior installed-reference data. Tamper and drift denied. Synthetic conflicts intentionally retained, including trial-14b6fcc3c133cfcc/install. Builder executed only the staged binary.
3. Replay launched no child. Verified scope, locks, traffic settings, grant, STOP, bounds, strict JSON and real Job Object cancellation. Configured offline, no network isolation or deployment claim.

No open builder failure. Independent verification pending. Wall ~9 min. Builder input/output tokens and peak RAM/VRAM unknown, no counters supplied. Syft task model tokens 0. Paid API $0. Codex subscription cost unmetered.
