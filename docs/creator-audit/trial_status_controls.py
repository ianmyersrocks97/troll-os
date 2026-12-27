"""Check the private, read-only diagnostic view against a saved continuity trial."""
import argparse
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from trial_status import LIMIT, PHASES, describe, need, stamp


def check(raw, commit, disk, slot):
    all_rows = [json.loads(x) for x in raw.splitlines()]
    ids = (commit, disk, slot)
    end = next(i for i,q in enumerate(all_rows) if q["event"]=="guest" and q["row"]["event"]=="down")
    rows = all_rows[:end+1]
    current = stamp(rows[-1]["host_arrival_utc"]) + timedelta(seconds=1)
    prefix = b"".join(raw.splitlines(keepends=True)[:end+1])
    simulated = describe(prefix,*ids,current)
    require_down = ["compositor","window_and_renderer","coordinator"]
    need(simulated["phase"] == "down" and simulated["missing"] == require_down, "Unexpected baseline")
    slices = {k:describe(raw,*ids,current,k) for k in PHASES}
    need(not slices["initial"]["missing"] and "window_and_renderer" in slices["kiosk_process_exit_15s"]["missing"]
         and all(slices[k]["missing"]==require_down for k in ("down","during","still_down")),
         "Check real guest states")
    need(all(r["source"]=="archived observation" and r["age_s"] is None for r in slices.values()),
         "History cannot be current")
    rejected = []

    def reject(label, data=prefix, pins=ids, now=current):
        try:
            describe(data,*pins,now)
        except (ValueError, KeyError, TypeError):
            rejected.append(label)
        else:
            raise ValueError("Damaged log accepted: "+label)

    reject("ended",raw,now=stamp(slices["restored"]["observed_utc"]))
    reject("stale",now=current+timedelta(seconds=45))
    reject("future",now=current-timedelta(seconds=2))
    reject("truncated_line",prefix.rstrip())
    reject("no_guest",b"{}\n")
    reject("duplicate_field",prefix+b'{"event":"frame","event":"unknown"}\n')
    reject("other_commit",pins=(commit[:-1]+("f" if commit[-1]!="f" else "a"),disk,slot))
    reject("other_disk",pins=(commit,disk[:-1]+("f" if disk[-1]!="f" else "a"),slot))
    reject("other_slot",pins=(commit,disk,slot+"a"))
    launch = next(i for i,q in enumerate(rows) if q["event"]=="launch")
    before = next(i for i,q in enumerate(rows) if q["event"]=="guest" and q["row"]["event"]=="coordinator_exit")
    for label, index, key, value in [
            ("unbound_code", launch, ("scripts","lab.py"), "0"*64),
            ("other_workload", launch, ("mode",), "other"),
            ("missing_phase", before, ("row","event"), "unknown"),
            ("unordered", -1, ("host_arrival_utc",), rows[before]["host_arrival_utc"]),
            ("no_reply", -1, ("row","uds"), None),
            ("unknown_window", -1, ("row","windows"), -2),
            ("unknown_renderer", -1, ("row","desktop","WebKitWebProcess"), False),
            ("bad_kiosk", -1, ("row","kiosk"), [0]),
            ("missing_flag", -1, ("row","status","live"), None)]:
        altered = deepcopy(rows)
        node = altered[index]
        for part in key[:-1]:
            node = node[part]
        node[key[-1]] = value
        reject(label,b"".join(json.dumps(r).encode()+b"\n" for r in altered))
    return dict(source=commit,disk_sha256=disk,slot=slot,log_sha256=sha256(raw).hexdigest(),
                files={n:sha256((HERE/n).read_bytes()).hexdigest() for n in
                       ("trial_status.py","trial_status_controls.py")},
                rejected=rejected, replay={k:{"missing":s["missing"],"flag_without_window":s["page_flag_without_window"]}
                                           for k,s in slices.items()},
                scope="Archived trial, simulated read time on the partial prefix and historical phase replay. No live access.")


if __name__ == "__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("log",type=Path)
    for key in ("commit","disk","slot"):
        ap.add_argument(key)
    args=ap.parse_args()
    need(args.log.is_file() and args.log.suffix==".jsonl" and args.log.stat().st_size<=LIMIT,"Trial log required")
    content=args.log.read_bytes()
    result=check(content,args.commit,args.disk,args.slot)
    need(len(result["rejected"])==18 and args.log.read_bytes()==content, "Incomplete controls")
    print(json.dumps(result,indent=2))
