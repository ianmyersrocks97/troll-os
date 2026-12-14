# W02 | Offline catalog migration rehearsal

**EXTEND** the incumbent capability registry identified in [W01](W01_OWNERSHIP.md).
The [tool](../tools/catalog_migration.py) uses an isolated SQLite transaction.
No live Store or event chain was inspected. No runtime admission, authority grant
or production activation occurred. Live ID occupancy remains unknown. Recheck it
before any separately authorized migration.

## Inputs and limits

The [v2 CSV](../catalog/HIVE_catalog_620_flagged_v2.csv) and its
[change notes](../catalog/CHANGES.md) retain 620 masters, 48 families and 26
changed rows. Every ID, title and research list agrees with Appendix A. The
manifest keeps both S06 and v2 fields, including all flags and route suggestions.
The seven conditional rows remain inactive.

The other four required inputs are coordinator evidence under
`ledger/overseer/packets/W02/a1/`, outside Git. A clean checkout needs those
exact files. `provenance.json` identifies the supplied pack and member hashes.
`catalog-input.md` holds lines 174–1003 of `05_Consolidate.md` (Appendices A–E).
`operation-contract.md` holds lines 68–102. Only the S02 amendments recorded
at 815 and 982 were supplied. The manifest retains actor, pack retention, role
composition, hallucination search variable, licensing and site visibility.
Licensing stays with T79 and long work with T64. No T90/T91. Actor and authority
are separately unknown. Site visibility stays false pending intent and verification.

`contract-hashes.json` covers HIVE `db59862b82d0`. Collision checks span 11
versioned contracts, 57 seeds, 5 typed IDs, 2 operations and 5 revocation
references. The four config digests, cross-domain overlaps and both repeated
null revocation hashes survive intact. No design ID collided in this capture.

## Measured dry run

| Relation | Forward pairs | Reverse pairs |
|---|---:|---:|
| Master to research track | 1,951 | 1,951 |
| ALT:HIVE-501…580 to existing masters | 286 | 286 |
| ALT:T49…66 to T13…89 | 110 | 110 |
| ALT:HIVE to conditional HIVE-621…627 | 7 | 7 |

The 80 aliases split into 28 merges, 45 extensions and 7 proposals. Both
directions matched the exact reference pairs. The staged 802 records comprise
620 masters, 7 proposals, 80 aliases, 77 tracks and 18 alternate tracks.
Rollback returned all 802 staged records and 2,354 links to zero and restored
the full initial snapshot. Evidence matched at all three stages.

| SHA-256 | Value |
|---|---|
| Evidence at every stage | `383b8b3e9cdf714a4c166e0e56072226a3d591c8928dfc72a67cc2aa3e371586` |
| Before and restored | `3bb6afc81d6a12542fae7c483cace1b5638fd6d095479c1a57b47121b86fdfa5` |
| Staged | `1fd57d334be56edc9fb10f3cd8dbd586ce5ce20880a24ff9b45fb9e749c5360f` |
| Dry-run stdout with final LF | `f2d620cccaef68e23cc3b17a2cd4623f4b6cc5592b15aa30a2bc7cb88c331638` |

Source and stdout hashes normalize CRLF to LF in UTF-8. See `scope.sha256_lf`
for all five file hashes. Object hashes use compact, ASCII-escaped, key-sorted
JSON without a trailing newline. The two relation indexes are `forward` and
`reverse`. The builder ran the following commands on Python 3.11.9. All exited
0, including nine tests covering malformed data, collisions, evidence and
link tampering, scope changes and injected rollback drift.

```text
python -IB tools/test_catalog_migration.py test
python -IB tools/test_catalog_migration.py contract
python -IB tools/test_catalog_migration.py security
python -IB tools/catalog_migration.py dry-run
```
