#!/usr/bin/python3 -IB
"""While the PC runs: the AI core, Trollie, the desktop and the network manager must keep answering. A part that does not is
restarted alone, at most three times in half an hour. After that it is left alone and the person is offered the safe screen.

Only an answer counts. A program that is there but says nothing is frozen, and a desktop that draws nothing but black is not
healthy. No cable, no Wi-Fi and a switched-off screen are not faults."""
import json
import os
import pwd
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import troll_safe as safe

EVERY, WINDOW, LIMIT = 15, 1800, 3
OK, IDLE = "ok", "not needed now"
SAY = {"core": ("The AI part of Troll OS keeps stopping", "Your desktop and files are fine."),
       "trollie": ("Trollie keeps stopping", "Your desktop and apps still work."),
       "desktop": ("The desktop keeps stopping", "Your saved files are fine."),
       "network": ("The network part keeps stopping", "Everything that needs no internet still works.")}


class Part:
    def __init__(self, name, check, fix, strikes=4, grace=60):
        self.name, self.check, self.fix, self.strikes, self.grace = name, check, fix, strikes, grace
        self.bad, self.fixed, self.quiet_until, self.seen_ok, self.gave_up, self.state = 0, [], 0, False, False, "starting"


class Watch:
    def __init__(self, parts, clock=time.monotonic, asleep=lambda: 0, note=safe.note, notice=safe.notice, slow_start=600):
        self.parts, self.clock, self.asleep, self.note, self.notice = parts, clock, asleep, note, notice
        self.begun, self.slept, self.slow_start = clock(), asleep(), slow_start

    def look(self):
        now, slept = self.clock(), self.asleep()
        if slept - self.slept > 3:           # the PC was asleep: nobody could answer, so nothing counts yet
            for p in self.parts:
                p.bad, p.quiet_until = 0, now + 60
        self.slept = slept
        for p in self.parts:
            try:
                p.state = p.check()
            except Exception as exc:         # a check that breaks is not an answer
                p.state = "no answer (" + type(exc).__name__ + ")"
            if p.state in (OK, IDLE):
                p.seen_ok, p.bad = p.seen_ok or p.state == OK, 0
                if p.gave_up:
                    p.gave_up = False
                    self.notice("watch-" + p.name)
                continue
            if self.clock() < p.quiet_until or not p.seen_ok and self.clock() - self.begun < self.slow_start:
                continue
            p.bad += 1
            if p.bad < p.strikes or p.gave_up:
                continue
            p.bad = 0
            p.fixed = [t for t in p.fixed if now - t < WINDOW]
            if len(p.fixed) >= LIMIT:
                p.gave_up = True
                self.note("gave-up", p.name)
                title, text = SAY[p.name]
                self.notice("watch-" + p.name, title, text + " I restarted it three times and stopped trying. Open Trollie, choose "
                            "Safety, and start in the safe screen next time, or restart the PC.")
                continue
            what = p.fix(p.state)
            if what:                         # None: leaving it alone is better, and why is already noted
                p.fixed.append(now)
                self.note("restarted", p.name)
                p.quiet_until = self.clock() + p.grace

    def report(self):
        return {"at": int(time.time()), "parts": {p.name: {"state": p.state, "restarts": len(p.fixed), "gave_up": p.gave_up} for p in self.parts}}


# ---- the four parts ------------------------------------------------------------------------------------------------
def core():
    try:
        code, row = safe.core("GET", "/api/health", timeout=10, headers=(("X-HG-Stop-Status", "epoch"),))
        return OK if code == 200 and row.get("ok") is True else "wrong answer"
    except (OSError, ValueError):
        age = safe.ask_stop("state").get("age")
        if type(age) is int and age < safe.CORE_BACK:
            return IDLE                      # STOP has just ended it, and it needs a moment to begin again
        raise


def restart(unit):
    def fix(_state):
        # A frozen program ignores a polite request. The rest of the PC does not wait for it.
        safe.run("systemctl", "kill", "--signal=SIGKILL", unit, timeout=10)
        safe.run("systemctl", "reset-failed", unit, timeout=10)
        return safe.run("systemctl", "restart", "--no-block", unit, timeout=10)[0] == 0
    return fix


def network():
    code, _ = safe.run("nmcli", "-t", "-f", "STATE", "general", timeout=10)   # "disconnected" is an answer too
    return OK if code == 0 else "no answer"


def as_person(uid, *argv, timeout=10):
    home = f"/run/user/{uid}"
    return safe.run("runuser", "-u", pwd.getpwuid(uid).pw_name, "--", "env", "XDG_RUNTIME_DIR=" + home,
                    f"DBUS_SESSION_BUS_ADDRESS=unix:path={home}/bus", *argv, timeout=timeout)


def in_front():
    """(uid of the person whose desktop is in front, or None, and logind's facts about it)."""
    row = safe.seat()
    person = row.get("Class") == "user" and row.get("Type") in ("wayland", "x11")
    return (int(row["User"]) if person else None), row


class Desktop:
    def __init__(self, health=None, obs=lambda: safe.running("obs", "obs-studio"), front=in_front, note=safe.note):
        self.health, self.obs, self.front, self.said, self.note = health or safe.part("troll-health"), obs, front, False, note

    def check(self):
        if safe.run("systemctl", "is-active", "display-manager.service", timeout=10)[1] == "inactive":
            return IDLE                      # the safe screen, or a start without a desktop
        uid, row = self.front()
        if row.get("Type") == "tty" or self.health.on_console():
            return IDLE                      # someone works on a text console, or is about to log in there
        if not self.health.shell_drawing():
            return "gone"
        if uid is None:
            return OK                        # the login screen, and it draws
        code, _ = as_person(uid, "gdbus", "call", "--session", "--timeout", "8", "--dest", "org.gnome.Shell", "--object-path",
                            "/org/gnome/Shell", "--method", "org.freedesktop.DBus.Properties.Get", "org.gnome.Shell", "ShellVersion")
        if code:
            return "frozen"
        said = safe.desktop(uid)
        if said.get("dark") is True:
            return "blank"
        self.said = False
        return OK

    def fix(self, state):
        # Ending the desktop ends every open app. With nothing drawing at all there is nothing left to lose. A frozen or
        # black one has had four minutes, but a running recording or stream is worth more than the picture.
        if state != "gone" and self.obs():
            if not self.said:
                self.note("left-alone-obs", "desktop")
                self.said = True
            return None
        return restart("display-manager.service")(state)


def trollie(front=in_front, clock=time.time):
    uid, row = front()
    if uid is None or row.get("LockedHint") == "yes":
        return IDLE
    code, text = as_person(uid, "systemctl", "--user", "show", "-P", "ActiveState", "troll-home.service")
    if code:
        return "no answer"
    if text != "active":
        return IDLE                          # starting, closed, or he already said why he could not open
    try:
        age = clock() - os.lstat(f"/run/user/{uid}/troll-home/alive").st_mtime
    except FileNotFoundError:
        return "no sign of life"
    return OK if age < 60 else "frozen"


def fix_trollie(_state):
    uid, _ = in_front()
    return uid is not None and as_person(uid, "systemctl", "--user", "kill", "--signal=SIGKILL", "troll-home.service")[0] == 0


def main():
    desktop = Desktop()
    asleep = lambda: time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()
    watch = Watch([Part("core", core, restart("hexgenie-coordinator.service"), grace=180), Part("trollie", trollie, fix_trollie),
                   Part("desktop", desktop.check, desktop.fix, strikes=4, grace=120), Part("network", network, restart("NetworkManager.service"))],
                  asleep=asleep)
    # A desktop that is gone is noticed after a minute, one that only hangs or is black after four.
    p = watch.parts[2]
    while True:
        p.strikes = 4 if p.state == "gone" else 16
        if safe.run("systemctl", "is-system-running", timeout=10)[1] != "stopping":
            watch.look()
        if os.path.exists("/run/troll-safety/help.json"):
            helper = safe.part("troll-help")
            try:
                helper.alone(helper.tidy)
            except helper.No:
                pass                         # it is being switched. In 15 seconds again
        row = watch.report()
        safe.save("/run/troll-watch/state.json", row)
        if os.path.exists("/usr/libexec/hexgenie/test"):
            safe.tell("HX_TROLL_WATCH:" + json.dumps(row["parts"]))
        time.sleep(EVERY)


if __name__ == "__main__":
    main()
