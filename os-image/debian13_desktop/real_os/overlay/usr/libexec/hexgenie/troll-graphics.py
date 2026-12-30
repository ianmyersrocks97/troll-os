#!/usr/bin/python3 -IB
"""Runs once at every start, before the start check (troll-health.py). A picture came: write that down. The NVIDIA driver
did not load, or no picture came: the next start uses the basic screen, and the desktop says why. If even the basic screen
draws nothing, the next start is the sealed safe screen, and after that the rescue screen, which is text and waits.

The basic and the safe screen use no graphics driver. Debian's kernel then has no screen device at all, only the picture the
firmware set up (/dev/fb0), and Wayland cannot use that. An X server can, so those two draw through one. No other start does.

  due                   right before the desktop: from now on a picture is expected. On the basic screen it also lets GDM use X.

  HX_GFX_<slot>=basic   this system copy starts without a graphics driver until the person switches back
  HX_NEXT=safe, rescue  one start with that screen
  HX_DRAWN              how far this start got, for the next one: early (initramfs), 0 (due), 1 (there was a picture).
                        GRUB counts what hangs or crashes, this program what stays dark (grub.cfg)."""
import fcntl
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import troll_safe as safe

WHY = safe.STATE / "graphics.json"
UPDATE = safe.STATE / "update.json"
BASIC = Path("/usr/share/troll-os/basic")
# The way back comes first: a notification shows one line until it is opened. These words are also on the Safety page, and in a
# normal start they are about the next one.
BACK = "To go back: Trollie, Safety, Try the graphics card again. "
SAY = {
    "unsigned": "To go back: open Terminal, type  sudo troll-sign  and follow the steps. Secure Boot is on in this PC, and the NVIDIA driver is not "
                "signed with your own key yet.",
    "driver": BACK + "The NVIDIA driver did not start.",
    "dark": BACK + "The last start showed no picture. If that comes again, this screen comes back by itself.",
    "either": BACK + "You chose this screen, or a start ended before there was a picture. If the PC only lost power, nothing is broken. If a start "
              "stays dark, this screen comes back by itself.",
    "chosen": "The next start is a normal one. You chose this screen in the start menu.",
}
# Only said while it is so: with troll.graphics=basic on the kernel line (the units, and _tuning_wait in the AI core).
NOW = (" The desktop works, but slower, and games and graphics card work do not. On this screen other programs could press keys for you, so local AI "
       "models, model downloads, self-tuning and HIVE reviews are off. Speech to text still works.")


def text(why, now):
    """The whole message. now: this start is on the basic screen. The Safety page shows the same words, because a notification is cut."""
    return (SAY.get(why, "") + (NOW if now else "")).strip() or None


def basic_now():
    return "troll.graphics=basic" in Path("/proc/cmdline").read_text().split()


LAST = """

  TROLL OS HAS NO PICTURE TO SHOW

  {what} did not work in this start, and the start menu's memory could not be changed, so the PC does not try again by itself.
  Your files are fine. Restart the PC and choose  Rescue  in the start menu, then  Repair the start .

"""


def nvidia_card(sys_pci=Path("/sys/bus/pci/devices")):
    for d in sys_pci.glob("*"):
        try:
            if (d / "vendor").read_text().strip() == "0x10de" and (d / "class").read_text().startswith("0x03"):
                return True
        except OSError:
            continue
    return False


def secure_boot(efi=Path("/sys/firmware/efi")):
    """True, False, or None when this PC did not start the UEFI way."""
    try:
        return (efi / "efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c").read_bytes()[4] == 1
    except (OSError, IndexError):
        return None if not efi.is_dir() else False


def decide(slot, drew, basic, card, driver, secure, fresh, person, last=False):
    """(changes for the start menu, why, restart now). fresh: a new version on trial, and the old one can start.
    person: somebody is logged in by hand. last: this is the safe screen."""
    if drew:
        fine = ["HX_DRAWN=1", f"HX_PRE_{slot}="]
        if card and not driver and not basic:
            return [f"HX_GFX_{slot}=basic", *fine], "unsigned" if secure else "driver", False
        return fine, None, False
    if last:
        return ["HX_NEXT=rescue"], "dark", not person
    if fresh:
        return [], None, False           # a new version that shows nothing goes back as a whole (troll-health.py)
    if basic:
        return ["HX_NEXT=safe"], "dark", not person
    # The start itself is not blamed: this copy is tried once more, without the graphics driver.
    return [f"HX_GFX_{slot}=basic", f"{slot}_TRY=0"], "unsigned" if card and not driver and secure else "dark", not person


def next_copy(env):
    """The copy that the start menu takes next (grub.cfg)."""
    order = [*env.get("ORDER", "").split(), "A", "B"]
    may = [s for s in order if s in ("A", "B") and env.get(s + "_OK") == "1" and env.get("HX_PRE_" + s) != "xxx"]
    return next((s for s in may if env.get(s + "_TRY") == "0"), may[0] if may else None)


def due(basic, run=Path("/run")):
    """Written down first: a driver that hangs from here on is a fault of the screen."""
    try:
        safe.set_grub_env("HX_DRAWN=0")
    except Exception as exc:
        print("the start menu's memory could not be changed:", type(exc).__name__, flush=True)
    if basic:
        to = run / "systemd/user/troll-home.service.d/basic.conf"
        to.parent.mkdir(parents=True, exist_ok=True)
        to.write_bytes((BASIC / "troll-home.conf").read_bytes())
        for key, value in (("XorgEnable", "true"), ("WaylandEnable", "false")):
            code, text = safe.run("/usr/libexec/gdm-runtime-config", "set", "daemon", key, value)
            if code:
                print("GDM did not take", key, text, flush=True)


def last_words(what):
    """Nothing draws and nothing can be written down. At least not a black screen: the text console, with what to do."""
    safe.run("systemctl", "stop", "display-manager.service", "hexgenie-sway.service", timeout=60)
    with open("/dev/tty1", "w") as tty:
        tty.write(LAST.format(what=what))
        tty.flush()
        fcntl.ioctl(tty, 0x5606, 1)          # VT_ACTIVATE: bring this console to the front


def main():
    cmd = Path("/proc/cmdline").read_text().split()
    basic, last = "troll.graphics=basic" in cmd, "systemd.wants=hexgenie-sway.service" in cmd
    if sys.argv[1:] == ["due"]:
        return due(basic and not last)
    health, slot = safe.part("troll-health"), safe.slot()
    seen = health.picture(health.safe_shown if last else health.shell_shown, health.patience(120, time.monotonic()) + health.LASTS)
    card, driver = nvidia_card(), os.path.exists("/proc/driver/nvidia/version")
    update = safe.load(UPDATE)
    # Who logged in at the login screen has seen it, whatever the check says. The automatic login saw nothing and has no open work.
    person = None if seen == "yes" else health.people()
    seen = "yes" if person == "screen" else seen
    drew, dark = seen == "yes", seen == "unknown"
    try:
        safe.save(health.PICTURE, {"picture": seen})
    except Exception as exc:             # then troll-health.py looks for itself
        print("what was seen could not be written down:", type(exc).__name__, flush=True)
    try:
        fresh = update.get("state") == "trying" and update.get("slot") == slot and health.other_ready(slot, safe.grub_env())
    except Exception:
        fresh = False
    env, why, again = decide(slot, drew, basic, card, driver, secure_boot(), fresh, person, last)
    if dark:                             # no monitor, or a text console in front. That says nothing about this copy or its driver
        env, why, again = ["HX_DRAWN="], None, False       # its try is given back by troll-health.py, when the rest works
    said = safe.load(WHY)
    if env:
        try:
            safe.set_grub_env(*env)
        except Exception as exc:         # nothing was changed, so starting again would only go round in circles
            print("the start menu could not be changed:", type(exc).__name__, flush=True)
            again = False
            if not drew and not person and not dark:
                last_words("The safe screen" if last else "The basic screen" if basic else "The normal screen")
    try:
        if why:
            safe.save(WHY, said := {"why": why, "slot": slot, "at": int(time.time())})
            safe.note("graphics-" + why, "graphics")
        elif drew and not basic:
            WHY.unlink(missing_ok=True)      # an old reason would explain the next basic screen wrongly
    except Exception as exc:             # only the explanation is lost
        print("why could not be written down:", type(exc).__name__, flush=True)
    try:
        now_basic = safe.grub_env().get(f"HX_GFX_{slot}") == "basic"
    except Exception:                    # the start menu's memory is damaged. The person still gets the words
        now_basic = basic
    if drew and not last and (basic or now_basic):
        key = "chosen" if not now_basic else said.get("why") if said.get("slot") == slot and said.get("why") in SAY else "either"
        if key == "either" and said.get("why") != key:
            try:
                safe.save(WHY, {"why": key, "slot": slot, "at": int(time.time())})      # for the Safety page
            except Exception as exc:
                print("why could not be written down:", type(exc).__name__, flush=True)
        safe.notice("graphics", "Basic screen" if basic else "The next start uses the basic screen", text(key, basic))
    safe.tell("HX_TROLL_GRAPHICS:" + json.dumps({"slot": slot, "drew": drew, "basic": basic, "safe": last, "no_screen_on": dark, "connectors": health.connectors(), "nvidia_card": card, "driver": driver,
                                                 "changed": env, "why": why, "restarting": again}))
    if again:
        safe.run("systemctl", "reboot")


if __name__ == "__main__":
    main()
