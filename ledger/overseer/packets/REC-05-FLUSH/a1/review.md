ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=2808c4d1d552e57c292b63da5df130ab20837a4d

Static review only (diff in review-input.log, criteria.json, before-*.log, before.json, three reference files). I ran nothing. Line numbers are new-file lines in tools/telemetry.py, derived from the diff hunk.

**C1 (fresh marker per pipeline, one snapshot).** telemetry.py:103-139 sends one marker per signal (traces, logs) after both steps. Each marker carries a fresh 128-bit nonce, a random spanId and a time stamp (lines 111-127). Visibility is judged on one snapshot (130-137) that is returned to both rollups. run_workorder.py:254 swaps in `receipt_snapshot`. An earlier partial role sum cannot be accepted. Tests cover split, one-sided and stale markers: Security.test_missing_partial_or_split_markers and Flush.test_fresh_markers.

**C2 (bounded fail-closed).**
- One 5 s monotonic deadline covers delivery and polling (111, 127, 130, 135-137).
- The sender result must be exactly `True` (127).
- A missing sender raises (107-108).
- A snapshot overrun is treated as unknown even when the markers are visible (134-135).
- Marker validation (71-100) rejects duplicates, spoofs, altered shape or tags, bad ids and bad time stamps. It uses the strict `rollup.attrs` and an exact-field compare, with substring matching on the nonce only as a filter.
- `_attempt_tokens` still maps every exception to a generic unknown with no raw error text.
- Markers have no executor.class, no token key and no api_request name. They are skipped by `rollup.records` and `_check_event`, so they are unmetered. The payload holds no work or attempt id.

**C3 (evidence).** Offline tests pass: 3 + 5 + 3, with socket and Popen patched to fail. Both role orders and the late-event race are covered. The probes in before-collector.log and before-collector-reverse.log used the pinned collector on a loopback port with the listener PID checked. Totals went from 37/14 to 40/16 only with a sender; they stayed unknown without one. The canary text was absent from the ledger.

**Isolation.** The sender sits in a ContextVar that is reset on unwind (50-54, 106). Nested scopes without a sender yield unknown. A fresh Context takes the unscoped path (105-106), which is unchanged. The sender is not in the child env. Ineligible attempts never send. A sender failure leaves the FAIL verdict intact (Verdict test).

**Objections (non-blocking).**
1. A sender that hangs cannot be preempted in process. The deadline is a host contract, and the code only rejects late returns.
2. A transient "changing ledger" ValueError from `_ledger_snapshot` while the collector appends aborts the poll as unknown instead of retrying. This is safe but can give false unknowns.
3. Endpoint ownership is enforced by the host sender. The probe sender checks the listener PID. telemetry.py cannot verify it. Marker visibility in the runner's own ledger only partly makes up for this.
4. Ordering and one-owner trust are assumptions, and the docs say so. The docs also disclaim client completeness, durability, activation and live CLI evidence.

No privacy or isolation defect found.
