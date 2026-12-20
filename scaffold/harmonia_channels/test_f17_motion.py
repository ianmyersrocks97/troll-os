"""Focus 17 Lane 1 acceptance tests: the motion gate, gesture detection and rep counting. Offline, zero model calls.

Live camera capture is NOT_RUN: every frame below is a synthetic or recorded landmark file. Gesture approval is NOT_RUN.
"""
from __future__ import annotations

import ast
import asyncio
import copy
import gc
import importlib.util
import json
import logging
import math
import os
import random
import re
import struct
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import scaffold.harmonia_channels.test_harmonia_channels as th  # noqa: E402
from scaffold.coordinator import f17_http  # noqa: E402
from scaffold.coordinator import routes_f17_motion as routes  # noqa: E402
from scaffold.coordinator.f17_http import F17Gates, MOTION_CLOSED_DETAIL  # noqa: E402
from scaffold.harmonia_channels import gestures_and_audit as ges_mod  # noqa: E402
from scaffold.harmonia_channels import motion_session as ms  # noqa: E402
from scaffold.harmonia_channels.gestures_and_audit import GestureRouter  # noqa: E402
from scaffold.v4_governance.needs_you_and_sensors import SensorContract  # noqa: E402

BASE_COMMIT = "770e10982323d2621ddd17c300e07d3b0547eae7"
CONTRACT_PATH = ROOT / "scaffold" / "interface" / "genesis" / "fixtures" / "focus17-contract.json"
CHECKER_PATH = Path(r"D:\hive-work\focus17-briefs\wave0\f17_contract_check.py")
CONTRACT = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
PRODUCT_FILES = (ROOT / "scaffold/harmonia_channels/motion_session.py", ROOT / "scaffold/coordinator/routes_f17_motion.py")
FAST_SAM_ROOT = r"D:\External Tools\Fast-SAM-3D-Body"
DENYLIST = {"mediapipe", "deepface", "fer", "hsemotion", "insightface", "face_recognition", "dlib", "facenet_pytorch", "feat", "cv2", "torch",
            "ultralytics"}
SENT_A = float("0.4242421")  # non-face coordinates (kept out of any list or tuple on purpose)
SENT_B = float("0.9191911")  # pose slots 0-10 (the face slots the server zeroes on entry)
URL_STATUS = "/api/f17/motion/status"
URL_DETECT = "/api/f17/motion/gestures/detect"
URL_REPS = "/api/f17/motion/reps/count"
ROUTE_OF = {URL_STATUS: "GET " + URL_STATUS, URL_DETECT: "POST " + URL_DETECT, URL_REPS: "POST " + URL_REPS}
USER = {"X-HG-Token": "u"}
WORKER = {"X-HG-Token": "w"}


def load_checker():
    if not CHECKER_PATH.exists():
        pytest.skip(f"contract checker not present at {CHECKER_PATH}")
    spec = importlib.util.spec_from_file_location("f17_contract_check_by_path", CHECKER_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


# ================================================================ fake ctx, app and frame builders
class Env:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.gates = F17Gates()
        self.sensors = SensorContract(tmp_path / "s.json")
        self.stopped = False
        self.guest = False
        self.hold: tuple[threading.Event, threading.Event] | None = None  # (entered, release) for a held sensor read
        self.ctx = {"check_origin": lambda request: None, "check_token": self._check_token, "require_user_actor": self._require_user,
                    "is_guest": lambda: self.guest, "is_stopped": lambda: self.stopped, "get_sensors": self._get_sensors,
                    "f17_gates": self.gates}
        self.app = FastAPI()
        self.app.include_router(routes.build_router(self.ctx))
        self.client = TestClient(self.app)

    @staticmethod
    def _check_token(request) -> None:
        if request.headers.get("x-hg-token") not in ("u", "w"):
            raise HTTPException(status_code=401, detail="missing or invalid token")

    @staticmethod
    def _require_user(request, detail: str) -> None:
        if request.headers.get("x-hg-token") != "u":
            raise HTTPException(status_code=403, detail=detail)

    def _get_sensors(self):
        hold, real = self.hold, self.sensors

        class _Held:
            def status(self_inner):
                if hold is not None:
                    hold[0].set()
                    assert hold[1].wait(10), "held sensor read was never released"
                return real.status()

        return _Held()

    def camera(self, on: bool) -> None:
        self.sensors.set_sensor("camera", enabled=on)

    def open_gate(self) -> None:
        self.camera(True)
        assert self.gates.enable_camera(self.gates.enable_begin(), lambda: None, lambda: None) is True

    def get(self, url: str, headers: dict[str, str] | None = None):
        return self.client.get(url, headers=USER if headers is None else headers)

    def post(self, url: str, body: Any, headers: dict[str, str] | None = None):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        return self.client.post(url, content=raw, headers={"content-type": "application/json", **(USER if headers is None else headers)})


@pytest.fixture()
def env(tmp_path):
    return Env(tmp_path)


def hand_triples(pairs) -> list[list[float]]:
    """make_hand returns (x, y) pairs; the wire wants [x, y, z] with z = 0.0."""
    return [[x, y, 0.0] for (x, y) in pairs]


def hand_frames(per_frame_hands: list[list[list[list[float]]]]) -> list[dict[str, Any]]:
    """One frame per entry, t = i / 15."""
    return [{"t": i / 15, "hands": hands} for i, hands in enumerate(per_frame_hands)]


def held_shape_frames(shape: str, seed: int, seconds: float = 1.0, fps: int = 15) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    return hand_frames([[hand_triples(th.make_hand(shape, rng, scale=0.16, centre=(0.5, 0.7), rot=0.0))] for _ in range(int(seconds * fps))])


def swipe_frames(seed: int) -> list[dict[str, Any]]:
    rng, n = random.Random(seed), 6
    return hand_frames([[hand_triples(th.make_hand("open_palm", rng, scale=0.16, centre=(0.3 + 0.4 * i / n, 0.7 + rng.uniform(-0.005, 0.005)), rot=0.0))]
                        for i in range(n + 1)])


def pose_frames_from_stream(mode: str, n: int, seed: int, **kw) -> list[dict[str, Any]]:
    return [{"t": t, "pose": pose} for t, pose in th.stream(mode, n, random.Random(seed), **kw)]


def good_hand(t: float = 0.0) -> dict[str, Any]:
    return {"t": t, "hands": [[[0.5, 0.5, 0.0]] * 21]}


def good_pose(t: float = 0.0) -> dict[str, Any]:
    return {"t": t, "pose": [[0.5, 0.5, 0.9]] * 33}


def always() -> bool:
    return True


# ================================================================ 1-2 wire
def test_wire_rejects_malformed():
    def hand_with(fn):
        f = copy.deepcopy(good_hand())
        f["hands"] = [[list(p) for p in f["hands"][0]]]
        fn(f)
        return [f]

    def pose_with(fn):
        f = copy.deepcopy(good_pose())
        f["pose"] = [list(p) for p in f["pose"]]
        fn(f)
        return [f]

    def set_hand(i, j, v):
        return lambda f: f["hands"][0][i].__setitem__(j, v)

    def set_pose(i, j, v):
        return lambda f: f["pose"][i].__setitem__(j, v)

    hand_cases = {
        "bool x": hand_with(set_hand(3, 0, True)), "bool z": hand_with(set_hand(3, 2, False)), "NaN": hand_with(set_hand(0, 1, float("nan"))),
        "inf": hand_with(set_hand(0, 1, float("inf"))), "-inf": hand_with(set_hand(0, 0, float("-inf"))), "string": hand_with(set_hand(5, 0, "0.5")),
        "None": hand_with(set_hand(5, 1, None)), "huge int": hand_with(set_hand(5, 1, 10 ** 400)),
        "x high": hand_with(set_hand(1, 0, 1.04)), "x low": hand_with(set_hand(1, 0, -0.04)), "y high": hand_with(set_hand(1, 1, 1.031)),
        "y low": hand_with(set_hand(1, 1, -0.031)), "z high": hand_with(set_hand(1, 2, 1.01)), "z low": hand_with(set_hand(1, 2, -1.01)),
        "20 points": hand_with(lambda f: f["hands"][0].pop()), "22 points": hand_with(lambda f: f["hands"][0].append([0.5, 0.5, 0.0])),
        "2-member point": hand_with(lambda f: f["hands"][0].__setitem__(4, [0.5, 0.5])),
        "4-member point": hand_with(lambda f: f["hands"][0].__setitem__(4, [0.5, 0.5, 0.0, 0.0])),
        "extra key image": hand_with(lambda f: f.__setitem__("image", "AAAA")), "extra key pixels": hand_with(lambda f: f.__setitem__("pixels", [])),
        "extra key jpeg": hand_with(lambda f: f.__setitem__("jpeg", "")), "extra key face": hand_with(lambda f: f.__setitem__("face", [])),
        "missing hands": [{"t": 0.0}], "missing t": [{"hands": []}], "hands not a list": [{"t": 0.0, "hands": "x"}],
        "frame not an object": [[0.0, []]], "3 hands": [{"t": 0.0, "hands": [[[0.5, 0.5, 0.0]] * 21] * 3}],
        "601 frames": [{"t": i / 100, "hands": []} for i in range(601)],
        "equal t": [{"t": 0.1, "hands": []}, {"t": 0.1, "hands": []}], "decreasing t": [{"t": 0.2, "hands": []}, {"t": 0.1, "hands": []}],
        "t negative": [{"t": -0.001, "hands": []}], "t too big": [{"t": 86400.001, "hands": []}], "t NaN": [{"t": float("nan"), "hands": []}],
        "t bool": [{"t": True, "hands": []}], "t string": [{"t": "0", "hands": []}],
    }
    pose_cases = {
        "bool": pose_with(set_pose(12, 0, True)), "NaN": pose_with(set_pose(12, 1, float("nan"))), "inf": pose_with(set_pose(12, 1, float("inf"))),
        "string": pose_with(set_pose(12, 2, "0.9")), "x high": pose_with(set_pose(12, 0, 1.51)), "x low": pose_with(set_pose(12, 0, -0.51)),
        "y high": pose_with(set_pose(20, 1, 1.51)), "vis high": pose_with(set_pose(12, 2, 1.01)), "vis low": pose_with(set_pose(12, 2, -0.01)),
        "face slot out of range": pose_with(set_pose(3, 0, 9.0)), "32 points": pose_with(lambda f: f["pose"].pop()),
        "34 points": pose_with(lambda f: f["pose"].append([0.5, 0.5, 0.9])), "2-member point": pose_with(lambda f: f["pose"].__setitem__(12, [0.5, 0.5])),
        "4-member point": pose_with(lambda f: f["pose"].__setitem__(12, [0.5, 0.5, 0.9, 0.0])),
        "extra key face": pose_with(lambda f: f.__setitem__("face", [])), "extra key image": pose_with(lambda f: f.__setitem__("image", "")),
        "1801 frames": [{"t": i / 100, "pose": good_pose()["pose"]} for i in range(1801)],
        "equal t": [good_pose(0.1), good_pose(0.1)], "decreasing t": [good_pose(0.2), good_pose(0.1)], "t negative": [good_pose(-1.0)],
        "t too big": [good_pose(86401.0)], "no frames": [], "frames not a list": "abc",
    }
    failures = []
    for name, frames in hand_cases.items():
        try:
            ms.parse_hand_frames(frames)
            failures.append("hands: " + name)
        except ValueError:
            pass
    for name, frames in pose_cases.items():
        try:
            ms.parse_pose_frames(frames)
            failures.append("pose: " + name)
        except ValueError:
            pass
    assert not failures, failures
    # the boundaries themselves are fine, and the 600 / 1800 caps are inclusive
    edge = {"t": 86400, "hands": [[[-0.03, 1.03, -1]] * 21] * 2}
    assert ms.parse_hand_frames([edge])[0][0] == 86400.0
    assert len(ms.parse_hand_frames([{"t": i / 100, "hands": []} for i in range(600)])) == 600
    assert len(ms.parse_pose_frames([{"t": i / 100, "pose": good_pose()["pose"]} for i in range(1800)])) == 1800
    for fn, bad in ((ms.parse_hand_frames, {"t": 0.0, "hands": [], "face": 1}), (ms.parse_pose_frames, {"t": 0.0, "pose": [[0.0, 0.0, 0.0]] * 33, "pixels": 1})):
        with pytest.raises(ValueError) as exc:
            fn([bad])
        assert "face" not in str(exc.value) and "pixels" not in str(exc.value)  # a caller-chosen key is never echoed


def test_parse_keeps_only_sanitized_tuples_face_zeroed():
    pose = [[1, 1, 1]] * 11 + [[0.25, 0.75, 0.5]] * 22  # ints on purpose: they come back as floats
    pose[0] = [SENT_B, SENT_B, 0.9]
    parsed = ms.parse_pose_frames([{"t": 0, "pose": pose}, {"t": 0.5, "pose": pose}])
    assert [t for t, _ in parsed] == [0.0, 0.5] and all(type(t) is float for t, _ in parsed)
    for _, p in parsed:
        assert type(p) is list and len(p) == 33
        assert all(type(pt) is tuple and len(pt) == 3 and all(type(v) is float for v in pt) for pt in p)
        assert all(p[i] == (0.0, 0.0, 0.0) for i in range(11))
        assert all(p[i] == (0.0, 0.0, 0.0) for i in range(27, 33))  # lower-leg slots are zeroed by coerce_pose too
        assert p[11] == (0.25, 0.75, 0.5)
    hands = ms.parse_hand_frames([{"t": 0, "hands": [[[0, 1, 0]] * 21]}])
    t, hs = hands[0]
    assert type(t) is float and type(hs) is list and type(hs[0]) is list
    assert all(type(pt) is tuple and all(type(v) is float for v in pt) for pt in hs[0])


# ================================================================ 3-9 analysis
def test_detect_shapes_and_swipe():
    for shape, gesture in th.SHAPE_TO_GESTURE.items():
        res = ms.detect_gestures(held_shape_frames(shape, seed=1), still_current=always)
        assert [g["gesture"] for g in res["gestures"]] == [gesture], shape
        assert set(res) == {"ok", "gestures", "frames_seen", "model_calls", "retained_frames"} and res["frames_seen"] == 15
        assert res["model_calls"] == 0 and res["retained_frames"] == 0 and all(set(g) == {"gesture", "t"} for g in res["gestures"])
    res = ms.detect_gestures(swipe_frames(seed=1), still_current=always)
    assert [g["gesture"] for g in res["gestures"]] == ["next"]
    assert ms.detect_gestures([], still_current=always)["frames_seen"] == 0
    with pytest.raises(ValueError):
        ms.detect_gestures(held_shape_frames("open_palm", 1), aspect=0.0, still_current=always)
    with pytest.raises(ValueError):
        ms.detect_gestures(held_shape_frames("open_palm", 1), aspect=True, still_current=always)


def test_detect_never_routes(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("detection must never route or write provenance")

    monkeypatch.setattr(GestureRouter, "_route", boom)
    monkeypatch.setattr(ges_mod, "log_provenance", boom)
    import scaffold.harmonia_channels as pkg

    monkeypatch.setattr(pkg, "log_provenance", boom)
    res = ms.detect_gestures(held_shape_frames("thumbs_up", seed=2, seconds=1.5), still_current=always)
    assert [g["gesture"] for g in res["gestures"]] == ["confirm"]


def test_hand_fixture_conversion_z0_increasing_t():
    pairs = th.make_hand("thumbs_up", random.Random(0))
    triples = hand_triples(pairs)
    assert len(triples) == 21 and all(len(p) == 3 and p[2] == 0.0 and type(p[2]) is float for p in triples)
    assert [(p[0], p[1]) for p in triples] == [tuple(p) for p in pairs]
    frames = hand_frames([[triples] for _ in range(16)])
    assert [f["t"] for f in frames] == [i / 15 for i in range(16)]
    assert all(frames[i]["t"] < frames[i + 1]["t"] for i in range(15))
    ms.parse_hand_frames(frames)  # the helper's output is valid wire


def test_hold_across_frames_59_61_detected_once():
    hand = hand_triples(th.make_hand("thumbs_up", random.Random(0), scale=0.16, centre=(0.5, 0.7), rot=0.0))
    frames = hand_frames([[hand] if 51 <= i <= 70 else [] for i in range(600)])  # the 0.6 s hold fires at frame 60
    assert len(frames) == 600
    res = ms.detect_gestures(frames, still_current=always)
    assert res["frames_seen"] == 600 and [g["gesture"] for g in res["gestures"]] == ["confirm"]
    assert 59 / 15 <= res["gestures"][0]["t"] <= 61 / 15


def test_reps_five_in_one_request(env):
    env.open_gate()
    r = env.post(URL_REPS, {"mode": "squat", "frames": pose_frames_from_stream("squat", 5, seed=7)})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["count"] == 5 and [e["n"] for e in body["events"]] == [1, 2, 3, 4, 5] and body["mode"] == "squat"
    assert body["model_calls"] == 0 and body["retained_frames"] == 0
    r = env.post(URL_REPS, {"mode": "squat", "frames": pose_frames_from_stream("squat", 0, seed=3, noise=0.004, spike_p=0.05, tail=20)})
    assert r.status_code == 200 and r.json()["count"] == 0 and r.json()["events"] == []
    for mode in ("pushup", "curl"):
        assert ms.count_reps(mode, pose_frames_from_stream(mode, 4, seed=11), still_current=always)["count"] == 4


def test_reps_count_contract_examples():
    ex = next(e for e in CONTRACT["routes"]["POST " + URL_REPS]["examples"] if e["name"] == "still")
    frames = CONTRACT["examples_wire"]["pose_file"]["frames"]
    assert ex["request"]["frames"] == frames and ex["request"]["mode"] == "squat"
    res = ms.count_reps("squat", frames, still_current=always)
    assert res == ex["response"] and res["message"] == "Hold the starting position briefly."
    hands = CONTRACT["examples_wire"]["hand_file"]["frames"]
    none = next(e for e in CONTRACT["routes"]["POST " + URL_DETECT]["examples"] if e["name"] == "none")
    assert ms.detect_gestures(hands, still_current=always) == none["response"]
    for bad in ("run", "", None, 3, ["squat"]):
        with pytest.raises(ValueError):
            ms.count_reps(bad, frames, still_current=always)


def test_still_current_checked_between_every_frame():
    cases = (("detect", held_shape_frames("open_palm", 1), lambda f, sc: ms.detect_gestures(f, still_current=sc)),
             ("reps", pose_frames_from_stream("squat", 1, seed=5), lambda f, sc: ms.count_reps("squat", f, still_current=sc)))
    for name, frames, run in cases:
        calls = []
        run(frames, lambda: calls.append(1) or True)
        assert len(calls) == len(frames), name  # exactly once per frame
        for k in (0, 1, 10, len(frames) - 1):
            calls.clear()

            def flips() -> bool:
                calls.append(1)
                return len(calls) <= k

            got = []
            with pytest.raises(ms.CameraKilledError):
                got.append(run(frames, flips))
            assert not got and len(calls) == k + 1, (name, k)  # stopped at the frame that saw False, nothing partial
    # a bad frame at the END is found before any frame is analysed
    calls = []
    bad = held_shape_frames("open_palm", 1) + [{"t": 99.0, "hands": [[[9.0, 9.0, 0.0]] * 21]}]
    with pytest.raises(ValueError):
        ms.detect_gestures(bad, still_current=lambda: calls.append(1) or True)
    assert calls == []


# ================================================================ 10-12 route ladder and kill
def test_route_sensor_ladder_423_403_409(env):
    body = {"frames": [{"t": 0.0, "hands": []}, {"t": 0.1, "hands": []}]}
    pose = {"mode": "squat", "frames": CONTRACT["examples_wire"]["pose_file"]["frames"]}
    for url, payload in ((URL_DETECT, body), (URL_REPS, pose)):
        assert env.post(url, payload, headers={}).status_code == 401  # no token
        assert env.post(url, payload, headers=WORKER).status_code == 403  # worker token
        env.stopped = True
        r = env.post(url, payload)
        assert r.status_code == 423 and r.json() == {"detail": "STOP is latched"}  # gate is closed here and 423 still wins
        env.stopped = False
        env.guest = True
        r = env.post(url, payload)
        assert r.status_code == 403 and "guest" in r.json()["detail"]
        env.guest = False
        r = env.post(url, payload)  # both clear, gate closed at boot
        assert r.status_code == 409 and r.json() == {"detail": MOTION_CLOSED_DETAIL}
    assert env.client.get(URL_STATUS).status_code == 401
    assert env.client.get(URL_STATUS, headers=WORKER).status_code == 200  # the capability view is open to the worker token
    env.camera(True)  # store says on, but nobody has explicitly enabled the gate
    assert env.post(URL_DETECT, body).status_code == 409
    env.gates.enable_finish(env.gates.enable_begin(), True)
    assert env.gates.public_state() == {"analysis_open": True}
    for url, payload in ((URL_DETECT, body), (URL_REPS, pose)):
        r = env.post(url, payload)
        assert r.status_code == 200, r.text
    env.gates.close_motion("x")
    for url, payload in ((URL_DETECT, body), (URL_REPS, pose)):
        r = env.post(url, payload)
        assert r.status_code == 409 and r.json() == {"detail": MOTION_CLOSED_DETAIL}
    for payload, code in (({"nope": 1, "frames": []}, 400), ({}, 400), (b"not json", 400)):
        env.open_gate()
        assert env.post(URL_DETECT, payload).status_code == code
    assert env.post(URL_REPS, {"mode": "run", "frames": pose["frames"]}).status_code == 400
    assert env.post(URL_REPS, {"mode": "squat", "frames": []}).status_code == 400
    assert env.post(URL_DETECT, b" " * (1048576 + 8)).status_code == 413
    assert env.post(URL_REPS, b" " * (2097152 + 8)).status_code == 413


def test_kill_mid_request_barrier_returns_409_and_publishes_nothing(env, monkeypatch):
    env.open_gate()
    barrier = threading.Barrier(2, timeout=10)
    published: list[int] = []
    real_publish = env.gates.publish_motion

    @contextmanager
    def spy(gen):
        with real_publish(gen):
            published.append(gen)
            yield

    monkeypatch.setattr(env.gates, "publish_motion", spy)
    cases = ((URL_DETECT, routes, "detect_gestures", {"frames": [{"t": i / 15, "hands": []} for i in range(30)]}),
             (URL_REPS, routes, "count_reps", {"mode": "squat", "frames": [dict(good_pose(i / 15)) for i in range(30)]}))
    for url, mod, fn_name, payload in cases:
        real_fn = getattr(mod, fn_name)

        def wrapped(*a, still_current, _real=real_fn, **k):
            n = []

            def sc() -> bool:
                n.append(1)
                if len(n) == 10:  # frame 10: hold here until the main thread has killed the camera
                    barrier.wait()
                    barrier.wait()
                return still_current()

            return _real(*a, still_current=sc, **k)

        monkeypatch.setattr(mod, fn_name, wrapped)
        out: list[Any] = []
        t = threading.Thread(target=lambda: out.append(env.post(url, payload)))
        t.start()
        barrier.wait()  # the worker is at frame 10
        env.gates.close_motion("user_kill_switch")
        barrier.wait()  # release it
        t.join(15)
        assert not t.is_alive() and out[0].status_code == 409 and out[0].json() == {"detail": MOTION_CLOSED_DETAIL}, url
        assert published == [], url
        monkeypatch.setattr(mod, fn_name, real_fn)
        env.open_gate()
        assert env.post(url, payload).status_code == 200 and len(published) == 1
        published.clear()


def test_corrupt_sensor_store_409_and_stays_closed(env):
    body = {"frames": [{"t": 0.0, "hands": []}]}
    env.open_gate()
    assert env.post(URL_DETECT, body).status_code == 200
    (env.tmp / "s.json").write_text("{ this is not json", encoding="utf-8")
    r = env.post(URL_DETECT, body)
    assert r.status_code == 409 and r.json() == {"detail": MOTION_CLOSED_DETAIL}
    assert env.gates.public_state() == {"analysis_open": False}
    (env.tmp / "s.json").unlink()
    env.camera(True)  # the file is fixed and the camera is on...
    assert env.post(URL_DETECT, body).status_code == 409  # ...but the gate stays closed until an explicit enable
    assert env.gates.enable_camera(env.gates.enable_begin(), lambda: None, lambda: None) is True
    assert env.post(URL_DETECT, body).status_code == 200


# ================================================================ 13-14 retention
def _sentinel_bodies() -> tuple[bytes, bytes]:
    """Built in their own frame so no frame list survives into the checks below."""
    rng = random.Random(5)
    hand = hand_triples(th.make_hand("open_palm", rng, scale=0.16, centre=(0.5, 0.7), rot=0.0))
    hand[0] = [SENT_A, SENT_A, SENT_A]
    hand[9][0] = SENT_A
    hands = json.dumps({"frames": hand_frames([[hand] for _ in range(12)]), "aspect": 1.0}).encode("utf-8")
    pose = [[SENT_B, SENT_B, 0.9] if i < 11 else [SENT_A, 0.1 + 0.02 * i, 0.9] for i in range(33)]
    poses = json.dumps({"mode": "squat", "frames": [{"t": i / 15, "pose": pose} for i in range(20)]}).encode("utf-8")
    return hands, poses


def _file_contains(path: Path, needles: tuple[bytes, ...]) -> bool:
    keep = max(len(n) for n in needles) - 1
    tail = b""
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1 << 20)
            if not chunk:
                return False
            blob = tail + chunk
            if any(n in blob for n in needles):
                return True
            tail = blob[-keep:]


def _is_sentinel(x: Any) -> bool:
    return type(x) is float and (x == SENT_A or x == SENT_B)


def _float_in_container_count() -> int:
    """Every list, tuple or dict the collector tracks, plus one level inside each: CPython stops tracking a tuple that holds
    only floats (such as an (x, y, vis) point), so those are only reachable through the container that holds them."""
    n, own = 0, globals()  # this module's own namespace holds the two sentinel constants by design
    for o in gc.get_objects():
        if o is own:
            continue
        if type(o) in (list, tuple, dict):
            items = list(o.keys()) + list(o.values()) if type(o) is dict else o
            for x in items:
                if _is_sentinel(x):
                    n += 1
                elif type(x) in (list, tuple):
                    n += sum(1 for y in x if _is_sentinel(y))
    return n


def test_no_retention_sentinel_with_log_capture(env, tmp_path, caplog, monkeypatch):
    needles = tuple(s.encode() for s in ("0.4242421", "0.9191911")) + tuple(
        struct.pack(fmt, v) for v in (SENT_A, SENT_B) for fmt in ("<d", ">d"))
    scratch_temp = tmp_path / "tmp"  # every tempfile use during the requests lands inside tmp_path
    scratch_temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch_temp))
    for var in ("TMP", "TEMP", "TMPDIR"):
        monkeypatch.setenv(var, str(scratch_temp))
    env.open_gate()
    hands_body, pose_body = _sentinel_bodies()
    assert b"0.4242421" in hands_body and b"0.9191911" in pose_body
    caplog.set_level(logging.DEBUG)
    # Watch the whole process from the first call, including short-lived or cached temp paths.
    with OPEN_SPY.watch_writes() as writes:
        for _ in range(10):
            assert env.post(URL_DETECT, hands_body).status_code == 200
            assert env.post(URL_REPS, pose_body).status_code == 200
    assert not writes, writes
    del hands_body, pose_body
    for rec in caplog.records:
        text = rec.getMessage() + " " + repr(rec.args) + " " + repr(rec.__dict__.get("msg"))
        assert "0.4242421" not in text and "0.9191911" not in text
    leaked = [p for p in tmp_path.rglob("*") if p.is_file() and _file_contains(p, needles)]
    assert not leaked, leaked
    assert not [p for p in tmp_path.rglob("*") if p.suffix.lower() in (".sqlite", ".sqlite3", ".db")]
    gc.collect()
    assert _float_in_container_count() == 0  # no list or tuple anywhere still holds a sentinel


class _OpenSpy:
    def __init__(self) -> None:
        self.on = False
        self.writes = None
        self.opened: list[tuple[str, str]] = []
        sys.addaudithook(self)

    @contextmanager
    def watch_writes(self):
        self.writes = []
        try:
            yield self.writes
        finally:
            self.writes = None

    def __call__(self, event: str, args: tuple) -> None:
        writes = self.writes
        if writes is not None:
            if event == "sqlite3.connect" or (event == "open" and
                    args[2] & (os.O_WRONLY | os.O_RDWR | os.O_TRUNC | os.O_CREAT | os.O_APPEND)):
                writes.append((event, str(args[0])))
        if self.on and event == "open":
            try:
                self.opened.append((os.fsdecode(args[0]), str(args[1])))
            except Exception:  # noqa: BLE001 - an fd or odd path is recorded as is
                self.opened.append((repr(args[0]), str(args[1])))


OPEN_SPY = _OpenSpy()


def test_retention_guard_observes_transient_nested_writes_and_sqlite(tmp_path):
    cached = tmp_path / "cached" / "nested"
    cached.mkdir(parents=True)
    marker = cached / "first-and-last"
    db = cached / "private.sqlite"
    with OPEN_SPY.watch_writes() as writes:
        marker.write_bytes(b"first")
        marker.unlink()
        sqlite3.connect(db).close()
        marker.write_bytes(b"last")
        marker.unlink()
    assert writes.count(("open", str(marker))) == 2
    assert ("sqlite3.connect", str(db)) in writes
    with pytest.raises(OSError):
        _file_contains(marker, (b"last",))


def test_no_file_opened_during_analysis(env):
    env.open_gate()
    hands_body, pose_body = _sentinel_bodies()
    for _ in range(2):  # warm-up: lazy imports are not what is being measured
        env.post(URL_DETECT, hands_body)
        env.post(URL_REPS, pose_body)
        env.get(URL_STATUS)
    OPEN_SPY.opened.clear()
    OPEN_SPY.on = True
    try:
        for _ in range(3):
            assert env.post(URL_DETECT, hands_body).status_code == 200
            assert env.post(URL_REPS, pose_body).status_code == 200
            assert env.get(URL_STATUS).status_code == 200
    finally:
        OPEN_SPY.on = False
    sensor_file = os.path.normcase(str(env.tmp / "s.json"))
    others = [(p, m) for p, m in OPEN_SPY.opened if os.path.normcase(p) != sensor_file]
    assert not others, others
    assert OPEN_SPY.opened, "the sensor read should have been observed"
    assert all(set(m) <= set("rbt") and "+" not in m and "w" not in m and "a" not in m and "x" not in m for _, m in OPEN_SPY.opened)


# ================================================================ 15, 17-18 static checks on the product files
def _trees():
    return [(p, ast.parse(p.read_text(encoding="utf-8"))) for p in PRODUCT_FILES]


def _is_constant(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.Tuple):
        return all(_is_constant(e) for e in node.elts)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        return isinstance(node.operand, ast.Constant)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "frozenset":
        return all(_is_constant(a) for a in node.args)
    return False


def test_module_has_no_mutable_state():
    for path, tree in _trees():
        for node in tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                continue  # the docstring
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                assert node.value is not None
                assert all(isinstance(t, ast.Name) and re.fullmatch(r"[A-Z][A-Z0-9_]*", t.id) for t in targets), (path.name, ast.dump(node)[:80])
                assert _is_constant(node.value), (path.name, ast.dump(node)[:80])
                continue
            pytest.fail(f"{path.name}: unexpected module-level statement {type(node).__name__}")
        for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
            bases = {ast.unparse(b) for b in cls.bases}
            assert bases <= {"Exception", "GestureRouter"}, (path.name, cls.name, bases)
            for n in ast.walk(cls):  # no instance attributes, global or nonlocal anywhere in a class body
                assert not isinstance(n, (ast.Global, ast.Nonlocal)), (path.name, cls.name)
                if isinstance(n, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
                    tgts = n.targets if isinstance(n, ast.Assign) else [n.target]
                    assert not any(isinstance(t, ast.Attribute) for t in tgts), (path.name, cls.name)
        for n in ast.walk(tree):
            assert not isinstance(n, (ast.Global, ast.Nonlocal)), path.name
    text = " ".join(p.read_text(encoding="utf-8").lower() for p in PRODUCT_FILES)  # X51: calm wording
    for word in ("streak", "badge", "unlock", "countdown", "celebrat", "reward", "level up"):
        assert word not in text, word


def test_no_gesture_approval_path():
    banned = {"confirm_proposal", "ApprovalManager", "respond", "get_proposal", "override", "open_membrane", "Membrane"}
    for path, tree in _trees():
        seen: set[str] = set()
        for n in ast.walk(tree):
            if isinstance(n, ast.Name):
                seen.add(n.id)
            elif isinstance(n, ast.Attribute):
                seen.add(n.attr)
            elif isinstance(n, ast.alias):
                seen.update(n.name.split("."))
                seen.add(n.asname or "")
            elif isinstance(n, ast.ImportFrom):
                seen.update((n.module or "").split("."))
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                seen.add(n.name)
            elif isinstance(n, ast.keyword) and n.arg:
                seen.add(n.arg)
            elif isinstance(n, ast.arg):
                seen.add(n.arg)
            elif isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) < 40:
                seen.add(n.value)  # a ctx key such as "open_membrane" would be a string, not a name
        assert not seen & banned, (path.name, sorted(seen & banned))


def test_fast_sam_never_touched(clean_child):
    assert clean_child["fast_sam_touch"] == [], clean_child["fast_sam_touch"]
    assert clean_child["torch_loaded"] is False and "torch" not in sys.modules
    audit_src = (ROOT / "os-image" / "debian13_desktop" / "image_audit.py").read_text(encoding="utf-8")
    pinned = r'AGPL = re.compile(rb"\bAGPL(?:-?[0-9.]+)?\b|Affero|GNU AFFERO|mellow", re.I)'
    assert pinned in audit_src, "the image audit's licence regex changed: re-check the block reasons"
    scope: dict[str, Any] = {"re": re}
    exec(pinned, scope)  # noqa: S102 - the one pinned line, copied verbatim
    agpl = scope["AGPL"]
    status = ms.fast_sam_3d_body_status()
    assert status == CONTRACT["routes"]["GET " + URL_STATUS]["examples"][0]["response"]["fast_sam_3d_body"]
    assert status["pinned_commit"] == ms.FAST_SAM_3D_BODY_PINNED_COMMIT == "d72aa36"
    for reason in status["block_reasons"]:
        assert not agpl.search(reason.encode()), reason
    assert not agpl.search(json.dumps(ms.motion_status(False)).encode())
    for p in PRODUCT_FILES:
        assert not agpl.search(p.read_bytes()), p.name  # the image audit would flag the file itself
    before = len(sys.modules)
    ms.fast_sam_3d_body_status()
    assert len(sys.modules) == before


# ================================================================ 16 status
def test_status_exact_contract(env):
    example = CONTRACT["routes"]["GET " + URL_STATUS]["examples"][0]["response"]
    r = env.get(URL_STATUS)
    assert r.status_code == 200 and r.json() == example and example["camera"]["analysis_open"] is False
    env.open_gate()
    opened = copy.deepcopy(example)
    opened["camera"]["analysis_open"] = True
    r = env.get(URL_STATUS)
    assert r.json() == opened
    assert ms.motion_status(True) == opened and ms.motion_status(False) == example
    assert example["gesture_tier_max"] == 1 and example["gesture_approval"] == "NOT_RUN" and example["face_inference"] is False
    if CHECKER_PATH.exists():
        chk = load_checker()
        chk.validate_response(CONTRACT, ROUTE_OF[URL_STATUS], 200, r.json())
        chk.validate_response(CONTRACT, ROUTE_OF[URL_STATUS], 200, example)


# ================================================================ 19-20 HIVE-298 in an isolated interpreter
CHILD = r'''
import importlib, json, os, sys
root = sys.argv[1]
sys.path.insert(0, root)
imports, opens, connects, pairs, fast_sam = set(), [], [], [], []
EXT = (".task", ".tflite", ".onnx", ".ckpt", ".pt", ".pth", ".safetensors")
FAST = os.path.normcase(r"D:\External Tools\Fast-SAM-3D-Body")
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
        if os.path.normcase(p).startswith(FAST):
            fast_sam.append(["open", p])
    elif event in ("os.listdir", "os.scandir"):
        try:
            p = os.fsdecode(args[0])
        except Exception:
            return
        if os.path.normcase(p).startswith(FAST):
            fast_sam.append([event, p])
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
if len(sys.argv) > 3:
    sys.path.insert(0, sys.argv[2])
    importlib.import_module(sys.argv[3])
from fastapi import FastAPI
from fastapi.testclient import TestClient
from scaffold.coordinator.f17_http import F17Gates
from scaffold.coordinator.routes_f17_motion import build_router
from scaffold.harmonia_channels import motion_session
class Sensors:
    def status(self):
        return {"sensors": {"camera": {"enabled": True}}}
gates = F17Gates()
ctx = {"check_origin": lambda r: None, "check_token": lambda r: None, "require_user_actor": lambda r, d: None,
       "is_guest": lambda: False, "is_stopped": lambda: False, "get_sensors": lambda: Sensors(), "f17_gates": gates}
assert gates.enable_camera(gates.enable_begin(), lambda: None, lambda: None) is True
app = FastAPI()
app.include_router(build_router(ctx))
c = TestClient(app)
hand = [[0.5 + 0.01 * i, 0.5, 0.0] for i in range(21)]
pose = [[0.5, 0.1 + 0.02 * i, 0.9] for i in range(33)]
statuses = [c.get("/api/f17/motion/status").status_code,
            c.post("/api/f17/motion/gestures/detect", json={"frames": [{"t": 0.0, "hands": [hand]}, {"t": 0.1, "hands": []}]}).status_code,
            c.post("/api/f17/motion/reps/count", json={"mode": "squat", "frames": [{"t": 0.0, "pose": pose}, {"t": 0.1, "pose": pose}]}).status_code]
motion_session.fast_sam_3d_body_status()
print(json.dumps({"imports": sorted(imports), "opens": opens, "connects": connects, "pairs": pairs, "statuses": statuses,
                  "fast_sam_touch": fast_sam, "torch_loaded": "torch" in sys.modules}))
'''


def run_child(tmp: Path, *extra: str) -> dict[str, Any]:
    env_vars = {"SYSTEMROOT": os.environ.get("SYSTEMROOT", r"C:\Windows"), "PATH": os.path.dirname(sys.executable)}
    proc = subprocess.run([sys.executable, "-I", "-B", "-c", CHILD, str(ROOT), *extra], env=env_vars, cwd=str(tmp), capture_output=True,
                          text=True, timeout=240)
    assert proc.returncode == 0, proc.stderr[-3000:]
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    assert lines, proc.stderr[-3000:]
    return json.loads(lines[-1])


@pytest.fixture(scope="module")
def clean_child(tmp_path_factory):
    return run_child(tmp_path_factory.mktemp("child"))


def test_hive298_isolated_subprocess(clean_child):
    out = clean_child
    assert out["statuses"] == [200, 200, 200]
    forbidden = sorted({name for name in out["imports"] if name.split(".")[0] in DENYLIST})
    assert forbidden == [], forbidden
    assert out["opens"] == [] and out["connects"] == []  # no model file opened, no socket connect
    assert all(p.startswith("('127.0.0.1',") for p in out["pairs"])  # only the event loop's in-process loopback wake-up pair
    assert "scaffold" in out["imports"]  # the audit hook really saw the product imports


def test_hive298_seeded_control_names_mediapipe(tmp_path):
    seed = tmp_path / "seed"
    (seed / "mediapipe").mkdir(parents=True)
    (seed / "mediapipe" / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
    (seed / "seeded.py").write_text("import mediapipe\n", encoding="utf-8")
    out = run_child(tmp_path, str(seed), "seeded")  # the seed root is on the child's sys.path for this run only
    assert out["statuses"] == [200, 200, 200]
    assert sorted({name for name in out["imports"] if name.split(".")[0] in DENYLIST}) == ["mediapipe"]
    assert str(seed) not in sys.path


# ================================================================ 21, 23 contract
def test_router_contract_validation(env):
    chk = load_checker()
    hands = CONTRACT["examples_wire"]["hand_file"]
    poses = CONTRACT["examples_wire"]["pose_file"]
    seen: set[tuple[str, int]] = set()

    def check(url: str, resp) -> None:
        chk.validate_response(CONTRACT, ROUTE_OF[url], resp.status_code, resp.json())
        seen.add((url, resp.status_code))

    check(URL_STATUS, env.get(URL_STATUS))
    check(URL_STATUS, env.get(URL_STATUS, headers={}))  # 401
    for url, good in ((URL_DETECT, hands), (URL_REPS, {"mode": "squat", **poses})):
        check(url, env.post(url, good, headers={}))  # 401
        check(url, env.post(url, good, headers=WORKER))  # 403
        env.stopped = True
        check(url, env.post(url, good))  # 423
        env.stopped = False
        env.guest = True
        check(url, env.post(url, good))  # 403 guest
        env.guest = False
        check(url, env.post(url, good))  # 409 closed
    env.open_gate()
    for url, good in ((URL_DETECT, hands), (URL_REPS, {"mode": "squat", **poses})):
        check(url, env.post(url, good))  # 200
        check(url, env.post(url, {**good, "image": "AAAA"}))  # 400 extra key
        check(url, env.post(url, {"frames": [{"t": 0.0, "hands": [], "face": []}], "mode": "squat"} if url == URL_REPS else {"frames": [{"t": 0.0, "pixels": 1}]}))
        check(url, env.post(url, b"[1, 2]"))  # 400 not an object
        check(url, env.post(url, b" " * (3 << 20)))  # 413
    check(URL_STATUS, env.get(URL_STATUS))  # 200 with the gate open
    assert {s for _, s in seen} >= {200, 400, 401, 403, 409, 413, 423}
    for bad in (200, 409):  # the checker itself rejects invented keys: the harness is not vacuous
        with pytest.raises(Exception):
            chk.validate_response(CONTRACT, ROUTE_OF[URL_DETECT], bad, {"ok": True, "extra": 1})


def test_generated_request_exact_parity(env):
    chk = load_checker()
    route = ROUTE_OF[URL_DETECT]
    spec = CONTRACT["routes"][route]
    helpers = CONTRACT["request_helpers"]
    ex = next(e for e in spec["examples"] if e["name"] == "one_confirm")

    def resolve(example: dict[str, Any]) -> dict[str, Any]:
        has_req, has_from = "request" in example, "request_from" in example
        if has_req and has_from:
            raise ValueError("request and request_from together")
        if not has_from:
            raise ValueError("no generated source")
        helper = helpers.get(example["request_from"])
        if helper is None or helper.get("route") != route:
            raise ValueError("unknown or foreign request_from")
        return helper

    helper = resolve(ex)
    # a missing, unknown or doubled source is refused
    for broken in ({"name": "x"}, {"name": "x", "request_from": "nope"}, {"name": "x", "request_from": "thumbs_up_hold_16", "request": {}},
                   {"name": "x", "request_from": "thumbs_up_hold_16", "request": {"frames": []}}):
        with pytest.raises(ValueError):
            resolve(broken)
    scope: dict[str, Any] = {"make_hand": th.make_hand, "random": random}
    exec(helper["recipe"], scope)  # noqa: S102 - the contract's own recipe, run with the unchanged make_hand
    raw = json.dumps(scope["body"]).encode("utf-8")
    assert len(raw) <= spec["max_body_bytes"]
    chk.validate(json.loads(raw), spec["body"], CONTRACT["types"], "one_confirm.request")
    env.open_gate()
    r = env.post(URL_DETECT, raw)  # exactly these bytes
    assert r.status_code == 200, r.text
    assert r.json() == ex["response"] and r.json()["gestures"][0]["t"] == 0.6 and r.json()["frames_seen"] == 16
    chk.validate_response(CONTRACT, route, 200, r.json())


# ================================================================ 22 slow body / slow sensor cannot cross a close and re-enable
def asgi_post(app: FastAPI, url: str, body: bytes, *, hold: threading.Event | None = None, entered: threading.Event | None = None) -> tuple[int, Any]:
    sent: list[dict[str, Any]] = []
    state = {"delivered": False}

    async def receive() -> dict[str, Any]:
        if state["delivered"]:
            return {"type": "http.disconnect"}
        if entered is not None:
            entered.set()
        if hold is not None:
            assert await asyncio.to_thread(hold.wait, 10), "held request body was never released"
        state["delivered"] = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http", "path": url,
             "raw_path": url.encode(), "root_path": "", "query_string": b"", "client": ("testclient", 50000), "server": ("testserver", 80),
             "headers": [(b"x-hg-token", b"u"), (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]}
    asyncio.run(app(scope, receive, send))
    status = next(m["status"] for m in sent if m["type"] == "http.response.start")
    payload = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return status, json.loads(payload)


def _small_bodies() -> dict[str, bytes]:
    return {URL_DETECT: json.dumps({"frames": [{"t": i / 15, "hands": []} for i in range(12)]}).encode("utf-8"),
            URL_REPS: json.dumps({"mode": "squat", "frames": [good_pose(i / 15) for i in range(12)]}).encode("utf-8")}


@pytest.mark.parametrize("change", ["kill", "profile_switch", "guest_enter", "guest_exit"])
@pytest.mark.parametrize("held", ["body", "sensor"])
def test_slow_body_cannot_cross_close_reenable(env, monkeypatch, change, held):
    published: list[int] = []
    real_publish = env.gates.publish_motion

    @contextmanager
    def spy(gen):
        with real_publish(gen):
            published.append(gen)
            yield

    monkeypatch.setattr(env.gates, "publish_motion", spy)

    def apply_change() -> None:
        if change == "kill":
            env.gates.close_motion("user_kill_switch")
        else:
            env.gates.profile_changing(change)

    def reopen() -> None:
        env.camera(True)
        assert env.gates.enable_camera(env.gates.enable_begin(), lambda: env.sensors.set_sensor("camera", enabled=True), lambda: None) is True

    for url, body in _small_bodies().items():
        env.open_gate()
        entered, release = threading.Event(), threading.Event()
        if held == "body":
            call = lambda: asgi_post(env.app, url, body, hold=release, entered=entered)  # noqa: E731
        else:
            env.hold = (entered, release)
            call = lambda: asgi_post(env.app, url, body)  # noqa: E731
        out: list[Any] = []
        t = threading.Thread(target=lambda: out.append(call()))
        t.start()
        assert entered.wait(10), "the request never reached the held point"
        apply_change()
        reopen()  # the camera is explicitly switched on again before the held read finishes
        assert env.gates.public_state() == {"analysis_open": True}
        release.set()
        t.join(15)
        env.hold = None
        assert not t.is_alive() and out, (url, held, change)
        assert out[0] == (409, {"detail": MOTION_CLOSED_DETAIL}), (url, held, change, out[0])
        assert published == [], (url, held, change)
        fresh = env.post(url, body)  # a fresh request after the reopen
        assert fresh.status_code == 200, fresh.text
        assert len(published) == 1
        published.clear()


# ================================================================ 24 regression
def test_regression_gestures_unchanged():
    proc = subprocess.run([sys.executable, "-B", "-m", "pytest", "scaffold/harmonia_channels/test_harmonia_channels.py", "-q", "-p", "no:cacheprovider"],
                          cwd=str(ROOT), capture_output=True, text=True, timeout=900)
    assert proc.returncode == 0, proc.stdout[-3000:] + proc.stderr[-1000:]
    diff = subprocess.run(["git", "diff", "--quiet", BASE_COMMIT, "--", "scaffold/harmonia_channels/gestures_and_audit.py",
                           "scaffold/harmonia_channels/approvals_and_uia.py"], cwd=str(ROOT))
    assert diff.returncode == 0
