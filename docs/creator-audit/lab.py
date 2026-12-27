"""Boot only a disposable qcow2 child of a hash-identified, networkless HIVE proof image."""
import argparse
import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import threading
import time

HERE = Path(__file__).resolve().parent
IMAGE = HERE.parents[1]/"os-image/debian13_desktop"
UNIT = """[Unit]
Description=Creator continuity exercise on a disposable proof overlay
ConditionVirtualization=vm
ConditionPathExists=!/etc/initrd-release
ConditionPathExists=/etc/systemd/system/hexgenie-focus6-proof.service
After=hexgenie-healthcheck.service
Requires=hexgenie-healthcheck.service
Before=hexgenie-focus6-proof.service

[Service]
Type=oneshot
@IMPORTS@
ExecStart=/usr/bin/python3 -IB %d/@ENTRY@
TimeoutStartSec=1800
StandardOutput=journal+console
"""


def require(ok, why):
    if not ok:
        raise SystemExit(why)


def message(event, **values):
    stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    print(json.dumps(dict(event=event, observed_utc=stamp, **values)), flush=True)


def trial_files(recovery=False,session=False,draft=False):
    require(sum(map(bool,(recovery,session,draft)))<=1,"Choose one proof profile")
    scripts = {"hx.guest":"guest_check.py"}
    if draft:
        # Only the recovery credentials are admitted by this non-media profile.
        scripts["hx.recovery"]="draft_stop.py"
    elif recovery:
        scripts["hx.recovery"]="desktop_recovery.py"
    elif session:
        scripts["hx.session"]="session_probe.py"
    else:
        scripts.update({"hx.media":"media_probe.py","hx.editor":"editor_probe.py","hx.mov":"mov_probe.py"})
    return scripts


def trial_parameters(recovery=False,session=False,draft=False):
    # systemd 257 accepts transient QA units and data through QEMU SMBIOS type 11.
    # There is no disk edit, login override, host port mapping, or change to the production payload.
    files=trial_files(recovery,session,draft)
    entry="hx.recovery" if (recovery or draft) else "hx.session" if session else "hx.guest"
    unit=UNIT.replace("@IMPORTS@", "\n".join("ImportCredential="+k for k in files)).replace("@ENTRY@",entry)
    data = {"systemd.extra-unit.hx-creator-audit.service": unit.encode(),
            "systemd.unit-dropin.multi-user.target": b"[Unit]\nWants=hx-creator-audit.service\n"}
    data.update({key:(HERE/name).read_bytes() for key,name in files.items()})
    args = ["-smbios", "type=1,product=HX-Creator-Proof"]
    for k,v in data.items():
        value = base64.b64encode(v).decode("ascii")
        args += ["-smbios", f"type=11,value=io.systemd.credential.binary:{k}={value}"]
    require(sum(map(len,args)) < 60000, "SMBIOS test payload too large")
    return args


def audit_channel(argv, serial, records):
    # Keep normal kernel output on ttyS0 and record only test data on ttyS1.
    require(serial != records and serial.parent == records.parent and records.name=="events.log"
            and not records.is_symlink() and not records.exists() and argv.count("-serial")==1
            and argv[argv.index("-serial")+1]=="file:"+str(serial), "Unexpected serial configuration")
    return [*argv, "-serial", "file:"+str(records)]


def relay(serial, finished):
    # Forward only our fixed test records. Never print the full console or any credentials.
    offset, pending = 0, b""
    while True:
        last = finished.is_set()
        if serial.exists():
            with serial.open("rb") as f:
                f.seek(offset)
                pending += f.read()
                offset = f.tell()
            lines = pending.split(b"\n")
            pending = lines.pop()
            for line in lines:
                if b"HX_CREATOR:" in line:
                    try:
                        row = json.loads(line.split(b"HX_CREATOR:",1)[1])
                        message("guest", row=row)
                    except (ValueError, UnicodeError):
                        message("unreadable_marker")
        if last:
            break
        finished.wait(.25)


def health_evidence(health):
    """Retain only named booleans and the integer mark-good code, including after a failed boot."""
    keys = ("root_ro","state_rw","no_inject_flag","coordinator_uds","apparmor_coordinator_enforce",
            "apparmor_sway_enforce","tcp_listeners_zero","sway_stop_bound")
    checks = health.get("checks")
    return {"checks": {k:checks[k] for k in keys if type(checks.get(k)) is bool} if isinstance(checks,dict) else {},
            "mark_good_rc": health["mark_good_rc"] if type(health.get("mark_good_rc")) is int else None}


def idle():
    for cmd in Path("/proc").glob("[0-9]*/comm"):
        try:
            name = cmd.read_text().strip()
            if name.startswith("python"):
                script = next((Path(p.decode()).name for p in cmd.with_name("cmdline").read_bytes().split(b"\0")
                               if p.endswith(b".py")), "")
                require(script not in ("disk_builder.py","kvm_runner.py","lab.py") or int(cmd.parent.name)==os.getpid(),
                        "Wait for the active image operation to finish.")
        except (OSError,UnicodeError):
            continue
        require(not name.startswith("qemu-system"),"Wait for the other VM to finish.")


@contextmanager
def proof_lock(path):
    """Share the builder's lock, including during slow backing-file verification."""
    import fcntl
    require(path.is_file() and not path.is_symlink() and path.resolve() == path,
            "Expected the existing private proof lock")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == 1
                and os.path.samestat(st, path.lstat()), "Unexpected proof lock identity")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("A private image job holds the proof lock. Wait for it to finish.")
        yield
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slot")
    parser.add_argument("commit")
    parser.add_argument("sha256")
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument("--desktop-recovery",action="store_true",help="Only the STOP and session repair drill")
    modes.add_argument("--session-test",action="store_true",help="Only non-root GTK display and null-sink probes")
    modes.add_argument("--draft-stop",action="store_true",help="Type fixed sample text in the proof and latch STOP")
    a = parser.parse_args()
    require(sys.platform == "linux" and os.getuid() != 0 and Path.home() == Path("/home/hexgenie"),
            "Use only the unprivileged hexgenie WSL account.")
    require(re.fullmatch("[a-z][a-z0-9-]{1,63}",a.slot) and re.fullmatch("[a-f0-9]{40}",a.commit)
            and re.fullmatch("[a-f0-9]{64}",a.sha256), "Invalid slot, commit or SHA-256")
    with proof_lock(Path.home()/".hx-os-first-1226-proof.flock"):
        return run(a)


@contextmanager
def file_limit(limit):
    # This lab process bounds the overlay, standard console and separate QA channel.
    # RLIMIT_FSIZE constrains growth, not reads of the much larger backing disk.
    import resource
    original = resource.getrlimit(resource.RLIMIT_FSIZE)
    cap = min(value for value in (limit, *original) if value != resource.RLIM_INFINITY)
    resource.setrlimit(resource.RLIMIT_FSIZE, (cap, original[1]))
    try:
        yield cap
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, original)


def run(a):
    os.environ["HX_BUILD_SLOT"] = a.slot
    sys.path.insert(0,str(IMAGE))
    import kvm_runner as k
    import disk_builder as d
    d.guard()
    idle()
    require(os.statvfs("/mnt/d").f_bavail*os.statvfs("/mnt/d").f_frsize >= 8*1024**3, "Low D: space")
    require(k.WORK == Path.home()/("hx-isolated-"+a.slot), "Unexpected workspace")
    doc = k.WORK/"build-result.json"
    for path in (doc,k.RAW):
        require(stat.S_ISREG(path.lstat().st_mode) and path.resolve() == path, "Require plain proof files")
    build = json.loads(doc.read_bytes())
    source = build["payload"]["provenance"]
    require(build["pass"] is True and build["build_mode"] == "proof"
            and build["include_test_overlay"] is True and source["source_commit"] == a.commit
            and source["tree_dirty"] is False and Path(build["raw"]) == k.RAW
            and build["raw_sha256"] == a.sha256, "Not the approved clean proof build")
    message("checking",commit=a.commit,slot=a.slot,raw=a.sha256)
    before = k.sha256_file(k.RAW)
    require(before == a.sha256,"Backing digest mismatch")
    idle()
    d.guard()
    try:
        require(os.statvfs("/mnt/d").f_bavail*os.statvfs("/mnt/d").f_frsize >= 8*1024**3, "Low D: space")
        with tempfile.TemporaryDirectory(prefix="creator-",dir=k.WORK) as tmp, file_limit(256*1024**2) as cap:
            folder = Path(tmp)
            trial, serial = folder/"trial.qcow2", folder/"serial.log"
            meta = k.create_trial(trial)
            # No RAUC test bundle, network device, shared folder, USB, real GPU or physical disk.
            records = folder/"events.log"
            profile=(a.desktop_recovery,a.session_test,a.draft_stop)
            argv = audit_channel(k.boot_argv(3,serial,trial=trial),serial,records) + trial_parameters(*profile)
            require(argv[argv.index("-nic")+1] == "none" and argv.count("-drive")==1
                    and "format=qcow2" in argv[argv.index("-drive")+1] and
                    meta["full-backing-filename"] == str(k.RAW), "unsafe launch")
            message("launch", format=meta["format"], file_limit=cap,
                    mode=("draft_stop" if a.draft_stop else "desktop_recovery" if a.desktop_recovery
                          else "session_test" if a.session_test else "continuity"),
                    scripts={n:k.sha256_file(HERE/n) for n in (*trial_files(*profile).values(),"lab.py")})
            done = threading.Event()
            watcher = threading.Thread(target=relay,args=(records,done),daemon=True)
            watcher.start()
            try:
                # Allow time for initial boot and the 600s health unit, the QA unit and shutdown.
                rc, err, wall, content = k.run_qemu(argv,serial,2700)
            finally:
                done.set()
                watcher.join()
            health = k.marker(content,"HX_HEALTH:") or {}
            events = records.read_bytes() if records.is_file() else b""
            ok = (rc == 0 and health.get("pass") is True and b'"event":"finished"' in events
                  and b'"event":"lab_error"' not in events)
            # Only preserve startup and failure descriptions relevant to this test service.
            details = [] if ok else [s[:320] for s in content.splitlines()
                if any(p in s for p in ("hx-creator-audit","hx.guest","SMBIOS","Refusing to run",
                    "Failed at step","credential","Traceback","SyntaxError","ImportError")) and len(s)<1024][-14:]
            message("vm_end",rc=rc,wall=wall,health=health.get("pass"),completed=ok,**health_evidence(health),
                    qcow_bytes=trial.stat().st_size,serial_bytes=serial.stat().st_size,
                    event_bytes=len(events),events_sha256=k.sha256_file(records) if events else None,
                    stderr=err[:320] if "io.systemd.credential" not in err else "SMBIOS argument rejected",
                    lab_messages=details,console_sha256=k.sha256_file(serial))
    finally:
        after = k.sha256_file(k.RAW)
        message("backing",sha256=after,unchanged=before==after)
        require(before == after,"Backing changed")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
