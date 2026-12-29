#!/usr/bin/python3 -IB
"""Virtual-machine test only. Runs the proofs of the added lanes, each on its own, when build.py asks for one of these words:
troll-lanes-one (pictures, camera, models), troll-lanes-two (apps, Offline Switch, drives, OBS; ends offline), troll-lanes-three (after a restart)."""
import importlib.util
import json
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("troll_proof", HERE / "troll-proof.py")
tp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tp)


def run(argv, mark, seconds):
    """Exit code, the proof's own verdict line, and what it said last. A time limit is a failure: code is then "time"."""
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=seconds)
        code, out = p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired as exc:
        code, out = "time", (exc.stdout or b"").decode("utf8", "replace")
    lines = [x for x in out.splitlines() if x.startswith(mark)]
    return {"code": code, "says": json.loads(lines[-1][len(mark):]) if lines else None, "tail": "" if lines else out[-1500:]}


def pictures():
    """Trollie's window and each page behind its buttons, opened by keyboard only. Each time: the page before the key, the page
    after it, and which window had the keyboard then. A key that did nothing leaves "ask" standing."""
    seen, is_ = {}, lambda name: lambda: ((now := tp.page_of_trollie()) == name, now)
    for name, key in (("ask", None), ("apps", "alt+a"), ("models", "alt+m"), ("safety", "alt+s"), ("camera", "alt+c")):
        tp.serial("HX_TROLL_KEY:meta_l+spc")
        tp.until(tp.front("troll-home.desktop", "Ask Trollie"), 40)
        row = seen[name] = {"before": tp.until(is_("ask"), 20)}
        time.sleep(3)
        if key:
            tp.serial("HX_TROLL_KEY:" + key)
        row["page"] = tp.until(is_(name), 20)
        time.sleep(12)
        row["windows"] = tp.until(tp.front("troll-home.desktop", "Ask Trollie"), 10)
        tp.serial("HX_TROLL_SHOT:page-" + name)
        time.sleep(6)
        tp.serial("HX_TROLL_KEY:esc")
        row["closed"] = tp.until(is_(None), 20) is None
        time.sleep(3)
    return seen


def main(r):
    words, test = tp.wanted(), str(HERE)
    if b"troll-lanes-one" in words:
        tp.until(tp.live, 240)
        r["pictures"] = pictures()
        # The camera page needs the person's own screen and sound, so it runs inside their session.
        r["senses"] = run([*tp.AS, "systemd-run", "--user", "--wait", "--pipe", "--collect", "-q", "python3", "-B", test + "/troll-senses-proof.py"], "HX_SENSES:", 1000)
        r["models"] = run([test + "/troll-models-proof.py"], "HX_TROLL_MODELS_PROOF:", 1200)
    elif b"troll-lanes-two" in words:
        gap = ["python3", "-B", test + "/gap-apps-proof.py"]
        r["apps"] = run(gap + (["--allow-download"] if b"troll-download" in words else []), "HX_GAP_APPS:", 5400)
        r["left_offline"] = run(gap + ["leave-offline"], "HX_GAP_APPS:", 300)
    else:
        r["after_restart"] = run(["python3", "-B", test + "/gap-apps-proof.py", "after-restart"], "HX_GAP_APPS:", 900)
