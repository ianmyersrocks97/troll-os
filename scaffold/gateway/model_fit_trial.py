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
import http.client
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from scaffold.gateway.qwen4_profile import license_record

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
        **license_record(),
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


def _model_key(value: str) -> str:
    """Trial labels refer to the primary model, never an alternative in the same family."""
    if not isinstance(value, str) or not 0 < len(value) <= 256:
        raise ValueError("invalid model identifier")
    key = value.lower().removesuffix(".gguf")
    # The admitted llama-swap name omits its quantization suffix.
    return "nanbeige4.3-3b-q4_k_m" if key == "nanbeige4.3-3b" else key


def matches_trial_model(seat_id: str, reported: str) -> bool:
    """Check a concrete service identifier against the name published in Model Seats."""
    rule = MODEL_SEATS.get(seat_id)
    return (rule is not None and isinstance(reported, str) and 0 < len(reported) <= 256
            and _model_key(reported) == _model_key(rule["model"]))


def _model_base(endpoint: str) -> str:
    from scaffold.v4_runtime.router import validate_local_endpoint

    if not isinstance(endpoint, str) or any(ord(c) <= 32 for c in endpoint):
        raise PermissionError("invalid model endpoint")
    try:
        base = validate_local_endpoint(endpoint)
        parsed = urllib.parse.urlsplit(base)
    except ValueError as exc:
        raise PermissionError("invalid model endpoint") from exc
    if (parsed.path not in ("", "/v1") or "?" in endpoint or "#" in endpoint or parsed.username is not None):
        raise PermissionError("invalid model endpoint")
    return base


def _night_or_idle() -> bool:
    from scaffold.v4_governance.vram_broker import input_idle_seconds

    hour = datetime.now().hour
    if hour >= 23 or hour < 7:
        return True
    idle = input_idle_seconds()
    return type(idle) in (float, int) and 60 <= idle < math.inf


def _http_get_json(url: str, timeout_s: float) -> Any:
    from scaffold.v4_runtime.router import _NoRedirect  # refuses redirects off loopback
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    with opener.open(urllib.request.Request(url, method="GET"), timeout=timeout_s) as resp:
        return json.loads(resp.read(1 << 20).decode("utf-8", "replace"))


def probe_local_servers(endpoints=None, *, timeout_s: float = 2.0) -> dict:
    """GET the model list of each loopback endpoint. Non-loopback/:4000/unknown ports -> REFUSED, no I/O."""
    if endpoints is None:
        endpoints = _DEFAULT_ENDPOINTS
    if not isinstance(endpoints, dict):
        endpoints = {str(u): str(u) for u in endpoints}
    out: dict[str, dict] = {}
    for name, url in endpoints.items():
        try:
            base = _model_base(url)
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
        items = body.get("data", body.get("models")) if isinstance(body, dict) else None
        if not isinstance(items, list):
            out[name] = {"url": base, "status": "DOWN", "models": [], "reason": "invalid model catalog"}
            continue
        ids = []
        for row in items:
            if isinstance(row, dict):
                item = row.get("id") or row.get("name") or row.get("model")
                if isinstance(item, str) and 0 < len(item) <= 256:
                    ids.append(item)
        out[name] = {"url": base, "status": "SERVING", "models": ids, "reason": ""}
    return out


def resident_models(base: str, timeout_s: float = 2.0) -> list[str] | None:
    """Require an active model instance. A catalog entry alone can trigger a cold load."""
    try:
        parsed = urllib.parse.urlsplit(_model_base(base))
        root = parsed._replace(path="").geturl()
        if parsed.port == 1234:
            data = _http_get_json(root + "/api/v1/models", timeout_s)
            ids = []
            for row in data["models"]:
                if row.get("type") != "llm":
                    continue
                for active in row["loaded_instances"]:
                    if _model_key(active["id"]) == _model_key(row["key"]):
                        ids.append(active["id"])
        elif parsed.port == 11434:
            data = _http_get_json(root + "/api/ps", timeout_s)
            ids = [row["name"] for row in data["models"]]
        elif parsed.port == 8080:
            data = _http_get_json(root + "/running", timeout_s)
            ids = [row["model"] for row in data["running"] if row.get("state") == "ready"]
        else:
            return None  # Strata's catalog alone is insufficient
        if not all(isinstance(m, str) and m and len(m) <= 256 for m in ids):
            return None
        return sorted(set(ids))
    except (ValueError, OSError, TypeError, AttributeError, KeyError, OverflowError, http.client.HTTPException):
        return None


def _post_stream(url: str, payload: dict, timeout_s: float) -> dict:
    """Read loopback stream timings, usage and the terminal completion marker."""
    from scaffold.v4_runtime.router import _NoRedirect, validate_local_endpoint
    validate_local_endpoint(url)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    ttft = None
    usage_tokens = prompt_tokens = None
    finished = False
    with opener.open(req, timeout=timeout_s) as resp:
        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            if line[5:].strip() == "[DONE]":
                finished = True
                break
            try:
                obj = json.loads(line[5:])
            except ValueError:
                continue
            if obj.get("usage"):
                usage_tokens = obj["usage"].get("completion_tokens")
                prompt_tokens = obj["usage"].get("prompt_tokens")
            for ch in obj.get("choices") or []:
                d = ch.get("delta") or {}
                if d.get("content") or d.get("reasoning_content"):
                    ttft = ttft if ttft is not None else time.perf_counter() - t0
    return {"ttft_s": ttft, "elapsed_s": time.perf_counter() - t0,
            "completion_tokens": usage_tokens, "prompt_tokens": prompt_tokens, "finished": finished}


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
    if not isinstance(r, dict) or r.get("finished") is not True:
        return _not_run("short probe did not receive a completed stream")
    n, el, ttft = r.get("completion_tokens"), r.get("elapsed_s"), r.get("ttft_s")
    # A streamed delta can contain a partial token or several tokens. Only the
    # server's usage field establishes throughput. Reject malformed measurements.
    if (type(n) is not int or not 0 < n <= 16 or type(el) not in (float, int) or not 0 < el <= 30
            or round(el * 1000, 1) <= 0 or type(ttft) not in (float, int) or not 0 <= ttft <= el):
        return _not_run("timing probe lacks a valid usage count, first token or elapsed time")
    # Include time to first token in the aggregate throughput.
    return {"status": "MEASURED", "max_tokens": 16, "completion_tokens": n,
            "tok_per_s": round(n / el, 2), "ttft_ms": round(ttft * 1000, 1),
            "elapsed_ms": round(el * 1000, 1)}


CONTEXT_LIMITS = {"32k": 32768, "128k": 131072, "512k": 524288}


def measure_resident_context(tier: str, *, post_fn=None) -> dict:
    """Time the admitted daily model on an isolated idle lease. Never load a model.

    Calibrate the chat template with two tiny prompts. Count only responses
    with exactly the requested prompt length and an explicit completion count.
    Throughput includes prefill and the first token, as for the short probe.
    """
    from scaffold.gateway import vram_swap as swap
    from scaffold.v4_governance import vram_broker as vb

    limit = CONTEXT_LIMITS[tier]
    model = "nanbeige4.3-3b"
    base = _DEFAULT_ENDPOINTS["llama_swap"]
    post = post_fn or _post_stream

    def ready():
        idle = vb.input_idle_seconds()
        if (type(idle) not in (float, int) or not 60 <= idle < math.inf or vb.foreground_fullscreen() is not False
                or swap.is_voice_priority_active() or resident_models(base) != [model]):
            return False
        free = (vb.sample_device_vram() or {}).get("free_mib")
        return type(free) is int and free >= MIN_FREE_VRAM_MIB

    def request(words, maximum):
        if not ready():
            raise swap.GpuBusy("idle conditions changed")
        payload = {"model": model, "max_tokens": maximum, "stream": True, "temperature": 0,
                   "stream_options": {"include_usage": True},
                   "chat_template_kwargs": {"enable_thinking": False},
                   "messages": [{"role": "user", "content":
                                 "Read the filler first." + " A" * words + "\nCount from 1 to 40."}]}
        return post(base + "/chat/completions", payload, 300.0)

    try:
        with swap.measurement_lock(model):
            if MODEL_SEATS["daily_coexistence"]["license_gate_status"] != "cleared":
                return _not_run("model clearance unavailable")
            # A ready instance alone does not establish the size of its one active slot.
            running = _http_get_json(base[:-3] + "/running", 3.0)["running"]
            if len(running) != 1 or running[0]["model"] != model or running[0]["state"] != "ready":
                return _not_run("dedicated resident unavailable")
            args = running[0]["cmd"].split()
            if (args.count("-m") != 1 or args[args.index("-m")+1] != "C:/hexGenieOS/models/Nanbeige4.3-3B-Q4_K_M.gguf"
                    or args.count("-np") != 1 or args[args.index("-np")+1] != "1" or args.count("-c") != 1
                    or int(args[args.index("-c")+1]) < limit or "--no-context-shift" not in args
                    or args[args.index("--reasoning")+1] != "off"):
                return _not_run("resident context or reasoning settings unsuitable")
            calibration = [request(n, 1)["prompt_tokens"] for n in (8, 72)]
            a, b = calibration
            if type(a) is not int or type(b) is not int or not 8 <= a < 1024 or b - a != 64:
                return _not_run("cannot establish template overhead")
            target = limit - 16
            result = request(target - (a - 8), 16)
            n, prompt = result["completion_tokens"], result["prompt_tokens"]
            first, elapsed = result["ttft_s"], result["elapsed_s"]
            if (not ready() or type(prompt) is not int or prompt != target
                    or type(n) is not int or not 0 < n <= 16 or result.get("finished") is not True
                    or type(first) not in (int, float) or type(elapsed) not in (int, float)
                    or not 0 <= first <= elapsed < math.inf or not 0 < elapsed <= 300):
                return _not_run("full prompt or response could not be confirmed")
            item = {"status": "MEASURED", "context_tokens": limit, "prompt_tokens": prompt,
                    "completion_tokens": n, "max_tokens": 16, "tok_per_s": round(n / elapsed, 4),
                    "elapsed_ms": round(elapsed * 1000, 1), "ttft_ms": round(first * 1000, 1),
                    "measured_utc": _utc()}
            for flag, name in (("-ctk", "cache_k"), ("-ctv", "cache_v")):
                if flag in args and args[args.index(flag)+1] in ("f16", "q8_0", "q4_0"):
                    item[name] = args[args.index(flag)+1]
            return item
    except (KeyError, IndexError, TypeError, AttributeError, ValueError, OverflowError, OSError, swap.GpuBusy, http.client.HTTPException):
        return _not_run("resident timing unavailable")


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
    if live_probe and seats is not None and any(sid not in MODEL_SEATS or seat != MODEL_SEATS[sid]
                                                for sid, seat in seats.items()):
        raise ValueError("live timing requires the configured roster")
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
    for srv in servers.values():
        srv["resident"] = resident_models(srv["url"]) if srv["status"] == "SERVING" else None
    weights = discover_local_weights(weight_roots)
    post = post_fn or _post_stream

    out_seats: dict[str, dict] = {}
    for sid, seat in seats.items():
        paths = [w for w in weights if w["seat_hint"] == sid]
        advertised = [(n, s["url"], m) for n, s in servers.items() if s["status"] == "SERVING"
                      for m in s["models"] if any(h in m.lower() for h in seat["match_hints"])]
        resident = [row for row in advertised if row[2] in (servers[row[0]]["resident"] or ())]
        # Discovery hints are useful for inventory. Only the actual named model can earn a speed.
        served = next((row for row in resident if matches_trial_model(sid, row[2])), None)
        entry = {**seat, "on_disk": bool(paths), "weight_paths": [w["path"] for w in paths],
                 "weight_bytes": sum(w["size_bytes"] for w in paths),
                 "server_status": "SERVING" if served else "RESIDENCY_UNCONFIRMED" if advertised else
                 ("NOT_SERVING" if any(s["status"] == "SERVING" for s in servers.values()) else "NO_SERVER_REACHABLE"),
                 "endpoint": served[1] if served else None,
                 "served_model": served[2] if served else None}
        seat_min_free = max(MIN_FREE_VRAM_MIB, int(seat.get("min_free_vram_mib") or 0))
        reason = (f"licence gate {seat['license_gate_status']}" if seat["license_gate_status"] != "cleared"
                  else "weights not on disk" if not paths
                  else "on_demand_only: exceeds safe VRAM ceiling" if live_probe and resident and seat.get("policy") == "on_demand_only"
                  else "model advertised without a confirmed resident instance" if advertised and not served
                  else "no local server is serving this seat" if not served
                  else "live_probe not requested" if not live_probe
                  else "foreground_unknown: yield to foreground work (B7)" if snapshot["fullscreen"] is None
                  else "foreground_busy: yield to foreground work (B7)" if snapshot["fullscreen"] is True
                  else "free VRAM unknown" if free is None
                  else f"free VRAM {free} MiB below {seat_min_free} MiB watermark" if free < seat_min_free
                  else "embedding models cannot answer a chat timing probe" if sid == "local_embeddings"
                  else None)
        if reason is None:
            from scaffold.gateway.vram_swap import GpuBusy, measurement_lock
            try:
                with measurement_lock(served[2]):
                    if served[2] not in (resident_models(served[1]) or ()):
                        short = _not_run("resident instance changed before probe")
                    elif fg_fn() is not False:
                        short = _not_run("foreground changed before probe")
                    elif seat.get("night_or_idle_only") and not _night_or_idle():
                        short = _not_run("night_or_idle_only: trial requires idle time or night")
                    elif (sampler() or {}).get("free_mib", 0) < seat_min_free:
                        short = _not_run("free VRAM changed before probe")
                    else:
                        short = _timing_probe(served[1], served[2], post)
            except (GpuBusy, OSError):
                short = _not_run("GPU lease unavailable")
        else:
            short = _not_run(reason)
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
    table = fit_table.get("seats") if isinstance(fit_table, dict) else None
    table = table if isinstance(table, dict) else {}
    sid = next((k for k in MODEL_SEATS if role == k or role in MODEL_SEATS[k].get("roles", [])), None)
    watermark_ok = free_vram_mib >= MIN_FREE_VRAM_MIB
    res = {"allowed": False, "seat_id": sid, "model": None, "endpoint": None, "reason": "",
           "watermark_ok": watermark_ok}
    if sid is None:
        res["reason"] = f"unknown role {role!r}"
        return res
    seat = MODEL_SEATS[sid]
    res["model"] = seat["model"]
    row = table.get(sid)
    if isinstance(row, dict) and row.get("endpoint") is not None:
        try:
            res["endpoint"] = _model_base(row["endpoint"])
        except PermissionError:
            res["reason"] = "invalid local model endpoint"
            return res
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
def saved_trial(table: dict) -> dict:
    """Keep recorded performance in the image, without the workstation inventory.

    Endpoints, model paths, process names and probe diagnostics are local observations.
    The scheduler and UI must not mistake them for services on the booted machine.
    """
    from datetime import datetime, timezone
    from scaffold.v4_governance.vram_broker import model_seat_summary

    public = model_seat_summary(table)
    public["schema_version"] = public.pop("schema")
    recorded = datetime.fromisoformat(table["generated_utc"])
    if recorded.tzinfo is None:
        raise ValueError("trial timestamp needs a UTC offset")
    public.update(generated_utc=recorded.astimezone(timezone.utc).isoformat(),
                  live_probe=table.get("live_probe") is True, min_free_vram_mib=MIN_FREE_VRAM_MIB,
                  safe_vram_ceiling_gib=SAFE_VRAM_CEILING_GIB)
    for key, seat in public["seats"].items():
        if seat["status"] == "NOT_RUN":
            raw = table["seats"].get(key)
            if seat["license_gate_status"] != "cleared":
                reason = "artifact review pending"
            elif isinstance(raw, dict) and raw.get("on_disk") is False:
                reason = "weights absent at the time of the trial"
            elif isinstance(raw, dict) and raw.get("server_status") == "RESIDENCY_UNCONFIRMED":
                reason = "model advertised without a confirmed resident instance"
            else:
                reason = "no verified short timing"
            seat["reason"] = reason
    return public


def write_table(table: dict, path: str | Path | None = None) -> Path:
    default = _REPO_ROOT / DEFAULT_TABLE_PATH
    p = Path(path) if path else default
    if p.resolve() == default.resolve() or (p.exists() and default.exists() and p.samefile(default)):
        table = saved_trial(table)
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
