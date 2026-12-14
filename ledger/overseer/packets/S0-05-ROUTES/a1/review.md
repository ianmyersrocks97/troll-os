ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=0b049f5bea63a3441276140d2f9a148098641d21

C1: Pass. `check` (check_s0_05_routes.py:176-244) takes host-supplied IDs, order, boundary, scorer, distinct deployments and digests. It joins per-sample rows, headers, Inspect backend metadata and report. The summary (:244) returns `requested_route` and `served_by`. Alias, exit or summary alone never grants success.

C2: Pass. Lines 143-153 and 235-236 require the full incumbent prefix, fault `at` between responses, restore exit 0, and alternate-only after the fault. Tests cover 5/11 and 13/3 baselines. `historical` (:247-284) pins the six aggregates and sets `per_sample_verdict=None`. Docs state the limits. The `check` summary omits limits, but only prose carries them. Minor.

C3: Pass. Rejection tests cover swapped serving identities (test_s0_05_routes.py:121), a duplicate 200, deployment conflicts, failed restore and malformed or oversized input. The exhaustive log shows 15 valid boundaries and 88 refusals. All five before logs exit 0. `None` and 0 stay distinct. There is no I/O in the checker, and the tests read only the pinned public file.

Objections, none blocking:
- The trusted projector is not implemented here. Raw result.json fails closed.
- The 409 and 5xx retry codes outside the allowlist are rejected.
- Body alias equality is assumed from the docs.

Isolation: Reviewed only the permitted packet files, with no execution.