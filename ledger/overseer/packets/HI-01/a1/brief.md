# Task HI-01 | attempt 1 | Codex builder

The owner explicitly permits this run's project folder and access mode. Apply section 6 method 3 in the shared checkout at D:/hive-work/hx-resume-20261213/integration only. Branch hive/HI-01-a1 is assigned by the coordinator. Every command requires the exact working directory, never the drive root. Before each Git write independently verify git --no-optional-locks rev-parse --show-toplevel and git --no-optional-locks branch --show-current. Abort if either differs. No other agents, no shell outside the bounded operations below. Do not edit the ledger, receipts index, baseline, branch pointer, tests for other tasks, fixtures or protected assets.

## Work order
Adapter contract + Omnigent vs thin direct runner
Evidence inputs: ["C:\\Users\\ianmy\\.t3\\userdata\\attachments\\f1c845c0-2f46-4fa9-bc7e-1b148570cb53-eede21f3-13c7-4814-8c1e-dee609ffd930-md.md", "../../hexgenie-continuation-20261212/reports/HARNESS_INTEGRATION_RESULTS.md", "../../hexgenie-continuation-20261212/reports/HARNESS_OWNERSHIP_MAP.md"]

Extend only the authorized continuation development runner. Reuse scaffold/runner/processes.py owned_run and current run_workorder.py execute path. Inspect runner source, tests, docs/ACQUISITIONS.md and ../acquisition/reports/04.md as data. Omnigent has no S0-02 pin or verified closure, no install or execution. Implement the common thin direct adapter on the existing execution boundary with normalized real start/finish/cancellation events, IDs, bounded execution, permission checks, existing guard and unchanged incumbent fallback. Maintain the existing authority, usage, receipt and verifier semantics. No new CLI, shell, dispatcher, persistent state, lane selection, network, environment grants, API or new policy. No exposure of prompts or secrets. Use only these tracked deliverables: scaffold/runner/run_workorder.py (minimal integration), scaffold/runner/harness_adapter.py and scaffold/runner/test_harness_adapter.py. No changes to existing tests, services, pins or config. No real lane invocation. Provide deterministic python -IB scaffold/runner/test_harness_adapter.py modes test, contract, security, fallback, no_duplicate_effects, no_duplicate_receipts. Use two fake adapters for validation including identity/family/permission and guard checks, and exercise the same integration path with a real bounded offline local stdlib Python child on a harmless generated fixture and cancellation. Test incumbent path and no duplicates on failure, cancellation or ambiguous completion; no retry after launch, no effects outside the temporary scope. The only authorized test children are benign, fixed Python -IB programs with no network under the worktree, disposable fixture and launch logs under this packet only, no Git writes inside tests, no CLI launches. Mock worktree creation in tests. No live smoke, model or candidate execution, subscriptions or private data. Measure actual time and peak resources when available, unknown otherwise. Keep files compact and write receipt with full built commit.

## Acceptance
1. Exercise two fake adapters and the same runner boundary with real bounded local process events, cancellation and measurable teardown. No live CLI smoke or unadmitted executor.
2. Connect a thin common harness on the existing runner preserving normalization, identity, permissions, existing guards and review authority. Keep the direct path when Omnigent is unavailable.
3. Validate rejection paths, fallback and no duplicate effects or receipts under failures, timeouts and cancellation.

## Scope
- **Spend:** $0 paid API. Existing approved subscription routes only (Codex, Claude). Services with unverified incremental cost stay disabled (NVIDIA API until its incremental cost is verified). Grok: unavailable. No new accounts, API keys or purchases.
- **Environment:** isolated user-level/WSL environments; pinned installs; no privileged installs; no changes to global WSL config, drivers, physical boot or partitions. No unrestricted shell delegation, public ports, telemetry or automatic publication. No pushes to any existing code repository. No production deployment. No new always-on service or startup registration (the owner-started runner is the only exception, and only while the owner runs it).
- **Protected — never delete, relocate, overwrite, reset, stash, rebase or migrate:** MOM Inc and everything it uses or may require; MOM-Postiz; OBS; LM Studio settings and models; Laya; Ruflo; VANTA; owner files; existing branches (including the dirty parent and owner branches); archives; model storage limits; the protected `D:` drive-root repository. Do not repeat D21 snapshots as integration work.
- **Licensing/legal:** no AGPL in the shipped image. No legal sign-off. Any narrow pre-existing private image grant stays within its original terms.
- **Gated by governing decisions:** physical boot, streaming HOLD lanes and owner-controlled release actions. Preserve existing boot/signing/rollback, release, licensing and security gates. Never remove or weaken acceptance tests to go faster. Never invent a new architecture.

The sole permitted writes are your specified deliverables on this task branch and an untracked result.md or checkpoint.md inside ledger/overseer/packets/HI-01/a1. Commit only the deliverables. No Git checkout, switch, worktree or clone. Never stage ledger files, logs or the result. Use the existing per-command commit identity git -c "user.name=Hive AI Overseer" -c "user.email=overseer@hive-ai.local" commit after guarding the branch. No other Git changes. Do not use a network, shell delegation, third-party code, package manager, service, model, API, privileged operation or live data. No owner or global config. Do not start the runner. You may read the specified local files and do tightly scoped file edits, read-only inspection, stdlib Python checks, git diff --check and exact-path git add and commit. Write the result only after a commit. The overseer will independently repeat your checks before and after integration. Your result is never the review. No generated PASS markers.

**Builder result** (`result.md`, ≤600 tokens) contains:
  - status: `BUILT | FAILED | CHECKPOINT | BLOCKED`
  - branch and commit SHA, plus the changed-file list
  - commands run, with exit codes and log paths
  - map from each acceptance criterion to its evidence
  - failure class
  - token counters (or `unknown`), wall time and peak resources

  All detail lives in files, not in the packet.
- **Builder checkpoint:** at about 60% of its context window, or at its turn limit, the builder:
  1. commits WIP to its task branch
  2. writes `checkpoint.md` (≤1,500 tokens: done, remaining, exact next step, gotchas)
  3. returns `CHECKPOINT`

  The overseer then dispatches a fresh builder with brief + checkpoint. After more than 4 checkpoints on one task, split the task.

Return your minimal result, and stop after a clean commit. Keep the current branch in place.
