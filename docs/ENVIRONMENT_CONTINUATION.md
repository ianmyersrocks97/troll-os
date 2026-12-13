# Shared environment correction — unmerged candidate

> **Superseded.** This report describes an earlier candidate. Its test counts,
> Linux status, code and review state apply only to that snapshot. See the
> [current REC-04 checks](ENVIRONMENT_CONSUMERS.md) for HX-NEXT-02.

Scope: REC-04, linked to S0-03/S0-07/S0-08. The original checkout and running
gateway are unchanged. S0-07's 90-minute allowance and S0-08's three real CLI
attempts remain exhausted; none of these tests invokes a subscription CLI or model.

`tools/telemetry.py:os_environment` now owns OS-name filtering. The gateway uses
that filter before setting its private runtime HOME, TEMP and PATH. Inherited
`CUDA_VISIBLE_DEVICES`, provider keys, unknown variables and runtime injection
variables are dropped. The evaluation driver's `lms` and OBS helper children use
the same OS-only filter so they cannot inherit the local gateway credential from
the in-process Inspect environment. Explicit lane/run/class telemetry stays in
the intended executor environment.

The retained small-model review FAIL is not overwritten. Its concrete unlisted
CUDA-variable issue is fixed. Its claim that a value can introduce a new variable
name was not reproduced: dictionary filtering operates on names, and subprocess
calls use argv arrays without a shell. Explicit gateway credentials remain scoped
to the gateway/Inspect consumer. This name filter is not validation of executable
paths or a replacement for an OS sandbox.

Verification: 37 synthetic checks passed on Windows (8 environment + 29 runner).
The same 8 environment checks passed on WSL Python 3.12.3 as uid 1000, including
an actual child process carrying synthetic argv, cwd and executor identity.
The full runner suite on Linux remains FAIL: two pre-existing tests use Windows
WinDLL and cmd.exe. Those errors are retained, not skipped into a Linux PASS.
Initial DrvFS Git/venv chmod failures are also retained; ext4 copies are bound to
candidate source hashes in `evidence/rec-04/ext4-command.json`.

Run the Windows fixtures from this worktree using the existing admitted runtime:

```powershell
& 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe' -B -m unittest discover -s tools/tests -v
```

Rollback is selection of the unchanged original checkout, not a file deletion or
live restart. Independent review remains BLOCKED by the Claude weekly limit;
the next reviewer must assess the full exact diff, consumer files and saved test
results. A review PASS alone does not renew S0-07/08 real-run authority.
