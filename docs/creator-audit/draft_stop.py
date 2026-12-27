"""Observe a synthetic native HIVE draft after STOP. Private disposable proof only."""
from hashlib import sha256
import os
from pathlib import Path
import runpy
import sys
import time
import traceback
from types import SimpleNamespace


# Deliberately fixed data. No user text, Enter, click, approval, STOP release or submission.
SAMPLE = "sample"
OFFSETS = (0, 1, 4, 8, 12)
HELPERS = {"20ffc3c33120a8d2a78e917b0f17c32114643980b604dfc02a4f368cc97debb3"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def dialog(snap):
    require(snap.get("ok") is True and snap.get("live") is True and "intent" in snap, "Missing native status")
    d = snap["intent"]
    if d is None:
        return {"open": False}
    require(isinstance(d, dict) and type(d.get("length")) is int and d["length"] >= 0, "Invalid entry")
    keys = ("ready", "editing", "busy", "review", "approve_focused")
    require(all(type(d.get(k)) is bool for k in keys) and "task_id" in d, "Missing controls")
    return {"open": True, "length": d["length"], "has_task": bool(d["task_id"]), **{k: d[k] for k in keys}}


def editing(d, expected):
    return (d["open"] is True and d["length"] == expected and d["ready"] and d["editing"]
            and not (d["busy"] or d["review"] or d["approve_focused"] or d["has_task"]))


def measure(client, g, helper_digest, clock=time.monotonic, sleep=time.sleep):
    require(g.safe_trial(), "Private overlay required")

    def native():
        return dialog(client.ping())

    def check_stop(latched):
        state = client.snapshot_jobs_stop()
        require(state.get("http") == 200 and type(state.get("task_ids")) is list
                and state.get("stop_file") is latched and state.get("stop_latched") is latched,
                "STOP paths disagree")
        return state["task_ids"]

    tasks = check_stop(False)
    require(not native()["open"], "Existing dialog")
    initial = g.snapshot()
    require(initial["uds"] is True and initial["windows"] == 1 and initial["status"].get("loaded")
            and len(initial["kiosk"]) == 1 and initial["sway"] == initial["coordinator"] == "active",
            "Missing kiosk")
    g.emit("ready", helper=helper_digest, marker=False, latched=False, count=len(tasks),
           kiosk=initial["kiosk"], windows=initial["windows"], uds=True)
    keys = client.WaylandKeys()
    try:
        sleep(1.5)
        require(g.safe_trial() and not native()["open"] and check_stop(False) == tasks, "State changed")
        keys.press(["super", "space"])
        require(g.wait_for(lambda: editing(native(), 0), 18), "No empty, focused entry")
        for i, ch in enumerate(SAMPLE):
            require(g.safe_trial() and editing(native(), i) and check_stop(False) == tasks, "Lost focus or state")
            keys.press([ch])
            require(g.wait_for(lambda: editing(native(), i + 1), 4), "Keystroke not observed")
        before = native()
        require(g.safe_trial() and editing(before, len(SAMPLE)) and check_stop(False) == tasks, "Draft unavailable")
        g.emit("draft", field=before, count=len(tasks), latched=False, marker=False)
        start = clock()
        keys.press(["super", "esc"])

        def latched():
            snap = client.snapshot_jobs_stop()
            return snap.get("http") == 200 and snap.get("stop_file") is True and snap.get("stop_latched") is True

        require(g.wait_for(latched, 15), "No dual STOP")
        origin = clock()
        g.emit("stopped", elapsed=round(origin-start, 3), latched=True, marker=True,
               same_tasks=check_stop(True) == tasks)
        for target in OFFSETS:
            sleep(max(0, origin + target - clock()))
            require(g.safe_trial(), "Proof changed")
            field = native()
            require(check_stop(True) == tasks, "Task state changed")
            g.emit("sample", target=target, elapsed=round(clock()-origin, 3), field=field,
                   marker=True, latched=True, same_tasks=True)
        last = g.snapshot()
        require(check_stop(True) == tasks and last["uds"] is True and last["windows"] > 0
                and last["kiosk"] == initial["kiosk"] and last["sway_pid"] == initial["sway_pid"]
                and last["coordinator_pid"] == initial["coordinator_pid"], "Lost desktop, work or STOP")
        g.emit("settled", marker=True, latched=True, same_tasks=True, uds=True,
               kiosk=last["kiosk"], windows=last["windows"], same_services=True)
    finally:
        keys.close()
    g.emit("finished")


def exercise(g):
    require(g.safe_trial(), "Private proof required")
    src = g.LIB / "test" / "h1a_kiosk_gates.py"
    require(src.is_file() and src.resolve() == src, "Unexpected proof client")
    digest = sha256(src.read_bytes()).hexdigest()
    require(digest in HELPERS, "Unreviewed proof client")
    gate = runpy.run_path(str(src))
    client = SimpleNamespace(**{k:gate[k] for k in ("WaylandKeys", "ping", "snapshot_jobs_stop")})
    require(g.wait_for(lambda: g.ready() and g.kiosk_state().get("loaded") and client.ping().get("live"), 100),
            "Kiosk not ready")
    measure(client, g, digest)


if __name__=="__main__":
    root=Path("/run/credentials/hx-creator-audit.service")
    if (sys.platform!="linux" or os.geteuid()!=0 or os.environ.get("CREDENTIALS_DIRECTORY")!=str(root)
            or Path(__file__)!=root/"hx.recovery" or not (root/"hx.guest").is_file()):
        raise SystemExit("Guest proof required")
    g=SimpleNamespace(**runpy.run_path(str(root/"hx.guest")))
    if not g.safe_trial():
        raise SystemExit("Refusing non-proof environment")
    try:
        exercise(g)
    except Exception as exc:
        g.emit("lab_error",error=type(exc).__name__,line=traceback.extract_tb(exc.__traceback__)[-1].lineno)
    finally:
        if g.safe_trial():
            g.command("systemctl","--no-block","poweroff")
