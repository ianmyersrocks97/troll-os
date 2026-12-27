"""Session readiness in a disposable NIC-less KVM guest. Synthetic content only, no physical devices."""
from pathlib import Path
import array
import hashlib
import json
import math
import os
import runpy
import subprocess
import sys
import tempfile
import time
import traceback
from types import SimpleNamespace
import wave

# Run clients without privileges or access to the test unit's credentials. Only
# measurements return to the launcher. No screenshot leaves guest memory.
GTK = r'''
import gi,json,re,subprocess,sys,threading
gi.require_version("Gtk","3.0")
from gi.repository import Gtk,Gdk,GLib
ok=Gtk.init_check([])[0]
report={"initialized":ok}
if ok:
    display=Gdk.Display.get_default()
    report["backend"]=display.__gtype__.name
if not ok or sys.argv[1]!="wayland":
    print(json.dumps(report))
    raise SystemExit
w=Gtk.Window()
w.set_title("QA pattern")
gi.require_version("GdkPixbuf","2.0")
from gi.repository import GdkPixbuf
box=Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,homogeneous=True)
sides=[]
colors=[]
for rgba in (0xee1008ff,0x0714eeff):
    pixbuf=GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB,False,8,256,256)
    pixbuf.fill(rgba)
    panel=Gtk.Image.new_from_pixbuf(pixbuf)
    box.pack_start(panel,True,True,0)
    sides.append(panel)
    colors.append(pixbuf)
body=Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
body.pack_start(box,True,True,0)
entry=Gtk.Entry()
entry.set_no_show_all(True)
body.pack_start(entry,False,True,0)
w.add(body)
w.fullscreen()
w.show_all()
report["frames"]=[]
calibration={}
def check_entry():
    # Only a local widget and a fixed proof sentence. No shortcuts, Enter or submission.
    import hashlib,os,runpy
    from pathlib import Path
    state={"attempted":False}
    report["entry"]=state
    source=Path("/usr/libexec/hexgenie/test/h1a_kiosk_gates.py")
    if (os.geteuid()==0 or os.environ.get("XDG_RUNTIME_DIR")!="/run/hexgenie/xdg"
            or not Path("/etc/systemd/system/hexgenie-focus6-proof.service").is_file()
            or source.resolve()!=source or hashlib.sha256(source.read_bytes()).hexdigest()!=
            "20ffc3c33120a8d2a78e917b0f17c32114643980b604dfc02a4f368cc97debb3"):
        state["error"]="Unknown test environment"
        Gtk.main_quit()
        return
    gate=runpy.run_path(str(source))
    text=gate["NOTE"]
    if (text!="summarize this note: blue petals stay. gold petals change."
            or not re.fullmatch(r"[a-z .:]+",text) or report.get("backend")!="GdkWaylandDisplay"):
        state["error"]="Unexpected calibration"
        Gtk.main_quit()
        return
    window_pid=os.getpid()
    def foreground(details=None):
        p=subprocess.run(["swaymsg","-s","/run/hexgenie/sway-ipc.sock","-r","-t","get_tree"],
                         stdin=subprocess.DEVNULL,capture_output=True,timeout=4)
        if p.returncode:
            return False
        def views(node):
            if node.get("pid"):
                yield node
            for kind in ("nodes","floating_nodes"):
                for child in node.get(kind,[]):
                    yield from views(child)
        seen=list(views(json.loads(p.stdout)))
        ours=[v for v in seen if v.get("pid")==window_pid]
        if len(ours)!=1:
            return False
        leaf=ours[0]
        if details is not None:
            # No titles, IDs, command lines or tree dumps in diagnostic output.
            r=leaf.get("rect",{})
            details.update(visible=leaf.get("visible"),mode=leaf.get("fullscreen_mode"),
                           rect=[r.get(k) for k in ("x","y","width","height")],
                           clients=len(seen),other_visible=sum(v.get("visible") is True
                             for v in seen if v is not leaf))
        return leaf.get("focused") is True
    def focused():
        return w.is_active() and w.get_mapped() and entry.has_focus() and w.get_focus()==entry
    vk=gate["WaylandKeys"]()
    calibration.update(keyboard=vk,owner=foreground,focused=focused)
    entry.show()
    entry.grab_focus()
    state.update(expected=len(text),sent=0)
    def finish():
        actual=entry.get_text()
        state.update(received=len(actual),exact=actual==text,still_focused=focused())
        if actual!=text:
            state["first_difference"]=next((i for i,(a,b) in enumerate(zip(actual,text)) if a!=b),
                                           min(len(actual),len(text)))
        # Keep the same field and virtual seat alive through both samples.
        # Removing the sole keyboard can change the compositor's active client.
        GLib.timeout_add(650,check)
        return False
    def send():
        try:
            index=state["sent"]
            if not focused() or (index==0 and (entry.get_text() or not foreground())):
                state["error"]="Test field not focused"
                return finish()
            state["attempted"]=True
            char=text[index]
            vk.press([{" ":"space",".":"period",":":"colon"}.get(char,char)])
            state["sent"]+=1
            if state["sent"]==len(text):
                GLib.timeout_add(750,finish)
                return False
            return True
        except Exception as exc:
            state["error"]=type(exc).__name__
            return finish()
    def ready():
        GLib.timeout_add(15,send)
        return False
    GLib.timeout_add(1700,ready)

def snapshot():
    w.get_display().sync()
    tree={}
    owner=calibration["owner"](tree) if "owner" in calibration else None
    focused=calibration["focused"]() if "focused" in calibration else None
    clock=w.get_frame_clock()
    return {"mapped":w.get_mapped(),"fullscreen":bool(w.get_window().get_state() & Gdk.WindowState.FULLSCREEN),
            "active":w.is_active(),"owner":owner,"field_focus":focused,"sway":tree,
            "frame":clock.get_frame_counter() if clock else None}

def collected(result):
    try:
        result["end"]=snapshot()
        report["frames"].append(result)
        if len(report["frames"])<2:
            sides[0].set_from_pixbuf(colors[1])
            sides[1].set_from_pixbuf(colors[0])
            w.queue_draw()
            GLib.timeout_add(1200,check)
            return False
    except Exception as ex:
        report["error"]=type(ex).__name__
    Gtk.main_quit()
    return False

def capture(result):
    # Do not block GTK's redraw or Wayland callbacks while grim waits for a frame.
    # Reduce the PPM to two required samples and grid counts in guest memory.
    try:
        cap=subprocess.run(["grim","-t","ppm","-"],stdin=subprocess.DEVNULL,capture_output=True,timeout=12)
        result["rc"]=cap.returncode
        buf=cap.stdout
        m=re.match(rb"P6\s+([0-9]+)\s+([0-9]+)\s+255\s",buf)
        if m:
            x,y=map(int,m.groups())
            if 0<x<=4096 and 0<y<=4096 and len(buf)==m.end()+3*x*y:
                result["size"]=[x,y]
                indexes=[m.end()+3*(y//2*x+x*i//4) for i in (1,3)]
                result["rgb"]=[list(buf[i:i+3]) for i in indexes]
                hits=[0,0]
                for row in range(8,y,16):
                    for col in range(8,x,16):
                        i=m.end()+3*(row*x+col)
                        hits[0]+=buf[i:i+3]==b"\xee\x10\x08"
                        hits[1]+=buf[i:i+3]==b"\x07\x14\xee"
                result["grid_red_blue"]=hits
    except Exception as ex:
        result["error"]=type(ex).__name__
    GLib.idle_add(collected,result)

def check():
    try:
        result=snapshot()
        result["boxes"]=[[p.get_allocated_width(),p.get_allocated_height()] for p in sides]
        threading.Thread(target=capture,args=(result,),daemon=True).start()
    except Exception as ex:
        report["error"]=type(ex).__name__
        Gtk.main_quit()
    return False
def begin():
    try:
        check_entry()
    except Exception as exc:
        report["key_error"]=type(exc).__name__
        GLib.timeout_add(1400,check)
    return False
GLib.timeout_add(650,begin)
Gtk.main()
if "keyboard" in calibration:
    calibration["keyboard"].close()
w.destroy()
print(json.dumps(report))
'''


def views_ok(row):
    frames=row.get("frames",[])
    if not (row.get("initialized") and row.get("backend")=="GdkWaylandDisplay" and len(frames)==2):
        return False
    for i,frame in enumerate(frames):
        if not (frame.get("rc")==0 and len(frame.get("rgb",[]))==2):
            return False
        for state in (frame,frame.get("end") or {}):
            if any(state.get(k) is not True for k in ("mapped","fullscreen","active","owner","field_focus")):
                return False
            if state.get("sway",{}).get("visible") is False:
                return False
        if not (len(frame.get("size",[]))==2 and all(type(n) is int and 0<n<=4096 for n in frame["size"])
                and all(len(pixel)==3 and all(type(c) is int and 0<=c<=255 for c in pixel)
                        for pixel in frame["rgb"])):
            return False
        red,blue=frame["rgb"][::1-2*i]
        if not (red[0]>red[2]+140 and blue[2]>blue[0]+140):
            return False
    return frames[0].get("size")==frames[1].get("size")


def traffic():
    # Non-musical calibration tones in separate channels, in a dummy sink.
    one=array.array("h",(int(6000*math.sin(2*math.pi*f*n/48000))
                          for n in range(48000) for f in (710,1570)))
    return (one*3).tobytes()


def signal_check(samples):
    data=array.array("h")
    data.frombytes(samples)
    blocks=0
    score=[0,0]
    basis=[[complex(math.cos(a),math.sin(a)) for a in
            (2*math.pi*hz*i/48000 for i in range(4800))] for hz in (710,1570)]
    for start in range(0,len(data)-9599,9600):
        ok=True
        for side in (0,1):
            buf=data[start+side:start+9600:2]
            powers=[int(abs(sum(b*x for b,x in zip(wavelet,buf)))/len(buf)) for wavelet in basis]
            if powers[side]>100 and powers[side]>10*powers[1-side]:
                score[side]+=1
            else:
                ok=False
        blocks+=int(ok)
    return {"frames":len(data)//2,"left_right_100ms":score,"both_100ms":blocks,"distinct_channels":blocks>=15}


def test_sink(nodes):
    # Refuse capture if there is anything other than the null sink for audio.
    audio=[n for n in nodes if str(n.get("media.class","")).startswith("Audio/")]
    return (len(audio)==1 and audio[0].get("media.class")=="Audio/Sink"
            and audio[0].get("node.name")=="auto_null" and "device.id" not in audio[0])


def run_program(g):
    import pwd
    import resource
    if not g.safe_trial():
        raise RuntimeError("proof required")
    initial=g.snapshot()
    g.emit("session_start",**initial)
    if not (initial["uds"] and initial["windows"]>0 and initial["status"].get("loaded")
            and len(initial["kiosk"])==1 and initial["desktop"]["sway"]==1):
        raise RuntimeError("desktop missing")
    account=pwd.getpwnam("hexgenie")
    xdg=Path(g.RUNTIME)
    socks=[p for p in xdg.glob("wayland-[0-9]") if p.is_socket()]
    if not (len(socks)==1 and socks[0].stat().st_uid==account.pw_uid):
        raise RuntimeError("unexpected Wayland socket")
    # Only presence flags. Never copy environment values from a running process.
    keys={v.partition(b"=")[0] for v in (Path("/proc")/str(initial["kiosk"][0])/"environ").read_bytes().split(b"\0")}
    user_bus=(Path("/run/user")/str(account.pw_uid)/"bus").is_socket()
    local_bus=(xdg/"bus").is_socket()
    cards=Path("/proc/asound/cards")
    no_cards=cards.exists() and cards.read_text().strip()=="--- no soundcards ---"
    no_devices=not any(Path("/dev").glob("video*")) and not any(Path("/dev/snd").glob("pcm*"))
    g.emit("session_paths",display=b"DISPLAY" in keys,wayland=b"WAYLAND_DISPLAY" in keys,
           session_bus_variable=b"DBUS_SESSION_BUS_ADDRESS" in keys,xdg_bus=local_bus,user_bus=user_bus,
           pulse_socket=(xdg/"pulse/native").is_socket(),native_socket=(xdg/"pipewire-0").is_socket(),
           x11_sockets=len(list(Path("/tmp/.X11-unix").glob("X*"))),no_soundcards=no_cards,no_devices=no_devices)
    if not no_devices:
        raise RuntimeError("devices present")
    with tempfile.TemporaryDirectory(prefix="hx-test-session-") as td:
        tmp=Path(td)
        os.chown(tmp,account.pw_uid,account.pw_gid)
        env=dict(HOME=td,PATH="/usr/bin:/bin",LANG="C.UTF-8",XDG_RUNTIME_DIR=str(xdg),
                 WAYLAND_DISPLAY=socks[0].name,GSETTINGS_BACKEND="memory",NO_AT_BRIDGE="1",
                 XDG_CACHE_HOME=td+"/cache",XDG_CONFIG_HOME=td+"/config")
        settings=dict(cwd=td,user="hexgenie",group="hexgenie",extra_groups=[],stdin=subprocess.DEVNULL)
        def run(args,timeout=15,**extra):
            return subprocess.run(args,capture_output=True,timeout=timeout,env=dict(env,**extra),**settings)
        for driver in ("wayland","x11"):
            try:
                proc=run(["/usr/bin/python3","-IB","-c",GTK,driver],timeout=85,GDK_BACKEND=driver)
                result=json.loads(proc.stdout) if proc.stdout else {}
                g.emit("gtk_"+driver,rc=proc.returncode,views_verified=views_ok(result),report=result)
            except (ValueError,subprocess.SubprocessError,OSError) as exc:
                g.emit("gtk_"+driver,error=type(exc).__name__)
        def nodes():
            result=run(["pw-dump"])
            if result.returncode:
                raise RuntimeError("no graph")
            return [i["info"]["props"] for i in json.loads(result.stdout) if i.get("type","").endswith(":Node")]
        def audio():
            graph=nodes()
            target=test_sink(graph)
            g.emit("graph",only_null_sink=target,audio_sources=sum(n.get("media.class")=="Audio/Source" for n in graph),
                   sinks=sum(n.get("media.class")=="Audio/Sink" for n in graph))
            if not (target and no_cards and no_devices and g.safe_trial()):
                g.emit("pipewire_test",attempted=False)
                return
            stimulus=tmp/"stimulus.wav"
            captured=tmp/"monitor.wav"
            samples=traffic()
            with wave.open(str(stimulus),"wb") as f:
                f.setparams((2,2,48000,0,"NONE","not compressed"))
                f.writeframes(samples)
            stimulus.chmod(0o644)
            pulse=xdg/"pulse/native"
            if not pulse.is_socket() or pulse.stat().st_uid!=account.pw_uid or not test_sink(nodes()):
                g.emit("pipewire_test",attempted=False,reason="no private null monitor")
                return
            # Bounded PCM read of the named monitor. Do not open any default or capture device.
            # Keep the 8 MiB limit. Normal Pulse shared-memory pools may exceed it.
            # Only this unprivileged test client's private home gets a client config.
            cfg=str(tmp/".config")
            configure=run(["/usr/bin/python3","-IB","-c",
                "from pathlib import Path; import os; assert os.geteuid()!=0 and Path.home()==Path.cwd(); "
                "p=Path('.config/pulse'); p.mkdir(mode=0o700,parents=True,exist_ok=True); "
                "f=(p/'client.conf').open('x'); f.write('autospawn=no\\nenable-shm=no\\n'); f.close()"],
                XDG_CONFIG_HOME=cfg)
            if configure.returncode!=0:
                g.emit("pipewire_test",attempted=False,reason="private socket configuration unavailable")
                return
            server="unix:"+str(pulse)
            argv=["/usr/bin/ffmpeg","-nostdin","-n","-v","error","-xerror","-f","pulse",
                  "-server",server,"-sample_rate","48000","-channels","2","-wallclock","0",
                  "-i","auto_null.monitor","-t","5","-ac","2","-ar","48000","-c:a","pcm_s16le",str(captured)]
            old=resource.getrlimit(resource.RLIMIT_FSIZE)
            cap=min(x for x in (8*1024**2,*old) if x!=resource.RLIM_INFINITY)
            resource.setrlimit(resource.RLIMIT_FSIZE,(cap,old[1]))
            try:
                child=subprocess.Popen(argv,env=dict(env,PULSE_SERVER=server,XDG_CONFIG_HOME=cfg),
                                       stdout=subprocess.DEVNULL,
                                       stderr=subprocess.PIPE,**settings)
            finally:
                resource.setrlimit(resource.RLIMIT_FSIZE,old)
            with child:
                rc=None
                diagnostic=b""
                stopped=False
                try:
                    time.sleep(1.25)
                    if child.poll() is None and test_sink(nodes()):
                        rc=run(["pw-play","--target=auto_null",str(stimulus)],timeout=16).returncode
                    _,diagnostic=child.communicate(timeout=14)
                finally:
                    if child.poll() is None:
                        stopped=True
                        child.kill()
                        child.wait(timeout=5)
            report=dict(attempted=True,tx_rc=rc,rx_rc=child.returncode,source_sha256=hashlib.sha256(samples).hexdigest(),
                        capture="ffmpeg-pulse",monitor="auto_null.monitor",forced_stop=stopped,
                        client_shm_disabled=True,file_size_limit=cap,
                        error_bytes=len(diagnostic),diagnosis=[i for i in ("Connection refused","No such entity",
                        "Invalid argument","not found","I/O error","Permission denied","Unknown input format")
                        if i.encode() in diagnostic])
            if captured.is_file() and not captured.is_symlink() and 44<captured.stat().st_size<=cap:
                with wave.open(str(captured),"rb") as f:
                    report["format"]=[f.getframerate(),f.getsampwidth(),f.getnchannels()]
                    if report["format"]==[48000,2,2]:
                        report.update(signal_check(f.readframes(f.getnframes())))
            g.emit("pipewire_test",**report)
        try:
            audio()
        except (KeyError,OSError,ValueError,RuntimeError,subprocess.SubprocessError,wave.Error) as exc:
            g.emit("pipewire_error",error=type(exc).__name__,line=traceback.extract_tb(exc.__traceback__)[-1].lineno)
    g.emit("session_end",**g.snapshot())
    g.emit("finished")


if __name__=="__main__":
    root=Path("/run/credentials/hx-creator-audit.service")
    if (sys.platform!="linux" or os.geteuid()!=0 or os.environ.get("CREDENTIALS_DIRECTORY")!=str(root)
            or Path(__file__)!=root/"hx.session" or not (root/"hx.guest").is_file()):
        raise SystemExit("Guest proof required")
    g=SimpleNamespace(**runpy.run_path(str(root/"hx.guest")))
    if not g.safe_trial():
        raise SystemExit("Refusing non-proof environment")
    try:
        g.wait_for(lambda:g.ready() and g.kiosk_state().get("loaded"),90)
        run_program(g)
    except Exception as exc:
        g.emit("lab_error",error=type(exc).__name__,line=traceback.extract_tb(exc.__traceback__)[-1].lineno)
    finally:
        if g.safe_trial():
            g.command("systemctl","--no-block","poweroff")
