# HI-03 Ruflo / HI-04 Gas City — disposition after offline integrity checks (2026-12-16)

**Both stay BLOCKED / KEEP_INCUMBENT / runtime NOT_RUN.** Nothing was installed, run, activated or waived. This work narrows what is still open; it admits nothing.
Run: `python -IB ops/genesis_hi34/check_hi34.py contract` (31/31) and `python -IB ops/genesis_hi34/test_check_hi34.py` (10 tests, 50+ corrupted-input cases). Both read only hash-pinned repo files plus `upstream_snapshot.json`, and write nothing.

## HI-03 Ruflo: 3.88 vs 3.87, three native builds, five terms, isolation

| Item | Finding | Evidence | State |
| --- | --- | --- | --- |
| Version drift | Hold recorded 3.87.0 (`v3.87.0` = `c509778f`, the TGT-02 pin). Installed/cached is 3.88.0 (`v3.88.0` = `9c032d26`, published 2026-12-14, three days later). npm SLSA provenance names those exact commits for `ruflo` and `@claude-flow/cli` at both versions. | snapshot; checks `ruflo.provenance_commit_matches_tag`, `ruflo.integrity_equals_attested_digest` | Identity **verified** |
| Registry signatures | All 8 npm ECDSA signatures verify offline against the registry key (stdlib P-256, tamper tested). | `ruflo.registry_signatures_verify` | **Verified** (npm trust root, not an independent one) |
| Manifest drift | `@claude-flow/cli` 3.87→3.88: same 33 deps, 16 optional, 4 bundled, scripts, license and 2903 files. Only +6,055 unpacked bytes. The `ruflo` wrapper differs only by its pin to cli. | `ruflo.manifest_drift_3.87_to_3.88_is_size_only` | Metadata equal. **Payload diff not done** (needs the tarballs) |
| Local 3.88 record | 621 locked paths = 616 standalone + 5 bundled. 542 archives verified (294 registry + 248 cache), 0 changed or missing. One lock hash and one probe hash across all four records. | `ruflo.local_counts`, `archive_check_totals`, `one_lock…`, `one_probe…` | Consistent |
| Native builds | Three build dirs, four `.node` files: top-level `better-sqlite3`, `agentic-flow`'s nested `better-sqlite3` (also ships `test_extension.node`), and `hnswlib-node`. All three declare install scripts. | `ruflo.three_native_build_dirs`, `native_builds_declare_install` | See below |
| …top-level `better-sqlite3` | The local prebuild tarball sha256 `4ee5e653…` equals the digest GitHub publishes for the upstream v12.11.1 `node-v137-win32-x64` release asset. The extracted `.node` matched that tarball earlier. | `ruflo.better_sqlite3_prebuild_matches_upstream_asset` | **1 of 3 corroborated** (tarball level). Not a reproducible build |
| …nested `better-sqlite3`, `hnswlib-node` | The nested copy's version is not in repo evidence, so no upstream asset can be named. `hnswlib-node` has no recorded upstream binary. | s8 `native` | **Open.** Needs a reviewed rebuild in isolation |
| Terms | Five lock entries have no scalar `license`: `@claude-flow/memory`, `shared`, `security`, and the nested `mcp` and `security` copies. Upstream registry `latest` for all four of those packages also has no license field. Root packages and the repo are MIT. | `ruflo.five_entries_without_terms`, `upstream_latest_also_declares_no_license` | **Open.** It is an upstream omission, not local damage. No legal conclusion, no waiver |
| Windows `cross-spawn` | Installed 7.1.2, no matching advisory. | `ruflo.cross_spawn_fixed_version_installed` | Closed for this package only |
| Isolation | No filesystem, egress, process, credential or data isolation was proven. | s8 `remaining` | **Open** |

## HI-04 Gas City: lock set and workspaces

| Item | Finding | Evidence | State |
| --- | --- | --- | --- |
| Pin | v1.5.2 = `bdce367a`. The tag object is unsigned. The commit carries a GitHub web-flow signature that GitHub reports valid, which is not an author attestation. | `gascity.pin_is_tag_commit_everywhere`, `signature_status_recorded` | Verified identity |
| Newer upstream | **v1.5.3 (`586ec41c`) was published 2026-12-16, after the pin.** Of the 15 locked files only `go.mod` and `go.sum` changed. The three npm lock files are byte-identical. | `gascity.v1.5.3_drift_is_go_mod_and_sum_only` | Stay on v1.5.2. Go modules need re-review before any move |
| Lock-set integrity | All 15 files (10 manifests, 5 notice files): repo sha256 = bytes read from the local object store (as data) = the git blob ID in GitHub's tree for v1.5.2. | `gascity.files_match_repo_sha256_and_upstream_blob` | **Verified** |
| Install scripts | 7 npm entries declare them (4 in `openclaw-bridge`, 3 in the dashboard). 0 remote entries lack integrity. `go.sum` has 1,782 h1 lines. | `gascity.seven_install_script_entries` | Needs review. The scripts are not cleared |
| Terms | The 1,009 npm entries contain no AGPL. They do contain 9 LGPL-3.0-or-later (all in `mayor-chat`), 4 UNSPECIFIED, 1 `(MIT OR GPL-3.0-or-later)`, 6 non-SPDX `MIT OR Apache`, and CC-BY-4.0, OFL-1.1, MPL-2.0 and Python-2.0 entries. | `gascity.no_agpl_and_open_terms_pinned` | **Open.** No AGPL found, nothing is cleared (D13 still applies) |
| "Five terms" files | Only `LICENSE` (MIT) carries a license marker. The other four are `productmetrics/notice*.go` and `rollout/notice.go`. The names suggest a product-metrics notice. Content was not read, so no telemetry claim is made. | `gascity.notice_markers_only_license_file` | Review the four files before any run |
| `cross-spawn` 7.0.6 | Still present in three locks, 238 advisory matches (overlap allowed, no reachability verdict). | `gascity.cross_spawn_still_affected` | Open |
| Disposable disjoint worktrees | `ledger/overseer/isolation.json` lists no eligible existing checkout. Nothing here can create one. | OWNER_QUEUE row | **Open** |

## What would close each

1. **Ruflo payload and native builds.** Anonymously download both `@claude-flow/cli` tarballs into an empty scratch folder and diff the file lists, without extracting scripts. Then review a rebuild of the nested `better-sqlite3` and `hnswlib-node` in an isolated host.
2. **Terms.** A human decision on the five entries and four Gas City notice files, based on upstream's own statement. No agent can supply it.
3. **Gas City.** Re-review `go.mod`/`go.sum` against v1.5.3 only if the owner wants to move. Clear or deny the 7 install scripts. Supply two disposable disjoint workspaces (S0-08).
4. **Isolation.** A disposable host with egress denied and no credentials, then a bounded synthetic comparison. Both candidates need it before any gate counts.

## Limits

- The snapshot is anonymous public GitHub and npm JSON fetched 2026-12-16. Raw response hashes are in it. The raw files sit in `D:/hive-work/genesis-checks-1217/hi34/up`.
- `snapshot_builder.py` (not run by the checks) records how the snapshot was built, including a data-only read of the local Gas City pack with absolute paths.
- The protected Ruflo installation was not read. Local 3.88 facts come from the existing repo records only.
- A passing check means the recorded evidence agrees. It does not mean admitted, licensed or safe.
