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


def summarize(path):
    raw=path.read_bytes()
    data=raw.decode("utf16" if raw.startswith(b"\xff\xfe") else "utf-8-sig")
    rows=[json.loads(line) for line in data.splitlines() if line.strip()]
    def all_of(event):
        return [r for r in rows if r["event"]==event]
    def one(event):
        row,=all_of(event)
        return row
    seq=all_of("guest")
    events={r["row"]["event"]:r for r in seq}
    def guest(key):
        return events[key]["row"]
    if len(events)!=len(seq) or "lab_error" in events or all_of("unreadable_marker"):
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
    if not (vm["completed"] and vm["health"] is True and vm["rc"]==0 and back["unchanged"]
            and back["sha256"]==c["raw"] and guest("boundaries")["root_readonly"] is True
            and guest("services")["ip_links"]==["lo"] and one("launch")["format"]=="qcow2"
            and {"start","arm_recording","initial","sway_exit","coordinator_exit","restored","finished"}<=events.keys()
            and one("after")["rc"]==0):
        raise ValueError("Missing proof, failed VM or backing change")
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
    frame=[r["frame"] for r in all_of("frame") if windows_inside(r["utc"])]
    received=[r["frame"] for r in all_of("received") if windows_inside(r["utc"])]
    file=one("recording_ended")
    streams=file["streams"]["streams"]
    frame_count=int(streams[0]["nb_read_frames"])
    duration=float(file["streams"]["format"]["duration"])
    def http(sample,addr):
        page=sample["t3"].get(addr,{})
        return page.get("http")==200 and page.get("html") and page.get("t3")
    results={
      "log_sha256":sha256(raw).hexdigest(),"disk_sha256":c["raw"],"commit":c["commit"],"slot":c["slot"],
      "observed_down_utc":[a,b],"observed_seconds":round(hi-lo,3),
      "host_arrival_offsets_seconds":offsets,"windows_edge_exclusion_seconds":2,
      "host_timing_in_bounds":min(offsets)>=-2 and max(offsets)<=2,
      "guest_seconds":round(snapshots[2]["uptime"]-snapshots[0]["uptime"],3),
      "guest_editor":guest("edit_failure_drill"),
      "kiosk_and_services":{k:guest(k) for k in
        ("initial","kiosk_process_exit_15s","sway_exit","coordinator_exit","down","during","still_down","restored") if k in events},
      "guest_ffmpeg":{k:guest(k).get("result") for k in events if k.startswith("media_")},
      "host_t3":{"complete_samples":len(hosts),
          "loopback_responses":sum(bool(http(s,"loopback")) for s in hosts),
          "self_tail_responses":sum(bool(http(s,"own_tail_address")) for s in hosts),
          "online_peer_counts":[s["tailscale"].get("online_peers") for s in hosts],
          "authorized_pixel_samples":[s["tailscale"].get("authorized_pixel") for s in hosts],
          "remote_auth":"Requires a separate client-side check",
          "sampling_errors_whole_trial":len(all_of("sample_error"))},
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
    return results


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("log",type=Path)
    print(json.dumps(summarize(p.parse_args().log),indent=2))
