# VERIFY-owned S0-04 suites

These scorer and fixture files belong to VERIFY. Future model-builder lanes must
not edit them, read the external holdout, or receive `HIVE_HOLDOUT_DIR`.

The authoritative source is `D:/Plans/hexGenieOS`. This work creates no user-code
repository branch or deployment. Parent commits the reviewed VERIFY files and
records authorship; no builder git write is performed here.

Use the S0-02 hash-installed runtime:

```powershell
$env:TIKTOKEN_CACHE_DIR='D:/Plans/hexGenieOS/runtime/tiktoken-cache'
& 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe' evals/hive_sql/test_harness.py
& 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe' evals/hive_sql/test_harness.py --with-mockllm
& 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe' evals/hive_extract/test_harness.py
& 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe' evals/hive_repair/test_harness.py
```

SQL and extraction self-tests use real Inspect Tasks, deterministic solvers and
scorers. `mockllm` is only an offline harness stand-in: no inference route, model
quality or gateway receives a PASS. Its tokenizer is hash-pinned by S0-02.

Repair's default self-test explicitly tests patch parsing, pure-function syntax,
trusted fixture bugs/fixes, and real Inspect **structure** tasks. It does not run
model-provided code on the host. The production scorer uses Inspect Docker,
restores trusted public/hidden tests, proves the original fails, and checks that
the patched package passes both suites. Only source `module.py` can change.

Full repair execution requires an authorized running Docker engine and the
S0-02-admitted digest in `hive_repair/compose.yaml`. After that prerequisite,
run its harness with `--with-docker`. The initial host has a Docker client but
no running engine; Docker Desktop was not started. The image admission means
zero Critical findings at scan, not zero vulnerabilities at every severity.

The new external holdout is at
`C:/ProgramData/hive/holdout/hexGenieOS-20261212-r2`. Do not open it from builder
tasks. Public evidence contains only paths, SHA-256s and canary hashes. Counts:
SQL 16 dev / 8 holdout (33.3%); repair 14 / 6 (30%); extraction 14 / 6 (30%).
Every sealed file, including SQL's SQLite database, has a random 32-hex canary.
Canary fields and SQLite's seal table never enter task samples or schema prompts.

Only an independent VERIFY reviewer should set `HIVE_HOLDOUT_DIR` to that root
and use `--split holdout`. Keep Inspect holdout logs outside code at
`C:/ProgramData/hive/verify-evidence/hexGenieOS-20261212-r2`. Read the separately
stored `VERIFY_INSTRUCTIONS.json` in the holdout root; never copy its contents into a builder
transcript. No separate Windows VERIFY identity is currently supplied; all
agents share Ian's account, so process-level environment scoping is not an
enforced boundary between agents. Report that limitation.

Run `evals/verify_seals.py --holdout-root <external-root> --manifest
evidence/s0-04-fix-builder/holdout-hashes-r2.json --scan-root <builder-worktree>`.
It reports counts and leak paths, never canary text. Its bounded filesystem
scan does not cover git objects or conversation transcripts: the independent
reviewer must scan relevant commit contents and authorized task transcripts.

Fixture materialization is create-only. Never rerun `evals/build_fixtures.py`
against an existing holdout or dev fixture tree. The original scaffold remains
unchanged; SQL's copied checker now requires the exact `REFUSE` token.

The r2 root supersedes the exposed SQL holdout. SQL was freshly authored in the
VERIFY-private evidence area; all four tables have new rows. Extraction and
repair are byte-identical copies of their clean sealed files. The old FAIL
receipt and manifests remain historical; the task-generated exposed recipe was
relocated with hash preservation outside the worktree. Use only the r2 manifest
for active seal checks. ACLs permit the current SID and SYSTEM; this is a role
boundary and does not isolate agents that share the same Windows account.
