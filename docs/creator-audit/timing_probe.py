"""Check phone-style timing changes with generated video, two click tracks and a source timecode.

Uses only the private CPU bench from four_input.py. No real recording, device, or GUI.
Each route is measured independently. Per-route differences stay visible in the output.
"""
import array
from collections import Counter
import hashlib
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import four_input as lab
from media_probe import ff, run, video_hash
from wsl_media import need

TC = "01:02:03:00"
MARKS = (54, 90, 126)
TICKS = [n for n in range(180) if not (75 <= n <= 104 and n % 2)]
FREQUENCIES = (1000, 2000)


def make(path):
    inputs = ["-f", "lavfi", "-i", "color=black:s=1280x720:r=30:d=6"]
    hits = "+".join(f"between(t,{n/30:.2f},{n/30+.04:.2f})" for n in MARKS)
    for hz, rate in zip(FREQUENCIES, (44100,48000)):
        inputs += ["-f", "lavfi", "-i", f"aevalsrc='0.4*sin(2*PI*{hz}*t)*({hits})':s={rate}:d=6"]
    flashes = "+".join(f"eq(n,{n})" for n in MARKS)
    graph = (f"drawbox=x=0:y=0:w=iw:h=ih:c=white:t=fill:enable='{flashes}',"
             "select='not(between(n,75,104)*mod(n,2))'")
    ff("-xerror", *inputs, "-map", "0:v", "-map", "1:a", "-map", "2:a", "-vf", graph,
       "-fps_mode:v", "vfr", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-threads", 2,
       "-colorspace", "bt709", "-color_trc", "bt709", "-color_primaries", "bt709",
       "-video_track_timescale", "90000", "-c:a", "aac", "-b:a", "128k", "-timecode", TC, path)


def inspect_audio(path, index, freq, marks, start):
    data = lab.raw(path, "-map", f"0:a:{index}", "-ar", "48000", "-ac", "1", "-f", "s16le")
    pcm = array.array("h", data)
    need(sys.byteorder == "little" and len(pcm) > 48000*3, "Audio decode")
    active = [i for i, v in enumerate(pcm) if abs(v) > 2400]
    groups = []
    for i in active:
        if not groups or i - groups[-1][-1] > 96:
            groups.append([])
        groups[-1].append(i)
    need(len(groups)==len(marks), "Wrong number of pulse groups")
    offsets, cycles = [], []
    for g, n in zip(groups, marks):
        # Count rising transitions in 20 ms inside the burst. Each track has its own identifier.
        a = g[0] + 240
        rises = sum(pcm[i] <= 0 < pcm[i+1] for i in range(a, a+960))
        need(abs(rises - freq//50) <= 1, "Wrong audio bus")
        cycles.append(rises)
        offsets.append(round(1000*(start + g[0]/48000-n/30),3))
    return dict(frequency=freq,rising_edges_in_20ms=cycles,offset_ms=offsets,
                samples48k=len(pcm),pcm_sha256=hashlib.sha256(data).hexdigest())


def inspect(path, mode):
    info = json.loads(run("ffprobe","-v","error","-count_frames","-show_streams","-of","json",path))
    streams = info["streams"]
    v, = [s for s in streams if s["codec_type"]=="video"]
    sound = [s for s in streams if s["codec_type"]=="audio"]
    frames = json.loads(run("ffprobe","-v","error","-select_streams","v:0","-show_frames",
                            "-show_entries","frame=best_effort_timestamp_time","-of","json",path))["frames"]
    pts = [float(f["best_effort_timestamp_time"]) for f in frames]
    ticks = [round(t*30) for t in pts]
    need(all(b>a for a,b in zip(pts,pts[1:])), "Nonmonotonic presentation clock")
    values = lab.raw(path,"-map","0:v:0","-vf","scale=1:1:flags=area","-pix_fmt","gray",
                     "-fps_mode:v","passthrough","-f","rawvideo")
    need(len(values)==len(pts)==int(v["nb_read_frames"]), "Missing decoded pictures")
    need(all(x<45 or x>210 for x in values), "Ambiguous marker")
    white = [i for i,n in enumerate(values) if n>210]
    flashes = [round(pts[i]*1000,3) for i in white if i==0 or values[i-1]<45]
    review = mode=="Review"
    marks = [m-30 if review else m for m in MARKS]
    expected = [t-30 for t in TICKS if 30<=t<150] if review else TICKS
    same = ticks==expected and all(abs(t-n/30)<.00002 for t,n in zip(pts,expected))
    need(len(sound)==(1 if review else 2), "Track count")
    channels = [inspect_audio(path,i,FREQUENCIES[i],marks,float(a["start_time"])) for i,a in enumerate(sound)]
    labels = sorted(set(s["tags"]["timecode"] for s in streams if "timecode" in s.get("tags",{})))
    audio_error = max(abs(o) for c in channels for o in c["offset_ms"])
    flash_error = (max(abs(ms-n*1000/30) for n,ms in zip(marks,flashes)) if len(flashes)==3 else None)
    skew = [[round(n*1000/30+t-ms,3) for n,ms,t in zip(marks,flashes,c["offset_ms"])]
            for c in channels] if len(flashes)==3 else []
    return dict(mode=mode,sha256=lab.sha(path),bytes=path.stat().st_size,
        frames=len(frames),codec=v["codec_name"],pixel_format=v["pix_fmt"],rates=[int(a["sample_rate"]) for a in sound],
        audio_codecs=[a["codec_name"] for a in sound],colors=[v.get(k) for k in ("color_space","color_transfer","color_primaries")],
        timing_grid_preserved=same,video_packets=video_hash(path),timecodes=labels,
        interval_ticks={str(k):v for k,v in Counter(b-a for a,b in zip(ticks,ticks[1:])).items()},
        pts_list_sha256=hashlib.sha256(json.dumps(pts).encode()).hexdigest(),
        video_onsets_ms=flashes,audio=channels,audio_minus_video_ms=skew,white_pictures=len(white),
        markers_within_2ms=flash_error is not None and flash_error<=2 and audio_error<=2)


def local_route(src,mode):
    output=src.with_name(mode+(".mp4" if mode=="Review" else ".mov"))
    if mode=="Review":
        ff("-xerror","-ss","1","-threads","2","-i",src,"-t","4","-map","0:v:0","-map","0:a:0",
           "-c:v","libx264","-threads","2","-preset","veryfast","-crf","18","-pix_fmt","yuv420p",
           "-c:a","aac","-ar","48000","-b:a","192k","-map_metadata","-1","-map_chapters","-1",output)
        return output
    args = ["-c:v","copy"] if mode=="PCM" else [
            "-c:v","dnxhd","-profile:v","dnxhr_hqx","-pix_fmt","yuv422p10le","-threads","2"]
    if mode=="Timed":
        args += ["-fps_mode:v","passthrough","-timecode",TC]
    elif mode=="Project30":
        args += ["-vf","fps=30:round=up","-fps_mode:v","cfr","-timecode",TC]
    ff("-xerror","-threads","2","-i",src,"-map","0:v:0","-map","0:a",*args,
       "-c:a","pcm_s24le","-ar","48000","-map_metadata","-1","-map_chapters","-1",output)
    return output


def exercise(folder,windows):
    need(shutil.disk_usage(folder).free>2<<30 and folder.resolve()==folder, "Timing bench space")
    source=folder/"timing.mp4"
    make(source)
    ref=inspect(source,"Source")
    need(ref["rates"]==[44100,48000] and ref["timecodes"]==[TC] and ref["frames"]==165
         and ref["timing_grid_preserved"] and ref["markers_within_2ms"], "Invalid input")
    rows=[ref]
    for mode in ("PCM","HQX","Review","Timed","Project30"):
        dest=(lab.convert_windows(source,mode) if windows and mode in ("PCM","HQX","Review")
              else local_route(source,mode))
        got=inspect(dest,mode)
        need(lab.sha(source)==ref["sha256"],"Source changed")
        if mode=="PCM":
            need(got["video_packets"]==ref["video_packets"], "Picture packets changed")
        rows.append(got)
    return dict(routes=rows,source_ticks=TICKS,expected_full_markers_ms=[1800,3000,4200],
                tools={n:lab.sha(HERE/n) for n in ("timing_probe.py","four_input.py","media_probe.py","wsl_media.py")},
                rescue_script=lab.RESCUE if windows else None,
                scope="Six-second generated SDR AVC/AAC file. Two mono pulse tracks. The Windows first three conversions use the standalone helper. No camera, HDR or Resolve application test.")


if __name__ == "__main__":
    lab.main(exercise, __doc__)
