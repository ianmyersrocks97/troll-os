ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=15c17d8b6d049b574d4e0d92da103632f810d111

**Evidence** (diff, logs and JSON only; I executed nothing):
- **Criterion 1 – pass.**
  - `reference()` builds the known set from the pinned SBOM. It takes nonempty regular-file RPM rows from exactly 18 name-matched packages, keyed by (sha256, size).
  - It matches on digest and size and ignores paths. The exact-name set and the 18 count are enforced.
  - It reuses `w20.measure()` and `verify_contract`, so the earlier checks are kept. W20 itself is untouched.
  - The archive bytes are re-read and the pin is verified before parsing (87,957,012 bytes, sha e18e…9381).
- **Criterion 2 – pass.**
  - `test_archive` joins the artifacts and files sections on its own. It asserts that all 425 RPM paths are hit and that exactly 4 extras exist. The extras must be OSTree-pattern paths mapping to gs, libijs, libgs and libjbig2dec.
  - Controls in `observations.json` give a stripped package list → exit 1, `KNOWN_BYTES`, 4 OSTree matches. Renamed copies → 4 `other` matches. Same name with a different payload → `NO_MATCH_OBSERVED`.
  - Four separate pins are required. Wrong inventory pin, wrong manifest pin and wrong size each give exit 2.
  - Every output has `BLOCKED`, `coverage_complete=false`, and no build, sign, VM, release or legal flag. Incomplete rows are counted (404).
- **Criterion 3 – pass.**
  - Tests cover changed paths, size mismatch, missing or partial digests, duplicate ids and locations, ambiguous JSON, NaN/inf, deep nesting, oversize input and a `CANARY` leak guard.
  - Context and path-only lookalikes are tested, and package lists in a candidate are ignored.
  - Output is a fixed-field JSON set. The docs state the fingerprint limits and the need for all-layer and post-build scans.
- `before.json` shows all three suites exit 0 at the exact SHA. The counts in the report, observations and test all agree (421, 429, 425+4).

**Remaining limits and minor defects:**
- Not tested: duplicate artifact ids, empty or invalid layers lists, and unmatched-reference reporting.
- The candidate pins are only compared with the input, so they are independent only if the caller sources them independently.
- `observations.json` has no revision stamp, and its control inputs are not in the packet, so only their hashes can be checked.
- `metadata-counts.json` (build-id counts, "missing_in_ostree") comes from no shipped code. Treat it as unverified.
- Exit 0 means "no match observed", not clean. That is documented.
