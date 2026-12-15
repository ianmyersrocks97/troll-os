"""Offline adapter from a trusted, materialized Inspect 0.3.297 EvalLog to S0-05."""
from dataclasses import dataclass, replace
from datetime import datetime
from hashlib import sha256
import json

from inspect_ai.log import EvalLog, EvalSample
from inspect_ai.model._model_output import usage_input_tokens

if __package__:
    from . import check_s0_05_routes as audit
else:
    import check_s0_05_routes as audit


@dataclass(frozen=True)
class Origin:
    """Verifier-pinned Inspect identities, independent of the outer Expected.run_id."""
    run_id: str
    eval_id: str
    task_id: str
    task: str


_KEEP = ("work_id run_id suite split requested_route limited_diagnostic comparison_parameters "
         "started_at wall_seconds failure hook_errors serving_models samples accuracy "
         "accuracy_null_reason post_fault_samples incumbent_state_identical gpu_minutes "
         "vram_peak_bytes ttft_seconds decode_tokens_per_second")
_FULL = (_KEEP + " logs fault restore backend_identity_source budget_remaining_seconds_at_start "
         "obs gpu_evidence unknowns")
_ROW = ("id sample_id served_by response_alias backend_api_base input_tokens output_tokens "
        "elapsed_seconds after_fault scores error_type")
_BACKEND = "sample_id status backend_model backend_api_base deployment_id after_fault received_at"


def _require(ok):
    if not ok:
        raise ValueError("inconsistent evidence")


def _bounded(value, depth=0):
    # Also check opaque OBS and Inspect summary data before discarding them.
    _require(depth <= 12)
    if type(value) in (dict, list):
        _require(len(value) <= 128)
        if type(value) is dict:
            for key in value:
                _bounded(key, depth + 1)
            value = value.values()
        for item in value:
            _bounded(item, depth + 1)
    elif type(value) is str:
        _require(len(value.encode("utf-8")) <= 8192 and "\0" not in value)
    elif type(value) in (int, float):
        _require(abs(value) < 2**53)


def _check_run(host, origin, log, n):
    _require(type(origin) is Origin and type(log) is EvalLog and log.version == 2)
    ids = (host.run_id, origin.run_id, origin.eval_id, origin.task_id)
    _require(all(map(audit.identifier, ids)) and len(set(ids)) == len(ids))
    spec, results = log.eval, log.results
    _require(audit.same(origin.task, host.suite) and audit.same(spec.task, host.suite))
    _require(audit.same((spec.run_id, spec.eval_id, spec.task_id),
                        (origin.run_id, origin.eval_id, origin.task_id)))
    _require(spec.task_args.get("split") == "dev" and spec.task_args_passed == {"split": "dev"}
             and spec.model == "openai/" + host.route and spec.shards is None
             and spec.model_base_url in (None, "http://127.0.0.1:4000/v1"))
    for name in ("inspect_ai", "inspect-ai"):
        _require(name not in spec.packages or spec.packages[name] == "0.3.297")
    for plan in (spec.model_generate_config, log.plan.config):
        for key in ("temperature", "seed", "reasoning_effort"):
            value = getattr(plan, key)
            _require(value is None or value == audit.PARAMS[key])
    config, dataset = spec.config, spec.dataset
    _require(config.limit is config.sample_id is None and
             (config.sample_shuffle is None or config.sample_shuffle is False)
             and audit.same((config.epochs, config.max_samples, config.retry_on_error), (1, 1, 0))
             and config.fail_on_error is False and config.log_samples is not False
             and config.log_model_api is False)
    _require(audit.same(dataset.samples, n) and dataset.shuffled is not True and
             (dataset.sample_ids is None or audit.same(dataset.sample_ids, [x for x, _ in host.ids])))
    _require(log.status == "success" and log.error is None and log.invalidated is False
             and not log.log_updates and not log.config_updates and audit.same(log.total_samples, n)
             and type(log.samples) is list and len(log.samples) == n)
    _require(results is not None and results.early_stopping is None and
             audit.same((results.total_samples, results.completed_samples), (n, n))
             and (results.logged_samples is None or audit.same(results.logged_samples, n)))
    _require(len(results.scores) == 1)
    score = results.scores[0]
    _require(score.name == score.scorer == host.scorer
             and (score.scored_samples is None or audit.same(score.scored_samples, n))
             and (score.unscored_samples is None or audit.same(score.unscored_samples, 0)))


def _sample(host, sample, row):
    audit.fields(row, _ROW)
    _require(row["error_type"] is None)
    _require(type(sample) is EvalSample and audit.same(sample.epoch, 1)
             and sample.error is sample.invalidation is sample.limit is None
             and not sample.error_retries and not sample.model_fallbacks)
    output = sample.output
    _require(output.error is output.fallback is None and output.model == host.route)
    backend = output.metadata["gateway_backend"]
    audit.fields(backend, _BACKEND)
    audit.fields(sample.scores, host.scorer)
    value = sample.scores[host.scorer].value
    _require(type(value) in (int, float, str) and value in ("C", "I", 0, 1)
             and audit.same(row["scores"], {host.scorer: value}))
    usage = output.usage
    if usage is not None:
        for tokens in (usage.input_tokens, usage.input_tokens_cache_read, usage.input_tokens_cache_write):
            if tokens is not None:
                audit.metric(tokens, integer=True)
    _require(audit.same(row["input_tokens"], usage_input_tokens(usage))
             and audit.same(row["output_tokens"], usage.output_tokens if usage else None)
             and audit.same(row["elapsed_seconds"], output.time))
    # The checker joins both IDs and the actual metadata to the successful response.
    return audit.InspectSample(sample.id, sample.uuid, output.model, backend.copy(),
                               {host.scorer: value}, None)


def _report(host, log, r):
    audit.fields(r, _FULL)
    _bounded(r)
    _require(r["failure"] is r["accuracy_null_reason"] is None and r["hook_errors"] == []
             and audit.same(r["comparison_parameters"], audit.PARAMS)
             and type(r["serving_models"]) is dict
             and r["serving_models"].keys() <= {audit.INC, audit.ALT})
    # Inspect can truncate timestamps to seconds. Never infer a local time zone.
    start = datetime.fromisoformat(r["started_at"])
    created = datetime.fromisoformat(log.eval.created)
    _require(start.tzinfo is not None and created.tzinfo is not None and
             int(start.timestamp()) <= created.timestamp() <= start.timestamp() + audit.metric(r["wall_seconds"]))
    _require(r["backend_identity_source"] ==
             "x-litellm-model-name and x-litellm-model-api-base response headers; body model remains unmodified alias")
    _require(10 <= audit.metric(r["budget_remaining_seconds_at_start"]) <= 1800
             and type(r["gpu_evidence"]) is str and r["gpu_evidence"].strip()
             and type(r["unknowns"]) is list and len(r["unknowns"]) == 1
             and type(r["unknowns"][0]) is str and r["unknowns"][0].strip())
    audit.fields(r["obs"], "idle_start idle_end active_end")
    _require(all(type(v) is dict for v in r["obs"].values()))
    _require(type(r["logs"]) is list and len(r["logs"]) == 1)
    entry = r["logs"][0]
    audit.fields(entry, "status location samples metrics")
    _require(entry["location"] == log.location and log.location.strip()
             and entry["status"] == log.status and audit.same(entry["samples"], len(log.samples))
             and audit.same(entry["metrics"], log.results.model_dump(warnings="error")))
    for key, m in log.results.scores[0].metrics.items():
        if key == "accuracy" or m.name.rsplit("/", 1)[-1] == "accuracy":
            _require(m.value == r["accuracy"])

    out = {key: r[key] for key in _KEEP.split()}
    metrics = entry["metrics"]
    out["logs"] = [dict(status=entry["status"], samples=entry["samples"],
                        metrics={k: metrics[k] for k in ("total_samples", "completed_samples")})]
    for key, action, keep in (("fault", "stop", "attempted exit after_samples at"),
                              ("restore", "start", "exit")):
        command = r[key]
        if host.fault_after is None:
            _require(command is None)
            out[key] = None
            continue
        audit.fields(command, keep + " argv stdout stderr")
        argv = command["argv"]
        _require(audit.same(command["exit"], 0) and type(argv) is list and len(argv) == 3
                 and type(argv[0]) is str and argv[0].replace("\\", "/").endswith("/lms.exe")
                 and argv[0] == r["fault"]["argv"][0] and argv[1:] == ["server", action]
                 and type(command["stdout"]) is type(command["stderr"]) is str)
        out[key] = {k: command[k] for k in keep.split()}
    return json.dumps(out, allow_nan=False).encode()


def check(host: audit.Expected, origin: Origin, log: EvalLog, headers: bytes,
          samples: bytes, result: bytes):
    """Host binds log to this trial separately. Expected.digests cover all ORIGINAL streams."""
    try:
        raw = headers, samples, result
        _require(type(host) is audit.Expected and
                 all(type(b) is bytes and 0 < len(b) <= 65536 for b in raw) and
                 audit.same(host.digests, tuple(sha256(b).hexdigest() for b in raw)))
        _require(type(host.suite) is str and host.suite in ("hive_sql", "hive_extract"))
        n = audit.SIZES[host.suite]
        _require(type(host.ids) is tuple and len(host.ids) == n)
        _check_run(host, origin, log, n)
        events, rows = audit.parse(headers, 4*n), audit.parse(samples, n)
        _require(len(events) >= n and len(rows) == n)
        for event in events:
            audit.fields(event, _BACKEND)
        reduced = _report(host, log, audit.parse(result))
        records = tuple(_sample(host, s, row) for s, row in zip(log.samples, rows))
        projected = audit.Inspect(host.run_id, host.suite, log.eval.task_args["split"],
                                  log.eval.model, log.status, records)
        bound = replace(host, digests=host.digests[:2] + (sha256(reduced).hexdigest(),))
        return audit.check(bound, projected, headers, samples, reduced)
    except Exception:
        # Do not retain parser exceptions, model details or evidence-selected keys.
        pass
    raise ValueError("unverified public dev evidence")
