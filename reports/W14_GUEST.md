# W14 | Disposable Fedora Cloud development guest

**EXTEND** [the offline W14 fixture](W14_FIXTURE.md) for the authorized local trial.
**REUSE_EXACT** its 40,960-byte USTAR, four public member hashes and six ordered
[SQL observations](../os-image/tests/test_comparison_fixture.py). The archive digest
is `4b8cc3d638745bc469d55ec0888e70815ebf8dadd5c4aafb2ac97f4417f443df`.
The independent host expectation hashes to
`16020698eac74ba0f043671ad47776882c394dbf58d36167680a73e4e013b9c8`.

## Coordinator evidence

On 15 December 2026 the coordinator cold-booted the pinned Fedora Cloud 44
x86_64 guest twice under KVM with two vCPUs and 2048 MiB. See the private
`ledger/overseer/packets/W14-GUEST/a1/` directories below, each containing
`host-observed.json` and `verified.json`.

| Trial | Linux boot ID | Elapsed through shutdown |
| --- | --- | ---: |
| boot1 | `2c208041-1f5f-43b9-910a-1d311e64316f` | 48.898 s |
| boot2 | `bb965534-9b59-4a6e-8325-5a05ddb6532e` | 49.250 s |

Different challenges, fresh markers, only loopback, UID/GID 65534, CPython
3.14.3 and SQLite 3.51.2 on both. A preliminary smoke boot established the
tool versions before the two measured trials. Both matched all six observations.
The two counts returned 40, subtraction returned 39 and failed comparison,
IDs 1 and 2 matched, descending IDs 40 and 39 failed comparison, and DELETE
was refused before execution.

QMP reported guest-requested shutdown, QEMU exited 0 and the host retained
no guest scratch for either trial. Both preserved the backing SHA-256
`28680fe5b371a5a82ebf43a31926e086a168e59949d03969c5093e7071f90b7f`.
The coordinator observed read-only systemd preset warnings at startup.
Full system health remains unverified.

W14 and W20 remain open. This trial covers the build environment only. Product image,
Debian comparison, inference, signed update, rollback, hardware boot and release
are outside its scope. Prior failed attempts and all acceptance gates still stand.

## Reproduce the host controls

From `D:/hive-work/hx-resume-20261213/integration` with the pinned Windows runtime,
run the [controls](../os-image/tests/test_guest_probe.py) separately.

```powershell
$python = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $python -IB os-image/tests/test_guest_probe.py test
& $python -IB os-image/tests/test_guest_probe.py contract
& $python -IB os-image/tests/test_guest_probe.py security
```

All three exited 0. See `builder-<mode>.log` in the private W14-GUEST/a1 packet.
These exercise deterministic seed generation, real read-only Windows SQL replay,
synthetic console parsing, tampering, stale challenges, STOP and size limits.
They do not start a guest.

## Trust and protocol

The trusted coordinator pins the Fedora backing image and boot tools, enforces
resource and time limits, and supplies a fresh, single-use 128-bit challenge
as 32 lowercase hex digits. Bind it to one live boot and signed image identity.
[guest_probe.py](../os-image/tests/guest_probe.py) `seed CHALLENGE` emits JSON
with LF NoCloud `user-data` and `meta-data` for read-only CIDATA. Use no network,
host shares, credentials, passthrough or persistent guest disk writes.

The fixed first-boot supervisor checks the archive digest before parsing it.
Only `comparison_fixture.py`, `cases.json`, `sqlcheck.py` and `shop.sqlite`
enter a fresh root-owned profile in `/run`. The SQL child
runs with cleared supplementary groups and environment, UID and GID 65534,
isolated CPython `-IB -S`, a 30-second deadline, 10 CPU seconds, 128 MiB address
space, zero core size and 2 KiB file size limit. The existing driver checks
hashes and read-only SQL behavior. The supervisor checks the file set and
digests before and after, removes the profile, and emits one base64 record
on ttyS0. Cloud-init requests poweroff. The code assumes a trusted guest
and fixed public inputs. These controls cannot contain arbitrary code.

Feed the complete raw serial stream to `check CHALLENGE` on stdin (4 MiB cap).
Require exit 0 and the expected canonical observation. The checker is stateless.
The coordinator must retire the challenge even on failure, reject reused boot IDs,
verify clean shutdown, discard disposable storage and rehash the backing image.
A serial record alone cannot establish provenance, freshness or shutdown.

Both repeat trials require `fresh_marker` to be true. Before SQL starts, the
supervisor rejects an existing `/var/tmp/hive-w14-guest-canary`, creates this
file exclusively with mode 0600, writes the challenge, flushes and calls
`fsync`, then checks the bytes. It leaves that marker inside the disposable
guest overlay. A subsequent clean boot must start without the previous marker.
The coordinator separately checks overlay disposal and backing integrity.
