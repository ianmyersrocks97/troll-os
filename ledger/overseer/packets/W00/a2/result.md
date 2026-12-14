# W00 a2 result
Status: BUILT
Branch: hive/W00-a2
Commit: 46068e7db0d9d35b48b915c73bd88c84b2f1b7ba (parent 56a91b093d61da071994a88916605365fd281743)
Changed: tools/check_live_baseline.py, reports/W00_BASELINE.md (a1 bytes reused via git show, then patched)

Commands (python -IB tools/check_live_baseline.py <mode>), all exit 0:
- test -> builder-test.log (sha256 5576486b...3f0): 14 input + 10 report negative controls rejected
- contract -> builder-contract.log (013dc81c...048): 9 exact links, checkout table matches
- security -> builder-security.log (74bd0188...c7a)

Findings -> evidence:
- C1: sources.json must hold exact key D:/Plans/hexGenieOS/receipts/HX-S0-01.json with the inventory digest. Negatives: digest under other key, wrong digest, missing.
- C3: report links must equal the 9-entry evidence map exactly; checkout table (branch, HEAD, state) must equal measurements. Negatives: link removed, one link dropped, dirty->clean, wrong branch, wrong HEAD, extra link.
- Isolation: whole link set checked lexically (strict grammar, no traversal/UNC/drive/backslash), then containment, then filesystem queried only for the 9 map paths. Negatives: traversal, UNC, drive, backslash; a probe proves no filesystem query precedes rejection.
Criteria 1-3 covered by test/contract/security; the checker uses recorded measurements only, no git/network probes.

Failure class: none. Tokens: not available to this agent. Wall time: ~5 min. Peak RAM/VRAM: unknown.
