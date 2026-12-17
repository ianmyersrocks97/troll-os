# T3 host checks (companion to `t3guest/`)

**Status: NOT_RUN.** Nothing calls `unit.py` yet: no host runner, stager or QMP launcher imports it or installs
`hexgenie-t3.service`. Neither file has ever run in a guest. The tests below prove logic and static unit text only.

| File | Role |
| --- | --- |
| `unit.py` | stdlib-only host acceptance of the guest's one serial frame; imports no guest code |
| `hexgenie-t3.service` | the systemd unit the guest image must ship to run `t3guest/probe.py` |
| `test_unit.py` | synthetic frames (built with `t3guest/probe.py`'s encoder) and static checks of the unit file |

Replay (offline; the test module refuses any other interpreter):

```powershell
$python = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $python -IB os-image/tests/t3host/test_unit.py -v
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S os-image/tests/t3host/test_unit.py -v
```

## `unit.py` API (the caller owns challenge issuance, durable burn accounting, QMP and teardown)

* `accept(console, challenge, spent_boot_ids)` returns a record rebuilt from trusted constants, or raises `ValueError`.
  Exactly one `HX_T3_V1:` marker on its own line, canonical JSON, all 23 checks true, every pin in `FIXED`, `mem_mib`
  5632–6144, `elapsed_ms` 1–300000, no fatal serial marker, the issued challenge, and one visible boot id not already
  spent (raw UUID or its SHA-256). Only the SHA-256 is added to `spent_boot_ids`, under a lock.
* `observed_boot_ids(console)` for burning identities of refused trials; never copy them to a receipt.
* `require_shutdown(qmp, returncode)`: the separate host-side QMP witness must match `QMP` exactly and QEMU must exit 0.
* `diagnostics(console)`: counters and failed check names only, never guest text.

## The unit against the `t3guest/README.md` contract

`test_unit.py` checks: `User=65534 Group=65534`, empty `SupplementaryGroups`, empty capability sets, `NoNewPrivileges=yes`,
argv exactly `/usr/bin/python3 -IB -S /usr/lib/hexgenie-t3/probe.py` and one `Exec*` line, `PrivateDevices`,
`RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6`, `RestrictSUIDSGID`, `LockPersonality`, stdin null, stdout tty on `/dev/ttyS0`,
stderr null, `KillMode=control-group`, `RuntimeDirectory=hexgenie-t3` mode 0700, no `Environment`, `TimeoutStartSec` >= the probe's
300 s budget, power-off on success and failure.

## Unverified (honest)

1. **`lo` up** relies on `PrivateNetwork=yes`, where systemd brings up loopback in the new namespace before `ExecStart`. The probe
   also requires `/sys/class/net` to list only `lo`; whether sysfs shows the private namespace under `ProtectKernelTunables` is unobserved.
2. **`/dev/ttyS0` under `PrivateDevices=yes` + `DevicePolicy=closed`.** systemd opens `TTYPath` for the service; whether that open
   passes the device filter on the target systemd version is unobserved.
3. **Budgets disagree, fail-closed:** the probe checks its 300 s budget only before launching the app and the unit allows 340 s, so a
   real run of 300–340 s is refused by `accept` as out of range. Decide on the first measured run.
4. `probe.py` bytes and this unit are not pinned by any stager yet.
