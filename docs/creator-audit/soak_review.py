"""Check recorded times, decoded output identity, selected stream layout and T3 page observations.
This replays the measurements. The private video and PCM buffers have already been released.
"""
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import argparse
import json
import math
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import soak_probe as probe


def require(value, why):
    if not value:
        raise ValueError(why)


def digest(b):
    return sha256(b).hexdigest()


def plausible(d):
    return isinstance(d,str) and re.fullmatch("[a-f0-9]{64}",d) is not None


def progress_offset(trace):
    # The child process reports frames written, not display timestamps or packet latency.
    offsets = [(t - frames / 30, t, frames) for t, frames in trace]
    worst, at, frames = max(offsets, key=lambda x: abs(x[0]))
    outside = [t for offset, t, _ in offsets if abs(offset) > 6]
    return dict(worst_offset_s=round(worst, 6), observed_s=at, frame=frames,
                outside_6s=len(outside), first_outside_s=outside[0] if outside else None,
                last_outside_s=outside[-1] if outside else None)


def verify_recording(r, span):
    require(r["bench"] == "windows" and r["removed"] is True and r["requested_s"] == span
            and span in (12,1800), "Wrong run")
    require(r["ffmpeg"] == probe.mix.FF and r["ffprobe"] == probe.mix.PROBE
            and r["scripts"] == {f:digest((HERE/f).read_bytes()) for f in
                ("soak_probe.py","four_input.py","host_probe.py","media_probe.py","wsl_media.py")},
            "Different software")
    tx, rx = r["transfer"]
    duration = r["wall_s"]
    when = datetime.fromisoformat
    start, end = when(r["start"]),when(r["end"])
    require(start.utcoffset().total_seconds() == end.utcoffset().total_seconds() == 0
            and abs((end-start).total_seconds()-duration)<1 and span-1<=duration<=span+10, "Timing")
    offset = {}
    for trace, name in [(tx,"sender"),(rx,"receiver")]:
        require(all(isinstance(t,(int,float)) and not isinstance(t,bool) and math.isfinite(t)
                    and 0 <= t <= duration+.02 and type(f) is int and 0<=f<=span*30
                    for t,f in trace), "Unexpected timestamp or count")
        value = probe.cadence(trace,span)
        require(value==r[name] and value["no_long_gap"] and value["last_advance"]>=span-3,
                "Progress gap")
        offset[name] = progress_offset(trace)
    a,b = r["program_live"],r["program_replay"]
    require(r["frames_replayed"] == 30*span and len(a)==2 and len(set(a))==2
            and all(plausible(k) for k in a) and a==b and r["program_hashes_matched"] is True,
            "Program did not match")
    media = r["file"]
    require(media["audio_streams"]==6 and media["rate"]==48000 and media["mkv_skip_samples"]==1024
            and media["first_pts"]=="-0.021000" and media["compare_includes_priming"] is True
            and abs(media["seconds"]-span)<.1 and plausible(media["sha256"])
            and 0<media["size"]<1400 << 20, "Unexpected recording properties")
    windows = media["sampled"]
    require([m["start_s"] for m in windows]==[1,span//2,span-2],"Sampling offsets")
    for m in windows:
        require(m["layout"]=="ABCD" and [u["bus"] for u in m["signals"]]==["DE",*probe.mix.BUS],
                "Missing channel or marker")
        require(all(s["windows"]==10 and s["decoded_samples"]==48000 and 48000<=s["available"]<=64096
                    for s in m["signals"]), "Signal sample incomplete")
    return dict(seconds=span,wall_seconds=duration,frames=30*span,bytes=media["size"],
        offsets=offset, within_6s=all(v["outside_6s"] == 0 for v in offset.values()), max_gap_s={
        k:r[k]["max_s_between_advances"] for k in ("sender","receiver")},sender_samples=len(tx),
        receiver_samples=len(rx),program_matches=True,
        signal_intervals=sum(c["windows"] for w in windows for c in w["signals"]))


def verify_media(r, span):
    recording = verify_recording(r, span)
    require(recording["within_6s"], "Progress offset exceeded 6 seconds")
    return recording


def verify(r, span):
    result = verify_media(r, span)
    duration = r["wall_s"]
    when = datetime.fromisoformat
    start = when(r["start"])
    pages = r["t3"]+[r["post"]]
    period = 15 if span==1800 else 3
    require(r["page_checks_met"] is True and pages[0]["s"]<=1 and pages[-1]["s"]>=duration-.02
            and pages[-1]["s"]<duration+2 and len(r["t3"])>=span//period
            and all(p["owner"] is True and p["page"] is True and 0<=p["seconds"]<=6
                    and abs((when(p["utc"])-start).total_seconds()-p["s"])<1 for p in pages)
            and all(0 < y["s"]-x["s"] <= period+6 for x,y in zip(pages,pages[1:])),
            "Controller observations incomplete")
    require(all(abs(p["s"]-i*period)<=6 and p["s"]<duration for i,p in enumerate(r["t3"])),
            "Unexpected controller sampling interval")
    require(r["verified"] is True,"Original test failed")
    return dict(result,page_samples=len(r["t3"]),final_page=True,
        max_controller_check_s=max(p["seconds"] for p in pages),
        scope="720p30 synthetic composition, PCM program comparison including priming, local T3 page and local pipe. No proof of physical media or network delivery.")


def mutations(record, span):
    return [
        ("wrong_duration", ["requested_s"], span+1),
        ("bad_source", ["scripts","soak_probe.py"],"a"*64),
        ("unbound_tool", ["ffmpeg"],"c"*64),
        ("missing_cleanup", ["removed"],False),
        ("late_end", ["wall_s"],span+30),
        ("empty_trace", ["transfer",0],[]),
        ("lost_receiver", ["transfer",1],record["transfer"][1][:-1]),
        ("invalid_time", ["transfer",0,1,0],-1),
        ("non_monotonic", ["transfer",0,1,1],0),
        ("missing_result", ["sender","frames"],0),
        ("receiver_missing", ["receiver","samples"],0),
        ("bad_program", ["program_replay",1],"b"*64),
        ("extra_live_output", ["program_live"],record["program_live"]+["0"*64]),
        ("wrong_video", ["program_replay",0],"e"*64),
        ("short_file", ["frames_replayed"],30*span-1),
        ("fewer_tracks", ["file","audio_streams"],5),
        ("other_rate", ["file","rate"],44100),
        ("changed_skip", ["file","mkv_skip_samples"],0),
        ("unmeasured_delay", ["file","compare_includes_priming"],False),
        ("bad_duration", ["file","seconds"],span-1),
        ("no_end_check", ["file","sampled"],record["file"]["sampled"][:2]),
        ("missing_program_side", ["file","sampled",0,"signals"],record["file"]["sampled"][0]["signals"][1:]),
        ("unwanted_audio", ["file","sampled",2,"signals",0,"bus"],"ABCDE"),
        ("wrong_layout", ["file","sampled",1,"layout"],"ABCC"),
        ("controller_unknown", ["t3",1,"owner"],False),
        ("controller_failed", ["t3",2,"page"],False),
        ("no_checks", ["t3"],[]),
        ("out_of_order", ["t3",0,"s"],5),
        ("no_last_page", ["post","page"],False),
        ("failed_run", ["verified"],False)]


def reject_changes(record, span):
    refused = []
    for label, path, replacement in mutations(record, span):
        copy = deepcopy(record)
        node = copy
        for item in path[:-1]:
            node = node[item]
        node[path[-1]] = replacement
        try:
            verify(copy,span)
        except (ValueError,RuntimeError):
            refused.append(label)
        else:
            raise ValueError("Corrupt record accepted: "+label)
    return refused


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("record",type=Path)
    p.add_argument("--seconds",type=int,required=True,choices=(12,1800))
    args = p.parse_args()
    raw = args.record.read_bytes()
    r = json.loads(raw)
    verdict = verify(r,args.seconds)
    damaged = reject_changes(r,args.seconds)
    require(raw == args.record.read_bytes() and len(damaged)==30, "Incomplete control set")
    verdict.update(altered_copies_rejected=damaged, record_sha256=digest(raw),
                   code_sha256=digest(Path(__file__).read_bytes()))
    print(json.dumps(verdict,indent=2))
