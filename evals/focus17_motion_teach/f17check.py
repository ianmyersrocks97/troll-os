"""Deterministic HTTP replay and independent scoring for Focus 17."""
from __future__ import annotations

from contextlib import closing, contextmanager, nullcontext
from datetime import date, timedelta
from hashlib import sha256
from html import unescape
import json
import os
from pathlib import Path
import random
import re
import sqlite3
from tempfile import TemporaryDirectory
from unittest.mock import patch

from . import contract_check as cc

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WIRE = ROOT / "scaffold/interface/genesis/fixtures/focus17-contract.json"
WIRE_BYTES = WIRE.read_bytes()
if sha256(WIRE_BYTES).hexdigest() != "6a2dd6777327e9d1057207986f131db673a06a593fa81ec1c1a2b975bb927c12":
    raise RuntimeError("FAIL: contract pin changed")
CONTRACT = json.loads(WIRE_BYTES)
ROUTES = CONTRACT["routes"]
F17 = {r for r in ROUTES if " /api/f17/" in r}
COURSE = "GET /api/f17/teach/courses/{course_id}"
ADD = "POST /api/f17/teach/cards/add"
TOGGLE = "POST /api/v4/sensors/toggle"
KILL = "POST /api/v4/sensors/kill"
SETUP = {"POST /api/stop", "POST /api/profiles", "POST /api/profiles/switch",
         "POST /api/profiles/guest/enter"}
capability_not_run = ["student code execution", "live camera", "gesture approval", "Chrome render"]
LIMIT = ("holdout separation: same Windows user; separated by location and non-disclosure only; "
         "no OS ACL. This does not establish AGENTS.md ACL compliance.")
DELIVERY = ("Delivery limit: no environment-variable dispatch exists in this harness, "
            "so the conductor gave you the location in this task text.")


def route(step):
    key = step["method"] + " " + step["path"]
    if re.fullmatch(r"GET /api/f17/teach/courses/[^/]+", key):
        return COURSE
    if key not in ROUTES and key not in SETUP:
        raise ValueError("unknown route")
    return key


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate key")
    return dict(pairs)


def load_cases(split="dev"):
    if split == "dev":
        path = HERE / "data/dev.jsonl"
    elif split == "holdout":
        directory = os.environ.get("HIVE_HOLDOUT_DIR", "").strip()
        if not directory:
            raise ValueError("HIVE_HOLDOUT_DIR required")
        path = Path(directory) / HERE.name / "holdout.jsonl"
    else:
        raise ValueError("unknown split")
    try:
        data = path.read_text("utf-8")
    except FileNotFoundError:
        raise FileNotFoundError("required split missing") from None
    except (OSError, UnicodeError):
        raise ValueError("unreadable split") from None
    try:
        cases = [json.loads(line, object_pairs_hook=unique) for line in data.splitlines() if line.strip()]
        if not cases or len({c["id"] for c in cases}) != len(cases):
            raise ValueError
        for case in cases:
            validate_case(case)
    except (KeyError, TypeError, ValueError, AssertionError, AttributeError):
        raise ValueError("empty or invalid split") from None
    if split == "holdout":
        def requests(rows):
            return {json.dumps([{k: v for k, v in step.items() if k not in ("capture", "expect")}
                                for step in c["steps"]], sort_keys=True) for c in rows}

        inputs = requests(cases)
        if len(inputs) != len(cases) or len(inputs) < 12 or inputs & requests(load_cases("dev")):
            raise ValueError("private split too small or duplicated")
    return cases


def validate_case(case):
    if set(case) != {"id", "family", "steps"} or not all(
            isinstance(case[k], str) and case[k].strip() for k in ("id", "family")):
        raise ValueError("case fields")
    if not isinstance(case["steps"], list) or not case["steps"]:
        raise ValueError("steps required")
    fault = case["family"].partition(".")[2]
    if fault not in ("", "busy", "corrupt", "origin", "worker", "profile_changed", "stopped_during_enable"):
        raise ValueError("unknown fault")
    names = {"today"}
    for step in case["steps"]:
        key = route(step)
        if set(step) - {"method", "path", "body", "request", "request_from", "query", "capture", "expect"}:
            raise ValueError("step fields")
        want = step["expect"]
        if (type(want["status"]) is not int or set(want) - {"status", "body", "keys", "pred"}
                or ("pred" in want and want["pred"] not in PREDICATES)
                or ("keys" in want and not isinstance(want["keys"], list))):
            raise ValueError("invalid expectation")
        encode_request(step)
        if "request_from" in step:
            reference, = (ex for ex in ROUTES[key]["examples"] if ex.get("request_from") == step["request_from"])
            if not same(want, {"status": reference.get("status", 200), "body": reference["response"]}):
                raise ValueError("generated request requires exact contract expectation")
        for name, field in step.get("capture", {}).items():
            if (not re.fullmatch(r"[a-zA-Z_]\w*", name) or name in names
                    or not re.fullmatch(r"(json\.)?\w+(\.\w+)*", field)):
                raise ValueError("invalid capture")
            names.add(name)


def resolve(value, env):
    if isinstance(value, dict):
        return {k: resolve(v, env) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, env) for v in value]
    if isinstance(value, str) and value.startswith("$"):
        day = re.fullmatch(r"\$today(?:\+(\d+))?", value)
        if day:
            return (env["today"] + timedelta(days=int(day[1] or 0))).isoformat()
        return env[value[1:]]
    return value


def capture(step, body, env):
    for name, field in step.get("capture", {}).items():
        value = body
        for part in field.removeprefix("json.").split("."):
            value = value[int(part)] if isinstance(value, list) else value[part]
        if name in env or value is None:
            raise ValueError("bad capture")
        env[name] = value


def encode_request(step):
    """Generate only the frozen recipe. Never execute code received from a case."""
    key = route(step)
    spec = ROUTES.get(key, {})
    sources = step.keys() & {"request", "request_from", "body"}
    if len(sources) != int(spec.get("body") is not None or key in SETUP):
        raise ValueError("expected exactly one source on body routes")
    if not sources:
        return None
    if "request_from" in sources:
        helper = CONTRACT["request_helpers"].get(step["request_from"])
        if (not helper or helper["route"] != key
                or helper != json.loads(WIRE_BYTES)["request_helpers"].get(step["request_from"])):
            raise ValueError("unknown or foreign helper")
        from scaffold.harmonia_channels.test_harmonia_channels import make_hand
        # Only the hash-pinned contract above can supply this recipe.
        ns = {"__builtins__": {"range": range}, "make_hand": make_hand, "random": random}
        exec(helper["recipe"], ns)
        body = ns["body"]
    else:
        body = step[next(iter(sources))]
    raw = json.dumps(body, allow_nan=False).encode("utf-8")
    if key in ROUTES:
        if len(raw) > spec["max_body_bytes"]:
            raise ValueError("request exceeds route cap")
        if "request_from" in sources or step["expect"]["status"] != 400:
            cc.validate(json.loads(raw), spec["body"], CONTRACT["types"])
        elif not isinstance(body, dict):
            raise ValueError("negative fixture must be an object")
    return raw


def same(x, y):
    if type(x) in (int, float) and type(y) in (int, float):
        return x == y
    if type(x) is not type(y):
        return False
    if isinstance(x, dict):
        return x.keys() == y.keys() and all(same(x[k], y[k]) for k in x)
    if isinstance(x, list):
        return len(x) == len(y) and all(same(a, b) for a, b in zip(x, y))
    return x == y


def lesson(body):
    html = unescape(body["html"]).lower()
    return (html.startswith("<!doctype html>") and "<script" not in html
            and "content-security-policy" in html and body["csp"] in html
            and body["txt"].strip() and body["bytes"] > 0)


PREDICATES = {
    "lesson": lesson,
    "card_id": lambda b: re.fullmatch(r"c-[0-9a-f]{8}", b["card"]["id"]) is not None,
    "camera_on": lambda b: b["sensors"]["camera"]["enabled"] is True,
    "killed": lambda b: b["killed"] is True and b["sensors"]["camera"]["enabled"] is False,
    "detail": lambda b: bool(b["detail"].strip()),
    "setup": lambda b: b.get("ok") is True,
}


def validate_response(step, status, body):
    key = route(step)
    if key in ROUTES:
        cc.validate_response(CONTRACT, key, status, body)
    elif status != 200 or not isinstance(body, dict):
        raise ValueError("coordinator setup failed")


def check_completion(case, completion):
    """Recompute bindings from raw responses, without trusting solver verdicts."""
    where = "completion"
    try:
        got = json.loads(completion, object_pairs_hook=unique) if isinstance(completion, str) else completion
        if isinstance(got, dict) and got.get("error") == "import":
            return False, "FAIL: integrated import"
        if set(got) != {"today", "steps"} or len(got["steps"]) != len(case["steps"]):
            return False, "FAIL: response count or format"
        env = {"today": date.fromisoformat(got["today"])}
        if env["today"] != date.today():
            return False, "FAIL: date"
        for i, (step, row) in enumerate(zip(case["steps"], got["steps"]), 1):
            where = f"step {i}"
            want = step["expect"]
            if set(row) != {"status", "body"} or type(row["status"]) is not int or row["status"] != want["status"]:
                return False, f"FAIL: {where} status"
            body = row["body"]
            validate_response(step, row["status"], body)
            capture(step, body, env)
            if "body" in want:
                expected = resolve(want["body"], env)
                if want.get("pred") == "lesson":
                    for k in ("html", "txt", "bytes"):
                        if type(body[k]) is not type(expected[k]):
                            return False, f"FAIL: {where} illustrative type"
                        expected[k] = body[k]
                actual = body
                if row["status"] == 200 and ROUTES.get(route(step), {}).get("ok", {}).get("open") is True:
                    actual = {k: body[k] for k in expected}
                if not same(actual, expected):
                    return False, f"FAIL: {where} body"
            if "keys" in want and set(body) != set(want["keys"]):
                return False, f"FAIL: {where} keys"
            if "pred" in want and not PREDICATES[want["pred"]](body):
                return False, f"FAIL: {where} predicate"
        return True, "PASS"
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, AssertionError, OverflowError):
        return False, f"FAIL: {where} contract or format"


@contextmanager
def exclusive(db):
    """Check all rows after releasing the lock, including updates to existing rows."""
    with closing(sqlite3.connect(db, isolation_level=None)) as conn:
        def rows():
            return conn.execute("SELECT * FROM f17_srs_card ORDER BY profile_id,id").fetchall()

        # WAL readers can proceed under BEGIN EXCLUSIVE. Use rollback journaling here.
        if conn.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
            raise RuntimeError("cannot isolate store")
        conn.execute("BEGIN EXCLUSIVE")
        try:
            before = rows()
            if not before:
                raise RuntimeError("missing seed")
            yield
        finally:
            conn.rollback()
        if rows() != before:
            raise RuntimeError("partial card write")


def fault_context(fault, root, headers, state):
    if fault == "busy":
        return exclusive(root / "f17_teach.sqlite")
    if fault == "corrupt":
        sensor = root / "v4_sensors.json"
        if not sensor.is_file():
            raise RuntimeError("missing sensor store")
        sensor.write_bytes(b"{")
    if fault == "origin":
        headers["Origin"] = "https://invalid.example"
    if fault == "worker":
        headers["X-HG-Token"] = state.hive_token
    if fault in ("profile_changed", "stopped_during_enable"):
        from scaffold.coordinator.f17_http import F17Gates
        if fault == "profile_changed":
            original = F17Gates.bound_profile

            def changed(gates, gen):
                gates.profile_changing("verify")
                return original(gates, gen)
            return patch.object(F17Gates, "bound_profile", changed)
        original = F17Gates.enable_camera

        def closed(gates, *args, **kwargs):
            gates.close_motion("verify")
            return original(gates, *args, **kwargs)
        return patch.object(F17Gates, "enable_camera", closed)
    return nullcontext()


def replay(case, today, root, client, app):
    env = {"today": today}
    rows = []
    for i, step in enumerate(case["steps"], 1):
        request = {k: resolve(v, env) for k, v in step.items() if k not in ("expect", "capture")}
        raw = encode_request({**request, "expect": step["expect"]})
        headers = {"X-HG-Token": app.state.token}
        if raw is not None:
            headers["Content-Type"] = "application/json"
        fault = case["family"].partition(".")[2] if i == len(case["steps"]) else ""
        with fault_context(fault, root, headers, app.state):
            response = client.request(step["method"], request["path"], params=request.get("query"),
                                      content=raw, headers=headers)
            body = response.json(object_pairs_hook=unique)
            validate_response(step, response.status_code, body)
            capture(step, body, env)
            rows.append({"status": response.status_code, "body": body})
    return {"today": today.isoformat(), "steps": rows}


def run_case(case, *, private=False):
    # Explicit imports: a missing router must fail even when the app lazily registers routes.
    from scaffold.coordinator import routes_f17_teach, routes_f17_motion, routes_f17_avatar  # noqa: F401
    from scaffold.coordinator.server import create_app
    from fastapi.testclient import TestClient

    validate_case(case)
    for attempt in range(2):
        today = date.today()
        try:
            with TemporaryDirectory(dir=os.environ["HIVE_HOLDOUT_DIR"].strip() if private else None) as tmp:
                root = Path(tmp)
                app = create_app(root, use_dbos=False)
                with TestClient(app) as client:
                    result = replay(case, today, root, client, app)
        except Exception:
            if attempt or today == date.today():
                raise
            continue
        if today == date.today():
            return result
    raise RuntimeError("date changed twice")


def make_step(key, ex):
    cc.validate_request(CONTRACT, key, ex)
    method, path = key.split()
    step = {"method": method, "path": path.format(**ex.get("path", {})),
            "expect": {"status": ex.get("status", 200), "body": ex["response"]}}
    if "request" in ex:
        step["body"] = ex["request"]
    for field in ("request_from", "query"):
        if field in ex:
            step[field] = ex[field]
    if ex.get("illustrative"):
        step["expect"]["pred"] = "lesson"
    if key == ADD and ex["name"] == "added":
        step["capture"] = {"card_id": "json.card.id"}
        step["expect"]["pred"] = "card_id"
    return substitute(step)


def substitute(v):
    if isinstance(v, dict):
        return {k: substitute(x) for k, x in v.items()}
    if isinstance(v, list):
        return [substitute(x) for x in v]
    if isinstance(v, str):
        return {"c-0001": "$card_id", "2026-12-19": "$today", "2026-12-20": "$today+1"}.get(v, v)
    return v


def example_cases():
    for key, spec in ROUTES.items():
        for ex in spec["examples"]:
            name = ex["name"]
            end = make_step(key, ex)
            steps = []
            if spec["auth"] == "sensor" and end["expect"]["status"] == 200:
                steps.append(camera_on())
            if name == "stopped":
                steps.append({"method": "POST", "path": "/api/stop", "body": {}, "expect": {"status": 200}})
            if name in ("reviewed", "one", "exported", "busy"):
                steps.append(make_step(ADD, ROUTES[ADD]["examples"][0]))
            family = key.split("/")[3]
            if name in ("busy", "profile_changed", "stopped_during_enable"):
                family += "." + name
            yield {"id": spec["client"] + "-" + name, "family": family, "steps": steps + [end]}


def camera_on():
    step = make_step(TOGGLE, ROUTES[TOGGLE]["examples"][0])
    step["expect"] = {"status": 200, "pred": "camera_on"}
    return step


def coverage(cases):
    return {r: sum(any(route(s) == r and s["expect"]["status"] == 200 for s in c["steps"])
                   for c in cases) for r in sorted(F17)}

