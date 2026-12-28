"""Focus 17 Wave 2 coordinator integration tests (wave2-integration.md section 2.6; acceptance names).

Every test runs against the real create_app. Barriers hold work inside worker threads (analysis, store writes) or
hold a request body through a raw ASGI call, so a stop, kill or profile change can land at a chosen point.
"""
from __future__ import annotations

import asyncio
import importlib
import importlib.util
import inspect
import json
import os
import re
import sqlite3
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable

import pytest
from fastapi.testclient import TestClient

from scaffold.coordinator import routes_f17_avatar, routes_f17_motion, routes_f17_teach
from scaffold.coordinator.f17_http import F17Gates, MOTION_CLOSED_DETAIL, PROFILE_CHANGED_DETAIL
from scaffold.coordinator.test_focus16_coordinator import _make_client
from scaffold.learning.teach_studio import TeachStore
from scaffold.v4_governance.needs_you_and_sensors import SensorContract

ROOT = Path(__file__).resolve().parents[2]
GENESIS = ROOT / "scaffold/interface/genesis"
FIXTURE = GENESIS / "fixtures/focus17-contract.json"
BRIEF_CONTRACT = Path("D:/hive-work/focus17-briefs/focus17-contract.json")
CONTRACT = json.loads(FIXTURE.read_text("utf-8"))
TOK = "f17-w2-tok"
U = {"X-HG-Token": TOK}

TOGGLE, KILL = "/api/v4/sensors/toggle", "/api/v4/sensors/kill"
DETECT, REPS = "/api/f17/motion/gestures/detect", "/api/f17/motion/reps/count"
M_STATUS = "/api/f17/motion/status"
ADD, REVIEW, DUE, EXPORT = ("/api/f17/teach/cards/add", "/api/f17/teach/cards/review", "/api/f17/teach/cards/due",
                            "/api/f17/teach/cards/export")
HANDS = {"frames": [{"t": 0.0, "hands": []}, {"t": 0.1, "hands": []}, {"t": 0.2, "hands": []}]}
POSE = {"mode": "squat", "frames": [{"t": i / 15, "pose": [[0.5, 0.5, 0.9]] * 33} for i in range(6)]}
CARD = {"deck": "maths", "front": "slope of 2*x+1", "back": "2", "tags": ["lines"]}
CLOSED = {"detail": MOTION_CLOSED_DETAIL}

# HIVE-298 / B11 denylist: kept in this test only (wave2-integration.md section 2.6, item 11).
DENYLIST = {"mediapipe", "deepface", "fer", "hsemotion", "insightface", "face_recognition", "dlib", "facenet_pytorch", "feat",
            "cv2", "torch", "ultralytics", "tensorflow", "onnxruntime"}
PRODUCT_MODULES = ["scaffold.harmonia_channels.motion_session", "scaffold.harmonia_channels.avatar_puppet",
                   "scaffold.learning.teach_studio", "scaffold.sandbox.runner", "scaffold.coordinator.f17_http",
                   "scaffold.coordinator.routes_f17_motion", "scaffold.coordinator.routes_f17_avatar",
                   "scaffold.coordinator.routes_f17_teach"]
F17_SOURCES = [ROOT / ("scaffold/" + m.split(".", 1)[1].replace(".", "/") + ".py") for m in PRODUCT_MODULES] + [
    GENESIS / "focus17-panels.mjs", GENESIS / "glyph-avatar.mjs"]


# ---------------------------------------------------------------- helpers
@contextmanager
def app_client(path: Path, *, lifespan: bool = True):
    """create_app through the Focus 16 helper; 5xx come back as responses, not exceptions."""
    base, _ws = _make_client(path, TOK)
    c = TestClient(base.app, raise_server_exceptions=False)
    if lifespan:
        with c:
            yield c
    else:
        yield c


def gates_of(c: TestClient) -> F17Gates:
    return c.app.state.f17_gates


def camera(c: TestClient, on: bool, kind: str = "camera") -> Any:
    return c.post(TOGGLE, json={"kind": kind, "enabled": on}, headers=U)


def store_camera(c: TestClient) -> bool:
    r = c.get("/api/v4/sensors", headers=U)
    assert r.status_code == 200, r.text
    return r.json()["sensors"]["camera"]["enabled"]


def analysis_open(c: TestClient) -> bool:
    return c.get(M_STATUS, headers=U).json()["camera"]["analysis_open"]


def clear_stop(c: TestClient) -> None:
    assert c.post("/api/system/clear-stop", json={}, headers=U).status_code == 200


def two_profiles(c: TestClient) -> tuple[str, str]:
    a = c.get("/api/profiles", headers=U).json()["active_profile"]["id"]
    r = c.post("/api/profiles", json={"name": "Second", "kind": "adult"}, headers=U)
    assert r.status_code == 200, r.text
    return a, r.json()["profile"]["id"]


def switch(c: TestClient, pid: str) -> None:
    r = c.post("/api/profiles/switch", json={"profile_id": pid}, headers=U)
    assert r.status_code == 200, r.text


def rows(db: Path) -> list[tuple]:
    if not db.exists():
        return []
    with sqlite3.connect(db) as conn:
        try:
            return conn.execute("SELECT profile_id, id, front FROM f17_srs_card ORDER BY profile_id, id").fetchall()
        except sqlite3.OperationalError:
            return []


def background(fn: Callable[[], Any]) -> tuple[threading.Thread, dict[str, Any]]:
    out: dict[str, Any] = {}

    def run() -> None:
        try:
            out["r"] = fn()
        except BaseException as exc:  # noqa: BLE001 - surfaced by the joining test
            out["exc"] = exc
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t, out


def joined(t: threading.Thread, out: dict[str, Any], timeout: float = 30) -> Any:
    t.join(timeout)
    assert not t.is_alive(), "background request did not finish"
    if "exc" in out:
        raise out["exc"]
    return out["r"]


def wait_until(pred: Callable[[], bool], timeout: float = 10) -> None:
    end = time.monotonic() + timeout
    while not pred():
        assert time.monotonic() < end, "condition never became true"
        time.sleep(0.01)


class Barrier:
    """Hold the next matching call to a wrapped function inside its worker thread until release()."""

    def __init__(self) -> None:
        self.entered, self.gate = threading.Event(), threading.Event()
        self.armed: Callable[..., bool] | None = None

    def arm(self, pred: Callable[..., bool] = lambda *a, **k: True) -> "Barrier":
        self.entered, self.gate = threading.Event(), threading.Event()
        self.armed = pred
        return self

    def release(self) -> None:
        self.gate.set()

    def wrap(self, fn: Callable[..., Any]) -> Callable[..., Any]:
        def held(*a: Any, **k: Any) -> Any:
            pred = self.armed
            if pred is not None and pred(*a, **k):
                self.armed = None
                self.entered.set()
                assert self.gate.wait(30), "barrier never released"
            return fn(*a, **k)
        held.__wrapped__ = fn  # type: ignore[attr-defined]
        return held


def hold_reps(monkeypatch) -> Barrier:
    b = Barrier()
    monkeypatch.setattr(routes_f17_motion, "count_reps", b.wrap(routes_f17_motion.count_reps))
    return b


class StoreSpy:
    """Class-level spy on the sensor store: optional barrier, injected failures, and a record of whether any write
    ran while the profile (gate) lock was held by the writing thread."""

    def __init__(self, monkeypatch) -> None:
        self.barrier = Barrier()
        self.fail: Callable[[tuple], bool] | None = None
        self.lock: Any = None
        self.under_lock: list[tuple] = []
        self.calls: list[tuple] = []
        orig_set, orig_kill, orig_status = SensorContract.set_sensor, SensorContract.kill_switch, SensorContract.status
        spy = self

        def before(call: tuple) -> None:
            spy.calls.append(call)
            if call[0] != "status" and spy.lock is not None and spy.lock._is_owned():
                spy.under_lock.append(call)
            if spy.fail is not None and spy.fail(call):
                raise OSError("injected sensor store failure")

        def set_sensor(self_, kind, *a, **k):
            before(("set", kind, k.get("enabled")))
            return spy.barrier.wrap(orig_set)(self_, kind, *a, **k)

        def kill_switch(self_, *a, **k):
            before(("kill",))
            return spy.barrier.wrap(orig_kill)(self_, *a, **k)

        def status(self_, *a, **k):
            before(("status",))
            return spy.barrier.wrap(orig_status)(self_, *a, **k)
        monkeypatch.setattr(SensorContract, "set_sensor", set_sensor)
        monkeypatch.setattr(SensorContract, "kill_switch", kill_switch)
        monkeypatch.setattr(SensorContract, "status", status)

    def attach(self, c: TestClient) -> "StoreSpy":
        self.lock = gates_of(c)._lock
        return self


def asgi(app: Any, method: str, path: str, body: bytes = b"", *, hold: threading.Event | None = None,
         entered: threading.Event | None = None, headers: dict[str, str] | None = None) -> tuple[int, Any]:
    """One raw ASGI request on its own event loop. With hold, the body is delivered only after hold is set,
    so the handler has passed every statement before its first body await."""
    sent: list[dict[str, Any]] = []
    delivered = {"done": False}

    async def receive() -> dict[str, Any]:
        if delivered["done"]:
            await asyncio.sleep(3600)
        if entered is not None:
            entered.set()
        if hold is not None:
            assert await asyncio.to_thread(hold.wait, 30), "held body never released"
        delivered["done"] = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    hdrs = [(b"x-hg-token", TOK.encode()), (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
            (b"host", b"127.0.0.1")]
    for k, v in (headers or {}).items():
        hdrs.append((k.lower().encode(), v.encode()))
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
             "path": path, "raw_path": path.encode(), "root_path": "", "query_string": b"", "client": ("127.0.0.1", 50000),
             "server": ("127.0.0.1", 80), "headers": hdrs}
    asyncio.run(app(scope, receive, send))
    status = next(m["status"] for m in sent if m["type"] == "http.response.start")
    payload = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return status, json.loads(payload)


def ladder(c: TestClient, held: tuple[threading.Thread, dict], *, latched: bool, guest: bool) -> None:
    """The held request gets 409; a fresh one gets 423 while STOP is latched, 403 in guest, 409 once both clear."""
    assert gates_of(c).motion_open is False
    r = joined(*held)
    assert (r.status_code, r.json()) == (409, CLOSED)
    fresh = lambda: c.post(REPS, json=POSE, headers=U)  # noqa: E731
    if latched:
        assert fresh().status_code == 423
        clear_stop(c)
    if guest:
        assert fresh().status_code == 403
        assert c.post("/api/profiles/guest/exit", headers=U).status_code == 200
    assert (fresh().status_code, fresh().json()) == (409, CLOSED)


@contextmanager
def read_only(path: Path):
    os.chmod(path, stat.S_IREAD)
    try:
        yield
    finally:
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE)


# ================================================================= 1
def test_contract_parity_all_routes():
    """Every contract example's request is built (request / path / query / request_helpers only), validated
    against its route body and cap, executed against create_app with the state it needs, and its exact status
    and body required (VERIFY's replay and scorer: evals/focus17_motion_teach/f17check.py)."""
    from evals.focus17_motion_teach import contract_check as cc
    from evals.focus17_motion_teach import f17check as f

    assert FIXTURE.read_bytes() == BRIEF_CONTRACT.read_bytes(), "fixture differs from the frozen brief contract"
    cases = list(f.example_cases())
    assert len(cases) == sum(len(r["examples"]) for r in CONTRACT["routes"].values()) == 39
    failed = []
    for case in cases:
        ok, why = f.check_completion(case, f.run_case(case))
        if not ok:
            failed.append((case["id"], why))
    assert failed == []
    # sources are refused when missing, unknown, foreign or doubled
    detect = {"method": "POST", "path": DETECT, "expect": {"status": 200}}
    for bad in ({}, {"request_from": "no_such_helper"}, {"request": HANDS, "request_from": "thumbs_up_hold_16"}):
        with pytest.raises(ValueError):
            f.encode_request({**detect, **bad})
    with pytest.raises(ValueError):
        f.encode_request({"method": "POST", "path": REPS, "request_from": "thumbs_up_hold_16", "expect": {"status": 200}})
    # the {"wrong": false} negative control is rejected by the request validator
    with pytest.raises(Exception):
        cc.validate({"wrong": False}, CONTRACT["routes"]["POST /api/f17/motion/gestures/detect"]["body"], CONTRACT["types"])
    # one_confirm (thumbs_up_hold_16) gives t 0.6 through the real route
    one = next(c for c in cases if c["id"] == "f17MotionDetect-one_confirm")
    out = f.run_case(one)
    assert out["steps"][-1]["body"]["gestures"] == [{"gesture": "confirm", "t": 0.6}]


test_generated_request_exact_parity = test_contract_parity_all_routes  # r3 I22: W2 keeps both names


# ================================================================= 2
STOP_PATHS = ["global_stop", "harmonia_stop", "voice_stop", "barge_in", "sensor_kill", "camera_off", "profile_switch",
              "guest_enter", "shutdown"]  # profile_switch and guest_enter are the two halves of "profile/guest changes"


@pytest.mark.parametrize("path", STOP_PATHS)
def test_stop_paths_close_motion_first(tmp_path, monkeypatch, path):
    hold = hold_reps(monkeypatch)
    if path == "shutdown":  # never send a request after shutdown: check motion_open only
        with app_client(tmp_path) as c:
            assert camera(c, True).status_code == 200 and gates_of(c).motion_open is True
            os.chmod(tmp_path / "state" / "v4_sensors.json", stat.S_IREAD)
        os.chmod(tmp_path / "state" / "v4_sensors.json", stat.S_IREAD | stat.S_IWRITE)
        assert gates_of(c).motion_open is False and gates_of(c).last_close_reason == "shutdown"
        return
    with app_client(tmp_path) as c:
        _a, b = two_profiles(c)
        assert camera(c, True).status_code == 200 and gates_of(c).motion_open is True
        hold.arm()
        held = background(lambda: c.post(REPS, json=POSE, headers=U))
        assert hold.entered.wait(15)
        sensors = tmp_path / "state" / "v4_sensors.json"
        with read_only(sensors):  # the store cannot be written: the gate must still close first
            r = {
                "global_stop": lambda: c.post("/api/stop", headers=U),
                "harmonia_stop": lambda: c.post("/api/harmonia/override", json={"kind": "stop"}, headers=U),
                "voice_stop": lambda: c.post("/api/voice/command", json={"text": "stop", "from_voice": False}, headers=U),
                "barge_in": lambda: c.post("/api/voice/barge-in", json={}, headers=U),
                "sensor_kill": lambda: c.post(KILL, json={"reason": "w2"}, headers=U),
                "camera_off": lambda: camera(c, False),
                "profile_switch": lambda: c.post("/api/profiles/switch", json={"profile_id": b}, headers=U),
                "guest_enter": lambda: c.post("/api/profiles/guest/enter", headers=U),
            }[path]()
            assert gates_of(c).motion_open is False, (path, r.status_code)
            hold.release()
            ladder(c, held, latched=path in ("global_stop", "harmonia_stop", "voice_stop", "barge_in"), guest=path == "guest_enter")


# ================================================================= 3
def test_global_stop_closes_even_if_do_stop_raises(tmp_path, monkeypatch):
    from scaffold.harmonia.membrane import Membrane

    def boom(*a, **k):
        raise RuntimeError("override failed")
    with app_client(tmp_path) as c:
        assert camera(c, True).status_code == 200
        monkeypatch.setattr(Membrane, "override", boom)
        r = c.post("/api/stop", headers=U)
        assert r.status_code >= 500
        assert gates_of(c).motion_open is False and gates_of(c).last_close_reason == "global_stop"
        assert c.post(REPS, json=POSE, headers=U).status_code == 409


# ================================================================= 4
def test_toggle_kill_race_enable_returns_409(tmp_path, monkeypatch):
    spy = StoreSpy(monkeypatch)
    with app_client(tmp_path) as c:
        spy.attach(c)
        g = gates_of(c)
        spy.barrier.arm(lambda self_, *a, **k: a[:1] == ("camera",) and k.get("enabled") is True)
        toggle = background(lambda: camera(c, True))
        assert spy.barrier.entered.wait(15)
        gen = g.motion_gen
        kill = background(lambda: c.post(KILL, json={"reason": "race"}, headers=U))
        wait_until(lambda: g.motion_gen > gen)  # the kill closed the gate before touching the store
        spy.barrier.release()
        t = joined(*toggle)
        assert (t.status_code, t.json()) == (409, {"detail": "a stop happened while the camera was being enabled; enable it again"})
        assert joined(*kill).json()["killed"] is True
        assert store_camera(c) is False and analysis_open(c) is False
        for _ in range(2):
            assert c.post(DETECT, json=HANDS, headers=U).status_code == 409
        assert camera(c, True).status_code == 200
        assert c.post(DETECT, json=HANDS, headers=U).status_code == 200
        assert spy.under_lock == []


# ================================================================= 5
def test_hand_pose_off_closes_gate(tmp_path):
    with app_client(tmp_path) as c:
        assert camera(c, True).status_code == 200 and c.post(DETECT, json=HANDS, headers=U).status_code == 200
        assert camera(c, False, "hand_pose").status_code == 200
        assert gates_of(c).motion_open is False
        assert c.post(DETECT, json=HANDS, headers=U).status_code == 409
        assert camera(c, True, "hand_pose").status_code == 200  # hand_pose on never reopens the gate
        assert gates_of(c).motion_open is False and c.post(DETECT, json=HANDS, headers=U).status_code == 409
        assert camera(c, True).status_code == 200  # only camera on does
        assert c.post(DETECT, json=HANDS, headers=U).status_code == 200


# ================================================================= 6
def test_stop_latched_423_guest_403_then_409(tmp_path):
    with app_client(tmp_path) as c:
        assert gates_of(c).motion_open is False
        assert c.post("/api/harmonia/override", json={"kind": "stop"}, headers=U).status_code == 200
        assert c.post(REPS, json=POSE, headers=U).status_code == 423
        assert c.post(DETECT, json=HANDS, headers=U).status_code == 423
        clear_stop(c)
        assert c.post("/api/profiles/guest/enter", headers=U).status_code == 200
        assert c.post(REPS, json=POSE, headers=U).status_code == 403
        assert c.post("/api/profiles/guest/exit", headers=U).status_code == 200
        r = c.post(REPS, json=POSE, headers=U)
        assert (r.status_code, r.json()) == (409, CLOSED)


# ================================================================= 7
def test_profile_switch_mid_teach_write_rolls_back(tmp_path, monkeypatch):
    b = Barrier()
    monkeypatch.setattr(TeachStore, "add_card", b.wrap(TeachStore.add_card))
    with app_client(tmp_path) as c:
        a, other = two_profiles(c)
        b.arm()
        add = background(lambda: c.post(ADD, json=CARD, headers=U))
        assert b.entered.wait(15)
        switch(c, other)
        b.release()
        r = joined(*add)
        assert (r.status_code, r.json()) == (409, {"detail": PROFILE_CHANGED_DETAIL})
        assert rows(tmp_path / "state" / "f17_teach.sqlite") == []
        for pid in (other, a):
            switch(c, pid)
            assert c.get(DUE, params={"deck": "maths"}, headers=U).json()["cards"] == []


# ================================================================= 8
def test_profile_switch_mid_motion_analysis_409(tmp_path, monkeypatch):
    hold = hold_reps(monkeypatch)
    with app_client(tmp_path) as c:
        _a, other = two_profiles(c)
        assert camera(c, True).status_code == 200
        hold.arm()
        held = background(lambda: c.post(REPS, json=POSE, headers=U))
        assert hold.entered.wait(15)
        switch(c, other)
        hold.release()
        r = joined(*held)
        assert (r.status_code, r.json()) == (409, CLOSED)


# ================================================================= 9
def test_two_profiles_isolated_api(tmp_path):
    with app_client(tmp_path) as c:
        a, b = two_profiles(c)
        ra = c.post(ADD, json=CARD, headers=U)
        assert ra.status_code == 200
        card_a = ra.json()["card"]["id"]
        switch(c, b)
        assert c.get(DUE, params={"deck": "maths"}, headers=U).json()["cards"] == []
        assert c.post(EXPORT, json={"deck": "maths"}, headers=U).json() == {"detail": "no cards in this deck"}
        foreign = c.post(REVIEW, json={"card_id": card_a, "grade": 5}, headers=U)
        unknown = c.post(REVIEW, json={"card_id": "c-00000000", "grade": 5}, headers=U)
        assert (foreign.status_code, foreign.json()) == (unknown.status_code, unknown.json()) == (404, {"detail": "card not found"})
        rb = c.post(ADD, json={**CARD, "front": "only in b"}, headers=U)
        assert rb.status_code == 200
        switch(c, a)
        fronts = [x["front"] for x in c.get(DUE, params={"deck": "maths"}, headers=U).json()["cards"]]
        assert fronts == [CARD["front"]]
        worker = {"X-HG-Token": c.app.state.hive_token}
        for method, path, body in (("GET", DUE + "?deck=maths", None), ("POST", ADD, CARD), ("POST", EXPORT, {"deck": "maths"})):
            assert c.request(method, path, json=body, headers=worker).status_code == 403
        assert c.post("/api/profiles/guest/enter", headers=U).status_code == 200
        for method, path, body in (("GET", DUE + "?deck=maths", None), ("POST", ADD, CARD), ("POST", EXPORT, {"deck": "maths"}),
                                   ("POST", REVIEW, {"card_id": card_a, "grade": 5})):
            assert c.request(method, path, json=body, headers=U).status_code == 403
        assert sorted(r[2] for r in rows(tmp_path / "state" / "f17_teach.sqlite")) == sorted([CARD["front"], "only in b"])


# ================================================================= 10
# The existing server import already spawns once on Windows (sqlalchemy -> platform.uname() runs `cmd /c ver`), so
# the child imports first and patches after: B16 is about cold use of the teach routes, which must spawn nothing.
COLD_CHILD = r"""
import os, subprocess, sys, tempfile
sys.path.insert(0, sys.argv[1])
from fastapi.testclient import TestClient
from scaffold.coordinator.server import create_app
def boom(*a, **k):
    raise RuntimeError("spawn attempted")
class NoPopen(subprocess.Popen):
    def __init__(self, *a, **k):
        raise RuntimeError("spawn attempted")
subprocess.Popen = NoPopen; subprocess.run = boom; os.system = boom
with TestClient(create_app(sys.argv[2], token="t", use_dbos=False)) as c:
    a = c.get("/api/f17/teach/status", headers={"X-HG-Token": "t"})
    b = c.get("/api/f17/teach/exercises", headers={"X-HG-Token": "t"})
assert a.status_code == 200 and a.json()["code_sandbox"]["execution"] == "NOT_RUN", a.text
assert b.status_code == 200 and len(b.json()["exercises"]) == 3, b.text
print("OK")
"""


def _child_env(tmp: Path) -> dict[str, str]:
    return {"SYSTEMROOT": os.environ.get("SYSTEMROOT", r"C:\Windows"), "PATH": os.path.dirname(sys.executable),
            "TEMP": str(tmp), "TMP": str(tmp), "USERPROFILE": str(tmp), "HOME": str(tmp)}  # existing modules read Path.home() at import


def test_cold_teach_status_no_spawn(tmp_path):
    p = subprocess.run([sys.executable, "-I", "-B", "-c", COLD_CHILD, str(ROOT), str(tmp_path / "state")], env=_child_env(tmp_path),
                       cwd=str(tmp_path), capture_output=True, text=True, timeout=240)
    assert p.returncode == 0 and p.stdout.strip().splitlines()[-1] == "OK", p.stderr[-3000:]


# ================================================================= 11
ISOLATED_CHILD = r"""
import importlib, json, os, sys
root, state = sys.argv[1], sys.argv[2]
sys.path.insert(0, root)
imports, opens, connects, pairs = set(), [], [], []
EXT = (".task", ".tflite", ".onnx", ".ckpt", ".pt", ".pth", ".safetensors", ".bin")
def hook(event, args):
    if event == "import":
        imports.add(args[0].split(".")[0])
    elif event == "open":
        try:
            p = os.fsdecode(args[0])
        except Exception:
            return
        if p.lower().endswith(EXT):
            opens.append(p)
    elif event == "socket.connect":
        # asyncio's own wake-up pair: on Windows socket.socketpair() is a loopback connect inside this process
        f, pair = sys._getframe(1), False
        while f is not None:
            if f.f_code.co_name == "socketpair" and f.f_code.co_filename.endswith("socket.py"):
                pair = True
                break
            f = f.f_back
        (pairs if pair else connects).append(repr(args[1]))
sys.addaudithook(hook)
if len(sys.argv) > 4:
    sys.path.insert(0, sys.argv[3])
    importlib.import_module(sys.argv[4])
for m in json.loads(sys.argv[5] if len(sys.argv) > 5 else sys.argv[3]):
    importlib.import_module(m)
from fastapi.testclient import TestClient
from scaffold.coordinator.server import create_app
H = {"X-HG-Token": "t"}
hand = [[0.5 + 0.01 * i, 0.5, 0.0] for i in range(21)]
pose = [[0.5, 0.1 + 0.02 * i, 0.9] for i in range(33)]
with TestClient(create_app(state, token="t", use_dbos=False)) as c:
    st = [c.post("/api/v4/sensors/toggle", json={"kind": "camera", "enabled": True}, headers=H).status_code,
          c.get("/api/f17/motion/status", headers=H).status_code,
          c.get("/api/f17/avatar/status", headers=H).status_code,
          c.get("/api/f17/teach/status", headers=H).status_code,
          c.post("/api/f17/motion/gestures/detect", json={"frames": [{"t": 0.0, "hands": [hand]}, {"t": 0.1, "hands": []}]}, headers=H).status_code,
          c.post("/api/f17/motion/reps/count", json={"mode": "squat", "frames": [{"t": 0.0, "pose": pose}, {"t": 0.1, "pose": pose}]}, headers=H).status_code,
          c.post("/api/f17/avatar/lipsync", json={"text": "hello"}, headers=H).status_code,
          c.post("/api/f17/teach/plot", json={"expr": "x^2", "x_min": -2, "x_max": 2, "n": 5}, headers=H).status_code]
print(json.dumps({"imports": sorted(imports), "opens": opens, "connects": connects, "pairs": pairs, "statuses": st}))
"""


def _isolated(tmp: Path, *seed: str) -> dict[str, Any]:
    args = [sys.executable, "-I", "-B", "-c", ISOLATED_CHILD, str(ROOT), str(tmp / "state"), *seed, json.dumps(PRODUCT_MODULES)]
    p = subprocess.run(args, env=_child_env(tmp), cwd=str(tmp), capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, p.stderr[-3000:]
    lines = [ln for ln in p.stdout.splitlines() if ln.strip()]
    assert lines, p.stderr[-3000:]
    return json.loads(lines[-1])


def test_hive298_isolated_app(tmp_path):
    (tmp_path / "clean").mkdir()
    out = _isolated(tmp_path / "clean")
    assert out["statuses"] == [200] * 8
    assert sorted(DENYLIST & set(out["imports"])) == []
    assert out["opens"] == [], out["opens"]  # no model file opened
    assert out["connects"] == [], out["connects"]  # zero socket connects other than asyncio's own wake-up pair
    assert len(out["pairs"]) <= 3 and all(p.startswith("('127.0.0.1',") for p in out["pairs"]), out["pairs"]
    assert {"scaffold", "fastapi"} <= set(out["imports"])  # the hook really saw the imports
    # seeded control: the seed root is on sys.path for this run only, and the report names exactly mediapipe
    seed = tmp_path / "seed"
    (seed / "mediapipe").mkdir(parents=True)
    (seed / "mediapipe" / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
    (seed / "seeded.py").write_text("import mediapipe\n", encoding="utf-8")
    (tmp_path / "control").mkdir()
    ctl = _isolated(tmp_path / "control", str(seed), "seeded")
    assert ctl["statuses"] == [200] * 8
    assert sorted(DENYLIST & set(ctl["imports"])) == ["mediapipe"]
    assert str(seed) not in sys.path
    # static scan of the F17 sources (.py and .mjs) for denylisted imports
    names = "|".join(sorted(map(re.escape, DENYLIST)))
    py = re.compile(rf"^\s*(?:import|from)\s+({names})\b", re.M)
    mjs = re.compile(rf"""(?:\bfrom\s*|\bimport\s*\(?\s*|\brequire\s*\(\s*)['"][^'"]*\b({names})\b""", re.I)
    hits = {str(p.relative_to(ROOT)): (py if p.suffix == ".py" else mjs).findall(p.read_text("utf-8")) for p in F17_SOURCES}
    assert {k: v for k, v in hits.items() if v} == {}
    assert len(F17_SOURCES) == 10 and all(p.is_file() for p in F17_SOURCES)


# ================================================================= 12
def _route_requests() -> list[tuple[str, str, str, Any]]:
    out = []
    for key, spec in CONTRACT["routes"].items():
        method, path = key.split()
        if spec.get("existing"):
            continue
        path = path.replace("{course_id}", "lines-and-slopes")
        if spec.get("query"):
            path += "?deck=maths"
        body = next((ex["request"] for ex in spec["examples"] if "request" in ex and ex.get("status", 200) == 200), None)
        if body is None and method == "POST":
            body = HANDS
        out.append((spec["auth"], method, path, body))
    assert len(out) == 15
    return out


def test_worker_guest_matrix(tmp_path):
    reqs = _route_requests()
    with app_client(tmp_path) as c:
        worker = {"X-HG-Token": c.app.state.hive_token}
        for auth, method, path, body in reqs:
            r = c.request(method, path, json=body, headers=worker)
            want = 200 if path.endswith("/status") else 403
            assert r.status_code == want, (path, r.status_code, r.text)
        assert c.post("/api/profiles/guest/enter", headers=U).status_code == 200
        for auth, method, path, body in reqs:
            r = c.request(method, path, json=body, headers=U)
            if auth in ("mutating", "user_private", "sensor"):
                assert r.status_code == 403, (path, r.status_code)
            else:
                assert r.status_code == 200, (path, r.status_code, r.text)
        assert c.post("/api/profiles/guest/exit", headers=U).status_code == 200
        assert c.post("/api/harmonia/override", json={"kind": "stop"}, headers=U).status_code == 200
        for auth, method, path, body in reqs:
            if auth in ("mutating", "sensor"):
                assert c.request(method, path, json=body, headers=U).status_code == 423, path


# ================================================================= 13
def test_shutdown_closes_motion(tmp_path):
    with app_client(tmp_path) as c:
        assert camera(c, True).status_code == 200 and gates_of(c).motion_open is True
        g = gates_of(c)
    assert g.motion_open is False


# ================================================================= 14
SENT_A, SENT_B = "0.4242421", "0.9191911"


def test_sentinel_no_retention_end_to_end(tmp_path, monkeypatch, caplog):
    import logging
    tmp = tmp_path / "tmp"
    tmp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp))
    a, b = float(SENT_A), float(SENT_B)
    hand = [[a, 0.5, 0.0]] + [[0.5, 0.5, 0.0]] * 20
    pose = [[b, b, 0.9]] * 11 + [[a, 0.5, 0.9]] * 22
    caplog.set_level(logging.DEBUG)
    with app_client(tmp_path) as c:
        assert camera(c, True).status_code == 200
        assert c.post(DETECT, json={"frames": [{"t": 0.0, "hands": [hand]}, {"t": 0.1, "hands": [hand]}]}, headers=U).status_code == 200
        r = c.post(REPS, json={"mode": "squat", "frames": [{"t": i / 15, "pose": pose} for i in range(4)]}, headers=U)
        assert r.status_code == 200 and SENT_A not in r.text and SENT_B not in r.text
        assert c.post(KILL, json={}, headers=U).status_code == 200
    needles = [SENT_A.encode(), SENT_B.encode(), struct.pack("<d", a), struct.pack("<d", b), struct.pack(">d", a)]
    scanned = 0
    for p in tmp_path.rglob("*"):
        if p.is_file():
            data = p.read_bytes()
            scanned += 1
            assert not any(n in data for n in needles), p
    assert scanned > 0 and (tmp_path / "state").is_dir()
    for db in tmp_path.rglob("*.sqlite"):
        with sqlite3.connect(db) as conn:
            for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table'"):
                dump = repr(conn.execute(f'SELECT * FROM "{name}"').fetchall())
                assert SENT_A not in dump and SENT_B not in dump, (db, name)
    for rec in caplog.records:
        text = rec.getMessage() + repr(rec.args)
        assert SENT_A not in text and SENT_B not in text


# ================================================================= 15
F13_KEYS = {"workspace_root", "state_dir", "check_origin", "check_token", "require_user_actor", "is_guest", "is_stopped",
            "active_profile_id", "submit_proposal", "submit_t2_proposal", "verify_confirmed_t2_proposal", "sign_plan_token",
            "verify_plan_token", "register_vault_locker", "get_profile_setting", "offline_switch"}


def test_f17_ctx_has_no_workspace_keys(tmp_path, monkeypatch):
    seen: dict[str, dict] = {}
    for mod in (routes_f17_motion, routes_f17_avatar, routes_f17_teach):
        orig = mod.build_router

        def capture(ctx, _orig=orig, _name=mod.__name__):
            seen[_name] = ctx
            return _orig(ctx)
        monkeypatch.setattr(mod, "build_router", capture)
    with app_client(tmp_path) as c:
        assert len(seen) == 3 and len({id(x) for x in seen.values()}) == 1  # one f17_ctx for the three routers
        ctx = next(iter(seen.values()))
        assert set(ctx) == F13_KEYS | {"f17_gates", "get_sensors", "f17_teach_db"}
        assert ctx["f17_gates"] is gates_of(c)
        assert ctx["f17_teach_db"] == (tmp_path / "state").resolve() / "f17_teach.sqlite"
        assert ctx["active_profile_id"].__name__ == "_f17_active_profile_id"
        assert not any(re.search(r"membrane|stopper|runner|sandbox|f17_workspace", k) for k in ctx)
        assert ctx["active_profile_id"]() != "default" and ctx["active_profile_id"]().startswith("p_")


# ================================================================= 16
EXPLAIN = {
    "motionstudio": "Gestures and rep counts from recorded landmark files, processed in memory and dropped. Gesture approval is not available in this build. Fast-SAM-3D-Body is blocked.",
    "avatarstudio": "A first-party speaking glyph avatar driven by text lip-sync, with no face tracking and no WebGL.",
    "teachstudio": "Open courses, a Canvas plotter, offline spaced repetition, Anki text export and accessible lesson files you save yourself. Code exercises report NOT_RUN until an isolation boundary is verified.",
}


def test_main_explain_strings_exact():
    main = (GENESIS / "main.mjs").read_text("utf-8")
    html = (GENESIS / "HexGenieOS.html").read_text("utf-8")
    allow = re.search(r"Object\.hasOwn\(\{([^}]*)\},key\)\)return navigate\(key\)", main).group(1)
    for key, text in EXPLAIN.items():
        entry = f"{key}:['explain','{text}']"
        assert main.count(entry) == 1, key
        assert html.count(f'{key}: ["explain", {json.dumps(text)}]') == 1, key  # the bundle carries it, reformatted by the bundler
        assert f"{key}:1" in allow.split(","), key


# ================================================================= 17
class _Adapter:
    """TestClient stand-in for guest/focus6_journeys.Client: same call() signature, returns (status, json); sends
    the user token as a Bearer header and no Origin, like the guest client."""

    def __init__(self, client: TestClient, token: str) -> None:
        self.client, self.token = client, token

    def call(self, method, path, body=None, accept="application/json"):
        headers = {"Authorization": "Bearer " + self.token, "Accept": accept}
        if body is not None:
            headers["Content-Type"] = "application/json"
        r = self.client.request(method, path, content=json.dumps(body).encode() if body is not None else None, headers=headers)
        if "json" in (r.headers.get("content-type") or ""):
            return r.status_code, r.json()
        return r.status_code, r.content


def _journeys():
    spec = importlib.util.spec_from_file_location("focus6_journeys_w2", ROOT / "os-image/debian13_desktop/guest/focus6_journeys.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_testclient_adapter_matches_guest_client(tmp_path):
    j = _journeys()
    assert list(inspect.signature(_Adapter.call).parameters) == list(inspect.signature(j.Client.call).parameters)
    with app_client(tmp_path) as c:
        sent = []
        c.event_hooks["request"].append(lambda req: sent.append(dict(req.headers)))
        a = _Adapter(c, TOK)
        status, data = a.call("GET", "/api/f17/teach/exercises")  # a user-actor route: the user token reached it
        assert status == 200 and isinstance(data, dict) and data["ok"] is True
        status, data = a.call("POST", "/api/f17/teach/plot", {"expr": "x"})
        assert status == 200 and data["expr"] == "x"
        assert a.call("GET", "/api/f17/teach/courses/nope") == (404, {"detail": "course not found"})
        assert all("origin" not in h for h in sent)
        assert all(h.get("authorization") == "Bearer " + TOK and "x-hg-token" not in h for h in sent)
        assert sent[1]["content-type"] == "application/json"


# ================================================================= 18
def test_journeys_parity_through_adapter(tmp_path):
    j = _journeys()
    with app_client(tmp_path) as c:
        out = j.j_f17_routes(_Adapter(c, TOK))
    assert out["route_count"] == 3
    assert (out["failed_routes"], out["semantic_failed"], out["work_failed"]) == ([], [], []), out
    assert [len(out[k]) for k in ("routes", "semantics", "work")] == [3, 11, 8]
    assert all(r["pass"] for r in list(out["routes"].values()) + list(out["semantics"].values()) + list(out["work"].values()))


# ================================================================= 19
@pytest.mark.parametrize("other", ["kill", "camera_off", "hand_pose_off"])
def test_store_gate_order_both_directions(tmp_path, monkeypatch, other):
    spy = StoreSpy(monkeypatch)
    sensors = tmp_path / "state" / "v4_sensors.json"
    STOPPED = {"detail": "a stop happened while the camera was being enabled; enable it again"}
    do_other = {
        "kill": lambda c: c.post(KILL, json={"reason": "order"}, headers=U),
        "camera_off": lambda c: camera(c, False),
        "hand_pose_off": lambda c: camera(c, False, "hand_pose"),
    }[other]
    other_write = {"kill": lambda call: call[0] == "kill",
                   "camera_off": lambda call: call == ("set", "camera", False),
                   "hand_pose_off": lambda call: call == ("set", "hand_pose", False)}[other]

    def persisted_camera() -> bool:
        return json.loads(sensors.read_text("utf-8"))["sensors"]["camera"]["enabled"]

    def agree(c) -> None:
        assert analysis_open(c) is store_camera(c)

    with app_client(tmp_path) as c:
        spy.attach(c)
        g = gates_of(c)
        # direction 1: a camera-on toggle is inside its store write when the stop arrives
        spy.barrier.arm(lambda self_, *a, **k: a[:1] == ("camera",) and k.get("enabled") is True)
        toggle = background(lambda: camera(c, True))
        assert spy.barrier.entered.wait(15)
        gen = g.motion_gen
        stop = background(lambda: do_other(c))
        wait_until(lambda: g.motion_gen > gen)
        spy.barrier.release()
        t = joined(*toggle)
        assert (t.status_code, t.json()) == (409, STOPPED)
        assert joined(*stop).status_code == 200
        assert persisted_camera() is False and g.motion_open is False
        assert c.post(DETECT, json=HANDS, headers=U).status_code == 409
        assert camera(c, True).status_code == 200 and store_camera(c)
        # direction 2: the stop is inside its store write when a stale toggle (token taken earlier) tries to write
        hold, entered = threading.Event(), threading.Event()
        stale = background(lambda: asgi(c.app, "POST", TOGGLE, json.dumps({"kind": "camera", "enabled": True}).encode(),
                                        hold=hold, entered=entered))
        assert entered.wait(15)  # the toggle has its token and is waiting for its body
        spy.calls.clear()

        def stop_write(self_, *a, **k):
            if other == "kill":
                return True
            kind = a[0] if a else k.get("kind")
            return ("set", kind, k.get("enabled")) == {"camera_off": ("set", "camera", False),
                                                        "hand_pose_off": ("set", "hand_pose", False)}[other]
        spy.barrier.arm(stop_write)
        stop = background(lambda: do_other(c))
        assert spy.barrier.entered.wait(15)
        hold.set()  # the stale toggle now waits on store_lock behind the stop's write
        time.sleep(0.2)
        spy.barrier.release()
        assert joined(*stop).status_code == 200
        assert joined(*stale) == (409, STOPPED)
        assert persisted_camera() is False and g.motion_open is False
        assert not any(call == ("set", "camera", True) for call in spy.calls)  # the stale toggle wrote nothing
        assert any(other_write(call) for call in spy.calls)
        # a fresh toggle-on succeeds; status and store agree after each successful transition
        assert camera(c, True).status_code == 200
        agree(c)
        # a store failure on a repeat enable from OPEN closes the gate
        spy.fail = lambda call: call == ("set", "camera", True)
        r = camera(c, True)
        assert r.status_code == 503 and g.motion_open is False and analysis_open(c) is False
        spy.fail = None
        assert camera(c, True).status_code == 200
        agree(c)
        assert camera(c, False).status_code == 200
        agree(c)
        assert c.post(KILL, json={}, headers=U).status_code == 200
        agree(c)
        assert spy.under_lock == []  # no sensor write ever ran under the profile (gate) lock


# ================================================================= 20
def test_stop_faults_and_ladder_on_real_paths(tmp_path, monkeypatch):
    from scaffold.coordinator.task_store import TaskStore
    from scaffold.harmonia.membrane import Membrane
    from scaffold.voice.barge_in import VoiceSessionController

    def boom(*a, **k):
        raise RuntimeError("injected fault")

    hold = hold_reps(monkeypatch)
    faults = [
        # (name, fault target, the stop call, latched afterwards)
        ("harmonia_override", (Membrane, "override"), lambda c, h: c.post("/api/harmonia/override", json={"kind": "stop"}, headers=h), False),
        ("voice_process_transcript", (VoiceSessionController, "process_transcript"),
         lambda c, h: c.post("/api/voice/command", json={"text": "stop", "from_voice": False}, headers=h), False),
        ("task_pausing", (TaskStore, "list_tasks"), lambda c, h: c.post("/api/stop", headers=h), True),
        ("sensor_store_barge_in", (SensorContract, "kill_switch"), lambda c, h: c.post("/api/voice/barge-in", json={}, headers=h), True),
        ("sensor_store_kill", (SensorContract, "kill_switch"), lambda c, h: c.post(KILL, json={}, headers=h), False),
    ]
    for i, (name, (owner, attr), stop_call, latched) in enumerate(faults):
        with app_client(tmp_path / str(i)) as c:
            assert camera(c, True).status_code == 200
            # a worker token or a wrong origin cannot close the gate on this path
            assert stop_call(c, {"X-HG-Token": c.app.state.hive_token}).status_code == 403
            assert stop_call(c, {**U, "Origin": "http://evil.example"}).status_code == 403
            assert gates_of(c).motion_open is True, name
            hold.arm()
            held = background(lambda: c.post(REPS, json=POSE, headers=U))
            assert hold.entered.wait(15)
            with monkeypatch.context() as m:
                m.setattr(owner, attr, boom)
                r = stop_call(c, U)
            assert gates_of(c).motion_open is False, (name, r.status_code)
            hold.release()
            ladder(c, held, latched=latched, guest=False)
            # guest rung on the same path's aftermath
            assert c.post("/api/profiles/guest/enter", headers=U).status_code == 200
            assert c.post(REPS, json=POSE, headers=U).status_code == 403
            assert c.post("/api/profiles/guest/exit", headers=U).status_code == 200
            assert c.post(REPS, json=POSE, headers=U).status_code == 409


# ================================================================= 21
@pytest.mark.parametrize("change", ["kill", "profile_switch", "guest_enter", "guest_exit"])
@pytest.mark.parametrize("held", ["detect_body", "reps_body", "sensor_read"])
def test_slow_body_cannot_cross_close_reenable(tmp_path, monkeypatch, change, held):
    spy = StoreSpy(monkeypatch)
    published: list[int] = []
    orig_publish = F17Gates.publish_motion

    def spy_publish(self, gen):
        published.append(gen)
        return orig_publish(self, gen)
    monkeypatch.setattr(F17Gates, "publish_motion", spy_publish)
    with app_client(tmp_path) as c:
        spy.attach(c)
        _a, other = two_profiles(c)
        assert camera(c, True).status_code == 200
        url, body = (DETECT, HANDS) if held != "reps_body" else (REPS, POSE)
        hold, entered = threading.Event(), threading.Event()
        if held == "sensor_read":
            spy.barrier.arm(lambda self_, *a, **k: True)  # the next status() read is the motion admission's
            req = background(lambda: asgi(c.app, "POST", url, json.dumps(body).encode()))
            assert spy.barrier.entered.wait(15)
        else:
            req = background(lambda: asgi(c.app, "POST", url, json.dumps(body).encode(), hold=hold, entered=entered))
            assert entered.wait(15)
        if change == "kill":
            assert c.post(KILL, json={}, headers=U).status_code == 200
        elif change == "profile_switch":
            switch(c, other)
        else:
            assert c.post("/api/profiles/guest/enter", headers=U).status_code == 200
            if change == "guest_exit":
                assert c.post("/api/profiles/guest/exit", headers=U).status_code == 200
        assert camera(c, True).status_code == 200 and gates_of(c).motion_open is True  # explicitly re-enabled
        hold.set()
        spy.barrier.release()
        assert joined(*req) == (409, CLOSED)
        assert published == []  # nothing was published for the voided request
        if change == "guest_enter":
            assert c.post(url, json=body, headers=U).status_code == 403
            assert c.post("/api/profiles/guest/exit", headers=U).status_code == 200
            assert camera(c, True).status_code == 200
        r = c.post(url, json=body, headers=U)
        assert r.status_code == 200 and r.json()["ok"] is True  # a fresh authorised request succeeds
        # a camera-on toggle whose body is held across a kill returns 409 and leaves the store off
        assert c.post(KILL, json={}, headers=U).status_code == 200
        th, te = threading.Event(), threading.Event()
        tog = background(lambda: asgi(c.app, "POST", TOGGLE, json.dumps({"kind": "camera", "enabled": True}).encode(), hold=th, entered=te))
        assert te.wait(15)
        assert c.post(KILL, json={}, headers=U).status_code == 200
        th.set()
        assert joined(*tog)[0] == 409
        assert store_camera(c) is False and gates_of(c).motion_open is False


# ================================================================= 22
def test_first_card_survives_profile_initialization(tmp_path, monkeypatch):
    state = tmp_path / "state"
    db = state / "f17_teach.sqlite"
    with app_client(tmp_path) as c:
        r = c.post(ADD, json=CARD, headers=U)  # before any GET /api/profiles
        assert r.status_code == 200, r.text
        card_id = r.json()["card"]["id"]
        pid = c.get("/api/profiles", headers=U).json()["active_profile"]["id"]
        assert pid.startswith("p_")
    with app_client(tmp_path) as c:  # restart create_app on the same state dir
        assert c.get("/api/profiles", headers=U).json()["active_profile"]["id"] == pid
        due = c.get(DUE, params={"deck": "maths"}, headers=U).json()["cards"]
        assert [x["id"] for x in due] == [card_id]
        assert c.post(REVIEW, json={"card_id": card_id, "grade": 5}, headers=U).status_code == 200
        ex = c.post(EXPORT, json={"deck": "maths"}, headers=U)
        assert ex.status_code == 200 and CARD["front"] in ex.json()["text"]
    assert {r[0] for r in rows(db)} == {pid}
    # race the first initialisation (no startup init: lifespan not entered) against an add
    from scaffold.stage6.profiles import ProfileManager
    b = Barrier()
    monkeypatch.setattr(ProfileManager, "switch_active", b.wrap(ProfileManager.switch_active))
    race = tmp_path / "race"
    with app_client(race, lifespan=False) as c:
        b.arm()
        add = background(lambda: c.post(ADD, json=CARD, headers=U))
        assert b.entered.wait(15)  # the add is inside _get_stage6_profiles, at the first switch_active
        b.release()
        r = joined(*add)
        # The gate finishes first setup before binding, so the add lands once, under the real profile.
        assert r.status_code == 200, r.text
        pid2 = c.get("/api/profiles", headers=U).json()["active_profile"]["id"]
        assert [r[0] for r in rows(race / "state" / "f17_teach.sqlite")] == [pid2] and pid2 != "default"


# ================================================================= 23
def test_card_busy_contract_and_rollback(tmp_path):
    from evals.focus17_motion_teach import contract_check as cc
    from evals.focus17_motion_teach import f17check as f
    with app_client(tmp_path) as c:
        r = c.post(ADD, json=CARD, headers=U)
        assert r.status_code == 200
        card_id = r.json()["card"]["id"]
        db = tmp_path / "state" / "f17_teach.sqlite"
        calls = [("POST /api/f17/teach/cards/add", lambda: c.post(ADD, json={**CARD, "front": "never stored"}, headers=U)),
                 ("POST /api/f17/teach/cards/review", lambda: c.post(REVIEW, json={"card_id": card_id, "grade": 5}, headers=U)),
                 ("GET /api/f17/teach/cards/due", lambda: c.get(DUE, params={"deck": "maths"}, headers=U)),
                 ("POST /api/f17/teach/cards/export", lambda: c.post(EXPORT, json={"deck": "maths"}, headers=U))]
        with f.exclusive(db):  # also fails if any row changed (no partial write)
            for key, call in calls:
                resp = call()
                assert (resp.status_code, resp.json()) == (503, {"detail": "teach store busy"}), key
                cc.validate_response(CONTRACT, key, 503, resp.json())
                assert CARD["front"] not in resp.text and "never stored" not in resp.text
        assert [r[1] for r in rows(db)] == [card_id]
        for q in ("", "?deck=", "?deck=maths&deck=x", "?deck=maths&today=2030-01-01", "?profile_id=p_x"):  # missing or invalid deck
            assert c.get(DUE + q, headers=U).status_code == 400, q
        for bad in ({}, {"deck": 5}, {"deck": ""}):
            assert c.post(EXPORT, json=bad, headers=U).status_code == 400, bad


# ================================================================= 25 (browser)
BROWSER = r"""
import { cityRequire } from 'GRID05A'
const [launchUrl, origin] = process.argv.slice(2)
const out = { pageErrors: [], unexpected: [] }
const browser = await cityRequire('playwright').chromium.launch({ channel: 'chrome', args: ['--disable-gpu', '--disable-background-networking', '--disable-extensions'] })
try {
  const ctx = await browser.newContext({ viewport: { width: 1180, height: 900 } })
  // every file.text() is held until the test releases it
  await ctx.addInitScript(() => {
    window.__held = []
    const orig = File.prototype.text
    File.prototype.text = function () { return new Promise((res, rej) => window.__held.push(() => orig.call(this).then(res, rej))) }
  })
  const page = await ctx.newPage()
  page.setDefaultTimeout(30000)
  page.on('pageerror', (e) => out.pageErrors.push(e.message))
  const log = []
  let switchGate = null
  let switchDone = false
  await page.route('**/*', async (route) => {
    const req = route.request()
    const url = new URL(req.url())
    if (url.origin !== origin) { out.unexpected.push(req.url()); return route.abort() }
    if (url.pathname.startsWith('/api/')) log.push(req.method() + ' ' + url.pathname)
    if (url.pathname === '/api/profiles/switch' && switchGate) {
      // Claim this response before yielding. The test may release it before fetch completes.
      const barrier = switchGate
      switchGate = null
      const response = await route.fetch()
      if (response.status() !== 200) throw Error('profile switch did not succeed')
      await barrier.promise
      await route.fulfill({ response })
      switchDone = true
      return
    }
    return route.continue()
  })
  await page.goto(launchUrl, { waitUntil: 'domcontentloaded' })
  await page.waitForSelector('body[data-ready="true"]')
  const go = async (cmd, sel) => {
    await page.locator('#command').fill(cmd)
    await page.locator('#command').press('Enter')
    await page.locator(sel ?? '[data-f17-panel="' + cmd + '"]').waitFor({ state: 'visible' })
  }
  const pose = Buffer.from(JSON.stringify({ frames: [{ t: 0, pose: Array(33).fill([0.5, 0.5, 0.9]) }, { t: 0.1, pose: Array(33).fill([0.5, 0.5, 0.9]) }] }))
  const pick = async () => {
    const [chooser] = await Promise.all([page.waitForEvent('filechooser'), page.locator('#hgF17MotionPoseFile button').click()])
    await chooser.setFiles({ name: 'pose.json', mimeType: 'application/json', buffer: pose })
    await page.waitForFunction(() => window.__held.length === 1)
  }
  const release = () => page.evaluate(() => window.__held.shift()())
  const reps = (mark) => log.slice(mark).filter((e) => e === 'POST /api/f17/motion/reps/count').length
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

  await go('motionstudio')
  await page.locator('#hgF17MotionCameraOnBtn').click()
  await page.waitForSelector('#hgF17MotionToggle[data-state="done"]')
  // control: with no transition the held read does send its request
  let mark = log.length
  await pick(); await release(); await sleep(800)
  out.control = reps(mark)
  // navigate away while the read is pending
  mark = log.length
  await pick()
  await go('teachstudio')
  await release(); await sleep(800)
  out.navigate = reps(mark)
  // a real profile switch (client.profileSwitch -> onProfileChange) lands while the motion place is shown
  await go('profiles', '#s6-profiles')
  const loaded = page.waitForResponse(r => r.url() === origin + '/api/profiles' && r.request().method() === 'GET')
  await page.locator('#s6-profiles button', { hasText: 'Refresh profiles' }).click()
  const { profiles, active_profile } = await (await loaded).json()
  // The offline placeholder list can already have three entries. Only the real IDs are valid.
  const target = profiles.find(p => p.id !== active_profile.id)?.id
  if (!target) throw Error('expected the second household profile')
  await page.waitForFunction(id => [...document.querySelectorAll('#hgProfileSelect option')].some(o => o.value === id), target)
  await page.locator('#hgProfileSelect').selectOption(target)
  let open; switchGate = { promise: new Promise((r) => { open = r }) }
  const requested = page.waitForRequest(r => r.url() === origin + '/api/profiles/switch' && r.method() === 'POST')
  await page.locator('#s6-profiles button', { hasText: 'Switch profile' }).click()
  if ((await requested).postDataJSON().profile_id !== target) throw Error('wrong profile selected')
  await go('motionstudio')
  mark = log.length
  await pick()
  const switched = page.waitForResponse(r => r.url() === origin + '/api/profiles/switch' && r.request().method() === 'POST')
  open()
  if ((await (await switched).json()).active_profile.id !== target) throw Error('profile did not change')
  await sleep(300)
  if (!switchDone) throw Error('switch was not intercepted')
  await release(); await sleep(800)
  out.profile = reps(mark)
  out.repsState = await page.locator('#hgF17MotionReps').getAttribute('data-state')
  // returning to the avatar place builds a usable avatar
  await go('avatarstudio')
  await page.locator('#hgF17AvatarText').fill('hello again')
  await page.locator('#hgF17AvatarSpeakBtn').click()
  await page.waitForSelector('#hgF17AvatarSpeak[data-state="done"]')
  out.avatarFrames = await page.evaluate(async () => {
    const c = document.querySelector('#hgF17AvatarCanvas')
    const g = c.getContext('2d')
    const seen = new Set()
    const end = performance.now() + 1500
    while (performance.now() < end) {
      const d = g.getImageData(0, 0, c.width, c.height).data
      let h = 2166136261
      for (let i = 0; i < d.length; i += 4) { h ^= d[i] ^ (d[i + 1] << 1) ^ (d[i + 2] << 2); h = Math.imul(h, 16777619) >>> 0 }
      seen.add(h)
      await new Promise((r) => requestAnimationFrame(r))
    }
    return seen.size
  })
} finally { await browser.close() }
console.log(JSON.stringify(out))
"""


def test_pending_file_read_and_private_reset(tmp_path):
    state = tmp_path / "state"
    ready = tmp_path / "ready.json"
    log = open(tmp_path / "coordinator.log", "wb")
    srv = subprocess.Popen([sys.executable, "-B", "-m", "scaffold.coordinator.server", "--state-dir", str(state), "--host", "127.0.0.1",
                            "--port", "0", "--token", TOK, "--ready-file", str(ready), "--no-dbos"], cwd=str(ROOT), stdout=log, stderr=log)
    try:
        def ready_info() -> dict | None:
            try:
                got = json.loads(ready.read_text("utf-8"))
                return got if got.get("baseUrl") else None
            except (OSError, ValueError):
                return None
        wait_until(lambda: ready_info() is not None or srv.poll() is not None, timeout=90)
        assert srv.poll() is None, (tmp_path / "coordinator.log").read_text("utf-8", "replace")[-3000:]
        info = ready_info()
        import urllib.request
        req = urllib.request.Request(info["baseUrl"] + "/api/profiles", data=json.dumps({"name": "Second", "kind": "adult"}).encode(),
                                     headers={"X-HG-Token": TOK, "Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=30) as r:
            assert r.status == 200
        script = tmp_path / "pending.mjs"
        script.write_text(BROWSER.replace("GRID05A", (ROOT / "scaffold/interface/grid05a/build.mjs").as_uri()), encoding="utf-8")
        p = subprocess.run(["node", str(script), info["launchUrl"], info["baseUrl"]], cwd=str(tmp_path), capture_output=True,
                           text=True, timeout=240)
        assert p.returncode == 0, p.stderr[-3000:]
        out = json.loads(p.stdout.strip().splitlines()[-1])
    finally:
        srv.terminate()  # only the process this test started, by handle
        try:
            srv.wait(15)
        except subprocess.TimeoutExpired:
            srv.kill()
        log.close()
    assert out["control"] == 1, out  # the hold machinery does not swallow requests by itself
    assert out["navigate"] == 0, out
    assert out["profile"] == 0, out
    assert out["repsState"] != "busy", out
    assert out["avatarFrames"] >= 2, out  # the rebuilt puppet animates
    assert out["pageErrors"] == [] and out["unexpected"] == [], out


def test_upgrade_preserves_authenticated_legacy_vault_only_for_original_household(tmp_path):
    base = "/api/f13/comms"
    pwd = {"passphrase": "integration-legacy-vault"}
    # The old app could create and use "default" before a single profile lookup.
    with app_client(tmp_path, lifespan=False) as c:
        assert c.post(base + "/vault/unlock", json=pwd, headers=U).status_code == 200
        assert c.post(base + "/contacts", json={"name": "Legacy Canary", "emails": ["legacy@example.test"]},
                      headers=U).status_code == 200
        assert c.post(base + "/vault/lock", json={}, headers=U).status_code == 200
    assert not (tmp_path / "state/stage6_profiles/profiles.sqlite").exists()
    with app_client(tmp_path) as c:
        status = c.get(base + "/status?profile_id=default", headers=U).json()
        assert status["profile_id"] == "default" and status["vault_exists"] and not status["unlocked"]
        assert c.get(base + "/contacts", headers=U).status_code == 423
        assert c.post(ADD, json=CARD, headers=U).status_code == 200
        owner, other = two_profiles(c)
        assert owner.startswith("p_")
        assert c.post(base + "/vault/unlock", json=pwd, headers=U).status_code == 200
        assert "Legacy Canary" in c.get(base + "/contacts", headers=U).text
        switch(c, other)
        assert c.get(base + "/status?profile_id=default", headers=U).status_code == 403
        assert c.post(base + "/vault/unlock", json={**pwd, "profile_id": "default"}, headers=U).status_code == 403
        assert c.get(base + "/contacts", headers=U).status_code == 423
        switch(c, owner)
    with app_client(tmp_path) as c:
        assert c.get(base + "/contacts", headers=U).status_code == 423
        assert c.post(base + "/vault/unlock", json=pwd, headers=U).status_code == 200
        assert "Legacy Canary" in c.get(base + "/contacts", headers=U).text
        assert c.post(base + "/vault/lock", json={}, headers=U).status_code == 200


@pytest.mark.parametrize("kind", ["microphone", "room_sensor", "hand_pose"])
def test_all_sensors_share_kill_serialization(tmp_path, monkeypatch, kind):
    with app_client(tmp_path) as c:
        assert camera(c, True).status_code == 200
        g = gates_of(c)
        pause = Barrier().arm()
        monkeypatch.setattr(SensorContract, "_save", pause.wrap(SensorContract._save))
        pending = background(lambda: camera(c, True, kind))
        assert pause.entered.wait(15)
        gen = g.motion_gen
        kill = background(lambda: c.post(KILL, json={"reason": "race"}, headers=U))
        wait_until(lambda: g.motion_gen > gen)
        pause.release()
        assert joined(*pending).status_code in (200, 409)
        assert joined(*kill).status_code == 200
        saved = json.loads((tmp_path / "state/v4_sensors.json").read_bytes())
        assert not any(s["enabled"] for s in saved["sensors"].values())
        assert saved["audit_log"][-1]["event"] == "kill_switch" and not g.motion_open
        # A slow request that hadn't reached the store also cannot turn anything back on.
        hold, entered = threading.Event(), threading.Event()
        pending = background(lambda: asgi(c.app, "POST", TOGGLE, json.dumps({"kind": kind, "enabled": True}).encode(),
                                          hold=hold, entered=entered))
        assert entered.wait(15)
        assert c.post(KILL, json={}, headers=U).status_code == 200
        hold.set()
        assert joined(*pending)[0] == 409
        assert not c.get("/api/v4/sensors", headers=U).json()["sensors"][kind]["enabled"]


@pytest.mark.parametrize("kind", ["camera", "hand_pose"])
def test_off_closes_before_store_dispatch_and_optional_validation(tmp_path, monkeypatch, kind):
    with app_client(tmp_path) as c:
        assert camera(c, True).status_code == 200
        wait = Barrier().arm()
        monkeypatch.setattr(F17Gates, "disable_camera", wait.wrap(F17Gates.disable_camera))
        off = background(lambda: camera(c, False, kind))
        assert wait.entered.wait(15)
        try:
            assert c.post(DETECT, json=HANDS, headers=U).status_code == 409
        finally:
            wait.release()
        assert joined(*off).status_code == 200
        assert not store_camera(c) and not gates_of(c).motion_open
        assert camera(c, True).status_code == 200
        bad = c.post(TOGGLE, json={"kind": kind, "enabled": False, "retention_window_s": []}, headers=U)
        assert bad.status_code == 400 and not gates_of(c).motion_open


@pytest.mark.parametrize("fault", [False, True])
def test_stale_sensor_reads_cannot_close_reopened_gate(fault):
    from scaffold.coordinator.f17_http import GateClosed
    g = F17Gates()
    ticket = g.enable_begin()
    assert g.enable_finish(ticket, True)

    def stale():
        g.close_motion("kill")
        assert g.enable_finish(g.enable_begin(), True)
        if fault:
            raise OSError("injected")
        return False

    with pytest.raises(GateClosed):
        g.admit_motion(stale, ticket=ticket)
    assert g.motion_open and g.motion_gen == ticket + 1


@pytest.mark.parametrize("audio,selection_fault", [(True, False), (False, True), (True, True)])
def test_transcribed_stop_revokes_pending_analysis_even_on_selection_failure(tmp_path, monkeypatch, audio, selection_fault):
    from scaffold.voice import local_speech
    from scaffold.voice.barge_in import EnergySpectralVAD, VoiceSessionController

    # Inject only voice recognition. Both HTTP paths must still traverse real stop and publication logic.
    monkeypatch.setattr(EnergySpectralVAD, "contains_speech", lambda *_: True)
    monkeypatch.setattr(EnergySpectralVAD, "segments", lambda *_: [(0, 1)])
    monkeypatch.setattr(local_speech, "transcribe_bytes", lambda *_: {
        "text": "stop", "engine": "test", "elapsed_ms": 0, "duration_s": 0, "offline": True, "persisted_audio": False})
    if selection_fault:
        def fail(*_):
            raise RuntimeError("selection fault")
        monkeypatch.setattr(VoiceSessionController, "set_selection", fail)
    path = "/api/voice/utterance" if audio else "/api/voice/command"
    body = {"audio_b64": "AAAAAA=="} if audio else {"text": "Stop", "from_voice": False}
    body["active_selection"] = {"label": "during stop"}
    hold = hold_reps(monkeypatch).arm()
    with app_client(tmp_path) as c:
        assert camera(c, True).status_code == 200
        assert c.post(path, json=body, headers={"X-HG-Token": c.app.state.hive_token}).status_code == 403
        assert gates_of(c).motion_open
        pending = background(lambda: c.post(REPS, json=POSE, headers=U))
        assert hold.entered.wait(15)
        reply = c.post(path, json=body, headers=U)
        hold.release()
        assert reply.status_code == (503 if selection_fault else 200), reply.text
        if selection_fault:
            # A STOP that did not fully finish says so, in the same words the phone gets.
            assert reply.json()["error_code"] == "incomplete_stop" and reply.json()["incomplete"] is True
        assert joined(*pending).status_code == 409
        assert not gates_of(c).motion_open and not store_camera(c)
        if not selection_fault:
            assert reply.json()["command"] == "stop"
            assert c.post(REPS, json=POSE, headers=U).status_code == 423
            clear_stop(c)
        assert c.post(REPS, json=POSE, headers=U).status_code == 409
        assert camera(c, True).status_code == 200
        assert c.post(REPS, json=POSE, headers=U).status_code == 200


def test_bad_exercise_ids_have_a_closed_400(tmp_path):
    with app_client(tmp_path) as c:
        url = "/api/f17/teach/courses/"
        course = c.get(url + "python-first-steps", headers=U).json()["course"]
        code = next(s for lesson in course["lessons"] for s in lesson["steps"] if s["kind"] == "code")
        for value in ([], {}, None, 1):
            code["exercise_id"] = value
            reply = c.post(url + "validate", json={"course": course}, headers=U)
            assert reply.status_code == 400 and "exercise_id" in reply.json()["detail"]


@pytest.mark.parametrize("change", ["stop", "guest"])
@pytest.mark.parametrize("reading", ["body", "sensor"])
def test_inflight_close_409_fresh_request_auth_priority(tmp_path, monkeypatch, change, reading):
    # A ticket which was authorized, then invalidated in flight, always reports 409.
    # The 403/423 ladder applies to the next request and leaks no information across the transition.
    with app_client(tmp_path) as c:
        assert camera(c, True).status_code == 200
        b = Barrier().arm()
        if reading == "sensor":
            monkeypatch.setattr(SensorContract, "status", b.wrap(SensorContract.status))
        pending = background(lambda: asgi(c.app, "POST", DETECT, json.dumps(HANDS).encode(),
                                          hold=b.gate if reading == "body" else None, entered=b.entered if reading == "body" else None))
        assert b.entered.wait(15)
        url = "/api/stop" if change == "stop" else "/api/profiles/guest/enter"
        assert c.post(url, headers=U).status_code == 200
        b.release()
        assert joined(*pending) == (409, CLOSED)
        assert c.post(DETECT, json=HANDS, headers=U).status_code == (423 if change == "stop" else 403)
