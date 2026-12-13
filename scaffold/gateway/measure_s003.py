"""S0-03 live measurement: health, models, 3 own requests, co-residency VRAM, OBS stats, break-glass.

Run with the pinned python after launch_gateway.py swap+gateway. Prints no secret. Writes
evidence/s0-03-builder/live-<ns>.json and vram-<ns>.csv (nvidia-smi -lms 500, 0.5 s).
"""
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tools"), str(HERE.parents[1] / "ops")]
import gwenv  # noqa: E402
import hive_wincred  # noqa: E402
import telemetry  # noqa: E402

EV = gwenv.ROOT / "evidence" / "s0-03-builder"
KEY = hive_wincred.read(gwenv.CRED_TARGET)
MARK = []


def mark(label):
    MARK.append({"t": time.time(), "label": label})


def call(url, body=None, key=None):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None, headers=headers)
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=300) as r:
        raw = r.read()
        hdr = {k.lower(): v for k, v in r.getheaders()}
    return {"status": r.status, "seconds": round(time.time() - t0, 2), "json": json.loads(raw),
            "headers": {k: v for k, v in hdr.items() if k.startswith("x-litellm") or k == "content-type"}}


def chat(url, model, key, prompt="Reply with the single word: ready", max_tokens=200):
    body = {"model": model, "max_tokens": max_tokens, "temperature": 0, "messages": [{"role": "user", "content": prompt}],
            "metadata": {"work_id": "HX-S0-03", "lane": "BUILD"}}
    out = call(url + "/chat/completions", body, key)
    j = out["json"]
    return {"requested": model, "status": out["status"], "seconds": out["seconds"], "response_model": j.get("model"),
            "finish": j["choices"][0].get("finish_reason"), "usage": j.get("usage"),
            "content_chars": len(j["choices"][0]["message"].get("content") or ""),
            "served_by": {"backend_model": out["headers"].get("x-litellm-model-name"),
                          "backend_api_base": out["headers"].get("x-litellm-model-api-base"),
                          "deployment_id": out["headers"].get("x-litellm-model-id"),
                          "note": "body model is the LiteLLM group alias; backend identity is in these headers"},
            "served_headers": out["headers"]}


def host_env():
    """Host tools (nvidia-smi, lms) need the normal profile; keys stripped, ELECTRON_RUN_AS_NODE absent."""
    import os
    return {k: v for k, v in os.environ.items() if not k.upper().endswith("_API_KEY") and k != "ELECTRON_RUN_AS_NODE"}


def obs_stats():
    import obs_stats_portable as o
    o.OUT = EV
    return _obs(o)


def _obs(o):
    import io, contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        o.stats()
    return json.loads(buf.getvalue())


def main():
    stamp = time.time_ns()
    res = {"started": time.time(), "gateway": "http://127.0.0.1:4000", "swap": "http://127.0.0.1:8080"}
    smi = subprocess.Popen(["nvidia-smi", "--query-gpu=timestamp,memory.used", "--format=csv,noheader,nounits", "-lms", "500"],
                           stdout=(EV / f"vram-{stamp}.csv").open("xb"), stderr=subprocess.DEVNULL, env=host_env())
    try:
        with telemetry.GPUWindow("HX-S0-03", "live-measure") as gpu:
            mark("baseline")
            res["obs_before"] = obs_stats()
            res["liveliness"] = call(res["gateway"] + "/health/liveliness")["status"]
            models = call(res["gateway"] + "/v1/models", key=KEY)
            res["gateway_models"] = [m["id"] for m in models["json"]["data"]]
            res["unauthenticated_models_status"] = None
            try:
                call(res["gateway"] + "/v1/models")
            except urllib.error.HTTPError as e:
                res["unauthenticated_models_status"] = e.code
            res["requests"] = []
            for model in ("incumbent", "local-second", "hive-default"):
                mark("request:" + model)
                res["requests"].append(chat(res["gateway"] + "/v1", model, KEY))
                mark("after:" + model)
            mark("co-resident-hold")
            time.sleep(5)
            res["obs_after"] = obs_stats()
            mark("break-glass")
            res["break_glass_direct_swap"] = {"label": "BREAK-GLASS direct llama-swap :8080 (gateway bypassed)",
                                              **chat(res["swap"] + "/v1", "nanbeige4.3-3b", None)}
            mark("done")
    finally:
        smi.terminate()
    res["gpu_window"] = {k: v for k, v in gpu.result.items() if k != "samples"}
    res["gpu_window_file"] = str(gpu.path)
    res["marks"] = MARK
    res["lms_ps"] = subprocess.run([r"C:/Users/ianmy/.lmstudio/bin/lms.exe", "ps"], capture_output=True, text=True, env=host_env()).stdout
    out = EV / f"live-{stamp}.json"
    with out.open("x", encoding="utf-8") as f:
        json.dump(res, f, indent=2)
    print(out)


if __name__ == "__main__":
    import urllib.error  # noqa: F401
    main()
