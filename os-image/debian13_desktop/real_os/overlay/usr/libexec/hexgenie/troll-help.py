#!/usr/bin/python3 -IB
"""Remote help: the owner's own T3 Code, reachable from their phone for a short time. Off until it is switched on at this PC.

  sudo troll-help on [1|2|4]     hours. Also works on a text screen (Ctrl+Alt+F3) when the desktop does not
  sudo troll-help off
  troll-help.py serve            (troll-help.service) runs T3 Code as the owner until the time is up

T3 Code listens on this PC only and calls out by itself (T3 Connect), so no port is open and there is no password login.
It runs without the right to become root. It ends after the time, with STOP, with the Offline Switch, at sleep and at shutdown,
and cannot be made longer: it has to be switched on again, here."""
import json
import os
import pwd
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import troll_safe as safe

UNIT = "troll-help.service"
STATE = Path("/run/troll-safety/help.json")
ISSUE = Path("/run/issue.d/troll-help.issue")
OFFLINE = Path("/run/troll-net/state")         # written by the Offline Switch (host-policy.py)
HOURS = (1, 2, 4)


class No(Exception):
    """Why not, in words for the person."""


def t3(home):
    """How to start the installed T3 Code without a screen, or None. Looked up as the owner, never run as root."""
    own = Path(home, ".local/bin/t3")
    if os.access(own, os.X_OK):
        return [str(own)], {}
    app = Path(home, ".local/share/troll-apps/t3code")       # Trollie's app installer puts it here
    server = app / "resources/app.asar"
    if server.is_file():
        for p in sorted(app.iterdir()):
            if p.is_file() and os.access(p, os.X_OK) and p.name not in ("AppRun", "chrome-sandbox", "chrome_crashpad_handler") and ".so" not in p.name:
                return [str(p), str(server / "apps/server/dist/bin.mjs")], {"ELECTRON_RUN_AS_NODE": "1"}
    return None


def offline():
    try:
        return OFFLINE.read_text().strip() == "offline"
    except OSError:
        return False


def state():
    row = safe.load(STATE)
    on = safe.run("systemctl", "is-active", UNIT, timeout=10)[1] not in ("inactive", "failed", "unknown")      # no answer is not "off"
    return {"on": on, "until": row.get("until") if on else None}


def may_start(uid, hours):
    if hours not in HOURS:
        raise No("Choose 1, 2 or 4 hours.")
    if safe.stopped():
        raise No("STOP is on. Clear STOP first.")
    if offline():
        raise No("The Offline Switch is on, so nobody can reach this PC. Switch it off first.")
    if state()["on"]:
        raise No("Remote help is on already. Switch it off first if you need more time.")
    who = pwd.getpwuid(uid)
    if safe.run("runuser", "-u", who.pw_name, "--", sys.executable, "-IB", os.path.abspath(__file__), "found")[0]:
        raise No("T3 Code is not installed for your account. Ask Trollie to install it, open it once, and link this PC under Settings, Connections.")
    return who


def alone(job, *args):
    try:
        with safe.only_one("help"):
            return job(*args)
    except safe.InUse:
        raise No("Remote help is being switched right now. Try again in a moment.") from None


def on(uid, hours, asked=None):
    """Called for the owner after they said yes at this PC. asked: the number of STOP when they asked for it (troll-stop.py), now if
    nobody says."""
    return alone(start, uid, hours, asked or safe.ask_stop("state").get("id"))


def start(uid, hours, asked):
    who = may_start(uid, hours)
    until = int(time.time()) + hours * 3600
    clock = time.strftime("%H:%M", time.localtime(until))
    code, _ = safe.run("systemd-run", "--unit", UNIT, "--slice", "troll-ai.slice", "--collect", "--uid", str(uid), "--gid", str(who.pw_gid),
                       "-p", "Description=Troll OS remote help", "-p", f"RuntimeMaxSec={hours * 3600}", "-p", "NoNewPrivileges=yes", "-p", "CapabilityBoundingSet=",
                       "-p", "PrivateTmp=yes", "-p", "KillMode=control-group", "-p", "TimeoutStopSec=10", "-p", f"WorkingDirectory={who.pw_dir}",
                       "-p", f"ExecStartPre=+{os.path.abspath(__file__)} still {asked}", "-p", f"ExecStopPost=+{os.path.abspath(__file__)} ended", "--setenv", "HOME=" + who.pw_dir, os.path.abspath(__file__), "serve")
    if code:
        stop()
        raise No("Remote help could not be started.")
    text = f"Remote help is ON until {clock}. Whoever is linked in T3 Code can use this PC as {who.pw_name}. It ends by itself. Press Super+Escape to end it now."
    try:
        safe.save(STATE, {"until": until})
        safe.notice("help", "Remote help is on", text, until=until)
        ISSUE.parent.mkdir(exist_ok=True)
        ISSUE.write_text("\n" + text + "\n\n")
    except OSError:                                    # never on without saying so
        stop()
        raise No("Remote help could not be started.") from None
    safe.run("wall", text)
    return until


def off():
    alone(stop)


def stop():
    safe.run("systemctl", "stop", UNIT, timeout=30)
    if state()["on"]:
        raise No("Remote help could not be switched off. Press Super+Escape, or switch the PC off.")
    clear()


def tidy():
    """STOP ends remote help too fast for it to tidy up (troll-watch.py)."""
    if not state()["on"]:
        clear()


def clear():
    safe.notice("help"); STATE.unlink(missing_ok=True); ISSUE.unlink(missing_ok=True)


def serve(home):
    """As the owner. Ends when T3 Code ends or the PC goes offline; systemd ends it when the time is up."""
    found = t3(home)
    if not found or offline() or safe.stopped():
        return 1
    argv, env = found
    p = subprocess.Popen([*argv, "serve"], stdin=subprocess.DEVNULL, env={**os.environ, **env, "T3CODE_HOST": "127.0.0.1", "T3CODE_LAN": "false",
                                                                         "T3CODE_NO_BROWSER": "1", "T3CODE_TAILSCALE_SERVE": "false"})
    try:
        while p.poll() is None and not offline() and not safe.stopped():
            time.sleep(2)
    finally:
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
    return 0


def main(argv):
    word = argv[0] if argv else ""
    if word == "serve":
        return serve(os.environ["HOME"])
    if word == "found":
        return 0 if t3(os.path.expanduser("~")) else 1
    if word == "ended":
        clear()
        return 0
    if word == "still":                              # before T3 Code begins, in the service itself: STOP was not pressed since the yes
        return 0 if safe.no_stop_since(argv[1]) else 1
    if word == "begin" and not os.geteuid():          # troll-safety.py after the yes, from within troll-ai.slice
        try:
            print(json.dumps({"ok": True, "until": on(int(argv[1]), int(argv[2]), argv[3])}))
            return 0
        except No as exc:
            print(json.dumps({"ok": False, "why": str(exc)}))
            return 1
    if word not in ("on", "off"):
        print("\n".join(__doc__.splitlines()[2:4]))
        return 2
    if os.geteuid():
        print("Start it like this:  sudo troll-help", word)
        return 1
    uid = safe.owner_uid()
    try:
        if word == "off":
            off(); print("Remote help is off.")
            return 0
        # The password was typed for sudo. This asks where: only on this PC's own screen, and never from inside remote help.
        if not safe.at_the_screen(safe.seat(), uid) or "troll-help" in Path("/proc/self/cgroup").read_text() or not sys.stdin.isatty():
            raise No("Remote help can only be switched on by the owner, at this PC.")
        until = on(uid, int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else 1)
        print("Remote help is on until", time.strftime("%H:%M", time.localtime(until)) + ". It ends by itself.")
        return 0
    except No as exc:
        print(exc)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
