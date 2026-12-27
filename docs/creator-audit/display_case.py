"""Run the same external GTK client with the kiosk up, with STOP, and with the kiosk gone.
Only the one-shot proof service may invoke this file. No screenshots leave the guest.
"""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time
import traceback
from types import SimpleNamespace

CRED = Path("/run/credentials/hx-creator-audit.service")
MARKER = Path("/var/lib/hexgenie/STOP")


def require(ok, label):
    if not ok:
        raise RuntimeError(label)


def client(g, pattern, name):
    import pwd
    require(g.safe_trial() and not any(Path("/dev").glob("video*"))
            and not any(Path("/dev/snd").glob("pcm*")), "Not a private virtual display")
    user = pwd.getpwnam("hexgenie")
    xdg = Path(g.RUNTIME)
    socket, = [p for p in xdg.glob("wayland-[0-9]") if p.is_socket()]
    require(socket.stat().st_uid == user.pw_uid and user.pw_uid != 0 and user.pw_gid != 0,
            "Unexpected desktop owner")
    with tempfile.TemporaryDirectory(prefix="hx-screen-") as td:
        os.chown(td, user.pw_uid, user.pw_gid)
        env = dict(HOME=td, PATH="/usr/bin:/bin", LANG="C.UTF-8", XDG_RUNTIME_DIR=str(xdg),
                   WAYLAND_DISPLAY=socket.name, GSETTINGS_BACKEND="memory", NO_AT_BRIDGE="1",
                   XDG_CACHE_HOME=td+"/cache", XDG_CONFIG_HOME=td+"/config", GDK_BACKEND="wayland")
        p = subprocess.run(["/usr/bin/python3","-IB","-c",pattern,"wayland"], env=env, cwd=td,
                           user="hexgenie", group="hexgenie", extra_groups=[], stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=90)
        report = json.loads(p.stdout)
        # The fixed probe reports only its own geometry, colors and test-text counts.
        require(len(p.stdout) < 4096 and isinstance(report, dict), "Unexpected report")
        g.emit("test_"+name, rc=p.returncode, stderr_bytes=len(p.stderr), report=report,
               pattern_sha256=hashlib.sha256(pattern.encode()).hexdigest())


def main(g):
    require(g.safe_trial(), "Wrong image")
    pattern = (CRED/"hx.widget").read_text(encoding="utf8")
    call = runpy.run_path(str(g.LIB/"test/focus6_proof.py"))["journeys_call"]

    def stopped():
        return (call("GET","/api/snapshot") or {}).get("control_state",{}).get("stop_latched")

    def ready():
        return (g.ready() and g.kiosk_state().get("loaded") is True
                and len(g.kiosk_pids()) == 1 and g.windows() == 1)

    def sample(name, kiosk, latched):
        require(g.safe_trial(), "Not the test VM")
        snap = g.snapshot()
        active = stopped()
        marker = MARKER.is_file()
        rc, value = g.command("swaymsg","-s","/run/hexgenie/sway-ipc.sock","-r","-t","get_outputs")
        require(rc == 0, "Sway unavailable")
        displays = []
        for out in json.loads(value):
            rect = out.get("rect", {})
            displays.append(dict(active=out.get("active"), power=out.get("power"), dpms=out.get("dpms"),
                                 dimensions=[rect.get("width"),rect.get("height")]))
        g.emit("state_"+name, **snap, marker=marker, latched=active, displays=displays)
        require(snap["uds"] is True and snap["coordinator"] == snap["sway"] == "active"
                and active is latched and marker is latched and len(snap["kiosk"]) == int(kiosk)
                and snap["windows"] == int(kiosk) and len(displays) == 1 and displays[0]["active"] is True,
                "Unexpected display or STOP")
        return snap

    require(g.wait_for(ready, 100), "No initial desktop")
    delay = (CRED/"hx.delay").read_bytes()
    require(delay in (b"0",b"45"), "Unexpected delay")
    first = sample("initial", True, False)
    if delay == b"45":
        time.sleep(45)
    require(sample("launch", True, False)["kiosk"] == first["kiosk"], "Kiosk changed before launch")
    client(g, pattern, "initial")
    require(g.wait_for(ready, 30), "First client did not close")
    require(sample("returned", True, False)["kiosk"] == first["kiosk"], "Kiosk changed")
    client(g, pattern, "reopened")
    require(g.wait_for(ready, 30), "Reopened client did not close")
    require(sample("second_return", True, False)["kiosk"] == first["kiosk"], "Kiosk changed")
    require(g.safe_trial(), "Not the test VM")
    rc, _ = g.command("swaymsg","-s","/run/hexgenie/sway-ipc.sock","exec",str(g.LIB/"hardware-stop.sh"))
    require(rc == 0 and g.wait_for(lambda: MARKER.is_file() and stopped() is True,30), "No STOP")
    require(g.wait_for(ready, 60), "Missing window after STOP")
    before = sample("stopped", True, True)
    require(before["kiosk"] == first["kiosk"], "New kiosk")
    client(g, pattern, "stopped")
    require(g.wait_for(ready, 30), "Client after STOP did not close")
    last = sample("before_exit", True, True)
    require(last["kiosk"] == first["kiosk"] and last["sway_pid"] == first["sway_pid"]
            and last["coordinator_pid"] == first["coordinator_pid"], "Identity changed")
    require(g.safe_trial() and MARKER.is_file() and stopped() is True and
            g.exit_app(first["kiosk"][0], False), "Wrong kiosk")
    time.sleep(15)
    sample("empty", False, True)
    client(g, pattern, "empty")
    require(g.wait_for(lambda: g.windows() == 0,30), "Final client did not close")
    end = sample("finished", False, True)
    require(all(end[k] == first[k] for k in ("sway_pid","coordinator_pid")), "Service changed")
    g.emit("finished")


if __name__ == "__main__":
    if not (sys.platform == "linux" and os.geteuid() == 0 and Path(__file__) == CRED/"hx.session"
            and os.environ.get("CREDENTIALS_DIRECTORY") == str(CRED)
            and all((CRED/k).is_file() for k in ("hx.session","hx.guest","hx.widget","hx.delay"))):
        raise SystemExit("Isolated creator proof only")
    g = SimpleNamespace(**runpy.run_path(str(CRED/"hx.guest")))
    if not g.safe_trial():
        raise SystemExit("Refusing non-proof environment")
    try:
        main(g)
    except Exception as exc:
        g.emit("lab_error", error=type(exc).__name__, line=traceback.extract_tb(exc.__traceback__)[-1].lineno)
    finally:
        if g.safe_trial():
            g.command("systemctl","--no-block","poweroff")
