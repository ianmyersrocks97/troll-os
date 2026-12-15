"""Isolated synthetic projection tests. Run the parent with python -IB."""
import contextlib
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve()
ROOT = SCRIPT.parents[1]
PACKETS = ROOT / "ledger/overseer/packets"
PRIVATE = PACKETS / "S0-05-PROJECT/a1"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
SITE = PYTHON.parents[1] / "Lib/site-packages"
CANARY = "synthetic-private-key-CANARY"
GROUPS = ("test", "contract", "security")


def verified(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise SystemExit("preflight digest mismatch")
    return data


def preflight():
    runtime = json.loads(verified(PACKETS / "W05/a1/s9-dbos-preflight.json",
                                  "a64a36da34d3a589767192f1e24db8054a77cb1eb0f539ed207dcffc29723cc7"))
    pins = json.loads(verified(PACKETS / "S0-05/a1/s9-inspect-bindings.json",
                               "2c5632e8369cb8e8428f6da8a4072fd01cdecc0405076ca4ec2a74b12d094bc8"))
    verified(PYTHON, runtime["interpreter_sha256"])
    verified(ROOT / "requirements.lock", runtime["lock_sha256"])
    verified(SITE / "inspect_ai-0.3.297.dist-info/RECORD", pins["record_sha256"])
    for name, digest in pins["inspect_sha256"].items():
        verified(SITE / name, digest)
    for name, digest in pins["source_sha256"].items():
        verified(ROOT / name, digest)


def parent(group):
    preflight()
    with tempfile.TemporaryDirectory(dir=PRIVATE) as scratch:
        env = dict.fromkeys(("USERPROFILE", "HOME", "LOCALAPPDATA", "APPDATA", "TEMP", "TMP",
                             "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME"), scratch)
        env.update(SystemRoot=os.environ["SystemRoot"], INSPECT_DISPLAY="none",
                   OTEL_SDK_DISABLED="true", HF_HUB_OFFLINE="1")
        child = subprocess.run([str(PYTHON), "-IB", "-S", str(SCRIPT), group, "--child"],
                               cwd=scratch, env=env, stdin=subprocess.DEVNULL, timeout=90,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if CANARY.encode() in child.stdout:
        raise SystemExit("redaction failure")
    print(child.stdout.decode("utf-8", "replace"), end="")
    return child.returncode


def isolate():
    scratch = Path.cwd()
    if not (scratch.parent == PRIVATE and Path(sys.executable) == PYTHON
            and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise SystemExit("invalid test child")
    preflight()

    def guard(event, args):
        if event.startswith(("socket.connect", "socket.bind", "socket.send", "socket.getaddr",
                             "socket.gethostby", "subprocess.", "os.spawn", "os.exec",
                             "os.startfile", "os.system")):
            raise PermissionError("offline only")
        paths = ()
        if event == "open" and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC):
            paths = args[:1]
        if event in ("os.mkdir", "os.remove", "os.rmdir", "os.chmod"):
            paths = args[:1]
        if event in ("os.rename", "os.link", "os.symlink"):
            paths = args[:2]
        for p in paths:
            if not isinstance(p, int) and not Path(os.fsdecode(p)).resolve().is_relative_to(scratch):
                raise PermissionError("private scratch only")

    sys.addaudithook(guard)
    sys.path.extend([str(SITE), str(SCRIPT.parent)])


ORIGIN = dict(run_id="inspect-run", eval_id="inspect-eval", task_id="inspect-task")


class Trial:
    def __init__(self, suite="hive_sql", route="hive-default", fault=5, prefix=5):
        self.f = f = previous.Fixture(suite, route, fault, prefix)
        self.origin = adapter.Origin(**ORIGIN, task=suite)
        n = len(f.rows)
        samples = [dict(id=s.id, uuid=s.sample_id, epoch=1, input=CANARY, target=CANARY,
                        scores={"binary": dict(value=s.scores["binary"], explanation=CANARY)},
                        output=dict(model=route, time=0.25, completion=CANARY,
                                    usage=dict(input_tokens=7, input_tokens_cache_read=3,
                                               input_tokens_cache_write=2, output_tokens=0, total_tokens=12),
                                    metadata=dict(gateway_backend=s.gateway_backend, other=CANARY)))
                   for s in f.log.samples]
        spec = dict(**ORIGIN, task=suite, created=previous.START, model="openai/" + route,
                    task_args={"split": "dev"}, task_args_passed={"split": "dev"},
                    dataset=dict(samples=n, sample_ids=list(range(n))),
                    model_base_url="http://127.0.0.1:4000/v1",
                    model_generate_config=dict(temperature=0, seed=412, reasoning_effort="low"),
                    config=dict(epochs=1, max_samples=1, retry_on_error=0, fail_on_error=False,
                                log_model_api=False))
        score = dict(name="binary", scorer="binary", scored_samples=n, unscored_samples=0,
                     metrics={"accuracy": dict(name="accuracy", value=11/n)})
        self.log = EvalLog.model_validate(dict(
            eval=spec, samples=samples, status="success", location=CANARY + ".eval", total_samples=n,
            results=dict(total_samples=n, completed_samples=n, scores=[score], metadata={"key": CANARY})))
        self.r = r = f.result
        r["logs"][0].update(location=self.log.location, metrics=self.log.results.model_dump())
        r.update(backend_identity_source="x-litellm-model-name and x-litellm-model-api-base response headers; body model remains unmodified alias",
                 budget_remaining_seconds_at_start=1800.0, gpu_evidence="../" + CANARY,
                 obs={k: {"value": CANARY} for k in ("idle_start", "idle_end", "active_end")},
                 unknowns=[CANARY])
        if fault is not None:
            for name, action in (("fault", "stop"), ("restore", "start")):
                r[name].update(argv=[CANARY + "/lms.exe", "server", action], stdout=CANARY, stderr=CANARY)

    def args(self, streams=None):
        # Rebind negative controls to exercise semantic checks past raw authentication.
        raw = self.f.streams() if streams is None else streams
        host = replace(self.f.host, digests=tuple(sha256(b).hexdigest() for b in raw))
        return host, self.origin, self.log, *raw

    def check(self, streams=None):
        return adapter.check(*self.args(streams))


def trial_cases():
    return (("hive_sql", previous.DEFAULT, None, 13),
            ("hive_sql", previous.DIRECT, None, 0),
            ("hive_sql", previous.DEFAULT, 5, 5),
            ("hive_extract", previous.DEFAULT, None, 14),
            ("hive_extract", previous.DEFAULT, None, 11),
            ("hive_extract", previous.DIRECT, None, 0))


class Positive(unittest.TestCase):
    def test_full_switch_and_body_free_boundary(self):
        t = Trial()
        self.assertEqual(len(t.r), 29)
        raw, log = t.f.streams(), t.log.model_copy(deep=True)
        with patch.object(adapter.audit, "check", wraps=adapter.audit.check) as checker:
            summary = t.check()
            checker.assert_called_once()
            self.assertNotIn(CANARY, repr(checker.call_args))
            self.assertEqual(checker.call_args.args[2:4], raw[:2])
        self.assertEqual(summary, previous.Fixture().verify())
        self.assertNotIn(CANARY, repr(summary))
        self.assertEqual(summary, t.check())
        self.assertEqual((raw, log), (t.f.streams(), t.log))

    def test_mixed_direct_and_extract(self):
        for case in trial_cases():
            with self.subTest(case=case):
                t = Trial(*case)
                expected = previous.Fixture(*case).verify()
                raw, log = t.f.streams(), t.log.model_copy(deep=True)
                with patch.object(adapter.audit, "check", wraps=adapter.audit.check) as checker:
                    first = t.check()
                    checker.assert_called_once()
                    replay = t.check()
                    self.assertEqual(checker.call_count, 2)
                    for call in checker.call_args_list:
                        projected = call.args[1].samples
                        self.assertEqual(len(projected), len(log.samples))
                        for sample, original in zip(projected, t.log.samples):
                            self.assertIsNot(sample.gateway_backend, original.output.metadata["gateway_backend"])
                self.assertEqual(first, expected)
                self.assertEqual(replay, expected)
                self.assertIsNot(first["served_by"], replay["served_by"])
                self.assertEqual((raw, log), (t.f.streams(), t.log))

    def test_missing_is_not_zero(self):
        t = Trial()
        t.log.results.logged_samples = 16
        t.r["logs"][0]["metrics"]["logged_samples"] = 16
        t.log.samples[0].output.usage = t.log.samples[0].output.time = None
        t.f.rows[0].update(input_tokens=None, output_tokens=None, elapsed_seconds=None)
        self.assertEqual(t.check()["missing_sample_metrics"],
                         dict(input_tokens=1, output_tokens=1, elapsed_seconds=1))
        t.f.rows[0].update(output_tokens=0)
        self.assertRaises(ValueError, t.check)


class Contract(unittest.TestCase):
    def assert_task_refused(self, t):
        before = deepcopy(t.args())
        with patch.object(adapter.audit, "check", wraps=adapter.audit.check) as checker, \
                patch.object(adapter.audit, "parse", wraps=adapter.audit.parse) as parse:
            with self.assertRaises(ValueError) as error:
                t.check()
            checker.assert_not_called()
            parse.assert_not_called()
        self.assertEqual(str(error.exception), "unverified public dev evidence")
        self.assertIsNone(error.exception.__context__)
        self.assertEqual(before, t.args())

    def test_conflicting_task_pair(self):
        for case in trial_cases():
            other = "hive_extract" if case[0] == "hive_sql" else "hive_sql"
            for task in (other, "other", "hive_repair"):
                with self.subTest(case=case, task=task):
                    t = Trial(*case)
                    t.origin = replace(t.origin, task=task)
                    t.log.eval.task = task
                    self.assert_task_refused(t)

    def test_task_scope_and_types(self):
        class Lookalike(str):
            pass

        for index, bad in enumerate(("old_hive_sql", "hive_sql_v2", "folder/hive_sql", "HIVE_SQL",
                                     " hive_sql", "hive_sql\n", "hive_s\u051bl", "", None, True, 1,
                                     b"hive_sql", ["hive_sql"], CANARY, Lookalike("hive_sql"))):
            with self.subTest(index=index):
                t = Trial()
                t.origin = replace(t.origin, task=bad)
                t.log.eval.task = bad
                self.assert_task_refused(t)
        for bad in ("hive_extract", Lookalike("hive_sql")):
            for source in ("host", "origin", "log"):
                with self.subTest(source=source, kind=type(bad).__name__):
                    t = Trial()
                    if source == "host":
                        t.f.host = replace(t.f.host, suite=bad)
                    elif source == "origin":
                        t.origin = replace(t.origin, task=bad)
                    else:
                        t.log.eval.task = bad
                        self.assertIs(type(t.log.eval.task), type(bad))
                    self.assert_task_refused(t)
        for field, value in ORIGIN.items():
            t = Trial()
            setattr(t.log.eval, field, Lookalike(value))
            self.assert_task_refused(t)
        t = Trial()
        t.f.host = replace(t.f.host, suite="hive_repair")
        t.origin = replace(t.origin, task="hive_repair")
        t.log.eval.task = "hive_repair"
        self.assert_task_refused(t)

    def test_wrong_origin(self):
        for field in (*ORIGIN, "task"):
            t = Trial()
            t.origin = replace(t.origin, **{field: "wrong"})
            self.assertRaises(ValueError, t.check)
        t = Trial()
        t.log.eval.run_id = t.f.host.run_id
        t.origin = replace(t.origin, run_id=t.f.host.run_id)
        self.assertRaises(ValueError, t.check)

    def test_results_and_completion(self):
        for obj, field, value in (
                ("log", "total_samples", 15), ("log", "status", "error"), ("log", "error", CANARY),
                ("log", "invalidated", True), ("log", "log_updates", [CANARY]),
                ("log", "config_updates", [CANARY]), ("spec", "model", "openai/local-second"),
                ("spec", "model_base_url", "other"), ("model", "seed", 413),
                ("spec", "created", "2026-01-01T01:02:03+00:00"),
                ("spec", "packages", {"inspect_ai": "0.3.296"}),
                ("spec", "task_args", {"split": "other"}), ("spec", "task_args_passed", {}),
                ("config", "retry_on_error", 1), ("config", "epochs", 2), ("config", "limit", 16),
                ("config", "max_samples", 2), ("dataset", "sample_ids", list(reversed(range(16)))),
                ("results", "total_samples", 17), ("results", "completed_samples", 15),
                ("results", "logged_samples", 15), ("results", "early_stopping", {}),
                ("score", "scored_samples", 15), ("score", "unscored_samples", 1),
                ("score", "name", "other"), ("accuracy", "value", 0.5)):
            with self.subTest(obj=obj, field=field):
                t = Trial()
                spec, results = t.log.eval, t.log.results
                score = results.scores[0]
                target = dict(log=t.log, spec=spec, results=results, score=score,
                              model=spec.model_generate_config,
                              config=spec.config, dataset=spec.dataset, accuracy=score.metrics["accuracy"])
                setattr(target[obj], field, value)
                if obj in ("results", "score", "accuracy") and field != "early_stopping":
                    t.r["logs"][0]["metrics"] = results.model_dump()
                self.assertRaises(ValueError, t.check)

    def test_sample_binding(self):
        for obj, field, value in (
                ("sample", "error", CANARY), ("sample", "epoch", 2), ("sample", "limit", {}),
                ("sample", "error_retries", [CANARY]), ("sample", "invalidation", {}),
                ("sample", "model_fallbacks", [CANARY]), ("sample", "scores", {}),
                ("sample", "id", "hook-0"), ("sample", "uuid", "0"),
                ("score", "value", "I"), ("output", "model", previous.DIRECT),
                ("output", "metadata", None), ("output", "metadata", {}),
                ("output", "time", 0.0), ("output", "error", CANARY), ("output", "fallback", {}),
                ("usage", "input_tokens", 8), ("usage", "input_tokens_cache_write", None),
                ("usage", "input_tokens_cache_read", 1), ("usage", "output_tokens", 1)):
            with self.subTest(obj=obj, field=field):
                t = Trial()
                s = t.log.samples[0]
                target = dict(sample=s, output=s.output, usage=s.output.usage, score=s.scores["binary"])
                setattr(target[obj], field, value)
                self.assertRaises(ValueError, t.check)

    def test_reordered_partial_and_rebound(self):
        for mutate in (
                lambda t: t.log.samples.reverse(),
                lambda t: t.log.samples.pop(),
                lambda t: t.f.rows.reverse(),
                lambda t: t.f.rows[0].update(id="hook-0", sample_id=0),
                lambda t: t.f.rows[0].update(input_tokens=7),
                lambda t: t.f.rows[0].update(output_tokens=None),
                lambda t: t.f.events[0].update(received_at=previous.T + 0.5),
                lambda t: t.log.samples[0].output.metadata.update(gateway_backend=t.f.events[1]),
                lambda t: t.log.samples[0].output.metadata["gateway_backend"].update(deployment_id="other"),
                lambda t: t.r["logs"][0].update(status="error"),
                lambda t: t.r["logs"][0].update(location="other"),
                lambda t: t.r["logs"][0]["metrics"].update(logged_samples=15),
                lambda t: t.r["logs"].append(t.r["logs"][0]),
                lambda t: t.r.update(failure=CANARY), lambda t: t.r.update(hook_errors=[CANARY]),
                lambda t: t.r["fault"].update(exit=1), lambda t: t.r["restore"].update(exit=1),
                lambda t: t.r["fault"].update(error_type=CANARY),
                lambda t: t.r["restore"].update(argv=t.r["fault"]["argv"])):
            with self.subTest(line=mutate.__code__.co_firstlineno):
                t = Trial()
                mutate(t)
                self.assertRaises(ValueError, t.check)
        t = Trial()
        t.f.events[0]["deployment_id"] = "other"
        t.log.samples[0].output.metadata["gateway_backend"]["deployment_id"] = "other"
        self.assertRaises(ValueError, t.check)


class Security(unittest.TestCase):
    def test_original_bytes_first(self):
        t = Trial()
        host, origin, log, *raw = t.args()
        with patch.object(adapter.audit, "parse") as parse:
            for i in range(3):
                changed = raw.copy()
                changed[i] += b" "
                self.assertRaises(ValueError, adapter.check, host, origin, log, *changed)
            parse.assert_not_called()

    def test_shape_and_omitted_fields(self):
        t = Trial()
        h, s, r = t.f.streams()
        for key in t.r:
            self.assertRaises(ValueError, t.check, (h, s, previous.encode(
                {k: v for k, v in t.r.items() if k != key})))
        for bad in (b"\xff", b"[]", b"[" * 2000, r + b" " * 65536,
                    r.replace(b'"obs": {', b'"obs": {"idle_start": {},'),
                    r.replace(b'"value": "', b'"unsafe": 1e9999, "value": "'),
                    r.replace(b'"value": "', b'"unsafe": NaN, "value": "'),
                    previous.encode(dict(t.r, unknowns=["\ud800"])),
                    previous.encode(dict(t.r, obs={"idle_start": CANARY})),
                    previous.encode(dict(t.r, budget_remaining_seconds_at_start=False)),
                    r.replace(b'"stderr": "', b'"stderr": "' + b"x" * 8193),
                    previous.encode(dict(t.r, gpu_evidence=[CANARY]))):
            self.assertRaises(ValueError, t.check, (h, s, bad))
        for pair in ((h * 5, s), (h, s + s), (h, b""), (h, s.replace(b'"id":', b'"id": 0, "id":'))):
            self.assertRaises(ValueError, t.check, (*pair, r))

    def test_no_leaks_or_paths(self):
        capture = io.StringIO()
        t = Trial()
        with contextlib.redirect_stdout(capture), contextlib.redirect_stderr(capture), \
                patch("builtins.open") as opened, patch.object(Path, "open") as path_open:
            t.check()
            for target in (t.r, t.r["restore"], t.r["logs"][0], t.f.rows[0], t.f.events[0]):
                target[CANARY] = CANARY
                with patch.object(adapter.audit, "check") as checker, self.assertRaises(ValueError) as error:
                    t.check()
                checker.assert_not_called()
                self.assertNotIn(CANARY, repr(error.exception))
                self.assertIsNone(error.exception.__context__)
                del target[CANARY]
            opened.assert_not_called()
            path_open.assert_not_called()
        self.assertEqual(capture.getvalue(), "")


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) == 1 and args[0] in GROUPS:
        raise SystemExit(parent(args[0]))
    if len(args) != 2 or args[0] not in GROUPS or args[1] != "--child":
        raise SystemExit("choose test, contract or security")
    isolate()
    from inspect_ai.log import EvalLog
    import project_s0_05_routes as adapter
    import test_s0_05_routes as previous

    pairs = {"test": (Positive, previous.Tests), "contract": (Contract, previous.Contract),
             "security": (Security, previous.Security)}
    suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(c) for c in pairs[args[0]])
    outcome = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(suite)
    raise SystemExit(not outcome.wasSuccessful())
