# T3 guest probe (opt-in companion trial, personal use only)

Guest program for a **future** trial of Ian's stock installed T3 0.1.16 in a disposable 6 GiB, no-NIC Debian RAM guest with no
user or provider state. **NEW** files only: `probe.py`, `test_probe.py`, this README. Nothing here was run against the app, a
guest, a chroot, a mount, a network, a device, user data or secrets. No launch approval, no license clearance, no release claim.
The archive stager and the QMP host are built separately; this file is the contract they must satisfy and validate against.

| File | Role |
| --- | --- |
| `probe.py` | stdlib-only guest program; also a small host-side `decode` / `accept` for the frame |
| `test_probe.py` | synthetic tests, a scripted fake in place of the system, poison on every live call |

Replay (offline; the test module refuses any other interpreter):

```powershell
$python = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $python -IB os-image/tests/t3guest/test_probe.py -v
wsl.exe -d hexgenie -u hexgenie --exec /usr/bin/python3 -IB -S os-image/tests/t3guest/test_probe.py -v   # same tests, no live action
```

## What the guest must provide (the unit is supplied separately)

* Program `/usr/lib/hexgenie-t3/probe.py`, run as `python3 -IB -S /usr/lib/hexgenie-t3/probe.py` (argv is exactly that one path),
  `User=65534 Group=65534`, no group beyond the primary group (65534 may also appear once in the supplementary list), parent PID 1, **after** `lo` is up.
* `CapabilityBoundingSet=` (empty), `AmbientCapabilities=` empty, `NoNewPrivileges=yes`: the probe requires all five `Cap*` sets
  to be zero and `NoNewPrivs: 1` in `/proc/self/status`. `PrivateDevices=yes`, `RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6`
  (it needs loopback TCP), `RestrictSUIDSGID`, `LockPersonality`, `StandardInput=null`, `StandardOutput=tty` + `TTYPath=/dev/ttyS0`
  (fd 1 must be a character device), `StandardError=null`, `KillMode=control-group`, `TasksMax`/`MemoryMax`/`TimeoutStartSec`
  (cgroup limits are the unit's job; the probe sets only `RLIMIT_CORE=0`, `FSIZE=1 GiB`, `NOFILE=4096`).
* `RuntimeDirectory=hexgenie-t3` with mode `0700` owned by 65534, **empty** at start (`/run/hexgenie-t3`). The probe makes
  `home t3 tmp xdg/{config,data,cache,state,run}` below it and points `HOME`, `T3CODE_HOME`, `TMPDIR`, `XDG_*` there.
* `/opt/hexgenie-t3/` = the stripped `t3-0.1.16-linux-x64/` tree, **root:root**, directories `0555`, files `0444`/`0555`, no links,
  no setid, no write bits, no hard links. The probe walks it with `lstat`/`O_NOFOLLOW`, hashes every file, rebuilds the
  `t3package` `index.tsv` rows and requires the pinned digest. It adds the archive prefix and original owner-write
  bit back only in the index comparison. It verifies ownership, permissions and content. Mount flags are untested.
* Kernel command line with exactly one `hexgenie.challenge=<32 lowercase hex>` (at least two distinct bytes), a fresh `boot_id`
  (UUID version 4) and uptime <= 900 s. Single interface `lo` UP+LOOPBACK, no route rows, no non-loopback socket.
* No credential-looking environment variable *names* (`KEY TOKEN SECRET PASSW CREDENTIAL AUTH COOKIE SESSION`; values are never read)
  and none of `claude codex gemini opencode cursor-agent cursor copilot aider goose` in `/usr/bin /bin /usr/local/{bin,sbin} /usr/sbin /sbin`.

## What it does (order is fixed; any failed gate means the app is never executed)

1. **Preflight** (`python identity caps serial network cmdline boot env providers state limits`).
2. **Tree** (`tree binary client_file`): whole-tree digest equals `8ea6e155...87cd1` (4698 rows); `t3` is 170626673 bytes, source mode 0755 and guest mode 0555,
   SHA-256 `2b1bf684...f3957`; `client/index.html` is 23678 bytes, SHA-256 `3a391f2e...a25f75`.
3. **`t3 --version`** as a direct child (`version`): own session and process group, no shell, `stdin` null, output drained and
   only the first 512 bytes matched for the token `0.1.16` (exit 0), then the group is killed and verified gone.
4. **`t3 --mode web --host 127.0.0.1 --port 3773 --no-browser`** (`launch sockets`): output to `/dev/null`, whitelisted env only
   (`PATH=/usr/bin:/bin`, `HOME`, `T3CODE_HOME`, `TMPDIR`, `XDG_*`, `T3CODE_DISABLE_AUTO_UPDATE=1`, `T3CODE_TELEMETRY_ENABLED=false`,
   `T3CODE_OTEL_SDK_DISABLED=true`, `DO_NOT_TRACK=1`). Port 3773 must be free first; it must start listening within 90 s; every
   listener and every bound UDP socket in the namespace must be loopback; the 127.0.0.1:3773 listener's inode must belong to a
   process in the child's process group.
5. **One `GET /`** (`get body xfo csp`) over `http.client.HTTPConnection`, no proxy, no redirect following, 20 s: status must be 200,
   body <= 256 KiB and complete, SHA-256 equal to the archive's `client/index.html`, exactly one `X-Frame-Options: DENY`, exactly one
   `Content-Security-Policy` whose single `frame-ancestors` directive is exactly `'none'`. No other route, no provider job, no key pairing.
6. **Stop and inspect** (`stop residue`): SIGTERM then SIGKILL to the whole group; group must be gone; no non-zombie process owned
   by uid 65534 other than the probe; listeners back to the pre-launch set; nothing accepts on 3773.

Budgets (monotonic): total 300 s, tree 150 s (539 MB are hashed), version 30 s, startup 90 s, GET 20 s, stop 8 s per signal.

## Wire API (host validates independently)

One line on stdout (the serial console), emitted once, **only** after cleanup:

```
HX_T3_V1:<canonical JSON, ASCII only, no spaces, keys sorted>\n
```

Whole line including prefix and newline <= **2048** bytes (real frames are about 900). Exactly one `\n`. Re-encoding the parsed JSON with
`json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)` must reproduce the bytes. Keys, exactly these 18:

| Key | Type |
| --- | --- |
| `schema` | `"hexgenie-t3-probe-v1"` |
| `status` | `"PASS"` iff every value in `checks` is `true`, else `"FAIL"` |
| `challenge` | the 32-hex token from `/proc/cmdline`, or `null` if it could not be read |
| `boot_id` | UUID v4 string or `null` |
| `checks` | object with exactly these 23 boolean keys: `python identity caps serial network cmdline boot env providers state limits tree binary client_file version launch sockets get body xfo csp stop residue` |
| `app_sha256`, `tree_sha256`, `body_sha256` | 64 lowercase hex or `null` (what was observed, not what was expected) |
| `version` | `"0.1.16"` or `null` |
| `http_status`, `body_bytes`, `extra_listeners`, `state_entries`, `mem_mib`, `block_devices`, `elapsed_ms` | non-negative integer <= 10^9 or `null` |
| `xfo` | `absent \| multiple \| DENY \| other` |
| `csp_frame_ancestors` | `absent \| multiple \| none \| self \| other` |

`mem_mib`, `block_devices` (not `loop*`/`ram*`/`zram*`) and `extra_listeners` are **observations**, not checks: the host decides whether
about 5888 MiB, 0 and 0 are right for its guest. The frame never carries log text, exception text, paths, environment values, keys,
usernames or hostnames; a failure only flips a `checks` flag. A guest that prints nothing, prints more than one line, a line with other
bytes, or a line that is not canonical is a failed trial.

Host acceptance (re-implement; `probe.accept(line, challenge, boot_id)` is a reference): canonical and well formed; `challenge` equals the
value the host put on the command line and `boot_id` is new for this boot (the guest cannot prove freshness against earlier boots; it
only checks UUID v4 and uptime); `status == PASS`; `app_sha256 == 2b1bf684...f3957`; `tree_sha256 == 8ea6e155...87cd1`;
`version == "0.1.16"`; `http_status == 200`; `body_sha256 == 3a391f2e...a25f75`, `body_bytes == 23678`; `xfo == "DENY"`;
`csp_frame_ancestors == "none"`; plus the host's own disk, memory and NIC arguments for the VM it launched.

## Risks and known blockers (honest)

1. **Nothing observed.** The app was never executed, so these are guesses to be confirmed on the first opt-in run: `--version` prints
   `0.1.16` on stdout or stderr and exits 0 (otherwise `version` is false); `--mode web` listens only on `127.0.0.1:3773`; `GET /` returns
   200 with the byte-identical `client/index.html` (if the server injects anything, `body` is false and `body_sha256` shows what was served);
   the guard headers are `DENY` plus `frame-ancestors 'none'` (a `'self'` policy fails `csp`, by design, and is visible in the frame).
2. **Provider absence is name-based** (fixed list of CLI names in standard directories); a provider in another place or one built into
   the binary is not detected. The probe starts no provider session, so absence of use is by construction, absence of capability is not proven.
3. **App state is in the guest only.** The app may write below `T3CODE_HOME` while running; the probe reports a bounded entry count
   (`state_entries`) and does not read it. `RuntimeDirectory` removal at unit stop is what erases it; the probe does not delete it.
4. **TOCTOU.** The tree is hashed, then the binary executes. Root ownership and no write path for uid 65534 make that benign, but a guest that lets
   65534 write to `/opt/hexgenie-t3` fails the walk (mode/ownership) instead of being re-hashed after launch.
5. **Process residue is uid-based.** A leaked process that changed uid, or one in a different PID namespace, would not be seen; the unit's
   `KillMode=control-group` is the backstop, not this check. A zombie is ignored.
6. **Time.** Hashing 539 MB plus two app runs should fit the 300 s budget on a 6 GiB guest, but no timing was measured.
7. **Host Python tests only prove logic.** The fake mirrors what `/proc`, `/sys` and `http.client` are documented to return; the real
   kernel formats (for example `/proc/net/tcp6`, the `lo` flags value) are unverified until a guest runs the probe.
8. **Bytes of `probe.py` are not pinned here.** The stager should record the SHA-256 of the staged `probe.py` and the host should check it.
