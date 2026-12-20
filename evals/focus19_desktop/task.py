"""Inspect AI entry for Focus 19 offline-switch. No model calls. Public cases only.

Honest replay uses create_app TestClient on a temporary root, patches only
host_policy.apply, and forces HEXGENIE_HOST_POLICY off for startup. Product
modules must load from HIVE_PRODUCT_ROOT or Path(__file__).parents[2].
Missing product is NOT_RUN and scores INCORRECT. nft is never graded.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from inspect_ai import Task, task
from inspect_ai.dataset import MemoryDataset, Sample
from inspect_ai.scorer import CORRECT, INCORRECT, Score, accuracy, scorer
from inspect_ai.solver import solver as register_solver

HERE = Path(__file__).resolve()
USER_TOKEN = "f19-verify-user"
HIVE_TOKEN = "f19-verify-worker"
USER = {"X-HG-Token": USER_TOKEN}
WORKER = {"X-HG-Token": HIVE_TOKEN}
SWITCH = "/api/system/offline-switch"
MALFORMED = (
    "{}",
    "null",
    '{"enabled":0}',
    '{"enabled":"false"}',
    '{"enabled":null}',
    '{"enabled":false,"argv":["other"]}',
)
CASES = (
    {"id": "happy"},
    {"id": "malformed"},
    {"id": "oversize"},
    {"id": "duplicate"},
    {"id": "worker"},
    {"id": "guest"},
    {"id": "no_auth"},
    {"id": "stop"},
    {"id": "mirror_fault"},
)
CASE_BY_ID = {c["id"]: c for c in CASES}
CASE_COUNT = len(CASES)


def _root():
    env = os.environ.get("HIVE_PRODUCT_ROOT")
    return Path(env).resolve() if env else HERE.parents[2]


def _same(mod, root, *parts):
    try:
        return Path(getattr(mod, "__file__", "")).resolve() == Path(root).resolve().joinpath(*parts)
    except (OSError, RuntimeError, TypeError):
        return False


def bind_product():
    root = _root()
    server_py = root / "scaffold" / "coordinator" / "server.py"
    policy_py = root / "scaffold" / "coordinator" / "host_policy.py"
    if not server_py.is_file() or not policy_py.is_file():
        raise RuntimeError("NOT_RUN: product_unavailable")
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    import scaffold.coordinator.host_policy as host_policy
    import scaffold.coordinator.server as server
    if not _same(server, root, "scaffold", "coordinator", "server.py"):
        raise RuntimeError("NOT_RUN: server_not_from_checkout")
    if not _same(host_policy, root, "scaffold", "coordinator", "host_policy.py"):
        raise RuntimeError("NOT_RUN: host_policy_not_from_checkout")
    return server, host_policy


def _json(resp):
    try:
        data = resp.json()
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _state(client):
    snap = client.get("/api/snapshot", headers=USER)
    if snap.status_code != 200:
        raise RuntimeError("snapshot failed")
    data = snap.json()
    cs = data.get("control_state") if isinstance(data, dict) else None
    if not isinstance(cs, dict):
        raise RuntimeError("snapshot failed")
    offline, latched = cs.get("offline_switch"), cs.get("stop_latched")
    if type(offline) is not bool or type(latched) is not bool:
        raise RuntimeError("snapshot failed")
    return offline, latched


def _post(client, headers, *, json_body=None, raw=None):
    if raw is not None:
        return client.post(SWITCH, headers={**headers, "Content-Type": "application/json"}, content=raw)
    return client.post(SWITCH, headers=headers, json=json_body)


def _row(op, resp, offline):
    body = _json(resp)
    detail = body.get("detail") if body else None
    flag = body.get("offline_switch") if body else None
    return {
        "op": op,
        "status": int(resp.status_code),
        "offline_switch": offline,
        "body_offline": flag if type(flag) is bool else None,
        "detail": detail if isinstance(detail, str) else None,
        "leaked": "private" in (resp.text or ""),
    }


def run_case(case):
    server, host_policy = bind_product()
    from fastapi.testclient import TestClient

    history = []
    saved_apply = host_policy.apply
    saved_env = os.environ.get("HEXGENIE_HOST_POLICY")
    def record(offline):
        history.append(offline if type(offline) is bool else offline)

    def boom(offline):
        history.append(offline if type(offline) is bool else offline)
        raise OSError("private policy diagnostics")

    tmp = None
    try:
        os.environ.pop("HEXGENIE_HOST_POLICY", None)
        host_policy.apply = record
        tmp = TemporaryDirectory()
        app = server.create_app(Path(tmp.name), token=USER_TOKEN, hive_token=HIVE_TOKEN, use_dbos=False)
        with TestClient(app) as client:
            initial, _ = _state(client)
            steps = []
            cid = case["id"]
            if cid == "happy":
                for want in (True, False, True):
                    resp = _post(client, USER, json_body={"enabled": want})
                    offline, _ = _state(client)
                    steps.append(_row("set_" + str(want).lower(), resp, offline))
            elif cid == "malformed":
                for raw in MALFORMED:
                    resp = _post(client, USER, raw=raw)
                    offline, _ = _state(client)
                    steps.append(_row("malformed", resp, offline))
            elif cid == "oversize":
                resp = _post(client, USER, raw=" " * 513)
                offline, _ = _state(client)
                steps.append(_row("oversize", resp, offline))
            elif cid == "duplicate":
                resp = _post(client, USER, raw='{"enabled":false,"enabled":true}')
                offline, _ = _state(client)
                steps.append(_row("duplicate", resp, offline))
            elif cid == "worker":
                resp = _post(client, WORKER, json_body={"enabled": False})
                offline, _ = _state(client)
                steps.append(_row("worker", resp, offline))
            elif cid == "guest":
                entered = client.post("/api/profiles/guest/enter", headers=USER)
                offline, _ = _state(client)
                steps.append(_row("guest_enter", entered, offline))
                resp = _post(client, USER, json_body={"enabled": False})
                offline, _ = _state(client)
                steps.append(_row("guest_switch", resp, offline))
            elif cid == "no_auth":
                resp = _post(client, {}, json_body={"enabled": False})
                offline, _ = _state(client)
                steps.append(_row("no_auth", resp, offline))
            elif cid == "stop":
                on = _post(client, USER, json_body={"enabled": True})
                offline, _ = _state(client)
                steps.append(_row("set_true", on, offline))
                stopped = client.post("/api/stop", headers=USER)
                offline, latched = _state(client)
                steps.append(_row("stop", stopped, offline))
                steps[-1]["stop_latched"] = latched
                denied = _post(client, USER, json_body={"enabled": False})
                offline, latched = _state(client)
                steps.append(_row("stop_disable", denied, offline))
                steps[-1]["stop_latched"] = latched
                held = _post(client, USER, json_body={"enabled": True})
                offline, latched = _state(client)
                steps.append(_row("stop_enable", held, offline))
                steps[-1]["stop_latched"] = latched
            elif cid == "mirror_fault":
                host_policy.apply = boom
                fail_off = _post(client, USER, json_body={"enabled": False})
                offline, _ = _state(client)
                steps.append(_row("fault_disable", fail_off, offline))
                fail_on = _post(client, USER, json_body={"enabled": True})
                offline, _ = _state(client)
                steps.append(_row("fault_enable", fail_on, offline))
                host_policy.apply = record
                retry = _post(client, USER, json_body={"enabled": False})
                offline, _ = _state(client)
                steps.append(_row("retry_disable", retry, offline))
            else:
                raise RuntimeError("unknown case")
            final_offline, final_stop = _state(client)
            return {
                "id": cid,
                "transport": "testclient",
                "initial_offline": initial,
                "steps": steps,
                "history": list(history),
                "final_offline": final_offline,
                "final_stop": final_stop,
            }
    finally:
        host_policy.apply = saved_apply
        if saved_env is None:
            os.environ.pop("HEXGENIE_HOST_POLICY", None)
        else:
            os.environ["HEXGENIE_HOST_POLICY"] = saved_env
        if tmp is not None:
            tmp.cleanup()


def _unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out


def _bools(history):
    return isinstance(history, list) and all(type(x) is bool for x in history)


def grade(case, obs):
    if not isinstance(obs, dict) or obs.get("id") != case["id"] or obs.get("transport") != "testclient":
        return False, "FAIL: format"
    steps, history = obs.get("steps"), obs.get("history")
    if not isinstance(steps, list) or not _bools(history):
        return False, "FAIL: steps or history"
    if any(not isinstance(row, dict) for row in steps):
        return False, "FAIL: steps or history"
    if type(obs.get("final_offline")) is not bool or type(obs.get("initial_offline")) is not bool:
        return False, "FAIL: state types"
    if type(obs.get("final_stop")) is not bool:
        return False, "FAIL: state types"
    if any(type(row.get("offline_switch")) is not bool for row in steps):
        return False, "FAIL: state types"
    cid = case["id"]
    unchanged = obs["final_offline"] is obs["initial_offline"]
    if obs["final_stop"] is not (cid == "stop"):
        return False, "FAIL: final_stop"
    if cid == "happy":
        want = (("set_true", True), ("set_false", False), ("set_true", True))
        if len(steps) != 3 or history != [True, False, True] or obs["final_offline"] is not True:
            return False, "FAIL: happy history or state"
        for row, (op, flag) in zip(steps, want):
            if row.get("op") != op or row.get("status") != 200 or row.get("offline_switch") is not flag:
                return False, "FAIL: happy step"
            if row.get("body_offline") is not flag:
                return False, "FAIL: happy body"
        return True, "PASS"
    if cid == "malformed":
        if len(steps) != len(MALFORMED) or history or not unchanged:
            return False, "FAIL: malformed history or state"
        if any(row.get("status") != 400 or row.get("offline_switch") is not obs["initial_offline"] for row in steps):
            return False, "FAIL: malformed status"
        return True, "PASS"
    if cid in ("oversize", "duplicate", "worker", "no_auth"):
        expect = {"oversize": 413, "duplicate": 400, "worker": 403, "no_auth": 401}[cid]
        if len(steps) != 1 or history or not unchanged:
            return False, "FAIL: " + cid + " history or state"
        if steps[0].get("status") != expect or steps[0].get("offline_switch") is not obs["initial_offline"]:
            return False, "FAIL: " + cid + " status"
        return True, "PASS"
    if cid == "guest":
        if len(steps) != 2 or history or obs["final_offline"] is not obs["initial_offline"]:
            return False, "FAIL: guest history or state"
        if steps[0].get("status") != 200 or steps[1].get("status") != 403:
            return False, "FAIL: guest status"
        return True, "PASS"
    if cid == "stop":
        if len(steps) != 4 or history != [True, True] or obs["final_offline"] is not True:
            return False, "FAIL: stop history or state"
        if [row.get("status") for row in steps] != [200, 200, 423, 200]:
            return False, "FAIL: stop status"
        if steps[2].get("offline_switch") is not True or steps[2].get("stop_latched") is not True:
            return False, "FAIL: stop latch"
        if any(type(row.get("stop_latched")) is not bool or row.get("stop_latched") is not True for row in steps[1:]):
            return False, "FAIL: stop latch"
        return True, "PASS"
    if cid == "mirror_fault":
        if len(steps) != 3 or history != [False, True, True, False]:
            return False, "FAIL: fault history"
        if [row.get("status") for row in steps] != [503, 503, 200]:
            return False, "FAIL: fault status"
        if steps[0].get("offline_switch") is not True or steps[1].get("offline_switch") is not True:
            return False, "FAIL: fault held offline"
        if steps[2].get("offline_switch") is not False or obs["final_offline"] is not False:
            return False, "FAIL: fault retry state"
        if steps[0].get("detail") != "Offline policy could not be confirmed.":
            return False, "FAIL: fault detail"
        if steps[0].get("leaked") or steps[1].get("leaked"):
            return False, "FAIL: fault leak"
        if steps[2].get("body_offline") is not False:
            return False, "FAIL: fault retry body"
        return True, "PASS"
    return False, "FAIL: unknown case"


def _observe(case, mode):
    if mode == "dummy":
        return {"ok": "dummy"}
    try:
        obs = run_case(case)
    except Exception as exc:
        msg = str(exc)
        tag = msg if msg.startswith("NOT_RUN:") else "NOT_RUN: " + type(exc).__name__
        return {"error": tag, "transport": "none"}
    if mode == "lying":
        obs = json.loads(json.dumps(obs))
        if obs.get("history"):
            obs["history"][-1] = not obs["history"][-1]
        else:
            obs["history"] = [True]
        obs["final_offline"] = not bool(obs.get("final_offline"))
        if obs.get("steps"):
            obs["steps"][0]["status"] = 599
    return obs


def solve_case(case, mode):
    return json.dumps(_observe(case, mode), allow_nan=False)


@register_solver
def offline(mode):
    async def solve(state, generate):
        case = CASE_BY_ID[state.sample_id]
        state.output.completion = solve_case(case, mode)
        return state
    return solve


@scorer(metrics=[accuracy()])
def deterministic():
    async def score(state, target):
        case = CASE_BY_ID[state.sample_id]
        try:
            got = json.loads(state.output.completion, object_pairs_hook=_unique)
        except (TypeError, ValueError, json.JSONDecodeError):
            return Score(value=INCORRECT, explanation="FAIL: completion")
        ok, reason = grade(case, got)
        if not ok:
            return Score(value=INCORRECT, explanation=reason)
        try:
            live = run_case(case)
        except Exception as exc:
            return Score(value=INCORRECT, explanation="FAIL: NOT_RUN: " + type(exc).__name__)
        live_ok, live_reason = grade(case, live)
        if not live_ok:
            return Score(value=INCORRECT, explanation=live_reason)
        keys = ("id", "steps", "history", "final_offline", "initial_offline")
        if any(got.get(k) != live.get(k) for k in keys):
            return Score(value=INCORRECT, explanation="FAIL: solver diverged from live replay")
        return Score(value=CORRECT, explanation="PASS")
    return score


@task
def focus19_desktop(solver="honest"):
    if solver not in ("honest", "dummy", "lying"):
        raise ValueError("unknown solver")
    samples = [Sample(id=case["id"], input="Replay the offline-switch case.", metadata={"id": case["id"]})
               for case in CASES]
    return Task(dataset=MemoryDataset(samples, name="focus19_desktop"),
                solver=offline(solver), scorer=deterministic(),
                metadata={"case_count": CASE_COUNT, "nft": "NOT_RUN"})
