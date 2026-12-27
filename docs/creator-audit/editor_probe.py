"""Try the shipped F15 video adapter, break its executable search path, then cut the same generated sources.
This test never opens a project, captures a device or asks the coordinator to execute a task.
"""
import array
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent


def need(b,why):
    if not b:
        raise ValueError(why)


def call(*args):
    return subprocess.run([str(x) for x in args],check=True,capture_output=True,
                          stdin=subprocess.DEVNULL,timeout=100).stdout


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def inspect(ffmpeg,ffprobe,path):
    probe=json.loads(call(ffprobe,"-v","error","-count_frames","-show_streams","-of","json",path))
    streams=probe["streams"]
    need([s["codec_name"] for s in streams]==["h264","aac"],"Stream layout")
    raw=call(ffmpeg,"-nostdin","-v","error","-xerror","-threads","2","-i",path,"-filter_threads","1",
             "-map","0:v:0","-vf","scale=1:1,format=rgb24","-f","rawvideo","-")
    pcm=array.array("h")
    pcm.frombytes(call(ffmpeg,"-nostdin","-v","error","-xerror","-i",path,"-map","0:a:0",
                       "-ac","1","-ar","48000","-f","s16le","-"))
    if sys.byteorder!="little":
        pcm.byteswap()
    freq=[]
    for start in (12000,60000):
        s=pcm[start:start+24000]
        need(len(s)==24000 and max(s)>300,"Missing tone")
        freq.append(sum(a<=0<b for a,b in zip(s,s[1:]))*2)
    pixels=[raw[i:i+3] for i in range(0,len(raw),3)]
    red=sum(p[0]>175 and p[2]<50 for p in pixels[:24])
    blue=sum(p[2]>175 and p[0]<50 for p in pixels[24:])
    return dict(frames=len(pixels),red_first=red,blue_last=blue,audio_hz=freq,
                correct=(len(pixels)==int(streams[0]["nb_read_frames"])==48 and red==blue==24
                         and all(abs(x-y)<6 for x,y in zip(freq,(440,880)))))


def exercise(root,tree):
    ffmpeg,ffprobe=(Path(shutil.which(n)).resolve(strict=True) for n in ("ffmpeg","ffprobe"))
    args=[ffmpeg,"-nostdin","-v","error","-xerror","-n","-filter_threads","1","-filter_complex_threads","1"]
    encode=["-c:v","libx264","-threads","2","-pix_fmt","yuv420p","-c:a","aac","-ar","48000"]
    src=[]
    for col,hz in (("red",440),("blue",880)):
        f=root/(col+".mp4")
        call(*args,"-f","lavfi","-i",f"color=c={col}:s=320x180:r=24:d=2",
             "-f","lavfi","-i",f"sine=f={hz}:r=48000:d=2",*encode,f)
        src.append(f)
    before=list(map(digest,src))
    edl=dict(schema="hexgenie.nle.edl.v1",output_size=[320,180],output_fps=24,
             clips=[dict(id=p.stem,src_path=str(p),in_sec=.25,out_sec=1.25) for p in src])
    report=dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                platform=sys.platform,inputs=before,scope="synthetic F15 adapter only",
                ffmpeg=call(ffmpeg,"-version").splitlines()[0].decode()[:110])
    # Restrict application discovery to this test's process and profile.
    os.environ.update(HOME=str(root),USERPROFILE=str(root),XDG_CACHE_HOME=str(root/"cache"),
                      OTEL_SDK_DISABLED="true",OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1")
    sys.path.insert(0,str(tree))
    try:
        from scaffold.adapters_factory import f15_video_nle as app
        need(Path(app.__file__).resolve().is_relative_to(tree),"Unexpected adapter source")
        report["adapter_sha256"]=digest(Path(app.__file__))
        out=root/"nle.mp4"
        try:
            job=app.render_edl(edl,out,root)
            report["nle"]=dict(ok=job["ok"],rc=job["ffmpeg_returncode"],**inspect(ffmpeg,ffprobe,out))
        except Exception as exc:
            report["nle"]=dict(ok=False,error=type(exc).__name__,detail=str(exc).replace(str(root),"<temp>")[:160])
        # Only this script loses PATH. The independent cut uses pre-verified absolute executable paths.
        original=os.environ["PATH"]
        bad=root/"unavailable.mp4"
        try:
            os.environ["PATH"]=str(root/"empty-bin")
            try:
                app.render_edl(edl,bad,root)
                report["missing_binary"]="unexpected_success"
            except Exception as exc:
                report["missing_binary"]=type(exc).__name__
            report["no_partial_output"]=not bad.exists()
        finally:
            os.environ["PATH"]=original
    except Exception as exc:
        report["adapter_error"]=type(exc).__name__
    fallback=root/"fallback.mp4"
    graph="".join(f"[{i}:v]trim=start=0.25:end=1.25,setpts=PTS-STARTPTS[v{i}];"
                  f"[{i}:a]atrim=start=0.25:end=1.25,asetpts=PTS-STARTPTS[a{i}];" for i in range(2))
    graph+="[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]"
    call(*args,"-i",src[0],"-i",src[1],"-filter_complex",graph,"-map","[v]","-map","[a]",*encode,fallback)
    report["fallback"]=inspect(ffmpeg,ffprobe,fallback)
    report["inputs_unchanged"]=before==list(map(digest,src))
    report["exercise_pass"]=(report.get("nle",{}).get("correct") is True and
         report.get("missing_binary")=="FileNotFoundError" and report.get("no_partial_output") is True
         and report["fallback"]["correct"] and report["inputs_unchanged"])
    return report


if __name__=="__main__":
    need(sys.flags.isolated and sys.dont_write_bytecode,"Use a dedicated interpreter with -IB")
    if os.name=="nt":
        root=HERE.parents[1]
        temp=Path.cwd()
    else:
        need(sys.platform=="linux" and os.getuid()!=0 and
             Path("/sys/class/dmi/id/product_name").read_text().strip()=="HX-Creator-Proof"
             and set(os.listdir("/sys/class/net"))=={"lo"},"Offline non-root proof guest only")
        root=Path("/usr/lib/hexgenie")
        temp=Path("/tmp")
    with tempfile.TemporaryDirectory(prefix="hx-edit-",dir=temp) as subdir:
        result=exercise(Path(subdir),root)
    print(json.dumps(result))
    raise SystemExit(0 if result["exercise_pass"] else 1)
