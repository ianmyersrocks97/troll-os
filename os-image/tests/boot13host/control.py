"""One offline KVM boot of a reviewed Debian RAM image. No permanent disk or network."""
import json
import os
from pathlib import Path
import re
import signal
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE),str(HERE.parent/"builder8"),str(HERE.parent/"boot13")]
import build
import ticket
import verify
import transport
from proof import need, canonical, unique

base = build.base
volatile = build.volatile
STAMP = HERE/"trial.json"
TRUSTED = ("boot13host/control.py","boot13host/ticket.py","boot13host/inventory.py",
           "boot13host/transport.py","boot13host/trial.json","boot13/verify.py","boot13/frames.py",
           "product_probe.py","guest_probe.py","test_comparison_fixture.py",
           "linux_notes13/check.py","linux_notes13/contract.py")
TTL = 1200


def guard(trial=None):
    build.guard(trial)
    need(HERE==base.SOURCE/"os-image/tests/boot13host","wrong test location")
    for loc in (HERE,HERE.parent/"linux_notes13",base.CHECKS/"boot13-spent"):
        need(loc.resolve()==loc and not os.path.lexists(loc/"STOP"),"STOP or path changed")
    if trial is not None:
        ticket.clean_path(trial)
    need(not os.path.lexists(base.CHECKS/"builder6-running"/"STOP"), "trial STOP")


def record(path,pin=None):
    raw = build.media.source(path,maximum=512<<10,pin=pin)
    doc = json.loads(raw,object_pairs_hook=unique)
    need(type(doc) is dict and canonical(doc)+b"\n"==raw,"record encoding")
    return doc


def anchor():
    pin = record(STAMP)
    need(set(pin)=={"trial","builder_review","evidence_sha256","media_sha256"} and
         all(type(pin[k]) is str and re.fullmatch("[0-9a-f]{32}" if k=="trial" else "[0-9a-f]{64}",pin[k])
             for k in pin),"trial descriptor")
    root = base.CHECKS/("builder8-"+pin["trial"])
    for place in (root,root/"unbooted"):
        ticket.clean_path(place)
    return pin,root


def review(pin):
    sources = {r:base.sha(build.media.source(HERE.parent/r)) for r in TRUSTED}
    need(pin==record(STAMP),"descriptor changed")
    return base.sha(canonical(dict(inputs=pin,components=sources))),sources


def product_seed():
    """Load locked fields without issuing a challenge during preflight."""
    verify.guard()
    probe = verify.probe
    _,_,fields = probe.stock()
    profile = probe.profiles(probe.load_evidence(),fields)[verify.f.PROFILE]
    probe.live(profile,base.now())
    inventory = probe.inventory()
    need(len(inventory)==89 and probe.payload_digest(inventory)==verify.f.PAYLOAD,"product identity")
    return inventory


def compare(pin,raw,plan,binding):
    need(raw["result"]=="PASS" and raw["execution"]=="BUILT" and raw["review"]==pin["builder_review"]
         and raw["challenge"]==pin["trial"] and raw["cleaned"] is True and raw["preserved"] is True
         and type(raw["exit"]) is int and raw["exit"]==0 and raw["image_id"]==verify.f.IMAGE,
         "failed or wrong builder")
    need(canonical(raw["inputs"])==canonical(binding) and raw["policy_verified"] is True
         and raw["signed"]==dict(files=391,expected=391,errors=[],signature="verified"),"unverified build inputs")
    need(raw["bootstrap"]["ok"] is True and raw["installed"]["ok"] is True and
         raw["installed"]["status"]=="target-installed-verified" and raw["installed"]["kernel"]==plan["kernel"]
         and raw["installed"]["installed_sha256"]==plan["target_sha256"]==verify.f.TARGET
         and raw["installed"]["counts"]==dict(base=78,install=40,upgraded=7,target=111),"installed image")
    status = raw["target"]
    need(status["stage"]=="complete" and status["ok"] is True and status["cleaned"] is True and
         status["challenge"]==pin["trial"] and status["boot_id"]==raw["bootstrap"]["boot_id"]
         and status["source"]==binding["readonly_sha256"] and
         status["payload"]["index_sha256"]==binding["inventory"]["index_sha256"],"payload origin")
    transfer = raw["transfer"]
    need(set(transfer)=={"disk_sha256","media_sha256","verified_bytes"} and
         transfer["media_sha256"]==pin["media_sha256"] and
         transfer["verified_bytes"]==status["image"]["newc_bytes"],"transfer identity")
    build.validate.dimensions(status["image"],plan["payload"]["/boot/vmlinuz-"+plan["kernel"]])
    return {**status["image"], **transfer}


def verify_payload(files):
    # Both staged paths and the product manifest are relative to the guest's root.
    for item,digest in product_seed().items():
        need(not {"", ".", ".."}.intersection(item.split("/")) and item in files
             and files[item][2]==digest and base.sha(files[item][1])==digest,"measured payload")


def fetch(pin,root,binding,medium,plan):
    import inventory
    need(Path(inventory.__file__).resolve()==HERE/"inventory.py","inventory source")
    result = record(root/"evidence.json",pin["evidence_sha256"])
    transfer = compare(pin,result,plan,binding)
    overlays = build.media.hx_segments(medium)[3]
    files,index = build.media.hx_payload(overlays)
    need(index==binding["inventory"]["index_sha256"] and len(files)==binding["inventory"]["files"],
         "overlay identity")
    verify_payload(files)
    directory = root/"unbooted"
    need(sorted(p.name for p in directory.iterdir())==["root.cpio.gz","vmlinuz"],"unexpected artifact")
    measured = inventory.check(directory/"vmlinuz",directory/"root.cpio.gz",transfer,files)
    need(measured["static"]=="PASS" and measured["overlay_index_sha256"]==index
         and measured["media_sha256"]==transfer["media_sha256"] and
         measured["entries"]==transfer["entries"],"medium readback")
    return transfer,measured


def preflight(approval=None):
    base.launch_context()
    guard()
    pin,root = anchor()
    digest,components = review(pin)
    need(approval is None or approval==digest,"boot review")
    check,_,_,host,medium,plan = build.preflight()
    need(check["review"]==pin["builder_review"],"builder drift")
    transfer,measured = fetch(pin,root,check["inputs"],medium,plan)
    expected = dict(image_id=verify.f.IMAGE,media_sha256=transfer["media_sha256"])
    verify.media(expected)
    guard()
    need(review(pin)==(digest,components),"boot verifier drift")
    report = dict(work_id="G1-debian13-RAM",scope="direct kernel and initramfs, no persistent disk",
                  boot_review=digest,components=components,source_build=pin,expected=expected,
                  checked=base.now().isoformat(),expires=base.EXPIRES.isoformat(),
                  inventory=measured,transfer=transfer,system_boot="NOT_RUN",product="NOT_RUN",
                  notes="NOT_RUN",activation=False,release_gate="NOT_RUN",physical_install="NOT_RUN",
                  permanent_changes=False,result="NOT_RUN")
    return report,check,host,root,plan


def unchanged(witness,check,host,root,plan):
    pin = witness["source_build"]
    need(anchor()==(pin,root) and review(pin)==(witness["boot_review"],witness["components"]),
         "boot sources changed")
    medium,binding,again,digest = build.inputs()
    need(digest==pin["builder_review"] and plan==again and base.disks()==check["before"]
         and base.toolchain(host)==check["library_update"],"host or build drift")
    need(fetch(pin,root,binding,medium,plan)==(witness["transfer"],witness["inventory"]),
         "changed boot bytes")


def environment(scratch):
    return dict(base.SAFE_ENV,TMPDIR=str(scratch),HOME=str(scratch),XDG_CACHE_HOME=str(scratch),
                LD_LIBRARY_PATH=":".join(str(base.QROOT/x) for x in
                                         ("usr/lib/x86_64-linux-gnu","lib/x86_64-linux-gnu")))


def safe_reason(text):
    """A plain host reason, or ticket.consume's 'guest stage' line made only of known enum pairs (at most 4,
    as stages() keeps, so it stays short). Anything else, such as exception text, is never recorded."""
    if re.fullmatch("[a-zA-Z0-9 _/.-]{1,90}",text):
        return True
    if not text.startswith("guest stage "):
        return False
    pairs = [pair.split(":") for pair in text[len("guest stage "):].split(",")]
    codes = verify.f.CODES | verify.f.EXEC | {"other"}
    return 0<len(pairs)<=4 and all(len(pair)==2 and pair[0] in verify.f.PHASES+("other",) and pair[1] in codes
                                    for pair in pairs)


def boot_once(compared,witness,check,host,root,plan):
    need(compared==witness["boot_review"],"review mismatch")
    # Use a create-only directory per reviewed attempt. A failed run remains spent.
    trial = base.CHECKS/("boot13-run-"+compared)
    trial.mkdir(mode=0o700)
    guard(trial)
    print("Trial directory",trial,flush=True)
    witness.update(result="FAIL",preserved=False,cleaned=False)
    seen = ticket.Spent(base.CHECKS/"boot13-spent")
    try:
        guard(trial)
        unchanged(witness,check,host,root,plan)
        base.resources(host)
        issued = verify.probe.issue(verify.f.PROFILE,base.now(),ttl=TTL)
        token = issued["challenge"]
        witness.update(issued=issued["issued_utc"],deadline=issued["expires_utc"],
                       challenge_sha256=seen.burn(token),challenge=token)
        ticket.append(trial/"started.json",{k:witness[k] for k in
                      ("issued","deadline","boot_review","expected","challenge_sha256")})
        try:
            with volatile.fresh(base,trial,guard,witness,vm=6) as (scratch,protect):
                with ticket.copies(root/"unbooted",witness["transfer"],scratch,protect) as paths:
                    env = environment(scratch)
                    guard(trial)
                    need(review(witness["source_build"])[0]==compared,"stale approval")
                    console = transport.launch(base,scratch,env,witness,protect,*paths,token)
                    need(witness["exit"]==0 and witness["qmp"]["shutdown"]==
                         [dict(guest=True,reason="guest-shutdown")] and
                         witness["console_sha256"]==base.sha(console),"diskless guest exit")
                    verdict = ticket.consume(console,issued,witness["expected"],base.now(),seen,verify,witness)
                    need(verdict["product"]["boot_id"]!=record(root/"evidence.json",
                         witness["source_build"]["evidence_sha256"])["bootstrap"]["boot_id"],"old guest")
                    witness.update(verified=base.now().isoformat(),
                                   proof=verdict["boot"],recovery=verdict["notes"],
                                   product_digest=base.sha(canonical(verdict["product"])))
        finally:
            unchanged(witness,check,host,root,plan)
            witness["preserved"]=True
        guard(trial)
        need(witness["cleaned"] and witness["preserved"],"trial residue")
        witness.update(system_boot="PASS",product="PASS",notes="PASS",result="PASS")
    except BaseException as error:
        witness["error"]=type(error).__name__
        if isinstance(error,ValueError) and safe_reason(str(error)):
            witness["reason"]=str(error)
        raise
    finally:
        witness["ended"]=base.now().isoformat()
        witness.pop("challenge",None)
        if "proof" in witness:
            # Raw identifiers remain in RAM. Only the full record digest and approved facts leave it.
            proof = witness["proof"]
            witness["binding_sha256"]=base.sha(canonical(proof))
            for field in ("challenge","boot_id"):
                proof.pop(field,None)
        ticket.clean_path(trial)
        ticket.append(trial/"evidence.json",witness)
    print("Diskless boot, product probe and Notes recovery verified",witness["expected"]["media_sha256"])


def main():
    base.launch_context()
    def stop(*_):
        raise InterruptedError("interrupted")
    for s in (signal.SIGTERM,signal.SIGHUP):
        signal.signal(s,stop)
    if sys.argv[1:]==["--preflight"]:
        report = preflight()[0]
        print(json.dumps(report,sort_keys=True,indent=2))
    elif len(sys.argv)==3 and sys.argv[1]=="--run-reviewed":
        guard()
        compared = sys.argv[2]
        need(re.fullmatch("[a-f0-9]{64}",compared) and compared==review(anchor()[0])[0],"unreviewed")
        with ticket.exclusive(base.CHECKS):
            boot_once(compared,*preflight(compared))
    else:
        raise SystemExit("Use --preflight or --run-reviewed SHA256")


if __name__=="__main__":
    main()
