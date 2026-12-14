"""Offline checks of public dev metadata. No I/O, evaluator or route activation."""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import json
import math
import re


INC = "openai/openai/gpt-oss-20b"
ALT = "openai/nanbeige4.3-3b"
DEFAULT, SECOND = "hive-default", "local-second"
SIZES = {"hive_sql": 16, "hive_extract": 14}
CAPTURE = "00702de20919f122f97426495709d6ea624d5db944914214e274a0aea574db55"
PARAMS = {"temperature": 0, "seed": 412, "reasoning_effort": "low",
          "nanbeige_server_thinking": "off", "concurrency": 1}


@dataclass(frozen=True)
class Expected:
    """Trusted run manifest. Digests bind the three byte streams in argument order."""
    run_id: str
    suite: str
    route: str
    fault_after: int | None
    ids: tuple[tuple[str | int, str | int], ...]  # dataset, Inspect hook
    scorer: str
    incumbent_deployment: str
    alternate_deployment: str
    digests: tuple[str, str, str]


@dataclass(frozen=True)
class InspectSample:
    id: str | int
    sample_id: str | int
    model: str
    gateway_backend: dict
    scores: dict
    error_type: str | None


@dataclass(frozen=True)
class Inspect:
    # Host binds the log to this run independently of result.json.
    run_id: str
    suite: str
    split: str
    model: str
    status: str
    samples: tuple[InspectSample, ...]


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def same(a, b):
    """JSON equality without Python's True == 1 == 1.0."""
    if type(a) is not type(b):
        return False
    if type(b) is dict:
        return a.keys() == b.keys() and all(same(a[k], v) for k, v in b.items())
    if type(b) in (tuple, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def fields(row, names):
    require(type(row) is dict and row.keys() == set(names.split()), "record fields")


def unique(pairs):
    row = dict(pairs)
    require(len(row) == len(pairs), "duplicate key")
    return row


def finite(raw):
    value = float(raw)
    require(math.isfinite(value), "nonfinite")
    return value


def parse(data, rows=1):
    # One UTF-8 JSON object or at most 'rows' newline-delimited objects.
    require(type(data) is bytes and 0 < len(data) <= 65536, "byte limit")
    try:
        lines = data.decode("utf-8")
        lines = [lines] if rows == 1 else lines.removesuffix("\n").split("\n")
        require(len(lines) <= rows, "row limit")
        values = [json.loads(line, object_pairs_hook=unique, parse_constant=finite,
                             parse_float=finite) for line in lines]
        require(all(type(v) is dict for v in values), "object")
        return values[0] if rows == 1 else values
    except (ValueError, OverflowError, RecursionError):
        raise ValueError("malformed metadata") from None


def identifier(value):
    return type(value) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", value)


def metric(value, integer=False):
    require((type(value) is int or (not integer and type(value) is float))
            and 0 <= value <= 2**53 - 1, "invalid measurement")
    return value


def measurements(report):
    result = {"wall_seconds": metric(report["wall_seconds"])}
    for key in ("gpu_minutes", "vram_peak_bytes"):
        value = report[key]
        result[key] = None if value is None else metric(value, key == "vram_peak_bytes")
    result.update(ttft_seconds=None, decode_tokens_per_second=None)
    return result


def context(host, log):
    require(type(host) is Expected and type(log) is Inspect, "context")
    names = (host.run_id, host.scorer, host.incumbent_deployment, host.alternate_deployment)
    require(all(map(identifier, names)) and names[2] != names[3], "host bindings")
    require(type(host.suite) is str and host.suite in SIZES
            and type(host.route) is str and host.route in (DEFAULT, SECOND), "public dev scope")
    n = SIZES[host.suite]
    if host.fault_after is not None:
        require(host.suite == "hive_sql" and host.route == DEFAULT
                and type(host.fault_after) is int and 0 < host.fault_after < n, "fault scope")
    require(type(host.ids) is tuple and len(host.ids) == n, "manifest length")
    for pair in host.ids:
        require(type(pair) is tuple and len(pair) == 2 and all(
            identifier(x) or (type(x) is int and 0 <= x < 2**53) for x in pair), "sample IDs")
    for column in zip(*host.ids):
        require(len(set(map(str, column))) == n, "duplicate sample IDs")
    require((log.run_id, log.suite, log.split, log.model, log.status) ==
            (host.run_id, host.suite, "dev", "openai/" + host.route, "success")
            and type(log.samples) is tuple and len(log.samples) == n, "Inspect run")
    return n


def check_report(r, host, n):
    # Strict projection only. Never ingest command transcripts, file locations or OBS payloads.
    fields(r, "work_id run_id suite split requested_route limited_diagnostic comparison_parameters "
           "started_at wall_seconds logs failure hook_errors serving_models samples accuracy "
           "accuracy_null_reason fault post_fault_samples restore incumbent_state_identical "
           "gpu_minutes vram_peak_bytes ttft_seconds decode_tokens_per_second")
    expected = dict(work_id="HX-S0-05", run_id=host.run_id, suite=host.suite, split="dev",
                    requested_route=host.route, limited_diagnostic=False, comparison_parameters=PARAMS,
                    failure=None, hook_errors=[], samples=n, accuracy_null_reason=None,
                    incumbent_state_identical=True, ttft_seconds=None, decode_tokens_per_second=None,
                    logs=[dict(status="success", samples=n,
                               metrics=dict(total_samples=n, completed_samples=n))])
    require(all(same(r[k], v) for k, v in expected.items()), "report identity or completion")
    require(type(r["started_at"]) is str and r["started_at"].endswith("+00:00"), "start time")
    try:
        stamp = datetime.fromisoformat(r["started_at"])
        require(stamp.isoformat() == r["started_at"], "start time")
        start = stamp.timestamp()
    except (ValueError, OverflowError, OSError):
        raise ValueError("start time") from None
    boundary = host.fault_after
    fault = r["fault"]
    if boundary is None:
        require(fault is None and r["restore"] is None, "unexpected fault")
    else:
        fields(fault, "attempted exit after_samples at")
        require(same(fault, dict(attempted=True, exit=0, after_samples=boundary,
                                at=metric(fault["at"]))) and same(r["restore"], {"exit": 0}),
                "fault or restoration")
    require(same(r["post_fault_samples"], 0 if boundary is None else n - boundary), "fault count")
    return start


def check(host, log, headers, samples, result):
    """Return a consistency summary or raise ValueError. Inputs and host objects stay untouched."""
    n = context(host, log)
    streams = (headers, samples, result)
    require(all(type(b) is bytes and 0 < len(b) <= 65536 for b in streams)
            and same(host.digests, tuple(sha256(b).hexdigest() for b in streams)), "run binding")
    events, rows, r = parse(headers, 4*n), parse(samples, n), parse(result)
    require(len(rows) == n, "sample count")
    start = check_report(r, host, n)
    totals = measurements(r)
    backends = {INC: ("http://127.0.0.1:1234/v1", host.incumbent_deployment),
                ALT: ("http://127.0.0.1:8080/v1", host.alternate_deployment)}
    counts, retries, missing = Counter(), Counter(), Counter()
    last, cursor, correct = start, 0, 0
    for i, ((dataset_id, hook_id), row, sample) in enumerate(zip(host.ids, rows, log.samples)):
        fields(row, "id sample_id served_by response_alias backend_api_base input_tokens "
               "output_tokens elapsed_seconds after_fault scores error_type")
        after = host.fault_after is not None and i >= host.fault_after
        require(type(sample) is InspectSample and same(row["id"], dataset_id)
                and same(row["sample_id"], hook_id) and same(sample.id, dataset_id)
                and same(sample.sample_id, hook_id), "sample order")
        require(row["error_type"] is sample.error_type is None and row["after_fault"] is after
                and row["response_alias"] == sample.model == host.route, "sample result")
        for key in ("input_tokens", "output_tokens", "elapsed_seconds"):
            if row[key] is None:
                missing[key] += 1
            else:
                metric(row[key], key != "elapsed_seconds")
        scores = row["scores"]
        fields(scores, host.scorer)
        value = scores[host.scorer]
        require(same(scores, sample.scores) and (value in ("C", "I") or
                (type(value) in (int, float) and value in (0, 1))), "score")
        correct += value in ("C", 1)

        # Consume contiguous attempts. A second 200 (even identical) cannot be skipped.
        while True:
            require(cursor < len(events), "missing response")
            e = events[cursor]
            cursor += 1
            fields(e, "sample_id status backend_model backend_api_base deployment_id after_fault received_at")
            t, status = metric(e["received_at"]), e["status"]
            require(same(e["sample_id"], hook_id) and e["after_fault"] is after
                    and last <= t <= start + totals["wall_seconds"], "response order")
            if host.fault_after is not None:
                at = r["fault"]["at"]
                require(t > at if after else t < at, "fault timestamp")
            last = t
            model, base, deployment = e["backend_model"], e["backend_api_base"], e["deployment_id"]
            require(type(status) is int and status in (200, 408, 429, 500, 502, 503, 504), "HTTP status")
            if status == 200 or (model, base, deployment) != (None, None, None):
                require(type(model) is str and model in backends
                        and (base, deployment) == backends[model], "deployment binding")
                require(host.route != SECOND or model == ALT, "unexpected direct backend")
            if status == 200:
                break
            retries[status] += 1
        require(same(sample.gateway_backend, e) and row["served_by"] == model
                and row["backend_api_base"] == base, "backend disagreement")
        if host.fault_after is not None:
            require(model == (ALT if after else INC), "wrong serving route")
        counts[model] += 1
    require(cursor == len(events), "extra responses")
    require(same(r["serving_models"], dict(counts))
            and same(r["accuracy"], correct / n), "report totals")
    return dict(scope="public dev projection only", suite=host.suite, fault_after=host.fault_after,
                requested_route=host.route, served_by=dict(counts),
                samples=n, post_fault_samples=r["post_fault_samples"], retries=dict(retries),
                accuracy=correct / n, missing_sample_metrics=dict(missing), **totals)


def historical(capture):
    """Validate the pinned public summary only. No inference about individual calls."""
    require(type(capture) is bytes and len(capture) <= 65536
            and sha256(capture).hexdigest() == CAPTURE, "capture digest")
    data = parse(capture)
    # Fixed expectations per run, never derive the serving split from the alias.
    expected = {
        "sql-dev-incumbent-v1": ("hive_sql", DEFAULT, 13, 3, 16, "mixed"),
        "sql-dev-second-v1": ("hive_sql", SECOND, 0, 16, 11, "direct"),
        "extract-dev-incumbent-v1": ("hive_extract", DEFAULT, 14, 0, 0, "incumbent"),
        "extract-dev-second-v1": ("hive_extract", SECOND, 0, 14, 0, "direct"),
        "sql-fault-v1": ("hive_sql", DEFAULT, 5, 11, 11, "reported fault"),
        "sql-dev-second-metadata-v2": ("hive_sql", SECOND, 0, 16, 11, "metadata rerun"),
    }
    require(data["status"] == "BLOCKED" and data["new_execution"] == "NOT_RUN"
            and data["fault"]["all_responses_200"] is True
            and data["fault"]["incumbent_restored_identically"] is True, "public scope")
    reports = data["public_dev_results"]
    require([r["run_id"] for r in reports] == list(expected), "public runs")
    summaries = []
    for row in reports:
        suite, route, primary, secondary, correct, kind = expected[row["run_id"]]
        n = SIZES[suite]
        counts = {m: c for m, c in ((INC, primary), (ALT, secondary)) if c}
        require((row["suite"], row["split"], row["route"]) == (suite, "dev", route)
                and row["samples"] == sum(row["served_by"].values()) == n
                and counts == row["served_by"] and row["correct"] == correct
                and row["accuracy"] == correct / n and row["inspect_status"] == ["success"]
                and row["incumbent_state_identical"] is True, "aggregate disagreement")
        totals = measurements(dict(row, gpu_minutes=row["gpu_minutes_whole_device"]))
        summaries.append(dict(run_id=row["run_id"], suite=suite, requested_route=route,
                              served_by=counts, samples=n, accuracy=correct / n, kind=kind,
                              per_sample_verdict=None, **totals))
    return dict(observations=summaries, status=data["status"], new_execution=data["new_execution"],
                limits=("Aggregates only. Sequence and restoration are reported, no raw validation.",
                        "Original fault OTLP has gateway startup tags. No per-run reconciliation.",
                        "Separate metadata rerun. No repair evidence.",
                        "Whole-device GPU window. Non-streaming TTFT and decode rate unavailable."))
