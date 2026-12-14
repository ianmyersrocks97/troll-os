ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=311fe8ee7081888419eeab37831567a21d3d42b3
Static review of tools/ledger_rollup.py and tools/test_ledger_rollup.py at the built SHA. Candidate code not executed. Repo and branch verified: hx/next03-20261213.

C1 attribution/semantics: PASS.
- Class comes from record or resource, and a disagreement is dropped (ledger_rollup.py:83-85). Non-A/B classes are dropped too.
- Gateway work and run IDs use presence-based precedence. An invalid litellm value skips the event, with no fallthrough (rollup:~113-118).
- Codex spans keep cache already included. Claude api_request events add input, cache_read and cache_creation, and an invalid counter skips the event.
- Class A paid_usd stays null with its reason (usage block, ~line 178).
- Run filtering is applied in matches.
C2 replay/privacy: PASS.
- Dedup key excludes class and work/run, so a replay that changes either is still seen (~149-163).
- An in-scope record conflicts with any differing record of the same key in either order. Any pair that includes an in-scope record fails closed, so the result does not depend on order or file. Only conflicts wholly outside the requested scope are ignored, which is intended.
- The CLI raises ReplayConflict and exits via ap.error before output or --out, so no total is emitted.
- Diagnostics are fixed strings. Values must match an identifier regex, and parse errors use "from None". No payload text reaches output.
- NVML windows are validated and sorted. Overlapping or invalid windows give null with a reason. Wall minutes are kept when only gpu_minutes is invalid.
C3 tests/gaps: PASS.
- test_ledger_rollup.py covers positive, missing, malformed, mixed, replay (six conflicts in both file orders, through both the CLI and the library) and privacy canary cases.
- The CLI runs from a temp tree with a copied script, so the real ledger/gpu is not read.
- docs/TELEMETRY.md keeps the historical Class A gap. The diff changes no live S0-07 or S0-08 gate.
Non-blocking notes:
- Claude identity includes timeUnixNano (inherited). A replay with an altered timestamp counts twice.
- Any unparsable GPU file in ledger/gpu aborts a Class B rollup. That is fail-closed, not a leak.
Security/isolation: no network, no writes besides --out, no secrets handled.
