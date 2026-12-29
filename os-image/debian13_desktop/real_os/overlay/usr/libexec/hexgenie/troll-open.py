#!/usr/bin/python3 -IB
"""Open one installed desktop app by its ID for Trollie. One request line on stdin, one JSON line back.

  list                      the installed apps: [{"id": "firefox-esr.desktop", "name": "Firefox ESR"}, ...]
  open firefox-esr.desktop  start it
  desk <line>               troll_desk.py: apps to get or remove, Windows drives, OBS scenes, the switch

Runs outside Trollie's sealed window, so the app gets the person's normal network. The only thing a caller chooses is
which installed entry: the command comes from the root-owned .desktop file, never from the request.
"""
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

FOLDERS = ("/usr/share/applications/", "/usr/local/share/applications/", "/var/lib/flatpak/exports/share/applications/")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,200}\.desktop")


def installed(infos, folders=FOLDERS, own=(), own_folders=()):
    """Shown entries from the system folders. A home folder entry could hold any command, so it is left out, except
    the ones Trollie installed herself: a name on the reviewed list (own), where that install puts it."""
    return {a.get_id(): a for a in infos if a.should_show() and ID.fullmatch(a.get_id() or "")
            and ((a.get_filename() or "").startswith(folders)
                 or a.get_id() in own and (a.get_filename() or "").startswith(tuple(own_folders)))
            and a.get_id() != "troll-home.desktop"}


def launch(path):
    # Start from the desktop session environment. Keep the service alive after gio hands off to the app.
    return subprocess.run(["systemd-run", "--user", "--service-type=exec", "--property=ExitType=cgroup",
                           "--collect", "--quiet", "--slice=app.slice",
                           "gio", "launch", path], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=40).returncode == 0


def answer(line, apps, launch=launch):
    if line == "list":
        rows = [{"id": i, "name": a.get_display_name()} for i, a in apps.items()]
        return {"ok": True, "apps": sorted(rows, key=lambda r: r["name"].casefold())}
    verb, _, app = line.partition(" ")
    if verb != "open" or app not in apps:
        return {"ok": False, "error": "not_installed"}
    try:
        return {"ok": True} if launch(apps[app].get_filename()) else {"ok": False, "error": "did_not_start"}
    except (OSError, subprocess.SubprocessError):
        return {"ok": False, "error": "did_not_start"}


def main():
    from gi.repository import Gio
    import troll_apps
    import troll_desk
    line = sys.stdin.readline(4096).rstrip("\n")
    if line.startswith("desk "):
        return troll_desk.answer(line[5:])
    if line == "list":
        try:
            troll_desk.log("used")  # a day on Troll OS, for the seven-day view
        except OSError:
            pass
    try:
        own = {troll_apps.desktop_id(a) for a in troll_apps.catalogue()["apps"]}
    except (OSError, ValueError, KeyError):
        own = set()
    return answer(line, installed(Gio.AppInfo.get_all(), own=own, own_folders=troll_apps.app_folders()))


if __name__ == "__main__":
    print(json.dumps(main()), flush=True)
