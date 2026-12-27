"""Compare a known Wayland pattern across the lifetime of the kiosk on an isolated proof."""
import argparse
import base64
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import threading

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import lab
import session_probe

FILES = ("lab.py","guest_check.py","session_probe.py","display_case.py","display_lab.py")
need = lab.require


def parameters(delay=0):
    need(type(delay) is int and delay in (0,45), "Use an immediate or 45-second first launch")
    files = {"hx.guest": (HERE/"guest_check.py").read_bytes(),
             "hx.session": (HERE/"display_case.py").read_bytes(),
             "hx.widget": session_probe.GTK.encode("utf8"),"hx.delay":str(delay).encode("ascii")}
    unit = lab.UNIT.replace("@IMPORTS@", "\n".join("ImportCredential="+x for x in files))
    unit = unit.replace("@ENTRY@", "hx.session")
    files.update({"systemd.extra-unit.hx-creator-audit.service":unit.encode(),
                  "systemd.unit-dropin.multi-user.target":b"[Unit]\nWants=hx-creator-audit.service\n"})
    args = ["-smbios","type=1,product=HX-Creator-Proof"]
    for name, content in files.items():
        data = base64.b64encode(content).decode("ascii")
        args += ["-smbios",f"type=11,value=io.systemd.credential.binary:{name}={data}"]
    need(sum(map(len,args)) < 60000, "Payload too large")
    return args


def signatures():
    return {f:sha256((HERE/f).read_bytes()).hexdigest() for f in FILES}


def available():
    lab.idle()
    need(shutil.disk_usage("/mnt/d").free >= 9 << 30, "D: reserve")
    need(shutil.disk_usage("/mnt/c").free >= 16 << 30, "C: reserve")


def trial(args):
    # Keep the standard launcher's original source intact for its hash-bound replays.
    os.environ["HX_BUILD_SLOT"] = args.slot
    sys.path.insert(0,str(lab.IMAGE))
    import kvm_runner as k
    import disk_builder as d
    d.guard()
    available()
    need(k.WORK == Path.home()/("hx-isolated-"+args.slot), "Unexpected workspace")
    doc = k.WORK/"build-result.json"
    need(all(p.is_file() and p.resolve() == p for p in (doc,k.RAW)), "Require plain proof files")
    build = json.loads(doc.read_bytes())
    source = build["payload"]["provenance"]
    need(build["pass"] is True and build["build_mode"] == "proof" and build["include_test_overlay"] is True
         and source["source_commit"] == args.commit and source["tree_dirty"] is False
         and Path(build["raw"]) == k.RAW and build["raw_sha256"] == args.sha256, "Wrong proof")
    lab.message("checking",commit=args.commit,slot=args.slot,raw=args.sha256)
    need(k.sha256_file(k.RAW) == args.sha256, "Backing digest mismatch")
    available()
    d.guard()
    bound = signatures()
    try:
        with tempfile.TemporaryDirectory(prefix="display-",dir=k.WORK) as temp, lab.file_limit(256 << 20) as cap:
            folder = Path(temp)
            overlay, serial, records = (folder/s for s in ("trial.qcow2","serial.log","events.log"))
            meta = k.create_trial(overlay)
            command = lab.audit_channel(k.boot_argv(3,serial,trial=overlay),serial,records)+parameters(args.delay)
            drive = command[command.index("-drive")+1]
            need(command.count("-nic") == 1 and command[command.index("-nic")+1] == "none"
                 and command.count("-drive") == 1 and "format=qcow2" in drive and str(overlay) in drive
                 and meta["format"] == "qcow2" and meta["full-backing-filename"] == str(k.RAW)
                 and not set(command).intersection(("-net","-netdev","-virtfs","-fsdev"))
                 and signatures() == bound, "Unexpected launch")
            lab.message("launch",format=meta["format"],file_limit=cap,mode="display_isolation",
                        delay=args.delay,scripts=bound,widget_sha256=sha256(session_probe.GTK.encode()).hexdigest())
            done = threading.Event()
            watcher = threading.Thread(target=lab.relay, args=(records,done), daemon=True)
            watcher.start()
            try:
                rc, err, wall, content = k.run_qemu(command,serial,2700)
            finally:
                done.set()
                watcher.join()
            health = k.marker(content,"HX_HEALTH:") or {}
            events = records.read_bytes() if records.is_file() else b""
            ok = (rc == 0 and health.get("pass") is True and b'"event":"finished"' in events
                  and b'"event":"lab_error"' not in events and not err and bound == signatures())
            lab.message("vm_end",rc=rc,wall=wall,health=health.get("pass"),completed=ok,
                        **lab.health_evidence(health),qcow_bytes=overlay.stat().st_size,
                        event_bytes=len(events),events_sha256=sha256(events).hexdigest(),
                        stderr_bytes=len(err),console_sha256=k.sha256_file(serial))
    finally:
        after = k.sha256_file(k.RAW)
        lab.message("backing",sha256=after,unchanged=after==args.sha256)
        need(after == args.sha256, "Backing changed")
    return 0 if ok else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("slot")
    ap.add_argument("commit")
    ap.add_argument("sha256")
    ap.add_argument("--delay", type=int, choices=(0,45), default=0)
    args = ap.parse_args()
    need(sys.flags.isolated and sys.dont_write_bytecode and sys.platform=="linux" and os.getuid()!=0
         and Path.home()==Path("/home/hexgenie") and os.environ.get("WSL_DISTRO_NAME")=="hexgenie",
         "Use only the unprivileged hexgenie WSL account with -IB")
    need(re.fullmatch("[a-z][a-z0-9-]{1,63}",args.slot) and re.fullmatch("[a-f0-9]{40}",args.commit)
         and re.fullmatch("[a-f0-9]{64}",args.sha256), "Bad arguments")
    with lab.proof_lock(Path.home()/".hx-os-first-1226-proof.flock"):
        raise SystemExit(trial(args))
