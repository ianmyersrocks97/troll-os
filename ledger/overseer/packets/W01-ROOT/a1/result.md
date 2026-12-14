# W01-ROOT a1 | BUILT | REUSE_EXACT

Branch hive/W01-ROOT-a1 at ae2a8de681cc5ef0dbd23d01bfaa1971e0123e15. Only reports/W01_OWNERSHIP.md and tools/check_ownership_map.py changed.

1. W01-FLUSH matched e2cdaecbd8ed4825be9f0ba2e8168554bfde5df54bcf0d36f94b9925c731b8d4. This packet's verified-symbols.json matches REC-05-ROOT/a3/integration.json commit f9d051c1bf8d2cc9d72c893f5454fcc7c0fd5e1c. Capture comparison found only the four provenance updates and runner file digest changed. Git diff against that commit for the runner exited 0. All four runner symbol hashes and ranges are unchanged.
2. Reviewed staged diff showed only provenance, heading, PACKET, PIN and REPORT changes. Both historical links and all rows remain intact. Cached whitespace check exited 0.
3. The existing checker verified all seven local files and 15 symbol ranges, plus 65 pinned HIVE symbols. Test and security rejected 13 controls each. No runtime activation.

Logs relative to ledger/overseer/packets/W01-ROOT/a1/
- python -IB tools/check_ownership_map.py test | exit 0 | builder-test.log
- python -IB tools/check_ownership_map.py contract | exit 0 | builder-contract.log
- python -IB tools/check_ownership_map.py security | exit 0 | builder-security.log

Measured wall time from capture comparison through handoff was 56.3 seconds. Total wall time, token counters and peak RAM/VRAM unknown because session totals were unavailable.
