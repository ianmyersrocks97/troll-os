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
import tarfile


def require(condition):
    if not condition:
        raise ValueError("Invalid guest evidence")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


ROOT = Path(__file__).resolve().parents[2]
MEDIA = "/mnt/d/hive-work/hexgenie-tasks/a2/"
RAW = ",format=raw,if=virtio,readonly=on"
CARRIER = "19325ebe4179d3d487dc373b4c83c2e4c6539e13469a3d715c44b6426b99138a"
AUDIT = "26f1b7eabde1c029a7249dcc3eade03b1a554afe04f45ddce81b390dc0a57d59"
OVERLAYS = {
    "overlay1": "f9e926035db9054484c2e8f32c9617705447bbfde427b6df87786e710fcacafd",
    "overlay2": "6cb939f857ed48ffd46df927f4fd7a0ae40aca58bcd0f526e7b4a173e1a1c8c8",
}
# stop2 binds the same harness to the new supervisor and unit from 17 d59b31e3.
SERVICES = {
    "stop2": ("953b19502ed76518db6cf544e981f0c16d68d0e8de9742423f551f791a1bf907",
              "a99e0392e5297682ffd539a3197422e0764c8f2fd0f8778aaa9609ec35c6c5c0"),
    "user2": ("a043a20494a138daa76310d4df240574a46d5e7f2132c6e5dd47fe3cc888e899",
              "ef4c938996266610a1d18ad34bb1dbe288099a0e3e0908ad859744aaf6806b64"),
    "user3": ("7f3838ca357e2c8a14d4cf4f01f947ac12e3412d1fbaba6f4f280aacfad530af",
              "05bd70f051b98931d2662423331f1be0eeee8a693c31c495e6b9f18ff39c1c22"),
    "stop1": ("57947a796ac0c6325ad5734d14be802d2ca3e771ce57763ccf0736a275217ff5",
              "a99e0392e5297682ffd539a3197422e0764c8f2fd0f8778aaa9609ec35c6c5c0"),
}


def service_receipt(tag):
    archive = ROOT.parent / "17/artifacts" / ("t3" + tag + ".tar")
    require(archive.resolve(strict=True) == archive and archive.stat().st_nlink == 1)
    with archive.open("rb") as stream:
        payload = hashlib.file_digest(stream, "sha256").hexdigest()
        require(payload == SERVICES[tag][0])
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:") as tar:
            entries = {}
            for item in tar:
                require(item.isfile() and item.name not in entries)
                entries[item.name] = [item.mode, hashlib.file_digest(tar.extractfile(item), "sha256").hexdigest()]
    products = {k: v for k, v in entries.items() if k.startswith("usr/")}
    require(len(entries) == 4423 and len(products) == 4418)
    digest = hashlib.sha256(json.dumps(products, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    expected = ("c2232a63ab39e68ce4c91725d89538bc13511be2a74a1d190d2b4655403f87d4" if tag == "stop2" else
                "206fa295e85229de435e92b1480c02b01bc781cb6ab97d12c7afbf69f78d2e08")
    require(digest == expected)
    require(entries["user.py"][1] == SERVICES[tag][1])
    return dict(payload_sha256=payload, product_count=len(products), products_sha256=digest,
                unit_sha256=products["usr/lib/systemd/user/hexgenie-t3.service"][1],
                supervisor_sha256=products["usr/lib/hexgenie-t3/supervised.py"][1],
                harness={k: v[1] for k, v in entries.items() if k not in products})


def profile(report, tag, drives):
    def drive(name):
        return "file=" + MEDIA + name + RAW
    require(drives[1] == drive("14/guests/" + tag + "/tmp/cidata.raw"))
    if (tag.startswith("overlay") or any("integration/artifacts/overlay" in d for d in drives)
            or report.get("builder") or report["payload"] in OVERLAYS.values()):
        require(tag in OVERLAYS and report.get("builder") is True and report["payload"] == OVERLAYS[tag])
        require(report["service"] is False and report["sandbox"] is False)
        require(report["carrier"] is None and report["model"] is None)
        require(drives[2:] == [drive("integration/artifacts/" + tag + ".tar")])
        return dict(mode="stage-overlay")
    if report.get("carrier") is not None or tag.startswith("oci") or report["payload"] == AUDIT:
        require(report.get("carrier") == CARRIER and report["payload"] == AUDIT)
        require(report["service"] is False and report["sandbox"] is False and report["model"] is None)
        require(drives[2:] == [drive("14/artifacts/check_bootc_medium.tar"), drive("14/artifacts/bootc-media.sqfs")])
        return dict(mode="audit-carrier", carrier_sha256=CARRIER)
    require(not any("bootc-media.sqfs" in item or "check_bootc_medium.tar" in item for item in drives))
    if report.get("service") or tag in SERVICES or report["payload"] in {v[0] for v in SERVICES.values()}:
        require(tag in SERVICES and report["service"] is True)
        require(report["model"] is None and report["sandbox"] is False)
        require(report["payload"] == SERVICES[tag][0])
        require(drives[2:] == [drive("17/artifacts/t3" + tag + ".tar")])
        return dict(mode="t3-user", verified_service=service_receipt(tag))
    require(not any("17/artifacts/t3" in item for item in drives))
    return dict(mode="nanbeige" if report["model"] else "sandbox" if report.get("sandbox") else
                "payload" if report["payload"] else "base")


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
    return dict(**profile(report, path.parent.name, drives), revision=revision, backing_sha256=report["backing"], challenge=report["challenge"],
                boot_id=guest["boot_id"], observation_sha256=digest(path),
                payload_sha256=report["payload"], payload_exit=guest.get("payload",{}).get("exit"),
                qemu_nic=args[args.index("-nic")+1], guest_offline_probe=guest["offline"],
                seed_read_only=guest["seed_read_only"], result_sha256=guest["result_sha256"])


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    require(Path.cwd() == root)
    if len(sys.argv) == 4 and sys.argv[1] == "--single":
        require(re.fullmatch("[a-f0-9]{40}", sys.argv[2]) and re.fullmatch("[a-z]+[0-9]{1,2}", sys.argv[3]))
        row = collect(root / "guests" / sys.argv[3] / "host-observed.json", sys.argv[2])
        print(json.dumps(dict(scope="Single fresh-overlay observation only", track08="unproven", run=row),sort_keys=True))
        sys.exit(0)
    require(len(sys.argv) == 4)
    revision = sys.argv[1]
    require(re.fullmatch("[a-f0-9]{40}",revision))
    require(all(re.fullmatch("[a-z]+[0-9]{1,2}", t) for t in sys.argv[2:]))
    paths = [root / "guests" / tag / "host-observed.json" for tag in sys.argv[2:]]
    rows = [collect(path,revision) for path in paths]
    ids = {r[k] for r in rows for k in ("boot_id", "challenge")}
    require(len(ids)==4 and all(re.fullmatch("[0-9a-f]{32}",x) for x in ids))
    print(json.dumps(dict(scope="Independent fresh-overlay observations only",
                          track08="unproven", runs=rows),sort_keys=True))
