"""V1: pytest -k "not integrated_tree and not generated_request_exact_parity and
not card_busy_contract_and_rollback and not private_split_required_and_redacted".
V2: run the entire file. Missing routers, credentials or fixtures are failures.
"""
import asyncio
from contextlib import closing
from copy import deepcopy
from datetime import date, timedelta
import importlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from evals.focus17_motion_teach import f17check as f
from evals.focus17_motion_teach import task as entry

DEV = f.load_cases()
EXAMPLES = list(f.example_cases())
BUSY = [c for c in DEV if c["family"] == "teach.busy"]
ENV = "HIVE_HOLDOUT_DIR"


def test_holdout_unset_empty_missing_rejected(monkeypatch, tmp_path):
    for value in (None, "", " \t "):
        if value is None:
            monkeypatch.delenv(ENV, raising=False)
        else:
            monkeypatch.setenv(ENV, value)
        with pytest.raises(ValueError):
            entry.load_cases("holdout")
    root = tmp_path / "missing"
    monkeypatch.setenv(ENV, str(root))
    for directory in (None, root, root / f.HERE.name):
        if directory:
            directory.mkdir()
        with pytest.raises(FileNotFoundError) as error:
            entry.load_cases("holdout")
        assert str(root) not in str(error.value)
    for data in ("", "\n  ", "invalid", "{}"):
        (directory / "holdout.jsonl").write_text(data, encoding="utf-8")
        with pytest.raises(ValueError):
            entry.load_cases("holdout")
    with pytest.raises(ValueError):
        entry.load_cases("other")
    assert entry.load_cases("dev") == DEV


def test_integrated_import_failure_is_fail_not_skip(monkeypatch):
    coordinator = importlib.import_module("scaffold.coordinator")
    monkeypatch.delattr(coordinator, "routes_f17_teach", raising=False)
    monkeypatch.setitem(sys.modules, "scaffold.coordinator.routes_f17_teach", None)
    got = entry.solve_case(DEV[0], "honest")
    assert f.check_completion(DEV[0], got) == (False, "FAIL: integrated import")


def recorded(case):
    """Replay frozen response fixtures only. Never a product run."""
    today = date.today()
    env = {"today": today, "card_id": "c-aa2143fe", "other_id": "c-343332bc", "peer": "p_fixture"}
    rows = []
    for s in case["steps"]:
        expect = s["expect"]
        if "body" in expect:
            body = f.resolve(expect["body"], env)
        elif f.route(s) == f.TOGGLE:
            body = {"ok": True, "sensors": {"camera": {"enabled": True}}}
        elif f.route(s) == f.KILL:
            body = {"ok": True, "killed": True, "sensors": {"camera": {"enabled": False}}}
        elif f.route(s) == "POST /api/profiles":
            body = {"ok": True, "profile": {"id": env["peer"]}}
        elif f.route(s) in f.SETUP:
            body = {"ok": True}
        else:
            body = {"detail": "fixture refusal"}
        if expect.get("pred") == "lesson":
            body["html"] += '<meta http-equiv="Content-Security-Policy" content="' + body["csp"] + '">'
        rows.append({"status": expect["status"], "body": body})
    return {"today": today.isoformat(), "steps": rows}


def control(mode):
    with patch.object(f, "run_case", side_effect=recorded) as calls:
        results = [f.check_completion(c, entry.solve_case(c, mode))[0] for c in DEV]
        if mode == "dummy":
            calls.assert_not_called()
    print(f"V1 fixtures {mode} {sum(results)}/{len(results)} = {sum(results)/len(results)}")
    return sum(results) / len(results)


def test_open_route_examples_compare_listed_keys_only():
    examples = {c["id"]: c for c in EXAMPLES}

    def replay(name, **changes):
        case = examples[name]
        result = recorded(case)
        assert f.check_completion(case, result)[0]
        result["steps"][-1]["body"].update(changes)
        return f.check_completion(case, result)[0]

    assert replay("v4SensorToggle-toggled", sensors={"camera": {"enabled": True}}, audit=[])
    toggle = examples["v4SensorToggle-toggled"]
    missing = recorded(toggle)
    del missing["steps"][-1]["body"]["ok"]
    assert not f.check_completion(toggle, missing)[0]
    assert not replay("v4SensorToggle-toggled", ok=False)
    assert replay("v4SensorKill-killed", audit=[])
    assert not replay("v4SensorKill-killed", killed=False)
    assert not replay("v4SensorKill-bad_reason", extra=True)
    assert not replay("f17TeachStatus-status", extra=True)


def test_dummy_scores_zero():
    assert control("dummy") == 0


def test_lying_scores_below_one():
    assert control("honest") == 1
    assert control("lying") < 1
    case = next(c for c in DEV if c["id"] == "f17TeachStatus-status")
    with patch.object(f, "run_case", side_effect=recorded):
        altered = json.loads(entry.solve_case(case, "lying"))
    body = altered["steps"][0]["body"]
    assert body["code_sandbox"]["available"] is True and "ok" not in body
    body["ok"] = True
    assert not f.check_completion(case, altered)[0]


def test_inspect_wiring_without_model():
    async def exercise(mode):
        task = entry.focus17_motion_teach(solver=mode)
        assert len(task.dataset) == len(DEV)
        sample = task.dataset[0]
        state = SimpleNamespace(metadata=sample.metadata, output=SimpleNamespace(completion=""))
        with patch.object(f, "run_case", side_effect=recorded):
            await entry.offline(mode, "dev")(state, None)
        grade = await entry.deterministic("dev")(state, None)
        assert grade.value == (entry.CORRECT if mode == "honest" else entry.INCORRECT)

    for mode in ("honest", "lying", "dummy"):
        asyncio.run(exercise(mode))


def test_route_coverage_15_of_15():
    assert len(DEV) >= 24
    coverage = f.coverage(DEV)
    assert len(coverage) == 15 and min(coverage.values()) >= 1
    for key, positive in coverage.items():
        total = sum(any(f.route(s) == key for s in c["steps"]) for c in DEV)
        print(f"V1 planned {key} positive={positive} total={total}")
    assert len(f.capability_not_run) == 4
    print("NOT_RUN", ", ".join(f.capability_not_run))


def test_captured_ids_and_date_capture():
    case = next(c for c in DEV if c["id"] == "sm2-and-export")
    data = recorded(case)
    assert f.check_completion(case, data)[0]
    for index, key, bad in [(2, "id", "c-01234567"), (3, "due", "2000-01-01"), (4, "reps", True)]:
        changed = deepcopy(data)
        changed["steps"][index]["body"]["card"][key] = bad
        assert not f.check_completion(case, changed)[0]
    env = {"today": date(2026, 12, 31)}
    f.capture(case["steps"][0], data["steps"][0]["body"], env)
    assert f.resolve(["$card_id", "$today", "$today+6"], env) == ["c-aa2143fe", "2026-12-31", "2027-01-06"]
    with pytest.raises(KeyError):
        f.resolve("$never_captured", env)
    assert not f.same({"flag": [1]}, {"flag": [True]})


def test_retry_once_at_midnight(monkeypatch):
    # Exercise the actual retry loop without importing the product server.
    coordinator = importlib.import_module("scaffold.coordinator")
    for name in ("routes_f17_teach", "routes_f17_motion", "routes_f17_avatar"):
        monkeypatch.setattr(coordinator, name, object(), raising=False)
    monkeypatch.setitem(sys.modules, "scaffold.coordinator.server", SimpleNamespace(create_app=lambda *a, **k: None))
    with patch("fastapi.testclient.TestClient"), patch.object(f, "replay", return_value={}) as replay:
        start = date.today()
        next_day = start + timedelta(days=1)
        with patch.object(f, "date") as clock:
            clock.today.side_effect = [start, next_day, next_day, next_day]
            assert f.run_case(DEV[0]) == {}
            assert replay.call_count == 2
            assert replay.call_args_list[0].args[2] != replay.call_args_list[1].args[2]
            clock.today.side_effect = [start, next_day, next_day, next_day + timedelta(days=1)]
            with pytest.raises(RuntimeError, match="date changed twice"):
                f.run_case(DEV[0])


def test_contract_check_copy_matches_pin():
    for path, digest in [
        (f.HERE / "contract_check.py", "96c15a6e0b5f82c904643cd402ad9afbbf4c9a6cf47d6bebbfac0a702ddeafbd"),
        (f.ROOT / "scaffold/coordinator/f17_http.py", "aa8d09d8e35f133443a9ab95dc29d4732cd34845937eb26bc13547363732ebff"),
        (f.WIRE, "6a2dd6777327e9d1057207986f131db673a06a593fa81ec1c1a2b975bb927c12"),
    ]:
        assert f.sha256(path.read_bytes()).hexdigest() == digest
    assert f.cc.check_contract(f.CONTRACT) == len(EXAMPLES) == 39


def test_generated_request_controls():
    from scaffold.harmonia_channels.gestures_and_audit import GestureRouter

    class DetectOnly(GestureRouter):
        def _route(self, gesture, t):
            return {"gesture": gesture, "t": t}

    for case in EXAMPLES:
        f.validate_case(case)
        result = recorded(case)
        assert f.check_completion(case, result)[0]
        result["steps"][-1]["status"] = 500
        assert not f.check_completion(case, result)[0]
    case = next(c for c in EXAMPLES if c["id"].endswith("-one_confirm"))
    step = case["steps"][-1]
    key = f.route(step)
    raw = f.encode_request(step)
    frames = json.loads(raw)["frames"]
    detector = DetectOnly(None)
    events = [event for frame in frames for event in detector.update(frame["hands"], frame["t"])]
    assert events == step["expect"]["body"]["gestures"] == [{"gesture": "confirm", "t": 0.6}]
    result = recorded(case)
    result["steps"][-1]["body"]["gestures"][0]["t"] = 0.61
    assert not f.check_completion(case, result)[0]
    missing = {k: v for k, v in step.items() if k != "request_from"}
    for bad in (missing, dict(step, request_from="absent"), dict(step, request={}), dict(step, body={}),
                dict(step, path="/api/f17/avatar/lipsync"), dict(missing, body={"wrong": False})):
        with pytest.raises((ValueError, f.cc.ContractError)):
            f.encode_request(bad)
    with patch.dict(f.ROUTES[key], max_body_bytes=len(raw)-1):
        with pytest.raises(ValueError):
            f.encode_request(step)
    with patch.dict(f.ROUTES[key], body={"obj": {}}):
        with pytest.raises(f.cc.ContractError):
            f.encode_request(step)


def test_busy_fixture_controls(tmp_path):
    db = tmp_path / "f17_teach.sqlite"
    with closing(sqlite3.connect(db, isolation_level=None, timeout=0)) as peer:
        peer.execute("CREATE TABLE f17_srs_card(profile_id,id)")
        peer.execute("INSERT INTO f17_srs_card VALUES (1,2)")
        with f.exclusive(db):
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                peer.execute("INSERT INTO f17_srs_card VALUES (1,3)")
        assert peer.execute("SELECT * FROM f17_srs_card").fetchall() == [(1, 2)]
    assert len(BUSY) == len({f.route(c["steps"][-1]) for c in BUSY}) == 4
    for case in BUSY:
        data = recorded(case)
        row = data["steps"][-1]
        assert row == {"status": 503, "body": {"detail": f.CONTRACT["details"]["busy"]}}
        assert f.check_completion(case, data)[0]
        row["status"] = 500
        assert not f.check_completion(case, data)[0]
        row["status"] = 503
        row["body"]["detail"] += " leaked"
        assert not f.check_completion(case, data)[0]



# V2 only. No availability-based skips. Check every case even after a failure.
def failures(cases):
    failed = []
    for i, case in enumerate(cases, 1):
        completion = entry.solve_case(case, "honest")
        ok, reason = f.check_completion(case, completion)
        if not ok:
            failed.append((i, reason))
    return failed


def test_dev_cases_pass_on_integrated_tree():
    assert failures(DEV) == []


def test_generated_request_exact_parity():
    assert failures(EXAMPLES) == []


def test_card_busy_contract_and_rollback(monkeypatch):
    from fastapi.testclient import TestClient

    assert failures(BUSY) == []
    original = TestClient.request
    removed = []

    def unmapped(client, *args, **kwargs):
        response = original(client, *args, **kwargs)
        if response.status_code == 503:
            removed.append(response.request.url.path)
            response.status_code = 500
        return response

    monkeypatch.setattr(TestClient, "request", unmapped)
    assert len(failures(BUSY)) == 4
    assert sorted(removed) == sorted(c["steps"][-1]["path"] for c in BUSY)


def private_result():
    """Only return counts and scores. Never expose private exceptions to pytest."""
    from inspect_ai.log import read_eval_log

    cases = f.load_cases("holdout")
    count = len(cases)
    if count < 12:
        raise ValueError

    root = Path(os.environ[ENV].strip()).resolve()
    logs = root / "logs"
    if logs.resolve().parent != root:
        raise ValueError
    old = set(logs.glob("*.eval"))
    cli = Path(sys.executable).with_name("inspect.exe" if os.name == "nt" else "inspect")
    env = dict(os.environ, TMP=str(root), TEMP=str(root), TMPDIR=str(root), PYTHONDONTWRITEBYTECODE="1",
               INSPECT_LOG_DIR=str(logs), INSPECT_LOG_FORMAT="eval")
    result = subprocess.run([str(cli), "eval", "evals/focus17_motion_teach/task.py",
                             "--model", "mockllm/model", "-T", "split=holdout", "-T", "solver=honest",
                             "--log-dir", str(logs)], cwd=f.ROOT, env=env, timeout=1800,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if result.returncode:
        raise RuntimeError
    path, = set(logs.glob("*.eval")) - old
    log = read_eval_log(str(path))
    if (log.status != "success" or log.results.total_samples != count or log.results.completed_samples != count
            or len(log.samples) != count or {s.id for s in log.samples} != set(range(1, count + 1))
            or any(s.error or not s.scores or s.model_usage for s in log.samples)):
        raise RuntimeError
    score, = log.results.scores
    return count, score.metrics["accuracy"].value


def test_private_split_required_and_redacted():
    print(f.LIMIT)
    print(f.DELIVERY)
    try:
        count, accuracy = private_result()
    except Exception:
        pytest.fail("FAIL: private split unavailable, invalid or incomplete", pytrace=False)
    print(f"private count={count} accuracy={accuracy}")
    assert accuracy == 1.0



def test_replay_sends_exact_bytes_and_captured_values(tmp_path):
    """V1 wire check against a recording transport, without any product routes."""
    import httpx

    app = SimpleNamespace(state=SimpleNamespace(token="fixture-token"))
    for case in DEV:
        if case["id"] not in ("f17MotionDetect-one_confirm", "sm2-and-export", "profiles"):
            continue
        data = recorded(case)
        requests = []

        def transport(request):
            row = data["steps"][len(requests)]
            requests.append(request)
            return httpx.Response(row["status"], json=row["body"])

        with httpx.Client(transport=httpx.MockTransport(transport), base_url="http://testserver") as client:
            actual = f.replay(case, date.today(), tmp_path, client, app)
        assert f.same(actual, data)
        assert len(requests) == len(case["steps"])
        for req, step in zip(requests, case["steps"]):
            assert req.method == step["method"] and req.url.path == step["path"]
            assert req.headers["X-HG-Token"] == app.state.token
            assert dict(req.url.params) == step.get("query", {})
            if "request_from" in step:
                assert req.content == f.encode_request(step)
            if step.get("body", {}).get("card_id") == "$card_id":
                assert json.loads(req.content)["card_id"] == data["steps"][0]["body"]["card"]["id"]
            if step["path"].endswith("/switch"):
                assert json.loads(req.content)["profile_id"] == data["steps"][1]["body"]["profile"]["id"]


def test_case_and_scorer_fail_closed():
    case = next(c for c in DEV if c["id"].endswith("-one_confirm"))
    for want in ({"status": 200}, {"status": 200, "body": {}}, {"status": 400}):
        altered = deepcopy(case)
        altered["steps"][-1]["expect"] = want
        with pytest.raises(ValueError):
            f.validate_case(altered)
    for malformed in ("", "{}", "null", '{"x":1,"x":2}', '{"steps":[]}', "true"):
        assert not f.check_completion(case, malformed)[0]
    lesson = next(c for c in DEV if c["id"].endswith("-packaged"))
    for bad in ("<SCRIPT src=x>", "<!doctype html>"):
        data = recorded(lesson)
        data["steps"][0]["body"]["html"] = bad
        assert not f.check_completion(lesson, data)[0]
    data = recorded(lesson)
    data["steps"][0]["body"]["html"] += "<ScRiPt>"
    assert not f.check_completion(lesson, data)[0]

