"""Recompute work-order usage from sanitized collector JSONL, never estimates."""
from __future__ import annotations
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def value(v):
    if "stringValue" in v:
        return v["stringValue"]
    if "intValue" in v:
        return int(v["intValue"])
    if "doubleValue" in v:
        return float(v["doubleValue"])
    if "boolValue" in v:
        return v["boolValue"]
    return None


def attrs(items):
    return {x["key"]: value(x.get("value", {})) for x in items}


def records(paths):
    for path in paths:
        with path.open(encoding="utf-8") as f:
            for number, line in enumerate(f, 1):
                if not line.strip():
                    continue
                envelope = json.loads(line)
                for resources_key, scopes_key, records_key, kind in (
                    ("resourceSpans", "scopeSpans", "spans", "span"),
                    ("resourceLogs", "scopeLogs", "logRecords", "log"),
                ):
                    for resource in envelope.get(resources_key, []):
                        resource_attributes = attrs(resource.get("resource", {}).get("attributes", []))
                        for scope in resource.get(scopes_key, []):
                            for record in scope.get(records_key, []):
                                merged = resource_attributes | attrs(record.get("attributes", []))
                                yield kind, merged, record, str(path), number


def rollup(work_id, paths, executor_class, gpu_paths=(), run_id=None):
    seen, selected = set(), []
    for kind, a, r, path, line in records(paths):
        wid = a.get("litellm.metadata.work_id") or a.get("metadata.work_id") or a.get("work_id")
        if wid != work_id:
            continue
        event_run_id = a.get("litellm.metadata.run_id") or a.get("hive.run_id")
        if run_id is not None and event_run_id != run_id:
            continue
        if executor_class == "B":
            if kind != "span" or not all(k in a for k in ("gen_ai.usage.input_tokens", "gen_ai.usage.output_tokens")):
                continue
            inp, out = a["gen_ai.usage.input_tokens"], a["gen_ai.usage.output_tokens"]
            identity = ("B", r.get("traceId"), r.get("spanId"))
        elif kind == "span" and a.get("executor.class") == "A" and all(
                k in a for k in ("gen_ai.usage.input_tokens", "gen_ai.usage.output_tokens")):
            # Codex exports one measured usage span per inference operation.
            # Cache-read tokens are already included in its input counter.
            # Automatic-review operations may have their own trace IDs and are
            # additional usage, not copies of the main turn's counters.
            inp, out = a["gen_ai.usage.input_tokens"], a["gen_ai.usage.output_tokens"]
            identity = ("A-span", r.get("traceId"), r.get("spanId"))
        else:
            # Claude API-request log events are incremental. Do not also count
            # spans or cumulative metrics carrying the same counters.
            if kind != "log" or a.get("event.name") != "api_request":
                continue
            if not all(k in a for k in ("input_tokens", "output_tokens")):
                continue
            inp = a["input_tokens"] + a.get("cache_read_tokens", 0) + a.get("cache_creation_tokens", 0)
            out = a["output_tokens"]
            identity = ("A", a.get("session.id"), a.get("event.sequence"), r.get("timeUnixNano"))
        if any(x is None for x in identity) or identity in seen:
            continue
        if not all(isinstance(n, (int, float)) and n >= 0 for n in (inp, out)):
            continue
        seen.add(identity)
        response_model = a.get("gen_ai.response.model") or a.get("model")
        backend = a.get("litellm.provider.model") or a.get("metadata.served_by") or a.get("served_by")
        if not backend and response_model not in ('incumbent', 'local-second', 'hive-default'):
            backend = response_model
        selected.append({"input_tokens": inp, "output_tokens": out, "model": response_model,
                         "served_by": backend,
                         "run_id": event_run_id,
                         "source": path, "line": line, "identity": identity,
                         "start_ns": r.get("startTimeUnixNano"), "end_ns": r.get("endTimeUnixNano")})
    usage = {"input_tokens": sum(x["input_tokens"] for x in selected) if selected else None,
             "output_tokens": sum(x["output_tokens"] for x in selected) if selected else None,
             "paid_usd": None if executor_class == "A" else 0,
             "gpu_minutes": None, "wall_minutes": None}
    reasons = {"gpu_minutes": "no measured NVML window matched", "wall_minutes": "no measured run window matched"}
    if not selected:
        reasons.update({"input_tokens": "no supported, measured token events matched work_id",
                        "output_tokens": "no supported, measured token events matched work_id"})
    if executor_class == "A":
        reasons["paid_usd"] = "subscription (not metered per call)"
        reasons["gpu_minutes"] = "subscription CLI remote inference; local GPU attribution does not apply"
    else:
        windows = []
        for p in gpu_paths:
            x = json.loads(p.read_text())
            if x.get("work_id") == work_id and (run_id is None or x.get("run_id") == run_id):
                windows.append(x)
        if windows:
            # Refuse double attribution when windows overlap.
            windows.sort(key=lambda x: x["start"])
            overlaps = any(b["start"] < a["end"] for a, b in zip(windows, windows[1:]))
            if overlaps:
                reasons["gpu_minutes"] = "overlapping NVML work-order windows; refusing double attribution"
            elif all(x.get("gpu_minutes") is not None for x in windows):
                usage["gpu_minutes"] = sum(x["gpu_minutes"] for x in windows)
                reasons.pop("gpu_minutes")
            if not overlaps:
                usage["wall_minutes"] = sum((x["end"] - x["start"]) / 60 for x in windows)
                reasons.pop("wall_minutes")
    return {"work_id": work_id, "scope": "work order" if run_id is None else "run:" + run_id,
            "executor_class": executor_class, "usage": usage, "null_reasons": reasons,
            "calls": selected, "paid_policy": "Class A subscription; Class B local-only provider configuration, no paid credentials",
            "token_method": "B: unique inference spans; A: Claude incremental api_request events including cache input, plus Codex unique measured usage spans (cache already included). Codex automatic-review operations are included when exported; main turn.completed may omit them. No cumulative metrics are added.",
            "call_null_reasons": {"model": "usage event did not export a model identifier",
                                  "served_by": "usage event did not export backend identity; a gateway alias is not proof of the serving model",
                                  "run_id": "usage event did not export a request or process run identifier",
                                  "start_ns": "log event has no span start timestamp",
                                  "end_ns": "log event has no span end timestamp"},
            "gpu_method": "1 Hz NVML whole-device utilization integrated by non-overlapping work_id window; not per-process GPU time"}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("work_id")
    ap.add_argument("--class", dest="executor_class", choices=["A", "B"], required=True)
    ap.add_argument("--ledger", action="append", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--run-id", help="Restrict both raw usage and NVML windows to one measured run")
    a = ap.parse_args()
    result = rollup(a.work_id, a.ledger or sorted((ROOT / "ledger/otel").glob("*.jsonl")), a.executor_class,
                    sorted((ROOT / "ledger/gpu").glob("*.json")), run_id=a.run_id)
    encoded = json.dumps(result, indent=2) + "\n"
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(encoded, encoding="utf-8")
        print(json.dumps({"output": str(a.out), "usage": result["usage"], "calls": len(result["calls"])}))
    else:
        print(encoded)
