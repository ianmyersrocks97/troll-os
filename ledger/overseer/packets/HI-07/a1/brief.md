# Task HI-07 | attempt 1 | Codex builder

The owner explicitly permits this run's project folder and access mode. Apply section 6 method 3 in the shared checkout at D:/hive-work/hx-resume-20261213/integration only. Branch hive/HI-07-a1 is assigned by the coordinator. Every command requires the exact working directory, never the drive root. Before each Git write independently verify git --no-optional-locks rev-parse --show-toplevel and git --no-optional-locks branch --show-current. Abort if either differs. No other agents, no shell outside the bounded operations below. Do not edit the ledger, receipts index, baseline, branch pointer, tests for other tasks, fixtures or protected assets.

## Work order
Paperclip UI projection
Evidence inputs: ["C:\\Users\\ianmy\\.t3\\userdata\\attachments\\f1c845c0-2f46-4fa9-bc7e-1b148570cb53-eede21f3-13c7-4814-8c1e-dee609ffd930-md.md", "../../hexgenie-continuation-20261212/reports/HARNESS_INTEGRATION_RESULTS.md", "../../hexgenie-continuation-20261212/reports/HARNESS_OWNERSHIP_MAP.md"]

Review whether the existing UI already covers optional HI-07. Reuse existing view if supported. Only write tools/audit_pantheon_usage.py, a concise Python 3.11 stdlib, read-only evidence check, invoked by python -IB tools/audit_pantheon_usage.py test, contract, security. Verify the exact installed view bindings and project a synthetic task/usage case with no controls, actions or external data. Use real pinned source spans and state limitations on a static check. Sources allowed: C:/hive-work/cmp/src/hive/console.html SHA-256 f93c9ae3dc2e056548f49a3aba7695fd2aff4006c68c1b5d2fc13ae8a33380cd (usageText, render at 88-93), C:/hive-work/cmp/src/hive/pantheon_runtime.py and pantheon_projection.py, tests/e2e/pantheon-runtime.e2e.ts there; ledger/overseer/packets/HI-00/a1/current-owners.json, ledger/overseer/packets/HI-09/a1/challengers.json, ../acquisition/reports/06.md, ../acquisition/recipes/06.md, ../acquisition/receipts/06.json. Read only code and synthetic shapes, no private store, model or memory access. Check unknowns stay unknown and action/privileged inputs are denied. Do not build a second UI or launch JS, a service, browser, Paperclip or a runtime. Preserve fallback. Identify whether skipping is justified by the current owner evidence or disproportionate cost. No fabricated live-view claim. Include full built SHA in result.

## Acceptance
1. Exercise a synthetic read-only task and usage projection including unknown usage, with every external action disabled.
2. Identify the existing Pantheon/HIVE task view and determine if Paperclip is justified. Preserve incumbent ownership. No extra service.
3. Reject unauthorized controls or malformed evidence and verify no runtime or private data is used.

## Scope
- **Spend:** $0 paid API. Existing approved subscription routes only (Codex, Claude). Services with unverified incremental cost stay disabled (NVIDIA API until its incremental cost is verified). Grok: unavailable. No new accounts, API keys or purchases.
- **Environment:** isolated user-level/WSL environments; pinned installs; no privileged installs; no changes to global WSL config, drivers, physical boot or partitions. No unrestricted shell delegation, public ports, telemetry or automatic publication. No pushes to any existing code repository. No production deployment. No new always-on service or startup registration (the owner-started runner is the only exception, and only while the owner runs it).
- **Protected — never delete, relocate, overwrite, reset, stash, rebase or migrate:** MOM Inc and everything it uses or may require; MOM-Postiz; OBS; LM Studio settings and models; Laya; Ruflo; VANTA; owner files; existing branches (including the dirty parent and owner branches); archives; model storage limits; the protected `D:` drive-root repository. Do not repeat D21 snapshots as integration work.
- **Licensing/legal:** no AGPL in the shipped image. No legal sign-off. Any narrow pre-existing private image grant stays within its original terms.
- **Gated by governing decisions:** physical boot, streaming HOLD lanes and owner-controlled release actions. Preserve existing boot/signing/rollback, release, licensing and security gates. Never remove or weaken acceptance tests to go faster. Never invent a new architecture.

The sole permitted writes are your specified deliverables on this task branch and an untracked result.md or checkpoint.md inside ledger/overseer/packets/HI-07/a1. Commit only the deliverables. No Git checkout, switch, worktree or clone. Never stage ledger files, logs or the result. Use the existing per-command commit identity git -c "user.name=Hive AI Overseer" -c "user.email=overseer@hive-ai.local" commit after guarding the branch. No other Git changes. Do not use a network, shell delegation, third-party code, package manager, service, model, API, privileged operation or live data. No owner or global config. Do not start the runner. You may read the specified local files and do tightly scoped file edits, read-only inspection, stdlib Python checks, git diff --check and exact-path git add and commit. Write the result only after a commit. The overseer will independently repeat your checks before and after integration. Your result is never the review. No generated PASS markers.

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
