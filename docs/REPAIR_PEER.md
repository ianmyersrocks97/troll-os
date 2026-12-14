# REC-01 Linux peer authentication

**EXTEND** the [existing exec transport](REPAIR_TRANSPORT.md). The connector is
unregistered. The selected Docker route and [Inspect acquisition contract](REPAIR_INSPECT_CANDIDATE.md)
remain unchanged. Live engine, scoring and holdout checks are **NOT_RUN**.

## Host contract

A trusted launcher owns one verified, unprivileged direct child per sample.
It supplies the original `subprocess.Popen` handle and a fresh abstract Linux
socket address `b"\0hive-repair-" + secrets.token_hex(16).encode()`. The child
itself must bind and listen on that address. Keep both inputs outside sample
control. Use the same PID, user and network namespaces and stable nonzero
user and group IDs. The launcher must exclude privileged executables,
descriptor sharing, independent child reapers and untrusted code in the host.

```python
with repair_peer(child, address) as connect:
    core = ExecCore(connect, exclusively_owned_id, pinned_image)
    # Finish transport work, including any cleanup, inside this scope.
```

The factory checks the child around pidfd capture. Nonblocking
`waitid(P_PIDFD, WEXITED | WNOHANG | WNOWAIT)` checks that specific child
before and after each connection, so PID reuse cannot revive a dead scope.
Every call opens a fresh nonblocking Unix stream and checks the connected
address and kernel `SO_PEERCRED` PID, UID and GID before handing it to
ExecCore. Lock acquisition uses the remaining monotonic budget, capped by
ExecCore's 600-second maximum. Expiry, unavailable kernel checks and a full
backlog all fail closed without retry. The factory sends no bytes.

The factory closes rejected streams and serializes pidfd closure with opens.
ExecCore sets its own I/O timeouts and closes successful streams. The launcher
retains child teardown and reaping responsibility. Abstract names have no
filesystem permissions. The listener must independently restrict clients.
Peer credentials identify the listener at listen time. They cannot prevent
same-user interference, descriptor transfer, later process changes or death
after handoff. This check grants no container authority and proves neither
isolation nor descendant teardown.

## Synthetic checks

From the integration root, run the following command once for each final
argument `test`, `contract` and `security`.

```powershell
wsl.exe --distribution hexgenie --user hexgenie --cd /mnt/d/hive-work/hx-resume-20261213/integration --exec /usr/bin/python3 -IB scaffold/transport/test_repair_peer.py test
```

The tests use short-lived local child processes and the existing synthetic
protocol responses. A same-user replacement binds the released name while
the original child stays alive and must receive EOF before any header.
UID/GID mismatch and root controls vary expected host IDs in memory.
No payload runs and no real privilege changes occur.
