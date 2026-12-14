"""S0-07: scoped OpenTelemetry configuration and measured GPU windows.

Adopts the pinned upstream collector and nvidia-ml-py. Never modifies a user's
CLI configuration. All exported text is discarded except allowlisted metadata.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from contextvars import ContextVar
from types import SimpleNamespace
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import tarfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
ENDPOINT = "http://127.0.0.1:4318"
RESOURCE_KEYS = ["service.name", "service.version", "work_id", "lane", "executor.class", "hive.run_id"]
NUMERIC_KEYS = ["gen_ai.usage.input_tokens", "gen_ai.usage.output_tokens", "gen_ai.usage.total_tokens",
                "gen_ai.usage.cache_read.input_tokens", "gen_ai.usage.cache_creation.input_tokens",
                "input_tokens", "output_tokens", "cache_read_tokens", "cache_creation_tokens",
                "duration_ms", "latency_ms", "http.response.status_code", "http.status_code",
                "input_token_count", "output_token_count", "cached_input_token_count",
                "reasoning_output_token_count", "total_token_count"]
TEXT_KEYS = ["work_id", "metadata.work_id", "lane", "metadata.lane", "executor.class", "hive.run_id",
             "gen_ai.request.model", "gen_ai.response.model", "model", "served_by", "metadata.served_by",
             "litellm.model_group", "litellm.provider.model",
             "litellm.metadata.work_id", "litellm.metadata.lane", "litellm.metadata.run_id",
             "event.name", "event.sequence", "session.id", "request.id", "query_source", "type"]

_collector_endpoint = ContextVar("collector_endpoint", default=ENDPOINT)
_receipt_sender = ContextVar("receipt_sender", default=None)
# Only the verified launcher binds this check. Public marker scopes cannot
# supply paths or detach a private reader by overriding the endpoint.
_private_ledger = ContextVar("private_ledger", default=None)


def _target():
    binding = _private_ledger.get()
    if binding is not None:
        binding()  # Reject expired copies and mismatched routes before export.
    return _collector_endpoint.get()


@contextmanager
def collector_scope(port: int, *, receipt_sender=None):
    """Target an independently owned local collector in this context only."""
    if type(port) is not int or not 49152 <= port <= 65535:
        raise ValueError("collector port must be an integer in 49152..65535")
    token = _collector_endpoint.set(f"http://127.0.0.1:{port}")
    sender_token = _receipt_sender.set(receipt_sender)
    try:
        yield
    finally:
        _receipt_sender.reset(sender_token)
        _collector_endpoint.reset(token)


_SIGNALS = {"traces": ("resourceSpans", "scopeSpans", "spans"),
            "logs": ("resourceLogs", "scopeLogs", "logRecords")}


def _marker_payload(signal, resource, tags, fields):
    def attributes(data):
        return [{"key": k, "value": {"stringValue": v}} for k, v in data.items()]

    resources, scopes, records = _SIGNALS[signal]
    event = dict(fields, attributes=attributes(tags))
    return {resources: [{"resource": {"attributes": attributes(resource)}, scopes: [{records: [event]}]}]}


def _markers_visible(days, rollup, resource, markers):
    # Match the two host records in this snapshot alone. Reject ambiguous copies
    # even if an earlier record in this snapshot looked valid.
    nonce = resource["hive.run_id"]
    found = set()
    for day in days:
        with day.open(encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                obj = rollup.parse(line)
                for signal, (resources, scopes, records) in _SIGNALS.items():
                    for group in rollup.objects(obj.get(resources, [])):
                        base_items = group.get("resource", {}).get("attributes", [])
                        base = rollup.attrs(base_items)
                        for scope in rollup.objects(group.get(scopes, [])):
                            for record in rollup.objects(scope.get(records, [])):
                                event_items = record.get("attributes", [])
                                event = rollup.attrs(event_items)
                                if base is None or event is None:
                                    raise ValueError("ambiguous receipt attributes")
                                if nonce not in (base.get("hive.run_id"), event.get("request.id"), record.get("traceId")):
                                    continue
                                tags, fields = markers[signal]
                                if (signal in found or base != resource or event != tags
                                        or any(set(a) != {"key", "value"} for a in base_items + event_items)
                                        or any(record.get(k) != v for k, v in fields.items())):
                                    raise ValueError("invalid or duplicate receipt marker")
                                found.add(signal)
    return found == markers.keys()


def receipt_snapshot(snapshot, rollup):
    """Fence ordered, host-owned exports after both steps, then reuse the same bytes."""
    if _target() == ENDPOINT:
        return snapshot()
    send = _receipt_sender.get()
    if not callable(send):
        raise ValueError("scoped receipt sender unavailable")

    deadline = time.monotonic() + 5
    nonce = secrets.token_hex(16)
    stamp = str(time.time_ns())
    resource = {"service.name": "hive.receipt", "hive.run_id": nonce}
    markers = {}
    for signal in _SIGNALS:
        tags = {"event.name": "hive.receipt." + signal, "request.id": nonce}
        fields = {"traceId": nonce, "spanId": secrets.token_hex(8)}
        if not int(nonce, 16) or not int(fields["spanId"], 16):
            raise ValueError("invalid receipt identity")
        if signal == "traces":
            fields.update(name="hive.operation", startTimeUnixNano=stamp, endTimeUnixNano=stamp)
        else:
            fields.update(timeUnixNano=stamp)
        markers[signal] = tags, fields
        payload = _marker_payload(signal, resource, tags, fields)
        if time.monotonic() >= deadline or send(signal, payload, deadline) is not True:
            raise ValueError("receipt marker not accepted")

    # A private reader keeps continuity across polls, never across reconciliations.
    binding = _private_ledger.get()
    poll = SimpleNamespace(binding=binding, deadline=deadline, previous=None) if binding is not None else None
    while time.monotonic() < deadline:
        days = snapshot() if poll is None else snapshot(_poll=poll)
        visible = _markers_visible(days, rollup, resource, markers)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        if visible:
            return days
        time.sleep(min(0.1, remaining))
    raise TimeoutError("receipt markers unavailable")


def sha(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def dump(path: Path, data, exclusive=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x" if exclusive else "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def safe_id(value):
    if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}", value):
        raise ValueError("invalid telemetry identifier")
    return value


def _privacy_statements(target):
    result = [f'keep_keys({target}, {json.dumps(NUMERIC_KEYS + TEXT_KEYS)})']
    for key in NUMERIC_KEYS:
        result.append(f'delete_key({target}, "{key}") where {target}["{key}"] != nil and not IsInt({target}["{key}"]) and not IsDouble({target}["{key}"])')
    # Metadata is not a place for free-form text, JSON, URLs, or API keys.
    for key in TEXT_KEYS:
        result.append(f'delete_key({target}, "{key}") where {target}["{key}"] != nil and not IsMatch(String({target}["{key}"]), "^[A-Za-z0-9_.:/@-]{{1,150}}$")')
    return result


def collector_config(path: Path):
    address = _target().removeprefix("http://")
    base = [f'keep_keys(resource.attributes, {json.dumps(RESOURCE_KEYS)})',
            'keep_keys(scope.attributes, [])', 'set(scope.name, "hive.redacted")', 'set(scope.version, "")']
    # Resource fields must not become an alternate free-text export channel.
    base += [f'delete_key(resource.attributes, "{key}") where resource.attributes["{key}"] != nil and not IsMatch(String(resource.attributes["{key}"]), "^[A-Za-z0-9_.:/@-]{{1,150}}$")'
             for key in RESOURCE_KEYS]
    trace = base + _privacy_statements("span.attributes") + [
        'set(span.name, "hive.operation")', 'set(span.status.message, "")',
        'set(span.trace_state, "")', 'set(span.events, nil)', 'set(span.links, nil)']
    logs = base + _privacy_statements("log.attributes") + [
        'set(log.body, "redacted")', 'set(log.severity_text, "")']
    metrics = base + _privacy_statements("datapoint.attributes") + [
        'set(metric.description, "")', 'set(metric.unit, "")',
        'set(metric.name, "hive.redacted.metric")', 'set(datapoint.exemplars, nil)']
    return {
        "receivers": {"otlp": {"protocols": {"http": {"endpoint": address}}}},
        "processors": {"transform/privacy": {"error_mode": "propagate", "trace_statements": trace,
            "log_statements": logs, "metric_statements": metrics}, "batch": {"timeout": "1s"}},
        "exporters": {"file": {"path": str(path), "format": "json", "append": True, "flush_interval": "1s"}},
        "service": {"telemetry": {"logs": {"level": "warn"}, "metrics": {"level": "none"}},
            "pipelines": {signal: {"receivers": ["otlp"], "processors": ["transform/privacy", "batch"],
                "exporters": ["file"]} for signal in ("traces", "logs", "metrics")}}
    }


def verify_collector():
    pin = json.loads((ROOT / "pins.yaml").read_text())["tools"]["otel-collector"]
    archive = ROOT / "runtime/downloads" / pin["url"].rsplit("/", 1)[-1]
    binary = Path(pin["runtime_path"]) / "otelcol-contrib.exe"
    if sha(archive) != pin["sha256"]:
        raise RuntimeError("collector archive does not match pin")
    with tarfile.open(archive, "r:gz") as tf:
        members = [m for m in tf.getmembers() if Path(m.name).name == binary.name and m.isfile()]
        if len(members) != 1:
            raise RuntimeError("unexpected collector archive")
        with tf.extractfile(members[0]) as f:
            expected = hashlib.file_digest(f, "sha256").hexdigest()
    if sha(binary) != expected:
        raise RuntimeError("installed collector differs from pinned archive")
    return binary, expected


def start_collector():
    if _collector_endpoint.get() != ENDPOINT:
        raise RuntimeError("start_collector is unavailable inside collector_scope")
    binary, binary_hash = verify_collector()
    # A bind probe refuses to replace or stop any existing listener.
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 4318))
    day = dt.datetime.now().astimezone().date().isoformat()
    dest = ROOT / "ledger/otel" / f"{day}.jsonl"
    dest.parent.mkdir(parents=True, exist_ok=True)
    evidence = ROOT / "evidence/s0-07-builder"
    config = ROOT / "runtime/telemetry" / f"collector-{time.time_ns()}.json"
    dump(config, collector_config(dest), exclusive=True)
    env = os_environment()
    checked = subprocess.run([str(binary), "validate", "--config", str(config)], cwd=ROOT, env=env,
                             capture_output=True, text=True, timeout=60)
    dump(evidence / f"validation-{time.time_ns()}.json", {"exit": checked.returncode, "output": checked.stdout + checked.stderr})
    if checked.returncode:
        raise RuntimeError("collector rejected generated config; see validation receipt")
    stamp = time.time_ns()
    log_path = evidence / f"collector-process-{stamp}.log"
    p = None
    try:
        with log_path.open("xb") as log:
            p = subprocess.Popen([str(binary), "--config", str(config)], cwd=ROOT, env=env, stdout=log, stderr=log,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for _ in range(100):
            if p.poll() is not None:
                raise RuntimeError("collector exited; see process log")
            try:
                with socket.create_connection(("127.0.0.1", 4318), timeout=.2):
                    break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError("collector did not listen")
        result = {"pid": p.pid, "binary": str(binary), "binary_sha256": binary_hash, "config": str(config),
                  "config_sha256": sha(config), "ledger": str(dest), "endpoint": ENDPOINT, "process_log": str(log_path),
                  "started_at": dt.datetime.now(dt.timezone.utc).isoformat()}
        info = evidence / "collector.json"
        if info.exists():
            info = evidence / f"collector-{stamp}.json"
        dump(info, result, exclusive=True)
        result["evidence"] = str(info)
        return result
    except BaseException:
        if p is not None:
            try:
                if p.poll() is None:
                    p.kill()
            finally:
                p.wait(timeout=10)
        raise


OS_ENVIRONMENT_NAMES = frozenset({
    "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATH", "PATHEXT",
    "TEMP", "TMP", "TMPDIR", "USERPROFILE", "HOME", "HOMEDRIVE", "HOMEPATH",
    "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)",
    "PROGRAMW6432", "USERNAME", "USER", "LOGNAME", "COMPUTERNAME", "OS",
    "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "LANG", "LC_ALL", "TZ",
})


def os_environment(base=None):
    """Select OS/auth-location names without forwarding keys or runtime overrides.

    Values are local OS configuration, not shell input. Callers must not evaluate
    them or treat this name filter as validation of an executable or workspace.
    """
    source = os.environ if base is None else base
    return {key: value for key, value in source.items()
            if key.upper() in OS_ENVIRONMENT_NAMES}


def environment(work_id, lane, executor_class, run_id="default", base=None):
    """Allow only OS basics and normal subscription-auth locations from the parent.

    Even an explicit base is filtered. Callers add their reviewed, purpose-specific
    values afterwards; no inherited tokens, runtime overrides or VERIFY paths pass.
    """
    env = os_environment(base)
    env.update({"NO_PROXY": "127.0.0.1,localhost", "PYTHONUTF8": "1",
                "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1", "DO_NOT_TRACK": "1"})
    attrs = {"work_id": safe_id(work_id), "lane": safe_id(lane), "executor.class": safe_id(executor_class),
             "hive.run_id": safe_id(run_id)}
    env.update({"OTEL_EXPORTER_OTLP_ENDPOINT": _target(), "OTEL_EXPORTER_OTLP_PROTOCOL": "http/protobuf",
                "OTEL_EXPORTER": "otlp_http", "OTEL_SERVICE_NAME": "hexGenieOS",
                "OTEL_RESOURCE_ATTRIBUTES": ",".join(f"{k}={v}" for k, v in attrs.items()),
                "OTEL_METRICS_EXPORTER": "otlp", "OTEL_LOGS_EXPORTER": "otlp", "OTEL_TRACES_EXPORTER": "otlp",
                "OTEL_METRIC_EXPORT_INTERVAL": "1000", "OTEL_LOGS_EXPORT_INTERVAL": "1000",
                "OTEL_BSP_SCHEDULE_DELAY": "500", "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
                "OTEL_LOG_USER_PROMPTS": "0", "OTEL_LOG_ASSISTANT_RESPONSES": "0",
                "OTEL_LOG_TOOL_DETAILS": "0", "OTEL_LOG_TOOL_CONTENT": "0", "OTEL_LOG_RAW_API_BODIES": "0",
                "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT": "false",
                "LITELLM_OTEL_BAGGAGE_METADATA_KEYS": "requester_metadata.work_id,requester_metadata.lane,requester_metadata.run_id", "HIVE_WORK_ID": work_id})
    return env


def codex_config_args(work_id, lane, run_id="default"):
    endpoint = _target()
    settings = {
        "otel.environment": "hexGenieOS-local", "otel.log_user_prompt": False,
        "otel.log_agent_responses": False, "otel.log_guardian_assessments": False,
        "otel.log_sse_deltas": False, "otel.tool_result.max_bytes": 0,
        "otel.exporter": {"otlp-http": {"endpoint": endpoint + "/v1/logs", "protocol": "json"}},
        "otel.trace_exporter": {"otlp-http": {"endpoint": endpoint + "/v1/traces", "protocol": "json"}},
        "otel.metrics_exporter": {"otlp-http": {"endpoint": endpoint + "/v1/metrics", "protocol": "json"}},
        "otel.span_attributes": {"work_id": safe_id(work_id), "lane": safe_id(lane),
                                  "executor.class": "A", "hive.run_id": safe_id(run_id)},
    }
    def toml(v):
        if isinstance(v, dict):
            return "{" + ", ".join(f"{json.dumps(k)} = {toml(x)}" for k, x in v.items()) + "}"
        return json.dumps(v)
    return [part for key, value in settings.items() for part in ("-c", key + "=" + toml(value))]


class GPUWindow:
    """Whole-device utilization integral during an exclusive work-order window.

    This is time-window attribution, not per-process GPU execution time. Other
    GPU users (OBS, desktop, incumbent) contribute and are not subtracted.
    """
    def __init__(self, work_id, run_id="default", index=0):
        self.work_id, self.run_id, self.index = safe_id(work_id), safe_id(run_id), index
        self.stop = threading.Event()
        self.samples, self.errors = [], []

    def __enter__(self):
        self.start = time.time()
        def sample():
            try:
                import pynvml as nv
                nv.nvmlInit()
                handle = nv.nvmlDeviceGetHandleByIndex(self.index)
                while not self.stop.is_set():
                    util = nv.nvmlDeviceGetUtilizationRates(handle)
                    self.samples.append({"t": time.time(), "gpu_percent": util.gpu,
                                         "memory_bytes": nv.nvmlDeviceGetMemoryInfo(handle).used})
                    self.stop.wait(1)
                nv.nvmlShutdown()
            except Exception as e:
                self.errors.append(type(e).__name__)
        self.thread = threading.Thread(target=sample, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.end = time.time()
        self.stop.set()
        self.thread.join(5)
        # Do not fill sampling gaps with an invented utilization estimate.
        integral = 0.0
        covered = 0.0
        for left, right in zip(self.samples, self.samples[1:]):
            seconds = right["t"] - left["t"]
            if 0 <= seconds <= 2.5:
                integral += seconds * left["gpu_percent"] / 100 / 60
                covered += seconds
        reason = None if len(self.samples) >= 2 and not self.errors else "NVML sampling failed or fewer than two samples"
        result = {"work_id": self.work_id, "run_id": self.run_id, "start": self.start, "end": self.end,
                  "method": "1 Hz NVML whole-device utilization integrated over work_id window; includes other GPU users",
                  "gpu_minutes": integral if reason is None else None, "null_reason": reason,
                  "window_minutes": (self.end - self.start) / 60, "covered_seconds": covered,
                  "samples": self.samples, "errors": self.errors}
        self.path = ROOT / "ledger/gpu" / f"{self.work_id}-{self.run_id}-{time.time_ns()}.json"
        dump(self.path, result, exclusive=True)
        self.result = result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["start", "gpu-smoke"])
    a = ap.parse_args()
    if a.action == "start":
        print(json.dumps(start_collector(), indent=2))
    else:
        with GPUWindow("HX-S0-07", "nvml-smoke") as window:
            time.sleep(3.2)
        print(json.dumps({"evidence": str(window.path), "samples": len(window.samples), "errors": window.errors}))
