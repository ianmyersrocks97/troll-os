"""Recompute work-order usage from sanitized collector JSONL, never estimates."""
from __future__ import annotations
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def identifier(text):
    if isinstance(text, str) and re.fullmatch(r"[A-Za-z0-9_.:/@-]{1,150}", text):
        return text
    return None


def value(v):
    if not isinstance(v, dict) or len(v) != 1:
        return None
    if "stringValue" in v:
        return identifier(v["stringValue"])
    if "intValue" in v and re.fullmatch(r"-?[0-9]{1,19}", str(v["intValue"])):
        return int(v["intValue"])
    if "doubleValue" in v and type(v["doubleValue"]) in (int, float):
        return v["doubleValue"]
    return None


def attrs(items):
    result = {}
    if not isinstance(items, list):
        return None
    for item in items:
        key = item.get("key") if isinstance(item, dict) else None
        if not isinstance(key, str) or key in result:
            return None  # Duplicate tags have no unambiguous precedence.
        result[key] = value(item.get("value"))
    return result


def parse(text):
    try:
        obj = json.loads(text)
    except (ValueError, RecursionError):
        raise ValueError("malformed telemetry JSON") from None
    if not isinstance(obj, dict):
        raise ValueError("malformed telemetry object")
    return obj


def objects(items):
    if not isinstance(items, list) or not all(isinstance(x, dict) for x in items):
        raise ValueError("malformed collector records")
    return items


def records(paths):
    for path in paths:
        with path.open(encoding="utf-8") as f:
            for number, line in enumerate(f, 1):
                if not line.strip():
                    continue
                envelope = parse(line)
                for resources_key, scopes_key, records_key, kind in (
                    ("resourceSpans", "scopeSpans", "spans", "span"),
                    ("resourceLogs", "scopeLogs", "logRecords", "log"),
                ):
                    for resource in objects(envelope.get(resources_key, [])):
                        base = resource.get("resource", {})
                        common = attrs(base.get("attributes", [])) if isinstance(base, dict) else None
                        if common is None:
                            continue
                        for scope in objects(resource.get(scopes_key, [])):
                            for record in objects(scope.get(records_key, [])):
                                event = attrs(record.get("attributes", []))
                                if event is None:
                                    continue
                                cls = event.get("executor.class", common.get("executor.class"))
                                if cls not in ("A", "B") or common.get("executor.class", cls) != cls:
                                    continue
                                yield kind, common | event, record, str(path), number


def nonnegative(n):
    return type(n) in (int, float) and 0 <= n <= sys.float_info.max


def timestamp(n):
    return n if re.fullmatch(r"[0-9]{1,20}", str(n)) else None


def add_windows(work_id, run_id, paths, usage, reasons):
    windows = []
    for path in paths:
        x = parse(path.read_text(encoding="utf-8"))
        if x.get("work_id") == work_id and (run_id is None or x.get("run_id") == run_id):
            windows.append(x)
    if not windows:
        return
    if not all(nonnegative(x.get("start")) and nonnegative(x.get("end")) and x["end"] > x["start"]
               for x in windows):
        reasons["gpu_minutes"] = reasons["wall_minutes"] = "invalid NVML work-order window"
        return
    windows.sort(key=lambda x: x["start"])
    if any(b["start"] < a["end"] for a, b in zip(windows, windows[1:])):
        reasons["gpu_minutes"] = reasons["wall_minutes"] = "overlapping NVML windows; refusing double attribution"
        return
    usage["wall_minutes"] = sum((x["end"] - x["start"]) / 60 for x in windows)
    reasons.pop("wall_minutes")
    if all(nonnegative(x.get("gpu_minutes")) for x in windows):
        minutes = sum(float(x["gpu_minutes"]) for x in windows)
        if nonnegative(minutes):
            usage["gpu_minutes"] = minutes
            reasons.pop("gpu_minutes")
            return
    reasons["gpu_minutes"] = "missing or invalid NVML measurement"


class ReplayConflict(ValueError):
    """Two different measurements claim the same operation."""


def rollup(work_id, paths, executor_class, gpu_paths=(), run_id=None):
    if executor_class not in ("A", "B"):
        raise ValueError("invalid executor class")
    seen, selected = {}, []
    for kind, a, r, path, line in records(paths):
        cls = a["executor.class"]
        wid = a.get("litellm.metadata.work_id", a.get("metadata.work_id", a.get("work_id")))
        run_key = "litellm.metadata.run_id" if "litellm.metadata.run_id" in a else "hive.run_id"
        event_run_id = a.get(run_key)
        if not identifier(wid) or (run_key in a and not identifier(event_run_id)):
            continue
        if kind == "span":
            # Codex cache reads are included. Review spans are separate operations.
            inputs = (a.get("gen_ai.usage.input_tokens"),)
            out = a.get("gen_ai.usage.output_tokens")
            identity = ("B" if cls == "B" else "A-span",
                        identifier(r.get("traceId")), identifier(r.get("spanId")))
        elif cls == "A" and a.get("event.name") == "api_request":
            # Claude logs are incremental. Validate each cache counter before adding.
            inputs = (a.get("input_tokens"), a.get("cache_read_tokens", 0), a.get("cache_creation_tokens", 0))
            out = a.get("output_tokens")
            sequence = a.get("event.sequence")
            identity = ("A", identifier(a.get("session.id")), identifier(sequence) or timestamp(sequence),
                        timestamp(r.get("timeUnixNano")))
        else:
            continue
        if None in identity or not all(nonnegative(n) and n < 2**63 and int(n) == n for n in (*inputs, out)):
            continue

        response_model = identifier(a.get("gen_ai.response.model") or a.get("model"))
        backend = identifier(a.get("litellm.provider.model") or a.get("metadata.served_by") or a.get("served_by"))
        if not backend and response_model not in ('incumbent', 'local-second', 'hive-default'):
            backend = response_model
        start, end = timestamp(r.get("startTimeUnixNano")), timestamp(r.get("endTimeUnixNano"))
        matches = cls == executor_class and wid == work_id and (run_id is None or event_run_id == run_id)
        # Check identity before filtering: changing class, work or run must not
        # make a replay invisible. Ignore conflicts wholly outside this scope.
        key = (kind, *map(str, identity[1:]))
        measurement = (cls, wid, event_run_id, inputs, out, response_model, backend, start, end)
        if key in seen:
            previous, included = seen[key]
            if (included or matches) and previous != measurement:
                raise ReplayConflict("conflicting replay of a measured event")
            continue
        seen[key] = measurement, matches
        if matches:
            selected.append({"input_tokens": sum(map(int, inputs)), "output_tokens": int(out),
                             "model": response_model, "served_by": backend, "run_id": event_run_id,
                             "source": path, "line": line, "identity": identity,
                             "start_ns": start, "end_ns": end})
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
        add_windows(work_id, run_id, gpu_paths, usage, reasons)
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
    try:
        result = rollup(a.work_id, a.ledger or sorted((ROOT / "ledger/otel").glob("*.jsonl")), a.executor_class,
                        sorted((ROOT / "ledger/gpu").glob("*.json")), run_id=a.run_id)
        encoded = json.dumps(result, indent=2, allow_nan=False) + "\n"
    except ReplayConflict as exc:
        ap.error(str(exc))
    except (OSError, ValueError):
        ap.error("cannot read valid telemetry")
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(encoded, encoding="utf-8")
        print(json.dumps({"output": str(a.out), "usage": result["usage"], "calls": len(result["calls"])}))
    else:
        print(encoded)
