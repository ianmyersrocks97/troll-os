# Task A-02 | attempt 1 | Codex builder

The owner explicitly permits this run's project folder and access mode. Apply section 6 method 3 in the shared checkout at D:/hive-work/hx-resume-20261213/integration only. Branch hive/A-02-a1 is assigned by the coordinator. Every command requires the exact working directory, never the drive root. Before each Git write independently verify git --no-optional-locks rev-parse --show-toplevel and git --no-optional-locks branch --show-current. Abort if either differs. No other agents, no shell outside the bounded operations below. Do not edit the ledger, receipts index, baseline, branch pointer, tests for other tasks, fixtures or protected assets.

## Work order
Map Windows cross-spawn advisories to exact dependency paths
Evidence inputs: ["ledger/overseer/sources.json", "../acquisition/index.json", "ledger/overseer/isolation.json", "ledger/overseer/packets/A-02/a1/windows-advisories.json", "ledger/overseer/OVERSEER.md"]

Create a compact offline defensive inventory check in tools/audit_spawn_locks.py as sole tracked change. Use python -IB tools/audit_spawn_locks.py test, contract, security as separate deterministic commands, stdout findings and exit nonzero on invalid evidence. No package execution, exploit work, installs, runtime testing or changes to acquired sources. Use only (1) ledger/overseer/packets/A-02/a1/windows-advisories.json (b9990607b710fc5a71ae0d251e3ed1f167f05b95a85c303293e38db679a9f5cf) containing three official ranges, fixes and references rechecked by the coordinator, (2) D:/hive-work/hx-resume-20261213/acquisition/index.json (331c104f24f6f6e674db63868632a9b00eafe94bebc49ba432d85acb6c52cf25), and its own receipts, scans and manifest snapshots under that acquisition folder, never source checkout or private files. Verify the 24 records and 773 snapshots including supplements before relying on them, handle ingested vs files shapes, safe relative paths. (3) git --no-optional-locks ls-files within this continuation to confirm no authorized tracked JS lock is affected. Reconstruct or validate the file, location, version and dependency parent evidence for each match, including pnpm, yarn and bun cases. Report any limits or missing paths honestly. Negative tests on inert synthetic data only. The reference is a pinned snapshot and no tracked JS lock is expected; if conflicting report it, never edit a file outside your scope. No current date lookup, external code or network. No writing generated reports, print reproducible data to stdout. Include full 40-character SHA in your result. Aim for a concise solution.

## Acceptance
1. Identify the Windows cross-spawn advisories, affected version ranges, fixes and exact affected dependency paths.
2. Verify all 24 evidence records, immutable input digests and applicability to tracked continuation lockfiles. Patch only a confirmed affected authorized file and retest.
3. Run clean, vulnerable and malformed lock tests without acquired code or hooks.

## Scope
- **Spend:** $0 paid API. Existing approved subscription routes only (Codex, Claude). Services with unverified incremental cost stay disabled (NVIDIA API until its incremental cost is verified). Grok: unavailable. No new accounts, API keys or purchases.
- **Environment:** isolated user-level/WSL environments; pinned installs; no privileged installs; no changes to global WSL config, drivers, physical boot or partitions. No unrestricted shell delegation, public ports, telemetry or automatic publication. No pushes to any existing code repository. No production deployment. No new always-on service or startup registration (the owner-started runner is the only exception, and only while the owner runs it).
- **Protected — never delete, relocate, overwrite, reset, stash, rebase or migrate:** MOM Inc and everything it uses or may require; MOM-Postiz; OBS; LM Studio settings and models; Laya; Ruflo; VANTA; owner files; existing branches (including the dirty parent and owner branches); archives; model storage limits; the protected `D:` drive-root repository. Do not repeat D21 snapshots as integration work.
- **Licensing/legal:** no AGPL in the shipped image. No legal sign-off. Any narrow pre-existing private image grant stays within its original terms.
- **Gated by governing decisions:** physical boot, streaming HOLD lanes and owner-controlled release actions. Preserve existing boot/signing/rollback, release, licensing and security gates. Never remove or weaken acceptance tests to go faster. Never invent a new architecture.

The sole permitted writes are your specified deliverables on this task branch and an untracked result.md or checkpoint.md inside ledger/overseer/packets/A-02/a1. Commit only the deliverables. No Git checkout, switch, worktree or clone. Never stage ledger files, logs or the result. Use the existing per-command commit identity git -c "user.name=Hive AI Overseer" -c "user.email=overseer@hive-ai.local" commit after guarding the branch. No other Git changes. Do not use a network, shell delegation, third-party code, package manager, service, model, API, privileged operation or live data. No owner or global config. Do not start the runner. You may read the specified local files and do tightly scoped file edits, read-only inspection, stdlib Python checks, git diff --check and exact-path git add and commit. Write the result only after a commit. The overseer will independently repeat your checks before and after integration. Your result is never the review. No generated PASS markers.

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
