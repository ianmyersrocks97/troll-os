ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=77a106737fa7d71033119682460510c786b08e41
Review was read-only on the allowed files. I executed nothing, so the log results are the builder's evidence.

**C1 (pass).**
- The default is local-only. `X` then `W` then `V` are separate keyboard approvals (host_export.py:317-347).
- The Windows folder is a synthetic temp folder, and the checker is the single pinned PowerShell/.NET command (:94-126).
- The ZIP is created once by a create-only rename (:387).
- The checker returns five name+body hash pairs, and the host compares an exact 650-byte proof (:246).
- before-test.log shows two samples, each with 1 create, 1 launch and 1 reap.
- The Glass fixture check and .NET control agree with these proofs.

**C2 (pass).**
- The one-use W04 Grant is bound to the work, operation, destination, bytes, app pins, command and expiry (:333, :349-358).
- Each grant is checked again before and after the effect (:261-269).
- Tests refuse the missing, rebound, expired, revoked, STOP, stale, wrong-path and hardlink/alternate-stream cases (test_host_export.py:902-993).
- No personal data, network or publishing is involved.

**C3 (pass).**
- Both child processes run in a kill-on-close Job with timeouts and a reap check (host_export.py:175-226).
- The `pending.zip` stage file is kept with no target on interruption, and a restart replays with 1 launch and no duplicate effect.
- The foreign ZIP, extra file and decoy sentinel are preserved.
- A valid same-name substitute ZIP and a false proof are rejected (test_host_export.py:952-993).
- A canary secret never appears in output.
- Timings are reported honestly.

**Isolation:** the Pilot child holds no Grant authority. The parent drives the keys.

**Objections (nits):**
- The restart test still uses the same parent, as the report admits.
- The UI text "Exit removes files" (host_export.py:502) contradicts the report.
- I did not inspect the builder's own logs.