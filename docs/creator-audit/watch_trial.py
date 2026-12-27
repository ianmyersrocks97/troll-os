"""Run the offline trial from Windows and correlate independent T3/OBS samples with a test recording."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import host_probe

OUTPUT = threading.Lock()


def log(**row):
    with OUTPUT:
        print(json.dumps(row),flush=True)


def controller_sample():
    # The existing GetStats helper uses a process-wide Python audit hook and
    # redirects stdout while active. Keep its full boundary in a private child
    # so normal recording and the marker relay are never inside that scope.
    run = subprocess.run([sys.executable,"-IB",str(HERE/"host_probe.py")],
                         stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                         timeout=45,check=True)
    return json.loads(run.stdout)


def finish_controller(rc):
    # Preserve the WSL exercise exit even if the separate Windows sample stalls.
    start=host_probe.utc()
    log(event="trial_process_exit",rc=rc,utc=start)
    try:
        final=controller_sample()
    except Exception as exc:
        log(event="controller_error",kind=type(exc).__name__,start_utc=start,utc=host_probe.utc())
        return rc or 1
    log(event="after",rc=rc,sample=final)
    return rc


def samples(done):
    while not done.is_set():
        start = host_probe.utc()
        try:
            log(event="host",sample=controller_sample(),end_utc=host_probe.utc())
        except Exception as exc:
            log(event="sample_error",kind=type(exc).__name__,start_utc=start,utc=host_probe.utc())
        done.wait(4)


def progress(out, event):
    for line in out:
        if line.startswith(b"frame="):
            log(event=event,utc=host_probe.utc(),frame=int(line.split(b"=")[1]))


def obs_engine(seconds):
    # No calls to the production OBS frontend. This private child writes a synthetic file only.
    py = Path(os.environ["LOCALAPPDATA"])/"Programs/Python/Python311/python.exe"
    script = HERE/"obs_probe.py"
    try:
        if hashlib.sha256(py.read_bytes()).hexdigest() != "5f7b89a612c9b8af1d6456cdfcd1dbe5ca630849e79aebced9bee9a6694952ec":
            raise ValueError("unverified Python executable")
        log(event="obs_trial",script_sha256=hashlib.sha256(script.read_bytes()).hexdigest())
        with subprocess.Popen([str(py),"-IB","-u","-X","faulthandler",str(script),"--seconds",str(seconds)],
                              stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                              text=True,errors="replace") as p:
            for line in p.stdout:
                if line.startswith("HX_OBS "):
                    log(event="obs_engine",row=json.loads(line[7:]))
                if line.startswith(("info: Output 'file-only': ", "info: Video stopped,", "RuntimeError: GPU busy")):
                    log(event="obs_metric",text=line.strip()[:170])
                if line.startswith("error:"):
                    log(event="obs_error",utc=host_probe.utc())
        log(event="obs_end",utc=host_probe.utc(),rc=p.returncode)
    except Exception as exc:
        log(event="obs_error",utc=host_probe.utc(),kind=type(exc).__name__)


def recording_folder():
    scratch = Path.cwd().resolve()
    # Budget 256 MiB each for the overlay, serial console and audit log,
    # 1.75 GiB for MKV, 0.5 GiB for the OBS test and a 5 GiB reserve.
    if (scratch.drive.lower()!="d:" or not scratch.is_relative_to(Path("D:/outputs"))
            or shutil.disk_usage(scratch).free<8*1024**3):
        raise SystemExit("Use a private folder under D:/outputs with at least 8 GiB free.")
    return scratch


def recording_limited(free, size):
    return free < 6*1024**3 or size >= 1792*1024**2


def guard_recording(path, p):
    # Protect unrelated work if something else consumes D: during the test.
    while p.poll() is None:
        try:
            free = shutil.disk_usage(path.parent).free
            size = path.stat().st_size if path.exists() else 0
            if recording_limited(free,size):
                log(event="storage_abort",utc=host_probe.utc(),free=free,size=size)
                p.terminate()
                return
        except OSError as exc:
            log(event="storage_abort",utc=host_probe.utc(),reason=type(exc).__name__)
            if p.poll() is None:
                p.terminate()
            return
        try:
            p.wait(timeout=1)
        except subprocess.TimeoutExpired:
            pass


def capture(folder):
    # CPU only. NVENC belongs to the independent OBS engine in this trial.
    enc = ["-c:v","libx264","-threads","2","-preset","ultrafast","-crf","23",
           "-maxrate","4M","-bufsize","8M"]
    path = folder/"bars.mkv"
    args = ["ffmpeg","-v","error","-n","-nostats","-stats_period","1","-progress","pipe:2","-re",
        "-readrate_initial_burst","0","-f","lavfi","-i",
        "testsrc2=size=1280x720:rate=30[out0];sine=frequency=880:sample_rate=48000[out1]",
        "-t","2820","-map","0:v:0","-map","0:a:0","-flags","+global_header",*enc,"-pix_fmt","yuv420p",
        "-c:a","aac","-b:a","128k","-f","tee",
        "[f=matroska]bars.mkv|[f=mpegts:bsfs/v=dump_extra=freq=keyframe:onfail=ignore]pipe:1"]
    # The second process decodes a continuous transport stream. No network or stream key.
    p = subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=folder)
    try:
        rx = subprocess.Popen(["ffmpeg","-nostdin","-nostats","-v","error","-xerror","-stats_period","1",
            "-progress","pipe:1","-f","mpegts","-analyzeduration","1000000","-threads","2","-i","pipe:0",
            "-map","0:v","-map","0:a","-fps_mode","passthrough","-f","null","-"],
            stdin=p.stdout,stdout=subprocess.PIPE)
    except BaseException:
        p.terminate()
        p.wait(timeout=20)
        raise
    finally:
        p.stdout.close()
    guard=threading.Thread(target=guard_recording,args=(path,p),daemon=True)
    guard.start()
    threads=[guard]
    for queue,event in [(p.stderr,"frame"),(rx.stdout,"received")]:
        t = threading.Thread(target=progress,args=(queue,event),daemon=True)
        t.start()
        threads.append(t)
    log(event="recording_started",utc=host_probe.utc(),encoder=enc[1])
    return path,p,rx,threads


def finish(record):
    path,p,rx,threads = record
    if p.poll() is None:
        try:
            p.stdin.write(b"q\n")
            p.stdin.close()
        except BrokenPipeError:
            pass
    try:
        rc=p.wait(timeout=75)
        rr=rx.wait(timeout=45)
    finally:
        for proc in (p,rx):
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=15)
        for t in threads:
            t.join(timeout=10)
    log(event="receiver_ended",utc=host_probe.utc(),rc=rr)
    end = host_probe.utc()
    if rc or not path.exists():
        log(event="recording_failed",rc=rc)
        return
    probe = subprocess.check_output(["ffprobe","-v","error","-count_frames","-show_entries",
        "stream=codec_name,nb_read_frames,avg_frame_rate,sample_rate:format=duration","-of","json",str(path)],
        timeout=240)
    decoded = subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-i",str(path),"-map","0:v",
        "-map","0:a","-f","null","-"],timeout=240,check=False)
    log(event="recording_ended",utc=end,ffmpeg_rc=rc,decode_rc=decoded.returncode,streams=json.loads(probe))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slot")
    parser.add_argument("commit")
    parser.add_argument("sha256")
    parser.add_argument("--obs-seconds",type=int,default=0,help="Also run a separate, local-only Windows libobs recording")
    parser.add_argument("--headless-t3",action="store_true",help="Also sample the isolated Linux CLI through the outage")
    a = parser.parse_args()
    if a.obs_seconds and not 60<=a.obs_seconds<=600:
        parser.error("Use a CPU fallback recording and 60..600 seconds for OBS.")
    host_probe.check_runtime()
    scratch = recording_folder()
    lab = (HERE/"lab.py").as_posix()
    if not (lab.startswith("D:/") and re.fullmatch("[a-z][a-z0-9-]{1,63}",a.slot)
            and re.fullmatch("[a-f0-9]{40}",a.commit) and re.fullmatch("[a-f0-9]{64}",a.sha256)):
        raise SystemExit("Use the D: audit worktree and a verified proof slot, commit and RAW hash.")
    command = ["wsl.exe","--distribution","hexgenie","--user","hexgenie","--exec",
               "/usr/bin/python3","-IB","/mnt/d/"+lab[3:],a.slot,a.commit,a.sha256]
    if a.headless_t3:
        command[-4:-3] = ["/mnt/d/"+(HERE/"t3_trial.py").as_posix()[3:],"--exercise"]
    done = threading.Event()
    watcher = threading.Thread(target=samples,args=(done,),daemon=True)
    engine = threading.Thread(target=obs_engine,args=(a.obs_seconds,))
    record = None
    log(event="before",headless_t3=a.headless_t3,obs_seconds=a.obs_seconds,
        sample=controller_sample())
    with tempfile.TemporaryDirectory(dir=scratch,prefix="test-pattern-") as temp:
        with subprocess.Popen(command,stdout=subprocess.PIPE,text=True,encoding="utf8",errors="replace") as vm:
            try:
                for line in vm.stdout:
                    try:
                        row = json.loads(line)
                    except ValueError:
                        log(event="wsl_non_json")
                        continue
                    if row.get("event") == "guest":
                        row["host_arrival_utc"]=host_probe.utc()
                    log(**row)
                    if row["event"] == "launch":
                        watcher.start()
                    # Wait for the audited unit rather than guessing how long cold boot will take.
                    if row["event"] == "guest" and row["row"]["event"] == "arm_recording" and record is None:
                        if shutil.disk_usage(temp).free < 7680*1024**2:
                            log(event="storage_abort",utc=host_probe.utc(),reason="insufficient space at capture")
                            continue
                        try:
                            record = capture(Path(temp))
                        except (OSError,subprocess.SubprocessError) as ex:
                            # Keep collecting VM evidence even if the recorder cannot start.
                            log(event="recording_failed",utc=host_probe.utc(),reason=type(ex).__name__)
                        if a.obs_seconds:
                            engine.start()
                    if row["event"] == "vm_end":
                        done.set()
                        if record:
                            current,record = record,None
                            finish(current)
            finally:
                done.set()
                if record:
                    finish(record)
                if watcher.ident:
                    watcher.join(timeout=60)
                if engine.ident:
                    engine.join()
    return finish_controller(vm.returncode)


if __name__ == "__main__":
    raise SystemExit(main())
