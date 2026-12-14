BUILT | hive/HI-09-a1 | 5ff1de9fe1a991858e7a5567cb10b3213112131d
Changed only tools/audit_challengers.py. Failure class none. Tokens unknown, wall ~5 min, peak traced Python 1,068,963 bytes in synthetic probe, RSS unknown.

Final checks used stdout only, no logs. git diff --cached --check, add and commit exited 0.
python -IB tools/audit_challengers.py {test,contract,security} exited 0 both aggregate and individually for 04,06,10-16,18-20,23-24.

1. contract checks pinned acquisition receipts, reports, recipes and HX-NEXT-06. No candidate eligible, installed or run. Terms remain under review.
2. test reconciles HI-00 owners and prior map. 11 deferred and Gas Town alone archived. 04 blocked with HI-01 direct pilot retained. 06 deferred per HI-07 synthetic review. Gate comparisons proposed, unmeasured.
3. security rejects synthetic register and target changes. Seven invalid ID/path/missing-file commands exited 1 as expected. python -IB - in-memory probe exited 0 with 42 accepted, 42 forged and 84 simulated links refused. No target files created.

Each one-ID command emits the exact target JSON. All fields required. Strings
id name lane upstream ref pin local_source tree_sha256 capability source_terms api_terms terms_status closure admission runtime disposition incumbent_decision reason baseline gate fallback pilot_gate
String arrays owner term_files
Integers manifests advisory_matches
Booleans cross_spawn_affected eligible tested_fallback
Object evidence maps absolute paths to SHA-256 hex strings.
Example after record creation
python -IB tools/audit_challengers.py contract 04 receipts/targets/TGT-04.json