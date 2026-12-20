"""Proof-only local application. Uses only pinned image files in volatile mounts in the isolated VM."""
from __future__ import annotations

import json
import os
from pathlib import Path
import pwd
import re
import shutil
import socket
import struct
import subprocess
import sys
import time

TEST = Path(__file__).resolve().parent
HOSTS = ("flat", "pod", "browse")
D = Path("/usr/lib/hexgenie-hosted")
APP = "org.hexgenie.SocketProbe"
RUNTIME = "org.hexgenie.ProbePlatform"


def run(*args, timeout=60):
    proc = subprocess.run([str(a) for a in args], capture_output=True, text=True, timeout=timeout)
    if proc.returncode:
        raise RuntimeError(f"{args[0]} rc={proc.returncode}: " + (proc.stdout + proc.stderr)[-430:])
    return proc.stdout


def volatile(path):
    run("mount", "-t", "tmpfs", "-o", "size=768M,nodev,nosuid,mode=755", "tmpfs", path)


def fixture():
    # No download, third party image, pre-created evidence, or host installation. A synthetic
    # first-party fixture is copied into the test VM's volatile read-only deployments at boot.
    volatile(D)
    root = D / "pod"
    for name in ("usr/bin", "usr/lib", "usr/lib64", "etc", "tmp", "dev", "proc", "run", "sys/fs/cgroup", "var/tmp"):
        (root / name).mkdir(parents=True, exist_ok=True)
    for name in ("lib", "lib64", "bin"):
        (root / name).symlink_to("usr/" + name)
    py = Path("/usr/bin/python3.13")
    shutil.copy2(py, root / "usr/bin/python3.13")
    shutil.copytree("/usr/lib/python3.13", root / "usr/lib/python3.13", symlinks=True)
    shutil.copy2(TEST / "socket_probe.py", root / "usr/bin/hexgenie-app")
    (root / "usr/bin/hexgenie-app").chmod(0o755)
    for binary in [py, *Path("/usr/lib/python3.13/lib-dynload").glob("_socket*.so")]:
        for lib in re.findall(r"(/[^ ()\n]+) \(0x", run("ldd", binary)):
            dest = root / lib.lstrip("/")
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(lib, dest)
    for name in ("hosts", "resolv.conf", "hostname"):
        (root / "etc" / name).touch()
    (root / "etc/mtab").symlink_to("/proc/mounts")
    (root / "etc/passwd").write_text("root:x:0:0:root:/:/bin/false\n")
    (root / "etc/group").write_text("root:x:0:\n")
    shutil.copytree(root, D / "browse", symlinks=True)
    run("mount", "-o", "remount,ro,nodev,nosuid", D)


def flatpak_fixture():
    volatile("/var/lib/flatpak")
    out = Path("/run/hx-build")
    out.mkdir(mode=0o700)
    platform, app, repo = out / "runtime", out / "application", out / "repo"
    ref = RUNTIME + "/x86_64/stable"
    (platform / "files").mkdir(parents=True)
    (platform / "usr").mkdir()
    run("mount", "--bind", D / "pod/usr", platform / "usr")
    (platform / "metadata").write_text(f"[Runtime]\nname={RUNTIME}\nruntime={ref}\nsdk={ref}\n")
    (app / "files/bin").mkdir(parents=True)
    shutil.copy2(D / "pod/usr/bin/hexgenie-app", app / "files/bin/probe")
    (app / "metadata").write_text(
        f"[Application]\nname={APP}\nruntime={ref}\nsdk={ref}\ncommand=probe\n")
    run("flatpak", "build-finish", "--command=probe", app)
    for name, src, flags in ((RUNTIME, platform, ["--runtime"]), (APP, app, [])):
        bundle = out / (name + ".flatpak")
        run("flatpak", "build-export", *flags, repo, src, "stable")
        run("flatpak", "build-bundle", *flags, repo, bundle, name, "stable")
        run("flatpak", "install", "--system", "--noninteractive", "--bundle", "--no-deps", bundle)
    run("mount", "-o", "remount,ro,nodev,nosuid", "/var/lib/flatpak")


def launch(kind, listener):
    name = "hexgenie-hosted@" + kind + ".service"
    positive = False
    with subprocess.Popen(["systemctl", "start", "--wait", name], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL) as status:
        try:
            listener.settimeout(10)
            with listener.accept()[0] as peer:
                peer.settimeout(3)
                pid, uid, _ = struct.unpack("3i", peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                # The connecting process is the launcher, after systemd PrivateTmp.
                # Compare actual kernel inode identity before letting it exec the host.
                target = f"/proc/{pid}/root/tmp/.X11-unix/X98"
                positive = (uid == pwd.getpwnam("hx" + kind).pw_uid
                            and peer.recv(16, socket.MSG_WAITALL) == kind.encode("ascii")
                            and os.path.samefile(target, listener.getsockname()))
                peer.sendall(b"OK" if positive else b"NO")
        except OSError as exc:
            print("Display positive control:", type(exc).__name__, exc.errno, flush=True)
        status.wait(timeout=72)
    log = run("journalctl", "-b", "--no-pager", "-u", name, "-o", "cat", "-n", "30")
    rows = [json.loads(line[16:]) for line in log.splitlines() if line.startswith("HX_SOCKET_PROBE ")]
    if len(rows) != 1 or status.returncode:
        return {"pass": False, "rc": status.returncode, "diagnostic": log[-850:]}
    x = rows[0]
    x["same_display_socket"] = positive
    x["pass"] = (positive and x["display_alias"] in (1, 2, 13) and x["label"] in (f"hexgenie-host-{kind}//&hexgenie-launch-{kind} (enforce)",
                              f"hexgenie-launch-{kind}//&hexgenie-host-{kind} (enforce)") and x["uds"] in (1, 2, 13)
                 and x["policy"] in (1, 2, 13) and x["x11"] in (1, 2, 13) and x["unix"] == 0 and x["private"] and not x["display"]
                 and x["zero_caps"] and x["interfaces"] == ["lo"]
                 and x["no_new_privileges"] and x["ipv4"] in (1, 13, 97) and x["ipv6"] in (1, 13, 97)
                 and x["flatpak"] == (kind == "flat") and x["podman"] == (kind == "pod"))
    return x


def rules():
    blob = json.loads(run("nft", "-jn", "list", "table", "inet", "hexgenie_host"))
    counters = {}
    for item in blob["nftables"]:
        rule = item.get("rule", {})
        if rule.get("chain") != "output":
            continue
        name = rule["comment"]
        match, count, verdict = rule["expr"]
        assert match["match"]["left"] == {"meta": {"key": "skuid"}} and match["match"]["op"] == "=="
        assert match["match"]["right"] == pwd.getpwnam(name.split("-")[-1]).pw_uid
        assert verdict == {"drop": None} and name not in counters
        counters[name] = count["counter"]["packets"]
    return counters


def check_switch(c, enabled):
    result = c.ok("POST", "/api/system/offline-switch", {"enabled": enabled})
    assert result["offline_switch"] is enabled
    before = rules()
    users = ["hx" + h for h in HOSTS]
    expected = {"no-grant-" + user for user in users}
    if enabled:
        expected.update("offline-" + user for user in users)
    assert set(before) == expected, before
    # A loopback datagram under each actual UID, outside PrivateNetwork, tests the nft layer
    # independently. No physical network interface exists anywhere in this proof VM.
    for user in users:
        program = "import socket;socket.socket(socket.AF_INET,socket.SOCK_DGRAM).sendto(b'x',('127.0.0.1',9))"
        p = subprocess.run([sys.executable, "-IB", "-c", program], user=user, group=user, extra_groups=[],
                           timeout=5, capture_output=True)
        assert p.returncode in (0, 1)
    after = rules()
    for user in users:
        key = ("offline-" if enabled else "no-grant-") + user
        assert after[key] > before[key], key
    return {"enabled": enabled, "counters": after}


def verify(c):
    # Flatpak can create an empty .X11-unix in its own tmpfs. Test access to a
    # listening socket at a real display path, never the mere directory name.
    folder = Path("/run/hx-proof-display")
    folder.mkdir(mode=0o755)
    folder.chmod(0o755)
    address = str(folder / "X98")
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(address)
        try:
            os.chmod(address, 0o666)
            listener.listen(5)
            with socket.socket(socket.AF_UNIX) as control:
                control.connect(address)
                listener.accept()[0].close()
            return _verify(c, listener)
        finally:
            os.unlink(address)
            folder.rmdir()


def _verify(c, listener):
    out = {"pass": False, "x11_control": True, "apps": {}, "switch": [], "errors": []}
    c.ok("GET", "/api/health")
    out["reachable_before"] = True
    # A process under the same UID but outside the coordinator unit must also be denied.
    extra = subprocess.run([sys.executable, "-IB", "-c",
                            "import socket,sys\nsys.exit(socket.socket(socket.AF_UNIX).connect_ex('/run/hxpolicy/control'))"],
                           user="hexgenie", group="hexgenie", extra_groups=[], timeout=8, capture_output=True)
    out["same_uid_denied"] = extra.returncode == 13
    if not out["same_uid_denied"]:
        out["errors"].append("control socket group boundary not enforced")
    for enabled in (True, False, True):
        try:
            out["switch"].append(check_switch(c, enabled))
        except Exception as exc:
            out["errors"].append("nft: " + str(exc)[:400])
    for f in (fixture, flatpak_fixture):
        try:
            f()
        except Exception as exc:
            out["errors"].append(f.__name__ + ": " + str(exc)[:490])
    for kind in HOSTS:
        time.sleep(5.2)  # keep failure diagnostics in separate kernel audit windows
        try:
            out["apps"][kind] = launch(kind, listener)
        except Exception as exc:
            out["errors"].append(kind + ": " + str(exc)[:490])
    c.ok("GET", "/api/health")
    out["reachable_after"] = True
    out["pass"] = not out["errors"] and all(out["apps"][k]["pass"] for k in HOSTS)
    if not out["pass"]:
        denied = run("journalctl", "-b", "-k", "--no-pager", "-o", "cat")
        out["denied"] = [x[:390] for x in denied.splitlines() if "hexgenie-host" in x and "DENIED" in x][-21:]
    return out
