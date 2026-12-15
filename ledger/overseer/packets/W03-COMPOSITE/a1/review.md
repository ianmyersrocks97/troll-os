ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=5ae4f99181b4847199615327d2f9046834962eea

C1 pass. `composite_verification.py:327` runs each document through the real `host.run` child, and `_oracle` (262-287) checks the index against reference slices built from the targets. `test_composite_verification.py:474` runs two different synthetic batches and compares each against a hand-written index. `before.json` "permutations" is a separate oracle: of 24 orderings with correct counts, only the one correct ordering passes.

C2 pass. Child keys bind position and ID (324). Verification rejects missing, substituted, reordered and stale children (test:584-614). The swapped-citation case (test:509-528) has correct counts and three passing children, and it is a bound negative. Invalid input returns None (test:546-567).

C3 pass. Replay (359-370) re-scores only; the test patches the producer and projection and counts zero effects (test:478-490). Cancel kills the second child with SIGKILL (test:638), STOP is checked at 188 and tested (test:653), and `Tracked.tearDown` checks reaping, fds and scratch. Existing host tests exit 0 (`before-test.log`, `before-security.log`; `before.json` lists the rest).

Objections, none blocking:
- `_SELF` (150, 220) hashes the file at import and then compares against itself, so it only detects changes after import.
- The oracle shares a module with the projection. The permutation oracle covers that.
- Duplicate documents are rejected (215), narrowing the contract.
- I read only some of the logs (test, security, permutations).

Isolation: read-only, only the permitted files.