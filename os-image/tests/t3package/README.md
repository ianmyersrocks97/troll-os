# T3 Linux payload verifier (personal use only)

Offline, bounded, read-only check of Ian's installed `resources/wsl-runtime.tar.gz` (T3 0.1.16, linux-x64).
**NEW** files only. Nothing here is a license clearance, a launch approval or a distribution grant. The
archive and its bytes are never copied, extracted, executed, committed or sent anywhere.

| File | Role |
| --- | --- |
| `t3package.py` | stdlib-only verifier, catalog builder and small API |
| `catalog.json` | sanitized deterministic catalog (no host paths, owners, times or bytes) |
| `index.tsv` | `path TAB d/f TAB size TAB mode TAB sha256` per member, sorted by UTF-8 path |
| `test_t3package.py` | 31 offline tests (1 skips when symlinks are not permitted) |

Pins: archive 199,321,355 bytes, SHA-256 `f1ba7ef3a640126cfdffd328e2ddbc3d634aa251189889f10b2242a481d413ca`;
`t3-0.1.16-linux-x64/t3` SHA-256 `2b1bf68473172390ea36885fb73cb5ef1c93e1d5f8d6afcfc380ae607a1f3957`;
index digest (sha256 of `index.tsv`) `8ea6e15547b74b9eee75cde106e7f9f1dde7252d2a99d4dcd016afc280b87cd1`.
The index digest is **only** a validation value: it proves the same members, sizes, modes and per-file
hashes are seen again. It authenticates nothing and the whole-file SHA-256 plus the separately trusted
source of that pin remain the trust boundary.

## Replay (all offline, no installs)

```powershell
$python = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $python -IB os-image/tests/t3package/t3package.py verify      # default: %LOCALAPPDATA%/Programs/t3code/resources/...
& $python -IB os-image/tests/t3package/t3package.py identify    # size + sha256 only
& $python -IB os-image/tests/t3package/test_t3package.py -v
```

`t3package.py write` regenerates `catalog.json` and `index.tsv` beside the module (the only writer in the module and it writes only those two files). Scratch for path-based tests is
`D:/hive-work/genesis-checks-1217/t3package` (tiny files, deleted by each test).

## API

| Call | Purpose |
| --- | --- |
| `identify(path_or_file)` | `Identity(size, sha256)`, bounded, opens `rb`, rejects links, reparse points, directories |
| `snapshot(path)` / `check_unchanged(before, path)` | before/after read-only attachment: identity **and** stat key must match |
| `StreamCheck(size, sha256)` | `update(chunk)` per chunk sent to the guest, `finish()` proves the stream was the pinned original |
| `iter_verified(path)` | yields chunks to stream; raises `Reject` after the last chunk if the bytes were not the original |
| `scan(source)` | strict in-memory pass: safety rules, classification, ELF facts, license evidence |
| `validate(source)` | `scan` plus pinned size, SHA-256, `t3` hash and index digest |
| `compare_plan(scan)` | Debian 13 comparison against `builder8/package-plan.json` (pinned `7e43425b...`) |
| `catalog(scan)`, `catalog_bytes(doc)` | sanitized deterministic catalog and its exact bytes |

## What is rejected

Anything but regular files and directories (no hard or symbolic links, devices, FIFOs, sparse, pax or global
headers); absolute, `..`, empty or `.` segments, backslash, colon, control characters, trailing dot or space,
non-NFC names, a root other than `t3-0.1.16-linux-x64`; duplicates, case-fold collisions, a parent not yet
declared as a directory (no overwrite or file-to-directory reuse); setuid/setgid/sticky, group/other-writable or
non-0644/0755 file modes; bad tar magic or checksum; non-octal fields; link-name or device fields set; a long-name
record that is not a bounded GNU `L`; padding or trailing data that is not NUL; truncated or invalid gzip;
anything past the bounds (compressed 256 MiB, decompressed 1 GiB, 8192 members, 192 MiB per file, 512-byte names, depth 24).

## Honest limits and prior objections

1. **Not a clearance.** License evidence is what the bytes say about themselves (`package.json` fields,
   license files, banners, marker strings). The product root has no license file. The `t3` binary is a 170 MB ELF that
   embeds third-party code (MIT, BSD, ISC, Apache-2.0 markers and SPDX tags counted in `catalog.json`); their
   terms are not itemized. Four packages carry no or custom (`SEE LICENSE IN`) terms and one declares LGPL-3.0.
   Need a human or counsel reading before any use beyond Ian's own machine; no redistribution.
2. **Static only.** ELF dependency and version facts come from dynamic tables. Nothing was loaded, so runtime
   `dlopen`, Bun/Node resolution of `node_modules`, and whether Debian's libraries really satisfy the symbols are untested.
3. **Plan comparison is name-level.** The Debian plan lists archives, not file lists. Package-per-soname is a
   small table in `t3package.py`; GLIBC is compared with the plan's libc6 version, but GLIBCXX/CXXABI ceilings
   (3.4.33 / 1.3.15) come from published GCC 14 tables, not from plan bytes. Confirm on the guest.
4. **The index digest is self-referential.** It was produced from this same file. An independent `tarfile` cross-check test
   and the whole-file and `t3` hashes from the earlier review agree with it, but the index itself has one origin.
5. **Race window.** `check_unchanged` detects change between two reads, not a swap that is restored in between;
   a read-only attachment or a copy-on-read stream with `StreamCheck` is the stronger control.
6. **Not run:** the T3 binary, any archive member, installation, VM, network, model or service. `NOT_RUN` for all of them.
7. Windows reparse-point check covers the final path component only; parents of the install directory are not resolved.
