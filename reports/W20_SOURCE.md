# W20 source identity

**Release remains BLOCKED.** The 59 named historical source files match both the original file hashes and the W20 measurement. All three saved inventories match their recorded byte lengths and hashes. There is no verified build linking either source identity below to any inventory or running image. Nothing was applied, registered, signed, installed or released. This extends the existing OS checks (`EXTEND`).

## Reproduce

From `D:/hive-work/hx-resume-20261213/integration` with Windows Python 3.11, run `python -IB os-image/scripts/check_source_identity.py`. Exit 0 means the evidence reconciled. The JSON decision still denies promotion. Missing or altered evidence fails closed. Retain the last gated S0-09 evidence as historical context only. Do not substitute a tag, another checkout or a different report.

The checker starts with byte pins for `W20/a1/s9-source-history.json` and `S0-09/a1/s9-gates.json` under `ledger/overseer/packets`. Each pin commits to the entire document including field names and types. Authenticated records supply the hashes. The original source ID and manifest hash, each saved evidence path with its length and hash, the image identities and the individual gate records also have independent expectations in the checker. The checker rejects duplicate JSON keys. It reads the original manifest under `D:/Plans/hexGenieOS/evidence/s0-09-continuation`, checks the named files under the historical `os-image`, then verifies the two local review and integration pairs, the five checkout files, the S0-09 source binding and three opaque inventories.

For either source ID, hash a map from exact relative paths to lowercase raw SHA-256 hex strings. Use Python `json.dumps(mapping, sort_keys=True, separators=(",", ":")).encode("ascii")` with **no trailing newline**. The original manifest's file SHA-256 is `8c52fe934611732f4ac53080b4b362d5f5156930f650bfa0da7f9c615c334baf`. The compact sorted output contract uses that same encoding **plus one LF**. Its 7,715 bytes hash to `8fddf103d1afdce98e113a103309cddd5451fc7ab86c5fa2950d129610a2285d`. Replay compares the raw bytes. An independent consumer can reconstruct both maps from the pinned manifest and the reviewed gate below. A future evidence change needs a fresh measurement and review before revising any pin.

| Source selection | SHA-256 of map |
| --- | --- |
| Observed 59 files, 152,544 bytes | `e9a199bac8871d1de8fda1bf9313d8918a32266e22d8b9badab488bc6f8a7d7b` |
| Hypothetical gate only, never applied | `6cfdc53cbe3b6280e4130f85a8ddc037208131acef7a40914aa2b3795ac7bc6a` |
| Refused replacement of both overlaps using the reviewed LF blobs | `031599b7608c444e46f6ffeec413fcc753e2f74089dbca66013f9c4c84c32ba7` |

## What overlaps

The historical `.gitattributes` is 39 bytes. Its hash stays `91c171a7f4e295966f6e40aba83b0a11a56b4c99b59b9c55fcf54f15df207bc0`. The shorter development file represents a separate policy. The only hypothetical change replaces the 2,303-byte `scripts/image_gates.sh` digest `e0204e397056794a89ad0015a78f79547a11586ceee4faa605605b6f0201e423` with `ab382e4e7ee71ab49b346288aa9a98fb5072e92cc3893c4ffe078c1956f15953`. No policy merge, fixture inclusion or packaging change follows from a review.

| Accepted development record | Path under os-image | Windows bytes | LF bytes | Recorded mode |
| --- | --- | ---: | ---: | --- |
| REC-06-TEMP/a3 | .gitattributes | 18 | 17 | 100644 |
| REC-06-TEMP/a3 | scripts/image_gates.sh | 4,890 | 4,890 | 100755 |
| REC-06-TEMP/a3 | tests/test_image_gate_temp.py | 17,091 | 16,772 | 100644 |
| W14-FIXTURE/a1 | scripts/comparison_fixture.py | 3,834 | 3,745 | 100644 |
| W14-FIXTURE/a1 | tests/test_comparison_fixture.py | 17,806 | 17,376 | 100644 |

Each record includes the reviewed build, integration commit, review hash and integration hash. Only these five development files undergo in-memory CRLF-to-LF conversion after raw verification. A remaining CR fails. Verify both SHA-256 values and Git's SHA-1 over `blob <LF byte count>` followed by NUL and the LF bytes. The recorded Git modes come from W20. Historical modes and current checkout modes were not established. No Git operation is part of the checker.

## Historical subjects and gates

The source binding in `evidence/s0-09-cycle2-parent-closeout-20261213/sbom-source-binding.json` hashes to `2592bc81b54add2421a59126f0a84b89482ca1ff7431561b2d92736f6dc1ab3b`. Each source ID equals the hex portion of that subject's manifest digest. The contract retains the image ID, repository digest, tag or reference, inventory pin and gate separately. The checker joins each binding by its inventory filename and each gate report by its full recorded path. Report positions and substrings have no role. The table abbreviates digest prefixes. All nine image-related digests differ.

| Subject | Manifest | Image ID | Repo digest | Components | AGPL | Missing licence | Counsel | Gate |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| OS v1 | 866c66e5279e | e1c3c87b3063 | f0c5d5f4dce9 | 7,606 | 18 | 1,186 | 121 | FAIL |
| LiteLLM | 4b66cbe1d985 | 76c3e45c6bb2 | 64fa7b036358 | 324 | 0 | 2 | 1 | BLOCKED |
| llama-swap | f96cf50f0d8b | 3e714641717f | ff5b52ceeb70 | 453 | 0 | 74 | 0 | BLOCKED |

The 18 historical AGPL package names remain in the OS gate. The historical secret scan failed with 53 findings. Its counts and recorded digest come only from S0-09. The checker never opens that report or inspects findings. Gate statuses and component counts are historical observations. Inventory files are streamed for length and hash only. No scan or current contents were verified.

A refused claim would be “The v1 tag is unchanged and the saved OS inventory matches, so the reviewed gate shipped and signing can proceed.” Neither observation proves a rebuild. The full OS base comparison and verified build provenance remain open. A later authorized run would need to establish complete inputs, modes and intended policy, bind a fresh build and its labels to an immutable digest, regenerate and reconcile all inventories and gates, and independently verify signature trust, update, rollback, VM, hardware and entitlement. The old S0-09 budget is exhausted.

Separately, D13 excludes shipped AGPL and requires counsel review. No legal clearance is implied. D17's private development scope does not grant release. Physical boot remains blocked pending the owner's spare drive. Development scheduling does not change these constraints.

## Bounds and controls

One pass read 75 inputs totalling 107,225,483 bytes, including 106,962,325 inventory bytes, in about 0.21–0.22 seconds locally. Streaming chunks are at most 1 MiB. Retained input files are each bounded to 20,000 bytes. The checker verifies spelling, ordinary files, sizes, link metadata, parent components, file handles and stable identities before and after reading. This assumes a trusted, stable Windows filesystem and checkout. It cannot provide an atomic snapshot, defeat concurrent hostile replacement, detect omitted files outside the named set or authenticate the original evidence producer.

Run `python -IB os-image/tests/test_source_identity.py` with one argument. `test` independently constructs the maps and checks the gate counts. `contract` repeats the complete read twice against a fixed answer. `security` uses in-memory substitutions for alias, metadata, byte, ledger, mode, line-ending, policy, subject, missing-gate and false-promotion failures. No external helper, package action, image execution, network or write is needed.

The direct controls cache the two evidence packets, the original manifest, the binding and the opaque hash results from the complete pass. They replay only those reads in memory with the original path, size, pin and retention policy. Synthetic changes after that boundary exercise the comparisons even when the outer byte pins cannot help. Any call to the output verifier during direct replay fails the test.

| Input check | What the test must detect |
| --- | --- |
| Historical map and observed content | Missing file, changed read result, omitted entry or jointly recomputed source, manifest and ledger hashes |
| Image binding | A changed component count or manifest association, another subject's internally consistent identity, OS, architecture, image ID, repository or tag |
| Evidence paths and gates | Swapped inventories, relabelled or missing reports, a rehashed binding, jointly changed counts or false rebuild scope |
| Comparison | A recomputed digest after replacing the attribute policy or substituting a different gate |
| Reviewed continuation (`reviewed()`) | Each parsed-record routine is tested directly and again through replayed reads after the byte pin matched: record fields and pins, review header (verdict, family, model, build), integration id, build and merge commits (including reordered or swapped), the check roster and every check in both stages (exit must be the integer 0, so `false`, `0.0` and `"0"` fail; revision must match its stage), the entry set, each entry against an independent LF digest, forged but self-consistent entries, changed bytes, mode, blob id and line endings, swapped lanes and swapped files. An equivalent differently serialized, rehashed integration file is accepted |
| Historical manifest pin | A reordered manifest with the same map, rehashed and the same length, reaches the separate manifest-file pin and is refused |

**Guard omissions.** The security suite finishes by parsing the trusted checker, then in private in-memory copies makes each `require()` guard, and each conjunct of a compound guard, vacuous one at a time (132 variants), and re-runs every other retained negative test against each copy. A control copy with nothing changed must pass. All 132 variants are caught, so no named guard is untested or masked by a neighbouring one. The live checker is never altered, and nothing is written.

The tests require the specific input error for each change. Ordering alone is harmless. Reversing the report list and the binding rows preserves the result. The separate wire tests still enforce the original byte-for-byte contract, including every refusal.
