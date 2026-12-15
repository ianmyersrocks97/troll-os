# W34 retained file evidence

**Release remains BLOCKED.** This offline check extends W20 (`EXTEND`). It compares file fingerprints recorded by Syft. It cannot prove file origin, licence, completeness or current image contents.

## Reproduce locally

From `D:/hive-work/hx-resume-20261213/integration` in Windows PowerShell, run

```powershell
$py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $py -IB os-image/scripts/check_residue.py historical
foreach ($mode in 'test','contract','security') { & $py -IB os-image/tests/test_residue.py $mode }
```

The historical replay and all three suites exited 0. The checker first runs W20 and verifies its full output contract. It rechecks the archived OS inventory against the pinned length (87,957,012 bytes) and SHA-256 `e18e158509fc5d447dcc50e9cbefc090b6934ddcf9efe4f1d6038ddddde29381`. The same W20 source, image and gate pins in [W20_SOURCE.md](W20_SOURCE.md) apply. No secret report is opened.

The S0-09 OS gate identified 18 exact RPM names. Their RPM metadata contained 425 nonempty regular files with 421 distinct SHA-256 and size pairs. The compact sorted JSON array of distinct pairs hashes to `eba0d605ff4ace6d982720a2fb789c9fdfed42b906ceabe487ffd2b838d754c0` using W20 encoding. All 425 expected paths matched. Four further records under `/sysroot/ostree/repo/objects/` matched these packaged files, bringing the total to 429. The contract test independently joins both Syft sections.

| Packaged file | Bytes | OSTree object prefix |
| --- | ---: | --- |
| `/usr/bin/gs` | 11,584 | `84/82d7a207` |
| `/usr/lib64/libijs-0.35.so` | 28,344 | `7a/3519fead` |
| `/usr/lib64/libgs.so.10.06` | 23,405,224 | `d0/e0dd70f4` |
| `/usr/lib64/libjbig2dec.so.0.0.0` | 131,176 | `71/6ba29ac9` |

Of 76,235 file records, 404 lacked both metadata and digests and 116 were empty. The remaining records represented 65,141 distinct pairs. Paths only classify observed matches. Package strings, embedded package file lists and path lookalikes cannot produce matches.

## Candidate check

Supply four trusted expectations separately from the candidate, from independently verified inventory and build records. The first three are lowercase 64-digit SHA-256 hex for the exact inventory bytes, image manifest and image ID respectively. The last is the complete repository reference `registry/name@sha256:…`. Feed the unmodified UTF-8 Syft JSON through binary stdin. For example, in Windows Command Prompt with those four variables set, run

```bat
D:\Plans\hexGenieOS\runtime\python-no-build-s0-02-fix\Scripts\python.exe -IB os-image/scripts/check_residue.py candidate "%INVENTORY_SHA256%" "%MANIFEST_SHA256%" "%IMAGE_ID_SHA256%" "%REPO_DIGEST%" < candidate.syft.json
```

The archive tree is released before reading stdin. The limit is 128 MiB, 1.5 million opening braces and brackets combined, and 4 million commas, counting even inside strings. This checks a Syft 16 Linux amd64 image profile with one repo digest, declared layers, an artifacts list (possibly empty), unique IDs and unique layer/path locations. Measured rows require regular-file metadata, integer size and one SHA-256, optionally with SHA-1. Rows missing both measurement fields count as incomplete. Partial, contradictory or entirely unmeasurable evidence is refused. At least one nonempty measured file is required. Unrelated Syft fields are outside this check.

Candidate exit 1 means known bytes observed, even after package removal and relocation. Exit 0 means no matches observed in the measured rows. Exit 2 means unavailable or invalid evidence. All outcomes deny build, signing, VM, release and legal clearance. Identical shared resources can match. Changed bytes, compressed copies, omitted rows and hidden layers can escape detection. Require fresh all-layer and post-build scans, verified provenance, existing image gates and separate D13 counsel review before any release decision.
