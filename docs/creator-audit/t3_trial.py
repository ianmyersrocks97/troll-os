"""Smoke-test the already-installed T3 Linux runtime with a disposable, unconnected profile."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import contextlib
import datetime
import hashlib
import http.client
import json
import os
from pathlib import Path
import resource
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time

ARCHIVE = Path("/mnt/c/Users/ianmy/AppData/Local/Programs/t3code/resources/wsl-runtime.tar.gz")
SHA = "f1ba7ef3a640126cfdffd328e2ddbc3d634aa251189889f10b2242a481d413ca"
BASE = "t3-0.1.16-linux-x64"
OUTPUT = threading.Lock()


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds")


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def write_line(line):
    with OUTPUT:
        print(line.rstrip("\r\n"),flush=True)


def emit(event, **row):
    write_line(json.dumps(dict(event=event,utc=now(),**row)))


def html(port):
    c = http.client.HTTPConnection("127.0.0.1",port,timeout=4)
    try:
        c.request("GET","/")
        r = c.getresponse()
        return r.status == 200 and b"t3 code" in r.read(524288).lower()
    except (OSError, http.client.HTTPException):
        return False
    finally:
        c.close()


def fresh_runtime(folder):
    require(sys.platform == "linux" and os.getuid() != 0 and Path.home() == Path("/home/hexgenie"),
            "Use the dedicated unprivileged hexgenie account.")
    require(shutil.disk_usage(folder).free > 1800000000,"Not enough free tmpfs")
    blob = folder/"t3-runtime.tgz"
    shutil.copyfile(ARCHIVE,blob)
    with blob.open("rb") as f:
        require(hashlib.file_digest(f,"sha256").hexdigest() == SHA, "T3 runtime changed, re-audit first")
    with tarfile.open(blob) as tf:
        files = tf.getmembers()
        require(all((m.isdir() or m.isfile()) and Path(m.name).parts[0] == BASE
                    and ".." not in Path(m.name).parts for m in files), "Unexpected runtime layout")
        tf.extractall(folder, members=files, filter="data")
    home = folder/"home"
    project = folder/"scratch"
    for d in (home, project, home/"runtime",home/"tmp"):
        d.mkdir(mode=0o700)
    env = dict(HOME=str(home),USER="hexgenie",LOGNAME="hexgenie",LANG="C.UTF-8",
               PATH="/usr/bin:/bin",TMPDIR=str(home/"tmp"),XDG_RUNTIME_DIR=str(home/"runtime"),
               XDG_CONFIG_HOME=str(home/"config"),XDG_CACHE_HOME=str(home/"cache"),
               T3CODE_HOME=str(home/".t3"),T3CODE_PORT_DISCOVERY="0",NO_COLOR="1",
               GIT_CONFIG_NOSYSTEM="1")
    exe = folder/BASE/"t3"
    require(os.access(exe,os.X_OK),"No executable T3")
    return exe,project,env


def cli(rt,*args):
    exe,project,env = rt
    return subprocess.run([str(exe),*args],cwd=project,env=env,stdin=subprocess.DEVNULL,
                          capture_output=True,text=True,errors="replace",timeout=60)


def public_sample(rt,port):
    _,project,_ = rt
    start=now()
    try:
        r = cli(rt,"thread","list","--project",str(project),"--json")
    except subprocess.TimeoutExpired:
        return {"start_utc":start,"ui":html(port),"thread_list_json":False,"cli_rc":"timeout"}
    try:
        body = json.loads(r.stdout)
        ok = isinstance(body,(dict,list)) and r.returncode==0
    except ValueError:
        ok = False
    return {"start_utc":start,"ui":html(port),"thread_list_json":ok,"cli_rc":r.returncode}


@contextlib.contextmanager
def server(rt):
    exe,project,env = rt
    with socket.socket(socket.AF_INET) as pick:
        pick.bind(("127.0.0.1",0))
        port = pick.getsockname()[1]
    # No output from the server is logged. Its normal startup text can include a pairing secret.
    p = subprocess.Popen([str(exe),"serve","--host","127.0.0.1","--port",str(port),"--no-browser",
                          "--base-dir",env["T3CODE_HOME"],str(project)],cwd=project,env=env,
                         stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic()+90
        while p.poll() is None and time.monotonic()<deadline:
            if html(port):
                break
            time.sleep(.25)
        require(p.poll() is None and html(port),"Isolated headless server did not respond")
        address = f"0100007F:{port:04X}"
        bindings = [l.split()[1] for f in ("/proc/net/tcp","/proc/net/tcp6") if Path(f).exists()
                    for l in Path(f).read_text().splitlines()[1:] if l.split()[3]=="0A" and l.split()[1].endswith(address[-5:])]
        require(bindings==[address],"Expected a loopback-only listener")
        yield port
    finally:
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(20)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
        require(not html(port),"Listener remained after test server stopped")


def relay_trial(lines,rt,port):
    # An in-flight CLI check must never delay the fault markers seen by Windows.
    def observe(tag):
        if tag=="down":
            time.sleep(1)
        emit("t3_linux_sample",phase=tag,**public_sample(rt,port))
    with ThreadPoolExecutor(max_workers=1) as checks:
        futures=[]
        for line in lines:
            write_line(line)
            tag=json.loads(line).get("row",{}).get("event")
            if tag in ("initial","renderer_exit","kiosk_process_exit_15s","sway_exit","coordinator_exit",
                       "down","during","still_down","restored"):
                futures.append(checks.submit(observe,tag))
        for future in futures:
            future.result()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exercise",action="store_true",help="While the test server runs, execute the fixed KVM lab")
    parser.add_argument("proof",nargs="*")
    args=parser.parse_args()
    require((args.exercise and len(args.proof)==3) or (not args.exercise and not args.proof),"slot commit hash")
    require("microsoft" in os.uname().release.lower() and not os.getuid()==0, "Unprivileged WSL only")
    require(Path.home()==Path("/home/hexgenie") and os.environ.get("WSL_DISTRO_NAME")=="hexgenie",
            "Use the dedicated WSL distro")
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    bus={"pid1":Path("/proc/1/comm").read_text().strip(),
         "user_bus_socket":Path(f"/run/user/{os.getuid()}/bus").is_socket()}
    for label,cmd in [("manager",["systemctl","--user","is-system-running"]),
                      ("linger",["loginctl","show-user","hexgenie","-p","Linger","--value"])]:
        try:
            r=subprocess.run(cmd,capture_output=True,text=True,timeout=10)
            bus[label]={"rc":r.returncode,"value":r.stdout.strip()[:50],
                        "bus_error":"connect to bus" in r.stderr.lower()}
        except (OSError,subprocess.TimeoutExpired):
            bus[label]={"state":"unavailable"}
    emit("wsl_user_manager",**bus)
    with tempfile.TemporaryDirectory(dir="/dev/shm",prefix="hx-t3-") as td:
        rt=fresh_runtime(Path(td))
        v=cli(rt,"--version")
        require(v.returncode==0 and "0.1.16" in v.stdout,"Wrong version")
        emit("t3_linux_runtime",version="0.1.16",archive_sha256=SHA,
             distribution=next(x.split("=",1)[1].strip('"') for x in Path("/etc/os-release").read_text().splitlines()
                               if x.startswith("PRETTY_NAME=")),kernel=os.uname().release,
             wayland=bool(rt[2].get("WAYLAND_DISPLAY")),x11=bool(rt[2].get("DISPLAY")))
        with server(rt) as port:
            add=cli(rt,"project","add",str(rt[1]),"--title","Ephemeral control test")
            sample=public_sample(rt,port)
            emit("t3_first",add_rc=add.returncode,loopback_only=True,**sample)
            require(add.returncode==0 and sample["thread_list_json"] and sample["ui"],"Test project API failed")
        emit("t3_first_stopped")
        with server(rt) as port:
            sample=public_sample(rt,port)
            emit("t3_restarted",loopback_only=True,**sample)
            require(all([sample["thread_list_json"],sample["ui"]]),"Reopen failed")
            if args.exercise:
                lab=Path(__file__).resolve().with_name("lab.py")
                cmd=[sys.executable,"-IB",str(lab),*args.proof]
                with subprocess.Popen(cmd,stdout=subprocess.PIPE,text=True) as proc:
                    relay_trial(proc.stdout,rt,port)
                require(proc.returncode==0,"KVM exercise failed")
        emit("t3_stopped")
    emit("t3_temp_removed",removed=not Path(td).exists())


if __name__=="__main__":
    main()
