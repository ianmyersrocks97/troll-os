# Task W01-ROOT a1 | codex | Refresh W01 measurement for the scoped ledger reader

Use only the task branch hive/W01-ROOT-a1 assigned by the coordinator. Your explicit working directory for every action is D:/hive-work/hx-resume-20261213/integration. Do not cd to or run Git in the project drive root. Verify git --no-optional-locks rev-parse --show-toplevel and git --no-optional-locks branch --show-current against the exact assigned worktree and branch before editing, and again immediately before EACH git write, including add and commit separately. Abort on mismatch. Read the root AGENTS.md and decisions/OWNER_2026-12-12.md. The active owner exception covers the current session and project, never an access change. The owner has reopened all scheduling holds for development. Do not invent an approval, claim any production activation or mark a live route or an unperformed test successful.

## Acceptance

1. Use the independent source capture tied to the reviewed REC-05-ROOT change only. Verify exact historical evidence and all runner anchor hashes.
2. Retain all contracts and authority. Only the provenance text, continuation heading, capture link and required three constants may change. No code behavior, symbol range or control changes.
3. Pass all W01 controls and byte checks against the reviewed runner. No unrelated changes, activation, live service, CLI or owner data.

## Assignment

Verification only, after the reviewed private collector reader change. Read reports/W01_OWNERSHIP.md, tools/check_ownership_map.py and the following inert captures. Compare the prior ledger/overseer/packets/W01-FLUSH/a1/verified-symbols.json (e2cdaecbd8ed4825be9f0ba2e8168554bfde5df54bcf0d36f94b9925c731b8d4) to the coordinator's fresh ledger/overseer/packets/W01-ROOT/a1/verified-symbols.json in this packet. The only changes permitted are provenance (scope, utc, previous_sha256, continuation head) and the full-file digest of scaffold/runner/run_workorder.py. Require all symbol content, locations and ownership unchanged. Compare the reviewed commit ID with ledger/overseer/packets/REC-05-ROOT/a3/integration.json. Recheck all seven existing continuation sources in the capture via the real validator. No inspection of HIVE sources or any other checkout.

Use the existing tools/check_ownership_map.py. Update only PACKET, PIN and REPORT string constants. All source, range and prose checks and existing negative controls must remain intact. Update reports/W01_OWNERSHIP.md continuation heading with reviewed head, current provenance and capture link, retaining original W01 and W01-FLUSH links. Preserve decisions, rows, symbols, line numbers and all historical records. No alternate validator. Block on unexpected changes. Keep the changes focused. No production code, activation, external source, networking, packages, scripts from evidence or live tools. Execute only the listed tests from the guarded checkout on the current files. Coordinator independently compares checker AST, report rows and captures to the reviewed base.

Run at this worktree root and store separate builder-<name>.log files. All must exit zero.
test  python -IB tools/check_ownership_map.py test
contract  python -IB tools/check_ownership_map.py contract
security  python -IB tools/check_ownership_map.py security

## Authority

- **Spend:** $0 paid API. Existing approved subscription routes only (Codex, Claude). Services with unverified incremental cost stay disabled (NVIDIA API until its incremental cost is verified). Grok: unavailable. No new accounts, API keys or purchases.
- **Environment:** isolated user-level/WSL environments; pinned installs; no privileged installs; no changes to global WSL config, drivers, physical boot or partitions. No unrestricted shell delegation, public ports, telemetry or automatic publication. No pushes to any existing code repository. No production deployment. No new always-on service or startup registration (the owner-started runner is the only exception, and only while the owner runs it).
- **Protected — never delete, relocate, overwrite, reset, stash, rebase or migrate:** MOM Inc and everything it uses or may require; MOM-Postiz; OBS; LM Studio settings and models; Laya; Ruflo; VANTA; owner files; existing branches (including the dirty parent and owner branches); archives; model storage limits; the protected `D:` drive-root repository. Do not repeat D21 snapshots as integration work.
- **Licensing/legal:** no AGPL in the shipped image. No legal sign-off. Any narrow pre-existing private image grant stays within its original terms.
- **Gated by governing decisions:** physical boot, streaming HOLD lanes and owner-controlled release actions. Preserve existing boot/signing/rollback, release, licensing and security gates. Never remove or weaken acceptance tests to go faster. Never invent a new architecture.

Use only narrowly bounded file reads from this worktree for this task, edits of the specified deliverables, scoped Windows PowerShell operations, read-only Git queries at this exact root, stdlib Python 3.11 checks or the specified Python 3.12 in the dedicated WSL distro when listed in the assignment, and exact-path add and commit on your task branch. No separate checkout, worktree, clone, branch change, credential or holdout access, external commands beyond this scope, shell delegation, other agents, installation, service, network or model invocation. Never run any downloaded code. Do not read the queue, other workers' transcripts or any other packets except for inputs explicitly listed in the assignment. No global config or permissions change, no push, reset, stash, clean, rebase, amend or bypass flags. Keep all raw data and logs out of Git. Use synthetic negative controls, no modifying source evidence. Reuse existing artifacts where possible and keep the code short and reviewable. Avoid excessive generic abstraction or unrequested features.

## File ownership and checks

Only these paths may be edited and committed on the task branch: tools/check_ownership_map.py, reports/W01_OWNERSHIP.md. Your own untracked builder-*.log, result.md or checkpoint.md may be created only under ledger/overseer/packets/W01-ROOT/a1. No other ledger writes. Read-only inputs in that packet belong to the coordinator. Temporary test files, if necessary, must stay inside that packet under a new temporary directory. Commit only the listed files after successful commands. Use git -c core.whitespace=cr-at-eol diff --cached --check and verify exact staged files before committing. For the commit use git -c "user.name=Hive AI Overseer" -c "user.email=overseer@hive-ai.local" commit -m "..." -- <exact file paths>. The credential-free per-command identity is the ongoing local integration convention. No changing the configured Git identity. Never switch branches. Leave your branch clean.

## Return

Write result.md after commit in ledger/overseer/packets/W01-ROOT/a1, 600 tokens maximum. Include status BUILT | FAILED | CHECKPOINT | BLOCKED, branch and full commit SHA, changed files, commands with exits and log paths, each criterion mapped to evidence, failure class if applicable, actual token counters, wall time and peak RAM/VRAM or unknown where unavailable. No reasoning transcripts. At 60% context or turn limit commit WIP on your task branch, record checkpoint.md with remaining work and exact next step. Report a concise result. The overseer repeats checks independently and arranges fresh review by a different model family. Stop if a STOP file appears.
