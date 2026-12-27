"""Blackwell camera-format smoke tests. Generated test patterns only. No actual camera input."""
import argparse
import contextlib
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from media_probe import ff, inspect, run, video_hash


def free():
    row=run("nvidia-smi","-i","0","--query-gpu=name,utilization.gpu,memory.free,utilization.encoder,temperature.gpu",
            "--format=csv,noheader,nounits")
    device,u,m,e,t=[x.strip() for x in row.split(",")]
    if "5070 Ti" not in device or int(u)>=30 or int(m)<4500 or int(e) or int(t)>=75:
        raise SystemExit("Require an idle RTX 5070 Ti and spare VRAM")
    return device


def main(keep=None):
    output={"utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),"device":free(),
            "frame":"1920x1080 30p","test":"synthetic 2 s","ffmpeg":run("ffmpeg","-version").splitlines()[0],
            "profiles":{}}
    if keep is not None:
        keep=keep.resolve()
        keep.mkdir(mode=0o700,exist_ok=False)
    folder=contextlib.nullcontext(str(keep)) if keep else tempfile.TemporaryDirectory(prefix="hx-profiles-")
    with folder as td:
        for codec,profile,layout,expected in [
            ("hevc","main10","p010le","yuv420p10le"),("hevc","rext","p210le","yuv422p10le"),
            ("h264","high10","p010le","yuv420p10le"),("h264","high422","p210le","yuv422p10le")]:
            src=Path(td)/(profile+".mp4")
            edit=src.with_suffix(".mov")
            row={"requested_pixel_format":expected,"encoder":codec+"_nvenc","status":"FAIL"}
            output["profiles"][profile]=row
            try:
                ff("-f","lavfi","-i",f"testsrc2=size=1920x1080:duration=2:rate=30,format={layout}",
                   "-f","lavfi","-i","sine=frequency=440:sample_rate=48000:duration=2",
                   "-f","lavfi","-i","sine=frequency=880:sample_rate=48000:duration=2",
                   "-map","0:v","-map","1:a","-map","2:a","-c:v",row["encoder"],"-profile:v",profile,
                   "-pix_fmt",layout,"-gpu","0","-preset","p4","-b:v","12M","-c:a","aac","-b:a","160k",src)
                row["encoded"]=inspect(src,codec,"aac",2)
                row["bitstream_profile"]=run("ffprobe","-v","error","-select_streams","v:0",
                    "-show_entries","stream=profile","-of","default=nw=1:nk=1",src).strip()
                if row["encoded"]["pixel_format"]!=expected:
                    raise RuntimeError("Chroma or bit depth changed")
                ff("-i",src,"-map","0:v:0","-map","0:a?","-c:v","copy","-c:a","pcm_s24le","-ar","48000",edit)
                row["pcm_mov"]=inspect(edit,codec,"pcm_s24le",2)
                row["unchanged_video"]=video_hash(src)==video_hash(edit)
                if not row["unchanged_video"]:
                    raise RuntimeError("Copy mismatch")
                # Require CUDA frames, then download for inspection. A CPU fallback must fail this filter.
                candidates=(layout,"p016le" if layout=="p010le" else "p216le")
                for fmt in candidates:
                    try:
                        ff("-xerror","-hwaccel","cuda","-hwaccel_device","0","-hwaccel_output_format","cuda",
                           "-i",src,"-map","0:v:0","-vf","hwdownload,format="+fmt,"-f","null","-")
                    except RuntimeError:
                        if fmt==candidates[-1]:
                            raise
                    else:
                        row.update(cuda_download=fmt,status="PASS")
                        break
            except (ValueError, RuntimeError, KeyError, OSError, subprocess.SubprocessError) as exc:
                row["failure"]=str(exc).replace(td,"<temp>")[-360:]
    if keep and all(p["status"]=="PASS" for p in output["profiles"].values()):
        files={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(keep.iterdir())}
        output["fixtures"]=files
        with (keep/"manifest.json").open("x",encoding="utf8",newline="\n") as f:
            json.dump(output,f,indent=2)
            f.write("\n")
    print(json.dumps(output,indent=2))
    return 0 if all(p["status"]=="PASS" for p in output["profiles"].values()) else 1


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep",type=Path,help="Create a new directory for the test clips, PCM copies and digest list")
    raise SystemExit(main(parser.parse_args().keep))
