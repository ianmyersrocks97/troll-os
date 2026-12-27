"""One ephemeral, unprivileged WSL user service. No login, persistent unit, production profile or pairing."""
import argparse
import os
from pathlib import Path
import resource
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parent))
from t3_trial import SHA, cli, emit, fresh_runtime, html, public_sample, require


def cmd(*args,timeout=22,check=True):
    p = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
    if check and p.returncode:
        raise RuntimeError(f"{args[0]} returned {p.returncode}")
    return p


def show(unit, prop):
    proc = cmd("systemctl","--user","show","--property",prop,"--value",unit,check=False)
    return proc.stdout.decode().strip()


def wait_ready(unit, port, previous, exe):
    deadline = time.monotonic()+85
    while time.monotonic()<deadline:
        pid=int(show(unit,"MainPID") or "0")
        if (pid>1 and pid!=previous and Path(f"/proc/{pid}/exe").resolve()==exe and html(port)):
            entries=[line.split()[1] for f in ("/proc/net/tcp","/proc/net/tcp6") if Path(f).exists()
                     for line in Path(f).read_text().splitlines()[1:]
                     if line.split()[3]=="0A" and line.split()[1].endswith(f":{port:04X}")]
            require(entries==[f"0100007F:{port:04X}"], "Unexpected service bind")
            return pid
        if show(unit,"LoadState")=="not-found":
            break
        time.sleep(.5)
    raise RuntimeError("No healthy isolated Linux listener owned by the temporary service")


def test(folder):
    rt=fresh_runtime(folder)
    exe,project,env=rt
    version=cli(rt,"--version")
    require(version.returncode==0 and "0.1.16" in version.stdout,"T3 did not match")
    unit=f"hx-parity-test-{secrets.token_hex(12)}.service"
    require(show(unit,"LoadState")=="not-found", "Could not establish a fresh unit name")
    with socket.socket(socket.AF_INET) as pick:
        pick.bind(("127.0.0.1",0))
        port=pick.getsockname()[1]
    # No existing T3 state. Never write the launcher output or pass any access secret.
    # The server starts from outside the new project on both launches.
    args=["systemd-run","--user","--collect","--quiet","--unit",unit,"--service-type=exec",
          "--working-directory",env["HOME"]]
    for setting in ("StandardOutput=null","StandardError=null","LimitCORE=0","NoNewPrivileges=yes",
                    "UMask=0077","Nice=12","RuntimeMaxSec=300","Restart=on-abort","RestartSec=2",
                    "StartLimitBurst=2","StartLimitIntervalSec=300","TimeoutStopSec=12"):
        args+=["--property",setting]
    args+=["/usr/bin/env","-i",*(k+"="+v for k,v in env.items()),str(exe),"serve",
           "--host","127.0.0.1","--port",str(port),"--no-browser","--base-dir",env["T3CODE_HOME"]]
    emit("managed_start",archive_sha256=SHA,version="0.1.16",manager="systemd --user",
         registered=False,wayland=False,x11=False,temporary=True,restart_policy="on-abort",delay=2)
    created=False
    try:
        cmd(*args,timeout=50)
        created=True
        pid=wait_ready(unit,port,None,exe)
        negative=public_sample(rt,port)
        emit("unregistered_project",**negative)
        add=cli(rt,"project","add",str(project),"--title","Local recovery rehearsal")
        sample=public_sample(rt,port)
        emit("managed_up",add_rc=add.returncode,loopback_only=True,**sample)
        require(add.returncode==0 and sample["ui"] and sample["thread_list_json"], "Temporary local project failed")
        # Atomically target the private process, never another service or a reused PID.
        with_pid = os.pidfd_open(pid)
        try:
            require(Path(f"/proc/{pid}/exe").resolve()==exe and show(unit,"MainPID")==str(pid)
                    and show(unit,"Transient")=="yes" and show(unit,"Restart")=="on-abort"
                    and Path(f"/proc/{pid}").stat().st_uid==os.getuid(), "Unexpected PID, unit or executable")
            begin=time.monotonic()
            signal.pidfd_send_signal(with_pid,signal.SIGKILL)
        finally:
            os.close(with_pid)
        emit("managed_test_process_exit")
        new=wait_ready(unit,port,pid,exe)
        elapsed=round(time.monotonic()-begin,3)
        after=public_sample(rt,port)
        emit("managed_recovered",new_pid=new!=pid,loopback_only=True,listener_ready_s=elapsed,
             restarts=show(unit,"NRestarts"),**after)
        require(new!=pid and after["ui"] and after["thread_list_json"],"Failed to reopen")
    finally:
        if created or (show(unit,"Transient")=="yes" and show(unit,"WorkingDirectory")==env["HOME"]):
            stop=cmd("systemctl","--user","stop",unit,check=False,timeout=50)
            state=show(unit,"ActiveState")
            removed=show(unit,"LoadState")=="not-found"
            emit("managed_stopped",stop_rc=stop.returncode,unit_unloaded=removed,active=state=="active",
                 listener_down=not html(port))
            require(removed and state!="active" and not html(port),"Temporary unit cleanup did not verify")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--temporary-service-test",action="store_true",required=True)
    parser.parse_args()
    require(sys.platform=="linux" and "microsoft" in os.uname().release.lower() and os.getuid()!=0
            and Path.home()==Path("/home/hexgenie") and os.environ.get("WSL_DISTRO_NAME")=="hexgenie"
            and sys.flags.isolated and sys.dont_write_bytecode, "Dedicated unprivileged hexgenie WSL only")
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    cmd("systemctl","--user","is-system-running")
    with tempfile.TemporaryDirectory(dir="/dev/shm",prefix="hx-managed-test-") as td:
        test(Path(td))
    emit("managed_removed",removed=not Path(td).exists())
