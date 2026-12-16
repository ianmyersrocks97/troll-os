"""Compare measured boot observations. This is not a track 08 attestation.

The optional payload observations must be reviewed separately. No live
desktop, native input, sealed evaluation or application acceptance is inferred.
"""
from pathlib import Path
import hashlib
import json
import re
import subprocess
import sys


def require(condition):
    if not condition:
        raise ValueError("Invalid guest evidence")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def collect(path, revision):
    def source(name):
        content = subprocess.check_output(["git", "--no-optional-locks", "show",
                                           revision + ":os-image/scripts/" + name])
        return hashlib.sha256(content).hexdigest()
    require(path.resolve() == path and path.is_file() and path.stat().st_nlink == 1)
    report = json.loads(path.read_bytes())
    require(report["revision"] == revision and report["dirty"] is False)
    require(report["source_sha256"] == source("a2_guest_probe.py"))
    require(report["runner_sha256"] == source("a2_boot.py"))
    require(report["backing"] == "28680fe5b371a5a82ebf43a31926e086a168e59949d03969c5093e7071f90b7f")
    for flag in ["no_scratch", "observed", "preserved_backing", "previous_build_unchanged_metadata", "kvm"]:
        require(report[flag] is True)
    require(report["exit"] == 0 and report["termination"] == "normal")
    require(report["shutdown"] == [{"guest": True, "reason": "guest-shutdown"}])
    require(report["diagnostics"]["hx_a2:"] == 1)
    args = report["argv"]
    require(args.count("-nic") == 1 and args[args.index("-nic")+1] == "none")
    require("-nodefaults" in args and "-no-user-config" in args and "-sandbox" in args)
    require(not set(args).intersection({"-net", "-netdev", "-virtfs", "-fsdev", "-device"}))
    drives = [args[i+1] for i,x in enumerate(args) if x == "-drive"]
    require(len(drives) == 2 + int(bool(report["payload"])) + int(bool(report["model"])) + int(bool(report.get("carrier"))))
    expected_path="/mnt/d/hive-work/hexgenie-tasks/a2/14/guests/"+path.parent.name+"/tmp/"
    require(drives[0] == "file="+expected_path+"only-writable-guest.qcow2,format=qcow2,if=virtio,cache=writeback")
    require(all(x.endswith(",format=raw,if=virtio,readonly=on") for x in drives[1:]))
    guest = report["guest"]
    require(guest["challenge"] == report["challenge"] and guest["offline"] is True)
    require(guest["release"] == 44 and guest["host_mounts"] == 0 and guest["seed_read_only"] is True)
    expected = hashlib.sha256(b"retained\nstopped\nrefused\n").hexdigest()
    require(guest["result_sha256"] == expected)
    return dict(revision=revision, backing_sha256=report["backing"], challenge=report["challenge"],
                boot_id=guest["boot_id"], observation_sha256=digest(path),
                payload_sha256=report["payload"], payload_exit=guest.get("payload",{}).get("exit"),
                qemu_nic=args[args.index("-nic")+1], guest_offline_probe=guest["offline"],
                seed_read_only=guest["seed_read_only"], result_sha256=guest["result_sha256"])


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    require(Path.cwd() == root and len(sys.argv) == 4)
    revision = sys.argv[1]
    require(re.fullmatch("[a-f0-9]{40}",revision))
    require(all(re.fullmatch("[a-z]+[0-9]{1,2}", t) for t in sys.argv[2:]))
    paths = [root / "guests" / tag / "host-observed.json" for tag in sys.argv[2:]]
    rows = [collect(path,revision) for path in paths]
    ids = {r[k] for r in rows for k in ("boot_id", "challenge")}
    require(len(ids)==4 and all(re.fullmatch("[0-9a-f]{32}",x) for x in ids))
    print(json.dumps(dict(scope="Independent fresh-overlay observations only",
                          track08="unproven", runs=rows),sort_keys=True))
