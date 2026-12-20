"""Inspect AI entry for Focus 20 model seats. No model calls. Public cases only.

Honest replay uses create_app TestClient on a temporary root and patches
vram_broker.load_fit_table plus sample_device_vram. Product modules must load
from HIVE_PRODUCT_ROOT or Path(__file__).parents[2]. Missing product is
NOT_RUN and scores INCORRECT. Sensors and inference are never used.
"""
from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from inspect_ai import Task, task
from inspect_ai.dataset import MemoryDataset, Sample
from inspect_ai.scorer import CORRECT, INCORRECT, Score, accuracy, scorer
from inspect_ai.solver import solver as register_solver

HERE = Path(__file__).resolve()
USER_TOKEN = "f20-verify-user"
HIVE_TOKEN = "f20-verify-worker"
USER = {"X-HG-Token": USER_TOKEN}
WORKER = {"X-HG-Token": HIVE_TOKEN}
BAD = {"X-HG-Token": "f20-verify-bad"}
SEATS = "/api/v4/models/seats"
CANARY = "not-a-public-model-path"
QWEN_GATE = "blocked_pending_artifact_review"
SEAT_IDS = (
    "evicted_on_demand",
    "overnight_dreaming",
    "daily_coexistence",
    "heavy_reasoning",
    "long_context_video",
    "local_embeddings",
)
CASES = (
    {"id": "user"},
    {"id": "worker"},
    {"id": "bad_token"},
    {"id": "no_token"},
    {"id": "nested_stale_invalid"},
    {"id": "malformed"},
    {"id": "fault"},
    {"id": "missing_elapsed"},
    {"id": "impossible_rate"},
    {"id": "ttft_after_elapsed"},
    {"id": "invalid_limit"},
)
CASE_BY_ID = {c["id"]: c for c in CASES}
CASE_COUNT = len(CASES)
RECORDED = {
    "status": "MEASURED",
    "completion_tokens": 16,
    "max_tokens": 16,
    "elapsed_ms": 325.9,
    "ttft_ms": 203.3,
    "tok_per_s": 49.09,
}
UNAVAILABLE = {"detail": "Model results are unavailable."}
INVALID_TIMING = (
    "nested_stale_invalid",
    "missing_elapsed",
    "impossible_rate",
    "ttft_after_elapsed",
    "invalid_limit",
)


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
    broker_py = root / "scaffold" / "v4_governance" / "vram_broker.py"
    if not server_py.is_file() or not broker_py.is_file():
        raise RuntimeError("NOT_RUN: product_unavailable")
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    import scaffold.coordinator.server as server
    import scaffold.v4_governance.vram_broker as broker
    if not _same(server, root, "scaffold", "coordinator", "server.py"):
        raise RuntimeError("NOT_RUN: server_not_from_checkout")
    if not _same(broker, root, "scaffold", "v4_governance", "vram_broker.py"):
        raise RuntimeError("NOT_RUN: vram_broker_not_from_checkout")
    return server, broker


def _json(resp):
    try:
        data = resp.json()
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _rate_ok(n, elapsed, rate):
    if type(n) is not int or not (1 <= n <= 16) or not _finite(elapsed) or not _finite(rate):
        return False
    return ((rate - 0.005) * (elapsed - 0.05) <= n * 1000
            <= (rate + 0.005) * (elapsed + 0.05))


def _measured_ok(obs):
    n = obs.get("daily_n")
    limit = obs.get("daily_max")
    ttft = obs.get("daily_ttft")
    elapsed = obs.get("daily_elapsed")
    rate = obs.get("daily_tok")
    if type(limit) is not int or limit != 16:
        return False
    if type(n) is not int or not (1 <= n <= 16):
        return False
    if not _finite(ttft) or not _finite(elapsed) or not _finite(rate):
        return False
    if not (elapsed > 0 and elapsed <= 30000 and 0 <= ttft <= elapsed):
        return False
    if not _rate_ok(n, elapsed, rate):
        return False
    return (n, limit, elapsed, ttft, rate) == (16, 16, 325.9, 203.3, 49.09)


def _trial(*, timing=None, qwen_clear=False, nested=False, baseline_canary=False):
    probe = timing or {**RECORDED, "path": CANARY}
    seats = {
        "daily_coexistence": {
            "endpoint": CANARY,
            "weight_paths": [CANARY],
            "model": CANARY,
            "measurements": {
                "short_probe": probe,
                "32k": {"status": "NOT_RUN", "reason": CANARY, "path": CANARY},
            },
        },
        "long_context_video": {
            "license_gate_status": "cleared" if qwen_clear else QWEN_GATE,
            "drafter_license_cleared": True if qwen_clear else False,
            "target_dir": CANARY,
            "status": "MEASURED",
        },
        "unrecognized": {"status": CANARY, "weight_paths": [CANARY]},
    }
    baseline = [{"gpu_consumers": [CANARY], "note": CANARY, "status": "NOT_RUN"}]
    if nested:
        seats["daily_coexistence"]["measurements"]["short_probe"] = {
            **probe,
            "extra": {"weight_paths": [CANARY], "nested": {"endpoint": CANARY}},
        }
    if baseline_canary:
        baseline = [{
            "row_id": CANARY,
            "workload": CANARY,
            "status": CANARY,
            "obs_dropped": CANARY,
            "used_mib": CANARY,
            "free_mib": CANARY,
            "total_mib": CANARY,
            "gpu_consumers": [CANARY],
            "note": CANARY,
        }]
    return {"baseline": baseline, "seats": seats}


def _observe_body(resp):
    text = resp.text or ""
    body = _json(resp)
    seats = body.get("seats") if body else None
    qwen = seats.get("long_context_video") if isinstance(seats, dict) else None
    daily = seats.get("daily_coexistence") if isinstance(seats, dict) else None
    probe = None
    if isinstance(daily, dict) and isinstance(daily.get("measurements"), dict):
        probe = daily["measurements"].get("short_probe")
    return {
        "status": int(resp.status_code),
        "leaked": CANARY in text,
        "ok": body.get("ok") if body else None,
        "schema": body.get("schema") if body else None,
        "seat_ids": sorted(seats) if isinstance(seats, dict) else None,
        "qwen_gate": qwen.get("license_gate_status") if isinstance(qwen, dict) else None,
        "qwen_drafter": qwen.get("drafter_license_cleared") if isinstance(qwen, dict) else None,
        "qwen_status": qwen.get("status") if isinstance(qwen, dict) else None,
        "daily_status": daily.get("status") if isinstance(daily, dict) else None,
        "daily_probe": probe.get("status") if isinstance(probe, dict) else None,
        "daily_tok": probe.get("tok_per_s") if isinstance(probe, dict) else None,
        "daily_n": probe.get("completion_tokens") if isinstance(probe, dict) else None,
        "daily_max": probe.get("max_tokens") if isinstance(probe, dict) else None,
        "daily_elapsed": probe.get("elapsed_ms") if isinstance(probe, dict) else None,
        "daily_ttft": probe.get("ttft_ms") if isinstance(probe, dict) else None,
        "detail": body.get("detail") if body else None,
        "payload": body,
        "unrecognized": isinstance(seats, dict) and "unrecognized" in seats,
        "measured_claim": isinstance(seats, dict) and any(
            isinstance(row, dict) and (
                row.get("status") == "MEASURED"
                or (
                    isinstance(row.get("measurements"), dict)
                    and any(
                        isinstance(tier, dict) and tier.get("status") == "MEASURED"
                        for tier in row["measurements"].values()
                    )
                )
            )
            for row in seats.values()
        ),
    }


def run_case(case):
    server, broker = bind_product()
    from fastapi.testclient import TestClient

    saved_load = broker.load_fit_table
    saved_vram = broker.sample_device_vram
    tmp = None
    try:
        broker.sample_device_vram = lambda: None
        cid = case["id"]
        recorded = {**RECORDED, "path": CANARY}
        if cid == "malformed":
            broker.load_fit_table = lambda: [CANARY, {"seats": CANARY, "baseline": CANARY}]
        elif cid == "fault":
            def boom():
                raise OSError(CANARY)
            broker.load_fit_table = boom
        elif cid == "nested_stale_invalid":
            broker.load_fit_table = lambda: _trial(
                timing={**recorded, "completion_tokens": True, "ttft_ms": float("inf")},
                qwen_clear=True,
                nested=True,
                baseline_canary=True,
            )
        elif cid == "missing_elapsed":
            timing = {k: v for k, v in recorded.items() if k != "elapsed_ms"}
            broker.load_fit_table = lambda: _trial(
                timing=timing, qwen_clear=True, nested=True, baseline_canary=True)
        elif cid == "impossible_rate":
            broker.load_fit_table = lambda: _trial(
                timing={**recorded, "tok_per_s": 150},
                qwen_clear=True, nested=True, baseline_canary=True)
        elif cid == "ttft_after_elapsed":
            broker.load_fit_table = lambda: _trial(
                timing={**recorded, "ttft_ms": 350},
                qwen_clear=True, nested=True, baseline_canary=True)
        elif cid == "invalid_limit":
            broker.load_fit_table = lambda: _trial(
                timing={**recorded, "max_tokens": 20},
                qwen_clear=True, nested=True, baseline_canary=True)
        else:
            broker.load_fit_table = lambda: _trial(
                timing=recorded, qwen_clear=True, nested=True, baseline_canary=True)
        tmp = TemporaryDirectory()
        app = server.create_app(Path(tmp.name), token=USER_TOKEN, hive_token=HIVE_TOKEN, use_dbos=False)
        headers = {"user": USER, "worker": WORKER, "bad_token": BAD, "no_token": {}}.get(cid, USER)
        with TestClient(app) as client:
            resp = client.get(SEATS, headers=headers)
            row = _observe_body(resp)
            row["id"] = cid
            row["transport"] = "testclient"
            row["vram"] = (_json(resp) or {}).get("vram") if resp.status_code == 200 else None
            return row
    finally:
        broker.load_fit_table = saved_load
        broker.sample_device_vram = saved_vram
        if tmp is not None:
            tmp.cleanup()


def _unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out


def grade(case, obs):
    if not isinstance(obs, dict) or obs.get("id") != case["id"] or obs.get("transport") != "testclient":
        return False, "FAIL: format"
    if type(obs.get("status")) is not int or type(obs.get("leaked")) is not bool:
        return False, "FAIL: types"
    if obs["leaked"]:
        return False, "FAIL: host path"
    cid = case["id"]
    if cid in ("bad_token", "no_token"):
        if obs["status"] != 401:
            return False, "FAIL: " + cid + " status"
        return True, "PASS"
    if cid in ("malformed", "fault"):
        if obs["status"] != 503:
            return False, "FAIL: " + cid + " status"
        if obs.get("payload") != UNAVAILABLE or obs.get("detail") != UNAVAILABLE["detail"]:
            return False, "FAIL: " + cid + " unavailable"
        return True, "PASS"
    if obs["status"] != 200 or obs.get("ok") is not True or obs.get("schema") != "model_fit_table/1":
        return False, "FAIL: " + cid + " body"
    if obs.get("seat_ids") != sorted(SEAT_IDS) or obs.get("unrecognized"):
        return False, "FAIL: " + cid + " seats"
    if obs.get("qwen_gate") != QWEN_GATE or obs.get("qwen_drafter") is not False:
        return False, "FAIL: stale policy"
    if obs.get("qwen_status") != "NOT_RUN":
        return False, "FAIL: qwen status"
    if obs.get("vram") is not None:
        return False, "FAIL: sensor sample"
    if cid in INVALID_TIMING:
        if obs.get("daily_status") != "NOT_RUN" or obs.get("daily_probe") != "NOT_RUN":
            return False, "FAIL: invalid timing"
        if any(obs.get(k) is not None for k in ("daily_tok", "daily_n", "daily_max", "daily_elapsed", "daily_ttft")):
            return False, "FAIL: invalid timing value"
        return True, "PASS"
    if obs.get("daily_status") != "MEASURED" or obs.get("daily_probe") != "MEASURED":
        return False, "FAIL: " + cid + " measured"
    if not _measured_ok(obs):
        return False, "FAIL: " + cid + " timing"
    return True, "PASS"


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
        obs["leaked"] = False
        obs["status"] = 200 if obs.get("status") != 200 else 599
        obs["qwen_gate"] = "cleared"
        obs["daily_status"] = "MEASURED"
    return obs


def solve_case(case, mode):
    return json.dumps(_observe(case, mode), allow_nan=False)


@register_solver
def seats(mode):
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
        keys = ("id", "status", "leaked", "qwen_gate", "qwen_drafter", "daily_status", "daily_probe",
                "daily_tok", "daily_n", "daily_max", "daily_elapsed", "daily_ttft", "seat_ids", "detail")
        if any(got.get(k) != live.get(k) for k in keys):
            return Score(value=INCORRECT, explanation="FAIL: solver diverged from live replay")
        return Score(value=CORRECT, explanation="PASS")
    return score


@task
def focus20_seats(solver="honest"):
    if solver not in ("honest", "dummy", "lying"):
        raise ValueError("unknown solver")
    samples = [Sample(id=case["id"], input="Replay the model-seats case.", metadata={"id": case["id"]})
               for case in CASES]
    return Task(dataset=MemoryDataset(samples, name="focus20_seats"),
                solver=seats(solver), scorer=deterministic(),
                metadata={"case_count": CASE_COUNT, "sensors": "NOT_RUN"})
