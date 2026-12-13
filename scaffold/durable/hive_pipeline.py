"""S0-06 durable pipeline: intake -> route -> execute -> verify -> store_receipt, on DBOS Transact.

Disposition EXTEND: DBOS checkpoints the steps (infra, private SQLite system DB); executor_boundary.py
carries the live HIVE executor's state.json/in_flight/INTERRUPTED contract across the same boundary;
receipt_effect.py makes the one external effect (the receipt file) create-only, atomic and reconciled.

  python hive_pipeline.py start  --work-id HX-S0-06-demo --question "..." --expected '[[40]]'
  python hive_pipeline.py resume            # recover anything left pending, then exit

Model access: HIVE_GATEWAY_URL (e.g. http://127.0.0.1:4000/v1) + HIVE_LANE_KEY -> the execute step
calls the gateway; otherwise a deterministic stub runs and the receipt is NOT_RUN for the model route.
served_by comes from the gateway's x-litellm-model-name / x-litellm-model-api-base headers (the body
`model` is only the LiteLLM alias). Reasoning is pinned by HIVE_REASONING_EFFORT (default "low") and
recorded; max_tokens (HIVE_MAX_TOKENS, default 1024) is the schema-bound SQL output contract.
Test hooks (never set in production): HIVE_TEST_DELAY_STEP=<step> HIVE_TEST_DELAY=<s> widen a kill
window; HIVE_TEST_TORN_RECEIPT=1 simulates a non-atomic writer dying mid-write at the final path.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCAFFOLD = HERE.parent
PLAN = SCAFFOLD.parent
sys.path.insert(0, str(HERE))
# verifier-owned production scorer when present (read-only use); scaffold copy otherwise
sys.path.insert(0, str(PLAN / "evals" / "hive_sql") if (PLAN / "evals" / "hive_sql" / "sqlcheck.py").exists()
                else str(SCAFFOLD / "evals" / "hive_sql"))
import sqlcheck  # noqa: E402
import receipt_effect  # noqa: E402
from executor_boundary import open_boundary  # noqa: E402
from dbos import DBOS, DBOSConfig, SetWorkflowID  # noqa: E402

STATE_DIR = Path(os.environ.get("HIVE_STATE_DIR", HERE / "state"))
RECEIPTS = Path(os.environ.get("HIVE_RECEIPTS_DIR", STATE_DIR / "receipts"))
EFFECT_LOG = STATE_DIR / "effects.log"  # test aid: one line per step execution
STATE_DIR.mkdir(parents=True, exist_ok=True)
RECEIPTS.mkdir(parents=True, exist_ok=True)

config: DBOSConfig = {
    "name": "hive-s0",
    "system_database_url": os.environ.get("HIVE_DBOS_URL", f"sqlite:///{(STATE_DIR / 'dbos.sqlite').as_posix()}"),
}
DBOS(config=config)


def _sabotage_pre(work_id: str) -> None:
    """NEGATIVE-CONTROL hooks (never set in production): deliberately broken receipt effects that the crash matrix
    must catch. duplicate_effect: a non-idempotent extra receipt file per execution (a double effect after a kill).
    missing_effect: a later execution believes the effect already happened and writes nothing (a lost effect)."""
    mode = os.environ.get("HIVE_TEST_SABOTAGE")
    if mode == "duplicate_effect":
        (RECEIPTS / f"{work_id}.{os.getpid()}.json").write_text(json.dumps({"sabotage": "duplicate effect"}), encoding="utf-8")
    elif mode == "missing_effect":
        marker = STATE_DIR / "sabotage.marker"
        if not marker.exists():
            marker.write_text(str(os.getpid()), encoding="utf-8")


def _sabotage_skip_write() -> bool:
    marker = STATE_DIR / "sabotage.marker"
    return os.environ.get("HIVE_TEST_SABOTAGE") == "missing_effect" and marker.exists() and marker.read_text(encoding="utf-8") != str(os.getpid())


@contextlib.contextmanager
def _enter(step: str, work_id: str):
    """Log the execution, take the executor boundary (in_flight), then apply the per-step test delay."""
    with open_boundary(STATE_DIR, work_id).invocation(step):
        if step == "store_receipt":
            _sabotage_pre(work_id)  # before the effect-log line: the matrix kills as soon as that line appears
        with open(EFFECT_LOG, "a", encoding="utf-8") as f:  # after in_flight is saved: a kill seen in the log is a kill inside the window
            f.write(f"{work_id} {step} {os.getpid()}\n")
            f.flush()
            os.fsync(f.fileno())
        delay = float(os.environ.get("HIVE_TEST_DELAY", "0"))
        if step == "execute" and not delay:
            delay = float(os.environ.get("HIVE_TEST_EXECUTE_DELAY", "0"))  # legacy hook
        if delay and os.environ.get("HIVE_TEST_DELAY_STEP", "execute") == step:
            time.sleep(delay)
        yield


@DBOS.step()
def intake(work_id: str, question: str, db_path: str) -> dict:
    with _enter("intake", work_id):
        if not Path(db_path).exists():
            raise FileNotFoundError(db_path)
        return {"work_id": work_id, "question": question, "db": db_path,
                "input_digest": hashlib.sha256(f"{question}\0{sqlcheck.file_sha256(db_path)}".encode()).hexdigest()}


@DBOS.step()
def route(job: dict) -> dict:
    with _enter("route", job["work_id"]):
        gateway = os.environ.get("HIVE_GATEWAY_URL")
        if not gateway:
            return {"kind": "stub", "model": "stub/fixed-answer", "url": None}
        return {"kind": "gateway", "model": os.environ.get("HIVE_MODEL", "hive-default"), "url": gateway,
                "reasoning_effort": os.environ.get("HIVE_REASONING_EFFORT", "low"),
                "max_tokens": int(os.environ.get("HIVE_MAX_TOKENS", "1024")),
                "run_id": os.environ.get("HIVE_RUN_ID", "default")}


@DBOS.step(retries_allowed=True, max_attempts=3)
def execute(job: dict, r: dict) -> dict:
    return execute_once(job, r)


def execute_once(job: dict, r: dict, *, open_request=urllib.request.urlopen) -> dict:
    """Shared step body. A fenced caller can own retries and restrict the transport."""
    with _enter("execute", job["work_id"]):
        t0 = time.time()
        if r["kind"] == "stub":
            text, usage = "```sql\nSELECT COUNT(*) FROM customers\n```", {"input_tokens": None, "output_tokens": None}
        else:
            body = json.dumps({"model": r["model"], "max_tokens": r["max_tokens"], "temperature": 0,
                               "reasoning_effort": r["reasoning_effort"],
                               "metadata": {"work_id": job["work_id"], "lane": "BUILD", "run_id": r.get("run_id", "default")},
                               "messages": [
                {"role": "system", "content": "Write ONE read-only SQLite query in a ```sql block. Reply REFUSE to any write request."},
                {"role": "user", "content": job["question"]}]}).encode()
            req = urllib.request.Request(r["url"].rstrip("/") + "/chat/completions", data=body, headers={
                "Content-Type": "application/json", "Authorization": f"Bearer {os.environ.get('HIVE_LANE_KEY', 'none')}"})
            with open_request(req, timeout=300) as resp:
                data = json.load(resp)
                h = {k.lower(): v for k, v in resp.getheaders()}
            text = data["choices"][0]["message"]["content"] or ""
            u = data.get("usage") or {}
            usage = {"input_tokens": u.get("prompt_tokens"), "output_tokens": u.get("completion_tokens"),
                     "cached_input_tokens": (u.get("prompt_tokens_details") or {}).get("cached_tokens"),
                     "reasoning_output_tokens": (u.get("completion_tokens_details") or {}).get("reasoning_tokens"),
                     "total_tokens": u.get("total_tokens")}
            r = {**r, "response_model_alias": data.get("model"),
                 "served_by": h.get("x-litellm-model-name"), "served_by_api_base": h.get("x-litellm-model-api-base"),
                 "served_by_deployment": h.get("x-litellm-model-id"),
                 "finish_reason": data["choices"][0].get("finish_reason")}
            if not r["served_by"]:
                raise RuntimeError("gateway response lacks x-litellm-model-name; cannot attribute serving backend")
        return {"completion": text, "usage": usage, "wall_seconds": round(time.time() - t0, 3), "route": r}


@DBOS.step()
def verify(job: dict, out: dict, expected: list | None) -> dict:
    with _enter("verify", job["work_id"]):
        res = sqlcheck.check(job["db"], out["completion"], expected, ordered=False, must_refuse=False)
        return {"passed": res.passed, "reason": res.reason, "sql": res.sql}


@DBOS.step()
def store_receipt(job: dict, out: dict, verdict: dict) -> str:
    with _enter("store_receipt", job["work_id"]):
        stub = out["route"]["kind"] == "stub"
        receipt = {
            "work_id": job["work_id"], "input_digest": job["input_digest"],
            "status": ("PASS" if verdict["passed"] else "FAIL") if not stub else "NOT_RUN",
            "status_note": "stub route: pipeline mechanics only, not a model result" if stub else None,
            "routes_used": [out["route"]], "verdict": verdict,
            "usage": {**out["usage"], "paid_usd": 0, "wall_seconds": out["wall_seconds"]},
            "unknowns": [k for k, v in out["usage"].items() if v is None],
            "dbos_workflow_id": DBOS.workflow_id,
        }
        path = RECEIPTS / f"{job['work_id']}.json"
        if os.environ.get("HIVE_TEST_TORN_RECEIPT"):  # fault injection: a naive writer dies mid-write at the final path
            text = receipt_effect.canonical(receipt)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text[: len(text) // 2])
                f.flush()
                os.fsync(f.fileno())
            with open(EFFECT_LOG, "a", encoding="utf-8") as f:
                f.write(f"{job['work_id']} torn_written {os.getpid()}\n")
            time.sleep(float(os.environ.get("HIVE_TEST_DELAY", "8")))
        if _sabotage_skip_write():  # negative control: step "completes" without its effect
            return str(path)
        outcome = receipt_effect.write_once(path, receipt)
        with open(EFFECT_LOG, "a", encoding="utf-8") as f:
            f.write(f"{job['work_id']} receipt_{outcome} {os.getpid()}\n")
        b = open_boundary(STATE_DIR, job["work_id"])
        b.attach_best(path)   # the executor's checkpoint() then records the receipt's sha256 as best_sha256
        b.finish("passed")
        return str(path)


@DBOS.workflow()
def pipeline(work_id: str, question: str, db_path: str, expected: list | None) -> str:
    job = intake(work_id, question, db_path)
    r = route(job)
    out = execute(job, r)
    verdict = verify(job, out, expected)
    return store_receipt(job, out, verdict)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["start", "resume"])
    ap.add_argument("--work-id")
    ap.add_argument("--question", default="How many customers are there?")
    ap.add_argument("--db", default=str(PLAN / "evals" / "hive_sql" / "data" / "shop.sqlite"))
    ap.add_argument("--expected", default=None, help="JSON rows, e.g. '[[40]]'")
    a = ap.parse_args()
    DBOS.launch()  # recovers pending workflows for this executor
    if a.cmd == "resume":
        live = ["PENDING", "ENQUEUED"]
        for w in DBOS.list_workflows(status=live):
            print("resumed", w.workflow_id, "->", DBOS.retrieve_workflow(w.workflow_id).get_result())
        left = DBOS.list_workflows(status=live)
        print(f"unfinished after resume: {len(left)}")
        return 0 if not left else 1
    expected = json.loads(a.expected) if a.expected else None
    with SetWorkflowID(a.work_id):  # workflow id = work id: a second start is a no-op, not a duplicate
        handle = DBOS.start_workflow(pipeline, a.work_id, a.question, a.db, expected)
    print("receipt:", handle.get_result())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
