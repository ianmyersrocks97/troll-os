# BUILT | W03-HOST a1

Branch `hive/W03-HOST-a1`, commit `ed904aa8847343afa566aaeaff27e37cbb95a2c7`.
EXTEND. Only `scaffold/durable/extract_host.py`, `scaffold/durable/test_extract_host.py` and `reports/W03_HOST.md`. Scoped diff check passed. Worktree clean.

Ran `wsl.exe --distribution hexgenie --user hexgenie --cd /mnt/d/hive-work/hx-resume-20261213/integration --exec /usr/bin/python3 -IB scaffold/durable/test_extract_host.py MODE`. Logs alongside this result.

* `test` exit 0, `builder-test.log`, 3 checks.
* `contract` exit 0, `builder-contract.log`, 4 checks.
* `security` exit 0, `builder-security.log`, 6 checks.

1. Security proves real UID 1000 Landlock denials before document-only transfer, exact argv and locale, isolated descriptors and unchanged verifier bytes. Write-open probe used only a disposable sentinel.
2. Test and contract prove exact Unicode extraction, real scorer rejection at another valid quote, injected malformed JSON, one-child replay, fresh binding checks against changed inputs, result, target and key. No receipt or Store effects.
3. Contract and security cover size limits, indirect path refusal, bad startup, missing restrictions via test controls, STOP simulation, real stopped-child timeout and cancellation, cleanup and descriptor checks.

No failure class. Synthetic development only. Holdouts, models and live integration NOT_RUN. Test runner wall times 0.305, 0.776 and 1.422 s. Total builder wall time, tokens, peak RAM and VRAM unknown because counters were unavailable.
