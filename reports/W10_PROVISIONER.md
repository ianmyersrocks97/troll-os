# W10 | Private Syft trial on Windows

**EXTEND** the [S0-02 installer](../tools/install_pinned_tools.py) for the
[W10 acquisition](../docs/ACQUISITIONS.md). The offline adapter reuses
`scoped_collector._plain`, `_locked`, W04's `Grant` and W06's process owner.
Only the trusted packet driver can call `provision(grant)`. There is no
CLI, gateway activation, installer registry or HIVE queue connection.

## Offline procedure

Use Python 3.11 from `D:/hive-work/hx-resume-20261213/integration`.
The builder ran these commands in order. Logs and private trial directories
are relative to `ledger/overseer/packets/W10/a1/`.

| Command | Exit | Checks | Log |
|---|---|---|---|
| `python -IB tools/tests/test_provision_syft.py test` | 0 | 1 | builder-test.log |
| `python -IB tools/tests/test_provision_syft.py contract` | 0 | 5 | builder-contract.log |
| `python -IB tools/tests/test_provision_syft.py security` | 0 | 7 | builder-security.log |

The driver supplies the owner-scoped HX-W10 approval for
`stage_syft_offline`, no vault, a maximum 120 s expiry and the exact
`INPUT_DIGEST` over the pins, task inputs, flags and bounds. The absolute
destination must be a new `trial-<16 lowercase hex digits>/install` in this
packet. A session mutex excludes concurrent trials. The retained trial
directory consumes that destination even if installation fails.

The adapter locks and verifies `pins.yaml`, `s9-syft-pin.json`,
`requirements.lock`, the local S0-02 archive and the existing fallback.
It checks the official release digest before ZIP parsing, then all four
regular members against the capture. Only LICENSE and syft.exe are created.
The recorded Apache-2.0 license bytes match the captured upstream body.
GitHub metadata returned NOASSERTION. Signature, advisory, transitive
safety, licensing and release gates remain open.

## Observations and rollback

The private binary, license, config and manifest were held against writes at
launch. Only the Python cataloger ran, with `--select-catalogers=-file`.
The sole input was four pinned requirements. The verified result contained
dbos 3.7.0, psutil 7.2.2, uvicorn 0.56.0 and websockets 15.0.1, each
at `/requirements.txt`. The process took 2.390 s with exit 0 and empty stderr.
`trial-bee3b445483a8904/sbom.json` retained 11,064 bytes with SHA-256
`8ed29c65804f04bb52fdbc4d1a25fd2b9b9379e2891078069af7536e8f0daf11`.
Replay launched no second child. The fallback matched the pinned
binary digest before and after undo. The contract checked the prior
coordinator scan in `s9-syft-reference.json` as data. The builder ran only
the private binary.

`processes.owned_run` starts the child suspended, assigns it to a Job
Object and then resumes it. The guard polls revocation, expiry, STOP and 64 KiB output.
The owner enforces 20 s. Polls can overshoot, so success rechecks bounds,
stream digests and stop reason. Revocation stopped a real scan after 0.672 s
despite reported exit 0. The private profile, explicit configuration and
environment disable updates and remote lookups. The SBOM confirms the
remote package settings. There is no packet-level isolation proof.

Undo runs on scope exit, including cancellation. It verifies file identity,
link count and exact content before deleting by handle and removes only the
empty install directory. A failed write permits only the matching archive
prefix. A 4 KiB interruption left no install at `trial-169d6ea89b2e5726`.
The deliberate drift control retained a tiny synthetic invalid binary and
foreign marker under `trial-14b6fcc3c133cfcc/install` and withheld success.
After a crash or uncertain rollback, preserve that directory and evidence
for manual reconciliation. Never retry into it or recursively delete it.
A fresh approval must use a fresh directory. This assumes an exclusive
trusted workspace and driver. It cannot defend against hostile code inside
the driver or arbitrary concurrent writers.
