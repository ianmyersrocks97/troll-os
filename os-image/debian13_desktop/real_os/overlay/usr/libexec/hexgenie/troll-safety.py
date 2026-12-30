#!/usr/bin/python3 -IB
"""The door between Trollie's Safety page and the services behind it. One short program for each question (troll-safety.socket).

One line of JSON comes in, one goes out. Only the owner of this PC gets an answer, at the unlocked screen, and never from
inside remote help. What costs something asks for their password in the system's own window. No path and no command is
ever taken from the caller."""
import json
import os
import pwd
import re
import select
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import troll_safe as safe

NOW = safe.STATE / "backup" / "now"           # the wish for a backup. troll-backup.py renames it when it begins, and removes it when it is stored
MAX = 4096


class No(Exception):
    """Why not, in words for the person."""


RUN, SLICE, SELF = "systemd-run", "troll-ai.slice", os.path.abspath(__file__)
# The same walls as around this program (troll-safety@.service).
WALLS = [x for p in ("PrivateNetwork=yes", "RestrictAddressFamilies=AF_UNIX", "PrivateTmp=yes", "ProtectKernelModules=yes", "ProtectControlGroups=yes",
                     "LockPersonality=yes") for x in ("-p", p)]
ASKED = []                                    # the number of STOP when this question came (troll-stop.py). None: STOP was on, or nobody said


def still():
    """Asked right before anything begins or is written. STOP gets a new number when it is pressed and when it is cleared, so the
    number from the beginning says that nothing of that happened in between, for example at the password."""
    if safe.stopped():
        raise No("STOP is on. Clear STOP first.")
    if not ASKED:
        raise No("The STOP service does not answer, and without it I start nothing. Restart the PC and try again.")
    if not safe.no_stop_since(ASKED[0]):
        raise No(LATE)
    return ASKED[0]


LATE = "STOP was on in the meantime, so I did not start that. Try it again if you still want it."


def inside(*argv, timeout=1800, **kw):
    """(exit code, what it printed). Everything that works for longer or writes runs in troll-ai.slice, never in here: this program must
    live on under STOP. So STOP ends it, counts as finished only when it is gone, and nothing begins while STOP is on. This program
    only waits. The number goes along, for a question that slept through a whole STOP: see work()."""
    asked = still()
    got = safe.run(RUN, "--quiet", "--pipe", "--wait", "--collect", "--unit", f"troll-safety-work-{os.getpid()}-{time.monotonic_ns()}", "--slice", SLICE,
                   "-p", "Description=Troll OS Safety page, at work", "-p", f"RuntimeMaxSec={timeout}", *WALLS, SELF, "work", asked, *argv,
                   timeout=timeout + 30, stop=safe.stopped, **kw)
    if safe.stopped():
        raise No("STOP ended that. Look at this page again before you do anything else.")
    return got


def work(asked, *argv):
    """In troll-ai.slice. STOP gets a new number first and ends the slice after that, so whoever still sees the old number here is either
    ended with it or was asked for after it."""
    if not safe.no_stop_since(asked):
        print(json.dumps({"ok": False, "why": LATE}), flush=True)
        return 1
    if argv[0] == "write":
        return write(*argv[1:])
    os.execvp(argv[0], argv)


def write(what, version=""):
    """In the slice too: a wish that is written down is work that begins."""
    update, row = safe.part("troll-update"), {"ok": True}
    try:
        if what == "now":
            safe.troll_owner.write(NOW, "")
        else:
            update.alone(safe.save, update.APPROVED, {"version": version}, wait=0)
    except update.No as exc:
        row = {"ok": False, "why": str(exc)}
    print(json.dumps(row), flush=True)
    return 0


def tool(name, *args, **kw):
    """What one of our own programs answers in its last line."""
    return told(inside(str(safe.HERE / (name + ".py")), *args, **kw))


def told(got):
    code, text = got
    try:
        row = json.loads(text.splitlines()[-1])
    except (ValueError, IndexError):
        raise No("That did not finish, and I do not know how far it got. Look at the page again before you do anything else.") from None
    if code or row.get("ok") is not True:
        raise No(str(row.get("why") or "That did not work."))
    return row


def busy(unit):
    return safe.run("systemctl", "is-active", unit, timeout=10)[1] in ("active", "activating")


def go(unit):
    code, text = inside("systemctl", "start", "--no-block", unit, timeout=20)
    if code:
        if text.startswith("{"):
            told((code, text))                        # why not
        raise No("That could not be started.")


def sure(peer, action, **details):
    if not peer.is_owner_here(certain=True):
        raise No("I cannot tell for certain which login this window belongs to, so I do not ask for your password. If you are logged in twice, "
                 "also on a text screen or from another PC, log out of the other one. If this stays, restart the PC.")
    if not peer.password(action, **details):
        raise No("Not done: there was no yes with your password.")


def text(v, most=200):
    if not isinstance(v, str) or len(v) > most or not v.isprintable():
        raise No("That is not a proper choice.")
    return v


# ---- what the page shows -------------------------------------------------------------------------------------------
def state(peer=None, row=None):
    update, graphics, slot = safe.part("troll-update"), safe.part("troll-graphics"), safe.slot()
    tell_plain = safe.part("troll-evidence").tell_plain
    b, u, env = safe.load(safe.STATE / "backup-status.json"), safe.load(update.STATUS), safe.grub_env()
    on = update.switched_on()
    basic, now = env.get(f"HX_GFX_{slot}") == "basic", graphics.basic_now()
    paper, running = safe.load(safe.STATE / "backup/config.json").get("recovery") or {}, busy("troll-backup.service")
    stopped = safe.stopped()                              # also yes when the drive only did not say so in time
    said = safe.ask_stop("state") if stopped else {}      # what is certain about it. No answer: nothing is
    age = said.get("age")
    return {
        "stopped": stopped, "stop_confirmed": said.get("stopped") is True, "stop_complete": not stopped or said.get("complete") is True,
        "stop_durable": said.get("durable") is True, "stop_ended": said.get("ended") is True,
        "stop_back": type(age) is not int or core_back(age), "stop_late": type(age) is int and age >= safe.CORE_BACK,
        "backup": {**{k: b.get(k) for k in ("set_up", "drive", "last_stored", "last_complete", "last_try", "result", "last_test", "test", "skipped", "databases_not_checked")},
                   "databases": safe.load(safe.STATE / "backup/gaps.json").get("databases") or [],
                   "running": running, "queued": NOW.exists() or NOW.with_name("now.begun").exists() and not running, "waits_for": safe.busy(),
                   "key_name": paper.get("name") or "", "key_asked": paper.get("asked") or "", "key_confirmed": paper.get("confirmed") is True, "key_gen": paper.get("gen") or "", "key_removing": bool(paper.get("keep")),
                   "key_waiting": paper.get("waiting") is not False},
        "update": {"on": on, "why": None if on else update.OFF, "version": update.version_of(), "state": u.get("state"), "new": u.get("version"), "checked": safe.load(update.HOME / "checked.json").get("version"),
                   "problem": u.get("why") if u.get("state") == "failed" else None, "ready": update.FILE.exists()},
        "graphics": {"basic": basic or now, "settled": settled(slot, env), "why": graphics.text(safe.load(graphics.WHY).get("why") if basic else "chosen", now) if basic or now else None, "secure_boot": graphics.secure_boot(),
                     "signed": safe.part("troll-sign").covered()},
        "help": safe.part("troll-help").state(),
        "events": [tell_plain(r) for r in safe.notes()[-20:]][::-1],
    }


# ---- what the page can do ------------------------------------------------------------------------------------------
def backup_drives(peer, row):
    return {"drives": tool("troll-backup", "drives", timeout=120)["drives"]}


def backup_setup(peer, row):
    uuid, folder = text(row.get("uuid"), 64), text(row.get("folder", ""))
    drive = next((d for d in tool("troll-backup", "drives", timeout=120)["drives"] if d["uuid"] == uuid), None)
    if not drive:
        raise No("That drive is no longer connected.")
    sure(peer, "backup", drive=drive["name"] + (", folder " + folder if folder else ""))
    return shown(tool("troll-backup", "setup", uuid, folder, *(["--yes-windows"] if row.get("windows_yes") is True else [])))


def shown(got):
    return {"recovery_key": got["recovery_key"], "key_name": got["name"], "key_gen": got["gen"]}


def backup_newkey(peer, row):
    sure(peer, "backup", drive=str(safe.load(safe.STATE / "backup-status.json").get("drive")))
    return shown(tool("troll-backup", "newkey"))


def backup_written(peer, row):
    """The key, typed from the paper. That it opens the backup is the proof. Only now do older keys end and backups begin."""
    gen = text(row.get("gen"), 32)                       # which key the page was about. It can be an old page
    got = tool("troll-backup", "confirm", "--gen=" + gen, *(["--new"] if row.get("new") is True else []), input=text(row.get("key")) + "\n")
    say = f"Your recovery key is confirmed: {got.get('name') or 'the one you just typed'}. Keep that paper. " + (
        "The others could not be removed yet, that is done with the next backup." if got.get("removing") else "The others I replaced with it no longer work.")
    try:
        return {"say": say + " " + backup_now(peer, row)["say"]}
    except No as exc:
        return {"say": f"{say} The next backup waits: {exc}"}


def backup_now(peer, row):
    if not (safe.STATE / "backup/config.json").exists():
        raise No("Backups are not set up yet.")
    if (safe.load(safe.STATE / "backup/config.json").get("recovery") or {}).get("confirmed") is not True:
        raise No("First confirm that you have the recovery key on paper.")
    told(inside("write", "now", timeout=60))                                          # from here on it is meant to outlive a STOP: the backup itself waits for its end
    why = safe.busy()
    try:
        go("troll-backup.service")                       # nobody waits for it here, so nothing is said about it but this
    except No:
        why = "it could not start"
    return {"say": "A backup is queued. " + (f"It waits now, because {why}. I look again every hour." if why else "This page says when it runs and when it is done.")}


def update_file(uid):
    """The newest update file in the owner's own folders or on a drive they plugged in, opened with their rights, not root's."""
    who, best = pwd.getpwuid(uid), None
    os.setegid(who.pw_gid); os.seteuid(uid)
    try:
        for at in (Path(who.pw_dir), Path("/media", who.pw_name)):
            for p in at.glob("*/*.raucb"):
                try:
                    fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                except OSError:
                    continue
                when = os.fstat(fd).st_mtime
                if best and best[0] >= when:
                    os.close(fd)
                else:
                    if best:
                        os.close(best[1])
                    best = when, fd
    finally:
        os.seteuid(0); os.setegid(0)
    return best and best[1]


def update_check(peer, row):
    update = safe.part("troll-update")
    if not update.switched_on():
        raise No(update.OFF)
    fd = update_file(peer.uid)
    if fd is None:
        raise No("There is no update file. Save it in your Downloads folder, or plug in the drive it is on. Its name ends in .raucb .")
    try:
        return {"version": tool("troll-update", "check", "-", stdin=fd)["version"]}     # the opened file, never a name
    finally:
        os.close(fd)


def update_install(peer, row):
    update = safe.part("troll-update")
    if not update.switched_on() or not update.FILE.exists():
        raise No(update.OFF if not update.switched_on() else "Look for an update first.")
    version = safe.load(update.HOME / "checked.json").get("version")      # from the checked file, never from the caller
    sure(peer, "update", version=version)
    told(inside("write", "approve", version, timeout=60))
    go("troll-update.service")
    return {}


def settled(slot, env):
    """The start check is done with this start, so the start menu's choice for the next one no longer changes. A start that was not
    approved is settled too, or the person could never leave its screen."""
    return env.get(slot + "_TRY") != "1" or safe.run("systemctl", "show", "-P", "ActiveState", "troll-health.service")[1] == "failed"


def settle():
    if not settled(safe.slot(), safe.grub_env()):
        raise No("This start is still being checked. Try again in a few minutes.")


def graphics_card(peer, row):
    settle()
    copy = safe.part("troll-graphics").next_copy(safe.grub_env()) or safe.slot()
    safe.set_grub_env(f"HX_GFX_{copy}=")
    safe.notice("graphics")
    return {"say": f"The next start (system copy {copy}) tries the graphics card again. If it shows no picture, the basic screen comes back by itself."}


def graphics_basic(peer, row):
    settle()
    safe.set_grub_env(f"HX_GFX_{safe.part('troll-graphics').next_copy(safe.grub_env()) or safe.slot()}=basic")
    return {"say": "The next start uses the basic screen."}


def safe_screen(peer, row):
    safe.set_grub_env("HX_NEXT=safe")
    return {"say": "The next start is the safe screen, once."}


def help_on(peer, row):
    helper = safe.part("troll-help")
    try:
        helper.may_start(peer.uid, row.get("hours"))
    except helper.No as exc:
        raise No(str(exc)) from None
    sure(peer, "help", hours=row["hours"])
    return {"until": tool("troll-help", "begin", peer.uid, int(row["hours"]), still(), timeout=120)["until"]}


def help_off(peer, row):
    helper = safe.part("troll-help")
    try:
        helper.off()
    except helper.No as exc:
        raise No(str(exc)) from None
    return {}


UNSURE = "I could not confirm that STOP is saved, so a restart could lose it. If you restart, look here first, before you start any work."
HELD = []                                      # the open line to the STOP service while a yes lasts


def clear_stop(peer, row, word="permit"):
    """The owner's yes, with their password, for the STOP that is on now. The STOP itself is cleared by Trollie with the AI core
    while main() holds this open. Switching STOP on never comes through here."""
    was, review = safe.ask_stop("state"), row.get("review") or "none"
    if not isinstance(review, str) or not re.fullmatch("none|[0-9a-f]{32}", review):       # what the core will ask for (native_stop.py). "none" is no review
        raise No("That is not a proper choice.")
    off = was.get("stopped") is False and word == "permit"      # it was cleared without the AI core, and now the core is back with the STOP it remembers
    if not was.get("stopped") and not off:
        raise No("STOP is not on." if was else "The STOP service does not answer, so STOP cannot be cleared now. " + UNSURE)
    if word == "free" and was.get("complete") and not (type(was.get("age")) is int and was["age"] >= safe.CORE_BACK):
        raise No("The AI gets three minutes after STOP to come back. Until then clear STOP in Trollie, or wait and try again here.")
    if not off and not was.get("complete"):
        raise No("STOP is not finished yet, so it cannot be cleared. Wait a moment. " + ("If this stays, restart the PC. STOP is saved and is still on then." if was.get("durable") is True else UNSURE))
    sure(peer, "stop")
    got, line = safe.ask_stop(f"{word} {was.get('id')} {peer.session}" + (f" {review}" if word == "permit" else ""), keep=True)
    if got.get("ok") is True and word == "permit":
        HELD.append(line)
        return {"off": True} if off else {}
    line.close()
    if not got:
        raise No("The STOP service did not answer. Look here again to see whether STOP is still on.")
    if got.get("ok") is not True:
        raise No("STOP stays on. It was pressed again in the meantime" + (", or its mark could not be taken off the drive. Try again. If this stays, restart the PC." if word == "free" else "."))
    return {"say": "STOP is off. Downloads, models and backups can work again. The AI itself stays stopped: when it comes back, clear STOP in Trollie once more."}


def clear_alone(peer, row):
    """The same yes when the core does not come back, or cannot clear its own STOP. No broken core keeps the owner in STOP."""
    return clear_stop(peer, row, "free")


def core_back(age):
    """It answers. Later on it must also have lived for a minute: one that begins and dies every few seconds is not back."""
    try:
        code, row = safe.core("GET", "/api/health")
    except (OSError, ValueError):
        return False
    return code == 200 and row.get("ok") is True and (age < safe.CORE_BACK or safe.older(safe.part("troll-stop").CORE_GROUP, safe.now() - 60))


def hold(peer, line, stop, seconds=180):
    """The yes ends with the window that asked, with a locked screen or another session in front, and after three minutes. "cleared": it was used."""
    end = safe.now() + seconds
    while safe.now() < end:
        ready = select.select([line, stop], [], [], 0.3)[0]
        if stop in ready:
            if stop.recv(16) == b"cleared\n":
                line.sendall(b"cleared\n")
            return
        if line in ready or not peer.is_owner_here(certain=True):
            return


CAN = {"clear-stop": clear_stop, "clear-stop-alone": clear_alone, "state": state, "backup-drives": backup_drives, "backup-setup": backup_setup, "backup-newkey": backup_newkey, "backup-written": backup_written,
       "backup-now": backup_now, "update-check": update_check, "update-install": update_install, "graphics-card": graphics_card,
       "graphics-basic": graphics_basic, "safe-screen": safe_screen, "help-on": help_on, "help-off": help_off}


def answer(peer, line):
    try:
        row = json.loads(line)
        do = CAN.get(row.get("do")) if isinstance(row, dict) and isinstance(row.get("do"), str) else None
        if not peer.is_owner_here():
            raise No("Only the owner of this PC can do that, at its own unlocked screen.")
        if not do:
            raise No("I do not know that.")
        said = {} if do in (state, clear_stop, clear_alone) else safe.ask_stop("state")           # before the password: that can take minutes
        ASKED[:] = [said.get("id") if said.get("stopped") is False else None] if said.get("id") else []
        return {"ok": True, **do(peer, row)}
    except No as exc:
        return {"ok": False, "why": str(exc)}
    except Exception as exc:              # the page says it in one sentence, the log has the name of the error
        print("failed:", type(exc).__name__, exc, file=sys.stderr)
        return {"ok": False, "why": f"That stopped with an error ({type(exc).__name__})."}


def main():
    if sys.argv[1:2] == ["work"]:
        return work(*sys.argv[2:])
    line = socket.socket(fileno=os.dup(0))
    line.settimeout(5)
    try:
        peer = safe.Peer(line)
    except OSError:
        return
    got = b""
    while b"\n" not in got and len(got) <= MAX:
        try:
            more = line.recv(MAX)
        except OSError:
            return
        if not more:
            return
        got += more
    reply = answer(peer, got.partition(b"\n")[0] if len(got) <= MAX else b"{}")
    line.settimeout(10)
    line.sendall(json.dumps(reply).encode() + b"\n")
    if HELD:
        hold(peer, line, HELD[0])


if __name__ == "__main__":
    sys.exit(main())
