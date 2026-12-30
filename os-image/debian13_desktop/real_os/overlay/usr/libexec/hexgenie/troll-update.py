#!/usr/bin/python3 -IB
"""New versions of Troll OS, from a file that is signed with the release key. The new version goes into the other system copy
while this one keeps running. It is used at the next start, and if it does not start properly the PC goes back by itself.

  troll-update.py check FILE    (- is a file that is open already) is it a real, newer version for this PC? Copies it to a place only root can change
  troll-update.py install       (troll-update.service) put the checked version into the other copy
  troll-update.py result        (troll-update-result.service) after a start: did the new version work?

Updates are off while /etc/rauc/system.conf names no certificate, and that is so in every version without a release key."""
import configparser
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import troll_safe as safe

HOME = safe.STATE / "update"
FILE = HOME / "new.raucb"
APPROVED = HOME / "approved.json"              # the version the owner said yes to. Nothing else is installed
STATUS = safe.STATE / "update.json"
CONF = Path("/etc/rauc/system.conf")
OFF = ("Updates are switched off in this version of Troll OS. There is no release key yet that could prove an update really comes from "
       "MOM Inc., so this PC accepts none. Your files and apps are not affected.")
VERSION = re.compile(r"20\d{10}")


class No(Exception):
    """Why there is no update, in words for the person."""


def config(conf=CONF):
    c = configparser.ConfigParser(interpolation=None, strict=True)
    c.read_string(Path(conf).read_text("utf-8"))
    return c


def switched_on(conf=CONF):
    """A certificate is named, and it is there. Anything else is off."""
    try:
        path = config(conf)["keyring"]["path"]
    except (OSError, KeyError, configparser.Error):
        return False
    return (Path(conf).parent / path).is_file()


def version_of(root="/"):
    try:
        found = re.search(r'(?m)^IMAGE_VERSION="?(\d+)"?$', Path(root, "usr/lib/os-release").read_text("utf-8"))
    except OSError:
        found = None
    return found[1] if found and VERSION.fullmatch(found[1]) else "0"


def judge(info, mine, compatible):
    """The version in a file whose signature rauc has already checked, or No."""
    if info.get("compatible") != compatible:
        raise No("This update is not made for this PC.")
    new = str(info.get("version", ""))
    if not VERSION.fullmatch(new):
        raise No("This update has no proper version number.")
    if new == mine:
        raise No("This version is already running.")
    if new < mine:
        raise No("This is an older version than the one you have. Older versions are not installed, because they lack later repairs.")
    return new


def check(source, home=HOME, conf=CONF, mine=None, rauc=("rauc",)):
    """The file is copied first and judged afterwards, so what was judged is what gets installed."""
    if not switched_on(conf):
        raise No(OFF)
    home.mkdir(mode=0o700, exist_ok=True); os.chmod(home, 0o700)
    (home / "new.part").unlink(missing_ok=True)       # of a check that STOP or a power cut ended
    try:
        with open(source if isinstance(source, int) else os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
            size = os.fstat(f.fileno()).st_size
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode) or not size:
                raise No("That is not an update file.")
            if shutil.disk_usage(home).free < size + (2 << 30):
                raise No("There is not enough free space on this PC for the update.")
            with (home / "new.part").open("wb") as g:
                shutil.copyfileobj(f, g, 4 << 20)
                g.flush(); os.fsync(g.fileno())
        code, text = safe.run(*rauc, "--conf", conf, "info", "--output-format=json", home / "new.part", timeout=900)
        if code:
            raise No("This file is not a genuine Troll OS update, or it is damaged. Nothing was installed.")
        new = judge(json.loads(text[text.index("{"):]), version_of() if mine is None else mine, config(conf)["system"]["compatible"])
        os.replace(home / "new.part", home / "new.raucb")
        safe.save(home / "checked.json", {"version": new})
    except (OSError, ValueError) as exc:
        raise No(f"The update file could not be read ({type(exc).__name__}).") from None
    finally:
        (home / "new.part").unlink(missing_ok=True)
    return new


def say(state, **more):
    row = {**safe.load(STATUS), "state": state, **more}
    safe.save(STATUS, row)
    safe.tell("HX_TROLL_UPDATE:" + json.dumps(row))
    return row


def kernels(root):
    """The one kernel in a system copy that also has its start-up files."""
    found = [p.name[8:] for p in Path(root, "boot").glob("vmlinuz-*") if Path(root, "boot", "initrd.img-" + p.name[8:]).is_file()]
    if len(found) != 1 or not re.fullmatch(r"[A-Za-z0-9.+_~-]{1,80}", found[0]):
        raise No("The new version is not complete. Nothing changed: this PC keeps the version it has.")
    return found[0]


def install():
    if not switched_on():
        raise No(OFF)
    spare, slot = safe.part("troll-spare"), safe.slot()
    other = {"A": "B", "B": "A"}[slot]
    dev = spare.other_slot(slot, os.stat("/").st_dev)
    spare.one_drive([os.stat("/").st_dev, os.stat("/boot").st_dev, os.stat(dev).st_rdev])
    if safe.run("systemctl", "stop", "troll-spare.service", timeout=120)[0]:       # it fills the same copy
        raise No("The other system copy is still in use. Nothing was installed. Try again later.")
    code, text = safe.run("rauc", "info", "--output-format=json", FILE, timeout=900)
    if code:
        raise No("The update file is damaged. Nothing was installed.")
    new = judge(json.loads(text[text.index("{"):]), version_of(), config()["system"]["compatible"])
    if new != safe.load(APPROVED).get("version"):
        raise No("This is not the version you said yes to. Nothing was installed. Look for the update again.")
    say("installing", slot=other, version=new, was=version_of())
    safe.set_grub_env(other + "_OK=0")                                              # half a copy is never started
    safe.INSTALLING.touch()                                                         # RAUC writes outside troll-ai.slice. STOP looks for this
    if subprocess.run(["rauc", "install", str(FILE)], timeout=7200, stdin=subprocess.DEVNULL).returncode:
        raise No("The update could not be installed. This PC keeps the version it has.")   # RAUC may still be at it, so the note stays
    safe.INSTALLING.unlink(missing_ok=True)
    safe.set_grub_env(other + "_OK=0")                                              # not yet: it is looked at first
    with tempfile.TemporaryDirectory(dir="/run") as at:
        if safe.run("mount", "-t", "ext4", "-o", "ro,nosuid,nodev,noexec", dev, at)[0]:
            raise No("The new version could not be opened. This PC keeps the version it has.")
        try:
            if version_of(at) != new:
                raise No("The new version is not what the file said. This PC keeps the version it has.")
            row = {"slot": other, "version": new, "kernel": kernels(at)}
            signed = safe.part("troll-sign").covered(at)
        finally:
            safe.run("umount", at)
    FILE.unlink(missing_ok=True); APPROVED.unlink(missing_ok=True)
    if signed:
        return activate(row)
    say("needs-signing", **row)
    safe.notice("update", "One more step for the new version", "Its NVIDIA driver is new, so it needs your signature. Open Terminal and type  sudo troll-sign . Until then this version keeps running.")


def activate(row):
    """From now on the next start is the new version. What the start menu held against the old one is not held against this one."""
    other = row["slot"]
    safe.set_grub_env(f"HX_KVER_{other}={row['kernel']}", f"HX_KVER_{safe.slot()}={os.uname().release}", *safe.part("troll-spare").forgotten(other))
    if safe.run("rauc", "status", "mark-active", "other", timeout=60)[0]:
        raise No("The new version could not be chosen for the next start. This PC keeps the version it has.")
    safe.set_grub_env(other + "_TRY=0")
    say("trying", slot=other, version=row["version"], kernel=row["kernel"])
    safe.notice("update", "The new version is ready", "It is used from the next start. If it does not work, the PC goes back to this version by itself.")


def outcome(row, slot, good, env):
    """After a start. (what is true now, changes for the start menu)"""
    if row.get("state") == "installing":          # the power went, or STOP ended it
        return "interrupted", []
    if row.get("state") != "trying":
        return None, []
    new, old = row["slot"], {"A": "B", "B": "A"}[row["slot"]]
    if slot == new:
        return ("done", []) if good else (None, [])            # not good: troll-health.py is about to go back
    if env.get(new + "_TRY") == "0":
        return None, []                                        # not started yet
    return "undone", [f"{new}_OK=0", f"ORDER={old} {new}"]     # it was tried: never again. troll-spare.py fills the copy anew


def result():
    row, slot = safe.load(STATUS), safe.slot()
    good = safe.run("systemctl", "show", "-P", "Result", "troll-health.service")[1] == "success" and safe.run(
        "systemctl", "show", "-P", "ExecMainStatus", "troll-health.service")[1] == "0"
    now, env = outcome(row, slot, good, safe.grub_env())
    if env:
        safe.set_grub_env(*env)
        safe.run("systemctl", "start", "--no-block", "troll-spare.service")
    if now is None:
        return
    say(now)
    safe.note("update-" + now, "update")
    if now == "done":
        safe.notice("update", "Troll OS is up to date", "The new version works. The old one stays ready in case it is ever needed.")
    else:
        safe.notice("update", "The update was not kept", "The new version did not start properly, so the PC went back to the version before. Your files are as they were."
                    if now == "undone" else "The update was interrupted. This PC keeps the version it has. You can try again.")


def alone(job, *args, wait=30):
    """One job with updates at a time: a file is never changed while it is being installed, and what an install is doing is never
    taken for one that was cut off."""
    try:
        with safe.only_one("update", wait):
            return job(*args)
    except safe.InUse:
        raise No("An update is being looked at or installed right now. Try again when that is done.") from None


def main(argv):
    try:
        if argv[:1] == ["check"] and len(argv) == 2:
            print(json.dumps({"ok": True, "version": alone(check, 0 if argv[1] == "-" else argv[1])}))
        elif argv == ["install"]:
            try:
                alone(install)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:       # never left at "installing"
                print(type(exc).__name__, exc, flush=True)
                raise No("The update could not be installed. This PC keeps the version it has.") from None
        elif argv == ["result"]:
            alone(result)
        else:
            print(__doc__)
            return 2
        return 0
    except No as exc:
        if argv == ["install"]:
            say("failed", why=str(exc))
            safe.note("update-failed", "update")
            safe.notice("update", "No update was installed", str(exc))
        print(json.dumps({"ok": False, "why": str(exc)}))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
