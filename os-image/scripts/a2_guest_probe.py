"""Runs only inside the disposable, networkless W14 guest via NoCloud."""
import base64
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import sqlite3
import subprocess
import tarfile

# challenge, payload_hash and payload_size are injected into this source by the launcher.
def emit(row):
    if globals().get("framed", False):
        import termios
        import time
        data = base64.b64encode(json.dumps(row, sort_keys=True, separators=(",", ":")).encode())
        digest = hashlib.sha256(data).hexdigest().encode()
        with open("/dev/ttyS0", "wb", buffering=0) as tty:
            tty.write(b"\nHX_A2:framed-v1\n")
            for _ in range(3):
                packet = b"\nHX_COPY:" + digest + b":" + data + b":HX_END\n"
                while packet:
                    size = tty.write(packet)
                    if not size:
                        raise OSError("serial write")
                    packet = packet[size:]
                termios.tcdrain(tty.fileno())
                time.sleep(0.4)
        return
    data = base64.b64encode(json.dumps(row, sort_keys=True).encode())
    with open("/dev/ttyS0", "wb", buffering=0) as tty:
        tty.write(b"\nHX_A2:" + data + b"\n")


def exercise():
    # Separate disposable store. Abort an uncommitted write by process exit.
    store = Path("/var/tmp/a2-profile")
    assert not store.exists()
    store.mkdir(mode=0o700)
    db = store / "state.db"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE receipt(task TEXT PRIMARY KEY)")
        conn.execute("INSERT INTO receipt VALUES ('retained')")
    trial = subprocess.run(["/usr/bin/python3", "-IBS", "-c",
        "import sqlite3,os; c=sqlite3.connect('state.db'); "
        "c.execute(\"INSERT INTO receipt VALUES ('fault')\"); os._exit(73)"], cwd=store)
    assert trial.returncode == 73
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT * FROM receipt").fetchall() == [("retained",)]
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    # Test actual stop acknowledgement and refusal of a later fixture command.
    child = """import sys,pathlib
stopped=False
for raw in sys.stdin:
    if raw.strip() == 'stop':
        stopped=True
        print('stopped',flush=True)
    elif not stopped:
        pathlib.Path('effect').write_text('unexpected')
    else:
        print('refused',flush=True)
"""
    result = subprocess.run(["/usr/bin/python3", "-IBS", "-c", child], cwd=store,
                            input=b"stop\nwrite\n", capture_output=True, timeout=10, check=True)
    assert result.stdout == b"stopped\nrefused\n" and not (store / "effect").exists()
    return hashlib.sha256(b"retained\n" + result.stdout).hexdigest()


def user_service(directory, identity):
    """Install only the pinned proof in this disposable, offline Fedora guest."""
    assert not sandbox and not model_mode and directory == Path("/opt/hx")
    tree = directory / "usr/lib/hexgenie-t3"
    app = Path("/usr/lib/hexgenie-t3")
    app.mkdir()
    # Keep the full 640 MiB archive in guest RAM. Only trusted files are mounted.
    subprocess.run(["/usr/bin/mount","--bind",tree,app],check=True)
    subprocess.run(["/usr/bin/mount","-o","remount,bind,ro,nodev,nosuid",app],check=True)
    unit = Path("/usr/lib/systemd/user/hexgenie-t3.service")
    with unit.open("xb") as f:
        f.write((directory / unit.relative_to("/")).read_bytes())
    unit.chmod(0o644)
    # Never run the RPM extraction or Git binary as root.
    subprocess.run(["/usr/bin/python3","-IB","git.py"],cwd=directory,user=identity.pw_uid,
                   group=identity.pw_gid,extra_groups=[],env={"HOME":identity.pw_dir,"PATH":"/usr/bin:/bin"},
                   capture_output=True,timeout=30,check=True)
    source=directory/"git"
    assert source.resolve()==source and source.is_file() and source.stat().st_nlink==1
    target=Path("/usr/local/bin/git")
    with target.open("xb") as f:
        f.write(source.read_bytes())
    target.chmod(0o755)
    if Path("/usr/sbin/restorecon").is_file():
        subprocess.run(["/usr/sbin/restorecon", unit, target],check=True,timeout=10)
    subprocess.run(["/usr/bin/systemctl","start","user@1000.service"],check=True,timeout=30)
    assert Path("/run/user/1000/systemd/private").is_socket()


def run_payload():
    identity = pwd.getpwnam("fedora")
    assert identity.pw_uid > 0
    directory = Path("/run/hx" if sandbox else "/opt/hx")
    directory.mkdir(mode=0o700)
    if not sandbox:
        # RAM-only payload inside this disposable VM. No writes to the backing disk.
        options = "size=3500M,mode=0700,nodev,nosuid" if model_mode else "size=1300M,mode=0700,nodev,nosuid"
        subprocess.run(["/usr/bin/mount","-t","tmpfs","-o",options,"tmpfs",directory],check=True)
    disk = Path("/dev/vdc")
    assert disk.is_block_device() and Path("/sys/block/vdc/ro").read_text().strip() == "1"
    with disk.open("rb") as stream:
        digest = hashlib.sha256()
        remaining = payload_size
        while remaining:
            block = stream.read(min(1048576, remaining))
            assert block
            remaining -= len(block)
            digest.update(block)
        assert digest.hexdigest() == payload_hash
    if not service and not builder:
        os.chown(directory, identity.pw_uid, identity.pw_gid)
    with disk.open("rb") as stream:
        with tarfile.open(fileobj=stream, mode="r|", bufsize=1048576) as archive:
            for entry in archive:
                assert entry.isfile() or entry.isdir()
                archive.extract(entry, directory, filter="data")
    if builder:
        assert not audit and not sandbox and not model_mode and not service
        assert directory == Path("/opt/hx") and directory.stat().st_uid == 0
        assert os.listdir("/sys/class/net") == ["lo"]
        # The only user-writable subtree within the staging tree is new scratch.
        for path in directory.rglob("*"):
            assert path.stat().st_uid == 0 and (path.is_file() or path.is_dir())
            path.chmod(0o555 if path.is_dir() else 0o444)
        scratch = directory / "work"
        scratch.mkdir(mode=0o700)
        os.chown(scratch, identity.pw_uid, identity.pw_gid)
        directory.chmod(0o555)
        marker = Path("/run/hexgenie-offline-builder")
        with marker.open("xb") as stream:
            stream.write(b"disposable offline staging only\n")
        marker.chmod(0o444)
    elif service:
        # During setup UID 1000 owns only the scratch directory and its signed
        # RPM output. System files are kept in the root-owned usr/ subtree.
        os.chown(directory, identity.pw_uid, identity.pw_gid)
        user_service(directory, identity)
    else:
        for path in directory.rglob("*"):
            os.chown(path, identity.pw_uid, identity.pw_gid)
    if audit:
        assert not sandbox and not service and not model_mode
        mount = Path("/mnt/hx-bootc")
        mount.mkdir(mode=0o755)
        assert Path("/sys/block/vdd/ro").read_text().strip()=="1"
        assert int(Path("/sys/block/vdd/size").read_text())*512 == 3868778496
        subprocess.run(["/usr/bin/mount","-t","squashfs","-o","ro,nodev,nosuid,noexec",
                        "/dev/vdd",mount],check=True,timeout=30)
        entries = [row.split() for row in Path("/proc/self/mounts").read_text().splitlines()
                   if row.split()[1] == str(mount)]
        assert len(entries)==1 and entries[0][:3]==["/dev/vdd",str(mount),"squashfs"]
        assert {"ro","nodev","nosuid","noexec"} <= set(entries[0][3].split(","))
    if model_mode:
        assert not sandbox
        assert Path("/sys/block/vdd/ro").read_text().strip()=="1"
        model = directory/"model.gguf"
        remaining=2793675360
        digest=hashlib.sha256()
        with Path("/dev/vdd").open("rb") as fd, model.open("xb") as out:
            while remaining:
                block=fd.read(min(remaining,1048576))
                assert block
                out.write(block)
                digest.update(block)
                remaining-=len(block)
            assert fd.read(416)==bytes(416)
        assert digest.hexdigest()=="13e6af49c47760a4f05cb438ca6d0828ff351f937e9f3fd78ae87a54b23c67d8"
        model.chmod(0o444)
        with (directory/"private-canary").open("xb") as canary:
            canary.write(os.urandom(32))
        (directory/"private-canary").chmod(0o400)
    if sandbox:
        assert (directory/"probe.py").is_file()
        # Guest-local service. No transient unit D-Bus properties or inherited
        # file descriptors. Read only the flushed, bounded synthetic result.
        unit = Path("/run/systemd/system/hx-freefall.service")
        result = Path("/run/hx-freefall-report")
        assert not result.exists()
        with unit.open("x") as stream:
            stream.write("""[Unit]
Description=Disposable offline Freefall development proof
After=basic.target
[Service]
Type=oneshot
User=fedora
Group=fedora
WorkingDirectory=/run/hx
PrivateNetwork=yes
PrivateDevices=yes
NoNewPrivileges=yes
RestrictAddressFamilies=AF_UNIX
ProtectSystem=strict
TemporaryFileSystem=/tmp:mode=1777
MemoryMax=1G
TimeoutStartSec=95s
TimeoutStopSec=8s
StandardInput=null
StandardOutput=truncate:/run/hx-freefall-report
StandardError=journal
ExecStart=/usr/bin/python3 -IB /run/hx/probe.py
""")
        subprocess.run(["/usr/bin/systemctl","daemon-reload"], check=True, timeout=15)
        args = ["/usr/bin/systemctl","start","hx-freefall.service"]
        options = {}
    else:
        assert (directory/"run.sh").is_file()
        args = ["/usr/bin/bash", "run.sh"]
        options = dict(user=identity.pw_uid, group=identity.pw_gid, extra_groups=[])
    assert identity.pw_uid == identity.pw_gid == 1000
    proc = subprocess.run(args, cwd=directory, **options, stdin=subprocess.DEVNULL, capture_output=True,
                          env={"HOME":identity.pw_dir,"USER":"fedora","PATH":"/usr/bin:/bin",
                               "LANG":"C.UTF-8","NO_PROXY":"*","DO_NOT_TRACK":"1",
                               **({"TMPDIR":"/opt/hx/work"} if builder else {}),
                               **({"XDG_RUNTIME_DIR":"/run/user/1000"} if service else {})},
                          timeout=420 if gateway and model_mode else 250 if audit else 230 if builder else 120)
    data = dict(exit=proc.returncode, stderr_sha256=hashlib.sha256(proc.stderr).hexdigest())
    if proc.returncode:
        # Only fixed diagnostics may leave the guest, never raw stdout or stderr.
        diagnostic = proc.stderr[:32768]
        if sandbox:
            journal = subprocess.run(["/usr/bin/journalctl", "-b", "-q", "--no-pager",
                "-u", "hx-freefall.service", "-n", "20", "-o", "cat"],
                capture_output=True, timeout=8)
            diagnostic += journal.stdout[:16384]
        if service:
            journal=subprocess.run(["/usr/bin/journalctl","-b","-q","--no-pager",
                                    "_SYSTEMD_USER_UNIT=hexgenie-t3.service","-n","40","-o","cat"],
                                    capture_output=True,timeout=8)
            diagnostic+=journal.stdout[:16384]
            allowed=("isolated development VM required","non-loopback interface","IPv4 route","IPv6 route",
                     "unsafe owner or permissions","indirect profile","profile replaced","supervised mode required",
                     "unexpected listener","listener is not the service","T3 readiness timeout","invalid main process")
            data["guard_errors"]=[msg for msg in allowed if msg.encode() in diagnostic]
        lower = diagnostic.lower()
        tags = ("permission denied", "not permitted", "access denied", "selinux", "failed at step",
                "exec", "user", "group", "uid", "gid", "pipe", "tty", "mount", "namespace",
                "unrecognized", "invalid", "unknown", "option", "property", "service", "unit",
                "transient", "failed", "bus", "disconnected", "file descriptor", "missing",
                "not found", "no such", "read-only", "denied", "importerror", "modulenotfounderror",
                "valueerror", "runtimeerror", "attributeerror", "traceback", "syntaxerror", "chdir")
        data["tags"] = [tag for tag in tags if tag.encode() in lower]
        data["error_lines"] = [int(n) for n in re.findall(
            rb'File "(?:/run/hx/probe.py|/opt/hx/probe.py|/usr/lib/hexgenie-t3/supervised.py|<stdin>)", line ([0-9]{1,5})',
            diagnostic)[:6]]
        data["stderr_bytes"] = len(proc.stderr)
    if sandbox and result.is_file():
        assert result.stat().st_size <= 4096 and result.resolve() == result
        proc.stdout = result.read_bytes()
    if proc.stdout.strip():
        values = json.loads(proc.stdout.strip().splitlines()[-1])
        assert type(values) is dict and len(values) < 65
        assert all(re.fullmatch("[a-z][a-z0-9_]{0,48}", k) and type(v) in (bool, int)
                   and abs(v) < 2**53 for k,v in values.items())
        data["checks"] = values
    return data


def verify():
    assert sorted(p.name for p in Path("/sys/class/net").iterdir()) == ["lo"]
    assert len(Path("/proc/net/route").read_text().splitlines()) == 1
    assert not any(s in Path("/proc/mounts").read_text()
                   for s in (" 9p ", " virtiofs ", " drvfs ", " cifs ", " nfs "))
    assert Path("/sys/block/vdb/ro").read_text().strip() == "1"
    assert Path("/sys/block/vda/ro").read_text().strip() == "0"
    assert 'VERSION_ID=44' in Path('/etc/os-release').read_text()
    return dict(challenge=challenge, boot_id=Path("/proc/sys/kernel/random/boot_id").read_text().strip().replace("-",""),
                offline=True, seed_read_only=True, host_mounts=0, release=44,
                squashfs=("squashfs" in Path("/proc/filesystems").read_text() or
                          any(Path("/usr/lib/modules",os.uname().release,"kernel/fs/squashfs").glob("squashfs.ko*"))),
                libraries={k:(Path("/usr/lib64")/k).is_file() for k in ("libgomp.so.1","libssl.so.3","libcrypto.so.3","libstdc++.so.6")},
                tools={k:bool(shutil.which(k)) for k in ("git","bootc","podman","node","python3","bash")},
                python_modules={k:bool(__import__("importlib.util", fromlist=["util"]).find_spec(k))
                                for k in ("cryptography","yaml","pip","venv")},
                free_mib=shutil.disk_usage("/").free//1048576)


stage = "isolation"
try:
    observation = verify()
    stage = "exercise"
    observation["result_sha256"] = exercise()
    if payload_hash:
        stage = "payload"
        observation["payload"] = run_payload()
    emit(observation)
except Exception as exc:
    import traceback
    emit(dict(challenge=challenge, failure=stage, category=type(exc).__name__,
              libraries=globals().get("observation",{}).get("libraries",{}),
              lines=[f.lineno for f in traceback.extract_tb(exc.__traceback__) if f.filename == "<stdin>"]))
