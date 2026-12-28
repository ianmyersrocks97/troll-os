#!/usr/bin/python3 -IB
"""Virtual-machine test only. Never in a real image. Reports facts on the serial line; build.py decides."""
import json, os, pwd, re, signal, socket, subprocess, time
from pathlib import Path


def sh(c, t=60):
    try:
        p = subprocess.run(["/bin/sh", "-c", c], capture_output=True, text=True, timeout=t)
        return [p.returncode, (p.stdout + p.stderr).strip()[-700:]]
    except subprocess.TimeoutExpired:
        return ["timeout", ""]


def serial(line):
    with open("/dev/ttyS0", "w") as t:
        t.write("\n" + line + "\n")


# ---- Trollie as the home screen ---------------------------------------------------------------------------------
PERSON = "trolltest"
UID = pwd.getpwnam(PERSON).pw_uid
RUN = f"/run/user/{UID}"
HOME = RUN + "/troll-home"
AS = ["runuser", "-u", PERSON, "--", "env", "XDG_RUNTIME_DIR=" + RUN, f"DBUS_SESSION_BUS_ADDRESS=unix:path={RUN}/bus"]


def person(*argv, t=30):
    return subprocess.run([*AS, *argv], capture_output=True, text=True, timeout=t).stdout.strip()


def show(unit, prop):
    return person("systemctl", "--user", "show", "-p", prop, "--value", unit)


def shell(method, *args):
    from gi.repository import GLib
    out = person("gdbus", "call", "--session", "--dest", "org.gnome.Shell.Introspect", "--object-path",
                 "/org/gnome/Shell/Introspect", "--method", method, *args)
    return GLib.Variant.parse(None, out, None, None).unpack()[0]


def windows():
    keep = ("app-id", "title", "width", "height", "has-focus", "is-hidden")
    return [{k: w.get(k) for k in keep} for w in shell("org.gnome.Shell.Introspect.GetWindows").values()]


def until(check, seconds):
    """The last answer, as soon as it is a good one. check returns (good, answer)."""
    end, answer = time.monotonic() + seconds, None
    while True:
        try:
            good, answer = check()
            if good:
                return answer
        except Exception as exc:
            answer = answer or [{"error": repr(exc)[:200]}]
        if time.monotonic() > end:
            return answer
        time.sleep(1)


def front(app, title=None):
    """All windows, once this app's window has the keyboard."""
    def check():
        rows = windows()
        return any(w["has-focus"] and w["app-id"] == app and title in (None, w["title"]) for w in rows), rows
    return check


def gate(source):
    """Ask the page, through the kiosk's own test socket (it exists only with the test folder)."""
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(40)
        s.connect(HOME + "/kiosk-gate.sock")
        s.sendall(json.dumps({"op": "eval", "source": source}).encode())
        return json.loads(s.makefile("rb").readline())["value"]


def live():
    row = json.loads(Path(HOME, "kiosk-state.json").read_text())
    return row.get("phase") == "live" and row.get("live") is True, row


def page():
    """The room has drawn, and a request from the page itself came back from the real core."""
    row = live()[1]
    gate("(function(){if(!window.__troll){window.__troll={};document.addEventListener('hg-kiosk-reply',function(e){"
         "var m=JSON.parse(e.detail);if(m.id==='troll-proof')window.__troll.m=m})}"
         "document.dispatchEvent(new CustomEvent('hg-kiosk-call',{detail:JSON.stringify({handler:'hg',id:'troll-proof',"
         "method:'GET',path:'/api/health',body:null})}));return 1})()")
    time.sleep(2)
    got = json.loads(gate("JSON.stringify({room:document.body.dataset.ready||null,"
                          "frames:(window.genieRoom||{}).frames||0,"
                          "ok:((window.__troll.m||{}).result||{}).ok===true})"))
    got.update(live=row.get("live"), uri=row.get("uri"), fallback=row.get("fallback_reason"))
    return got["room"] == "true" and got["frames"] > 0 and got["ok"], got


def main_pid():
    return int(show("troll-home.service", "MainPID") or 0)


def net():
    top = main_pid()
    group = Path("/sys/fs/cgroup" + show("troll-home.service", "ControlGroup"))
    procs = []
    for f in [group / "cgroup.procs", *group.rglob("*/cgroup.procs")]:
        for pid in f.read_text().split():
            p = Path("/proc", pid)
            procs.append({"comm": (p / "comm").read_text().strip(), "uid": p.stat().st_uid,
                          "net": [r.split(":")[0].strip() for r in (p / "net/dev").read_text().splitlines()[2:]]})
    inside = f"nsenter -t {top} -m -n --"
    return {"procs": procs, "web": sh(f"{inside} curl -sS -m 5 -o /dev/null https://deb.debian.org/")[0],
            # Hidden means a placeholder nobody can use sits on it: connecting fails, and it works outside.
            "bus_hidden": sh(f"{inside} setpriv --reuid {UID} --regid {UID} --clear-groups test -w {RUN}/bus")[0] == 1
            and sh(f"setpriv --reuid {UID} --regid {UID} --clear-groups test -w {RUN}/bus")[0] == 0}


def token():
    """Exit codes and the ACL only. The token itself never reaches the log."""
    f = "/run/hexgenie/coordinator.json"
    return {"person": sh(f"runuser -u {PERSON} -- cat {f} >/dev/null 2>&1")[0],
            "other": sh(f"runuser -u trollother -- cat {f} >/dev/null 2>&1")[0],
            "other_socket": sh("runuser -u trollother -- curl -sS -m 5 -o /dev/null --unix-socket "
                               "/run/hexgenie/coordinator.sock http://localhost/ 2>/dev/null")[0],
            "named": re.findall(r"(?m)^user:\d+:.*$", sh(f"getfacl -cpn {f}")[1])}


def opener(line):
    code = ("import socket,sys;s=socket.socket(socket.AF_UNIX);s.settimeout(50);s.connect(sys.argv[1]);"
            "s.sendall(sys.argv[2].encode()+b'\\n');print(s.makefile().readline())")
    return json.loads(person("python3", "-Ic", code, RUN + "/troll-open.sock", line, t=60))


def kill_home():
    os.kill(main_pid(), signal.SIGKILL)


def home():
    trollie, settings = "troll-home.desktop", "org.gnome.Settings.desktop"
    h = {"uid": UID, "shell": sh(f"pgrep -u {UID} -x gnome-shell")[1]}

    def step(name, fn):
        try:
            h[name] = fn()
        except Exception as exc:
            h[name + "_error"] = repr(exc)[:300]

    def screen():
        out = person("gdbus", "call", "--session", "--dest", "org.gnome.Shell.Introspect", "--object-path",
                     "/org/gnome/Shell/Introspect", "--method", "org.freedesktop.DBus.Properties.Get",
                     "org.gnome.Shell.Introspect", "ScreenSize")
        return [int(n) for n in re.findall(r"\d+", out)]

    def full():
        rows = windows()
        return any(w["has-focus"] and w["app-id"] == trollie and [w["width"], w["height"]] == h.get("screen")
                   for w in rows), rows

    def apps():
        ids = [a["id"] for a in opener("list")["apps"]]
        want = ("firefox-esr.desktop", "org.gnome.Nautilus.desktop", "org.gnome.Terminal.desktop", settings)
        return {"listed": [a for a in want if a not in ids], "count": len(ids),
                "refused": [opener(x) for x in ("open /usr/bin/id", "open missing.desktop", "run id",
                                                f"open {settings} --help")],
                "reply": opener("open " + settings)}

    def menu():
        """By keyboard only: Super+Space, Alt+A for Apps, type a name, Enter."""
        person("pkill", "-u", str(UID), "-f", "gnome-control-center")
        until(lambda: (all(w["app-id"] != settings for w in windows()), 1), 20)
        serial("HX_TROLL_KEY:meta_l+spc")
        h["windows_ask"] = until(front(trollie, "Ask Trollie"), 40)
        time.sleep(3)
        serial("HX_TROLL_KEY:alt+a")
        time.sleep(12)
        serial("HX_TROLL_KEY:s e t t i n g s ret")
        return until(front(settings), 60)

    def after_kill():
        old = main_pid()
        kill_home()
        new = until(lambda: ((n := main_pid()) not in (0, old), n), 60)
        return {"old": old, "new": new, "live": until(live, 120)["live"]}

    def crash_loop():
        end = time.monotonic() + 170
        while show("troll-home.service", "ActiveState") != "failed" and time.monotonic() < end:
            if main_pid():
                kill_home()
            time.sleep(1)
        time.sleep(5)
        return {"state": show("troll-home.service", "ActiveState"),
                "notice": show("troll-home-stopped.service", "Result")
                if show("troll-home-stopped.service", "ExecMainStartTimestampMonotonic") not in ("", "0") else "not run",
                "shell": sh(f"pgrep -u {UID} -x gnome-shell")[1],
                "windows": [w for w in windows() if w["app-id"] == trollie]}

    def key():
        serial("HX_TROLL_KEY:meta_l+home")
        return until(full, 60)

    def look():
        rel = dict(r.split("=", 1) for r in Path("/etc/os-release").read_text().splitlines() if "=" in r)
        get = lambda *k: person("gsettings", "get", *k)
        return {"name": rel["PRETTY_NAME"].strip('"'), "id": rel["ID"],
                "wallpaper": get("org.gnome.desktop.background", "picture-uri"),
                "idle": get("org.gnome.desktop.session", "idle-delay"),
                "lock": get("org.gnome.desktop.screensaver", "lock-enabled")}

    step("state", lambda: until(live, 240))
    step("page", lambda: until(page, 180))
    step("screen", screen)
    step("windows", lambda: until(full, 60))
    step("net", net)
    step("token", token)
    step("look", look)
    step("open", apps)
    step("windows_app", lambda: until(front(settings), 60))
    step("windows_key", key)
    step("windows_menu", menu)
    step("windows_key2", key)
    step("after_kill", after_kill)
    step("windows_back", lambda: until(full, 60))
    step("crash_loop", crash_loop)
    step("windows_again", key)
    step("page_again", lambda: until(page, 180))
    h["journal"] = sh(f"journalctl -b --no-pager -o cat _UID={UID} | grep -iE 'troll|kiosk' | tail -12")[1]
    return h


def main():
    time.sleep(12)
    mark = "/home/trolltest/kept.txt"
    r = {"kept_from_last_start": os.path.exists(mark), "boot_id": open("/proc/sys/kernel/random/boot_id").read().strip()}
    sh(f"runuser -u trolltest -- sh -c 'date >> {mark}'; sync")
    r["net"] = sh("nmcli -t -f DEVICE,TYPE,STATE device; cat /etc/resolv.conf")
    r["web"] = sh("runuser -u trolltest -- curl -sS -o /dev/null -w '%{http_code}' https://deb.debian.org/debian/dists/trixie/InRelease")
    pid = sh("systemctl show -p MainPID --value hexgenie-coordinator.service")[1]
    r["core_web"] = sh(f"nsenter -t {pid} -n curl -sS -m 5 -o /dev/null https://deb.debian.org/")
    r["listeners"] = sh("ss -lntuH")
    r["root_write"] = sh("touch /usr/x")
    r["shell"] = sh("pgrep -a -x gnome-shell; loginctl list-sessions --no-legend; busctl --user -M trolltest@ list 2>/dev/null | grep -c org.gnome.Shell")
    r["disk"] = sh("lsblk -nro NAME,TRAN,PARTLABEL,MOUNTPOINTS; df -h / /state | cat")
    r["nvidia_files"] = sh("modinfo -F version nvidia; ls /lib/firmware/nvidia")
    r["nvidia_load"] = sh("modprobe nvidia; dmesg | grep -i nvidia | tail -4")
    r["home"] = home()
    r["storage"] = sh("lsblk -dnro TYPE \"$(findmnt -no SOURCE /state)\"; df -B1 --output=size /state | tail -1; "
                      "lsblk -dnro FSTYPE /dev/disk/by-partlabel/HEXGENIE_STATE; ls /boot/first-start 2>&1")
    # Filling the second slot is slow on purpose. Wait for it, then report how GRUB would choose next time.
    # It has ended only when it has an exit time: "inactive" alone also means it has not started yet.
    until(lambda: (sh("systemctl show -p ExecMainExitTimestampMonotonic --value troll-spare.service")[1] not in ("", "0"), 1), 1500)
    r["slots"] = sh("cat /proc/cmdline; grub-editenv /boot/grub/grubenv list; systemctl show -p Result --value troll-spare.service")
    r["failed"] = sh("systemctl --failed --no-legend --plain")
    r["extra_services"] = sh("systemctl list-units --no-legend --plain --state=active,activating hexgenie-sway.service systemd-networkd.service 'podman*'")
    r["firmware"] = sh("ls /lib/firmware/rtl_nic | grep 8125; ls /lib/firmware/mediatek | grep -i 7961")
    r["firefox"] = sh("firefox-esr --version")
    serial("HX_TROLL_PROOF:" + json.dumps(r))
    sh("rm -f /etc/hexgenie/never"); time.sleep(100)  # the host photographs the screen in this time
    # The host asks for this with a line in the virtual PC's own description. It breaks the desktop in slot A for good.
    if b"troll-break-a" in b"".join(p.read_bytes() for p in Path("/sys/firmware/dmi/entries").glob("11-*/raw")):
        serial("HX_TROLL_BROKE_A:" + json.dumps(sh("debugfs -w -R 'rm /usr/bin/gnome-shell' "
               "$(readlink -f /dev/disk/by-partlabel/HEXGENIE_ROOT_A); sync")))
    sh("systemctl poweroff")


if __name__ == "__main__":
    main()
