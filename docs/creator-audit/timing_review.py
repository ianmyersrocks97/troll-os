"""Replay both generated timing logs for one platform and check the independent clock."""
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from four_input import RESCUE, sha
from wsl_media import need, BASE, LOCK

MODES = ["Source","PCM","HQX","Review","Timed","Project30"]
DEB = "8669bc77e55393c14e0dd257ba9a916007cb6da0e1074c9b5e1d53812024f2af"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check(files):
    first,second = [log[-1] for log in files]
    bench=first["bench"]
    need(bench in {"windows","debian-wsl"}, "Platform")
    for log,test in zip(files,(False,True)):
        r=log[-1]
        names=["timing_probe.py","four_input.py","media_probe.py","wsl_media.py"]
        if test:
            names.append("timing_tail.py")
        need(r["bench"]==bench and r["removed"] is True and r["tools"]=={n:sha(HERE/n) for n in names},
             "Source revision or cleanup")
        if bench=="windows":
            need(len(log)==1 and first["rescue_script"]==RESCUE==sha(HERE/"Rescue-Media.ps1"),"Rescue helper")
        else:
            p=log[0]
            need(len(log)==7 and p["stock_lock"]==LOCK and p["initrd"]==BASE and p["count"]==204
                 and p["signature_count"]>0 and p["ffmpeg_deb"]==DEB and log[-2]["action"]=="linkage"
                 and log[:-1]==files[0][:-1], "Different package set")
    src,pcm,hqx,review,timed,fixed=first["routes"]
    again,exact=second["routes"]
    need([x["mode"] for x in first["routes"]]==MODES and exact["mode"]=="Exact" and timed==again
         and second["source_sha256"]==src["sha256"] and pcm["video_packets"]==src["video_packets"]
         and exact["video_packets"]==timed["video_packets"],"Inputs or packet identity")
    schedule=list(range(75))+list(range(76,105,2))+list(range(105,180))
    need(schedule==first["source_ticks"],"Source clock")
    max_skew=0
    for r in [*first["routes"],exact]:
        partial=r is review
        grid=list(range(180)) if r is fixed else [t-30 for t in schedule if 30<=t<150] if partial else schedule
        ticks={str(k):v for k,v in Counter(y-x for x,y in zip(grid,grid[1:])).items()}
        need(r["pts_list_sha256"]==digest(json.dumps([round(k/30,6) for k in grid]).encode())
             and r["frames"]==len(grid) and r["interval_ticks"]==ticks
             and r["timing_grid_preserved"] is (r is not fixed), "Presentation timestamps")
        need(r["timecodes"]==(["01:02:03:00"] if r["mode"] in {"Source","Timed","Exact","Project30"} else []),
             "Timecode")
        need(r["white_pictures"]==(4 if r is fixed else 3) and r["markers_within_2ms"] is True
             and r["video_onsets_ms"]==([800,2000,3200] if partial else [1800,3000,4200]),"Picture markers")
        need((r["codec"],r["pixel_format"])==(("h264","yuv420p") if r["mode"] in {"Source","PCM","Review"}
             else ("dnxhd","yuv422p10le")), "Picture codec")
        expect=1 if partial else 2
        need(r["rates"]==([44100,48000] if r is src else [48000]*expect) and len(r["audio"])==expect
             and r["audio_codecs"]==(["aac" if partial or r is src else "pcm_s24le"]*expect)
             and len(r["audio_minus_video_ms"])==expect,"Track layout")
        for i,a in enumerate(r["audio"]):
            hz=1000*(i+1)
            need(a["frequency"]==hz and len(a["rising_edges_in_20ms"])==3
                 and all(abs(hz/50-n)<=1 for n in a["rising_edges_in_20ms"]), "Track identification")
            need(len(a["offset_ms"])==3 and a["offset_ms"]==r["audio_minus_video_ms"][i]
                 and max(map(abs,a["offset_ms"]))<=2,"Audio clock")
            max_skew=max(max_skew,max(map(abs,a["offset_ms"])))
            need(re.fullmatch(r"[a-f0-9]{64}",a["pcm_sha256"]), "Audio hash")
    need(pcm["audio"]==hqx["audio"]==timed["audio"]==fixed["audio"],"Changed edit audio")
    tails=second["tails"]
    need(len(tails)==2,"Missing audio tails")
    for i,t in enumerate(tails):
        need(t["kept_samples"]==exact["audio"][i]["samples48k"]==288000
             and t["input_samples"]==timed["audio"][i]["samples48k"]==288000+t["tail_samples"]
             and 0<=t["tail_samples"]<=1024 and t["prefix_matched"] is True and t["tail_peak24"]==0
             and re.fullmatch("[0-9a-f]{64}",t["prefix_sha256"]),"PCM end or prefix")
    return dict(bench=bench,frames={r["mode"]:r["frames"] for r in [*first["routes"],exact]},
                source_timecode=src["timecodes"],without_timecode=[r["mode"] for r in first["routes"] if not r["timecodes"]],
                tail_samples=[t["tail_samples"] for t in tails],all_trailing_samples_zero=True,max_abs_marker_skew_ms=max_skew,
                identical_timed_repeats=True,leading_audio_bytes_identical=True)


def controls(files):
    denied=[]
    for key, file, path, replacement in [
        ("cleanup",0,("removed",),False),("missing_pts",0,("routes",1,"pts_list_sha256"),""),
        ("retimed",0,("routes",2,"frames"),180),("lost_timecode",1,("routes",1,"timecodes"),[]),
        ("wrong_flash",0,("routes",1,"video_onsets_ms",2),4233),
        ("wrong_bus",0,("routes",3,"audio",0,"frequency"),2000),
        ("shifted_tone",0,("routes",3,"audio",0,"offset_ms",2),16),
        ("lost_audio",1,("routes",1,"audio"),[]),
        ("unnecessary_cut",1,("tails",0,"kept_samples"),287999),
        ("changed_prefix",1,("tails",1,"prefix_matched"),False),
        ("nonzero_tail",1,("tails",1,"tail_peak24"),77),
        ("changed_picture",1,("routes",1,"video_packets"),"different")]:
        changed=deepcopy(files)
        node=changed[file][-1]
        for k in path[:-1]:
            node=node[k]
        node[path[-1]]=replacement
        try:
            check(changed)
        except RuntimeError:
            denied.append(key)
        else:
            raise ValueError("Control failed: "+key)
    return denied


if __name__=="__main__":
    one,two=map(Path,sys.argv[1:])
    original=[p.read_bytes() for p in (one,two)]
    data=[[json.loads(s) for s in raw.splitlines() if s] for raw in original]
    result=check(data)
    result.update(logs=[digest(s) for s in original],controls=controls(data),reviewer=sha(Path(__file__)))
    need(len(result["controls"])==12 and [one.read_bytes(),two.read_bytes()]==original,"Review incomplete")
    print(json.dumps(result,indent=2))
