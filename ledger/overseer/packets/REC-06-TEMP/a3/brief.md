# Task REC-06-TEMP | attempt a3 | codex

## Goal

Isolate image gate scratch and protect existing evidence. Use the existing S0-09 order, BUILD_PLAN.md and the owner release of local development holds. The original order reads

['Extend the frozen image gate to isolate scratch and export storage per invocation. Never reuse or recursively remove an existing evidence directory, caller temp tree or other invocation. Clean owned scratch on success and error.', 'Retain all three independent SBOM licence checks, hard failure precedence, unknown-licence refusal and secret scan. Fail closed on container creation, export or scanner failure. Preserve caller exit and output contracts without publishing.', 'Exercise the actual Bash script in a disposable fixture with fake tools only, including existing sentinel files, repeated/parallel invocations, injected failures, malformed release IDs and cleanup. No external effects or changes to the historical image.']

Use only the task branch hive/REC-06-TEMP-a3 assigned by the coordinator. Your explicit working directory for every action is D:/hive-work/hx-resume-20261213/integration. Do not cd to or run Git in the project drive root. Verify git --no-optional-locks rev-parse --show-toplevel and git --no-optional-locks branch --show-current against the exact assigned worktree and branch before editing, and again immediately before EACH git write, including add and commit separately. Abort on mismatch. Read the root AGENTS.md and decisions/OWNER_2026-12-12.md. The active owner exception covers the current session and project, never an access change. The owner has reopened all scheduling holds for development. Do not invent an approval, claim any production activation or mark a live route or an unperformed test successful.

## Acceptance

1. Extend the frozen image gate to isolate scratch and export storage per invocation. Never reuse or recursively remove an existing evidence directory, caller temp tree or other invocation. Clean owned scratch on success and error.
2. Retain all three independent SBOM licence checks, hard failure precedence, unknown-licence refusal and secret scan. Fail closed on container creation, export or scanner failure. Preserve caller exit and output contracts without publishing.
3. Exercise the actual Bash script in a disposable fixture with fake tools only, including existing sentinel files, repeated/parallel invocations, injected failures, malformed release IDs and cleanup. No external effects or changes to the historical image.

## Assignment

a3. Codex takes over from Claude because the coordinator verified an additional failure on the dedicated WSL host after an otherwise successful candidate. The narrow fix is to correct setup of executable fake tools and the script copy under Windows-mounted Linux. Do not refactor the accepted image gate. Reuse all THREE proposed files by git --no-optional-locks show 51315de5066b664b5ce5dd24986527eb26dc2da0:<path> redirecting exact bytes in Python. Only edit the test harness for portability. No previous commit is merged. Reuse the gate and .gitattributes byte-identically. Use the a3 packet directory instead of a2 for all your logs and temporary fixtures. No new test count requirement beyond preserving every existing test. Existing PASS for the 16 groups on Git Bash, real WSL had 15 of 16 failures during setup.

Failure fingerprint: PermissionError errno 1 setting 0755 on a newly created file under /mnt/d/... on WSL. The filesystem creates files mode 100777 owned by UID 0 but executable for the active UID 1000, which cannot chmod them. Under POSIX only change a newly created fixture mode if it lacks required execute access, then fail closed if still missing and always verify fake command identity. Leave all negative controls and script checks intact. No skipping on WSL or intercepting the interpreter. The coordinator will exercise the dedicated WSL host separately, not you. Consider path lengths, CRLF and symlink refusal. Your 3 required commands are python -IB os-image/tests/test_image_gate_temp.py test, contract and security individually on this Windows host. Use the exact Git Bash fixture guard and only fake image tools. Code inspections and offline shell fixture are authorized. Never launch the real image tools. Do not change any existing file modes or protected paths. Ensure Git mode 100755 on the newly staged script via guarded git add --chmod=+x -- os-image/scripts/image_gates.sh, other two exact paths via separate guarded add. Verify git ls-files --stage then guarded git commit staged files with per-command identity without pathspec if needed to preserve executable mode. Do not change branch. Source evidence a1/original-image-gates.txt and a1/caller-evidence.json and a2/posix-before.log are allowed.

Independent review verbatim

ACCEPT
family=codex model=gpt-6 built_sha=51315de5066b664b5ce5dd24986527eb26dc2da0

Independent static review of REC-06-TEMP a2. I verified the frozen script and the five before logs and supplemental WSL log against their recorded SHA-256 hashes. I did not execute the candidate.

## Blocking findings

None within the three criteria. The prior ownership and fixture failures are addressed.

1. **Scratch and evidence ownership.** Lines 11–30 validate the release token before writes, allocate separate fresh directories for scratch and reports, and install EXIT cleanup before allocation. TMPDIR and the export stay under owned scratch. Cleanup removes that directory and any unfinished report directory, preserving completed reports, prior evidence and caller temp files. The logs cover sentinels, repeat calls for one release, parallel calls with distinct scratch paths, tool errors and TERM during export. This supports the recorded workflow’s second gate invocation.

2. **Gate and caller behavior.** Lines 31–46 produce three fresh SBOMs and check each independently. The original precedence expression remains intact. Five recorded Bash cases and the fixture matrix confirm hard failure 1 wins over unknown licence 2 in either order. Lines 47–62 set cid only after successful creation and validation of a full lowercase hex ID. Independent injections show failed creates exiting 71 without export or removal even for hex stdout, malformed successful output refused, and persistent removal failure exiting 57 after two attempts. Failed or empty exports, missing reports and scanner errors prevent success. Report basenames and stdout summary remain intact. The new directory is reported on stderr. No publication step appears.

3. **Offline isolation.** The harness copies the actual script, sets executable modes on the copy and fakes, limits the environment, and checks executable identity for Syft, Python and Podman before launch. Misrouting and malformed-ID tests cover the previous false-positive risk. All 16 Git Bash checks passed. Git records the gate as executable with LF attributes.

## Optional limitations

The supplemental WSL run failed 15 of 16 checks. On the mounted D drive, UID 1000 could not chmod the script copy. All fixture tests stopped before launch. This limits portability but leaves the recorded Git Bash evidence and isolation intact. For WSL, use a permission-capable filesystem or skip chmod for files already executable, retaining identity checks.

Correct line 8 to describe normalized licence and scanner exits and reports retained after completed negative checks. The offline evidence establishes scoped readiness only. Real image contents, host tool behavior and publication remain unverified.

No live system or production integration. No gate changes. Use Git for Windows Bash C:/Program Files/Git/bin/bash.exe (hash checked by the existing fixture), no profile or rc files, only through the controlled synthetic Python tests with allowed fake tools. No manual Bash use or worktree switches. Avoid inspecting any other task packet.

## Authority

- **Spend:** $0 paid API. Existing approved subscription routes only (Codex, Claude). Services with unverified incremental cost stay disabled (NVIDIA API until its incremental cost is verified). Grok: unavailable. No new accounts, API keys or purchases.
- **Environment:** isolated user-level/WSL environments; pinned installs; no privileged installs; no changes to global WSL config, drivers, physical boot or partitions. No unrestricted shell delegation, public ports, telemetry or automatic publication. No pushes to any existing code repository. No production deployment. No new always-on service or startup registration (the owner-started runner is the only exception, and only while the owner runs it).
- **Protected — never delete, relocate, overwrite, reset, stash, rebase or migrate:** MOM Inc and everything it uses or may require; MOM-Postiz; OBS; LM Studio settings and models; Laya; Ruflo; VANTA; owner files; existing branches (including the dirty parent and owner branches); archives; model storage limits; the protected `D:` drive-root repository. Do not repeat D21 snapshots as integration work.
- **Licensing/legal:** no AGPL in the shipped image. No legal sign-off. Any narrow pre-existing private image grant stays within its original terms.
- **Gated by governing decisions:** physical boot, streaming HOLD lanes and owner-controlled release actions. Preserve existing boot/signing/rollback, release, licensing and security gates. Never remove or weaken acceptance tests to go faster. Never invent a new architecture.

Use only narrowly bounded file reads from this worktree for this task, edits of the specified deliverables, scoped Windows PowerShell operations, read-only Git queries at this exact root, stdlib Python 3.11 checks as specified, and exact-path add and commit on your task branch. No separate checkout, worktree, clone, branch change, credential or holdout access, external commands beyond this scope, shell delegation, other agents, installation, service, network or model invocation. Never run any downloaded code. Do not read the queue, other workers' transcripts or any other packets except for inputs explicitly listed in the assignment. No global config or permissions change, no push, reset, stash, clean, rebase, amend or bypass flags. Keep all raw data and logs out of Git. Use synthetic negative controls, no modifying source evidence. Reuse existing artifacts where possible and keep the code short and reviewable. Avoid excessive generic abstraction or unrequested features.

## File ownership and checks

Only these paths may be edited and committed on the task branch: os-image/scripts/image_gates.sh, os-image/tests/test_image_gate_temp.py, os-image/.gitattributes. Your own untracked builder-*.log, result.md or checkpoint.md may be created only under ledger/overseer/packets/REC-06-TEMP/a3. No other ledger writes. Read-only inputs in that packet belong to the coordinator. Temporary test files, if necessary, must stay inside that packet under a new temporary directory. Commit only the listed files after successful commands. Use git -c core.whitespace=cr-at-eol diff --cached --check and verify exact staged files before committing. For the commit use git -c "user.name=Hive AI Overseer" -c "user.email=overseer@hive-ai.local" commit -m "..." -- <exact file paths>. The credential-free per-command identity is the ongoing local integration convention. No changing the configured Git identity. Never switch branches. Leave your branch clean.

## Return

Write result.md after commit in ledger/overseer/packets/REC-06-TEMP/a3, 600 tokens maximum. Include status BUILT | FAILED | CHECKPOINT | BLOCKED, branch and full commit SHA, changed files, commands with exits and log paths, each criterion mapped to evidence, failure class if applicable, actual token counters, wall time and peak RAM/VRAM or unknown where unavailable. No reasoning transcripts. At 60% context or turn limit commit WIP on your task branch, record checkpoint.md with remaining work and exact next step. Report a concise result. The overseer repeats checks independently and arranges fresh review by a different model family. Stop if a STOP file appears.
