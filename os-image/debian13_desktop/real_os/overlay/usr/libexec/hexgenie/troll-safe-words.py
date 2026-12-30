#!/usr/bin/python3 -IB
"""The lines above the safe screen (troll-safe-words.service). Two stay until the person closes them. A third is there for as long
as any mark of STOP is, because the page below cannot show the STOP of the keys. It only looks at the marks and changes nothing."""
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
# "on" needs the STOP service's own mark. Every other mark can be there while work still runs. Whether a mark survives a restart
# cannot be seen from here (the service says so itself when it could not save it), so nothing is promised about that.
STOP = {"on": "STOP is on. To turn it off: start the PC normally, sign in, and clear STOP in Trollie.",
        "pressed": "STOP was pressed. I cannot confirm yet that all AI work has stopped.",
        "unknown": "I cannot check STOP. To stop AI work, press Super and Escape."}


def look(marks, own, said):
    """Adds what each mark says. One that is not there says nothing, one that cannot be looked at is not known."""
    for path in marks:
        try:
            os.lstat(path)
            said.append("on" if path == own else "pressed")
        except FileNotFoundError:
            continue
        except OSError:
            said.append("unknown")


def stop(marks=safe.MARKS, own=safe.LATCH, wait=2):
    """In a thread, because a broken drive can hold up whoever looks. The marks in memory come first, so they are known by then."""
    said = []
    t = threading.Thread(target=look, args=(sorted(marks, key=lambda p: not str(p).startswith("/run/")), own, said), daemon=True)
    t.start(); t.join(wait)
    if t.is_alive():
        said.append("unknown")
    return next((s for s in STOP if s in said), "off")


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
