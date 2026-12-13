"""S0-06 step 3: three public-dev SQL questions through the S0-03 gateway, one killed during `execute`.

Run ONLY while the GPU is released to S0-06 (parent/VERIFY make no GPU calls meanwhile). Pinned Windows python:
  runtime/python-no-build-s0-02-fix/Scripts/python.exe -I -B scaffold/durable/run_real_route.py --out evidence/s0-06-builder/real-route-<n>.json

Questions come from evals/hive_sql/data/dev.jsonl (public dev split; the holdout is never read). The gateway key is read
from Windows Credential Manager and handed to the child process environment only (never printed or written). Each request
carries metadata work_id / lane / run_id (collector attributes). A receipt must be PASS or FAIL with `served_by` taken
from the gateway's x-litellm-model-name header; anything else is a failure here. Question 2 is killed (TerminateProcess)
inside `execute`, then resumed. The whole run is wrapped in a GPUWindow (NVML, whole device), OBS GetStats is read
before/after if readable, and LM Studio's saved settings hash + `lms ps` are checked unchanged.
"""
import argparse
import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLAN = HERE.parents[1]
sys.path[:0] = [str(HERE), str(PLAN / "scaffold" / "gateway"), str(PLAN / "tools"), str(PLAN / "ops")]
import crash_matrix as cm  # noqa: E402
import gwenv  # noqa: E402
import hive_wincred  # noqa: E402
import receipt_effect  # noqa: E402
import telemetry  # noqa: E402

IDS = ["sql-003", "sql-007", "sql-016"]
KILL_INDEX = 1
LMS = r"C:/Users/ianmy/.lmstudio/bin/lms.exe"
LMS_SETTINGS = Path("C:/Users/ianmy/.lmstudio/settings.json")


def host_env():
    return {k: v for k, v in os.environ.items() if not k.upper().endswith("_API_KEY") and k != "ELECTRON_RUN_AS_NODE"}


def obs_stats():
    try:
        import obs_stats_portable as o
        o.OUT = PLAN / "evidence" / "s0-06-builder"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            o.stats()
        r = json.loads(buf.getvalue())["response"]
        return {k: r.get(k) for k in ("activeFps", "outputSkippedFrames", "renderSkippedFrames", "renderTotalFrames", "averageFrameRenderTime", "cpuUsage")}
    except Exception as e:  # unreadable OBS is reported, never invented
        return {"unreadable": f"{type(e).__name__}: {str(e)[:120]}"}


def smi_mib():
    p = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], capture_output=True, text=True, env=host_env())
    return int(p.stdout.strip().splitlines()[0]) if p.returncode == 0 and p.stdout.strip() else None


def lms_ps():
    return subprocess.run([LMS, "ps"], capture_output=True, text=True, env=host_env()).stdout.strip().splitlines()[-1:]


def sha_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--workdir", default=None)
    a = ap.parse_args()
    py = str(gwenv.PY / "python.exe")
    dev = {json.loads(l)["id"]: json.loads(l) for l in (PLAN / "evals/hive_sql/data/dev.jsonl").read_text(encoding="utf-8").splitlines()}
    state = Path(tempfile.mkdtemp(prefix="real-", dir=a.workdir or str(PLAN / "runtime" / "s0-06-work")))
    key = hive_wincred.read(gwenv.CRED_TARGET)
    assert key, "gateway key missing from Credential Manager"
    with urllib.request.urlopen("http://127.0.0.1:4000/health/liveliness", timeout=10) as r:
        assert r.status == 200
    run_id = f"real-{time.time_ns() % 10**10}"
    pre = {"lm_settings_sha256": sha_file(LMS_SETTINGS), "lms_ps": lms_ps(), "vram_mib": smi_mib(), "obs": obs_stats(), "at": time.time()}
    results = []
    t_run = time.time()
    with telemetry.GPUWindow("HX-S0-06", run_id) as gpu:
        for i, qid in enumerate(IDS):
            q = dev[qid]
            wid = f"HX-S0-06-real-{qid}-{time.time_ns() % 10**8}"
            base = {"HIVE_GATEWAY_URL": "http://127.0.0.1:4000/v1", "HIVE_LANE_KEY": key, "HIVE_MODEL": "hive-default",
                    "HIVE_REASONING_EFFORT": "low", "HIVE_MAX_TOKENS": "1024", "HIVE_RUN_ID": run_id}
            env = cm.child_env(state, **base)
            rec = {"question_id": qid, "work_id": wid, "killed_during_execute": i == KILL_INDEX}
            args = ["start", "--work-id", wid, "--question", q["question"], "--expected", json.dumps(q["expected"])]
            t0 = time.time()
            if i == KILL_INDEX:
                kenv = cm.child_env(state, **base, HIVE_TEST_DELAY_STEP="execute", HIVE_TEST_DELAY=10)
                logf = open(state / f"{wid}.driver.log", "wb")
                p = subprocess.Popen([py, "-I", "-B", str(cm.PIPE), *args], env=kenv, cwd=str(state), stdout=logf, stderr=logf)
                while "execute" not in cm.effects(state, wid):
                    assert p.poll() is None and time.time() - t0 < 120, "never reached execute"
                    time.sleep(0.1)
                rec["kill_method"] = cm.kill(p)
                p.wait(30)
                logf.close()
                r = subprocess.run([py, "-I", "-B", str(cm.PIPE), "resume"], env=env, cwd=str(state), capture_output=True, text=True, timeout=600)
                rec["resume_exit"] = r.returncode
            else:
                r = subprocess.run([py, "-I", "-B", str(cm.PIPE), *args], env=env, cwd=str(state), capture_output=True, text=True, timeout=600)
                rec["exit"] = r.returncode
            rec["wall_seconds"] = round(time.time() - t0, 2)
            rp = state / "receipts" / f"{wid}.json"
            ok, why, data = receipt_effect.validate_file(rp, wid)
            route = (data or {}).get("routes_used", [{}])[0]
            bst = json.loads((state / "executor" / wid / "state.json").read_text(encoding="utf-8")) if (state / "executor" / wid / "state.json").exists() else {}
            rec.update({"receipt_valid": ok, "why": why, "status": (data or {}).get("status"),
                        "verdict_reason": ((data or {}).get("verdict") or {}).get("reason"), "sql": ((data or {}).get("verdict") or {}).get("sql"),
                        "served_by": route.get("served_by"), "served_by_api_base": route.get("served_by_api_base"),
                        "served_by_deployment": route.get("served_by_deployment"), "response_model_alias": route.get("response_model_alias"),
                        "reasoning_effort": route.get("reasoning_effort"), "max_tokens": route.get("max_tokens"), "run_id": route.get("run_id"),
                        "finish_reason": route.get("finish_reason"), "usage": (data or {}).get("usage"),
                        "step_counts": {s: cm.effects(state, wid).count(s) for s in cm.STEPS},
                        "bridge_mode": bst.get("bridge_mode"), "boundary_interrupted_steps": [h["step"] for h in bst.get("history", []) if h["status"] == "INTERRUPTED"],
                        "receipt_sha256": sha_file(rp) if rp.exists() else None})
            rec["acceptable"] = bool(ok and rec["status"] in ("PASS", "FAIL") and route.get("kind") == "gateway" and rec["served_by"]
                                     and rec["run_id"] == run_id and (not rec["killed_during_execute"] or (rec["step_counts"]["execute"] == 2 and rec["boundary_interrupted_steps"] == ["execute"])))
            results.append(rec)
            print(qid, rec["status"], rec["served_by"], "killed" if i == KILL_INDEX else "", rec["wall_seconds"], "s")
    post = {"lm_settings_sha256": sha_file(LMS_SETTINGS), "lms_ps": lms_ps(), "vram_mib": smi_mib(), "obs": obs_stats(), "at": time.time()}
    overall = "PASS" if all(r["acceptable"] for r in results) and pre["lm_settings_sha256"] == post["lm_settings_sha256"] else "FAIL"
    out = {"overall_mechanics": overall, "run_id": run_id,
           "note": "receipt status PASS/FAIL is the SQL scorer verdict on the model answer; overall_mechanics only says every receipt is a real gateway PASS/FAIL (not NOT_RUN) with served_by from headers, one kill during execute, saved LM state unchanged",
           "gateway": "http://127.0.0.1:4000/v1", "state_dir": str(state), "questions": results,
           "usage_measured": {"wall_seconds_total": round(time.time() - t_run, 2), "gpu_window_file": str(gpu.path), "gpu_minutes": gpu.result["gpu_minutes"],
                              "gpu_window_minutes": round(gpu.result["window_minutes"], 3), "gpu_null_reason": gpu.result["null_reason"],
                              "gpu_method": gpu.result["method"], "paid_usd": 0,
                              "tokens_in": sum((r["usage"] or {}).get("input_tokens") or 0 for r in results),
                              "tokens_out": sum((r["usage"] or {}).get("output_tokens") or 0 for r in results)},
           "before": pre, "after": post, "lm_state_unchanged": pre["lm_settings_sha256"] == post["lm_settings_sha256"] and pre["lms_ps"] == post["lms_ps"],
           "sources": {p.name: cm.sha(p) for p in sorted(HERE.glob("*.py"))}}
    with open(a.out, "x", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print("OVERALL", overall)
    return 0 if overall == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
