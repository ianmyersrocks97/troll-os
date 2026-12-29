#!/usr/bin/python3 -IB
"""Runs once at every start, before the start check (troll-health.py). A picture came: write that down. The NVIDIA driver
did not load, or no picture came: the next start uses the basic screen, and the desktop says why. If even the basic screen
draws nothing, the next start is the sealed safe screen.

  HX_GFX_<slot>=basic   this system copy starts without a graphics driver until the person switches back
  HX_NEXT=safe          one start with the safe screen
  HX_DRAWN=1            this start had a picture. GRUB makes it 0 before every start, so a driver that hangs is noticed too."""
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import troll_safe as safe

WHY = safe.STATE / "graphics.json"
UPDATE = safe.STATE / "update.json"
SAY = {
    "unsigned": "Secure Boot is on in this PC, and the NVIDIA driver is not signed with your own key yet. To do that, open Terminal, "
                "type  sudo troll-sign  and follow the steps. Until then the basic screen is used: the desktop works, games and "
                "graphics card work do not.",
    "driver": "The NVIDIA driver did not start, so the basic screen is used. The desktop works, games and graphics card work do not. "
              "You can try the graphics card again in Trollie, under Safety.",
    "dark": "The last start showed no picture, so the basic screen is used now. The desktop works, games and graphics card work do "
            "not. You can try the graphics card again in Trollie, under Safety.",
    "chosen": "You chose the basic screen in the start menu. The next start is a normal one.",
}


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


def decide(slot, drew, basic, card, driver, secure, fresh, person):
    """(changes for the start menu, why, restart now)."""
    if drew:
        if card and not driver and not basic:
            return [f"HX_GFX_{slot}=basic", "HX_DRAWN=1"], "unsigned" if secure else "driver", False
        return ["HX_DRAWN=1"], None, False
    if fresh:
        return [], None, False           # a new version that shows nothing goes back as a whole (troll-health.py)
    if basic:
        return ["HX_NEXT=safe"], "dark", not person
    # The start itself is not blamed: this copy is tried once more, without the graphics driver.
    return [f"HX_GFX_{slot}=basic", f"{slot}_TRY=0"], "unsigned" if card and not driver and secure else "dark", not person


def main():
    health, cmd, slot = safe.part("troll-health"), Path("/proc/cmdline").read_text(), safe.slot()
    drew = health.wait(health.shell_drawing, health.patience(120, time.monotonic()))
    basic, card, driver = "troll.graphics=basic" in cmd.split(), nvidia_card(), os.path.exists("/proc/driver/nvidia/version")
    update = safe.load(UPDATE)
    person = any(1000 <= int(u) < 60000 for u in os.listdir("/run/user") if u.isdigit())
    env, why, again = decide(slot, drew, basic, card, driver, secure_boot(), update.get("state") == "trying" and update.get("slot") == slot, person)
    said = safe.load(WHY)
    try:
        if env:
            safe.set_grub_env(*env)
        if why:
            safe.save(WHY, said := {"why": why, "slot": slot, "at": int(time.time())})
            safe.note("graphics-" + why, "graphics")
    except Exception as exc:             # nothing was changed, so starting again would only go round in circles
        print("the start menu could not be changed:", type(exc).__name__, flush=True)
        again = False
    now_basic = safe.grub_env().get(f"HX_GFX_{slot}") == "basic"
    if drew and (basic or now_basic):
        key = "chosen" if not now_basic else said.get("why", "dark") if said.get("slot") == slot else "dark"
        safe.notice("graphics", "Basic screen" if basic else "The next start uses the basic screen", SAY[key])
    safe.tell("HX_TROLL_GRAPHICS:" + json.dumps({"slot": slot, "drew": drew, "basic": basic, "nvidia_card": card, "driver": driver,
                                                 "changed": env, "why": why, "restarting": again}))
    if again:
        safe.run("systemctl", "reboot")


if __name__ == "__main__":
    main()
