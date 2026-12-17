"""Builder7. Install only into a disposable, initially paused KVM guest."""
from hashlib import sha256
from pathlib import Path
import base64
import json
import os
import re
import signal
import sys

HERE = Path(__file__).resolve().parent
PREV = HERE.parent / "builder6"
sys.path[:0] = [str(PREV), str(HERE)]
import run as base
import proof
import virtual
import volatile
from proof import need, canonical

PARENT = "79a409f57c1f01fa53801ac632d6b3b627ca7627d705f8a45ee977ba4a685797"
RESULT = "774d4344f65e5ba90742a11b82f0e2bfd804e6497453f01f99441c22d5040f13"
PRIOR = base.SOURCE / "receipts/g1_builder6-result.json"


def review():
    parent, _ = base.review()
    need(parent == PARENT and PREV == base.HERE, "resolver source changed")
    base.pin(PRIOR, RESULT)
    earlier = base.parse(PRIOR.read_bytes())
    need(earlier["review"] == parent and earlier["status"] == "resolver-verified" and earlier["cleaned"]
         and earlier["preserved"] and earlier["exit"] == 0, "prior verification")
    pins = dict(resolver=parent, source_trial=RESULT)
    for name in ("launch.py", "proof.py", "virtual.py", "guest.py", "volatile.py"):
        path = HERE/name
        need(base.stamp(path)["size"] < 125000, "source size")
        pins[name] = base.sha(path.read_bytes())
    return base.sha(canonical(pins)), pins


def guard(trial=None):
    base.guard(trial)
    need(HERE == base.SOURCE / "os-image/tests/builder7" and not os.path.lexists(HERE/"STOP"),
         "wrong builder location or STOP")


def preflight():
    guard()
    volatile.resources(4)
    version, hashes = review()
    witness, seed, names, host = base.preflight()
    need(witness["review"] == PARENT and witness["media_sha256"] == base.b6.B6_MEDIA, "unverified input")
    versions, archives = proof.lock(base.MIRROR, names)
    payload = proof.seed(seed,(HERE/"guest.py").read_text(encoding="ascii"),versions)
    need(review() == (version,hashes),"changed builder")
    witness.update(review=version, sources=hashes, scope="Debian 13 minbase on the disposable builder",
                   resolver_seed_sha256=witness["seed_sha256"],seed_sha256=base.sha(canonical(payload)),
                   expected_versions=versions, package_sha256=proof.fingerprint(versions),
                   archives_sha256=archives, seed_bytes=len(payload["user-data"]),
                   result="NOT_RUN", system_boot=False, activation=False)
    guard()
    return witness,payload,names,host


def drives(scratch):
    expected = [[str(scratch/"overlay.qcow2"), False, "qcow2"]]
    return expected + [[str(p), True, "raw"] for p in (scratch/"cidata.raw",base.PACKAGES,base.MIRROR)]


def args(scratch):
    command = base.argv(scratch)
    need(command[command.index("-nic")+1] == "none" and command.count("-drive") == 4
         and command.count("-m") == 1 and command[command.index("-m")+1] == "2048", "unreviewed topology")
    command[command.index("-m")+1] = "4096"
    return command + ["-S"]


def diagnostics(raw, trial):
    # Store only explicitly bounded guest diagnostics in scratch. No serial logs.
    rows = re.findall(rb"(?m)^HX_B7_DIAG:([a-z0-9-]{1,24}):([0-9]{1,2}):([A-Za-z0-9+/=]{4,2010})\r?$",raw)
    need(len(rows) <= 16,"too many diagnostics")
    if rows:
        text = []
        for label, number, data in rows:
            chunk = base64.b64decode(data,validate=True)
            need(len(chunk) <= 1500 and all(32 <= c < 127 or c in (9,10,13) for c in chunk), "diagnostic bytes")
            text.append([label.decode("ascii"),int(number),chunk.decode("ascii")])
        with (trial/"diagnostic.json").open("xb") as f:
            f.write(canonical(text)+b"\n")


def observations(witness, raw, names, trial):
    witness["stages"] = proof.stage_names(raw)
    witness["resolver"] = base.verify_stream(raw,base.BUILDER,witness["challenge"],names)
    boot = witness["resolver"]["rows"]["HX_B6"]["boot_id"]
    try:
        witness["installation"] = proof.verify(raw,witness["challenge"],boot,
                                                witness["expected_versions"],witness["archives_sha256"])
    except Exception:
        diagnostics(raw,trial)
        if raw.count(b"HX_B7:") == 1:
            with (trial/"diagnostic-status.json").open("xb") as f:
                f.write(canonical(proof.decode(raw))+b"\n")
        raise


def run_reviewed(authorization):
    need(authorization == review()[0], "review mismatch")
    witness, seed, names, host = preflight()
    need(authorization == witness["review"], "changed review")
    guard()
    lock = base.CHECKS / "builder6-running"   # exclude both versions at once
    lock.mkdir(mode=0o700)
    try:
        execute(witness,seed,names,host,authorization)
    finally:
        need(lock.resolve(strict=True) == lock, "run lock")
        lock.rmdir()


def execute(witness,seed,names,host,authorization):
    trial = base.CHECKS/("builder7-"+witness["challenge"])
    guard()
    trial.mkdir(mode=0o700)
    need(trial.resolve(strict=True) == trial and trial.parent == base.CHECKS, "trial path")
    print("Evidence directory",trial,flush=True)
    witness.update(result="FAIL",cleaned=False,preserved=False)
    try:
        try:
            with volatile.fresh(base,trial,guard,witness) as (scratch,check):
                env = dict(base.SAFE_ENV,TMPDIR=str(scratch),HOME=str(scratch),XDG_CACHE_HOME=str(scratch),
                           LD_LIBRARY_PATH=":".join(str(base.QROOT/x) for x in
                                                    ("usr/lib/x86_64-linux-gnu","lib/x86_64-linux-gnu")))
                witness["seed_medium_sha256"] = base.prepare(scratch,seed,env)
                base.resources(host)
                need(authorization == review()[0] and base.disks() == witness["before"]
                     and base.toolchain(host) == witness["library_update"], "input changed")
                raw = virtual.monitor(base,scratch,env,witness,check,drives(scratch),args(scratch))
                guard(trial)
                observations(witness,raw,names,trial)
        finally:
            need(base.disks() == witness["before"] and authorization == review()[0]
                 and base.toolchain(host) == witness["library_update"], "postflight change")
            witness["preserved"] = True
        guard(trial)
        witness["result"] = "PASS"
    except BaseException as exc:
        witness["failure"] = type(exc).__name__
        if isinstance(exc,ValueError) and re.fullmatch(r"[a-zA-Z0-9_ /.-]{1,80}",str(exc)):
            witness["reason"] = str(exc)
        raise
    finally:
        witness["ended"] = base.now().isoformat()
        need(trial.resolve(strict=True) == trial, "evidence path")
        with (trial/"evidence.json").open("xb") as f:
            f.write(canonical(witness)+b"\n")
    print("Verified Debian minbase",witness["package_sha256"])


def main():
    base.launch_context()
    def stop(*_):
        raise InterruptedError("interrupted")
    for s in (signal.SIGTERM,signal.SIGHUP):
        signal.signal(s,stop)
    if sys.argv[1:] == ["--preflight"]:
        witness,*_ = preflight()
        print(json.dumps({k:witness[k] for k in ("checked","expires","review","sources","signed","seed_bytes",
                          "library_update","media_sha256","expected_count","package_sha256","archives_sha256")},indent=2))
    elif len(sys.argv) == 3 and sys.argv[1] == "--run-reviewed":
        run_reviewed(sys.argv[2])
    else:
        sys.exit("expected --preflight or --run-reviewed SHA256")


if __name__ == "__main__":
    main()
