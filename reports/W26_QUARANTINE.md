# W26 | Withdraw a local skill preview

**EXTEND** the W11 Agent Skills evidence path with W08 file operations,
W04 grants and the incumbent DecisionGateway. This offline development trial
covers only part of HIVE-550, HIVE-593 and HIVE-598. It never installs a skill.
All records come from synthetic fixtures. Installation, publication, promotion,
live accounting, real pack signing and cosign verification are **NOT_RUN**.

## What the trial proves

The host pins the W11 integration, independent ACCEPT review, integrated test
log and earlier S9 baseline before parsing them. The baseline replays one input
and contributes zero sightings. W11's original and resumed PASS records show
two distinct work orders with different goals, inputs and output manifests.
They share one recipe and projection. The paused job's first invocation survives
resume. Attempts progress from two to three to four and terminal counts from
one to one to two. Evidence includes both audits, CSS coverage, archive names
and the chain checks. W11's own driver only emits these successful sighting
records after checking VERIFIED status. This trial reads those pinned results.
It does not reopen the former Store or rerun the jobs.

W11 checks its original SKILL.md and sidecar as inert data and still classifies
the two sightings as an X02 candidate. The cleartext inventory contains only
the candidate name, version, capability, synthetic scope, fixed application and
issuer labels, count, digest references and restrictions. No recipe, prompt,
source file, path, job identity, author, key or log leaves the proof reader.
Permitted operations are empty. License review remains open.

The isolated driver creates a new Ed25519 test key in memory and supplies
the verifier with an independent public key, source, application and expiry.
Only the exact inventory bytes are signed. W08 packs the inventory and detached
signature. The only untrusted input is a byte string. Verification uses the
original bytes and then requires exact agreement with a freshly derived
inventory and the host's own export digest. Even a valid signature cannot add
fields, change an attribution or earn credit. This is a local test identity.
Real pack provenance and trust remain unverified.

W04 checks separate short-lived grants for file_pack and file_unpack. Each
uses a new private directory with fixed filenames and create-only writes.
Only approved inputs are staged. W08 returns bytes or members in memory and
never extracts to disk. The only quarantine state is a digest in the child.
Interruption after authentication revokes the grant before unpacking. Idle
alone cannot resume. Explicit consent allows the same bytes to finish once.
Replay verifies again without another transfer. Revoking the renewed grant
clears the preview at the next boundary and closes the trial. No background
watcher runs. The fallback remains W11's original site.audit and site.preview
built-ins without a recipe. W11's pinned fallback exited zero. W26 never
invokes either tool or changes the registry.

## Limits and evidence

From the integration root with the pinned Windows 3.11 interpreter, run
`python -IB scaffold/runner/test_skill_quarantine.py` once per group below.
The local packet is `ledger/overseer/packets/W26-QUARANTINE/a1`.
All three builder commands and children exited zero.

| Group and log | Operations | Input bytes | Staged bytes | Verification ms | Trial s | Wall s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| test · builder-test.log | 8 | 1992 | 1314 | 46.967 | 0.153 | 2.312 |
| contract · builder-contract.log | 22 | 664 | 1314 | 15.469 | 0.131 | 2.279 |
| security · builder-security.log | 48 | 25774 | 650 | 364.699 | 0.497 | 2.619 |

Operations count export and receive attempts up to 48 per child. Input
counts bytes admitted for ZIP inspection, capped at 49,152 total and 1,536
per archive. The exact two members allow 1,024 inventory bytes and a 64-byte
signature. W08's own pre-validation caps apply while parsing, including 32
entries, 65,536 bytes per file and 262,144 expanded bytes total. At most two
file transfers can stage 2,624 logical bytes combined plus the separate fixed
policy fixture. These counts exclude proof and dependency reads. Verification
times sum ZIP inspection, signature and evidence checks reached on accepted
and rejected inputs. Trial time includes the controls. The driver checks a
15-second deadline and the launcher bounds the single child at 40 seconds.
Wall time includes preflight, imports, process exit and scratch removal.
No models, paid calls or GPU work were requested. RAM and VRAM peaks are
unknown. The fixture supplies no hardware measurements.

- Test measured a 586-byte inventory, 664-byte archive, two real gateway
  calls, one quarantined digest, unchanged replay and withdrawal. A fresh
  signature can change the compressed size on another run.
- Contract exercised four missing or invalid consent values, four context
  denials, nine unavailable, stale or pressured resource samples, actual
  scratch STOP, revoked, expired and substituted grants, deadline and injected
  gateway refusal. Both workspace and ledger STOP are checked throughout.
- Security rejected 24 hostile inputs bearing valid test signatures, three
  content or signature substitutions, 15 archive controls and four issuer
  conditions. Cases include duplicate JSON fields, hidden keys, instructions,
  extra rights, altered evidence, foreign scope, nested archives, traversal,
  aliases and expansion limits. After exhausting the budget even a valid
  archive was denied. Neither negative group imported anything.

The launcher checks W05 and W19, the interpreter, lock, relevant RECORDs,
209 dependency files including native libraries and the W04 bridge pins.
Only W06's pinned assess function and constants are loaded from its source
to avoid importing live probes and the pipeline. Its inputs are synthetic.
The isolated child uses a private profile with HIVE_RESOURCE_FIXTURE=1,
a restricted environment, disabled site startup and a Python audit hook.
All groups recorded zero audit violations. The hook provides regression
coverage. The trial has no OS sandbox and assumes a trusted single driver and
a stable private directory. It cannot establish protection against a
compromised host, secure memory erasure, persistent revocation, other ZIP
formats, real idle behavior, third-party packs, quality or legal rights.
No production format, new authority, release approval or live lane follows.
