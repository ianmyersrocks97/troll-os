"""Simulated parser and relay checks only. No guest, service or device access."""
import base64
import datetime
import json
from pathlib import Path
import sys
import tempfile
import threading

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import guest_check
import lab
import trial_controls
import trial_summary


def parser_check():
    here=HERE
    assert not guest_check.safe_trial()
    assert lab.health_evidence({})=={"checks":{},"mark_good_rc":None}
    assert lab.health_evidence({"checks":{"root_ro":True,"coordinator_uds":False,"state_rw":0,
        "sway_stop_bound":"invalid","extra":True},"mark_good_rc":2,"mark_good":"excluded"})=={
        "checks":{"root_ro":True,"coordinator_uds":False},"mark_good_rc":2}
    assert lab.health_evidence({"checks":False,"mark_good_rc":True})=={"checks":{},"mark_good_rc":None}
    args=lab.trial_parameters()
    assert sum(map(len,args))<60000
    b={k:base64.b64decode(s,validate=True) for a in args if a.startswith("type=11,") for k,s in [a.split("binary:",1)[1].split("=",1)]}
    for k,n in (("guest","guest_check"),("editor","editor_probe"),("media","media_probe"),("mov","mov_probe")):
        assert b["hx."+k]==(here/(n+".py")).read_bytes()
    enc=b["systemd.extra-unit.hx-creator-audit.service"].decode()
    assert "After=hexgenie-healthcheck.service" in enc and "Before=hexgenie-focus6-proof.service" in enc
    assert all(("ImportCredential="+k) in enc for k in b if k.startswith("hx."))
    assert "hx.recovery" not in b and "ExecStart=/usr/bin/python3 -IB %d/hx.guest" in enc
    arg2=lab.trial_parameters(True)
    payload={k:base64.b64decode(s,validate=True) for a in arg2 if a.startswith("type=11,")
        for k,s in [a.split("binary:",1)[1].split("=",1)]}
    assert {k for k in payload if k.startswith("hx.")}=={"hx.guest","hx.recovery"}
    assert payload["hx.guest"]==b["hx.guest"] and payload["hx.recovery"]==(here/"desktop_recovery.py").read_bytes()
    unit=payload["systemd.extra-unit.hx-creator-audit.service"].decode()
    assert "ExecStart=/usr/bin/python3 -IB %d/hx.recovery" in unit
    assert "ImportCredential=hx.recovery" in unit and "ImportCredential=hx.guest" in unit and "hx.media" not in unit
    import desktop_recovery as dr
    state={"live":True,"loaded":True,"failure":False,"fallback":False}
    row={"windows":1,"kiosk":[1],"coordinator":"active","sway":"active","uds":True,
         "desktop":{"WebKitWebProcess":1},"status":state}
    assert dr.loaded(row)
    for entry in ({"windows":0},{"kiosk":[]},{"uds":None},{"sway":"inactive"},{"coordinator":"inactive"},
                  {"desktop":{"WebKitWebProcess":0}},{"status":{}},{"status":{**state,"failure":True}},
                  {"status":{**state,"fallback":True}},{"status":{**state,"loaded":False}}):
        assert not dr.loaded({**row,**entry})
    print("Desktop recovery entry and 10 readiness rejection cases OK")
    def utc(s):return (datetime.datetime(2000,1,1,tzinfo=datetime.timezone.utc)+datetime.timedelta(seconds=s)).isoformat()
    rows=[]
    def add(event,**kw):rows.append(dict(event=event,**kw))
    def guest(tag,s,**kw):
        add('guest',row={'event':tag,'uptime':s,**kw},observed_utc=utc(s),host_arrival_utc=utc(s+.04))
    def edge(t):
        page={"http":200,"html":True,"t3":True}
        return dict(utc=utc(t),end_utc=utc(t+.5),tailscale={"online":True},
                    t3={"loopback":page.copy(),"own_tail_address":page.copy(),"owner":"T3 Code (Beta).exe"})
    add("before",headless_t3=True,obs_seconds=100,sample=edge(-3))
    add("checking",slot="fake",commit="f"*40,raw="a"*64)
    add("launch",format="qcow2")
    add("sample_error",start_utc=utc(1),utc=utc(3))  # ends before arming the exercise
    guest("start",0)
    guest("services",1,ip_links=["lo"])
    guest("boundaries",2,root_readonly=True)
    guest("arm_recording",4)
    add("recording_started",encoder="libx264",utc=utc(10))
    guest("initial",34,uds=True,sway="active",coordinator="active",kiosk=[45],windows=1)
    guest("sway_exit",40)
    guest("coordinator_exit",45)
    guest("edit_failure_drill",62)
    for key,t in [("down",60),("during",85),("still_down",120)]:
        guest(key,t,sway="inactive",coordinator="inactive",kiosk=[],uds=False,sway_pid="0",coordinator_pid="0",desktop={"sway":0})
    for at in (20,60.1,61,65,70,80,118,119,120,130):
        ok={"http":200,"html":True,"t3":True}
        add("host",sample={"utc":utc(at),"t3":{"loopback":ok,"own_tail_address":ok},"tailscale":{"online":True}},end_utc=utc(at+.1))
        add("t3_linux_sample",ui=True,cli_rc=0,thread_list_json=True,start_utc=utc(at),utc=utc(at+.1),phase="down" if at<80 else "during")
        for name in ["frame","received"]:add(name,frame=int((at-10)*30),utc=utc(at))
        add("obs_engine",row={"event":"recording","frames":int(at*30),"utc":utc(at)})
    guest("restored",140,ready=True,uds=True,sway="active",coordinator="active",kiosk=[79],windows=1)
    guest("finished",141)
    add("vm_end",rc=0,completed=True,health=True)
    add("backing",unchanged=True,sha256="a"*64)
    add("recording_ended",utc=utc(141),decode_rc=0,ffmpeg_rc=0,streams={"format":{"duration":120},"streams":[{"nb_read_frames":3600,"codec_name":"h264"},{"codec_name":"aac"}]})
    add("receiver_ended",rc=0)
    add("obs_engine",row={"event":"content_pass"})
    add("obs_end",rc=0)
    add("after",rc=0,sample=edge(143))
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)/"parsing-only.jsonl"
        p.write_text("".join(json.dumps(r)+"\n" for r in rows),encoding="utf8")
        out=trial_summary.summarize(p)
        assert out['host_t3']['complete_samples']==3 and out['linux_t3']['complete_samples']==7
        assert out['host_obs']['in_window_samples']==3 and out['host_ffmpeg']['in_window_samples']==3
        assert out["local_receiver"]["matches_recording"] is True
        negative=trial_controls.check(p,"f"*40,"a"*64,"fake")
        assert len(negative["checks_on_modified_copies"])==38
        assert out["host_t3"]["possible_outage_errors"]==0 and out["host_t3"]["sampling_errors_whole_trial"]==1
        assert negative["baseline_pass"] and "ALREADY_FAILED" not in negative["checks_on_modified_copies"].values()
        try:
            trial_summary.interrupted_report(p)
        except ValueError:
            pass
        else:
            raise AssertionError("misclassified a completed run")
        missing=p.with_name("terminal-timeout.jsonl")
        missing.write_text("".join(json.dumps(r)+"\n" for r in rows[:-1]),encoding="utf8")
        for ending in (None,{"event":"trial_process_exit","rc":0},{"event":"controller_error"}):
            if ending:
                with missing.open("a",encoding="utf8") as f:
                    f.write(json.dumps(ending)+"\n")
            try:
                trial_summary.observe(missing)
            except ValueError:
                pass
            else:
                raise AssertionError("missing controller accepted")
            partial=trial_summary.interrupted_report(missing)
            assert partial["incomplete"] and not partial["observed_continuity"]
            assert partial["failed_checks"]==["final_controller_sample"]
        with p.open("a",encoding="utf8") as f:
            f.write(json.dumps({"event":"storage_abort"})+"\n")
        try:
            trial_summary.observe(p)
            raise AssertionError("accepted a storage abort")
        except ValueError as ex:
            assert "storage" in str(ex)
        print("Parser-only mock. Three interrupted endings refused. 38 modified trials OK. Payload",sum(map(len,args)))


def frame_metrics(program):
    """Feed only known tree and PPM data to the embedded callbacks. No compositor or camera."""
    import ast
    import re
    from types import SimpleNamespace as NS
    root=ast.parse(program)
    queries=[n for n in ast.walk(root) if isinstance(n,ast.FunctionDef) and n.name in ("foreground","capture")]
    assert len(queries)==2
    received=[]
    env=dict(re=re,json=json,window_pid=33,subprocess=NS(DEVNULL=-3),
             GLib=NS(idle_add=lambda fn,r: fn(r)),collected=received.append)
    exec(compile(ast.Module(body=queries,type_ignores=[]),"<probe callbacks>","exec"),env)
    one=dict(pid=33,name="never recorded",focused=True,visible=True,fullscreen_mode=1,
             rect=dict(x=0,y=0,width=64,height=32))
    tree={"nodes":[dict(pid=28,visible=False)],"floating_nodes":[one]}
    def fixture(payload):
        env["subprocess"].run=lambda *a,**kw:NS(stdout=payload,returncode=0)
    fixture(json.dumps(tree).encode())
    d={}
    assert env["foreground"](d) and d==dict(visible=True,mode=1,rect=[0,0,64,32],clients=2,other_visible=0)
    one["focused"]=False
    fixture(json.dumps(tree).encode())
    assert env["foreground"]() is False
    one["focused"]=True
    tree["nodes"].append(one)
    fixture(json.dumps(tree).encode())
    assert env["foreground"]() is False
    for a,b in ((b"\xee\x10\x08",b"\x07\x14\xee"),(b"\x07\x14\xee",b"\xee\x10\x08")):
        buf=b"P6\n64 32\n255\n"+(a*32+b*32)*32
        fixture(buf)
        env["capture"]({})
        assert received.pop()==dict(rc=0,size=[64,32],rgb=[list(a),list(b)],grid_red_blue=[4,4])
        for damaged in (buf[:-1],buf+b"X",b"P6\n9000 32\n255\n",b""):
            fixture(damaged)
            env["capture"]({})
            assert received.pop()=={"rc":0}
    print("Synthetic Sway ownership, color samples and malformed PPM controls OK")


def session_check():
    import array
    import session_probe as probe
    args=lab.trial_parameters(session=True)
    payload={k:base64.b64decode(s,validate=True) for a in args if a.startswith("type=11,")
        for k,s in [a.split("binary:",1)[1].split("=",1)]}
    assert {k for k in payload if k.startswith("hx.")}=={"hx.guest","hx.session"}
    assert payload["hx.session"]==(HERE/"session_probe.py").read_bytes()
    unit=payload["systemd.extra-unit.hx-creator-audit.service"].decode()
    assert "ExecStart=/usr/bin/python3 -IB %d/hx.session" in unit
    assert "ImportCredential=hx.guest" in unit and "ImportCredential=hx.session" in unit
    try:
        lab.trial_parameters(True,True)
        raise AssertionError("ambiguous test")
    except SystemExit as exc:
        assert "profile" in str(exc)
    compile(probe.GTK,"<gtk>","exec")
    frame_metrics(probe.GTK)
    sink={"media.class":"Audio/Sink","node.name":"auto_null"}
    assert probe.test_sink([sink]) and not probe.test_sink([])
    for graph in ([sink,sink],[sink,{"media.class":"Audio/Source"}],[{**sink,"device.id":0}],
                  [{**sink,"node.name":"hardware"}],[{**sink,"media.class":"Audio/Source"}]):
        assert not probe.test_sink(graph)
    data=array.array("h")
    data.frombytes(probe.traffic())
    assert probe.signal_check(data.tobytes())["both_100ms"]==30
    for samples in (bytes(3*48000*4),data[:4000].tobytes()):
        assert not probe.signal_check(samples)["distinct_channels"]
    saved=data[::2]
    data[::2]=data[1::2]
    assert not probe.signal_check(data.tobytes())["distinct_channels"]
    data[1::2]=saved
    assert not probe.signal_check(data.tobytes())["distinct_channels"]
    rgb=[[245,12,10],[2,13,224]]
    state=dict(mapped=True,fullscreen=True,active=True,field_focus=True,owner=True,sway={"visible":True})
    frame={**state,"rc":0,"size":[1280,720],"rgb":rgb,"end":state.copy()}
    visual={"initialized":True,"backend":"GdkWaylandDisplay","frames":[frame,{**frame,"rgb":rgb[::-1]}]}
    assert probe.views_ok(visual) and not probe.views_ok({"initialized":False})
    assert not probe.views_ok({**visual,"frames":[frame,frame]})
    def rejected(**changes):
        assert not probe.views_ok({**visual,"frames":[{**frame,**changes},visual["frames"][1]]})
    for key in state:
        for value in (({"visible":False},) if key=="sway" else (False,None)):
            rejected(**{key:value})
            rejected(end={**state,key:value})
    rejected(end=None)
    for bad in ([0,720],[-1,720],[1280,720,2],[4097,720],[]):
        rejected(size=bad)
    for bad in ([[345,12,10],rgb[1]],[[True,12,10],rgb[1]],[[],rgb[1]]):
        rejected(rgb=bad)
    assert not probe.views_ok({**visual,"backend":"GdkX11Display"})
    print("Session credentials, nonphysical target, two views and stereo rejection controls OK")
    session_replay(visual)


def session_replay(visual):
    from copy import deepcopy
    from hashlib import sha256
    import session_summary as check
    state=dict(uds=True,windows=1,kiosk=[7],status=dict(live=True,loaded=True),
               desktop=dict(sway=1,WebKitWebProcess=1),sway="active",coordinator="active",
               sway_pid="5",coordinator_pid="6")
    info=[dict(event="session_start",**state),
          dict(event="session_paths",no_devices=True,no_soundcards=True),
          dict(event="gtk_wayland",rc=0,report=visual,views_verified=True),
          dict(event="gtk_x11",rc=0,report=dict(initialized=False)),
          dict(event="graph",sinks=1,only_null_sink=True,audio_sources=0),
          dict(event="pipewire_test",attempted=True,tx_rc=0,rx_rc=0,format=[48000,2,2],
               source_sha256=sha256(check.traffic()).hexdigest(),distinct_channels=True,
               frames=240000,left_right_100ms=[30,30],both_100ms=30,capture="ffmpeg-pulse",
               monitor="auto_null.monitor",forced_stop=False,error_bytes=0),
          dict(event="session_end",**deepcopy(state)),dict(event="finished")]
    for i,r in enumerate(info):
        r["uptime"]=i+1
    files=("guest_check.py","lab.py","session_probe.py")
    scripts={k:sha256((HERE/k).read_bytes()).hexdigest() for k in files}
    checks=lab.health_evidence({"checks":dict(root_ro=True,state_rw=True,no_inject_flag=True,
          coordinator_uds=True,apparmor_coordinator_enforce=True,apparmor_sway_enforce=True,
          tcp_listeners_zero=True,sway_stop_bound=True)})["checks"]

    def record(seq):
        data=check.transcript(seq)
        return [dict(event="checking",commit="a",slot="b",raw="c"),
                dict(event="launch",format="qcow2",mode="session_test",scripts=scripts),
                *(dict(event="guest",row=deepcopy(r)) for r in seq),
                dict(event="vm_end",rc=0,health=True,completed=True,mark_good_rc=0,stderr="",lab_messages=[],
                     checks=checks,event_bytes=len(data),events_sha256=sha256(data).hexdigest()),
                dict(event="backing",unchanged=True,sha256="c")]

    def read(rows):
        return check.summarize(b"".join(json.dumps(row).encode()+b"\n" for row in rows),"a","c","b")

    def invalid(rows):
        try:
            read(rows)
        except ValueError:
            return
        raise AssertionError("bad session accepted")

    good=read(record(info))
    assert good["wayland_views_verified"] and good["null_monitor_verified"] and good["x11_initialized"] is False
    assert good["gtk_entry_exact"] is None
    typed=deepcopy(info)
    entry=dict(attempted=True,sent=58,expected=58,received=58,exact=True,still_focused=True)
    typed[2]["report"]["entry"]=entry
    assert read(record(typed))["gtk_entry_exact"] is True
    for change in (dict(exact=False),dict(sent=57),dict(received=57),dict(still_focused=False),dict(error="late")):
        typed[2]["report"]["entry"]={**entry,**change}
        assert read(record(typed))["gtk_entry_exact"] is False
    for index,key,value in [(0,"raw","d"),(1,"scripts",{}),(2,"row",dict(info[0],windows=2)),
             (-2,"event_bytes",0),(-2,"events_sha256","stale"),(-2,"checks",{}),(-1,"unchanged",False)]:
        bad=record(info)
        bad[index][key]=value
        invalid(bad)
    for i,key,value in [(0,"uds",False),(1,"no_devices",False),(1,"no_soundcards",False),
                        (2,"views_verified",False),(3,"uptime",0),(4,"audio_sources",1),
                        (5,"source_sha256","d"),(5,"both_100ms",31),(6,"sway_pid","8")]:
        bad=deepcopy(info)
        bad[i][key]=value
        invalid(record(bad))
    invalid(record(info[:4]+info[5:]))
    for audio in (dict(event="pipewire_error",uptime=6),dict(event="pipewire_test",uptime=6,attempted=False),
                  dict(info[5],rx_rc=1),dict(info[5],both_100ms=14,distinct_channels=False),
                  dict(info[5],forced_stop=True),dict(info[5],frames=239999),dict(info[5],error_bytes=1),
                  dict(info[5],monitor="unverified")):
        assert not read(record(info[:5]+[audio]+info[6:]))["null_monitor_verified"]
    assert not read(record(info[:2]+[dict(event="gtk_wayland",uptime=3,rc=1)]+info[3:]))["wayland_views_verified"]
    print("Mock session transcript validated. 17 damaged logs rejected and 9 missing or failed results distinguished")


def console_check():
    # A kernel message on the first serial channel cannot split a lab record.
    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as tmp:
        main,events=Path(tmp)/"serial.log",Path(tmp)/"events.log"
        base=["-serial","file:"+str(main)]
        assert lab.audit_channel(base,main,events)==base+["-serial","file:"+str(events)]
        main.write_bytes(b'HX_CREATOR:{"row":[ 228.6] kernel message\r\n')
        events.write_bytes(b'HX_CREATOR:{"event":"fixture"}\r\n')
        stop=threading.Event()
        stop.set()
        with patch.object(lab,"message") as msg:
            lab.relay(events,stop)
            msg.assert_called_once_with("guest",row={"event":"fixture"})
        with patch.object(lab,"message") as msg:
            lab.relay(main,stop)
            msg.assert_called_once_with("unreadable_marker")
        try:
            lab.audit_channel(base,main,events)
            raise AssertionError("old stream reused")
        except SystemExit as ex:
            assert "serial configuration" in str(ex)
        assert 'open("/dev/ttyS1"' in (HERE/"guest_check.py").read_text()
    print("Separate console, record relay, malformed line and stale path checks OK")


def storage_check():
    from unittest.mock import Mock, patch
    # Import only the recorder's pure guard logic, even on the Linux test host.
    with patch.dict("os.environ",{"LOCALAPPDATA":"unused-test-path"}):
        import watch_trial as trial
    assert not trial.recording_limited(6*1024**3,1792*1024**2-1)
    assert trial.recording_limited(6*1024**3,1792*1024**2)
    p=Mock()
    p.poll.return_value=None
    with tempfile.TemporaryDirectory() as tmp, patch.object(trial.shutil,"disk_usage") as usage, patch.object(trial,"log") as log:
        usage.return_value.free=6*1024**3-1
        trial.guard_recording(Path(tmp)/"unused.mkv",p)
        p.terminate.assert_called_once()
        assert log.call_args.kwargs["event"]=="storage_abort"
    print("Recorder budget and simulated low-space stop OK")
    with patch.object(trial,"controller_sample",side_effect=TimeoutError()),patch.object(trial,"log") as log:
        assert trial.finish_controller(0)==1
        assert [x.kwargs["event"] for x in log.call_args_list]==["trial_process_exit","controller_error"]
        assert log.call_args_list[0].kwargs["rc"]==0 and log.call_args_list[-1].kwargs["kind"]=="TimeoutError"
    with patch.object(trial,"controller_sample",return_value={"test":True}),patch.object(trial,"log") as log:
        assert trial.finish_controller(9)==9
        assert [x.kwargs["event"] for x in log.call_args_list]==["trial_process_exit","after"]
        assert log.call_args_list[-1].kwargs["rc"]==9
    print("Final sample timeout and nonzero wrapper exit preserved separately")


def file_growth_check():
    import resource
    import subprocess
    original=resource.getrlimit(resource.RLIMIT_FSIZE)
    with tempfile.TemporaryDirectory(dir="/dev/shm") as d:
        f=Path(d)/"limited"
        probe="""import errno, os, signal, sys
signal.signal(signal.SIGXFSZ,signal.SIG_IGN)
with open(sys.argv[1],"xb",buffering=0) as target:
    assert target.write(bytes(4096))==4096
    try:
        target.write(b"!")
        raise AssertionError("missing limit")
    except OSError as exc:
        assert exc.errno==errno.EFBIG
"""
        with lab.file_limit(4096) as cap:
            assert cap==4096
            subprocess.run([sys.executable,"-IB","-c",probe,str(f)],timeout=15,check=True)
        assert f.stat().st_size==4096 and resource.getrlimit(resource.RLIMIT_FSIZE)==original
    print("Child inherited size limit, blocked file growth, parent limit restored OK")


def lock_check():
    # Never open the real builder's lock in a test.
    with tempfile.TemporaryDirectory(dir="/dev/shm") as d:
        p = Path(d)/"trial.lock"
        p.write_bytes(b"unchanged")
        alias = Path(d)/"alias"
        alias.symlink_to(p)
        with lab.proof_lock(p):
            try:
                with lab.proof_lock(p):
                    raise AssertionError("two owners")
            except SystemExit as ex:
                assert "holds the proof lock" in str(ex)
        for invalid in (alias, Path(d)/"missing", Path(d)):
            try:
                with lab.proof_lock(invalid):
                    raise AssertionError("invalid path")
            except SystemExit as ex:
                assert "existing private proof lock" in str(ex)
        with lab.proof_lock(p):
            assert p.read_bytes()==b"unchanged"
    print("Proof lock contention, invalid paths, release and unchanged contents OK")


def relay_check():
    import t3_trial as t
    begin=threading.Event()
    marker=threading.Event()
    rows=[]
    def cli(rt,port):
        begin.set()
        if not marker.wait(timeout=6):
            raise RuntimeError("The reader waited for a blocked CLI before relaying the next observation")
        return dict(thread_list_json=True,ui=True,cli_rc=0,start_utc=t.now())
    def output(line):
        row=json.loads(line)
        rows.append(row)
        if row.get("row",{}).get("event")=="down":
            marker.set()
    def fixture():
        yield json.dumps(dict(row=dict(event="initial")))
        assert begin.wait(timeout=5)
        for tag in ["renderer_exit","kiosk_process_exit_15s","sway_exit","coordinator_exit","down","during","still_down","restored"]:
            yield json.dumps(dict(row=dict(event=tag)))
    t.public_sample=cli
    t.write_line=output
    t.relay_trial(fixture(),None,0)
    assert len(rows)==18 and rows[0]["row"]["event"]=="initial"
    assert [r["phase"] for r in rows if "phase" in r]==[r["row"]["event"] for r in rows if "row" in r]
    print("Synthetic markers and queued CLI results:",len(rows),"no relay deadlock")


if __name__=="__main__":
    if not (sys.flags.isolated and sys.dont_write_bytecode and __debug__):
        raise SystemExit("Run with -IB and without optimization")
    parser_check()
    session_check()
    console_check()
    storage_check()
    if sys.platform=="linux":
        file_growth_check()
        lock_check()
        relay_check()
