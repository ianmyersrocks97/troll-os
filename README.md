# HIVE build plan v2: handoff package

## Start here
1. **Owner:** read `BUILD_PLAN.md` §1 (16 ranked changes) and answer `decisions/D12–D18`. Agents use the recommended default until you answer, and only the named step waits.
2. **Repo:** copy `AGENTS.md`, `CLAUDE.md`, `docs/`, `decisions/`, `catalog/`, `scaffold/` and `workorders/` to the HIVE repo root. Put the original pack in `pack/`.
3. **Agents:** hand each one `AGENTS.md` plus one work order. Order: `S0-01` first, then `S0-02`, `S0-04` and `S0-09` in parallel, then the rest per `BUILD_PLAN.md` §3.

## What's in here
| Path | What |
|---|---|
| `BUILD_PLAN.md` | ranked refinements, conflict register (K1–K16), one sequence S0-01…S0-09 → W00–W27, merged model order, X01–X33 intake, decisions |
| `AGENTS.md` / `CLAUDE.md` | v2 rules: supply-chain pins, executor classes A/B, budgets, lanes, IDs, receipt |
| `workorders/S0-01…S0-09.md` | Slice 0, each with objective, steps, verifier acceptance and BLOCKED conditions |
| `decisions/D12–D18.md` | owner questions with recommended defaults |
| `docs/ACQUISITIONS.md` | adopt-vs-build table with pin status and first test |
| `catalog/` | 620-row catalog v2 (26 rows changed) + CHANGES.md with a provisional resource-tag legend |
| `scaffold/` | starter code (below) |

## Scaffold: what was tested and what wasn't
| File | Status |
|---|---|
| `scripts/baseline_snapshot.py` | **tested** (Linux): scanned repos/frozen dirs byte-identical; refuses to write inside a scanned root. Windows paths written but not run. |
| `evals/hive_sql/` (`sqlcheck.py`, `build_fixtures.py`, `task.py`, `test_harness.py`) | **tested** with Inspect AI 0.3.297: oracle 100%; writes, prose, wrong SELECT, runaway CTE, ATTACH 0%; DB unchanged. The real-model run is NOT_RUN. |
| `durable/hive_pipeline.py` + `test_crash_resume.sh` | **tested** with DBOS 3.7.0 on SQLite: `kill -9` during execute → resume reruns only execute/verify/store; one receipt; same-id restart is a no-op. |
| `runner/run_workorder.py` + `lanes.yaml` | **dry-run tested**: worktree created, main checkout unchanged, same-family pair refused. The CLI flags in `lanes.yaml` are unverified (S0-08). |
| `config/litellm.config.yaml`, `config/llama-swap.yaml` | YAML-valid only; **not run** (S0-03). |

Nothing here touched your workstation, repos, LM Studio or OBS.

## License

Dual-licensed under your choice of the [MIT License](LICENSE-MIT) or the [Apache License, Version 2.0](LICENSE-APACHE).

This dual license applies to original code in this repository. Vendored and third-party components retain their respective upstream licenses and notices — including `scaffold/interface/genesis/vendor/coach-portal`, which is governed by its [NOTICE.md](scaffold/interface/genesis/vendor/coach-portal/NOTICE.md) and its upstream AGPL-3.0 / owner-exception notices.
