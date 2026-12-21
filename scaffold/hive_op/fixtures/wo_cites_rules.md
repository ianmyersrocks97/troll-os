work_id: HX-FIXTURE-RULES
title: HIVE-OP cited-rule fixture (translator test only)
lane: BUILD

## Objective
Write `.hive/rules.txt`. Follow Read-only first and Preserve MOM assets from AGENTS.md.
Never fabricate a result. No merge or push, even after PASS.

## Verifier
Check `.hive/rules.txt` exists. Write the verdict file.

## Owner amendment (2026-12-12)
`decisions/OWNER_2026-12-12.md` controls. D21 snapshot HEADs are the worktree bases.
