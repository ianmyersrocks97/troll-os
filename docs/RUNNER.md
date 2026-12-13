# S0-08 work-order runner

The runner creates a fresh branch/worktree for one explicit work order, runs two
different model families, and takes its result from the verifier's fresh verdict.
It never commits, merges, pushes, publishes, or deploys. A dry-run writes nothing.

```powershell
& 'D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe' scaffold/runner/run_workorder.py --repo '<approved-exact-git-root>' --workorder '<explicit-order.md>' --lane BUILD --receipts '<outside-that-repo>' --dry-run
```

Remove `--dry-run` to run. Builder/verifier may be explicitly selected with
`--builder claude --verifier codex` or the inverse. The CLI hash must match
`scaffold/runner/lanes.yaml`; supplemental installed-version/hash evidence lives
at `evidence/s0-08-builder/cli-pins.json`. Frozen `pins.yaml` and the Python lock
were not edited by this work order. Grok is disabled because safe headless flags
and subscription auth have not been verified.

Work IDs require `HX-` and uppercase letters/digits/underscore/hyphen. Paths and
duplicate/missing IDs are rejected. The exact repository root is required;
drive-root repositories and MOM-Postiz are refused. Receipts must be outside the
main checkout. Worktrees are retained for review under its sibling
`hive-worktrees/<work-id>-<run-id>`; the runner never removes an existing tree.

The verifier must create `.hive/<work-id>.verdict.json` with exactly these keys:

```json
{"work_id":"HX-EXAMPLE","run_id":"provided-by-runner","status":"PASS","evidence":["checked paths or commands"]}
```

Status is `PASS` or `FAIL`. Missing, stale, wrong-identity, duplicate-key,
malformed or preexisting/builder-created verdicts fail, including when the CLI
exits zero. The main checkout's HEAD, status and tracked/nonignored untracked
file hashes are compared before/after. Private memory/holdout path components
and symlink/junction targets are never read by the preservation hash pass;
the receipt lists those paths and limits its byte-preservation claim accordingly.
Inherited Git environment overrides are removed from Git subprocesses, and
parent-repository fallback is refused. The runner never auto-restores a change.

Claude uses subscription auth with `--safe-mode --restricted`, Read/Edit/Write
only, no custom MCP or session persistence, and `acceptEdits`. Codex ignores user
configuration, retains command rules, is ephemeral, disables project instruction loading,
and uses `--approve-for-me`. Installed Codex 0.159.2 documents that this selects
automatic approval review **with workspace-write**. It is mutually exclusive
with explicit `--sandbox`; neither bypass nor full-access flags are used.
See [official noninteractive documentation](https://learn.chatgpt.com/docs/non-interactive-mode)
and the locally recorded CLI help for the installed flags.

Each prompt goes through stdin. API key/provider overrides and the holdout
environment are stripped from child environments; subscription auth stays with
the installed CLI. S0-07 supplies scoped telemetry environment and Codex config
arguments. Raw JSON/stderr stay local; receipts contain hashes, sizes, paths,
exit codes, model-family labels and timings, without model text or reasoning.
On Windows, a suspended child is assigned to a kill-on-close Job before resuming.
Its own tree is stopped for timeout, quota, output limit or a nightly stop gate.
No unrelated process is stopped. Native Job descendant cleanup has a real test.

Nightly runs read only explicitly `eligible: true` Markdown files in
`workorders/queue/`. That queue is initially empty. Each queued file must also
declare `work_id`, `repo`, `lane`, and the reviewed 40-hex `base_commit`; a changed
HEAD blocks it. The runner does not enqueue the S0 plan. PASS items wait for
review, two unchanged failures are not automatically repeated, and receipts
limit attempts to three. Progress/stop markers retain quota and consecutive
failure state across scheduled invocations for the same night.

Before creating a worktree, the runner saves a create-only start record under
`attempts/<work-id>/<run-id>.json`. Receipt storage must support hard links for
atomic publication. A failed start write prevents launch. The runner charges
a start and its matching final receipt once. It retains the worktree on errors
and rechecks the main checkout whenever it obtained a baseline. An unavailable
comparison blocks a preservation claim and fails the run.

A failed final receipt write falls back to a FAIL record under `recovered/`.
If that write or the queue progress write fails, the scheduler stops. On
restart it reconciles missing progress from final receipts and start records.
An unresolved start blocks automatic replay of that order until reviewed.
The runner never overwrites a conflicting receipt.

The window is 23:00–07:00 local. The runner stops on quota/rate-limit output,
two consecutive FAILs or end of window. `GetLastInputInfo` below five idle
minutes pauses immediately; an unknown activity probe fails closed. There is no
infinite polling. A short append-only `nightly-YYYY-MM-DD.md` goes into the chosen
receipt directory.

Owner D18/D17(e) authorized the current-user `hexGenieOS-Nightly` task. It was
registered and queried as Limited/Interactive, daily at 23:00, repeating every
30 minutes for eight hours, with multiple instances ignored. The action reads
the empty curated queue and writes only under this work order's evidence tree.
Registration/query are proven; no claim is made that a future trigger fired.

Validation: 25 deterministic checks pass. Real CLI runs in a new controlled Git
repository preserved main HEAD/status/file bytes in both directions. Their
actual FAIL verdicts are retained: an initial `never` policy blocked Codex tools,
one retry exposed incompatible flags, and the final smoke specification wrongly
required byte-exact LF text. Claude emitted valid CRLF text; its restricted
verifier also lacked byte inspection. This is not a passing real smoke result.
The corrected text-line specification accepts LF or CRLF and has a deterministic
test. Its real CLI rerun is **NOT_RUN due to the three-attempt cap**.
Parent arranges the independent review and any separately authorized follow-up.

After the initial handoff, parent review removed `--ignore-rules` and added the
private-path, reparse-point and Git environment guards above. Historical smoke
artifacts are retained as evidence of that earlier source revision. No additional
real CLI attempt was made; the final launch configuration remains NOT_RUN.

The follow-up environment fix uses `telemetry.environment`'s positive OS-variable
allowlist. Unknown tokens, secret/password variables, SSH agents, config overrides,
Git redirects, proxies and VERIFY paths are excluded. Normal subscription-auth
locations remain available. Fake-credential regression tests cover inheritance
and the gateway's explicit local-key exception; they make no real CLI calls.
