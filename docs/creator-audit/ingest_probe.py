"""Read hash-verified synthetic Windows NVENC profiles, verify Linux decode and editing intermediates."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from media_probe import ff, inspect, video_hash

PROFILES=(("main10","hevc","420"),("rext","hevc","422"),("high10","h264","420"),("high422","h264","422"))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checked(path,expected):
    if not path.is_file() or path.resolve()!=path or path.stat().st_size>30_000_000:
        raise ValueError("Expected a regular test fixture")
    data=path.read_bytes()
    if digest(data)!=expected:
        raise ValueError("Changed fixture: "+path.name)
    return data


def clean(s,root):
    return re.sub(r"0x[0-9a-fA-F]{6,}", "<addr>",s.replace(str(root),"<temp>"))[:450]


def exercise(folder,manifest_hash,gpu):
    manifest=json.loads(checked(folder/"manifest.json",manifest_hash))
    if manifest["test"]!="synthetic 2 s" or manifest["frame"]!="1920x1080 30p":
        raise ValueError("Require synthetic 2s HD fixtures")
    rows={}
    with tempfile.TemporaryDirectory(prefix="hx-import-") as td:
        root=Path(td)
        for name,codec,sampling in PROFILES:
            ref=manifest["profiles"][name]
            fmt="yuv"+sampling+"p10le"
            if ref["status"]!="PASS" or ref["encoded"]["pixel_format"]!=fmt:
                raise ValueError("Unqualified source "+name)
            src=root/(name+".mp4")
            sha=manifest["fixtures"][src.name]
            src.write_bytes(checked(folder/src.name,sha))
            r=rows[name]={"expected":fmt,"input_sha256":sha,"cpu":"FAIL","cuda":"FAIL" if gpu else "NOT_RUN"}
            if gpu:
                # Try only the expected 10-bit plane layout and its 16-bit storage equivalent.
                for fmt2 in (("p010le","p016le") if sampling=="420" else ("p210le","p216le")):
                    try:
                        test=subprocess.run(["ffmpeg","-v","error","-nostdin","-xerror","-hwaccel","cuda",
                            "-hwaccel_device","0","-hwaccel_output_format","cuda","-i",str(src),"-map","0:v:0","-vf",
                            "hwdownload,format="+fmt2,"-progress","pipe:1","-f","null","-"],capture_output=True,
                            timeout=60,text=True,errors="replace")
                        frames=re.findall(r"(?m)^frame=\s*(\d+)\s*$",test.stdout)
                        if test.returncode or not frames or int(frames[-1])!=60 or "progress=end" not in test.stdout:
                            raise RuntimeError(clean(test.stderr,td) or "Missing frames or incomplete CUDA decode")
                        r.update(cuda="PASS",cuda_download=fmt2,cuda_frames=60)
                        break
                    except (RuntimeError,subprocess.SubprocessError) as exc:
                        r.setdefault("rejected_layouts",{})[fmt2]=str(exc).replace(td,"<temp>")[:450]
            try:
                r["source"]=inspect(src,codec,"aac",2)
                if r["source"]["pixel_format"]!=fmt:
                    raise ValueError("Input format drift")
                pcm=root/(name+"-pcm.mov")
                r["pcm_status"]="FAIL"
                try:
                    ff("-i",src,"-map","0:v:0","-map","0:a","-c:v","copy","-c:a","pcm_s24le","-ar","48000",pcm)
                    r["same_video"]=video_hash(src)==video_hash(pcm)
                    r["pcm"]=inspect(pcm,codec,"pcm_s24le",2)
                    if r["same_video"] and r["pcm"]["pixel_format"]==fmt:
                        r["pcm_status"]="PASS"
                except (ValueError,RuntimeError,OSError,KeyError,subprocess.SubprocessError) as exc:
                    # Direct DNxHR from the original does not depend on a working MOV remux.
                    r["pcm_error"]=str(exc).replace(td,"<temp>")[:300]
                    if pcm.exists():
                        summary=subprocess.run(["ffprobe","-v","error","-threads","2","-count_frames","-select_streams","v:0",
                            "-show_entries","stream=codec_name,codec_tag_string,nb_frames,nb_read_frames,pix_fmt,profile",
                            "-of","json",str(pcm)],capture_output=True,timeout=30,text=True,errors="replace")
                        r["pcm_probe"]=dict(rc=summary.returncode,video=summary.stdout[:400],stderr=clean(summary.stderr,td))
                        test=subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-threads","2","-i",str(pcm),
                            "-map","0:v:0","-f","null","-"],capture_output=True,timeout=60,text=True,errors="replace")
                        r["pcm_readback"]=dict(rc=test.returncode,stderr=clean(test.stderr,td))
                master=root/(name+"-hqx.mov")
                ff("-hwaccel","none","-threads","2","-i",src,"-map","0:v:0","-map","0:a",
                   "-c:v","dnxhd","-profile:v","dnxhr_hqx","-pix_fmt","yuv422p10le","-threads","2",
                   "-c:a","pcm_s24le","-ar","48000",master)
                r["master"]=inspect(master,"dnxhd","pcm_s24le",2)
                proxy=root/(name+"-review.mp4")
                ff("-threads","2","-i",master,"-map","0:v:0","-map","0:a","-c:v","libx264","-threads","2",
                   "-pix_fmt","yuv420p","-crf","18","-preset","veryfast","-c:a","aac","-b:a","192k",proxy)
                r["review"]=inspect(proxy,"h264","aac",2)
                if (r["master"]["pixel_format"]=="yuv422p10le" and
                       r["review"]["pixel_format"]=="yuv420p" and digest(src.read_bytes())==sha):
                    r["master_and_review"]="PASS"
                    if r["pcm_status"]=="PASS":
                        r["cpu"]="PASS"
            except (ValueError,RuntimeError,OSError,KeyError,subprocess.SubprocessError) as exc:
                r["error"]=str(exc).replace(td,"<temp>")[-360:]
    return dict(clip_manifest_sha256=manifest_hash,clips=rows,cpu_pass=all(x["cpu"]=="PASS" for x in rows.values()),
                cuda_pass=all(x["cuda"]=="PASS" for x in rows.values()) if gpu else None)


if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("fixture_dir",type=Path)
    a.add_argument("sha256")
    a.add_argument("--cuda",action="store_true")
    arg=a.parse_args()
    if arg.cuda:
        from profile_probe import free
        free()
    out=exercise(arg.fixture_dir.absolute(),arg.sha256,arg.cuda)
    print(json.dumps(out,indent=2))
    raise SystemExit(0 if out["cpu_pass"] and out["cuda_pass"] is not False else 1)
