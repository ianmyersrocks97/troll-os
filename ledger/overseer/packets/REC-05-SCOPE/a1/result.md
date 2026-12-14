# REC-05-SCOPE a1 — BUILT
EXTEND on hive/REC-05-SCOPE-a1 at 7eaf219a1c9e029b020c47510f8505ce0bfd0a8b. Changed tools/telemetry.py, tools/tests/test_collector_scope.py and docs/TELEMETRY.md. Exact staged paths and git -c core.whitespace=cr-at-eol diff --cached --check verified, exit 0.

Python 3.11.9 ran each command separately. Logs relative to this packet.

- python -IB tools/tests/test_collector_scope.py test — exit 0, builder-test-final.log (2)
- python -IB tools/tests/test_collector_scope.py contract — exit 0, builder-contract-final.log (2)
- python -IB tools/tests/test_collector_scope.py security — exit 0, builder-security-final.log (3)

1. Contract and scope tests check the receiver, Class A/B child environments and all three parsed Codex exporters. Identity, privacy transforms and default 4318 preserved.
2. Scope and security tests verify exact integer boundaries, nesting, exceptions, concurrent thread isolation, copied contexts, unsafe inputs and legacy startup refusal. Contract intercepts real execute() arguments for both role orders before launch.
3. Security rejects inherited and explicit base overrides. No CLI switch added. Coordinator-only pinned collector, synthetic OTLP disk flush, privacy and rollup checks pending before and after merge. No listener, provider or real CLI used. S0-07 and S0-08 remain open.

Initial PowerShell stderr capture exited 1 per wrapper (test exits unknown). Fresh reruns exited 0 and final checks above passed. Token counters and peak RAM/VRAM unknown, no measurement available. Observed wall interval 202 seconds since initial task file checks.
