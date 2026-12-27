"""Evaluate STOP preservation and application readiness from a separate proof's machine-readable record."""
from pathlib import Path
import argparse
from hashlib import sha256
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from desktop_recovery import loaded


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def check(rows,commit,disk,slot):
    def one(key):
        row,=[r for r in rows if r["event"]==key]
        return row
    req=one("checking")
    launch=one("launch")
    vm=one("vm_end")
    back=one("backing")
    require([req["commit"],req["raw"],req["slot"]]==[commit,disk,slot] and back["unchanged"] is True
            and back["sha256"]==disk and launch["format"]=="qcow2"
            and launch["mode"]=="desktop_recovery","Unexpected identity")
    require(vm["health"] is True and vm["completed"] is True and vm["rc"]==vm["mark_good_rc"]==0
            and len(vm["checks"])==8 and all(v is True for v in vm["checks"].values()),"Failed boot or test")
    entries=[r["row"] for r in rows if r["event"]=="guest"]
    require([r["event"] for r in rows]==["checking","launch"]+["guest"]*len(entries)+["vm_end","backing"],
            "Unexpected record order")
    events={r["event"]:r for r in entries}
    attempted="after_reload_request_45" in events
    reload_event="after_reload_request_45" if attempted else "reload_request_skipped"
    expected=["healthy","latched","after_exit_15",reload_event,"session_restarted_elapsed",
              "session_restarted","coordinator_restarted_elapsed","coordinator_restarted","reloaded","settled","finished"]
    require([r["event"] for r in entries]==expected and
            all(a["uptime"]<=b["uptime"] for a,b in zip(entries,entries[1:])),"Missing or unordered observations")
    healthy=events["healthy"]
    latched=events["latched"]
    gone=events["after_exit_15"]
    session=events["session_restarted"]
    coord=events["coordinator_restarted"]
    live=events["reloaded"]
    settled=events["settled"]
    require(healthy["marker"] is False and healthy["latched"] is False,"No clear baseline")
    for key in ["latched","after_exit_15","session_restarted","coordinator_restarted","reloaded","settled"]+(
            [reload_event] if attempted else []):
        row=events[key]
        require(row["marker"] is True and row["latched"] is True,"STOP unproven at "+key)
    for key in ("healthy","latched","session_restarted","coordinator_restarted","reloaded","settled"):
        require(events[key]["loaded_ok"] is True and loaded(events[key]),"No loaded page at "+key)
    require(healthy["kiosk"]==latched["kiosk"] and gone["uptime"]-latched["uptime"]>=15,"Missing host interval")
    if attempted:
        require(events[reload_event]["uptime"]-gone["uptime"]>=45,"Missing dead-host check")
    for tag,before,after,field,same in (
        ("session_restarted",latched,session,"sway_pid","coordinator_pid"),
        ("coordinator_restarted",session,coord,"coordinator_pid","sway_pid")):
        step=events[tag+"_elapsed"]
        require(step["ready"] is True and step["seconds"]>0 and before[field]==step["old_pid"]!=after[field]
                and int(after[field])>1 and before[same]==after[same],"Service restart not isolated")
    require(healthy["kiosk"]!=session["kiosk"]==coord["kiosk"]==live["kiosk"]==settled["kiosk"]
            and coord["status"]["generation"]<live["status"]["generation"]<=settled["status"]["generation"]
            and settled["uptime"]-live["uptime"]>=20 and settled["desktop"]["pipewire"]>0
            and settled["desktop"]["wireplumber"]>0,"Reload or stabilization failed")
    def empty(row):
        return (row["windows"]==0 and row["kiosk"]==[] and row["sway"]=="active" and row["uds"] is True
                and row["desktop"]["WebKitWebProcess"]==0)
    return {"commit":commit,"slot":slot,"disk_sha256":disk,"latched_through_all_observations":True,
            "empty_at_15s":empty(gone),"empty_after_reload_handler":empty(events[reload_event]) if attempted else None,
            "stale_live_and_loaded":bool(empty(gone) and gone["status"].get("live") and gone["status"].get("loaded")),
            "session_seconds":events["session_restarted_elapsed"]["seconds"],
            "coordinator_seconds":events["coordinator_restarted_elapsed"]["seconds"],
            "settled_seconds":round(settled["uptime"]-live["uptime"],3),"healthy_loaded_after_repair":True}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("log",type=Path)
    p.add_argument("commit")
    p.add_argument("disk")
    p.add_argument("slot")
    a=p.parse_args()
    buf=a.log.read_bytes()
    data=[json.loads(l) for l in buf.decode("utf-8-sig").splitlines() if l.strip()]
    result=check(data,a.commit,a.disk,a.slot)
    print(json.dumps(dict(result,log_sha256=sha256(buf).hexdigest()),indent=2))
