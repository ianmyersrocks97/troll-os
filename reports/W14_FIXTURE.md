# W14 | One offline workload for two candidate systems

**Local staging complete. Both guest trials NOT_RUN. W14 remains open.** No selection,
promotion, live route, VM access, OS build, installation, signing or boot took place.

**REUSE_EXACT** [HIVE-156 checker](../evals/hive_sql/sqlcheck.py) and public shop database
as used by [W09](W09_DEV.md). **EXTEND** [S0-09](../workorders/S0-09.md) test evidence
with a portable control. [W01](W01_OWNERSHIP.md) keeps Store, Executor, governance,
runtime verification and the durable pipeline as their respective owners. The fixture
makes no scheduling, verification-policy, eligibility or deployment decisions.

## Reproduce locally

Use the trusted Windows checkout at `D:/hive-work/hx-resume-20261213/integration`
and its original private coordinator packets. Run from that root.

```powershell
python -IB os-image/tests/test_comparison_fixture.py test
python -IB os-image/tests/test_comparison_fixture.py contract
python -IB os-image/tests/test_comparison_fixture.py security
```

Each exited 0. See private `ledger/overseer/packets/W14-FIXTURE/a1/builder-<mode>.log`.
The [controller](../os-image/tests/test_comparison_fixture.py) launched two separate
`-IB -S` children on this same device, each with a fresh challenge and profile.
The Linux entry used system wsl.exe, dedicated hexgenie distribution and account
(uid 1000), the exact DrvFS checkout and /usr/bin/python3. No shell or command from
a packet ran. These are development hosts, unrelated to the two target identifiers.

| Host | CPython | SQLite | Actual result |
|---|---|---|---|
| Windows | 3.11.9 | 3.45.1 | Archive reproduced, six observations matched |
| Ubuntu WSL2 x86_64 | 3.12.3 | 3.45.1 | Same bytes, same six observations |
| Windows direct fallback | 3.11.9 | 3.45.1 | Independent process checked original public files, same results |

The public count and alternate count both returned **40**. Subtraction returned **39**
and failed the expected count. The first two IDs were 1 and 2. The two descending
IDs 40 and 39 failed despite equal row count. The checker rejected a DELETE before
execution. Its read-only URI, query-only setting, authorizer, progress limit and
database pre/post hashes remain intact. The two ID cases are integrity controls.
This measures deterministic SQL portability only. Inspect, model inference and CPU
route performance are unmeasured.

## Payload and trust

In the trusted controller, `bundle()` returns 40,960 bytes of uncompressed USTAR,
SHA-256 `4b8cc3d638745bc469d55ec0888e70815ebf8dadd5c4aafb2ac97f4417f443df`.
`verify_archive(payload)` checks length and this external pin **before** opening the
tar and returns only these regular files, in order. Mode 0444, uid/gid/mtime 0,
empty owner, group and link names. No unpacking supplied paths. Python sources
accept exact LF or uniform CRLF checkout bytes and travel as LF. All other bytes
are exact. No second stored payload is needed.

| Member | SHA-256 |
|---|---|
| [comparison_fixture.py](../os-image/scripts/comparison_fixture.py) | `2c45773a531ecee1f61fcfd6a9c345fb10ea7c7714976b0cccb4ba236088cfd0` |
| cases.json | `3de9d461156ee49a183318752bd03fadbd602b541e4d5f803a9cb90d31a96ec5` |
| sqlcheck.py | `f238c18a5785de9ac762baa4a0c853e315d2a9da8e712b7316678bd08ad840ac` |
| shop.sqlite | `ddfc5b95960cdd83ff0e11d534a63225a613704443792fb8ef2ebed6d265a392` |

Host-only expected observations hash to
`16020698eac74ba0f043671ad47776882c394dbf58d36167680a73e4e013b9c8`.
JSON uses compact sorted ASCII, no newline. The host checks the complete ordered
wire result against its own expectations, including exact types, tool versions,
host, mode, one-use 128-bit trial challenge and measured file hashes. Result hashes
in the logs change each run. A checker rejection is a measured semantic negative.
Expired, missing, duplicated or modified evidence cannot yield a verdict. A guest
response alone proves neither its platform nor that a trial happened.

Checks cover substitutions, order, traversal, links, extra files, sidecars, malformed
EOL, changed claims and rejected actions. Fixed children have a 25 s timeout and
2 KiB output contract. Trial lifetime is 30 s. A STOP at root, ledger/overseer or
the fixture packet prevents progress at check boundaries. Abort on any error.
Remove only the created profile files by identity and verify the directory is gone.
Quarantine unexpected residue for review. An injected timeout exercised cleanup.
For fallback, `contract` also runs a clean Windows replay against the source owners
after rejecting synthetic bad archives. Keep a failed Linux comparison failed.
Trusted controller, Python installations, exclusive scratch access and a stable
checkout are assumptions. Audit denials and hashes alone cannot sandbox hostile code.

## Candidate references

The controller verifies the original W14/a1 packet hashes before using them.
`s9-local-tools.json` SHA-256 `0722e6d7f261e79b3d38e1ac6ee1d5eb2aee7a652beb90b289a8d50177cc8305`
records Ubuntu 24.04, historical QEMU 8.2.2+ds-0ubuntu1.20 and KVM metadata only.
Availability, dependencies and acceleration remain unproven. The prior lane exceeded
its time limit without extension. `s9-comparison-pins.json` SHA-256
`43fc5420fe98e0f10be553b649d864bb634da26b75876ac6f37c53a23b4bf413`
binds [W00](W00_BASELINE.md), W01, public inputs and the following two definitions.
The controller prints each complete candidate object's canonical SHA-256.

**Debian 13 trixie amd64** uses [live-build 1:20250505+deb13u1](https://packages.debian.org/source/trixie/live-build)
as a reference. The [source descriptor live-build_20250505+deb13u1.dsc](https://deb.debian.org/debian/pool/main/l/live-build/live-build_20250505+deb13u1.dsc)
has recorded SHA-256 `06a47dd5b8f1d451b3fa71d4ec9efeb85633dc4eae57478d8439621011214e49`.
It names `live-build_20250505+deb13u1.tar.xz`, 254340 bytes,
`1aad324e433d6cb6d038193252b74fd0ed1c1e1d7e1c6cf410c8fb09c5225b9e`.
The [official binary checksum page](https://packages.debian.org/trixie/all/live-build/download)
lists `live-build_20250505+deb13u1_all.deb`, 204276 bytes,
`58e09779881cbcc631c49ceb703413e0247a87db01823e597b2a1c40a2afd8f4`.
Only descriptor metadata and checksum leads were recorded. Archive and binary
retrieval, signature validation, dependency closure and build are outstanding.

**Fedora 44 bootc amd64** references [ublue image-template at 3f57ac2815cc499b3895f6d5cb4c24e1e128cebf](https://github.com/ublue-os/image-template/tree/3f57ac2815cc499b3895f6d5cb4c24e1e128cebf),
kernel `7.3.6-200.fc44.x86_64`, nvidia-open `620.85.02` and these registry references.

- `ghcr.io/ublue-os/base-main@sha256:cbc24b71350ac4fb91d44c8e27fc7dc71c16e4bd6265b085be034193d8f2e7be`
- `ghcr.io/ublue-os/akmods-nvidia-open@sha256:ce49b1e4fe09f9afa69bab910ab9422e9bb1df953ef40588b2ea52da03effc35`
- `quay.io/centos-bootc/bootc-image-builder@sha256:b928804ca5b4c221d420ce6c41e30874513175031a14da2226ea0f2f33ccf1e5`
- Builder amd64 child `sha256:f37d62fbfa007ef8f072610f9c7ddf6a06fa4d7a2991187cd943743b7e3e832e`

The historical image lacks a verified rebuild binding to the final 59-file manifest
`8c52fe934611732f4ac53080b4b362d5f5156930f650bfa0da7f9c615c334baf`.
Builder compatibility is untested.

## Later disposable VM protocol | both arms NOT_RUN

1. Require a newly authorized, bounded VM work order. Pin complete source, dependency,
   build, firmware, runtime and update paths for each arm. Obtain independently
   verified offline dev signatures and source-to-artifact attestations. Never use
   release keys or public logs. Enforce full image and payload SBOM, licence,
   vulnerability and secret scans before admission. No AGPL ships. Preserve counsel
   review before W20. The historical S0-09/a1 gates summary records OS FAIL
   (18 AGPL, 1,186 missing licences, 121 for review), LiteLLM BLOCKED (2 missing,
   1 for review), llama-swap BLOCKED (74 missing) and secret scan FAIL (53 findings).
   Rebuild and rescan all three from bound inputs. No old report clears a new build.
2. Obtain fresh resource admission through the existing governor. W00's 64 GiB RAM,
   31.6 GiB available and 615 MiB GPU free are historical only. Predeclare matching
   host, hypervisor, vCPU, CPU quota, RAM, storage cap, timeout, cold-cache policy
   and run count. Refuse absent headroom or limits. Use sequential fresh guests
   on the same device with counterbalanced order across repeats. No passthrough,
   host disks, host shares, credentials, clipboard, network, telemetry or owner data.
   Keep the immutable baseline and isolated disposable overlay per trial.
3. A separate trusted supervisor binds a new challenge to arm digest, signed guest
   digest, observed boot identity, tool versions, workload hash and start time.
   Verify policy rejects an unsigned control. Supply exactly the four verified
   member bytes in a fresh private read-only guest profile with no links, caches,
   siblings or SQLite sidecars. Verify driver hash externally before launch.
   From that profile as a non-root user with approved CPython and SQLite, the fixed
   recheck is `/usr/bin/python3 -IB -S comparison_fixture.py recheck`. Feed 32 lowercase
   hex challenge characters plus LF and EOF on stdin. Capture only the bounded JSON
   observation privately. Compare challenge, files and ordered observations to the
   trusted host oracle. Reject duplicate or stale responses. Recheck tree and hashes.
4. Record signed identity, build and cold-boot time, health, elapsed workload time,
   CPU time, peak RAM, storage footprint, exits and cleanup per trial. Separate
   S0-09 gateway/quadlet health and admitted CPU-route Inspect evidence are required
   for any route claim. No model ships. GPU and physical boot remain unmeasured.
   Verify a signed v2 with deliberate service health failure is detected, recover
   v1 via the arm's tested rollback mechanism and repeat health and fixture checks.
   Require v1 healthy → distinct v2 unhealthy → exact v1 healthy digest evidence.
   Debian needs a defined signed update and recovery mechanism before this trial.
   Fedora also needs verified bootc status, signature policy and rollback evidence.
5. Stop on STOP, failed isolation, limit, bad identity, unexpected effects or failed
   recovery. Preserve private sanitized evidence, discard only owned disposable
   resources and confirm shutdown and no residue. Require independent verifier
   repetition. Missing prerequisites are BLOCKED, unrun trials NOT_RUN, observed
   mismatches FAIL. Only complete verified runs can pass. D17(c) physical boot
   remains BLOCKED pending the owner's spare drive and separate authorization.
