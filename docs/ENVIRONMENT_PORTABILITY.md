# REC-04 / REC-05 synthetic runner checks

> **Superseded.** This report describes an earlier candidate. Its test counts,
> Linux status, code and review state apply only to that snapshot. See the
> [current REC-04 checks](ENVIRONMENT_CONSUMERS.md) for HX-NEXT-02.

On December 12, 2026 (Pacific), the same 8 environment and 29 runner tests
succeeded on Windows Python 3.11.9 and dedicated hexgenie WSL Python 3.12.3
(ext4, uid 1000). No skips. This extends the existing runner tests. The
runner and its process control code are unchanged. The earlier Linux errors
in `evidence/rec-04/ext4.stderr` remain available for comparison.

- A real Windows junction or Linux directory symlink points outside a test
  folder. A synthetic Git listing includes a nested path through it. The
  snapshot must classify the path as protected and never call the file hasher.
- A sleeping grandchild writes its own PID before the runner times out. The
  test allows two seconds to confirm exit via a Windows process handle or
  Linux pidfd. A process already gone also satisfies the check. The Linux
  target needs pidfd support to distinguish exit from delayed reaping.

Run from the candidate worktree root. Each invocation creates new evidence.

```powershell
& 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe' -I -B evidence/rec-04/portability/run_fixtures.py
wsl.exe -d hexgenie -u hexgenie -- /usr/bin/python3 -I -B /mnt/d/hive-work/hexgenie-continuation-20261212/environment/evidence/rec-04/portability/run_fixtures.py
```

The helper runs only the two synthetic suites. The Linux copy contains the
eight inputs listed in the run manifest and creates its own test artifacts.
See `evidence/rec-04/portability/summary.json` for the exact records and hashes.
This is unmerged BUILD evidence. Independent review remains blocked by Claude
quota. The real S0-07 time limit and S0-08 attempt limit remain exhausted.
