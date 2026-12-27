"""Validate a completed trial log and check refusal of damaged copies. No guest or device access."""
import argparse
from copy import deepcopy
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from trial_summary import summarize


def need(ok,reason):
    if not ok:
        raise ValueError(reason)


def check(log,commit,disk,slot):
    before=sha256(log.read_bytes()).hexdigest()
    base=summarize(log)
    need((base["commit"],base["disk_sha256"],base["slot"])==(commit,disk,slot),"Wrong trial identity")
    need(before==base["log_sha256"],"Log changed")
    raw=log.read_bytes()
    data=raw.decode("utf16" if raw.startswith(b"\xff\xfe") else "utf-8-sig")
    orig=[json.loads(s) for s in data.splitlines() if s.strip()]
    def one(rows,key):
        row,=(r for r in rows if r["event"]==key)
        return row
    def marker(rows,key):
        row,=(r for r in rows if r["event"]=="guest" and r["row"]["event"]==key)
        return row
    def touch(rows,key,**values):
        marker(rows,key)["row"].update(values)
    changes=[
      ("wrong_backing",lambda rows:one(rows,"backing").update(sha256="0"*64)),
      ("guest_error",lambda rows:rows.append(dict(event="guest",row=dict(event="lab_error")))),
      ("duplicated_marker",lambda rows:rows.append(marker(rows,"during"))),
      ("missing_end",lambda rows:rows.remove(marker(rows,"finished"))),
      ("no_restore_evidence",lambda rows:rows.remove(marker(rows,"restored"))),
      ("unexpected_network",lambda rows:touch(rows,"services",ip_links=["lo","eth0"])),
      ("writable_root",lambda rows:touch(rows,"boundaries",root_readonly=False)),
      ("wrong_disk_format",lambda rows:one(rows,"launch").update(format="raw")),
      ("unhealthy_start",lambda rows:one(rows,"vm_end").update(health=False)),
      ("coordinator_not_down",lambda rows:touch(rows,"during",coordinator="active",coordinator_pid="42")),
      ("compositor_not_down",lambda rows:touch(rows,"down",sway="active",sway_pid="42")),
      ("health_responded",lambda rows:touch(rows,"still_down",uds=True)),
      ("kiosk_present",lambda rows:touch(rows,"during",kiosk=[42])),
      ("short_outage",lambda rows:touch(rows,"still_down",uptime=marker(rows,"down")["row"]["uptime"]+58)),
      ("bad_after_status",lambda rows:one(rows,"after").update(rc=1))]
    results={}
    with tempfile.TemporaryDirectory(prefix="hx-trial-copy-") as tmp:
        path=Path(tmp)/"copy.jsonl"
        def rerun(rows):
            path.write_text("".join(json.dumps(r)+"\n" for r in rows),encoding="utf-8")
            return summarize(path)
        check_orig=rerun(orig)
        need({k:v for k,v in base.items() if k!="log_sha256"}==
             {k:v for k,v in check_orig.items() if k!="log_sha256"},"Re-serialization changed a measurement")
        for label,change in changes:
            rows=deepcopy(orig)
            change(rows)
            try:
                rerun(rows)
            except (ValueError,KeyError):
                results[label]="REJECTED"
            else:
                raise ValueError("Unsafe acceptance: "+label)
        rows=deepcopy(orig)
        part=marker(rows,"during")
        part["host_arrival_utc"]=(datetime.fromisoformat(part["observed_utc"])+timedelta(seconds=7)).isoformat()
        skew=rerun(rows)
        need(not skew["host_timing_in_bounds"] and skew["host_t3"]["complete_samples"]==0 and
             all(skew[k]["in_window_samples"]==0 for k in ("host_ffmpeg","local_receiver","host_obs")),
             "Out-of-sync samples should be excluded")
        results["uncertain_host_time"]="ALL_WINDOWS_OVERLAP_EXCLUDED"
        rows=deepcopy(orig)
        for row in rows:
            if row["event"] in ("frame","received"):
                row["frame"]=0
        stalled=rerun(rows)
        need(not stalled["host_ffmpeg"]["increased"] and not stalled["local_receiver"]["increased"],
             "Stalled counters should not be reported as progress")
        results["stalled_frames"]="NO_PROGRESS"
    need(before==sha256(log.read_bytes()).hexdigest(),"Original log changed")
    return {"log_sha256":before,"untouched":True,"checks_on_modified_copies":results}


if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("log",type=Path)
    a.add_argument("commit")
    a.add_argument("disk")
    a.add_argument("slot")
    args=a.parse_args()
    print(json.dumps(check(args.log,args.commit,args.disk,args.slot),indent=2))
