ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=2682a66680958aa52f00132130521403c57d07d1

**Criterion 1: satisfied.**
- All four runs return the same archive (`4b8cc3d6…`), the same four member hashes and the same six observations.
- The supervisor checks the archive hash before parsing it, then re-checks the member set and hashes before and after the SQL run.
- The SQL child runs as 65534/65534 with groups cleared, `env={}`, `-IB -S`, a 30 s timeout, and rlimits for CPU, AS, CORE and FSIZE.
- The guest has no network (`-nic none`, `/sys/class/net == ["lo"]`) and no accounts or shares. Isolation rests on the disposable guest plus UID, not on namespaces or seccomp, which is acceptable for fixed public inputs.

**Criterion 2: satisfied.**
- boot1 and boot2 use different challenges and different v4 boot IDs (`2c208041…`, `bb965534…`). Both report fedora:44, x86_64, Python 3.14.3, SQLite 3.51.2, uid/gid 65534 and `["lo"]`.
- Both have `fresh_marker` true and identical outputs.
- Both have KVM true, QMP `SHUTDOWN` `guest-shutdown`, QEMU exit 0 and `no_scratch` true. The backing hash is re-pinned after each boot, and the previous build's inode, mtime and size are unchanged.
- The seed medium is read-only, so the only writable guest layer was the overlay, which was deleted.
- Fault and recovery trials behave correctly:
  - fault1 produced `HIVE_W14_ERR:marker` with `observed` false.
  - recovery1 matched all six observations with a new boot ID.

**Criterion 3: satisfied.**
- The `check` control requires `raw == w14.wire(expected)` byte for byte, plus a single marker, a v4 boot ID and challenge binding.
- The negative and security controls cover duplicates, truncation, stale or other challenges, missing or extra fields, tampered members and digests, STOP, and oversize input.
- The contract, security and test runs and the W14 and W20 runs all exit 0 at the built SHA.
- The change adds only the three files in the diff and has no promotion or release path.

**Non-blocking defects:**
1. `uid`/`gid` in the guest record are hardcoded constants, not measured. The privilege evidence is the `preexec_fn` `require`, which would fail the run if it didn't hold.
2. `W14_GUEST.md` omits the fault1 and recovery1 trials that `guest-pair.json` lists.
3. The fault1 runner has a different hash (`ccb2b642…`) and is not in the packet, so how the marker pre-existed can't be checked here.
4. The control logs are single lines, so I can only confirm their exit codes.
5. Boot-ID reuse is left to the coordinator, as the report states.
