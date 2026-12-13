"""Run a VERIFY-owned Inspect suite through the local gateway, recording serving models.

No scorer/fixture edits. Held-out logs stay outside builder worktrees. One sample
at a time makes the fault boundary auditable. The incumbent server is restored
in finally, including when evaluation fails.
"""
from __future__ import annotations

import argparse
import asyncio
import faulthandler
from collections import Counter
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import telemetry

LMS = Path("C:/Users/ianmy/.lmstudio/bin/lms.exe")
OBS = ROOT / "ops/obs_stats_portable.py"


def lms(*args):
    env = telemetry.os_environment()
    p = subprocess.run([str(LMS), *args], cwd=ROOT, env=env, capture_output=True, timeout=180)
    return {"argv": [str(LMS), *args], "exit": p.returncode,
            "stdout": p.stdout.decode("utf-8", "replace"), "stderr": p.stderr.decode("utf-8", "replace")}


def obs():
    try:
        p = subprocess.run([sys.executable, "-I", "-B", str(OBS), "stats"], cwd=ROOT,
                           env=telemetry.os_environment(), capture_output=True, timeout=20)
        if p.returncode:
            return {"value": None, "reason": "OBS GetStats process failed", "exit": p.returncode}
        return json.loads(p.stdout)
    except Exception as e:
        return {"value": None, "reason": "OBS GetStats unavailable: " + type(e).__name__}


def stable_state(wait_seconds=0):
    config = Path("C:/Users/ianmy/.lmstudio/settings.json")
    deadline = time.monotonic() + wait_seconds
    while True:
        try:
            with urllib.request.urlopen("http://127.0.0.1:1234/api/v1/models", timeout=10) as r:
                models = json.load(r)
            break
        except (OSError, TimeoutError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(.5)
    # API metadata only; neither settings contents nor credentials are exported.
    loaded = [{"key": m["key"], "selected_variant": m.get("selected_variant"),
               "quantization": m.get("quantization"), "loaded_instances": m["loaded_instances"]}
              for m in models["models"] if m.get("loaded_instances")]
    return {"settings_sha256": telemetry.sha(config) if config.exists() else None,
            "models": sorted(loaded, key=lambda m: m["key"]),
            "settings_null_reason": None if config.exists() else "settings file not found"}


def remaining_seconds(work_id):
    # Whole-window time conservatively bounds the GPU utilization integral.
    # Count failures and diagnostics too; never reset a budget between suites.
    used = 0.0
    for path in (ROOT / "ledger/gpu").glob("*.json"):
        item = json.loads(path.read_text())
        if item.get("work_id") == work_id:
            used += max(0, item["end"] - item["start"])
    return max(0, 1800 - used)


def main():
    # A hung dependency import must leave a stack rather than silently consuming
    # the wall budget. Traceback frames contain no local values or credentials.
    faulthandler.dump_traceback_later(120, repeat=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", choices=["hive_sql", "hive_extract", "hive_repair"], required=True)
    ap.add_argument("--route", choices=["hive-default", "local-second"], required=True)
    ap.add_argument("--split", choices=["dev", "holdout"], default="dev")
    ap.add_argument("--fault-after", type=int)
    ap.add_argument("--key-target", default="hexGenieOS/litellm/2026-12-12")
    ap.add_argument("--work-id", default="HX-S0-05")
    ap.add_argument("--run-id")
    ap.add_argument("--limit", type=int, help="Diagnostic only; cannot satisfy full-suite acceptance")
    a = ap.parse_args()
    if a.fault_after is not None and (a.suite != "hive_sql" or a.split != "dev" or a.route != "hive-default" or a.fault_after < 1):
        raise SystemExit("fault injection only supports sequential hive_sql dev on hive-default")
    # Real inference only after the gateway is independently accepted.
    gateway_receipt = json.loads((ROOT / "receipts/HX-S0-03.json").read_text())
    if gateway_receipt["status"] != "PASS":
        raise SystemExit("S0-03 gateway is not independently PASS")
    if a.split == "holdout" and (os.environ.get("HIVE_VERIFY_ROLE") != "1" or not os.environ.get("HIVE_HOLDOUT_DIR")):
        raise SystemExit("holdout run requires explicitly scoped VERIFY environment")
    if a.suite == "hive_repair" and os.environ.get("HIVE_REPAIR_ENGINE_VERIFIED") != "1":
        raise SystemExit("BLOCKED: repair requires the independently verified pinned Docker sandbox")

    run_id = telemetry.safe_id(a.run_id or f"{a.suite}-{a.split}-{a.route}-{secrets.token_hex(4)}")
    work_id = telemetry.safe_id(a.work_id)
    remaining = remaining_seconds(work_id)
    if remaining < 10:
        raise SystemExit("BLOCKED: cumulative S0-05 30-minute GPU-window budget exhausted")
    run = ROOT / "evidence/s0-05-builder" / run_id
    if a.split == "holdout":
        # Metadata includes per-case scores. Keep it private until VERIFY writes
        # its aggregate receipt, along with the full Inspect log.
        run = Path("C:/ProgramData/hive/verify-evidence/hexGenieOS-20261212-r2/s0-05") / run_id
    run.mkdir(parents=True, exist_ok=False)
    log_dir = run / "inspect"
    log_dir.mkdir(parents=True, exist_ok=False)
    # Existing OBS WinCred helper provides the native Windows credential API.
    sys.path.insert(0, str(ROOT / "ops"))
    import obs_stats_portable
    obs_stats_portable.TARGET = a.key_target
    key = obs_stats_portable.credential_read()
    if not key:
        raise SystemExit("gateway credential not found in Windows Credential Manager")
    env = telemetry.environment(work_id, "VERIFY", "B", run_id)
    if a.split == "holdout":
        env.update({"HIVE_VERIFY_ROLE": "1", "HIVE_HOLDOUT_DIR": os.environ["HIVE_HOLDOUT_DIR"]})
    if a.suite == "hive_repair":
        # This opt-in is checked above; never forward an arbitrary daemon URL.
        if os.environ.get("DOCKER_HOST") != "tcp://127.0.0.1:23750":
            raise SystemExit("BLOCKED: repair daemon must be the verified loopback VM tunnel")
        env.update({"HIVE_REPAIR_ENGINE_VERIFIED": "1", "DOCKER_HOST": "tcp://127.0.0.1:23750"})
    os.environ.clear()
    os.environ.update(env)
    os.environ["TIKTOKEN_CACHE_DIR"] = str(ROOT / "runtime/tiktoken-cache")
    os.environ["INSPECT_DISPLAY"] = "none"
    # This key authenticates only the loopback gateway. It is not a provider key.
    os.environ["OPENAI_API_KEY"] = key
    key = None
    from inspect_ai import eval_async as inspect_eval
    from inspect_ai.hooks import Hooks, hooks
    from inspect_ai.model import get_model
    from inspect_ai.model._model_output import usage_input_tokens

    state = {"samples": [], "fault": None, "hook_errors": [], "sample_id": None, "headers": []}
    request_tags = {"work_id": work_id, "lane": "VERIFY", "run_id": run_id}
    async def check_request_tags(request):
        if request.url.host != "127.0.0.1" or request.url.port != 4000:
            raise RuntimeError("Evaluation attempted a non-gateway endpoint")
        if request.url.path.endswith("/chat/completions"):
            body = json.loads(request.content)
            if body.get("metadata") != request_tags:
                raise RuntimeError("Work-order tags missing from outgoing gateway request")
    async def capture_headers(response):
        # The gateway body retains the requested alias. Audit the actual backend
        # directly from its response headers, without changing the model output.
        if response.request.url.host != "127.0.0.1" or response.request.url.port != 4000:
            raise RuntimeError("Evaluation attempted a non-gateway endpoint")
        if response.request.url.path.endswith("/chat/completions"):
            row = {"sample_id": state["sample_id"], "status": response.status_code,
                   "backend_model": response.headers.get("x-litellm-model-name"),
                   "backend_api_base": response.headers.get("x-litellm-model-api-base"),
                   "deployment_id": response.headers.get("x-litellm-model-id"),
                   "after_fault": state["fault"] is not None, "received_at": time.time()}
            state["headers"].append(row)
            with (run / "response-headers.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
    @hooks(name="hexGenieOS serving-model audit", description="Metadata and sequential fault boundary; no prompt/completion text")
    class Audit(Hooks):
        async def on_sample_start(self, data):
            state["sample_id"] = data.sample_id
            if a.fault_after is not None and len(state["samples"]) == a.fault_after and state["fault"] is None:
                state["fault"] = {"at": time.time(), "after_samples": len(state["samples"]), "attempted": True}
                try:
                    response = await asyncio.to_thread(lms, "server", "stop")
                    state["fault"].update(response)
                    if response["exit"] != 0:
                        state["hook_errors"].append("FaultCommandFailed")
                except Exception as e:
                    state["fault"]["error_type"] = type(e).__name__
                    state["hook_errors"].append("FaultInjection:" + type(e).__name__)
                telemetry.dump(run / "fault.json", state["fault"], exclusive=True)

        async def on_sample_end(self, data):
            try:
                s = data.sample
                output = s.output
                usage = output.usage
                replies = [r for r in state["headers"] if r["sample_id"] == data.sample_id and r["status"] == 200]
                backend = replies[-1] if replies else {}
                if not backend.get("backend_model"):
                    state["hook_errors"].append("MissingBackendHeaders")
                output.metadata = {**(output.metadata or {}), "gateway_backend": backend}
                record = {"id": s.id, "sample_id": data.sample_id,
                          "served_by": backend.get("backend_model"), "response_alias": output.model,
                          "backend_api_base": backend.get("backend_api_base"),
                          "input_tokens": usage_input_tokens(usage),
                          "output_tokens": usage.output_tokens if usage else None,
                          "elapsed_seconds": output.time, "after_fault": state["fault"] is not None,
                          "scores": {k: v.value for k, v in (s.scores or {}).items()},
                          "error_type": s.error.__class__.__name__ if s.error else None}
                state["samples"].append(record)
                with (run / "samples.jsonl").open("a", encoding="utf-8") as f:
                    f.write(json.dumps(record) + "\n")
            except Exception as e:
                state["hook_errors"].append(type(e).__name__)

    before = stable_state()
    baseline = json.loads((ROOT / "receipts/HX-S0-01.json").read_text())["incumbent"]
    if before["settings_sha256"] != baseline["settings_sha256_unchanged"]:
        raise SystemExit("Incumbent saved settings differ from S0-01; refusing inference")
    telemetry.dump(run / "incumbent-before.json", before, exclusive=True)
    idle_start = obs()
    time.sleep(3)
    idle_end = obs()
    started = time.time()
    logs, failure, restored = [], None, None
    window = telemetry.GPUWindow(work_id, run_id)
    try:
        async def evaluate():
            model = get_model("openai/" + a.route, base_url="http://127.0.0.1:4000/v1",
                              streaming=False, responses_api=False)
            # Inspect 0.3.297 deliberately strips metadata from Chat Completions
            # extra_body. Add local accounting tags at this client instance's
            # SDK boundary, and assert their presence on the outgoing wire body.
            # No installed dependency, messages or model parameters are changed.
            completions = model.api.client.chat.completions
            original_create = completions.create
            async def create_with_tags(*args, **kwargs):
                kwargs['metadata'] = request_tags
                return await original_create(*args, **kwargs)
            completions.create = create_with_tags
            model.api.http_client.event_hooks["request"].append(check_request_tags)
            model.api.http_client.event_hooks["response"].append(capture_headers)
            original_generate = model.api.generate
            async def generate_with_backend(*args, **kwargs):
                result = await original_generate(*args, **kwargs)
                output = result[0] if isinstance(result, tuple) else result
                replies = [r for r in state["headers"] if r["sample_id"] == state["sample_id"] and r["status"] == 200]
                if hasattr(output, "metadata") and replies:
                    # Attach provenance before Inspect serializes the sample.
                    # The returned alias, content and scores remain unchanged.
                    output.metadata = {**(output.metadata or {}), "gateway_backend": replies[-1]}
                return result
            model.api.generate = generate_with_backend
            return await asyncio.wait_for(inspect_eval(str(ROOT / "evals" / a.suite / "task.py"), task_args={"split": a.split},
                model=model,
                max_samples=1, max_connections=1, epochs=1, limit=a.limit, log_dir=str(log_dir),
                log_format="eval", log_model_api=False, fail_on_error=False,
                retry_on_error=0, temperature=0, reasoning_effort="low", seed=412,
                time_limit=min(180, int(remaining))), timeout=remaining)
        with window:
            logs = asyncio.run(evaluate())
    except Exception as e:
        failure = type(e).__name__
        details = [{"type": x.get("type"), "location": x.get("loc"), "message": x.get("msg")}
                   for x in e.errors(include_input=False, include_context=False)] if hasattr(e, "errors") else []
        telemetry.dump(run / "failure.json", {"type": failure, "validation_details": details}, exclusive=True)
    finally:
        if state["fault"] is not None:
            restored = lms("server", "start")
            telemetry.dump(run / "restore-command.json", restored, exclusive=True)
        os.environ.pop("OPENAI_API_KEY", None)
    try:
        after = stable_state(wait_seconds=30 if restored else 0)
    except Exception as e:
        after = {"unavailable_reason": type(e).__name__}
    telemetry.dump(run / "incumbent-after.json", after, exclusive=True)
    active_end = obs()
    actual = Counter(s["served_by"] for s in state["samples"])
    scores = [v for s in state["samples"] for v in s["scores"].values()]
    correct = sum(v in ("C", 1, True) for v in scores)
    log_summary = [{"status": x.status, "location": x.location,
                    "samples": len(x.samples or []), "metrics": x.results.model_dump() if x.results else None} for x in logs]
    fault_rows = [s for s in state["samples"] if s["after_fault"]]
    report = {"work_id": work_id, "run_id": run_id, "suite": a.suite, "split": a.split,
              "requested_route": a.route, "limited_diagnostic": a.limit is not None,
              "comparison_parameters": {"temperature": 0, "seed": 412, "reasoning_effort": "low", "nanbeige_server_thinking": "off", "concurrency": 1},
              "backend_identity_source": "x-litellm-model-name and x-litellm-model-api-base response headers; body model remains unmodified alias",
              "started_at": dt.datetime.fromtimestamp(started, dt.timezone.utc).isoformat(),
              "wall_seconds": time.time() - started, "logs": log_summary, "failure": failure,
              "hook_errors": state["hook_errors"], "serving_models": dict(actual),
              "budget_remaining_seconds_at_start": remaining,
              "samples": len(state["samples"]), "accuracy": correct / len(scores) if scores else None,
              "accuracy_null_reason": None if scores else "no scored samples",
              "fault": state["fault"], "post_fault_samples": len(fault_rows),
              "restore": restored, "incumbent_state_identical": before == after,
              "obs": {"idle_start": idle_start, "idle_end": idle_end, "active_end": active_end},
              "gpu_evidence": str(window.path), "gpu_minutes": window.result["gpu_minutes"],
              "vram_peak_bytes": max((x["memory_bytes"] for x in window.samples), default=None),
              "ttft_seconds": None, "decode_tokens_per_second": None,
              "unknowns": ["TTFT and decode-only speed are not exposed by the non-streaming Inspect completion path; whole-call time is measured."]}
    telemetry.dump(run / "result.json", report, exclusive=True)
    # The final verifier, not an exit code, determines acceptance.
    print(json.dumps({"evidence": str(run / "result.json"), "suite": a.suite, "split": a.split,
                      "samples": report["samples"], "serving_models": dict(actual), "failure": failure,
                      "incumbent_state_identical": report["incumbent_state_identical"]}))
    return 0 if not failure and not state["hook_errors"] and logs and all(x.status == "success" for x in logs) else 1


if __name__ == "__main__":
    raise SystemExit(main())
