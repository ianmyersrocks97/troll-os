"""Two real subprocess exits between external completion and HIVE acceptance."""
from contextlib import closing
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parent))
from adapters import Trial, OPS, ROOT, PYTHON, private_home, require, sha


def deny(callback):
    try:
        callback()
    except ValueError:
        return
    raise AssertionError("unexpected permission")


def child(token, operation, mode):
    op = OPS[operation]
    with closing(Trial(private_home(token))) as task:
        job = task.submit(operation,op.seat,"recover")
        deny(lambda:task.dispatch(job,"unknown"))
        row = task.dispatch(job,op.seat,crash=mode=="crash")
        require(row["state"] == "checked" and row["reconciled"], "unreconciled restart")
        output = task.home/job/op.output
        print(json.dumps(dict(cursor=row["event_cursor"],artifact=sha(output),mtime=output.stat().st_mtime_ns)))


def main():
    token = uuid.uuid4().hex
    home = private_home(token,create=True)
    print(home,flush=True)
    evidence = {}
    for capability,op in OPS.items():
        with closing(Trial(home)) as task:
            deny(lambda:task.submit(capability,"wrong-seat","recover"))
            for case in ("revoke","cancel"):
                job = task.submit(capability,op.seat,case)
                task.stop(job,case=="revoke")
                deny(lambda:task.dispatch(job,op.seat))
                require(task.get(job)["dispatches"]==0 and not (home/job).exists(),"unauthorized effect")

        def invoke(mode):
            result = subprocess.run([PYTHON,"-IB",Path(__file__),token,capability,mode],cwd=ROOT,
                                    capture_output=True,timeout=110)
            require(result.returncode == (83 if mode=="crash" else 0),result.stderr.decode(errors="replace")[-1800:])
            if mode!="crash":
                return json.loads(result.stdout)

        invoke("crash")
        recovered = invoke("recover")
        require(recovered == invoke("duplicate"),"duplicate effect")
        with closing(Trial(home)) as task:
            job = task.submit(capability,op.seat,"recover")
            row = task.get(job)
            events = [e["event_type"] for e in task.store.iter_events(job)]
            require(events==["creative.queued","creative.running","creative.checked"]
                    and row["dispatches"]==1 and row["artifact"]==recovered["artifact"],"receipt conflict")
            evidence[capability] = dict(record=row,events=events,pre_dispatch_denials=["wrong seat","cancel","revoke"],
                                        restart="recovered after exit 83",duplicate="same cursor, hash and mtime")
            print("PASS",capability,job,flush=True)
    with (home/"receipts.json").open("x",encoding="utf8") as output:
        json.dump(evidence,output,indent=2)


if __name__=="__main__":
    if len(sys.argv)==1:
        main()
    else:
        child(*sys.argv[1:])
