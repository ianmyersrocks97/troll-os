"""One-shot local Orchard trial. Use the owner's idle model window only if RAM requires it."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import time

import psutil

ROOT = Path(__file__).resolve().parents[1]
TRIAL = ROOT.parent / "genesis-cpu-v2-1217"
WORK = ROOT.parent / "genesis-checks-1217"
PY = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
LMS = Path.home() / ".lmstudio/bin/lms.exe"
LMS_SHA = "ad871109a0f04ee09afd6960d01303368bc1817394c4586853143f7d8da264cb"
PRIMARY = "b3eecba9fafa27d460c577659324e6be66180df2a832bda965453e63ef5052a5"
BASE = "809e1c74e6ffb4d260d60cc50ec212543b67adb1"
ANCHOR = "e745150f2d5014e139256dfaa02a197a8d7b6710be3bc31fd3f08245a8e16228"
MODEL = "openai/gpt-oss-20b"
VARIANT = MODEL+"@mxfp4"
EXPECTED = dict(type="llm", modelKey=MODEL, format="gguf", selectedVariant=VARIANT, identifier=MODEL,
                sizeBytes=12109664217, variants=[VARIANT], parallel=4, ttlMs=None, deviceIdentifier=None,
                engineConfigFileEnabled=False, contextLength=8192)
ARGS = ("--ctx-size", "--n-gpu-layers", "--threads", "--parallel", "--cache-type-k", "--cache-type-v",
        "--flash-attn", "--n-cpu-moe", "--main-gpu", "--tensor-split", "--split-mode", "--load-mode")
LIVE_PORTS = {1234,4000,8080,4318}
GIB = 1<<30
MINIMUM = 23*GIB
PREFERRED = MINIMUM+int(1.3*GIB)  # leave room for LiteLLM and control process
OUTPUT = WORK / "orchard-v2.log"
LEASE = WORK / "idle-orchard-v2.json"
OBSERVER = ROOT / "ops/g1_observe.py"
OBSERVER_SHA = "811c1b58ec466fc2ebfce0796644644640b4198d2be54e5ff4c5117108955528"
FAILED = "9cba186697bf935674d038e7a8bb793a78891dffb546784b1778abd46e285fed"
RECOVERY = "a7377115f3dbf7dcc9fd406485bf9a1bb4e09acf922cc395c199e647caccefb9"
PREVIOUS = "8dc6066c530e25af3eb4c49a6643eee8911a379dc2dc5b3e846d04aa8b8cbe02"
TRANSPORT = "9193577a7bd64f6c12ab41cf65126e782e34f215a6c44a0e286fd9b4f00ee137"


def require(ok,why):
    if not ok:
        raise RuntimeError(why)


def sha(path):
    require(path.resolve(strict=True)==path,"indirect file")
    return sha256(path.read_bytes()).hexdigest()


def free():
    return psutil.virtual_memory().available


def invoke(*args,timeout=45):
    require(sha(LMS)==LMS_SHA,"LM Studio CLI changed")
    p=subprocess.run([str(LMS),*args],capture_output=True,stdin=subprocess.DEVNULL,timeout=timeout)
    require(p.returncode==0,"local CLI refused "+args[0])
    return p.stdout


def models():
    loaded=json.loads(invoke("ps","--json"))
    require(type(loaded) is list,"unexpected local model list")
    return loaded


def match(rows):
    return len(rows)==1 and all(k in rows[0] and rows[0][k]==v for k,v in EXPECTED.items())


def services(idle=False):
    ports={}
    for c in psutil.net_connections("tcp4"):
        if not c.laddr or c.laddr.port not in LIVE_PORTS:
            continue
        if c.status==psutil.CONN_LISTEN:
            require(c.laddr.port not in ports and c.pid,"unidentified service")
            ports[c.laddr.port]=c.pid
        elif idle:
            require(c.status in (psutil.CONN_TIME_WAIT,psutil.CONN_CLOSE),"active service connection")
    require(set(ports)==LIVE_PORTS,"unexpected local stack")
    return ports


def snapshot(idle):
    rows=models()
    require(match(rows),"unexpected loaded model")
    ports=services(idle)
    if idle:
        require(rows[0]["status"]=="idle" and rows[0]["queued"]==0 and
                time.time()-rows[0]["lastUsedTime"]/1000>600,"model in use or recently active")
    children=[p for p in psutil.Process(ports[1234]).children() if p.name()=="llama-server.exe"]
    require(len(children)==1,"unexpected model process count")
    argv=children[0].cmdline()
    # Compare only public runtime flags. Never persist command lines, model paths or credentials.
    flags={key:argv[argv.index(key)+1] for key in ARGS}
    flags.update({key:key in argv for key in ("--kv-offload","--kv-unified","--jinja")})
    require(flags["--ctx-size"]=="8192" and flags["--parallel"]=="4" and
            flags["--threads"]=="6" and flags["--n-gpu-layers"]=="24","unexpected load settings")
    return ports,flags


def guard():
    require(ROOT==Path.cwd() and Path(sys.executable)==PY and sys.flags.isolated and
            sys.dont_write_bytecode and __debug__ and TRIAL.resolve()==TRIAL and
            WORK.resolve()==WORK and TRIAL.parent==Path("D:/hive-work"),"wrong context")
    require(sha(ROOT/"receipts/g1_harbor_primary.json")==PRIMARY,"missing primary pass")
    require(sha(ROOT/"receipts/g1_orchard_attempt1.json")==FAILED and
            sha(ROOT/"receipts/g1_orchard_recovery1.json")==RECOVERY and
            sha(ROOT/"receipts/g1_orchard_attempt2.json")==PREVIOUS and
            sha(ROOT/"receipts/g1_orchard_failure2.json")==TRANSPORT and
            sha(OBSERVER)==OBSERVER_SHA,"prior result, restoration or observer drift")
    require(subprocess.check_output(["git","rev-parse","HEAD"],cwd=TRIAL,text=True).strip()==BASE
            and sha(TRIAL/"ops/g1_trial_release.py")==ANCHOR,"unreviewed trial base")
    require(not any((r/tag).exists() for r in (ROOT,TRIAL,WORK)
                    for tag in ("STOP","ledger/overseer/STOP")),"STOP")
    check=subprocess.run([str(PY),"-IB","-c",
        "import sys;sys.path.insert(0,'.');from ops import g1_dispatch as d;"
        "d.scope.checked_release(d.verify_evidence())"],cwd=TRIAL,capture_output=True,timeout=60)
    require(check.returncode==0,"trial evidence drift")


def restore(before):
    if not models():
        invoke("load", MODEL, "--identifier", MODEL, "--context-length", "8192", "--parallel", "4",
               "--yes",timeout=240)
    require(snapshot(False)==before,"restored identity or settings changed")


def main():
    guard()
    require(not OUTPUT.exists() and not LEASE.exists() and not (WORK/"orchard-v2-comparison.json").exists(),
            "trial already recorded")
    require(not (WORK/"builder6-running").exists(),"a builder is in use")
    before=snapshot(True)
    record=dict(review_base=BASE,anchor=ANCHOR,observer_sha256=OBSERVER_SHA,prior_failure=FAILED,
                prior_diagnostic=TRANSPORT,prior_restored=PREVIOUS,
                model=MODEL,started=datetime.now(timezone.utc).isoformat(),
                before_available=free(),settings=before[1],temporary_unload=False,restored=False)
    if sys.argv[1:]==["--check"]:
        print(json.dumps(record,sort_keys=True))
        return
    require(sys.argv[1:]==["--verify-orchard-v2"],"use --check or --verify-orchard-v2")
    time.sleep(4)
    require(before==snapshot(True),"model or owner stack changed")
    guard()
    with LEASE.open("x",encoding="ascii") as f:
        f.write(json.dumps(record,sort_keys=True)+"\n")
    try:
        if free() < PREFERRED:
            require(snapshot(True)==before,"model no longer idle")
            record["temporary_unload"]=True
            invoke("unload",MODEL,timeout=90)
            require(models()==[] and services()==before[0],"unload incomplete or services changed")
        record["trial_available"]=free()
        print("Free memory before trial",round(record["trial_available"]/GIB,2),"GiB",flush=True)
        require(record["trial_available"]>PREFERRED,"insufficient RAM for two-model trial")
        guard()
        with OUTPUT.open("xb") as f:
            p=subprocess.run([str(PY),"-IB",str(OBSERVER),"--verify-orchard-v2"],
                             cwd=TRIAL,stdin=subprocess.DEVNULL,stdout=f,timeout=2100)
        record["exit"]=p.returncode
        require(p.returncode in (0,2),"trial failed")
    finally:
        try:
            if record["temporary_unload"]:
                restore(before)
            else:
                require(snapshot(False)==before,"running service status changed")
            record["restored"]=True
        finally:
            record.update(finished=datetime.now(timezone.utc).isoformat(),after_available=free())
            LEASE.write_bytes((json.dumps(record,indent=2,sort_keys=True)+"\n").encode("ascii"))
            print("Original listener PIDs and runtime flags verified:",record["restored"],flush=True)
    raise SystemExit(record["exit"])


if __name__=="__main__":
    main()
