"""Focus 17 Lane 2 tests: glyph avatar lip-sync timeline, status and router."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scaffold.coordinator import routes_f17_avatar  # noqa: E402
from scaffold.game_forge.project_schema import _check_calm_text  # noqa: E402
from scaffold.harmonia_channels.avatar_puppet import avatar_status, lipsync_timeline  # noqa: E402

CONTRACT = json.loads((ROOT / "scaffold/interface/genesis/fixtures/focus17-contract.json").read_text("utf-8"))
CHECKER = Path("D:/hive-work/focus17-briefs/wave0/f17_contract_check.py")
STATUS = "GET /api/f17/avatar/status"
LIPSYNC = "POST /api/f17/avatar/lipsync"
TOKEN, ORIGIN = "secret-tok", "http://localhost:8765"


def _checker():
    if not CHECKER.exists():
        pytest.skip("f17_contract_check.py is absent")
    spec = importlib.util.spec_from_file_location("f17_contract_check", CHECKER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _app(*, guest: bool = False, stopped: bool = False) -> TestClient:
    def check_origin(request: Request) -> None:
        if request.headers.get("origin") != ORIGIN:
            raise HTTPException(status_code=403, detail="invalid origin")

    def check_token(request: Request) -> None:
        if request.headers.get("x-token") != TOKEN:
            raise HTTPException(status_code=401, detail="invalid token")

    def require_user_actor(request: Request, detail: str) -> None:
        if request.headers.get("x-actor", "user") != "user":
            raise HTTPException(status_code=403, detail=detail)

    ctx = {"check_origin": check_origin, "check_token": check_token, "require_user_actor": require_user_actor,
           "is_guest": lambda: guest, "is_stopped": lambda: stopped}
    app = FastAPI()
    app.include_router(routes_f17_avatar.build_router(ctx))
    return TestClient(app)


def _h(**over: str) -> dict[str, str]:
    h = {"origin": ORIGIN, "x-token": TOKEN, "x-actor": "user"}
    h.update(over)
    return h


def test_lipsync_hello_exact_and_merging():
    out = lipsync_timeline("hello")
    assert out["frames"] == [{"t0": 0.0, "t1": 0.0714, "vowel": "n"},
                             {"t0": 0.0714, "t1": 0.2857, "vowel": "e"},
                             {"t0": 0.2857, "t1": 0.3571, "vowel": "o"}]
    assert out["duration_s"] == 0.3571
    assert out["vowels"] == ["a", "i", "u", "e", "o", "n"]
    assert out["ok"] is True and out["model_calls"] == 0 and out["face_inference"] is False
    example = next(e for e in CONTRACT["routes"][LIPSYNC]["examples"] if e["name"] == "hello")
    assert out == example["response"]
    mmm = lipsync_timeline("mmm")["frames"]
    assert mmm == [{"t0": 0.0, "t1": 0.2143, "vowel": "n"}]
    assert lipsync_timeline("a e")["frames"][0]["vowel"] == "a"
    assert lipsync_timeline("Ａ")["frames"][0]["vowel"] == "a"  # NFKC folds the full-width letter
    assert [lipsync_timeline("hello") for _ in range(3)] == [out] * 3


def test_lipsync_input_refusals():
    for bad in (3, 31, float("nan"), float("inf"), True, "14", None):
        with pytest.raises(ValueError, match="rate_cps must be a number from 4 to 30"):
            lipsync_timeline("hello", rate_cps=bad)
    for bad in ("", "a" * 2001, None, 5):
        with pytest.raises(ValueError) as exc:
            lipsync_timeline(bad)  # type: ignore[arg-type]
        assert str(exc.value) == "text must be 1..2000 characters"
    assert lipsync_timeline("a" * 2000)["duration_s"] == round(2000 / 14.0, 4)
    assert lipsync_timeline("hello", rate_cps=4)["duration_s"] == 1.25
    assert lipsync_timeline("hello", rate_cps=30)["frames"][-1]["t1"] == round(5 / 30, 4)
    cyr = lipsync_timeline("аео")  # Cyrillic look-alikes of a, e, o
    assert [f["vowel"] for f in cyr["frames"]] == ["n"]
    assert cyr["frames"][0]["t1"] == cyr["duration_s"]


def test_avatar_status_contract():
    check = _checker()
    check.validate_response(CONTRACT, STATUS, 200, avatar_status())
    assert avatar_status() == CONTRACT["routes"][STATUS]["examples"][0]["response"]


def test_avatar_status_calm():
    def strings(x):
        if isinstance(x, str):
            yield x
        elif isinstance(x, dict):
            for v in x.values():
                yield from strings(v)
        elif isinstance(x, list):
            for v in x:
                yield from strings(v)

    seen = list(strings(avatar_status())) + list(strings(lipsync_timeline("hello a e i o u")))
    assert seen
    for s in seen:
        _check_calm_text(s, field_name="avatar")


def test_router_ladder_and_caps():
    check = _checker()
    c = _app()

    def ok(route: str, status: int, resp) -> dict:
        body = resp.json()
        assert resp.status_code == status, body
        check.validate_response(CONTRACT, route, status, body)
        return body

    # 401 / 403 (transport errors, Error shape)
    ok(STATUS, 401, c.get("/api/f17/avatar/status", headers=_h(**{"x-token": "wrong"})))
    ok(LIPSYNC, 401, c.post("/api/f17/avatar/lipsync", headers=_h(**{"x-token": "wrong"}), json={"text": "hi"}))
    ok(STATUS, 403, c.get("/api/f17/avatar/status", headers=_h(origin="http://evil.example")))
    # worker: 403 on lipsync, 200 on status
    ok(LIPSYNC, 403, c.post("/api/f17/avatar/lipsync", headers=_h(**{"x-actor": "worker"}), json={"text": "hi"}))
    ok(STATUS, 200, c.get("/api/f17/avatar/status", headers=_h(**{"x-actor": "worker"})))
    # happy paths
    ok(STATUS, 200, c.get("/api/f17/avatar/status", headers=_h()))
    body = ok(LIPSYNC, 200, c.post("/api/f17/avatar/lipsync", headers=_h(), json={"text": "hello"}))
    assert body == lipsync_timeline("hello")
    body = ok(LIPSYNC, 200, c.post("/api/f17/avatar/lipsync", headers=_h(), json={"text": "hello", "rate_cps": 7}))
    assert body["duration_s"] == 0.7143
    # 16 KiB + 1 of invalid JSON: 413, never 400
    big = b"{" + b"x" * (16 * 1024)
    assert len(big) == 16 * 1024 + 1
    ok(LIPSYNC, 413, c.post("/api/f17/avatar/lipsync", headers=_h(), content=big))
    # 400: unknown key, missing text, bad JSON, bad values; details never echo input
    ok(LIPSYNC, 400, c.post("/api/f17/avatar/lipsync", headers=_h(), json={"text": "hi", "extra": 1}))
    ok(LIPSYNC, 400, c.post("/api/f17/avatar/lipsync", headers=_h(), json={"rate_cps": 14}))
    ok(LIPSYNC, 400, c.post("/api/f17/avatar/lipsync", headers=_h(), content=b"{not json"))
    ok(LIPSYNC, 400, c.post("/api/f17/avatar/lipsync", headers=_h(), content=b""))
    too_long = c.post("/api/f17/avatar/lipsync", headers=_h(), json={"text": "a" * 2001})
    assert ok(LIPSYNC, 400, too_long)["detail"] == "text must be 1..2000 characters"
    example = next(e for e in CONTRACT["routes"][LIPSYNC]["examples"] if e["name"] == "too_long")
    assert too_long.json() == example["response"]
    rate = c.post("/api/f17/avatar/lipsync", headers=_h(), json={"text": "hi", "rate_cps": 99})
    assert ok(LIPSYNC, 400, rate)["detail"] == "rate_cps must be a number from 4 to 30"
    ok(LIPSYNC, 400, c.post("/api/f17/avatar/lipsync", headers=_h(), json={"text": 5}))
    ok(LIPSYNC, 400, c.post("/api/f17/avatar/lipsync", headers=_h(), json={"text": "hi", "rate_cps": True}))
    # stateless and public data: a guest session and a STOP latch change nothing here
    for kw in ({"guest": True}, {"stopped": True}):
        c2 = _app(**kw)
        ok(LIPSYNC, 200, c2.post("/api/f17/avatar/lipsync", headers=_h(), json={"text": "hello"}))
        ok(STATUS, 200, c2.get("/api/f17/avatar/status", headers=_h()))


FORBIDDEN = ["mediapipe", "deepface", "fer", "hsemotion", "insightface", "face_recognition", "dlib", "cv2", "torch"]

CHILD = r'''
import sys, json
root = sys.argv[1]
sys.path.insert(0, root)
FORBIDDEN = set(%(forbidden)s)
imports, events = [], []
recording = [False]
def hook(event, args):
    if event == "import":
        imports.append(str(args[0]))
    elif recording[0] and (event == "open" or event.startswith("socket.")):
        events.append(event)
sys.addaudithook(hook)
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
from scaffold.coordinator import routes_f17_avatar
from scaffold.harmonia_channels import avatar_puppet
ctx = {"check_origin": lambda r: None, "check_token": lambda r: None, "require_user_actor": lambda r, d: None,
       "is_guest": lambda: False, "is_stopped": lambda: False}
app = FastAPI(); app.include_router(routes_f17_avatar.build_router(ctx))
c = TestClient(app)
s = c.get("/api/f17/avatar/status").status_code
l = c.post("/api/f17/avatar/lipsync", json={"text": "hello"}).status_code
recording[0] = True
for _ in range(100):
    avatar_puppet.lipsync_timeline("hello")
recording[0] = False
hits = sorted({m.split(".")[0] for m in imports} & FORBIDDEN)
print(json.dumps({"status": s, "lipsync": l, "forbidden_imports": hits, "n_imports": len(imports), "io_events": events}))
''' % {"forbidden": json.dumps(FORBIDDEN)}


@pytest.fixture(scope="module")
def child_result() -> dict:
    proc = subprocess.run([sys.executable, "-I", "-B", "-c", CHILD, str(ROOT)], capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_hive298_isolated_subprocess(child_result):
    assert child_result["status"] == 200 and child_result["lipsync"] == 200
    assert child_result["n_imports"] > 0, "the audit hook saw imports"
    assert child_result["forbidden_imports"] == []


def test_lipsync_pure_call_does_no_io(child_result):
    assert child_result["io_events"] == []
