# Provenance: sovereign_harness (vendored copy)

| Field | Value |
|---|---|
| Source path | `D:/Repos/sovereign-llm-harness` |
| Source history | The source repo has **no commits** (`git log`: "current branch 'main' does not have any commits yet"), so there is no upstream commit to pin. |
| Copied | 2026-12-20 (vendored into `scaffold/sovereign_harness`; reviewed and fixed the same day) |
| Source file list | 63 files, excluding `__pycache__/`, `.pytest_cache/`, `.venv/`, `.git/` |
| sha256 over the sorted file list | `038e9a34832e97058c414e593204d74e2fd8787650ea48b3c171d69acd45252e` (sha256 of the sorted relative POSIX paths joined with `\n`, no trailing newline) |
| sha256 over paths + file contents | `f24a076a9fdfa2b830fa8795ebf9be345da7bdebed0d85b024b5baa990cd36b2` (per sorted path: `path\0` + sha256(file bytes), hashed in order) |
| Licence | **HOLD**: owner's own code, no licence file. The source repo has no `LICENSE*`. Do not redistribute outside HIVE until the owner adds one. |

## Local changes against the source

Added: `gateway/config.hive.json`, `tests/test_hive_profile.py`, this file.
Modified: `gateway/server.py` (no redirects, no proxy env, default `config.hive.json`), `gateway/config.py`,
`tests/test_canaries_and_hygiene.py`, `docker-compose.yml` (profile guard), `local-llm/launch_llama_server.{sh,ps1}`
(refuse unless `HIVE_ALLOW_ADHOC_MODEL_SERVER=1`), `local-llm/README.md` (HIVE note).
Not copied: `reports/junit.xml`. Removed from the copy: caches, `logs/verify_receipt.json` (a receipt produced
with `--allow-dirty` must not be reused).
