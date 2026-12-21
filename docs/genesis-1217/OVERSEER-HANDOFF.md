# Overseer handoff: sovereign harness lane (HX-SOVEREIGN-HARNESS-1220)

Worktree `D:\hive-work\hx-sovereign-harness`, branch `hx/sovereign-harness-1220`, base `bca59aa`.
Read `SOVEREIGN-HARNESS.md` for what the harness is; this file says how the lane is run.

## Roles

- **Overseer** stays the overseer. It routes, gates and records. It does not write code in this worktree.
- **Builder**: claudeAgent, Claude Opus 5.5. Implements and verifies.
- **Repairs**: Nemotron. Any later fix to this lane goes to Nemotron first.
- **Reviewer**: ChatGPT / Codex (different model family) reviews the diff before any commit.
- **One writer** on this worktree at a time. Do not run two builders here.

## Fixed seats

| Seat | Address | Rule |
| --- | --- | --- |
| llama-swap | `127.0.0.1:8080` | keep |
| Strata | `127.0.0.1:8081` | keep |
| Harness gateway | `127.0.0.1:8787` | loopback only, `config.hive.json` |
| LiteLLM | `:4000` | retired; do not bring back |
| Paid egress | n/a | parked (`egress.allow_remote_upstreams: false`) |

## Hard limits

- No push, no deploy, no live page change (mominc.online), no paid keys, no model downloads.
- No git config changes (no `user.name` / `user.email`, local or global).
- Do not edit `decisions/` or `OWNER_SETTINGS.md`.
- Do not edit the other worktrees (`hx-f21-w1`, `unified-v3`, `genesis-1217`) or the source repos
  (`D:\Repos\hive-ai`, `D:\Repos\sovereign-llm-harness`).

## Gates

- A missing review is **NOT_RUN**, never PASS. The receipt keeps `verifier: null` until Codex has reviewed.
- Commit only after a Codex **PASS**, and only if a git identity already works without changing git config
  (`git var GIT_COMMITTER_IDENT` succeeds). Otherwise leave the tree dirty and record the blocker.

## State

Receipt: `receipts/HX-SOVEREIGN-HARNESS-1220.json` (builder results, blockers, next action).
