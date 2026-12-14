# Task W00 | attempt a2 | claude

## Goal

Live baseline. This task comes from 06_Build.md section 5 in the original owner pack, BUILD_PLAN.md and the owner release of local development holds. The original order reads

hashed inventory, evidence map, protected roots, baseline tests and exact blockers. No destructive mutation.

Use only the task branch hive/W00-a2 assigned by the coordinator. Your explicit working directory for every action is D:/hive-work/hx-resume-20261213/integration. Do not cd to or run Git in the project drive root. Verify git --no-optional-locks rev-parse --show-toplevel and git --no-optional-locks branch --show-current against the exact assigned worktree and branch before editing, and again immediately before EACH git write, including add and commit separately. Abort on mismatch. Read the root AGENTS.md and decisions/OWNER_2026-12-12.md. The active owner exception covers the current session and project, never an access change. The owner has reopened all scheduling holds for development. Do not invent an approval, claim any production activation or mark a live route or an unperformed test successful.

## Acceptance

1. Verify the hashed inventory, current checkout and branch states, evidence references and protected roots.
2. Check runtime, services, hardware, frozen run evidence and site route/feed base. Separate exact outstanding evidence gaps from measured results.
3. Exercise baseline tests and fail closed on missing, inconsistent or tampered evidence without destructive mutation.

## Assignment

a2. Failure fingerprint: C1 accepts an unrelated source key with the expected digest. a1 was rejected and never integrated. Reuse the two proposed files via git --no-optional-locks show f7cdb0214cd9efbfbfc8df5338b299e0a4e4eed5:<file> from the current task root, writing the bytes to your two assigned paths only. Keep successful coverage and use a different approach for identity and paths. Bind the exact expected source entry/key and digest together without opening external files. Use an exact report evidence map, validate the complete link set lexically before filesystem operations and ensure containment. Check actual branch and dirty state, reject false claims. Add in-memory negative controls covering every finding. Only the indicated a1 measurements are inputs. New results go under a2.

Prior review verbatim

REJECT
family=codex model=gpt-6 built_sha=f7cdb0214cd9efbfbfc8df5338b299e0a4e4eed5

C1. tools/check_live_baseline.py:65-92 authenticates the snapshot, protection files and checkout observations. However, line 80 accepts the inventory digest under any source key. Removing the HX-S0-01 entry from ledger/overseer/sources.json:21 and placing its digest under an unrelated key still satisfies the check. Verify the exact receipt path and digest together.

C2. reports/W00_BASELINE.md:26-39 matches the pinned evidence for 72 frozen files, T4, the bounded b3/b4 absence, GPU, RAM, listeners and tracked routes. VANTA, storage speed, service health and live feeds are explicitly unresolved or unmeasured.

C3. before.json:1-44 records three successful runs at this revision. Log hashes match and before-test.log records 12 rejected controls. The contract at tools/check_live_baseline.py:157-172 accepts a missing evidence link if one other link remains. Changing the integration state from dirty to clean also leaves it satisfied, contrary to reports/W00_BASELINE.md:3. Require the expected evidence paths and verify the reported branch and state. Add negative controls for these cases.

Isolation. The supplied diff is read-only in operation. However, tools/check_live_baseline.py:167-171 calls resolve().exists() on unchecked relative traversal or Windows UNC link targets. This can query paths outside the checkout. Validate links against the fixed local evidence map before filesystem access and enforce containment.


Original assignment
W00 is a read-only inventory audit. Build a reproducible, stdlib-only checker of the coordinator's current measurements and a concise report. No new machine scanner or service. The existing S0-01 snapshot and scripts informed collection. The coordinator performed the actual host and Git reads before dispatch. Only read the following supplied inputs at ledger/overseer/packets/W00/a1/:
- observed.json SHA256 645084316b38777b8e6ed63c078a8274f7a20cd08b4dbf48b8c3088b717a28e9
- host.json c5762b1b35c7011724ccf1bdf4737c8100aee457bd21a9fa65017c81123d94f8
- frozen.json ccfc11a87b00dbeaad76e57db21b95f2fea3905273d36b25dcf7a6b444f2b8e0
- orders.txt contains the exact W00 order and role.
Also read ledger/overseer/baseline.json, baseline-supplement.json, resume-I-03.json, sources.json and owner-release-20261213.json as necessary for evidence checks and gap summary. Never follow paths out of the worktree. Check hashes, link the actual measurements together, check T4 presence, 72 frozen hashes, b3/b4 absence bounded to stated paths. Report VANTA as unresolved, 615 MiB free GPU, no claim of service health from process or port, no claim of production changes. The current owner site repository is distinct from the Pages branch. Where no root feed was found report that limited observation. Link to the evidence at relative paths. Historical completion is not current proof. No raw paths from logs or private contents.

Required commands, all should exit 0 with substantive checks, print measured facts and fail nonzero on inconsistency. Use python -IB tools/check_live_baseline.py test, python -IB tools/check_live_baseline.py contract and python -IB tools/check_live_baseline.py security. Include negative controls for tampered hashes and drift on in-memory copies. No new dependencies or project probes. Keep it compact.

## Authority

- **Spend:** $0 paid API. Existing approved subscription routes only (Codex, Claude). Services with unverified incremental cost stay disabled (NVIDIA API until its incremental cost is verified). Grok: unavailable. No new accounts, API keys or purchases.
- **Environment:** isolated user-level/WSL environments; pinned installs; no privileged installs; no changes to global WSL config, drivers, physical boot or partitions. No unrestricted shell delegation, public ports, telemetry or automatic publication. No pushes to any existing code repository. No production deployment. No new always-on service or startup registration (the owner-started runner is the only exception, and only while the owner runs it).
- **Protected — never delete, relocate, overwrite, reset, stash, rebase or migrate:** MOM Inc and everything it uses or may require; MOM-Postiz; OBS; LM Studio settings and models; Laya; Ruflo; VANTA; owner files; existing branches (including the dirty parent and owner branches); archives; model storage limits; the protected `D:` drive-root repository. Do not repeat D21 snapshots as integration work.
- **Licensing/legal:** no AGPL in the shipped image. No legal sign-off. Any narrow pre-existing private image grant stays within its original terms.
- **Gated by governing decisions:** physical boot, streaming HOLD lanes and owner-controlled release actions. Preserve existing boot/signing/rollback, release, licensing and security gates. Never remove or weaken acceptance tests to go faster. Never invent a new architecture.

Use only narrowly bounded file reads from this worktree for this task, edits of the specified deliverables, scoped Windows PowerShell operations, read-only Git queries at this exact root, stdlib Python 3.11 checks as specified, and exact-path add and commit on your task branch. No separate checkout, worktree, clone, branch change, credential or holdout access, external commands beyond this scope, shell delegation, other agents, installation, service, network or model invocation. Never run any downloaded code. Do not read the queue, other workers' transcripts or any other packets except for inputs explicitly listed in the assignment. No global config or permissions change, no push, reset, stash, clean, rebase, amend or bypass flags. Keep all raw data and logs out of Git. Use synthetic negative controls, no modifying source evidence. Reuse existing artifacts where possible and keep the code short and reviewable. Avoid excessive generic abstraction or unrequested features.

## File ownership and checks

Only these paths may be edited and committed on the task branch: tools/check_live_baseline.py, reports/W00_BASELINE.md. Your own untracked builder-*.log, result.md or checkpoint.md may be created only under ledger/overseer/packets/W00/a2. No other ledger writes. Read-only inputs in that packet belong to the coordinator. Temporary test files, if necessary, must stay inside that packet under a new temporary directory. Commit only the listed files after successful commands. Use git -c core.whitespace=cr-at-eol diff --cached --check and verify exact staged files before committing. For the commit use git -c "user.name=Hive AI Overseer" -c "user.email=overseer@hive-ai.local" commit -m "..." -- <exact file paths>. The credential-free per-command identity is the ongoing local integration convention. No changing the configured Git identity. Never switch branches. Leave your branch clean.

## Return

Write result.md after commit in ledger/overseer/packets/W00/a2, 600 tokens maximum. Include status BUILT | FAILED | CHECKPOINT | BLOCKED, branch and full commit SHA, changed files, commands with exits and log paths, each criterion mapped to evidence, failure class if applicable, actual token counters, wall time and peak RAM/VRAM or unknown where unavailable. No reasoning transcripts. At 60% context or turn limit commit WIP on your task branch, record checkpoint.md with remaining work and exact next step. Report a concise result. The overseer repeats checks independently and arranges fresh review by a different model family. Stop if a STOP file appears.
