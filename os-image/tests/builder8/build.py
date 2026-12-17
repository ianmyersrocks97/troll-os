"""Build an isolated Debian RAM image inside the disposable guest. Never boots the output."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE),str(HERE.parent/"builder7")]
import launch as prior
import media
import packages
import validate
import volatile
from proof import canonical, need, unique
from payload import HX_ARCHIVE

base = prior.base
HISTORIC = base.SOURCE/"receipts/g1_builder7-result.json"
CHECKERS = ("policy13/stage.py","policy13/sources.json","boot13/bundle.py","boot13/frames.py","boot13/boot.lock.json")
MAX_WALL = 1750


def guard(trial=None):
    prior.guard(trial)
    need(HERE==base.SOURCE/"os-image/tests/builder8" and media.CHECKS==base.CHECKS,"wrong source")
    for folder in [HERE,HERE.parent/"policy13",HERE.parent/"boot13",
                   *(base.CHECKS/part for part in ("runtime13","linux-notes13","policy13","boot13","b8-inputs"))]:
        need(folder.resolve(strict=True)==folder and not os.path.lexists(folder/"STOP"),"STOP or media path")


def inputs():
    need(prior.review()[0]==media.PARENT,"bootstrap source")
    old = json.loads(media.source(HISTORIC,pin=media.B7_PROOF))
    need(old["review"]==media.PARENT and old["cleaned"] and old["preserved"] and
         old["status"]=="base-installed-verified" and old["count"]==78,"unverified prior install")
    disk,bindings,plan = media.assemble()
    bindings["checkers"]={f:media.sha(media.source(HERE.parent/f)) for f in CHECKERS}
    return disk,bindings,plan,media.sha(canonical(bindings))


def helper(relative, *args):
    guard()
    result = subprocess.run([sys.executable,"-IB","-S",str(HERE.parent/relative),*args],
                            cwd=base.SOURCE,env=base.SAFE_ENV,stdin=subprocess.DEVNULL,
                            capture_output=True,timeout=150)
    need(result.returncode==0 and not result.stderr and 0<len(result.stdout)<1048576,"verification "+relative)
    return json.loads(result.stdout,object_pairs_hook=unique)


def preflight():
    base.launch_context()
    guard()
    volatile.resources(6)
    disk,binding,plan,review = inputs()
    witness, seed, names, host = prior.preflight()
    need(witness["review"]==media.PARENT and witness["package_sha256"]==plan["base_sha256"]
         and packages.read_plan()==plan,"wrong guest plan")
    policy = helper("policy13/stage.py","--verify","a")
    boot = helper("boot13/bundle.py","--verify")
    need(policy["static"]=="PASS" and policy["guest_enforcement"]=="NOT_RUN"
         and policy["media_sha256"]==media.PINNED["policy13/policy-a.tar"][1]
         and boot["media_sha256"]==media.PINNED["boot13/boot13-fix2.tar"][1]
         and boot["image_id"]=="hexgenie-debian13-boot13-v1","supplement revalidation")
    payload = media.attach(seed,disk)
    witness.update(scope="Debian 13 disposable KVM build, unbooted direct-kernel test medium",
                   review=review,inputs=binding,seed_bytes=len(payload["user-data"]),
                   seed_sha256=media.sha(canonical(payload)),image_id=boot["image_id"],
                   package_count=len(plan["target"]),supplied_archives=len(plan["install"]),
                   target_sha256=plan["target_sha256"],policy_verified=True,execution="NOT_RUN")
    need(inputs()[3]==review,"input drift")
    guard()
    return witness,payload,names,host,disk,plan


def paths(scratch):
    return scratch/"extra.raw",scratch/"export.raw"


def command(scratch):
    args = prior.args(scratch)
    need(args[args.index("-m")+1]=="4096" and args[-1]=="-S","unapproved builder")
    args[args.index("-m")+1]="6144"
    extra,output = paths(scratch)
    return args[:-1]+["-drive",f"file={extra},format=raw,if=virtio,readonly=on",
                     "-drive",f"file={output},format=raw,if=virtio,cache=writeback","-S"]


def drives(scratch):
    extra,output = paths(scratch)
    return prior.drives(scratch)+[[str(extra),True,"raw"],[str(output),False,"raw"]]


@contextmanager
def attach(scratch,disk,check):
    check(scratch.parent)
    extra,output = paths(scratch)
    created = {}
    try:
        for path in (extra,output):
            with path.open("xb") as f:
                created[path]=os.fstat(f.fileno())
                os.fchmod(f.fileno(),0o600)
                if path==extra:
                    need(f.write(disk)==len(disk),"medium write")
                else:
                    f.truncate(HX_ARCHIVE)
                f.flush()
                os.fsync(f.fileno())
        need(base.stamp(output)["size"]==HX_ARCHIVE and extra.read_bytes()==disk,"staging check")
        check(scratch.parent)
        yield output
        check(scratch.parent)
        need(base.stamp(output)["size"]==HX_ARCHIVE and extra.read_bytes()==disk,"source changed")
    finally:
        for path,original in created.items():
            base.stamp(path)
            need(os.path.samestat(original,path.lstat()),"temporary file identity")
            path.unlink()


def inspect(raw,witness,names,plan,trial,output):
    witness["stages"]=prior.proof.stage_names(raw)
    witness["target_stages"]=[s.decode("ascii") for s in re.findall(rb"(?m)^HX_B8_STAGE:([a-z]+)\r?\n",raw)]
    try:
        resolver = base.verify_stream(raw, base.BUILDER,witness["challenge"],names)
        boot = resolver["rows"]["HX_B6"]["boot_id"]
        witness["rejected"]=resolver["rejected"]
        witness["bootstrap"]=validate.check_bootstrap(raw,prior.proof,witness,boot)
        witness["installed"]=validate.check_packages(raw,plan)
        result = validate.check_result(raw,witness,boot)
        witness["target"]=result
        with output.open("rb") as f:
            witness["transfer"]=validate.compare_stream(f,result["image"],
                                        plan["payload"]["/boot/vmlinuz-"+plan["kernel"]])
            guard(trial)
            validate.export(f,trial/"unbooted",result["image"])
    except Exception:
        prior.diagnostics(raw,trial)
        for key in ("RESULT","PACKAGES","MINBASE"):
            try:
                part = prior.proof.decode(raw) if key=="MINBASE" else validate.stage(raw,key)
            except Exception:
                continue
            with (trial/(key.lower()+".json")).open("xb") as log:
                log.write(canonical(part)+b"\n")
        raise


def execute(approved,witness,seed,names,host,medium,plan):
    trial=base.CHECKS/("builder8-"+witness["challenge"])
    guard()
    trial.mkdir(mode=0o700)
    need(trial.resolve(strict=True)==trial and trial.parent==base.CHECKS,"trial location")
    print("Evidence directory",trial,flush=True)
    witness.update(result="FAIL",cleaned=False,preserved=False,execution="STARTED")
    try:
        try:
            with volatile.fresh(base,trial,guard,witness,vm=6) as (scratch,check):
                env = dict(base.SAFE_ENV,TMPDIR=str(scratch),HOME=str(scratch),XDG_CACHE_HOME=str(scratch),
                           LD_LIBRARY_PATH=":".join(str(base.QROOT/x) for x in
                                                    ("usr/lib/x86_64-linux-gnu","lib/x86_64-linux-gnu")))
                witness["seed_medium_sha256"]=base.prepare(scratch,seed,env)
                base.resources(host)
                need(inputs()[3]==approved and base.disks()==witness["before"]
                     and base.toolchain(host)==witness["library_update"],"changed inputs")
                with attach(scratch,medium,check) as output:
                    raw=prior.virtual.monitor(base,scratch,env,witness,check,drives(scratch),command(scratch),
                                              limit=MAX_WALL)
                    guard(trial)
                    inspect(raw,witness,names,plan,trial,output)
        finally:
            need(base.disks()==witness["before"] and approved==inputs()[3]
                 and base.toolchain(host)==witness["library_update"],"postflight drift")
            witness["preserved"]=True
        guard(trial)
        need(witness["cleaned"] and witness["preserved"],"cleanup")
        witness.update(result="PASS",execution="BUILT")
    except BaseException as error:
        witness["error"]=type(error).__name__
        if isinstance(error,ValueError) and re.fullmatch("[a-zA-Z0-9 _/.-]{1,80}",str(error)):
            witness["reason"]=str(error)
        raise
    finally:
        witness["ended"]=base.now().isoformat()
        need(trial.resolve(strict=True)==trial,"evidence location")
        with (trial/"evidence.json").open("xb") as out:
            out.write(canonical(witness)+b"\n")
    print("Unbooted kernel and root verified",witness["transfer"]["media_sha256"])


def run(approved):
    guard()
    need(re.fullmatch("[a-f0-9]{64}",approved) and approved==inputs()[3],"review mismatch")
    lock=base.CHECKS/"builder6-running"
    lock.mkdir(mode=0o700)
    try:
        data=preflight()
        need(data[0]["review"]==approved,"different review")
        execute(approved,*data)
    finally:
        need(lock.resolve(strict=True)==lock,"trial lock")
        lock.rmdir()


def main():
    base.launch_context()
    def stop(*_):
        raise InterruptedError("interrupted")
    for s in (signal.SIGTERM,signal.SIGHUP):
        signal.signal(s,stop)
    if sys.argv[1:]==["--preflight"]:
        receipt,*_=preflight()
        print(json.dumps({k:receipt[k] for k in ("review","checked","expires","seed_bytes","signed",
            "package_count","inputs","target_sha256","policy_verified","execution")},indent=2,sort_keys=True))
    elif len(sys.argv)==3 and sys.argv[1]=="--run-reviewed":
        run(sys.argv[2])
    else:
        sys.exit("Use --preflight or --run-reviewed SHA256")


if __name__=="__main__":
    main()
