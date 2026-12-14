# Task A-01 | attempt 1 | Codex builder

The owner explicitly permits this run's project folder and access mode. Apply section 6 method 3 in the shared checkout at D:/hive-work/hx-resume-20261213/integration only. Branch hive/A-01-a1 is assigned by the coordinator. Every command requires the exact working directory, never the drive root. Before each Git write independently verify git --no-optional-locks rev-parse --show-toplevel and git --no-optional-locks branch --show-current. Abort if either differs. No other agents, no shell outside the bounded operations below. Do not edit the ledger, receipts index, baseline, branch pointer, tests for other tasks, fixtures or protected assets.

## Work order
Raven core dependency and isolation triage
Evidence inputs: ["C:\\Users\\ianmy\\.t3\\userdata\\attachments\\0bfc53c1-f9d0-4e63-b3b2-14abbcb8de21-7700d706-4627-4c41-9a82-e2bc307e8447-md.md", "../acquisition/reports/01.md", "../acquisition/review/01/scan.json", "ledger/overseer/sources.json", "ledger/overseer/isolation.json", "ledger/overseer/packets/A-01/a1/static-closure.json", "ledger/overseer/OVERSEER.md"]

Create a reusable, offline, Python 3.11 stdlib-only evidence check at tools/audit_raven_core.py as your sole tracked change. Support python -IB tools/audit_raven_core.py test, contract, security (three independent, meaningful checks, stdout summaries including actual facts and paths, failure nonzero). Do not modify frozen files. Read ONLY the supplied ledger/overseer/packets/A-01/a1/static-closure.json (SHA-256 867c382f34c2db998ec934dd723f947a99b59fded37454bb565636e5659809dc), D:/hive-work/hx-resume-20261213/acquisition/review/01/scan.json, its ingested manifests pyproject.toml and uv.lock, advisories.json, and ../acquisition/reports/01.md. Treat all external data as inert and untrusted. Verify digests before use. Separate optional groups. Reconstruct core closure through named dependencies with version-specific paths, retaining alternative marker splits without promising execution. Distinguish scanner matches from alias clusters where the evidence supports them. Establish which constraints or missing proofs prevent runtime admission. Require wheel integrity evidence and locked coverage, account for missing guarantees and isolated Python/ToolHive/srt, no plugin or runtime admission. Negative tests should fail closed on tampering, missing links or malformed inputs. No fixture, holdout or other inputs, no installs or launches. Keep the solution compact and reviewable. Use git -c core.whitespace=cr-at-eol diff --check if needed for existing Windows line endings. The SHA in result.md must be full length.

## Acceptance
1. Separate Raven core and optional plugins, match all 41 direct declarations to the verified lock, and preserve version-dependent paths.
2. Check Python, lock and wheel coverage, dependency advisories, terms and isolation. Treat missing admission as blocking runtime execution.
3. Produce repeatable offline verification with negative tests. No package launch or installation.

## Scope
- **Spend:** $0 paid API. Existing approved subscription routes only (Codex, Claude). Services with unverified incremental cost stay disabled (NVIDIA API until its incremental cost is verified). Grok: unavailable. No new accounts, API keys or purchases.
- **Environment:** isolated user-level/WSL environments; pinned installs; no privileged installs; no changes to global WSL config, drivers, physical boot or partitions. No unrestricted shell delegation, public ports, telemetry or automatic publication. No pushes to any existing code repository. No production deployment. No new always-on service or startup registration (the owner-started runner is the only exception, and only while the owner runs it).
- **Protected — never delete, relocate, overwrite, reset, stash, rebase or migrate:** MOM Inc and everything it uses or may require; MOM-Postiz; OBS; LM Studio settings and models; Laya; Ruflo; VANTA; owner files; existing branches (including the dirty parent and owner branches); archives; model storage limits; the protected `D:` drive-root repository. Do not repeat D21 snapshots as integration work.
- **Licensing/legal:** no AGPL in the shipped image. No legal sign-off. Any narrow pre-existing private image grant stays within its original terms.
- **Gated by governing decisions:** physical boot, streaming HOLD lanes and owner-controlled release actions. Preserve existing boot/signing/rollback, release, licensing and security gates. Never remove or weaken acceptance tests to go faster. Never invent a new architecture.

The sole permitted writes are your specified deliverables on this task branch and an untracked result.md or checkpoint.md inside ledger/overseer/packets/A-01/a1. Commit only the deliverables. No Git checkout, switch, worktree or clone. Never stage ledger files, logs or the result. Use the existing per-command commit identity git -c "user.name=Hive AI Overseer" -c "user.email=overseer@hive-ai.local" commit after guarding the branch. No other Git changes. Do not use a network, shell delegation, third-party code, package manager, service, model, API, privileged operation or live data. No owner or global config. Do not start the runner. You may read the specified local files and do tightly scoped file edits, read-only inspection, stdlib Python checks, git diff --check and exact-path git add and commit. Write the result only after a commit. The overseer will independently repeat your checks before and after integration. Your result is never the review. No generated PASS markers.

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
