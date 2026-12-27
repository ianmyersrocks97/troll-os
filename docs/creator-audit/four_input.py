"""Rehearse the studio layout with synthetic FFmpeg sources. CPU only, no devices, network or user files."""
import argparse
import array
import datetime
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from media_probe import ff, run, video_hash
from wsl_media import need

# A/B model the two Brio positions. C is C922, D is HDMI. E is wireless audio.
FREQ = (430, 790, 1190, 1690, 2230)
BUS = ("DE", "A", "B", "C", "D", "E")
COLORS = {"A": (255,0,0), "B": (0,255,0), "C": (0,0,255), "D": (255,255,0), "-": (255,255,255)}
RESCUE = "cd89a48f6a0759cdb7f4afcf0375175d97cf921e1487b67304c47c5c9fb4fd1b"
FF = "05f4251bce9293c2ab492cb17ca7724a0ffd0d06c881ba2ee83b82a89c2fc740"
PROBE = "51e0780cd881f83749b029ed716cbb841c2eac6289f418050f2f2961b158896b"


def sha(file):
    with file.open("rb") as fp:
        return hashlib.file_digest(fp,"sha256").hexdigest()


def record(path):
    sources,filters=[],[]
    for i,c in enumerate(("red","lime","blue","yellow")):
        sources+=["-f","lavfi","-i","testsrc2=size=640x360:rate=30:duration=6"]
        plate=",drawbox=w=iw:h=ih:c=white:t=fill:enable='between(n,60,89)'" if i==1 else ""
        filters.append(f"[{i}:v]hue=h={i*70},drawbox=x=260:y=120:w=120:h=120:c={c}:t=fill{plate}[v{i}]")
    for hz in FREQ:
        sources+=["-f","lavfi","-i",f"sine=frequency={hz}:sample_rate=48000:duration=6"]
    # The white plate is a scheduled one-second substitution, not a USB fault.
    filters += [
        "[v0]split[a][aa]", "[v1]split[b][bb]",
        "[a][b]hstack,trim=end_frame=90,setpts=PTS-STARTPTS[left]",
        "[bb][aa]hstack,trim=start_frame=90,setpts=PTS-STARTPTS[right]",
        "[left][right]concat=n=2:v=1:a=0[top]", "[v2][v3]hstack[bottom]", "[top][bottom]vstack[mosaic]",
        "[7:a]asplit[hdmi][game]", "[8:a]asplit[wireless][mic]", "[game][mic]amix=inputs=2[program]"]
    maps=[]
    for stream in ("[mosaic]","[program]","4:a","5:a","6:a","[hdmi]","[wireless]"):
        maps+=["-map",stream]
    ff("-xerror","-filter_complex_threads",2,*sources,"-filter_complex",";".join(filters),*maps,
       "-c:v","libx264","-preset","veryfast","-threads:v",2,"-crf",18,"-pix_fmt","yuv420p","-r",30,
       "-c:a","aac","-threads:a",1,"-ar",48000,"-b:a","128k","-ac:a:0",2,path)


def raw(path,*args):
    p=subprocess.run(["ffmpeg","-v","error","-nostdin","-xerror","-filter_threads","2",
                      "-threads","2","-hwaccel","none","-i",str(path),*args,"-threads","1","-"],
                     stdin=subprocess.DEVNULL,capture_output=True,timeout=90)
    need(not p.returncode and not p.stderr,"CPU decode failed")
    return p.stdout


def identify(rgb):
    labels=[k for k,col in COLORS.items() if max(abs(a-b) for a,b in zip(rgb,col))<=32]
    need(len(rgb)==3 and len(labels)==1,"Missing or ambiguous color marker")
    return labels[0]


def score_layout(states,review):
    expected=[("ABCD",30 if review else 60),("A-CD",30),("BACD",60 if review else 90)]
    actual=[(k,len(list(g))) for k,g in itertools.groupby(states)]
    need(actual==expected,"Unexpected layout or timing "+str(actual[:6]))
    return actual


def score_picture(buf,review):
    size=160*90*3
    need(len(buf)==size*(120 if review else 180),"Incomplete frame sequence")
    states=[]
    unique=[set() for _ in range(4)]
    for start in range(0,len(buf),size):
        frame=buf[start:start+size]
        state=""
        for j,(x,y) in enumerate(((40,22),(120,22),(40,67),(120,67))):
            pos=3*(y*160+x)
            tag=identify(frame[pos:pos+3])
            state+=tag
            if tag!="-":
                # Independent tile samples away from the static center marker.
                stripe=pos-13*160*3-75
                unique[ord(tag)-65].add(frame[stripe:stripe+150])
        states.append(state)
    schedule=score_layout(states,review)
    variations=[len(x) for x in unique]
    need(min(variations)>=60,"Too few changing tile samples")
    return {"frames":len(states),"layouts":schedule,"unique_strips":variations}


def detect(section):
    # Goertzel analysis of five known, stationary test frequencies per 100 ms slice.
    levels=[]
    for hz in FREQ:
        a=2*math.cos(2*math.pi*hz/48000)
        s=t=0.
        for val in section:
            s,t=val+a*s-t,s
        levels.append(math.sqrt(max(0,s*s+t*t-a*s*t))/len(section))
    need(max(levels)>250,"Silent or missing control signal")
    return "".join(chr(65+i) for i,v in enumerate(levels) if v>max(levels)*0.1)


def check_bus(buf,seconds,expected):
    a=array.array("h")
    a.frombytes(buf)
    if sys.byteorder!="little":
        a.byteswap()
    need(0<=len(a)-48000*seconds<=4096,"Audio is short or has over 4096 padding samples")
    for i in range(seconds*10):
        heard=detect(a[4800*i:4800*(i+1)])
        need(heard==expected,f"Unexpected route at window {i}, expected {expected}, heard {heard}")
    return {"bus":expected,"decoded_samples":len(a),"windows":seconds*10}


def inspect(path,mode):
    review=mode=="Review"
    tracks=BUS[:1] if review else BUS
    items=json.loads(run("ffprobe","-v","error","-show_streams","-of","json",path))["streams"]
    expected=["h264"]+["pcm_s24le" if mode=="PCM" else "aac"]*len(tracks)
    need([x["codec_name"] for x in items]==expected,"Stream layout changed")
    v=items[0]
    need((v["width"],v["height"],v["pix_fmt"])==(1280,720,"yuv420p") and v["avg_frame_rate"]=="30/1",
         "Frame format changed")
    need([s["channels"] for s in items[1:]]==[2]+[1]*(len(tracks)-1)
         and all(s["sample_rate"]=="48000" for s in items[1:]),"Audio format changed")
    image=score_picture(raw(path,"-map","0:v:0","-vf","scale=160:90:flags=area",
                            "-fps_mode","passthrough","-pix_fmt","rgb24","-f","rawvideo"),review)
    channels=[]
    for j,want in enumerate(tracks):
        for c in range(items[1+j]["channels"]):
            data=raw(path,"-map",f"0:a:{j}","-af",f"pan=mono|c0=c{c}","-f","s16le")
            channels.append(check_bus(data,4 if review else 6,want))
    return dict(image,channels=channels,video_packets=video_hash(path),sha256=sha(path),audio_streams=len(tracks),
                bytes=path.stat().st_size)


def convert_windows(source,mode):
    kit=HERE/"Rescue-Media.ps1"
    need(sha(kit)==RESCUE,"Recheck rescue script")
    args=["-ProgramTrack","0","-StartSeconds","1","-LengthSeconds","4"] if mode=="Review" else []
    sysdir=Path(os.environ["SystemRoot"])/"System32"
    ps=sysdir/"WindowsPowerShell"/"v1.0"/"powershell.exe"
    need(sysdir==Path("C:/Windows/System32") and ps.is_file(),"Unexpected PowerShell path")
    p=subprocess.run([str(ps),"-NoProfile","-NonInteractive","-File",str(kit),"-SourceCopy",str(source),
                      "-OutputFolder",str(source.parent),"-Mode",mode,*args],stdin=subprocess.DEVNULL,
                     env={**os.environ,"PATH":str(sysdir)},capture_output=True,timeout=180)
    need(p.returncode==0 and not p.stderr,"Standalone rescue did not pass for "+mode)
    dest,=source.parent.glob(f"rescue-{mode}-*")
    need(dest.resolve().parent==source.parent and dest.is_file(),"Unexpected rescue output")
    return dest


def convert_cpu(source,mode):
    if mode=="Review":
        dest=source.with_suffix(".mp4")
        # This fixture starts video at PTS 0. Count pictures and use the source clock for the program mix.
        # A 1 s input seek plus a 4 s output limit gave only 119 decoded frames on Debian 7.1.5.
        ff("-xerror","-threads","2","-copyts","-i",source,"-map","0:v:0","-map","0:a:0",
           "-vf","trim=start_frame=30:end_frame=150,settb=1/30,setpts=N",
           "-af","atrim=start=1:end=5,asetpts=N/SR/TB","-r","30","-fps_mode","cfr",
           "-c:v","libx264","-threads","2","-preset","veryfast","-crf","18","-pix_fmt","yuv420p",
           "-c:a","aac","-ar","48000","-b:a","192k","-movflags","+faststart",dest)
    else:
        dest=source.with_suffix(".mov")
        ff("-xerror","-threads","2","-i",source,"-map","0:v:0","-map","0:a",
           "-c:v","copy","-c:a","pcm_s24le","-ar",48000,dest)
    return dest


def exercise(folder,windows):
    start=datetime.datetime.now(datetime.timezone.utc)
    source=folder/"synthetic.mkv"
    record(source)
    before=sha(source)
    data={"recording":inspect(source,"recording")}
    convert=convert_windows if windows else convert_cpu
    for mode in ("Review","PCM"):
        data[mode]=inspect(convert(source,mode),mode)
        need(sha(source)==before,"Source changed")
    need(data["recording"]["video_packets"]==data["PCM"]["video_packets"],"PCM video changed")
    return {"start_utc":start.isoformat(),"script_sha256":sha(Path(__file__)),"ffmpeg":run("ffmpeg","-version").splitlines()[0],
            "windows_rescue_sha256":RESCUE if windows else None,"outputs":data,"source_intact":True,
            "scope":"Six seconds of generated sources and a programmed substitution. No OBS, hardware, live input, GPU or broadcast."}


def main(exercise_fn=exercise, description=__doc__):
    parser=argparse.ArgumentParser(description=description)
    parser.add_argument("bench",choices=["windows","debian-wsl"])
    args=parser.parse_args()
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,"Use python -IB")
    windows=args.bench=="windows"
    if windows:
        need(sys.platform=="win32" and Path.cwd().drive.upper()=="D:" and
             shutil.disk_usage("D:/").free>8*1024**3,"Use a fresh private D: directory with 8 GiB free")
        bindir=Path(os.environ["LOCALAPPDATA"])/"Microsoft/WinGet/Packages"/(
            "Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe/ffmpeg-9.0-full_build/bin")
        os.environ["PATH"]=str(bindir)+";"+str(Path(os.environ["SystemRoot"])/"System32")
        for tool,expected in (("ffmpeg.exe",FF),("ffprobe.exe",PROBE)):
            app=bindir/tool
            need(app.is_file() and app.resolve()==app and sha(app)==expected
                 and Path(shutil.which(tool)).resolve()==app,"Recheck "+tool)
        parent=Path.cwd()
    else:
        import re
        from wsl_media import IMAGES,prepare
        need(sys.platform=="linux" and os.getuid()!=0 and "microsoft" in os.uname().release.lower()
             and Path.home()==Path("/home/hexgenie") and os.environ.get("WSL_DISTRO_NAME")=="hexgenie",
             "Use only the unprivileged hexgenie lab")
        parent=Path("/dev/shm")
        os.nice(12)
        mem=int(re.search(r"MemAvailable:\s*(\d+)",Path("/proc/meminfo").read_text())[1])
        need(mem>8000000 and shutil.disk_usage(parent).free>3000000000,"Insufficient lab RAM")
        sys.path[:0]=map(str,(IMAGES/"debian13_desktop",IMAGES/"tests/builder8"))
    with tempfile.TemporaryDirectory(prefix="hx-mix-",dir=parent) as td:
        root=Path(td)
        need(root.resolve().parent==parent and not root.is_symlink(),"Unexpected scratch location")
        if not windows:
            os.environ.clear()
            tempfile.tempdir=td
            os.environ.update(HOME=td,LANG="C",TMPDIR=td,PATH="/usr/bin:/bin:/usr/lib/wsl/lib",XDG_CACHE_HOME=td+"/cache")
            prepare(root)
            os.environ["PATH"]=td+":"+os.environ["PATH"]
        result=exercise_fn(root,windows)
    need(not root.exists(),"Lab files left behind")
    print(json.dumps(dict(bench=args.bench,removed=True,**result)))


if __name__=="__main__":
    main()
