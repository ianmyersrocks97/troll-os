"""Focus 9 / Spec v4 §5.1 model-fit trial for the 16 GB RTX 5070 Ti seat roster.

Read-only by construction: scans local weight roots, GETs loopback ``/v1/models`` (or Ollama
``/api/tags``) on :8080/:8081/:1234/:11434 only, samples VRAM, and optionally runs one bounded
16-token timing probe against a server that is *already serving* a matching seat. It never
downloads, loads, unloads or modifies a model. Anything not actively serving is recorded
``status="NOT_RUN"`` with a reason; throughput/VRAM numbers are never invented.

``select_seat_for_task`` is the deterministic scheduler gate (B4 watermark, B7 foreground yield,
licence gate, on-demand-only eviction seat, long-context/overnight idle gates).

CLI: ``python -m scaffold.gateway.model_fit_trial [--write-table] [--out PATH] [--live-probe]``
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

SCHEMA_VERSION = "model_fit_table/1"
DEFAULT_WEIGHT_ROOTS = ("D:/LMStudio/models", "D:/Ollama/models", "D:/Models", "C:/hexGenieOS/models")
DEFAULT_TABLE_PATH = Path("scaffold/config/model_fit_table.json")
MIN_FREE_VRAM_MIB = 2048
SAFE_VRAM_CEILING_GIB = 14.7
LONG_CONTEXT_TOKENS = 32768
BLOB_MIN_BYTES = 100 * 1024 * 1024
_REPO_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_ENDPOINTS = {
    "llama_swap": "http://127.0.0.1:8080/v1",
    "strata": "http://127.0.0.1:8081/v1",
    "lm_studio": "http://127.0.0.1:1234/v1",
    "ollama": "http://127.0.0.1:11434/v1",
}

# Spec v4 §5.1 roster, 16 GB RTX 5070 Ti. vram_* figures are the spec's, not measurements.
MODEL_SEATS: dict[str, dict[str, Any]] = {
    "evicted_on_demand": {
        "model": "gpt-oss-20b", "models": ["gpt-oss-20b"], "roles": ["on_demand", "gpt-oss-20b"],
        "vram_8k_gib": 14.9,  # > SAFE_VRAM_CEILING_GIB: only ever loaded with everything else evicted
        "policy": "on_demand_only", "min_free_vram_mib": 15360, "license_gate_status": "cleared",
        "match_hints": ["gpt-oss-20b"],
    },
    "overnight_dreaming": {
        "model": "Qwen3.5-4B-Q4_K_M", "models": ["Qwen3.5-4B-Q4_K_M"], "roles": ["dreaming", "overnight"],
        "vram_8k_gib": 3.5, "vram_32k_gib": 4.3, "night_or_idle_only": True,
        "license_gate_status": "cleared", "match_hints": ["qwen3.5-4b"],
    },
    "daily_coexistence": {
        "model": "Nanbeige4.3-3B-Q4_K_M",
        "models": ["Nanbeige4.3-3B-Q4_K_M", "Nanbeige4.2-3B", "ornith-1.0-9b"],
        "roles": ["daily", "coexistence", "worker"], "license_gate_status": "cleared",
        "match_hints": ["nanbeige", "ornith-1.0-9b", "ornith-1.5"],
    },
    "heavy_reasoning": {
        "model": "Qwen3.8-27B-Q4_K_M",
        "models": ["Qwen3.8-27B-Q4_K_M", "mmproj-Qwen3.8-27B-BF16.gguf"], "roles": ["heavy", "reasoning"],
        "obs_off_only": True, "idle_or_night_for_long_ctx": True, "license_gate_status": "cleared",
        "match_hints": ["qwen3.8-27b"],
    },
    "long_context_video": {
        "model": "Qwen4-35B-A3B", "models": ["Qwen4-35B-A3B"], "roles": ["long_context", "video"],
        "target_dir": "D:/Models/qwen4", "decision": "D-LOCAL-MODEL-QWEN4",
        "seat_base_license": "Apache-2.0",
        "drafter_id": "Betelgeuse-AI/sagittarius-a",
        "drafter_artifact": "Qwen4-35B-A3B-DFlash2-MXFP4.gguf",
        "drafter_upstream_license": "Apache-2.0",
        "drafter_upstream_sha": "94f939c574afbe8c33aee717997969d8315371c0",
        "license_gate_status": "blocked_unlicensed_drafter", "drafter_license_cleared": False,
        "match_hints": ["qwen4-35b", "qwen4"],
    },
    "local_embeddings": {
        "model": "nomic-embed-text-v1.5", "models": ["nomic-embed-text-v1.5", "EmbeddingGemma-2"],
        "roles": ["embeddings", "embed"], "license_gate_status": "cleared",
        "match_hints": ["nomic-embed", "embeddinggemma"],
    },
}


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _not_run(reason: str) -> dict:
    return {"status": "NOT_RUN", "reason": reason}


def _seat_hint(path: str, seats: dict = MODEL_SEATS) -> str | None:
    low = path.lower().replace("\\", "/")
    for sid, seat in seats.items():
        if any(h in low for h in seat["match_hints"]):
            return sid
    return None


# -- read-only discovery ------------------------------------------------------------------------
def discover_local_weights(roots=DEFAULT_WEIGHT_ROOTS) -> list[dict]:
    """Scan roots for *.gguf, *.safetensors and >100 MB blobs. Stat only: never opens/changes a file."""
    found: list[dict] = []
    for root in roots:
        if not os.path.isdir(root):
            continue
        for dirpath, _dirs, files in os.walk(root):
            for name in files:
                p = os.path.join(dirpath, name)
                ext = os.path.splitext(name)[1].lower()
                try:
                    size = os.stat(p).st_size
                except OSError:
                    continue
                if ext == ".gguf":
                    fmt = "gguf"
                elif ext == ".safetensors":
                    fmt = "safetensors"
                elif size > BLOB_MIN_BYTES:
                    fmt = "blob"
                else:
                    continue
                p = p.replace("\\", "/")
                found.append({"path": p, "size_bytes": size, "format": fmt,
                              "seat_hint": _seat_hint(p), "exists": True})
    return found


def _http_get_json(url: str, timeout_s: float) -> Any:
    from scaffold.v4_runtime.router import _NoRedirect  # refuses redirects off loopback
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    with opener.open(urllib.request.Request(url, method="GET"), timeout=timeout_s) as resp:
        return json.loads(resp.read(1 << 20).decode("utf-8", "replace"))


def probe_local_servers(endpoints=None, *, timeout_s: float = 2.0) -> dict:
    """GET the model list of each loopback endpoint. Non-loopback/:4000/unknown ports -> REFUSED, no I/O."""
    from scaffold.v4_runtime.router import validate_local_endpoint
    if endpoints is None:
        endpoints = _DEFAULT_ENDPOINTS
    if not isinstance(endpoints, dict):
        endpoints = {str(u): str(u) for u in endpoints}
    out: dict[str, dict] = {}
    for name, url in endpoints.items():
        try:
            base = validate_local_endpoint(url)
        except PermissionError as exc:
            out[name] = {"url": url, "status": "REFUSED", "models": [], "reason": str(exc)}
            continue
        root = base[:-3] if base.endswith("/v1") else base
        path = "/api/tags" if base.rsplit(":", 1)[-1].split("/")[0] == "11434" else "/v1/models"
        try:
            body = _http_get_json(root + path, timeout_s)
        except Exception as exc:  # noqa: BLE001 - any failure means "not serving"; recorded, not raised
            out[name] = {"url": base, "status": "DOWN", "models": [], "reason": f"{type(exc).__name__}: {exc}"}
            continue
        items = (body.get("data") or body.get("models") or []) if isinstance(body, dict) else []
        ids = [str(i.get("id") or i.get("name") or i.get("model")) for i in items if isinstance(i, dict)]
        out[name] = {"url": base, "status": "SERVING", "models": ids, "reason": ""}
    return out


def _post_stream(url: str, payload: dict, timeout_s: float) -> dict:
    """Default timing POST (streaming): {'ttft_s','elapsed_s','completion_tokens'} over loopback only."""
    from scaffold.v4_runtime.router import _NoRedirect, validate_local_endpoint
    validate_local_endpoint(url)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    ttft = None
    chunks = 0
    usage_tokens = None
    with opener.open(req, timeout=timeout_s) as resp:
        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:") or line.endswith("[DONE]"):
                continue
            try:
                obj = json.loads(line[5:])
            except ValueError:
                continue
            if obj.get("usage"):
                usage_tokens = obj["usage"].get("completion_tokens")
            for ch in obj.get("choices") or []:
                d = ch.get("delta") or {}
                if d.get("content") or d.get("reasoning_content"):
                    chunks += 1
                    ttft = ttft if ttft is not None else time.perf_counter() - t0
    return {"ttft_s": ttft, "elapsed_s": time.perf_counter() - t0,
            "completion_tokens": usage_tokens if usage_tokens is not None else chunks}


# -- the trial ----------------------------------------------------------------------------------
def _timing_probe(url: str, model: str, post_fn: Callable) -> dict:
    payload = {"model": model, "max_tokens": 16, "stream": True, "temperature": 0,
               "stream_options": {"include_usage": True},
               "chat_template_kwargs": {"enable_thinking": False},  # thinking off
               "messages": [{"role": "user", "content": "Count from 1 to 16."}]}
    try:
        r = post_fn(url + "/chat/completions", payload, 30.0)
    except Exception as exc:  # noqa: BLE001
        return _not_run(f"timing probe failed: {type(exc).__name__}: {exc}")
    n, el, ttft = r.get("completion_tokens"), r.get("elapsed_s"), r.get("ttft_s")
    if not n or not el:
        return _not_run("timing probe returned no completion tokens/elapsed time")
    # ponytail: tok_per_s = tokens / total wall time (includes TTFT); add decode-only rate if needed.
    return {"status": "MEASURED", "max_tokens": 16, "completion_tokens": n,
            "tok_per_s": round(n / el, 2), "ttft_ms": None if ttft is None else round(ttft * 1000, 1),
            "elapsed_ms": round(el * 1000, 1)}


def _baseline(snapshot: dict, observed_workload: str | None) -> list[dict]:
    from scaffold.v4_governance.vram_broker import baseline_schema
    rows = baseline_schema()
    for r in rows:
        if r["obs"] == "obs_on":
            continue
        if r["workload"] == observed_workload and snapshot["gpu"] is not None:
            g = snapshot["gpu"]
            r.update(status="MEASURED", used_mib=g["used_mib"], total_mib=g["total_mib"],
                     free_mib=g["free_mib"], gpu_consumers=snapshot["consumers"],
                     idle_s=None, fullscreen=snapshot["fullscreen"], sampled_utc=snapshot["sampled_utc"])
        else:
            r["status"] = "NOT_RUN"
            r["note"] = "workload state is not controlled by this read-only trial; see gpu_snapshot"
    return rows


def run_fit_trial(seats=None, *, live_probe: bool = False, vram_sampler=None, consumer_probe=None,
                  foreground_probe=None, endpoints=None, weight_roots=DEFAULT_WEIGHT_ROOTS,
                  post_fn=None, observed_workload: str | None = None) -> dict:
    """Build the fit table. ``observed_workload`` (idle|shell|shell+gcpu) labels the live snapshot
    as that baseline row; omitted, the six rows stay NOT_RUN (we cannot know the workload state)."""
    from scaffold.v4_governance import vram_broker as vb
    seats = MODEL_SEATS if seats is None else seats
    sampler = vram_sampler or vb.sample_device_vram
    consumers_fn = consumer_probe or vb.probe_gpu_consumers
    fg_fn = foreground_probe or vb.foreground_fullscreen
    gpu = sampler()
    probe = consumers_fn()
    snapshot = {"gpu": gpu, "consumers": probe["consumers"] if probe.get("status") == "OK" else vb.UNAVAILABLE,
                "fullscreen": fg_fn(), "sampled_utc": _utc()}
    free = gpu["free_mib"] if gpu else None
    servers = probe_local_servers(endpoints)
    weights = discover_local_weights(weight_roots)
    post = post_fn or _post_stream

    out_seats: dict[str, dict] = {}
    for sid, seat in seats.items():
        paths = [w for w in weights if w["seat_hint"] == sid]
        served = next(((n, s["url"], m) for n, s in servers.items() if s["status"] == "SERVING"
                       for m in s["models"] if any(h in m.lower() for h in seat["match_hints"])), None)
        entry = {**seat, "on_disk": bool(paths), "weight_paths": [w["path"] for w in paths],
                 "weight_bytes": sum(w["size_bytes"] for w in paths),
                 "server_status": "SERVING" if served else
                 ("NOT_SERVING" if any(s["status"] == "SERVING" for s in servers.values()) else "NO_SERVER_REACHABLE"),
                 "endpoint": served[1] if served else None,
                 "served_model": served[2] if served else None}
        seat_min_free = max(MIN_FREE_VRAM_MIB, int(seat.get("min_free_vram_mib") or 0))
        reason = (f"licence gate {seat['license_gate_status']}" if seat["license_gate_status"] != "cleared"
                  else "weights not on disk" if not paths
                  else "no local server is serving this seat" if not served
                  else "live_probe not requested" if not live_probe
                  else "foreground_unknown: yield to foreground work (B7)" if snapshot["fullscreen"] is None
                  else "foreground_busy: yield to foreground work (B7)" if snapshot["fullscreen"] is True
                  else "on_demand_only: exceeds safe VRAM ceiling" if seat.get("policy") == "on_demand_only"
                  else "free VRAM unknown" if free is None
                  else f"free VRAM {free} MiB below {seat_min_free} MiB watermark" if free < seat_min_free
                  else None)
        short = _timing_probe(served[1], served[2], post) if reason is None else _not_run(reason)
        nr = _not_run(reason or "needs a controlled long-context load; short probe only")
        entry["measurements"] = {"32k": nr, "128k": nr, "512k": nr, "peak_vram_mib": nr, "short_probe": short}
        entry["status"] = "MEASURED" if short["status"] == "MEASURED" else "NOT_RUN"
        entry["reason"] = None if entry["status"] == "MEASURED" else short["reason"]
        out_seats[sid] = entry

    return {"schema_version": SCHEMA_VERSION, "generated_utc": _utc(),
            "safe_vram_ceiling_gib": SAFE_VRAM_CEILING_GIB, "min_free_vram_mib": MIN_FREE_VRAM_MIB,
            "live_probe": live_probe, "gpu_snapshot": snapshot,
            "baseline": _baseline(snapshot, observed_workload),
            "weight_roots": {r: os.path.isdir(r) for r in weight_roots},
            "servers": servers, "seats": out_seats, "discovered_weights": weights}


# -- scheduler gate -----------------------------------------------------------------------------
def select_seat_for_task(fit_table: dict, *, role: str, context_tokens: int = 8192, free_vram_mib: int,
                         foreground_busy: bool = False, is_idle_or_night: bool = False,
                         allow_on_demand: bool = False) -> dict:
    """Deterministic gate; returns {allowed, seat_id, model, endpoint, reason, watermark_ok}."""
    table = (fit_table or {}).get("seats") or {}
    sid = next((k for k in MODEL_SEATS if role == k or role in MODEL_SEATS[k].get("roles", [])), None)
    watermark_ok = free_vram_mib >= MIN_FREE_VRAM_MIB
    res = {"allowed": False, "seat_id": sid, "model": None, "endpoint": None, "reason": "",
           "watermark_ok": watermark_ok}
    if sid is None:
        res["reason"] = f"unknown role {role!r}"
        return res
    _RUNTIME_KEYS = ("endpoint", "served_model", "server_status", "status", "measurements", "on_disk", "weight_paths", "weight_bytes")
    raw_row = table.get(sid, {}) if isinstance(table.get(sid), dict) else {}
    seat = {**MODEL_SEATS[sid], **{k: raw_row[k] for k in _RUNTIME_KEYS if k in raw_row}}
    res["model"], res["endpoint"] = seat.get("model"), seat.get("endpoint")
    if seat.get("license_gate_status", "cleared") != "cleared" or seat.get("drafter_license_cleared") is False:
        res["reason"] = f"licence gate: {seat.get('license_gate_status')}"
    elif foreground_busy:
        res["reason"] = "foreground_busy: yield to foreground work (B7)"
    elif not watermark_ok:
        res["reason"] = f"below_watermark: {free_vram_mib} MiB free < {MIN_FREE_VRAM_MIB} MiB (B4)"
    elif seat.get("policy") == "on_demand_only" and not allow_on_demand:
        res["reason"] = "on_demand_only: exceeds safe VRAM ceiling, needs allow_on_demand=True"
    elif seat.get("policy") == "on_demand_only" and free_vram_mib < seat.get("min_free_vram_mib", 15360):
        res["reason"] = f"on_demand_only: needs >= {seat.get('min_free_vram_mib', 15360)} MiB free, have {free_vram_mib}"
    elif seat.get("night_or_idle_only") and not is_idle_or_night:
        res["reason"] = "night_or_idle_only: seat runs only when idle or at night"
    elif context_tokens >= LONG_CONTEXT_TOKENS and not is_idle_or_night:
        res["reason"] = f"long_context: {context_tokens} tokens >= {LONG_CONTEXT_TOKENS} needs idle or night (DEC-31)"
    else:
        res.update(allowed=True, reason="ok")
    return res


# -- CLI ----------------------------------------------------------------------------------------
def write_table(table: dict, path: str | Path | None = None) -> Path:
    p = Path(path) if path else _REPO_ROOT / DEFAULT_TABLE_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(table, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return p


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--write-table", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--live-probe", action="store_true")
    a = ap.parse_args(argv)
    table = run_fit_trial(live_probe=a.live_probe)
    if a.write_table or a.out:
        print(f"wrote {write_table(table, a.out)}")
    print(json.dumps({k: {"status": v["status"], "on_disk": v["on_disk"], "server": v["server_status"]}
                      for k, v in table["seats"].items()}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
