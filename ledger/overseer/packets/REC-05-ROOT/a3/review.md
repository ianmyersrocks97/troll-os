ACCEPT
family=codex model=gpt-6.3-astra built_sha=97b4d67be5db232c813dade2dd067a74b334cecb

1. scaffold/runner/run_workorder.py:137-173,417-480 and tools/scoped_collector.py:257-302 bind the existing reader to the live workspace, process, route and expected day. ROOT and default reads stay intact. Two observations check identity, size, links and prior bytes. Growth discards the sample. tools/telemetry.py:121-152 sends each signal once before polling under one deadline.

2. tools/tests/test_scoped_reader.py:31-73,140-223 covers both pinned Windows role orders, exact IDs, late 3/2, three raw events and two distinct marker pairs. Test, contract, replay and independent growth logs agree on 40/16. The 1978 to 3148 byte append reproduced a1's overlap successfully. Stable initial exports precede a strict direct read for a2.

3. tools/tests/test_scoped_reader.py:76-138,227-384 covers stale contexts, substitution, drift, failed cleanup paths and incomplete evidence. run_workorder.py:239-285 retains explicit nulls and reasons. Security and prior suites passed. All 15 W01 anchors matched across seven files. docs/SCOPED_COLLECTOR.md:51-70 records limits and fallback.

Isolation. Reviewed supplied diff, logs and scoped source only. Evidence shows no checkout reads, canary leaks or owner traffic. No credentials, CLI, network or runtime execution by reviewer.

No blocking objections. The tested entry points share one telemetry module. The unchanged older test_scoped_collector.py:144 can still race a direct setup read despite passing both runs.
