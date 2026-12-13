# REC-04 • Shared child environment follow-up

Unmerged BUILD candidate for S0-03, S0-07 and S0-08. The retained [review failure](D:/Plans/hexGenieOS/evidence/environment-local-verifier-r2/verdict.json) still requires a different-family recheck. The candidate has no deployment or queue activation.

The shared OS-only filter now covers the runner's Git helper, gateway measurement children (`lms` and `nvidia-smi`), the launcher shutdown helper, and both Collector validation and launch. The gateway puts TMPDIR alongside its private TMP and TEMP. Git receives one explicit parent directory ceiling. Executor tags and the explicit gateway key stay with their intended consumers. The filter accepts trusted OS path values. It cannot establish executable identity or sandbox an untrusted host profile.

## HX-NEXT-02 repair checks, December 13, 2026

The gateway, swap and signing children drop HOMEDRIVE and HOMEPATH, including
mixed-case names, before setting the private runtime profile. A failed Collector
startup kills its own child if still running and waits for it, even on a
readiness timeout, interrupt or evidence write error. [Runner](RUNNER.md)
describes the durable attempt records and restart behavior. This scope excludes
the durable route helpers and ledger reconciliation.

Both Windows Python 3.11.9 and the dedicated hexgenie WSL Python 3.12.3
(ext4, uid 1000) passed 12 environment and 40 runner tests with no skips.
Each run used fresh copies of the reviewed inputs and synthetic repositories.
The gateway and Collector interfaces were mocked. Real synthetic children
exercised argument passing, working directories and process-tree cleanup.
No live queue, service, subscription CLI, model or holdout ran.

The REC-04 evidence directory contains the reproduction, run.py and the
check2-windows and check2-linux manifests and logs. To repeat the suites on
an isolated copy with the admitted Python and PyYAML, run these commands
from its root. The tests create temporary Git repositories under that copy.

```text
python -IB -m unittest discover -s tools/tests -p test_environment.py -v
python -IB -m unittest discover -s tools/tests -p test_runner.py -v
```

A fresh independent review is pending. Existing live-run limits still apply.
