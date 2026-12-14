# Task HI-00 | attempt 1 | Codex builder

The owner explicitly permits this run's project folder and access mode. Apply section 6 method 3 in the shared checkout at D:/hive-work/hx-resume-20261213/integration only. Branch hive/HI-00-a1 is assigned by the coordinator. Every command requires the exact working directory, never the drive root. Before each Git write independently verify git --no-optional-locks rev-parse --show-toplevel and git --no-optional-locks branch --show-current. Abort if either differs. No other agents, no shell outside the bounded operations below. Do not edit the ledger, receipts index, baseline, branch pointer, tests for other tasks, fixtures or protected assets.

## Work order
Capability ownership and overlap audit
Evidence inputs: ["C:\\Users\\ianmy\\.t3\\userdata\\attachments\\f1c845c0-2f46-4fa9-bc7e-1b148570cb53-eede21f3-13c7-4814-8c1e-dee609ffd930-md.md", "../../hexgenie-continuation-20261212/reports/HARNESS_INTEGRATION_RESULTS.md", "../../hexgenie-continuation-20261212/reports/HARNESS_OWNERSHIP_MAP.md", "ledger/overseer/isolation.json", "ledger/overseer/packets/HI-00/a1/current-owners.json", "ledger/overseer/OVERSEER.md"]

Use the existing ownership evidence to implement a compact offline reconciliation utility tools/audit_harness_owners.py as the sole tracked change. Support python -IB tools/audit_harness_owners.py test, contract, security with deterministic, reviewable stdout results for all criteria and real negative controls. No discovery outside the named sources. Read ledger/overseer/packets/HI-00/a1/current-owners.json (SHA-256 5f2137539894f1a7625abb9ddd0c1da532f25881bfe2ea0474a248eae82dfa49), ledger/overseer/packets/HI-09/a1/challengers.json (adcc489f4bf6e97476da7ddf2da544451ca4713e06b3858600b0886db8a79b97), D:/hive-work/hx-resume-20261213/acquisition/index.json (331c104f24f6f6e674db63868632a9b00eafe94bebc49ba432d85acb6c52cf25) and 24 referenced exact acquisition receipts. You may inspect the bounded existing owner inventory in D:/hive-work/hexgenie-continuation-20261212/reports/HARNESS_OWNERSHIP_MAP.md and evidence/hi-00-discovery/ownership.json there and continuity via BUILD_PLAN.md, docs/ACQUISITIONS.md and catalog/HIVE_catalog_620_flagged_v2.csv. Read only identified symbol ranges of code specified by current-owners.json and hash the exact named code files as needed. No accessing service state, model data, private memory, credentials, configs for secrets or user content. Explicitly identify duplicate work avoided for each capability (exact real implementation line spans, corresponding HIVE IDs where present, otherwise explicit unresolved binding, no invented IDs). Keep HIVE Store, Ruflo, Laya, DBOS, gateway, runner and UI ownership, distinguish source evidence vs admission. No candidate code, launches or services. Keep file compact. Include full commit SHA in result. Reconciliation is for the preflight revision, not an evergreen claim about the working tree. Retain the resolution of later legitimate changes as a distinct drift report. Verify the named preflight byte hashes now. Where appropriate read the historical file via git --no-optional-locks show of a fixed local revision for the archived symbol evidence, accounting for Windows EOL, so a later legitimate reviewed runner change is identifiable. You may also read D:/hive-work/hexgenie-continuation-20261212/evidence/resume-2043/hi-00.json, and check only file hashes of the referenced configs. No inspecting config values or user state.

## Acceptance
1. Map current file/symbol/interface owners, register receipts for existing Ruflo, Laya, runner and DBOS. Mark exact custom planned/implemented lines to avoid.
2. Reconcile all 24 target receipts to owners and capability IDs. Preserve canonical registry, ownership, loopback and hold limits.
3. Use repeatable, fail-closed offline verification; keep unknown ownership explicit.

## Scope
- **Spend:** $0 paid API. Existing approved subscription routes only (Codex, Claude). Services with unverified incremental cost stay disabled (NVIDIA API until its incremental cost is verified). Grok: unavailable. No new accounts, API keys or purchases.
- **Environment:** isolated user-level/WSL environments; pinned installs; no privileged installs; no changes to global WSL config, drivers, physical boot or partitions. No unrestricted shell delegation, public ports, telemetry or automatic publication. No pushes to any existing code repository. No production deployment. No new always-on service or startup registration (the owner-started runner is the only exception, and only while the owner runs it).
- **Protected — never delete, relocate, overwrite, reset, stash, rebase or migrate:** MOM Inc and everything it uses or may require; MOM-Postiz; OBS; LM Studio settings and models; Laya; Ruflo; VANTA; owner files; existing branches (including the dirty parent and owner branches); archives; model storage limits; the protected `D:` drive-root repository. Do not repeat D21 snapshots as integration work.
- **Licensing/legal:** no AGPL in the shipped image. No legal sign-off. Any narrow pre-existing private image grant stays within its original terms.
- **Gated by governing decisions:** physical boot, streaming HOLD lanes and owner-controlled release actions. Preserve existing boot/signing/rollback, release, licensing and security gates. Never remove or weaken acceptance tests to go faster. Never invent a new architecture.

The sole permitted writes are your specified deliverables on this task branch and an untracked result.md or checkpoint.md inside ledger/overseer/packets/HI-00/a1. Commit only the deliverables. No Git checkout, switch, worktree or clone. Never stage ledger files, logs or the result. Use the existing per-command commit identity git -c "user.name=Hive AI Overseer" -c "user.email=overseer@hive-ai.local" commit after guarding the branch. No other Git changes. Do not use a network, shell delegation, third-party code, package manager, service, model, API, privileged operation or live data. No owner or global config. Do not start the runner. You may read the specified local files and do tightly scoped file edits, read-only inspection, stdlib Python checks, git diff --check and exact-path git add and commit. Write the result only after a commit. The overseer will independently repeat your checks before and after integration. Your result is never the review. No generated PASS markers.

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
