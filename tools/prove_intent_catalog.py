"""End-to-end proof of explicitly selected, isolated catalog examples.

Uses the real Coordinator in a fresh local state directory, never an existing
session. Each selected example gets one keyboard confirmation. TestClient
simulates the keyboard channel. GUI, microphone and hardware proofs are separate.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import platform
import secrets
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient
from scaffold.adapters_factory.catalog_registry import (
    CATALOG_BINDINGS, CATALOG_CSV_PATH, load_catalog_rows, resolve_callable,
)
from scaffold.capabilities.operations import OPERATIONS, example_requirement, unavailable
from scaffold.coordinator.operation_intent import _key
from scaffold.coordinator.server import create_app
from scaffold.creative.design import ActionError
from tools.prove_catalog import selection, outcome

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
BASE = "/api/comp/intent/"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def prompt(tool):
    """Exercise natural names, falling back to a number only for ambiguity."""
    for alias in tool.aliases:
        if ":" in alias:
            continue
        try:
            if _key(alias) == tool.id:
                return "Run an example of " + alias
        except ActionError:
            continue
    return "Run an example of " + tool.id


@contextmanager
def session(root):
    token = secrets.token_urlsafe(36)
    app = create_app(root, token=token, use_dbos=False)
    with TestClient(app, headers={"X-HG-Token": token}, base_url="http://127.0.0.1:8765") as client:
        yield client


def private(response, expected=200):
    require(response.status_code == expected, f"Expected HTTP {expected}, got {response.status_code}.")
    require("no-store" in response.headers.get("cache-control", ""), "Missing cache protection.")
    return response


def downloaded(client, job, info):
    response = private(client.get(job + "/output"))
    require(response.headers["content-type"].split(";")[0] == info["type"], "Wrong MIME type.")
    require(response.headers.get("content-disposition", "").startswith("attachment;"), "Inline output.")
    require(len(response.content) == info["bytes"] > 0, "Wrong output length.")
    require(hashlib.sha256(response.content).hexdigest() == info["sha256"], "Wrong digest.")


def submit(client, item, tool):
    key = tool.id
    item["stage"] = "binding"
    require(resolve_callable(CATALOG_BINDINGS[key]["callable_ref"]) is tool.run, "Mismatched binding.")
    item.update(binding=True, prompt=prompt(tool), scope=tool.scope, limits=tool.limits, stage="planning")
    r = client.post(BASE + "plan", json={"text": item["prompt"], "data_class":"P0"})
    if reason := unavailable(tool) or example_requirement(tool):
        private(r, 400)
        require(key in r.json().get("detail", "") and "unavailable" in r.json()["detail"],
                "Unavailable tool was refused for an unrelated reason.")
        item.update(status="BLOCKED", reason=reason)
        return
    plan = private(r).json()
    graph = plan["graph"]
    require(plan["model_calls"] == 0 and not graph["intent"]["raw_dialogue"], "Unexpected model or raw text.")
    require(len(graph["nodes"]) == 1 and plan["requires_approval"], "Expected one approval step.")
    node = graph["nodes"][0]
    require(node["layer3_execution"]["tool_name"] == "operation" and key in node["layer1_plain_english"],
            "Planner chose the wrong operation.")
    require("Limited scope" in node["layer1_plain_english"], "Example limits missing.")
    item["stage"] = "approval"
    body = {"proposal_id": plan["t2_proposal"]["id"], "plan_sha256": plan["plan_sha256"],
            "input_modality": "keyboard"}
    private(client.post(BASE + "confirm", json={**body, "input_modality":"voice"}), 403)
    result = private(client.post(BASE + "confirm", json=body)).json()
    private(client.post(BASE + "confirm", json=body), 403)
    job = BASE + "jobs/" + result["task_id"]
    item.update(confirmed=True, refused_voice_and_replay=True, stage="execution")
    end = time.monotonic() + 1950
    wait = 0.05
    while True:
        task = private(client.get(job)).json()["task"]
        if task["state"] not in ("queued", "running"):
            break
        if time.monotonic() >= end:
            client.post("/api/tasks/" + result["task_id"] + "/revoke")
            raise TimeoutError("Job deadline exceeded.")
        time.sleep(wait)
        wait = min(wait * 1.7, 2)
    if task["state"] == "failed" and task["run"].get("blocked"):
        require(not task["outputs"], "A blocked job published output.")
        item.update(status="BLOCKED", reason=task["message"][:360])
        return
    if task["state"] != "done":
        raise ValueError(task.get("message", "Job failed.")[:360])
    require(task["summary"]["engine"] == key and len(task["outputs"]) == 1, "Different or missing output.")
    info = task["outputs"][0]
    item["stage"] = "download"
    downloaded(client, job, info)
    item.update(delivered_bytes=info["bytes"], sha256=info["sha256"],
                format=Path(info["name"]).suffix, stage="restart")
    return job, info


def fail(item, exc):
    reason = str(exc)[:360] if type(exc) in (TimeoutError, ValueError) else type(exc).__name__
    item.update(status="FAIL", reason=reason)


def batch(rows):
    active, results = [], []
    with tempfile.TemporaryDirectory(prefix="hx-p-", suffix="-") as folder:
        root = Path(folder) / "state"
        with session(root) as client:
            for row in rows:
                key = row["id"]
                item = {k:row[k] for k in ("id","capability","family","level","minimum_proof")}
                item.update(status="NOT_RUN", binding=False, stage="lookup")
                results.append(item)
                if key not in OPERATIONS:
                    item["reason"] = "No installed operation."
                    continue
                then = time.monotonic()
                try:
                    job = submit(client, item, OPERATIONS[key])
                    if job:
                        active.append((item, *job))
                except Exception as exc:
                    fail(item, exc)
                item["elapsed_s"] = round(time.monotonic()-then, 3)
                print(key, "downloaded" if item["stage"]=="restart" else item["status"],
                      item.get("reason", item.get("delivered_bytes","")), flush=True)
        if active:
            with session(root) as reopened:
                for item, job, info in active:
                    try:
                        downloaded(reopened, job, info)
                        item.update(stage="reopened", restart=True, status="BOUNDED")
                    except Exception as exc:
                        fail(item, exc)
                        print(item["id"], "FAIL", item["reason"], flush=True)
    return results


def source_hash():
    digest = hashlib.sha256()
    for package in ("capabilities", "creative", "coordinator", "gateway", "exec_graph", "adapters_factory",
                    "docs_pipeline", "voice", "audio_pipeline", "game_forge"):
        for path in sorted((ROOT / "scaffold" / package).rglob("*.py")):
            if path.name.startswith("test_"):
                continue
            digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=selection, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--batch", type=int, default=12)
    parser.add_argument("--accept-bounded", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.batch <= 40:
        parser.error("Use batches of 1 to 40 isolated examples.")
    all_rows = load_catalog_rows()
    require(len(all_rows)==620 and {r["id"] for r in all_rows} == {f"HIVE-{i:03d}" for i in range(1,621)},
            "Expected the master catalog.")
    rows = [row for row in all_rows if int(row["id"][5:]) in args.rows]
    checks = []
    report = {"source":hashlib.sha256(CATALOG_CSV_PATH.read_bytes()).hexdigest(), "runtime":platform.system(),
              "python":platform.python_version(), "master":620, "selected":len(rows), "installed":len(OPERATIONS),
              "code_at_start":source_hash(), "checks":checks,
              "proof":"Authenticated local HIVE example, simulated keyboard approval, job, verified download and "
                      "Coordinator restart. BOUNDED is limited to one verified example. No master capability PASS."}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    for offset in range(0, len(rows), args.batch):
        checks.extend(batch(rows[offset:offset+args.batch]))
        report.update(elapsed_s=round(time.monotonic()-start, 1),
                      counts=dict(Counter(r["status"] for r in checks)),
                      bindings=sum(int(r["binding"]) for r in checks), complete=len(checks)==len(rows))
        if report["complete"]:
            report["code_at_end"] = source_hash()
        temp = args.out.with_suffix(".incomplete")
        temp.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n", encoding="utf-8")
        temp.replace(args.out)
        print("Reopened", len(checks), "of", len(rows), report["counts"], flush=True)
    return outcome(report["counts"], args.accept_bounded)


if __name__ == "__main__":
    raise SystemExit(run())
