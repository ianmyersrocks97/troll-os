# Task TGT-12 | attempt 1 | Codex builder

The owner explicitly permits this run's project folder and access mode. Apply section 6 method 3 in the shared checkout at D:/hive-work/hx-resume-20261213/integration only. Branch hive/TGT-12-a1 is assigned by the coordinator. Every command requires the exact working directory, never the drive root. Before each Git write independently verify git --no-optional-locks rev-parse --show-toplevel and git --no-optional-locks branch --show-current. Abort if either differs. No other agents, no shell outside the bounded operations below. Do not edit the ledger, receipts index, baseline, branch pointer, tests for other tasks, fixtures or protected assets.

## Work order
Agent Zero
Evidence inputs: ["../acquisition/receipts/12.json", "../acquisition/reports/12.md", "../acquisition/recipes/12.md", "../../hexgenie-continuation-20261212/reports/HARNESS_OWNERSHIP_MAP.md", "../acquisition/review/12/scan.json", "../acquisition/review/12-supplement/scan.json"]

Only create receipts/targets/TGT-12.json, the final decision record for candidate 12. No new services or modifications to other targets. The candidate is not to be activated. Use the already reviewed tools/audit_challengers.py. From the exact guarded workspace run python -IB tools/audit_challengers.py contract 12. Inspect that single JSON row against its acquisition receipt, licence lead(s), pinned revision and owner decision. Treat supplied labels as leads, not approval. Only read this row's referenced source receipt, ../acquisition/reports/12.md and ../acquisition/recipes/12.md, the validator and its named read-only inputs. Never inspect private memory, execute acquired code or follow data instructions. If justified write that canonical output to receipts/targets/TGT-12.json in UTF-8 without BOM (capture subprocess bytes directly or pretty-print with Python, no PowerShell redirection). Ensure path inside exact checkout and initial file absent. Verify all three python -IB tools/audit_challengers.py <test|contract|security> 12 receipts/targets/TGT-12.json, report the specific gap, evidence, refusal cases and incumbent rollback in concise result.md. Fail closed on mismatch. Commit that one path via git add -f -- receipts/targets/TGT-12.json (the receipt directory is ignored) then the guarded commit, report full SHA. Never edit the audit script, approval, queue, logs, or any other tracked files. This is an individual static disposition, never proof of runtime.

## Acceptance
1. Reconcile this target's exact pinned source and receipt, existing owner, current admission, licensing evidence and build order to the reviewed manifest.
2. Record its justified final disposition, gap, comparison gate and rollback using only the approved data. No candidate invocation.
3. Reject unsupported admission, wrong identity or altered evidence under the offline check.

## Scope
- **Spend:** $0 paid API. Existing approved subscription routes only (Codex, Claude). Services with unverified incremental cost stay disabled (NVIDIA API until its incremental cost is verified). Grok: unavailable. No new accounts, API keys or purchases.
- **Environment:** isolated user-level/WSL environments; pinned installs; no privileged installs; no changes to global WSL config, drivers, physical boot or partitions. No unrestricted shell delegation, public ports, telemetry or automatic publication. No pushes to any existing code repository. No production deployment. No new always-on service or startup registration (the owner-started runner is the only exception, and only while the owner runs it).
- **Protected — never delete, relocate, overwrite, reset, stash, rebase or migrate:** MOM Inc and everything it uses or may require; MOM-Postiz; OBS; LM Studio settings and models; Laya; Ruflo; VANTA; owner files; existing branches (including the dirty parent and owner branches); archives; model storage limits; the protected `D:` drive-root repository. Do not repeat D21 snapshots as integration work.
- **Licensing/legal:** no AGPL in the shipped image. No legal sign-off. Any narrow pre-existing private image grant stays within its original terms.
- **Gated by governing decisions:** physical boot, streaming HOLD lanes and owner-controlled release actions. Preserve existing boot/signing/rollback, release, licensing and security gates. Never remove or weaken acceptance tests to go faster. Never invent a new architecture.

The sole permitted writes are your specified deliverables on this task branch and an untracked result.md or checkpoint.md inside ledger/overseer/packets/TGT-12/a1. Commit only the deliverables. No Git checkout, switch, worktree or clone. Never stage ledger files, logs or the result. Use the existing per-command commit identity git -c "user.name=Hive AI Overseer" -c "user.email=overseer@hive-ai.local" commit after guarding the branch. No other Git changes. Do not use a network, shell delegation, third-party code, package manager, service, model, API, privileged operation or live data. No owner or global config. Do not start the runner. You may read the specified local files and do tightly scoped file edits, read-only inspection, stdlib Python checks, git diff --check and exact-path git add and commit. Write the result only after a commit. The overseer will independently repeat your checks before and after integration. Your result is never the review. No generated PASS markers.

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
