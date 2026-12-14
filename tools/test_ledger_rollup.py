"""Offline tests for the receipt rollup. All telemetry is generated here."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
from ledger_rollup import rollup


def attributes(values):
    return [{"key": key, "value": val if isinstance(val, dict) else
             {"intValue": str(val)} if type(val) is int else {"stringValue": val}}
            for key, val in values.items()]


def event(cls, name="op", inp=5, out=2, *, log=False, tags=None, resource=None):
    base = {"work_id": "job", "hive.run_id": "run"}
    if cls is not None:
        base["executor.class"] = cls
    if log:
        keys = ("resourceLogs", "scopeLogs", "logRecords")
        record = {"timeUnixNano": "100"}
        attrs = {"event.name": "api_request", "session.id": name, "event.sequence": 1,
                 "input_tokens": inp, "output_tokens": out}
    else:
        keys = ("resourceSpans", "scopeSpans", "spans")
        record = {"traceId": name, "spanId": "span"}
        attrs = {"gen_ai.usage.input_tokens": inp, "gen_ai.usage.output_tokens": out}
    record["attributes"] = attributes(attrs | (tags or {}))
    return {keys[0]: [{"resource": {"attributes": attributes(base | (resource or {}))},
                       keys[1]: [{keys[2]: [record]}]}]}


def ledger(folder, name, *rows):
    path = folder / name
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def window(folder, name="gpu.json", **values):
    return ledger(folder, name, {"work_id": "job", "run_id": "run", "start": 10, "end": 70,
                                 "gpu_minutes": 0.5} | values)


def check(result, inp, out, count, gpu=None, wall=None):
    paid = None if result["executor_class"] == "A" else 0
    assert result["usage"] == {"input_tokens": inp, "output_tokens": out, "paid_usd": paid,
                               "gpu_minutes": gpu, "wall_minutes": wall}
    assert len(result["calls"]) == count
    for key, value in result["usage"].items():
        if value is None:
            assert result["null_reasons"][key]
    if paid is None:
        assert result["null_reasons"]["paid_usd"] == "subscription (not metered per call)"


def test(folder):
    gateway = event("B", "gw", 17, 3, resource={"work_id": "startup", "hive.run_id": "startup"},
                    tags={"litellm.metadata.work_id": "job", "metadata.work_id": "legacy",
                          "litellm.metadata.run_id": "run", "gen_ai.response.model": "incumbent",
                          "litellm.provider.model": "local-model"})
    rows = ledger(folder, "mixed.jsonl",
                  event(None, "codex", tags={"executor.class": "A", "gen_ai.usage.cache_read.input_tokens": 4}),
                  gateway, event("A", "review", 2, 1), event("B", "other", resource={"hive.run_id": "next"}),
                  event("A", log=True, tags={"cache_read_tokens": 3, "cache_creation_tokens": 4}),
                  event("A", "metric", log=True, tags={"event.name": "summary"}),
                  event("B", "wrong", log=True), event(None, "untagged"), event(None, "missing", log=True),
                  event("C", "other-class"), event("A", "mixed", tags={"executor.class": "B"}),
                  event("B", "mixed-log", log=True, tags={"executor.class": "A"}))
    gpu = [window(folder), window(folder, "other.json", run_id="next")]
    check(rollup("job", [rows], "A", gpu, "run"), 19, 5, 3)
    b = rollup("job", [rows], "B", gpu, "run")
    check(b, 17, 3, 1, 0.5, 1)
    assert b["calls"][0]["served_by"] == "local-model"
    check(rollup("job", [rows], "B", gpu), 22, 5, 2)  # overlapping windows
    check(rollup("startup", [rows], "B"), None, None, 0)
    check(rollup("job", [rows], "A", run_id="missing"), None, None, 0)
    check(rollup("job", [], "B", [*gpu[:1], window(folder, "later.json", start=70, end=130)]),
          None, None, 0, 1, 2)
    alias = ledger(folder, "alias.jsonl", event(None, tags={"executor.class": "B", "model": "incumbent"}))
    assert rollup("job", [alias], "B")["calls"][0]["served_by"] is None
    print("Mixed A=19/5, B=17/3, all-run B=22/5. Checked aliases, run filters, nulls and GPU overlap.")


def cli(folder, cls, *paths, out=None):
    # Run the unchanged command in a disposable tree so its default GPU glob
    # cannot open a real ledger, including when testing an earlier revision.
    script = folder / "tools" / "ledger_rollup.py"
    script.parent.mkdir(exist_ok=True)
    shutil.copyfile(TOOLS / script.name, script)
    args = [sys.executable, "-IB", str(script), "job", "--class", cls, "--run-id", "run"]
    for path in paths:
        args.extend(["--ledger", str(path)])
    if out:
        args.extend(["--out", str(out)])
    return subprocess.run(args, cwd=folder, capture_output=True, text=True, timeout=10)


def contract(folder):
    gpu = folder / "ledger" / "gpu"
    gpu.mkdir(parents=True)
    window(gpu)
    a, b = event("A", log=True, tags={"cache_read_tokens": 2}), event("B")
    first = ledger(folder, "first.jsonl", a, b, a)
    again = ledger(folder, "again.jsonl", b, a)
    for cls, expected in [("A", (7, 2, 1)), ("B", (5, 2, 1, 0.5, 1))]:
        result = cli(folder, cls, first, again)
        assert result.returncode == 0
        check(json.loads(result.stdout), *expected)
    output = folder / "receipt.json"
    codex = ledger(folder, "codex.jsonl", event("A", "codex"), event("A", "codex", inp=8))
    result = cli(folder, "A", codex)
    assert result.returncode != 0 and not result.stdout and "conflict" in result.stderr.lower()
    for cls, change in [
        ("A", event("A", log=True, inp=6, tags={"cache_read_tokens": 1})),
        ("B", event("B", out=3)),
        ("B", event("B", tags={"litellm.metadata.run_id": "other"})),
        ("B", event("B", tags={"litellm.metadata.work_id": "other"})),
        ("B", event("A")),
        ("B", event("B", tags={"litellm.provider.model": "other"})),
    ]:
        conflict = ledger(folder, "conflict.jsonl", change)
        for paths in ([first, conflict], [conflict, first]):
            try:
                rollup("job", paths, cls, run_id="run")
            except ValueError as error:
                assert "conflict" in str(error).lower()
            else:
                raise AssertionError("conflicting replay accepted")
            result = cli(folder, cls, *paths, out=output)
            assert result.returncode != 0 and "conflict" in result.stderr.lower()
            assert not result.stdout and not output.exists()
    print("CLI and API deduplicate exports and reject six conflicting replays in both file orders.")


def security(folder):
    canary = "synthetic private text"
    missing = event("B")
    missing["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["attributes"].pop()
    duplicate = event("A")
    duplicate["resourceSpans"][0]["resource"]["attributes"].extend(attributes({"executor.class": "B"}))
    invalid = ledger(folder, "missing.jsonl", missing, duplicate, event("A", ""),
                     event("B", tags={"litellm.metadata.run_id": ""}),
                     event("B", tags={"litellm.metadata.work_id": ""}))
    for cls in ("A", "B"):
        check(rollup("job", [invalid], cls), None, None, 0)
    for bad in [-1, {"intValue": True}, {"intValue": canary}, {"doubleValue": "NaN"},
                {"doubleValue": "Infinity"}, {"doubleValue": float("nan")}, {"doubleValue": float("inf")},
                {"boolValue": True}, {"stringValue": "2"}]:
        rows = ledger(folder, "invalid.jsonl", event("B", inp=bad),
                      event("A", log=True, tags={"cache_read_tokens": bad}))
        for cls in ("A", "B"):
            check(rollup("job", [rows], cls), None, None, 0)
    for bad in [-1, False, float("inf"), None]:
        check(rollup("job", [], "B", [window(folder, gpu_minutes=bad)]), None, None, 0, None, 1)
        check(rollup("job", [], "B", [window(folder, end=bad)]), None, None, 0)
    private = event("B", tags={"prompt": canary, "completion": canary, "secret": canary})
    path = ledger(folder, "private.jsonl", private)
    result = cli(folder, "B", path)
    assert result.returncode == 0 and canary not in result.stdout + result.stderr
    check(json.loads(result.stdout), 5, 2, 1)
    for row in [event("B", inp=6), None]:
        path = ledger(folder, "private.jsonl", private, row)
        if row is None:
            path.write_text('{"token": "' + canary, encoding="utf-8")
        result = cli(folder, "B", path)
        assert result.returncode != 0 and not result.stdout
        assert canary not in result.stderr and "Traceback" not in result.stderr
    print("Rejected malformed counters and windows. No synthetic content in output or diagnostics.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=TOOLS.parent) as temp:
        {"test": test, "contract": contract, "security": security}[sys.argv[1]](Path(temp))
