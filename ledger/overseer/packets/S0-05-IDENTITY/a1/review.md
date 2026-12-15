ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=ce3ea0a06a7b461a47200c986569254f0500ac96

**Criterion 1: pass.**
- `project_s0_05_routes.py:182` rejects any `host.suite` that isn't exactly `hive_sql` or `hive_extract`, before `audit.SIZES` is read or `audit.parse` and `audit.check` run.
- `:63` requires `origin.task` and `spec.task` to match `host.suite` through `audit.same`, so there is no relabelling.
- `before-paired-identity.log` shows false_accepts=0 across 12 conflicting pairs. The base probe `s9-task-identity.json` showed 12 of 12 accepted. The 4 valid baselines still equal the original `Fixture.verify()`.
- Tests: `test_conflicting_task_pair` and `test_mixed_direct_and_extract`. The latter covers the fault case with 5 prefix samples.

**Criterion 2: pass.**
- `:64-65` compares the three IDs with the type-strict `audit.same`.
- `test_task_scope_and_types` covers lookalike, str-subclass, malformed and non-string names, and each of host, origin and log separately.
- `assert_task_refused` checks that `parse` and `check` are not called and that the exception has no context.
- `:119` copies `backend`, and the test asserts the copy is a distinct object.
- Replay gives equal results and the arguments are unchanged.

**Criterion 3: pass.**
- The original checker, route fallback, contract and security logs all show exit 0.
- Docs line 38 states the synthetic limit and that the host still has to authenticate inputs. Sealed scoring stays `NOT_RUN`.

**Security and isolation:** no leaks or new effects found. Errors stay generic.

**Objections (minor):** the paired-identity probe, unlike `s9-task-identity.json`, doesn't pin file hashes. I did not read `before-route-contract.log` or `before-no_duplicate_receipts.log`. I relied on exit 0 in `before.json` for those two.