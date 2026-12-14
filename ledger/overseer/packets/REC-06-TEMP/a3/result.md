# REC-06-TEMP a3

BUILT on hive/REC-06-TEMP-a3 at a1e0e182284da2b6ddfa1f462245af51df24ede9

EXTEND the fixture in os-image/tests/test_image_gate_temp.py. Create executable files exclusively, change POSIX modes only when needed and refuse missing access or symlinks. Keep the Bash hash, absolute fake identity checks, all tests and negative controls. REUSE_EXACT from a2 for os-image/scripts/image_gates.sh (verified 100755) and os-image/.gitattributes.

## Windows checks

Logs are relative to this a3 packet. Git Bash with synthetic image tools only.

- python -IB os-image/tests/test_image_gate_temp.py test (exit 0, 6 passed) in builder-test.log
- python -IB os-image/tests/test_image_gate_temp.py contract (exit 0, 5 passed) in builder-contract.log
- python -IB os-image/tests/test_image_gate_temp.py security (exit 0, 5 passed) in builder-security.log
- git -c core.whitespace=cr-at-eol diff --cached --check (exit 0). Verified staged paths, committed modes and clean status.

## Criteria

1. Contract repeat and parallel runs plus security sentinels and injected interrupts verify separate scratch, retained reports, caller preservation and cleanup.
2. Contract precedence matrix checks three independent gates, hard failure, unknown licences, scan and caller output. Test group verifies creation, malformed IDs, export failure and cleanup errors fail closed.
3. Security group checks malformed releases, missing evidence, fake misrouting and no publish. All 16 passed. WSL verification reserved for coordinator. Real tools, image and publication NOT_RUN.

Builder wall time from first recorded local timestamp was 111 seconds. Input/output tokens and peak RAM/VRAM unknown because runtime counters unavailable. Subscription usage unmetered.
