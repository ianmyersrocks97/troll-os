# A-03 a1 BUILT

Branch `hive/A-03-a1` at `c18bcb4bbfe410a1b01895f3672bc106076f5f3d`.

Changed `tools/audit_ruflo_outputs.py` and `reports/RUFLO_OUTPUTS.md`. EXTEND.

Logs relative to `ledger/overseer/packets/A-03/a1/`

- `python -IB tools/audit_ruflo_outputs.py test` exited 0, `builder-test.log`.
- `python -IB tools/audit_ruflo_outputs.py contract` exited 0, `builder-contract.log`.
- `python -IB tools/audit_ruflo_outputs.py security` exited 0, `builder-security.log`.

1. Contract and report agree on 9/9 records. All four native SHA-256 values match s8. All five missing declarations have package README MIT labels only. Two bundled and three standalone paths remain distinct.
2. Three unverified local builds have adjacent project evidence. One binary matches a local archive member byte for byte. All are PE32+ AMD64. Fourteen in-memory controls rejected missing or changed records, digest and path errors, and other mismatches.
3. Static inspection only. Runtime NOT_RUN. Admission WITHHELD. Provenance and terms review remain open. No package execution, installation, network or legal conclusion.

Failure class none. Measured interval from brief timestamp through commit check 272 s. Exact builder wall time, input/output tokens and peak RAM/VRAM unknown because counters unavailable.
