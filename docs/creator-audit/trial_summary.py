"""Correlate UTC samples strictly inside an observed service outage. Fail closed on partial trials."""
import argparse
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path


def timestamp(value):
    dt=datetime.fromisoformat(value)
    if not dt.tzinfo:
        raise ValueError("UTC timestamp required")
    return dt.timestamp()


def observe(path):
    """A completed trial must include both independent controller checks."""
    return _measure(path, interrupted=False)


def interrupted_report(path):
    """Bounded observations without fabricating an exit or accepting the trial."""
    return _measure(path, interrupted=True)


def _measure(path, *, interrupted):
    raw=path.read_bytes()
    data=raw.decode("utf16" if raw.startswith(b"\xff\xfe") else "utf-8-sig")
    rows=[json.loads(line) for line in data.splitlines() if line.strip()]
    def all_of(event):
        return [r for r in rows if r["event"]==event]
    def one(event):
        found=all_of(event)
        if len(found)!=1:
            raise ValueError("Expected a single "+event+" record")
        return found[0]
    if all_of("storage_abort"):
        raise ValueError("Recording cancelled to protect available storage")
    if all_of("recording_failed"):
        raise ValueError("Independent recording failed")
    seq=all_of("guest")
    events={r["row"]["event"]:r for r in seq}
    def guest(key):
        return events[key]["row"]
    if len(events)!=len(seq) or "lab_error" in events or all_of("unreadable_marker") or all_of("wsl_non_json"):
        raise ValueError("Missing or ambiguous guest records")
    a,b=[events[k]["observed_utc"] for k in ("down","still_down")]
    lo,hi=timestamp(a),timestamp(b)
    def inside(start,end=None):
        return lo<timestamp(start)<=timestamp(end or start)<hi
    # T3 CLI samples share the WSL clock with the serial reader. For independent Windows
    # capture require both observation intervals, excluding two seconds at both edges.
    arrival=[timestamp(events[name]["host_arrival_utc"]) for name in ("down","during","still_down")]
    offsets=[round(t-timestamp(events[name]["observed_utc"]),3)
             for name,t in zip(("down","during","still_down"),arrival)]
    def windows_inside(start,end=None):
        return (max(lo,arrival[0])+2<timestamp(start)<=timestamp(end or start)<min(hi,arrival[-1])-2
                and min(offsets)>=-2 and max(offsets)<=2)
    c=one("checking")
    vm=one("vm_end")
    back=one("backing")
    if interrupted:
        if all_of("after") or rows[-1]["event"] not in ("obs_end","controller_error","trial_process_exit"):
            raise ValueError("Only a missing final controller sample can be described")
    else:
        if one("after")["rc"]!=0 or all_of("controller_error"):
            raise ValueError("Unsuccessful final controller check")
        if all_of("trial_process_exit") and one("trial_process_exit")["rc"]!=0:
            raise ValueError("Failed controller process")
    if not (vm["completed"] and vm["health"] is True and vm["rc"]==0 and back["unchanged"]
            and back["sha256"]==c["raw"] and guest("boundaries")["root_readonly"] is True
            and guest("services")["ip_links"]==["lo"] and one("launch")["format"]=="qcow2"
            and {"start","arm_recording","initial","sway_exit","coordinator_exit","restored","finished"}<=events.keys()):
        raise ValueError("Missing proof, failed VM or backing change")
    initial=guest("initial")
    if not (initial["uds"] is True and initial["sway"]==initial["coordinator"]=="active"
            and len(initial["kiosk"])==1 and initial["windows"]>0):
        raise ValueError("No healthy baseline for the outage")
    snapshots=[guest(k) for k in ("down","during","still_down")]
    if not all(p["sway"]==p["coordinator"]=="inactive" and p["uds"] is False
               and not p["kiosk"] and p["desktop"]["sway"]==0 and p["sway_pid"]=="0"
               and p["coordinator_pid"]=="0" for p in snapshots) or not inside(events["during"]["observed_utc"]):
        raise ValueError("Service outage was not established")
    if not (snapshots[0]["uptime"] < snapshots[1]["uptime"] < snapshots[2]["uptime"]
            and snapshots[2]["uptime"]-snapshots[0]["uptime"]>=59):
        raise ValueError("Service outage was not established")
    linux=[r for r in all_of("t3_linux_sample") if inside(r["start_utc"],r["utc"])]
    hosts=[r["sample"] for r in all_of("host") if windows_inside(r["sample"]["utc"],r["end_utc"])]
    # An incomplete probe must not disappear simply because it timed out at an edge.
    def possible_overlap(r):
        if not r.get("start_utc") or not r.get("utc"):
            return True
        start,end=timestamp(r["start_utc"]),timestamp(r["utc"])
        return end<start or (start<=max(hi,arrival[-1]) and end>=min(lo,arrival[0]))
    gaps=sum(possible_overlap(r) for r in all_of("sample_error"))
    frame=[r["frame"] for r in all_of("frame") if windows_inside(r["utc"])]
    received=[r["frame"] for r in all_of("received") if windows_inside(r["utc"])]
    file=one("recording_ended")
    streams=file["streams"]["streams"]
    frame_count=int(streams[0]["nb_read_frames"])
    duration=float(file["streams"]["format"]["duration"])
    def http(sample,addr):
        page=sample["t3"].get(addr,{})
        return page.get("http")==200 and page.get("html") and page.get("t3")
    for tag in (("before",) if interrupted else ("before","after")):
        sample=one(tag)["sample"]
        start,end=timestamp(sample["utc"]),timestamp(sample["end_utc"])
        if not (start<=end and (end<lo if tag=="before" else start>hi)
                and sample["tailscale"].get("online") is True and sample["t3"].get("owner")=="T3 Code (Beta).exe"
                and http(sample,"loopback") and http(sample,"own_tail_address")):
            raise ValueError("Unverified "+tag+" controller endpoint")
    results={
      "log_sha256":sha256(raw).hexdigest(),"disk_sha256":c["raw"],"commit":c["commit"],"slot":c["slot"],
      "observed_down_utc":[a,b],"observed_seconds":round(hi-lo,3),
      "host_arrival_offsets_seconds":offsets,"windows_edge_exclusion_seconds":2,
      "host_timing_in_bounds":min(offsets)>=-2 and max(offsets)<=2,
      "guest_seconds":round(snapshots[2]["uptime"]-snapshots[0]["uptime"],3),
      "guest_editor":guest("edit_failure_drill"),
      "guest_file_replay":guest("file_replay") if "file_replay" in events else {"tested":False},
      "kiosk_and_services":{k:guest(k) for k in
        ("initial","renderer_not_run","renderer_exit","kiosk_process_not_run","kiosk_process_exit_15s",
         "sway_exit","coordinator_exit","down","during","still_down","restored") if k in events},
      "guest_ffmpeg":{k:guest(k).get("result") for k in events if k.startswith("media_")},
      "guest_mov":{k:guest(k) for k in events if k=="mov" or k.startswith("mov_")},
      "host_t3":{"complete_samples":len(hosts),
          "loopback_responses":sum(bool(http(s,"loopback")) for s in hosts),
          "self_tail_responses":sum(bool(http(s,"own_tail_address")) for s in hosts),
          "online_peer_counts":[s["tailscale"].get("online_peers") for s in hosts],
          "authorized_pixel_samples":[s["tailscale"].get("authorized_pixel") for s in hosts],
          "remote_auth":"Requires a separate client-side check",
          "sampling_errors_whole_trial":len(all_of("sample_error")),"possible_outage_errors":gaps},
      "linux_t3":{"complete_samples":len(linux),
          "cli_and_html":sum(r["cli_rc"]==0 and r["ui"] and r["thread_list_json"] for r in linux),
          "phases":[r["phase"] for r in linux]},
      "host_ffmpeg":{"encoder":one("recording_started")["encoder"],"in_window_samples":len(frame),
          "range":([frame[0],frame[-1]] if frame else None),
          "increased":len(frame)>1 and frame[0]<frame[-1] and all(i<=j for i,j in zip(frame,frame[1:])),
          "decoded":file["decode_rc"]==file["ffmpeg_rc"]==0 and len(streams)==2 and
                    [s["codec_name"] for s in streams]==["h264","aac"] and abs(frame_count-30*duration)<4,
          "frames":frame_count,"duration":duration}}
    receiver=one("receiver_ended")
    latest=(all_of("received") or [{}])[-1].get("frame")
    results["local_receiver"]={"type":"MPEG-TS pipe","rc":receiver["rc"],"total_frames":latest,
        "matches_recording":receiver["rc"]==0 and latest==frame_count,
        "range":([received[0],received[-1]] if received else None),"in_window_samples":len(received),
        "increased":len(received)>1 and received[0]<received[-1] and
                    all(i<=j for i,j in zip(received,received[1:]))}
    obs=[r["row"] for r in all_of("obs_engine")]
    ticks=[r for r in obs if r["event"]=="recording" and windows_inside(r["utc"])]
    results["host_obs"]={"rc":[r["rc"] for r in all_of("obs_end")],"errors":len(all_of("obs_error")),
        "in_window_samples":len(ticks),"range":([ticks[0]["frames"],ticks[-1]["frames"]] if ticks else None),
        "increased":len(ticks)>1 and all(i["frames"]<j["frames"] for i,j in zip(ticks,ticks[1:])),
        "ticks":ticks,"metrics":[r["text"] for r in all_of("obs_metric")],
        "summary":[r for r in obs if r["event"] not in ("recording","encoders")]}
    # This verdict covers measured controller and capture continuity only. It does not
    # certify a fresh Pixel login, smooth output, a real camera or a physical recovery.
    requested=one("before")
    start_at=timestamp(one("recording_started")["utc"])
    end_at=timestamp(file["utc"])
    def brackets(records,field):
        return (any(timestamp(r["utc"])<arrival[0] and r[field]>0 for r in records)
                and any(timestamp(r["utc"])>arrival[-1] and r[field]>0 for r in records))
    recorder=results["host_ffmpeg"]
    recorder["spans_outage"]=(start_at<arrival[0]<arrival[-1]<end_at and
        start_at+duration>=arrival[-1] and brackets(all_of("frame"),"frame"))
    sink=results["local_receiver"]
    sink["spans_outage"]=brackets(all_of("received"),"frame")
    studio=results["host_obs"]
    studio["requested_seconds"]=requested["obs_seconds"]
    studio["spans_outage"]=brackets([r for r in obs if r["event"]=="recording"],"frames")
    controller=results["host_t3"]
    linux_state=results["linux_t3"]
    linux_state["requested"]=requested["headless_t3"]
    restored=guest("restored")
    gates={
        "sample_times":results["host_timing_in_bounds"] and arrival[0]<arrival[1]<arrival[2],
        "windows_t3":(not gaps and len(hosts)>=3 and controller["loopback_responses"]==len(hosts)
                      and controller["self_tail_responses"]==len(hosts)
                      and all(s["tailscale"].get("online") is True for s in hosts)),
        "linux_t3":(linux_state["requested"] is True and len(linux)>=2
                    and {"down","during"}<=set(linux_state["phases"])
                    and linux_state["cli_and_html"]==len(linux)),
        "cpu_recording":(recorder["encoder"]=="libx264" and recorder["increased"]
                         and recorder["spans_outage"] and recorder["decoded"]),
        "receiver":(sink["increased"] and sink["matches_recording"] and sink["spans_outage"]),
        "obs_recording":(studio["requested_seconds"]>0 and studio["rc"]==[0] and not studio["errors"]
                         and studio["increased"] and studio["spans_outage"]
                         and any(r["event"]=="content_pass" for r in obs)),
        "restored":(restored["ready"] is True and restored["uds"] is True
                    and restored["sway"]==restored["coordinator"]=="active" and restored["windows"]>0
                    and len(restored["kiosk"])==1),
    }
    if interrupted:
        gates["final_controller_sample"]=False
        results["incomplete"]=True
        results["scope"]="Interrupted trial. No terminal controller observation. Never a continuity pass."
    results["continuity_checks"]=gates
    results["failed_checks"]=[name for name,ok in gates.items() if not ok]
    results["observed_continuity"]=all(gates.values())
    return results


def summarize(path):
    report=observe(path)
    if not report["observed_continuity"]:
        raise ValueError("Missing or failed continuity checks: "+", ".join(report["failed_checks"]))
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("log",type=Path)
    p.add_argument("--interrupted",action="store_true",help="Inspect a missing final sample. Always fails.")
    args=p.parse_args()
    report=interrupted_report(args.log) if args.interrupted else observe(args.log)
    print(json.dumps(report,indent=2))
    raise SystemExit(0 if report["observed_continuity"] else 1)
