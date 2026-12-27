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
from trial_summary import observe, summarize


def need(ok,reason):
    if not ok:
        raise ValueError(reason)


def check(log,commit,disk,slot):
    before=sha256(log.read_bytes()).hexdigest()
    base=observe(log)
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
      ("malformed_transport",lambda rows:rows.append(dict(event="wsl_non_json"))),
      ("wrong_backing",lambda rows:one(rows,"backing").update(sha256="0"*64)),
      ("guest_error",lambda rows:rows.append(dict(event="guest",row=dict(event="lab_error")))),
      ("duplicated_marker",lambda rows:rows.append(marker(rows,"during"))),
      ("missing_end",lambda rows:rows.remove(marker(rows,"finished"))),
      ("no_restore_evidence",lambda rows:rows.remove(marker(rows,"restored"))),
      ("unexpected_network",lambda rows:touch(rows,"services",ip_links=["lo","eth0"])),
      ("writable_root",lambda rows:touch(rows,"boundaries",root_readonly=False)),
      ("wrong_disk_format",lambda rows:one(rows,"launch").update(format="raw")),
      ("unhealthy_start",lambda rows:one(rows,"vm_end").update(health=False)),
      ("failed_baseline",lambda rows:touch(rows,"initial",uds=False)),
      ("unavailable_probe",lambda rows:touch(rows,"during",uds=None)),
      ("coordinator_not_down",lambda rows:touch(rows,"during",coordinator="active",coordinator_pid="42")),
      ("compositor_not_down",lambda rows:touch(rows,"down",sway="active",sway_pid="42")),
      ("health_responded",lambda rows:touch(rows,"still_down",uds=True)),
      ("kiosk_present",lambda rows:touch(rows,"during",kiosk=[42])),
      ("short_outage",lambda rows:touch(rows,"still_down",uptime=marker(rows,"down")["row"]["uptime"]+58)),
      ("bad_after_status",lambda rows:one(rows,"after").update(rc=1)),
      ("no_final_controller",lambda rows:rows.remove(one(rows,"after"))),
      ("repeated_final_controller",lambda rows:rows.append(one(rows,"after"))),
      ("final_controller_owner",lambda rows:one(rows,"after")["sample"]["t3"].update(owner="unknown")),
      ("final_controller_tail",lambda rows:one(rows,"after")["sample"]["t3"]["own_tail_address"].update(http=503)),
      ("final_controller_loopback",lambda rows:one(rows,"after")["sample"]["t3"]["loopback"].update(t3=False)),
      ("initial_controller_offline",lambda rows:one(rows,"before")["sample"]["tailscale"].update(online=False)),
      ("early_final_controller",lambda rows:one(rows,"after")["sample"].update(utc=marker(rows,"down")["observed_utc"])),
      ("failed_final_probe",lambda rows:rows.append(dict(event="controller_error")))]
    results={}
    with tempfile.TemporaryDirectory(prefix="hx-trial-copy-") as tmp:
        path=Path(tmp)/"copy.jsonl"
        def rerun(rows):
            path.write_text("".join(json.dumps(r)+"\n" for r in rows),encoding="utf-8")
            return observe(path)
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
        def exclude(rows,events):
            rows[:]=[r for r in rows if r["event"] not in events]
        def drop_ticks(rows):
            rows[:]=[r for r in rows if r["event"]!="obs_engine" or r["row"]["event"]!="recording"]
        def short(rows):
            # Preserve stream and duration consistency. Make only the coverage window impossible.
            end=marker(rows,"down")["host_arrival_utc"]
            one(rows,"recording_ended")["utc"]=end
        negative=[
            ("no_host_samples","windows_t3",lambda rows:exclude(rows,{"host"})),
            ("timeout_without_clock","windows_t3",lambda rows:rows.append(dict(event="sample_error"))),
            ("timeout_across_edge","windows_t3",lambda rows:rows.append(dict(event="sample_error",
                start_utc=marker(rows,"initial")["host_arrival_utc"],utc=marker(rows,"during")["host_arrival_utc"]))),
            ("no_cli_samples","linux_t3",lambda rows:exclude(rows,{"t3_linux_sample"})),
            ("no_receiver_samples","receiver",lambda rows:exclude(rows,{"received"})),
            ("no_recorder_samples","cpu_recording",lambda rows:exclude(rows,{"frame"})),
            ("no_obs_ticks","obs_recording",drop_ticks),
            ("recording_ended_early","cpu_recording",short),
            ("receiver_failed","receiver",lambda rows:one(rows,"receiver_ended").update(rc=1)),
            ("failed_restore","restored",lambda rows:touch(rows,"restored",ready=False)),
        ]
        for label,gate,change in negative:
            rows=deepcopy(orig)
            change(rows)
            report=rerun(rows)
            need(gate in report["failed_checks"] and not report["observed_continuity"],"Accepted "+label)
            try:
                summarize(path)
            except ValueError:
                results[label]="REJECTED" if base["continuity_checks"][gate] else "ALREADY_FAILED"
            else:
                raise ValueError("Unexpected continuity pass for "+label)
        rows=deepcopy(orig)
        part=marker(rows,"during")
        part["host_arrival_utc"]=(datetime.fromisoformat(part["observed_utc"])+timedelta(seconds=7)).isoformat()
        skew=rerun(rows)
        need(not skew["observed_continuity"] and not skew["host_timing_in_bounds"]
             and skew["host_t3"]["complete_samples"]==0 and
             all(skew[k]["in_window_samples"]==0 for k in ("host_ffmpeg","local_receiver","host_obs")),
             "Out-of-sync samples should be excluded")
        results["uncertain_host_time"]="ALL_WINDOWS_OVERLAP_EXCLUDED"
        rows=deepcopy(orig)
        for row in rows:
            if row["event"] in ("frame","received"):
                row["frame"]=0
        stalled=rerun(rows)
        need(not stalled["observed_continuity"] and not stalled["host_ffmpeg"]["increased"]
             and not stalled["local_receiver"]["increased"],
             "Stalled counters should not be reported as progress")
        results["stalled_frames"]="NO_PROGRESS"
    need(before==sha256(log.read_bytes()).hexdigest(),"Original log changed")
    return {"log_sha256":before,"untouched":True,"baseline_pass":base["observed_continuity"],
            "checks_on_modified_copies":results}


if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("log",type=Path)
    a.add_argument("commit")
    a.add_argument("disk")
    a.add_argument("slot")
    args=a.parse_args()
    print(json.dumps(check(args.log,args.commit,args.disk,args.slot),indent=2))
