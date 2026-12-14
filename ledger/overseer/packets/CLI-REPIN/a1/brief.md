# Task CLI-REPIN | attempt 1 | Codex builder

The owner explicitly permits this run's project folder and access mode. Apply section 6 method 3 in the shared checkout at D:/hive-work/hx-resume-20261213/integration only. Branch hive/CLI-REPIN-a1 is assigned by the coordinator. Every command requires the exact working directory, never the drive root. Before each Git write independently verify git --no-optional-locks rev-parse --show-toplevel and git --no-optional-locks branch --show-current. Abort if either differs. No other agents, no shell outside the bounded operations below. Do not edit the ledger, receipts index, baseline, branch pointer, tests for other tasks, fixtures or protected assets.

## Work order
Verify and update the two installed subscription release checksums
Evidence inputs: ["decisions/OWNER_2026-12-13_cli_repin.md", "ledger/overseer/packets/CLI-REPIN/a1/official-verification.json"]

Change only the two sha256 scalar values in scaffold/runner/lanes.yaml, preserving every other byte. Use the supplied verified digest values in decisions/OWNER_2026-12-13_cli_repin.md and the packet's official-verification.json. Check metadata against the supplied codex-release.json entry codex-x86_64-pc-windows-msvc.exe and manifest.json entry platforms.win32-x64. Only read the installed binary files to hash them. Do not launch them, and do not edit the owner decision. Test with stdlib: compare to the original file from HEAD by replacing just the old two digest strings; compare both hashes; check a changed digest is refused. Do not run HIVE jobs. Commit only scaffold/runner/lanes.yaml.

## Acceptance
1. Match each installed binary and version to official Windows x64 release metadata, including the signed Anthropic manifest.
2. Update exactly the two authorized SHA-256 pins in scaffold/runner/lanes.yaml and keep all executor settings, grants and gates intact.
3. Verify both pinned files and reject a modified executable or digest offline without running a live lane.

## Scope
- **Spend:** $0 paid API. Existing approved subscription routes only (Codex, Claude). Services with unverified incremental cost stay disabled (NVIDIA API until its incremental cost is verified). Grok: unavailable. No new accounts, API keys or purchases.
- **Environment:** isolated user-level/WSL environments; pinned installs; no privileged installs; no changes to global WSL config, drivers, physical boot or partitions. No unrestricted shell delegation, public ports, telemetry or automatic publication. No pushes to any existing code repository. No production deployment. No new always-on service or startup registration (the owner-started runner is the only exception, and only while the owner runs it).
- **Protected — never delete, relocate, overwrite, reset, stash, rebase or migrate:** MOM Inc and everything it uses or may require; MOM-Postiz; OBS; LM Studio settings and models; Laya; Ruflo; VANTA; owner files; existing branches (including the dirty parent and owner branches); archives; model storage limits; the protected `D:` drive-root repository. Do not repeat D21 snapshots as integration work.
- **Licensing/legal:** no AGPL in the shipped image. No legal sign-off. Any narrow pre-existing private image grant stays within its original terms.
- **Gated by governing decisions:** physical boot, streaming HOLD lanes and owner-controlled release actions. Preserve existing boot/signing/rollback, release, licensing and security gates. Never remove or weaken acceptance tests to go faster. Never invent a new architecture.

The sole permitted writes are your specified deliverables on this task branch and an untracked result.md or checkpoint.md inside ledger/overseer/packets/CLI-REPIN/a1. Commit only the deliverables. No Git checkout, switch, worktree or clone. Never stage ledger files, logs or the result. Use the existing per-command commit identity git -c "user.name=Hive AI Overseer" -c "user.email=overseer@hive-ai.local" commit after guarding the branch. No other Git changes. Do not use a network, shell delegation, third-party code, package manager, service, model, API, privileged operation or live data. No owner or global config. Do not start the runner. You may read the specified local files and do tightly scoped file edits, read-only inspection, stdlib Python checks, git diff --check and exact-path git add and commit. Write the result only after a commit. The overseer will independently repeat your checks before and after integration. Your result is never the review. No generated PASS markers.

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
