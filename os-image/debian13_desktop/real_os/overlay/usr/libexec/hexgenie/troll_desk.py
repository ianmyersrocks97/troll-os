"""Trollie's everyday requests: apps, Windows drives, OBS scenes and the move from Windows.

match()  turns typed or spoken words into one line. Pure, used inside Trollie's sealed window.
answer() runs a line outside that window (through troll-open.socket, as the person) and returns what to say,
with buttons. Nothing that changes something happens without a button press.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import troll_apps
import troll_obs

NET_STATE = "/run/troll-net/state"
WAKE = re.compile(r"^(?:(?:hey|yo),? )?(?:trollie,? )?(?:(?:can|could|would) you )?(?:please )?")
TAIL = re.compile(r"(?: please| for me| now)?[.?!]*$")
REASONS = ("An app is missing", "A camera, microphone or screen", "A game", "Something crashed or froze", "Something else")


def match(request, names=()):
    """One desk line, or None when the request is not one. names: installed apps as {name: desktop id}."""
    said = " ".join(request.split())
    low = said.casefold().replace("’", "'")
    low = WAKE.sub("", low)
    text = TAIL.sub("", low)
    note = re.match(r"(?:why )?i (?:went|had to go|am going) back (?:to|on) windows\b(?: (?:because|since|for))?[ :,-]*(.*)", low)
    if note:
        return ("note " + note[1].strip(" .!?")).strip()
    fixed = (
        ("apps", r"(?:get|install|add) (?:an?|some|new) apps?|(?:what|which) apps can i (?:get|install)|get apps?"),
        ("windows", r"(?:open|show|show me) (?:my )?windows (?:files?|drives?|disks?)|copy (?:a file |files? )?from windows"),
        ("progress", r"(?:show )?(?:my )?(?:switch|seven[- ]day|7[- ]day) progress|how is my (?:week|switch)(?: going)?"
                     r"(?: on troll os)?|(?:show )?(?:my )?fix list"),
        ("net", r"am i (?:online|offline)|are (?:you|we) (?:online|offline)|is (?:the )?ai private"),
        ("offline on", r"go offline|(?:turn |switch )?(?:the )?offline (?:switch |mode )?on|(?:turn|switch) on offline(?: mode| switch)?"),
        ("offline off", r"go (?:back )?online|(?:turn |switch )?(?:the )?offline (?:switch |mode )?off|(?:turn|switch) off offline(?: mode| switch)?"),
        ("obs", r"(?:import|bring (?:over|in)|copy) (?:my )?obs scenes(?: (?:over )?from windows)?"),
    )
    for line, pattern in fixed:
        if re.fullmatch(pattern, text):
            return line
    verb = re.fullmatch(r"(get|install|remove|uninstall|close|quit|open|launch|start|switch to|go to) (?:the |my )?(.+)", text)
    if not verb:
        return None
    what = verb[2].removesuffix(" app")
    listed = next((a["id"] for a in _catalogue_names() if what in a["names"]), None)
    here = next((i for n, i in dict(names).items() if n.casefold() == what), None)
    if verb[1] in ("get", "install"):
        return "info " + listed if listed else None
    if verb[1] in ("remove", "uninstall"):
        return "remove-ask " + listed if listed else None
    if verb[1] in ("close", "quit"):
        return "close " + here if here else None
    if here:
        return "find " + what
    return "info " + listed if listed else None


def _catalogue_names(share=None):
    try:
        rows = troll_apps.catalogue(share or troll_apps.SHARE)["apps"]
    except (OSError, ValueError, KeyError):
        return []
    return [{"id": a["id"], "names": {a["name"].casefold(), a["id"], *a["aliases"]}} for a in rows]


def switch_state(path=NET_STATE):
    """What the Offline Switch's own service last made true: "online", "offline" or None when it is not running."""
    try:
        word = Path(path).read_text("ascii").strip()
    except OSError:
        return None
    return word if word in ("online", "offline") else None


def net_words(state, network):
    if state is None:
        return "The Offline Switch is not running, so I cannot promise what is cut off."
    if state == "offline":
        return "Offline. Nothing on this PC can reach the network. AI is private."
    return ("Online." if network else "The Offline Switch is off, but there is no network.") + " AI is private."


def say(text, *choices):
    return {"ok": True, "say": text, "choices": [list(c) for c in choices]}


# ---- the move from Windows ----------------------------------------------------------------------------------------

def log_path():
    return Path.home() / ".local/share/troll-os/switch.jsonl"


def log_rows(path=None):
    rows = []
    try:
        for line in (path or log_path()).read_text("utf-8").splitlines():
            try:
                row = json.loads(line)
                date.fromisoformat(row["day"])
                rows.append(row)
            except (ValueError, KeyError, TypeError):
                continue  # a line cut by a power cut
    except OSError:
        pass
    return rows


def log(kind, why="", path=None, today=None):
    path, day = path or log_path(), (today or date.today()).isoformat()
    if kind == "used" and any(r["kind"] == "used" and r["day"] == day for r in log_rows(path)):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write("\n" + json.dumps({"day": day, "kind": kind, "why": why[:500]}, ensure_ascii=False))
        f.flush()
        os.fsync(f.fileno())


def progress(rows, today=None):
    today = today or date.today()
    last_back = max((r["day"] for r in rows if r["kind"] == "back"), default="")
    good = len({r["day"] for r in rows if r["kind"] == "used" and r["day"] > last_back})
    lines = [f"{min(good, 7)} of 7 days on Troll OS" + (" since you last went back." if last_back else ".")]
    for n in range(6, -1, -1):
        day = (today - timedelta(n)).isoformat()
        on = [r for r in rows if r["day"] == day]
        backs = [r.get("why") or "no reason given" for r in on if r["kind"] == "back"]
        lines.append(f"{day}: " + ("went back: " + "; ".join(backs) if backs else "on Troll OS" if on else "no record"))
    fixes = [r["why"] for r in rows if r["kind"] == "back" and r.get("why")]
    if fixes:
        lines.append("Fix list:\n" + "\n".join("- " + w for w in dict.fromkeys(reversed(fixes))))
    lines.append("Troll OS never changes which system starts first. That stays your choice.")
    return "\n".join(lines)


# ---- Windows drives ----------------------------------------------------------------------------------------------

def volumes(tree):
    """Windows partitions in lsblk's JSON: (device, label, size, mountpoint or None, locked). Small recovery ones left out."""
    found = []

    def walk(node, unlocked_from=False):
        kind = (node.get("fstype") or "").casefold()
        mount = next((m for m in node.get("mountpoints") or [] if m), None)
        kids = node.get("children") or []
        size = int(node.get("size") or 0)
        if kind == "ntfs" and size >= 2 << 30:
            found.append((node["path"], node.get("label") or node["path"].rsplit("/", 1)[1], size, mount, False))
        elif kind == "bitlocker" and not kids:
            found.append((node["path"], node.get("label") or "BitLocker drive", size, None, True))
        for child in kids:
            walk(child)

    for node in tree.get("blockdevices") or []:
        walk(node)
    return found


def lsblk():
    got = subprocess.run(["lsblk", "--json", "--bytes", "-o", "PATH,FSTYPE,LABEL,SIZE,MOUNTPOINTS"],
                         capture_output=True, text=True, timeout=20, check=True)
    return volumes(json.loads(got.stdout))


def start(argv):
    """A window or a long job of its own, outliving this one request. Named units can be asked about."""
    return subprocess.run(["systemd-run", "--user", "--collect", "--quiet", *argv], stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30).returncode == 0


def mounts():
    return [m for _, _, _, m, _ in lsblk() if m]


def windows_reply(rows):
    if not rows:
        return say("I see no Windows drive on this PC.")
    text = ["Your Windows drives. Troll OS can only read them; nothing on them can change."]
    choices = []
    for dev, label, size, mount, locked in rows:
        gb = f"{size / 1e9:.0f} GB"
        if locked:
            text.append(f"{label} ({gb}) is locked with BitLocker. Open Files, click it and type your recovery key. "
                        "Leave “remember” off unless you want it kept.")
            choices.append(("Open Files", "files"))
        else:
            text.append(f"{label} ({gb}).")
            choices.append((f"Open {label}", "drive " + dev))
    text.append("To keep a file here: right-click it, choose Open With, then Copy to Troll OS.")
    return say("\n".join(text), *dict.fromkeys(choices))


def open_drive(dev, rows):
    row = next((r for r in rows if r[0] == dev and not r[4]), None)
    if not row:
        return say("That drive is not there any more.")
    mount = row[3]
    if not mount:
        got = subprocess.run(["udisksctl", "mount", "-b", dev, "-o", "ro"], stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, timeout=40)
        mount = next((r[3] for r in lsblk() if r[0] == dev), None)
        if not mount:
            return say("Troll OS could not open it: " + (got.stderr.strip()[-200:] or "no reason given")
                       + "\nYou can also click it in Files.", ("Open Files", "files"))
    start(["gio", "open", mount])
    return say(f"Opened {row[1]} in Files, read-only.")


# ---- one line in, one answer out ---------------------------------------------------------------------------------

def close_app(desktop):
    """The desktop extension sees the flag and asks that app's windows to close, so it can still ask about unsaved work."""
    folder = os.path.join(os.environ["XDG_RUNTIME_DIR"], "troll-home")
    with tempfile.NamedTemporaryFile(dir=folder, prefix="close-" + desktop + "-"):
        pass


def installing(app_id):
    return subprocess.run(["systemctl", "--user", "is-active", "--quiet", f"troll-install-{app_id}.service"], timeout=20).returncode == 0


def install_state(app_id):
    try:
        row = json.loads(troll_apps.state_file(app_id).read_text("utf-8"))
    except (OSError, ValueError):
        return None
    if row.get("state") == "installing" and not installing(app_id):
        row = {"state": "failed", "why": "it was interrupted"}
    return row


def app_answer(verb, app_id, share):
    e = troll_apps.entry(app_id, share)
    if not e:
        return say("That app is not on the list.")
    have = app_id in troll_apps.installed(share)
    state = install_state(app_id)
    still = f"{e['name']} is still installing. I will tell you when it is done."
    if state and state["state"] == "installing":
        return say(still)
    if verb == "info":
        if have:
            extra = [] if e["kind"] == "builtin" else [(f"Remove {e['name']}", "remove-ask " + app_id)]
            return say(troll_apps.describe(e) + "\nIt is on this PC.", *extra)
        text = troll_apps.describe(e)
        if state and state["state"] == "failed":
            text += "\nThe last try did not work: " + state["why"][-200:]
        if e["kind"] in ("flatpak", "appimage"):
            return say(text + "\nInstall it?", (f"Yes, install {e['name']}", "install " + app_id))
        return say(text, *([("Open its download page", "page " + app_id)] if e["kind"] == "site" else []))
    if verb == "install":
        why = troll_apps.can_install(e, troll_apps.core_stopped, switch_state() == "offline")
        if why:
            return say(why)
        if not start([f"--unit=troll-install-{app_id}", str(Path(__file__).with_name("troll_apps.py")), "install", app_id]):
            if installing(app_id):               # asked twice at once: the first one is at it
                return say(still)
            troll_apps.note(app_id, "failed", "it did not start")
            return say("The install did not start.")
        return say(f"Installing {e['name']}. I will tell you when it is done. Super+Escape stops it.")
    if verb == "remove-ask":
        if not have or e["kind"] == "builtin":
            return say(f"{e['name']} was not installed by Trollie.")
        return say(f"Remove {e['name']}? Your files and its settings stay.", (f"Yes, remove {e['name']}", "remove " + app_id))
    if verb == "remove":
        try:
            troll_apps.remove(e)
        except (troll_apps.Refused, OSError, subprocess.SubprocessError) as exc:
            return say("It was not removed: " + str(exc)[-200:])
        troll_apps.state_file(app_id).unlink(missing_ok=True)
        return say(f"{e['name']} is removed.")
    if verb == "page" and e["kind"] == "site":
        start(["gio", "open", e["official"]])
        return say("Opened its page in the browser.")
    return say("I cannot do that with this app.")


def answer(line, share=None):
    share = share or troll_apps.SHARE
    verb, _, arg = line.partition(" ")
    try:
        if verb == "apps":
            have = set(troll_apps.installed(share))
            rows = troll_apps.catalogue(share)["apps"]
            text = "Apps I can get or tell you about:\n" + "\n".join(
                f"{a['name']}: {a['linux']}" + (", on this PC" if a["id"] in have else "") for a in rows)
            return say(text, *[(a["name"], "info " + a["id"]) for a in rows])
        if verb in ("info", "install", "remove-ask", "remove", "page"):
            return app_answer(verb, arg, share)
        if verb == "close" and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,200}\.desktop", arg):
            close_app(arg)
            return say("Asked it to close. If it has unsaved work, it asks you first.")
        if verb == "windows":
            return windows_reply(lsblk())
        if verb == "drive":
            return open_drive(arg, lsblk())
        if verb == "files":
            start(["nautilus", "--new-window", "other-locations:///"])
            return say("Opened Files.")
        if verb == "obs":
            return say(troll_obs.bring(mounts()))
        if verb == "note":
            if not arg:
                return say("What sent you back to Windows? Choose one, or say “I went back to Windows because …”.",
                           *[(r, "note " + r) for r in REASONS])
            log("back", arg)
            return say("Written down on your fix list. It stays on this PC.", ("Show my 7 days", "progress"))
        if verb == "progress":
            return say(progress(log_rows()))
        if verb == "net":
            from gi.repository import Gio
            return say(net_words(switch_state(), Gio.NetworkMonitor.get_default().get_network_available()))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        return say("That did not work: " + type(exc).__name__ + ". Nothing was changed.")
    return {"ok": False, "error": "unknown"}
