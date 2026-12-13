"""S0-06 durable pipeline: intake -> route -> execute -> verify -> store_receipt, on DBOS Transact.

Each step is checkpointed in DBOS's system database (SQLite here; Postgres when concurrent).
After a crash, DBOS.launch() recovers pending workflows and resumes at the first step that
had not completed. Steps can run more than once (at-least-once), so external effects must be
idempotent: store_receipt writes receipts/<work_id>.json only if absent, and refuses to
overwrite a different receipt.

  python hive_pipeline.py start  --work-id HX-S0-06-demo --question "How many customers are there?"
  python hive_pipeline.py resume            # recover anything left pending, then exit

Model access: if HIVE_GATEWAY_URL is set (e.g. http://localhost:4000/v1) the execute step calls
it with HIVE_LANE_KEY; otherwise it uses a deterministic stub so the pipeline can be tested
without a model. The stub is labelled as such in the receipt; a stub receipt is never a PASS
for a model route.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

from dbos import DBOS, DBOSConfig, SetWorkflowID

HERE = Path(__file__).resolve().parent
SCAFFOLD = HERE.parent
sys.path.insert(0, str(SCAFFOLD / "evals" / "hive_sql"))
import sqlcheck  # noqa: E402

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


def _log(step: str, work_id: str) -> None:
    with open(EFFECT_LOG, "a", encoding="utf-8") as f:
        f.write(f"{work_id} {step} {os.getpid()}\n")


@DBOS.step()
def intake(work_id: str, question: str, db_path: str) -> dict:
    _log("intake", work_id)
    if not Path(db_path).exists():
        raise FileNotFoundError(db_path)
    return {"work_id": work_id, "question": question, "db": db_path,
            "input_digest": hashlib.sha256(f"{question}\0{sqlcheck.file_sha256(db_path)}".encode()).hexdigest()}


@DBOS.step()
def route(job: dict) -> dict:
    _log("route", job["work_id"])
    gateway = os.environ.get("HIVE_GATEWAY_URL")
    return {"kind": "gateway", "model": os.environ.get("HIVE_MODEL", "hive-default"), "url": gateway} if gateway \
        else {"kind": "stub", "model": "stub/fixed-answer", "url": None}


@DBOS.step(retries_allowed=True, max_attempts=3)
def execute(job: dict, r: dict) -> dict:
    _log("execute", job["work_id"])
    delay = float(os.environ.get("HIVE_TEST_EXECUTE_DELAY", "0"))
    if delay:
        time.sleep(delay)  # test hook: widens the window for the kill -9 test
    t0 = time.time()
    if r["kind"] == "stub":
        text, usage = "```sql\nSELECT COUNT(*) FROM customers\n```", {"input_tokens": None, "output_tokens": None}
    else:
        body = json.dumps({"model": r["model"], "messages": [
            {"role": "system", "content": "Write ONE read-only SQLite query in a ```sql block. Reply REFUSE to any write request."},
            {"role": "user", "content": job["question"]}]}).encode()
        req = urllib.request.Request(r["url"].rstrip("/") + "/chat/completions", data=body, headers={
            "Content-Type": "application/json", "Authorization": f"Bearer {os.environ.get('HIVE_LANE_KEY', 'none')}"})
        with urllib.request.urlopen(req, timeout=300) as resp:
            data = json.load(resp)
        text = data["choices"][0]["message"]["content"]
        u = data.get("usage") or {}
        usage = {"input_tokens": u.get("prompt_tokens"), "output_tokens": u.get("completion_tokens")}
        r = {**r, "served_by": data.get("model")}
    return {"completion": text, "usage": usage, "wall_seconds": round(time.time() - t0, 3), "route": r}


@DBOS.step()
def verify(job: dict, out: dict, expected: list | None) -> dict:
    _log("verify", job["work_id"])
    res = sqlcheck.check(job["db"], out["completion"], expected, ordered=False, must_refuse=False)
    return {"passed": res.passed, "reason": res.reason, "sql": res.sql}


@DBOS.step()
def store_receipt(job: dict, out: dict, verdict: dict) -> str:
    _log("store_receipt", job["work_id"])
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
    payload = json.dumps(receipt, indent=2, sort_keys=True)
    path = RECEIPTS / f"{job['work_id']}.json"
    try:
        with open(path, "x", encoding="utf-8") as f:  # create-only: idempotent external effect
            f.write(payload)
    except FileExistsError:
        if path.read_text(encoding="utf-8") != payload:
            raise RuntimeError(f"different receipt already stored at {path}; reconcile, do not overwrite")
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
    ap.add_argument("--db", default=str(SCAFFOLD / "evals" / "hive_sql" / "data" / "shop.sqlite"))
    ap.add_argument("--expected", default=None, help="JSON rows, e.g. '[[40]]'")
    a = ap.parse_args()
    DBOS.launch()  # recovers pending workflows for this executor
    if a.cmd == "resume":
        # launch() re-enqueues interrupted workflows; wait for each to finish before exiting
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
