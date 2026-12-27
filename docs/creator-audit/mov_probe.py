"""Test H.264 MOV tag choices on the same hash-verified 1080p30 High 4:2:2 synthetic source.
This is a CPU test. It cannot establish compatibility with a specific NLE.
"""
import argparse
import datetime
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from media_probe import clean, digest, ff, inspect, run, video_hash


def decoded_hash(p):
    return ff("-xerror","-hwaccel","none","-threads","2","-i",p,"-map","0:v:0",
              "-pix_fmt","yuv422p10le","-c:v","rawvideo","-threads","2","-f","hash","-hash","sha256","-").strip()


def describe(p,td):
    proc=subprocess.run(["ffprobe","-v","error","-threads","2","-count_frames","-show_entries",
        "stream=codec_name,codec_tag_string,nb_frames,nb_read_frames,pix_fmt,profile,sample_rate",
        "-of","json",str(p)],capture_output=True,timeout=60,text=True,errors="replace")
    return dict(rc=proc.returncode,streams=json.loads(proc.stdout or "{}").get("streams",[]),
                errors=clean(proc.stderr,td))


def exercise(folder,manifest_hash):
    src_name="high422.mp4"
    if folder is not None:
        from ingest_probe import checked
        manifest=json.loads(checked(folder/"manifest.json",manifest_hash))
        src_hash=manifest["fixtures"][src_name]
        if manifest["test"]!="synthetic 2 s" or manifest["frame"]!="1920x1080 30p":
            raise ValueError("Unexpected fixture set")
    variants={
        "auto":[],
        "force_avc1":["-tag:v","avc1"],
        "format_unofficial":["-tag:v","avc1","-f_strict","unofficial"],
        "strict_unofficial":["-tag:v","avc1","-strict","unofficial"],
        "paired_fixture":None,
    }
    rows={}
    with tempfile.TemporaryDirectory(prefix="hx-mov-") as td:
        source=Path(td)/src_name
        if folder is None:
            # Can be performed without a GPU, camera, staging kit or host share.
            variants={k:variants[k] for k in ("auto","format_unofficial")}
            ff("-xerror","-f","lavfi","-i","testsrc2=size=1920x1080:rate=30:duration=2",
               "-f","lavfi","-i","sine=frequency=440:sample_rate=48000:duration=2",
               "-f","lavfi","-i","sine=frequency=880:sample_rate=48000:duration=2",
               "-map","0:v:0","-map","1:a:0","-map","2:a:0","-c:v","libx264",
               "-preset","ultrafast","-threads","2","-pix_fmt","yuv422p10le","-profile:v","high422",
               "-c:a","aac","-ar","48000",source)
            src_hash=digest(source.read_bytes())
        else:
            source.write_bytes(checked(folder/src_name,src_hash))
        ref=inspect(source,"h264","aac",2)
        if ref["pixel_format"]!="yuv422p10le" or ref["frames"]!=60:
            raise ValueError("Expected 60 High 4:2:2 frames")
        pic,video=decoded_hash(source),video_hash(source)
        if not all(t.startswith("SHA256=") and len(t)==71 for t in (pic,video)):
            raise ValueError("Source not hashed")
        for name,flags in variants.items():
            path=Path(td)/(name+".mov")
            row=rows[name]=dict(flags=flags,passed=False)
            try:
                if flags is None:
                    path.write_bytes(checked(folder/"high422.mov",manifest["fixtures"]["high422.mov"]))
                else:
                    ff("-xerror","-threads","2","-i",source,"-map","0:v:0","-map","0:a",
                       "-c:v","copy",*flags,"-c:a","pcm_s24le","-ar","48000",path)
                row["file_sha256"]=digest(path.read_bytes())
                row["probe"]=describe(path,td)
                row["bitstream_equal"]=video_hash(path)==video
                row["decoded"]=inspect(path,"h264","pcm_s24le",2)
                row["pictures_equal"]=decoded_hash(path)==pic
                row["passed"]=(row["probe"]["rc"]==0 and not row["probe"]["errors"]
                    and row["bitstream_equal"] and row["pictures_equal"]
                    and row["decoded"]["pixel_format"]==ref["pixel_format"]
                    and row["probe"]["streams"][0]["codec_tag_string"]=="avc1")
            except (OSError,RuntimeError,ValueError,KeyError,IndexError,subprocess.SubprocessError) as exc:
                row["error"]=clean(str(exc),td)
        if digest(source.read_bytes())!=src_hash:
            raise ValueError("Original changed")
    return dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                ffmpeg=run("ffmpeg","-version").splitlines()[0],
                generated_locally=folder is None,source_sha256=src_hash,source=ref,
                picture_hash=pic,packet_hash=video,variants=rows,
                usable_local_remux=any(rows[k]["passed"] for k in variants if k!="paired_fixture"))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--from-pattern",action="store_true",help="Generate a CPU-only High 4:2:2 source here")
    p.add_argument("fixture_dir",type=Path,nargs="?")
    p.add_argument("sha256",nargs="?")
    a=p.parse_args()
    if bool(a.fixture_dir)!=bool(a.sha256) or bool(a.fixture_dir)==a.from_pattern:
        p.error("Use --from-pattern or provide both a fixture directory and SHA-256")
    result=exercise(a.fixture_dir.absolute() if a.fixture_dir else None,a.sha256)
    print(json.dumps(result,indent=2))
    raise SystemExit(0 if result["usable_local_remux"] else 1)
