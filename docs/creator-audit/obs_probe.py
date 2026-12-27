"""Two synthetic local sources through the installed Windows OBS 32.2.2 engine.
No frontend, profile, websocket, capture-device, browser, microphone or network output.
"""
import argparse
import array
import ctypes as c
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

OBS = Path("C:/Program Files/obs-studio")
BIN = OBS/"bin/64bit"
PLUG = OBS/"obs-plugins/64bit"
# Exact local 32.2.2 files checked against the independent portable-copy manifest.
PINS = {BIN/"obs.dll":"9b9a76f64a1d27262209f1cfbeaf6d57a175cc4e823c71882bb7d5b5ab99bdcf",
    BIN/"libobs-d3d11.dll":"a2a065786f146eee219031bc9a28845cff78abf570296e88dd5ad051abb8188f",
    BIN/"obs-ffmpeg-mux.exe":"1f282cd939a209821879e136f2fd36ae556452f637d9fa06cad71c9550c6f8d8",
    BIN/"obs-nvenc-test.exe":"8aeb65065da88d9c3919189871ee5508d8252aebe01cec8bcd82518d292fd3d4",
    PLUG/"obs-nvenc.dll":"6187771511c43960016f79c760249c08e43a9835caa0f58c9e41b98cc92032cc",
    PLUG/"obs-ffmpeg.dll":"a47be5e81294bf594905696dd3d1372f7e79f2bb9daba9900dd166fdf62bfa12"}
P, S, U, I, B, Z = c.c_void_p, c.c_char_p, c.c_uint32, c.c_int, c.c_bool, c.c_size_t


class Video(c.Structure):
    _fields_ = [("graphics_module",S)] + [(k,U) for k in
        ("fps_num","fps_den","base_width","base_height","output_width","output_height","output_format","adapter")
        ] + [("gpu_conversion",B),("colorspace",I),("range",I),("scale_type",I)]


def log(event, **data):
    print("HX_OBS "+json.dumps({"event":event,"utc":datetime.now(timezone.utc).isoformat(),**data}),flush=True)


def need(ok, why):
    if not ok:
        raise RuntimeError(why)
    return ok


def encoded(path):
    return Path(path).as_posix().encode()


def pattern(file, hue, hz):
    # The eight boxes encode frame numbers 0..179 so that a constant frame rate
    # stream padded with repeated frames cannot pass as smooth capture.
    boxes="".join(f",drawbox=x={32+n*32}:y=32:w=32:h=32:c=white:t=fill:enable='bitand(n,{1<<n})'"
                  for n in range(8))
    subprocess.run(["ffmpeg","-v","error","-nostdin","-n","-f","lavfi","-i",
        f"color=c={hue}:size=640x720:rate=30:duration=6,drawbox=x=20:y=20:w=600:h=680:c=white:t=3"+boxes,
        "-f","lavfi","-i",f"sine=frequency={hz}:sample_rate=48000:duration=6",
        "-c:v","libx264","-threads","2","-preset","ultrafast","-c:a","pcm_s16le",str(file)],
        check=True,timeout=90)


def obs_api():
    lib = c.CDLL(str(BIN/"obs.dll"))
    def bind(name, res, *args):
        f = getattr(lib,"obs_"+name)
        f.restype, f.argtypes = res, args
        return f
    class Api:
        pass
    api = Api()
    signatures = {
        "startup":(B,S,S,P), "shutdown":(None,), "get_version_string":(S,),
        "reset_audio":(B,P), "reset_video":(I,P), "open_module":(I,c.POINTER(P),S,S),
        "init_module":(B,P), "post_load_modules":(None,), "enum_encoder_types":(B,Z,c.POINTER(S)),
        "get_video":(P,), "get_audio":(P,), "data_create":(P,), "data_release":(None,P),
        "data_set_string":(None,P,S,S), "data_set_bool":(None,P,S,B), "data_set_int":(None,P,S,c.c_longlong),
        "scene_create":(P,S), "scene_get_source":(P,P), "scene_add":(P,P,P), "sceneitem_set_pos":(None,P,P),
        "scene_release":(None,P), "source_create":(P,S,S,P,P), "source_release":(None,P),
        "source_set_audio_mixers":(None,P,U), "set_output_source":(None,U,P),
        "video_encoder_create":(P,S,S,P,P), "audio_encoder_create":(P,S,S,P,Z,P),
        "encoder_set_video":(None,P,P), "encoder_set_audio":(None,P,P), "encoder_release":(None,P),
        "output_create":(P,S,S,P,P), "output_release":(None,P),
        "output_set_video_encoder":(None,P,P), "output_set_audio_encoder":(None,P,P,Z),
        "output_start":(B,P), "output_active":(B,P), "output_stop":(None,P),
        "output_get_last_error":(S,P), "encoder_get_last_error":(S,P),
        "output_get_total_frames":(I,P), "output_get_frames_dropped":(I,P),
        "get_total_frames":(U,), "get_lagged_frames":(U,),
        "sceneitem_remove":(None,P), "source_remove":(None,P), "wait_for_destroy_queue":(B,)}
    for name, sig in signatures.items():
        setattr(api,name,bind(name,*sig))
    for name in ("skipped_frames","total_frames"):
        fn=getattr(lib,"video_output_get_"+name)
        fn.restype,fn.argtypes=U,[P]
        setattr(api,name,fn)
    return api


def run_engine(root, seconds):
    api = obs_api()
    def create(fn, *args, options, tail=(None,)):
        opts = need(api.data_create(),"settings")
        try:
            for k,v in options.items():
                setter = {int:api.data_set_int,bool:api.data_set_bool,bytes:api.data_set_string}[type(v)]
                setter(opts,k.encode(),v)
            return need(fn(*args,opts,*tail), f"create {args[0]}")
        finally:
            api.data_release(opts)
    def layout(items,flip):
        for i,item in enumerate(items):
            api.sceneitem_set_pos(item,(c.c_float*2)(640*(i^flip),0))
    conf=root/"conf"
    conf.mkdir()
    need(api.startup(b"en-US",encoded(conf),None),"OBS startup")
    sources, items, encoders = [],[],[]
    scene, out = None,None
    try:
        log("startup",version=api.get_version_string().decode())
        need(api.reset_audio((U*2)(48000,2)),"48 kHz stereo")
        info = Video(b"libobs-d3d11",30,1,1280,720,1280,720,2,0,True,2,1,2)
        rv = api.reset_video(c.byref(info))
        need(rv==0,f"D3D11 {rv}")
        for name in ("obs-ffmpeg","obs-nvenc"):
            module=P()
            code=api.open_module(c.byref(module),encoded(PLUG/(name+".dll")),encoded(OBS/"data/obs-plugins"/name))
            need(code==0 and api.init_module(module), f"{name} {code}")
        api.post_load_modules()
        types=[]
        tmp=S()
        while api.enum_encoder_types(len(types),c.byref(tmp)):
            types.append(tmp.value)
        log("encoders",available=[s.decode() for s in types])
        h264 = next((x for x in (b"obs_nvenc_h264_tex", b"obs_nvenc_h264_soft",
                   b"jim_nvenc", b"ffmpeg_nvenc") if x in types),None)
        need(h264 and b"ffmpeg_aac" in types,"NVENC H.264 and AAC registration")
        scene=need(api.scene_create(b"synthetic"),"scene")
        for n in range(2):
            src=create(api.source_create,b"ffmpeg_source",f"test-{n}".encode(),
                       options=dict(is_local_file=True,local_file=encoded(root/f"{n}.mkv"),
                                    looping=True,restart_on_activate=True,hw_decode=False))
            sources.append(src)
            api.source_set_audio_mixers(src,1<<n)
            items.append(need(api.scene_add(scene,src),"scene add"))
        layout(items,0)
        api.set_output_source(0,api.scene_get_source(scene))
        out=create(api.output_create,b"ffmpeg_muxer",b"file-only",options=dict(path=encoded(root/"capture.mkv")))
        v=create(api.video_encoder_create,h264,b"NVENC",options=dict(bitrate=4000,rate_control=b"CBR",keyint_sec=1))
        encoders.append(v)
        api.encoder_set_video(v,api.get_video())
        api.output_set_video_encoder(out,v)
        for n in range(2):
            a=create(api.audio_encoder_create,b"ffmpeg_aac",f"tone-{n}".encode(),
                     options=dict(bitrate=160),tail=(n,None))
            encoders.append(a)
            api.encoder_set_audio(a,api.get_audio())
            api.output_set_audio_encoder(out,a,n)
        time.sleep(4)
        if not api.output_start(out):
            raise RuntimeError(f"Start: {api.output_get_last_error(out)!r} {api.encoder_get_last_error(v)!r}")
        log("start",encoder=h264.decode(),width=1280,height=720,rate=30,seconds=seconds)
        initial=api.get_total_frames(),api.get_lagged_frames()
        t=time.monotonic()
        for sec in range(seconds):
            time.sleep(max(0,t+sec+1-time.monotonic()))
            need(api.output_active(out),"Output stopped early")
            if sec+1==seconds//2:
                layout(items,1)
                log("swap")
            if sec%5==4:
                log("recording",frames=api.output_get_total_frames(out),skipped=api.skipped_frames(api.get_video()),
                    encoded_ticks=api.total_frames(api.get_video()),lagged=api.get_lagged_frames()-initial[1])
        log("stop",frames=api.output_get_total_frames(out),reported_drops=api.output_get_frames_dropped(out),
            video_ticks=api.get_total_frames()-initial[0],lagged=api.get_lagged_frames()-initial[1],
            skipped=api.skipped_frames(api.get_video()),encoded_ticks=api.total_frames(api.get_video()))
    finally:
        if out:
            if api.output_active(out):
                begin=time.monotonic()
                api.output_stop(out)
                until=time.monotonic()+120
                while api.output_active(out) and time.monotonic()<until:
                    time.sleep(.1)
                log("output_stopped",elapsed=round(time.monotonic()-begin,3),active=api.output_active(out))
            api.output_release(out)
        for enc in encoders:
            api.encoder_release(enc)
        api.set_output_source(0,None)
        for item in items:
            api.sceneitem_remove(item)
        if scene:
            api.scene_release(scene)
        for src in sources:
            api.source_remove(src)
            api.source_release(src)
        api.wait_for_destroy_queue()
        api.shutdown()
        log("engine_closed")


def inspect(file, seconds):
    def ff(*args):
        seek=()
        if args[0]=="-ss":
            seek,args=args[:2],args[2:]
        return subprocess.check_output(["ffmpeg","-v","error","-nostdin","-xerror",*seek,"-i",str(file),
                                        *args,"-"],timeout=180)
    p=json.loads(subprocess.check_output(["ffprobe","-v","error","-count_frames","-show_entries",
        "stream=codec_name,avg_frame_rate,nb_read_frames,sample_rate:format=duration","-of","json",str(file)],
        timeout=180))
    log("probe",info=p)
    need([s["codec_name"] for s in p["streams"]]==["h264","aac","aac"],"Stream layout")
    need(abs(float(p["format"]["duration"])-seconds)<1,"Duration")
    need(abs(int(p["streams"][0]["nb_read_frames"])-seconds*30)<12,"Lost frames")
    ff("-map","0:v","-map","0:a","-f","null")
    boxes=ff("-map","0:v:0","-vf","crop=1280:32:0:32,scale=40:1:flags=area,format=gray",
             "-fps_mode","passthrough","-f","rawvideo")
    frames=len(boxes)//40
    need(frames==int(p["streams"][0]["nb_read_frames"]),"Frame number readback")
    for side in (0,20):
        ids=[sum((boxes[f*40+side+1+i]>180)<<i for i in range(8)) for f in range(frames)]
        gaps=[(b-a)%180 for a,b in zip(ids,ids[1:])]
        log("frame_ids",side="right" if side else "left",samples=len(ids),invalid=sum(x>=180 for x in ids),
            repeated=gaps.count(0),jumps=sum(x>1 for x in gaps),max_freeze=max(len(g) for g in
                "".join("x" if x==0 else " " for x in gaps).split(" ")),
            repeated_after_15s=gaps[450:].count(0))
        need(len(set(ids))>=30,"No motion in the source")
    for point, flip in [(seconds/4,0),(3*seconds/4,1)]:
        pixels=ff("-ss",str(point),"-map","0:v:0","-frames:v","1","-vf","format=rgb24,scale=16:8:flags=area,format=rgb24",
                  "-f","rawvideo")
        need(len(pixels)==384,"Frame not found")
        left,right=[pixels[3*x:3*x+3] for x in (16*4+4,16*4+12)]
        red,blue = [left,right][::1-2*flip]
        log("layout",at=point,left=list(left),right=list(right))
        need(red[0]-red[2]>120 and blue[2]-blue[0]>120,"Wrong view before/after change")
        for n, hz in enumerate([440,880]):
            data=ff("-ss",str(point),"-map",f"0:a:{n}","-t","0.5","-ac","1","-ar","8000","-f","s16le")
            pcm=array.array("h",data)
            def energy(f):
                q=2*math.pi*f/8000
                return round(math.hypot(sum(y*math.sin(i*q) for i,y in enumerate(pcm)),
                                 sum(y*math.cos(i*q) for i,y in enumerate(pcm)))/max(1,len(pcm)))
            signal,other = energy(hz),energy(1320-hz)
            log("tone",at=point,track=n+1,hz=hz,strength=signal,leak=other)
            need(len(pcm)>=3900 and signal>100 and signal>other*10,"Wrong or mixed audio track")
    log("content_pass",bytes=file.stat().st_size)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seconds",type=int,default=16)
    p.add_argument("--child",action="store_true",help=argparse.SUPPRESS)
    args=p.parse_args()
    need(os.name=="nt" and c.sizeof(P)==8 and 10<=args.seconds<=3600,"Windows x64, 10..3600 seconds")
    for file,digest in PINS.items():
        need(file.resolve()==file and hashlib.sha256(file.read_bytes()).hexdigest()==digest,"Recheck OBS version")
    # libobs resolves its two workers next to the host executable with GetModuleFileNameW.
    # Supply a private launcher directory. Do not put any files in Python or OBS installations.
    if not args.child:
        with tempfile.TemporaryDirectory(dir=Path.cwd(),prefix="hx-obs-local-") as tmp:
            start = Path(tmp)
            home = Path(sys.base_prefix)
            py = start/"python.exe"
            shutil.copyfile(sys.executable,py)
            dll = f"python{sys.version_info.major}{sys.version_info.minor}.dll"
            for p in (home/dll,BIN/"obs-nvenc-test.exe",BIN/"obs-ffmpeg-mux.exe"):
                shutil.copyfile(p,start/p.name)
                need((start/p.name).read_bytes()==p.read_bytes(),"Worker copy")
            (start/Path(dll).with_suffix("._pth")).write_text(f"{home}/Lib\n{home}/DLLs\n",encoding="utf8")
            env=dict(os.environ,PATH=os.pathsep.join([str(BIN),str(home),os.environ["PATH"]]))
            child=subprocess.run([str(py),"-IB","-u","-X","faulthandler",str(Path(__file__).resolve()),
                                  "--seconds",str(args.seconds),"--child"],env=env,timeout=args.seconds+420)
            raise SystemExit(child.returncode)
    for tool in ("ffmpeg","ffprobe","nvidia-smi"):
        need(shutil.which(tool),f"Missing {tool}")
    metrics=subprocess.check_output(["nvidia-smi","--query-gpu=utilization.gpu,memory.free,utilization.encoder,temperature.gpu",
                                    "--format=csv,noheader,nounits"],text=True,timeout=15)
    util,free,encode,temp=map(int,metrics.strip().split(","))
    need(util<30 and free>4500 and encode==0 and temp<75,"GPU busy")
    with tempfile.TemporaryDirectory(dir=Path.cwd(),prefix="hx-studio-") as path:
        root=Path(path)
        for key in ("TEMP","TMP","APPDATA","LOCALAPPDATA","CUDA_CACHE_PATH"):
            loc=root/key
            loc.mkdir()
            os.environ[key]=str(loc)
        for i,(color,hz) in enumerate([("red",440),("blue",880)]):
            pattern(root/f"{i}.mkv",color,hz)
        with os.add_dll_directory(str(BIN)), os.add_dll_directory(str(PLUG)):
            previous=Path.cwd()
            try:
                os.chdir(BIN)
                run_engine(root,args.seconds)
            finally:
                os.chdir(previous)
        inspect(root/"capture.mkv",args.seconds)


if __name__=="__main__":
    main()
