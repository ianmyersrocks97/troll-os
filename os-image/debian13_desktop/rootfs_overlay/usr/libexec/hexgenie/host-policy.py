#!/usr/bin/python3 -IB
"""Apply only the two built-in hosted-user policies. No shell, paths, IDs or rules from the caller."""
import os
import pwd
import socket
import struct
import subprocess

ADDRESS = "/run/hxpolicy/control"
USERS = ("hxflat", "hxpod", "hxbrowse")


def rules(offline, everything=False):
    # A single netlink transaction owns just this table. No grant exists for hosted networking.
    # The non-bypassable final drop also covers a missing, stale or interrupted Offline Switch.
    batch = ["destroy table inet hexgenie_host", "table inet hexgenie_host {",
             " chain output { type filter hook output priority -150; policy accept;"]
    if offline and everything:  # the real PC: every program, root's too. Only this PC talking to itself stays.
        batch.append('  oifname != "lo" counter drop comment "offline-all"')
    for user in USERS:
        uid = pwd.getpwnam(user).pw_uid
        if uid <= 0:
            raise ValueError("invalid hosted account")
        if offline:
            batch.append(f'  meta skuid {uid} counter drop comment "offline-{user}"')
        batch.append(f'  meta skuid {uid} counter drop comment "no-grant-{user}"')
    batch.append(" }")
    if offline and everything:  # and nothing passes through for a container or a virtual machine
        batch.append(" chain forward { type filter hook forward priority -150; policy drop; }")
    return "\n".join(batch + ["}", ""])


def install(offline, *, timeout=2):
    # Set on the real PC only (hexgenie-host-policy.service.d): the file says what was last made true.
    state = os.environ.get("HX_OFFLINE_ALL")
    subprocess.run(["/usr/sbin/nft", "-f", "-"], input=rules(offline, bool(state)), check=True, text=True, timeout=timeout)
    if state:
        with open(state + ".part", "w", encoding="ascii") as f:
            os.fchmod(f.fileno(), 0o644)
            f.write("offline" if offline else "online")
        os.replace(state + ".part", state)


def handle(peer):
    peer.settimeout(1)
    _, uid, _ = struct.unpack("3i", peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    # Only the coordinator has the per-unit hxpolicy supplementary group. The private
    # directory and socket require it; even a different process under its UID is refused.
    if uid != pwd.getpwnam("hexgenie").pw_uid:
        return
    data = peer.recv(2, socket.MSG_WAITALL)
    if data not in (b"0", b"1"):
        return
    install(data == b"1")
    peer.sendall(b"OK" + data)


def main():
    # A cold boot may load nft kernel modules from disk. Caller requests keep their 2 s bound.
    install(True, timeout=30)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
        if os.path.lexists(ADDRESS):
            os.unlink(ADDRESS)
        server.bind(ADDRESS)
        os.chmod(ADDRESS, 0o660)
        server.listen(4)
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as notify:
            path = os.environ["NOTIFY_SOCKET"]
            notify.sendto(b"READY=1", "\0" + path[1:] if path.startswith("@") else path)
        while True:
            peer, _ = server.accept()
            with peer:
                try:
                    handle(peer)
                except (OSError, subprocess.SubprocessError, ValueError, KeyError) as exc:
                    print("Hosted policy request refused:", type(exc).__name__, getattr(exc, "errno", None), flush=True)


if __name__ == "__main__":
    main()
