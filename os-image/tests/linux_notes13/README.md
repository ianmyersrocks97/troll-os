# Offline Linux Notes and DBOS restart trial

**EXTEND** the pinned 89-file HIVE payload and runtime13 media without
changing either. The two redacted fixtures are `os-image/hive/notes/v1.md`
and `v2.md`. The only allowed recipes are `compare` and `checklist`.
No prompt, note body, arbitrary path, model, command, credential or database
URL is accepted as input. This is a disposable integration test. The existing
desktop launcher, service and ordinary Notes controller retain their original
behavior.

## Evidence to date

| Check | Result |
| --- | --- |
| Windows CPython 3.11.9 | 25 tests passed |
| Dedicated WSL CPython 3.12.3 | 25 tests passed |
| Real DBOS 3.7.0, synthetic callbacks only | First process exited at delivery with three recorded steps and PENDING. A fresh process replayed only delivery. SQLite showed four steps, two attempts and SUCCESS. |
| Two independent builders | Windows and WSL reproduced the same six-file archive and verified its bytes. |
| Debian 3.13.5 import, real HIVE, combined restart and boot | **NOT_RUN** |

`verification.json` records the measured DBOS-only result. The test used
the previously installed S0-06 environment after checking all 648 non-cache
files against its 11 exact locked wheels. The child process used kernel
seccomp filters blocking new network sockets and external execution,
verified `NoNewPrivs`, avoided cached bytecode and imported no application
or unreviewed package. Only the disposable SQLite fixture ran. An initial
test exposed an architecture probe in croniter. Denying the attempted
external utility with PermissionError allowed the standard library's
in-process pointer-width fallback. The final run completed under the same
network and execution prohibitions.

## Handoff for builder8

Both media require independent trusted hashes. The bridge passes no data
back to its source checkout.

| Scratch file under `D:\hive-work\genesis-checks-1217` | Bytes | SHA-256 |
| --- | ---: | --- |
| `runtime13\runtime-a.tar` | 42,250,240 | `586c37d7e753d20b660f9dc5250c411e07100340472ccbe3a4a511f98cfa97e2` |
| `linux-notes13\notes13.tar` | 40,960 | `f86b643e1e23661446b0c476a6c7a2955c5144936f3757737894f18ae29c65f9` |

1. Verify each complete raw medium before parsing. Use a fresh sealed,
   disposable no-NIC Debian amd64 root. Stage only the 758 approved
   `image/usr/` files from runtime13 and the six `image/usr/` files named
   in `bridge.lock.json`. Remove only the `image/` prefix. Require exact
   sorted regular-file entries, root ownership, fixed mode 0444 and
   root-owned private-to-writes ancestor directories. Reject extra files,
   links, conflicting targets and inconsistent or writable paths. Do not
   extract a general tar onto the host or install any wheel. Leave the
   existing desktop and systemd descriptors inert.
2. Use the ordinary Debian CPython 3.13.5 GIL build with `/usr/bin/python3`
   resolving to `/usr/bin/python3.13`. Supply the matching complete standard
   library, including SQLite, ctypes, SSL, fcntl, multiprocessing, compression
   and XML support, and the runtime13 Debian ELF dependency set. Native
   extensions must be loadable from the sealed read-only filesystem.
   Require `/proc/stat`, `/proc/meminfo`, `/dev/null` and guest entropy.
   The default Python site used by the two frozen LexRank invocations must
   be immutable and free of unapproved startup hooks.
3. Give the isolated target two CPUs, 6 GiB RAM and a fresh 1.5 GiB writable
   `/tmp` with no user data. Drop to uid and gid 65534 and remove
   supplementary groups and capabilities. Use a clean environment, no
   inherited descriptors besides standard streams, cwd `/` and no input.
   The worker needs pipes, locks, SQLite, threads, fork/exec for the fixed
   children, anonymous AF_UNIX socketpairs for asyncio, new process groups,
   prctl, fsync, renameat2 and private filesystem operations. Keep the
   network namespace empty. Do not enable a service or broker socket.
4. After review, the **in-guest** entry is
   `/usr/bin/python3 -IB -S /usr/lib/hexgenie-linux-notes13/guest_test.py`.
   The separate runtime13 generic probe has a different UID contract and
   remains inert. Use a supervisor wall limit covering the 570 second
   overall alarm and the 90 second per-worker alarms. Kill the complete
   guest process group on STOP, timeout, wrong identity, unexpected exit or
   output overflow. Require zero exit and one canonical ASCII JSON stdout
   line of at most 4096 bytes including LF. Child stderr is discarded.
5. Bind these exact stdout bytes to the host challenge, verified boot ID,
   media hashes, isolation evidence and one-use ledger. The trial itself
   does not attest to boot freshness. Pass that frame through the host
   `check.validate(raw_bytes)` function, or supply it unchanged on stdin to
   `check.py`. Reject altered and additional frames. The content verifier
   independently rebuilds both Markdown, HTML and evidence files, checks
   the canonical deflated ZIP and binds the receipt hash into the proposal.
   If compression differs, retain the failure for review. The guest
   independently checks the actual receipt, job and store. Host content
   checks alone cannot authenticate an untrusted guest.
6. Each recipe creates one fresh `/tmp/hx-notes13-<16hex>/work` subtree.
   Keep its bytes private until the test exits. Discard the disposable
   guest after the controller has captured the bounded evidence. Never
   reopen a trial directory as an owner profile. The test has no cleanup
   path that removes pre-existing data.

## What the bridge checks

The HIVE process initializes the existing lab Worker against the frozen
release and original typed request parser. It calls the Notebook and
Journey methods directly so that the DBOS workflow controls delivery.
The normal Linux controller's automatic completion continues to bypass
DBOS. Linux resource sampling at each admission requires at least 2 GiB
MemAvailable, 1 GiB disk space and less than 85 percent busy CPU over a
200 ms window. Failure, unavailable counters, expired leases or STOP
fail closed. This is the W28 workflow resource gate. Fixture accounting
stays explicit.

Only HIVE imports the 6.0.3 YAML site and the pinned application. A
separate DBOS process imports exactly its 6.0.4 site. The four ordered
pipe requests are `rank1`, `rank2`, `seal` and `deliver`. Only the last
request carries a proposal digest. The receiver reads the actual proposal
from the leased HIVE record. DBOS persists just the job ID, intent and
digests under a separate workflow name and code-bound application version.
An OS-level no-NIC guest is required even though Python hooks also deny
network access. HIVE's own allowed-command list and per-rank live ticket
remain in force. W04 checks, S05 acceptance, capabilities, source and
verdict verification, stage, publish and reopen use the existing methods.

The first DBOS process exits with code 75 after HIVE has published and
checked the reports, before DBOS can record the fourth step. HIVE leaves
the job STAGED. The supervisor hashes the entire private state between
processes. Before automatic recovery the next worker validates the exact
SQLite identity, serialization, workflow, arguments and three successful
step outputs. The DBOS library requeues the one pending job on its internal
queue. Any request to rerank or reseal fails. A successful delivery replay
must preserve hashes, device and inode numbers and modification times of
all four published files. HIVE can then accept once. A third fresh HIVE
process reopens without DBOS execution, checks revisions and acceptance
count, and verifies the exact Markdown or checklist display bytes.

Recovery is intentionally narrow. Unknown, edited, mixed-version,
cancelled, exhausted or corrupt work, other interruption points, the
Windows owner runner, live model routing and general desktop integration
are outside this fixture protocol.

## Recheck from the development checkout

From `D:\hive-work\genesis-1217` on `hx/genesis-1217`, all these calls are
offline. The final optional command needs the existing verified S0-06
site and cache. It creates a new fixture directory under the approved
scratch root and retains it. No install, VM, service or mount action is
part of these commands.

```powershell
$python = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $python -IB -S os-image/tests/linux_notes13/test_linux_notes13.py
& $python -IB -S os-image/tests/linux_notes13/bundle.py --verify
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S os-image/tests/linux_notes13/test_linux_notes13.py
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S os-image/tests/linux_notes13/bundle.py --verify
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S -X pycache_prefix=/mnt/d/hive-work/genesis-checks-1217/linux-notes13/absent os-image/tests/linux_notes13/trusted_312.py --synthetic-recovery
```

For reconstruction only when the supplement is absent, use `bundle.py
--build` in place of `--verify`. This creates the fixed target exclusively,
requires the reviewed roster and reproduces the bytes before reading them
back. All commands must honor a STOP marker in the project, packet or
scratch guard paths. The host controller remains responsible for checking
STOP while any guest is running.
