#!/usr/bin/python3 -IB
"""The lines above the safe screen (troll-safe-words.service). Two stay until the person closes them. A third is there for as long
as STOP is on, because the page below cannot show the STOP of the keys. It only looks at the marks and changes nothing."""
import os
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import troll_safe as safe

AT = "/run/troll-screen"
LINES = ("To leave: press the PC's power button once, then start the PC again. If it stays dark then, wait: this screen comes back.",
         "Safe screen: you chose it, or the other screens showed nothing. It is slow. Local AI models and model downloads are off.")
STOP = {"on": "STOP is on. All AI work ends and stays off. To turn STOP off: start the PC normally, sign in, and clear STOP in Trollie.",
        "unknown": "I cannot check whether STOP is on, so do not count on it. The STOP keys, Super and Escape together, still work."}


def look(marks):
    """on: one of the marks is there. unknown: none was seen, but not all could be looked at."""
    said = "off"
    for path in marks:
        try:
            os.lstat(path)
            return "on"
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError:
            said = "unknown"
    return said


def stop(marks=safe.MARKS, wait=2):
    """In a thread, because a broken drive can hold up whoever looks. The marks in memory come first."""
    said = []
    threading.Thread(target=lambda: said.append(look(sorted(marks, key=lambda p: not str(p).startswith("/run/")))), daemon=True).start()
    end = time.monotonic() + wait
    while not said and time.monotonic() < end:
        time.sleep(0.05)
    return said[0] if said else "unknown"


def line(text, kind="warning"):
    return subprocess.Popen(["/usr/bin/swaynag", "--layer", "overlay", "--type", kind, "--dismiss-button", "OK", "--message", text], stdin=subprocess.DEVNULL)


def screen():
    """Sway's own socket, once it is there."""
    names = [n for n in os.listdir(AT) if n.startswith("wayland-") and not n.endswith(".lock")]
    return max((os.path.join(AT, n) for n in names), key=os.path.getmtime, default=None)


def main():
    while not (at := screen()):
        time.sleep(0.5)
    os.environ["WAYLAND_DISPLAY"] = at
    up = {text: line(text) for text in LINES}
    shown, bar = "off", None
    while True:
        for text, p in list(up.items()):
            if p.poll() is not None:
                del up[text]
                if p.returncode:                    # Sway was not ready. Closed by the person: 0
                    up[text] = line(text)
        now = stop()
        if now != shown or now != "off" and bar.poll() is not None:       # closed by hand while STOP is on: it comes back
            if bar:
                bar.kill(); bar.wait()
            shown, bar = now, line(STOP[now], "error") if now != "off" else None
        time.sleep(1)


if __name__ == "__main__":
    main()
