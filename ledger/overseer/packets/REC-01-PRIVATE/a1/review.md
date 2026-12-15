ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=027f1c1e37fb37dab9ed7e163aea896b152c80c0

I did not run anything. I judged from the diff and the before-*.log files (all exit 0).

**Criterion 1: pass.**
- `test_repair_projection.py:198` (`Test`) exercises the real pinned `SandboxEnvironmentProxy` over `repair_provider` and the synthetic engine.
- It shows 3 ordinary events carrying the generated text. It then shows 0 events during the private sequence, and 3 ordinary events afterwards (flags `[True]*16`, `[False]*16`, `[True]*16`).
- The docs make no claim about prior runs, isolation or sealed data.

**Criterion 2: pass.**
- `repair_projection.py:34-48` runs `_check` before any dispatch: fixed action order, exact proxy type, provider module, open state and events state. It denies unsupported inputs.
- `repair_projection.py:33` limits audit to name and success/failure.
- `repair_projection.py:50-85` makes errors content-free and clears `__context__`.
- Missing, no-op and raising `no_events` are covered in `test_repair_projection.py:352+`.

**Criterion 3: pass.**
- Transport loss, bad readback, malformed read and exec output, and an inconsistent exec result are rejected.
- Repeated cancellation joins one delete before release.
- Entry and cleanup failures, and overlapping tasks, are covered. Each case asserts one entry, one release and no resubmission.
- Only three new files; route, scorer, fixtures and registration are untouched.

**Isolation:** `no_events` is task-local. `to_thread` copies the context, so the worker stays inside the scope. Unrelated proxies keep their events.

**Objections (non-blocking):**
- The code reads `proxy._events_enabled`, a private Inspect attribute. It is hash-pinned, so this is brittle but acceptable.
- Cancellation is re-raised as a fresh `CancelledError`, which drops the AnyIO tag.
- Output containing U+FFFD is rejected, which can reject legitimate output. The docs state this.