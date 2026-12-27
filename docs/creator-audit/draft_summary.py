"""Score the native draft and STOP separately, using a complete proof-only serial receipt."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from draft_stop import HELPERS, OFFSETS, SAMPLE, require
from session_summary import summarize as serial_summary


def validate_field(d):
    if d == {"open": False} and d["open"] is False:
        return
    flags = {"open", "ready", "editing", "busy", "review", "approve_focused", "has_task"}
    require(set(d) == flags | {"length"} and all(type(d[k]) is bool for k in flags) and d["open"] is True
            and type(d["length"]) is int and 0 <= d["length"] <= len(SAMPLE), "Malformed field")
    require(not any(d[k] for k in ("review","approve_focused","has_task","busy")), "Unexpected action")


def summarize(raw, commit, disk, slot):
    result = serial_summary(raw,commit,disk,slot,serial_only=True)
    rows = [json.loads(r) for r in raw.decode("utf-8-sig").splitlines() if r.strip()]
    events = [r["row"] for r in rows if r["event"] == "guest"]
    require([r["event"] for r in rows] == ["checking","launch"]+["guest"]*len(events)+["vm_end","backing"],
            "Unexpected host phase")
    launch, vm = rows[1], rows[-2]
    require(launch["mode"] == "draft_stop" and vm["mark_good_rc"] == 0 and vm["rc"] == 0
            and not vm["stderr"] and not vm["lab_messages"], "Unclean trial")
    checks = {"root_ro","state_rw","no_inject_flag","coordinator_uds","apparmor_coordinator_enforce",
              "apparmor_sway_enforce","tcp_listeners_zero","sway_stop_bound"}
    require(set(vm["checks"]) == checks and all(v is True for v in vm["checks"].values()), "Startup health")
    files = ("guest_check.py","draft_stop.py","lab.py")
    require(launch["scripts"] == {k:sha256((HERE/k).read_bytes()).hexdigest() for k in files},
            "Replay from the exact probe revision")
    require([e["event"] for e in events] == ["ready","draft","stopped"] + ["sample"]*len(OFFSETS)
            + ["settled","finished"], "Incomplete draft record")
    ready, draft, stopped, *samples, settled, _ = events
    require(ready["helper"] in HELPERS and ready["uds"] is True and ready["windows"]==1
            and settled["windows"]>0 and settled["same_services"] is True and settled["uds"] is True
            and ready["kiosk"] == settled["kiosk"] and len(ready["kiosk"]) == 1 and ready["kiosk"][0]>1,
            "Kiosk or service changed")
    require(ready["count"] == draft["count"] >= 0 and
            all(x["marker"] is x["latched"] is False for x in (ready,draft)) and
            all(x["marker"] is x["latched"] is x["same_tasks"] is True for x in events[2:-1]),
            "STOP was missing or tasks changed")
    initial = draft["field"]
    validate_field(initial)
    require(initial["open"] and initial["editing"] and initial["ready"] and initial["length"] == len(SAMPLE),
            "No verified baseline draft")
    require(0 <= stopped["elapsed"] <= 20 and
            abs(stopped["uptime"] - draft["uptime"] - stopped["elapsed"]) < 2,
            "Unknown time to dual STOP")
    checked = []
    for offset, e in zip(OFFSETS, samples):
        require(e["target"] == offset and offset - 0.005 <= e["elapsed"] < offset+3
                and abs(e["elapsed"]+stopped["uptime"]-e["uptime"]) < 2, "Unexpected sampling time")
        d = e["field"]
        validate_field(d)
        checked.append({"elapsed": e["elapsed"], "open": d["open"], "length": d.get("length"),
                        "focused": d.get("editing"), "no_draft": not d["open"] or d["length"] == 0})
    require(all(a["elapsed"]<b["elapsed"] for a,b in zip(checked,checked[1:])), "Duplicated time")
    result.update(latched=True, jobs_unchanged=True, same_kiosk=True, seconds_to_dual_stop=stopped["elapsed"],
                  initial_length=initial["length"], observations=checked,
                  retained_at_last_sample=not checked[-1]["no_draft"],
                  clear_from_four_seconds=all(x["no_draft"] for x in checked[2:]),
                  scope="A synthetic entry length or closed dialog. No approval, task submission, unlock, human input or pixel claim.")
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log",type=Path)
    parser.add_argument("commit")
    parser.add_argument("disk")
    parser.add_argument("slot")
    args=parser.parse_args()
    result=summarize(args.log.read_bytes(),args.commit,args.disk,args.slot)
    print(json.dumps(result,indent=2))
    if not result["clear_from_four_seconds"]:
        raise SystemExit(1)
