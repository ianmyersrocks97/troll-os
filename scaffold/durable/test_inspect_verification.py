"""Run one local family under system Python -IB. Only test names leave the host."""
import io
import json
from pathlib import Path
import secrets
import subprocess
import sys
import types
import unittest
from unittest.mock import Mock, patch

path = Path(__file__).with_name("inspect_verification.py")
assert path.resolve(strict=True) == path == Path.cwd() / "scaffold/durable/inspect_verification.py"
host = types.ModuleType("inspect_verification")
host.__file__ = str(path)
exec(compile(path.read_bytes(), str(path), "exec"), vars(host))

KEY = secrets.token_bytes(32)
SQL = dict(work_id="dev", route="HIVE-156", version="1", question="How many customers are there?")
DOC = dict(work_id="dev", route="HIVE-429", version="1", document="Fact city: Oslo\nClaim city: Lima\n")
ALT = dict(DOC, document="Claim city: Oslo\nFact city: Lima\n")
QUERY = "SELECT COUNT(*) FROM customers"
OTHER = "SELECT COUNT(1) FROM customers"
WRONG = "SELECT COUNT(*) - 1 FROM customers"
SQL_POLICY = "inspect-readonly-count-v1"
SPAN_POLICY = "inspect-city-spans-v1"


def proposal(job=DOC, label="Fact", **changes):
    document = job["document"]
    start = document.index(label + " city: ") + len(label + " city: ")
    end = document.index("\n", start)
    text = document[start:end]
    span = dict(start=start, end=end, quote=text, value=text)
    span.update(changes)
    return json.dumps(dict(name=None, city=dict(status="value", spans=[span]), code=None))


def verify(job=SQL, text=QUERY, policy=SQL_POLICY, key=KEY):
    return host.verify(job, {"completion": text}, policy=policy, binding_key=key)


def replay(original, job=SQL, text=QUERY, policy=SQL_POLICY, key=KEY):
    return host.replay(original, job, {"completion": text}, policy=policy, binding_key=key)


class Scoring(unittest.TestCase):
    def exercise(self, job, policy, scorer, right, wrong, alternate):
        for text, positive in ((right, True), (wrong, False), (alternate, True)):
            verdict = verify(job, text, policy)
            self.assertIsNotNone(verdict)
            self.assertEqual(verdict["scorer"], scorer)
            self.assertEqual(verdict["route"], job["route"])
            self.assertEqual(verdict["inspect"], "0.3.297")
            self.assertIs(verdict["schema"], True)
            self.assertIs(verdict["exact"], positive)
            self.assertIs(verdict["passed"], positive)
            self.assertEqual(verdict["accuracy"], float(positive))
            self.assertEqual(len(verdict["binding"]), 64)
            if not positive:
                self.assertFalse(replay(verdict, job, text, policy))

    def test_sql(self):
        self.exercise(SQL, SQL_POLICY, "readonly_result_match", QUERY, WRONG, OTHER)

    def test_extraction(self):
        self.exercise(DOC, SPAN_POLICY, "facts_and_spans", proposal(), proposal(label="Claim"),
                      proposal(value="OSLO"))


class Contract(unittest.TestCase):
    def test_malformed_never_scored(self):
        with patch.object(host, "_score") as score:
            for value in ("", None, QUERY.ljust(2049), "SELECT * FROM customers", QUERY + ";",
                          QUERY + " --", QUERY + "\n" + OTHER, QUERY + "\u0000", "file:x", "```sql\n" + QUERY):
                self.assertIsNone(verify(text=value))
            good = proposal()
            for value in ("{", "{}", " " * 2049, "[" * 1024, '{"city":null,' + good[1:],
                          proposal(start=False), proposal(end=15.0), proposal(value="unsupported"),
                          proposal(quote="false"), proposal(path="file:x"), good.replace("null", "NaN")):
                self.assertIsNone(verify(DOC, value, SPAN_POLICY))
            score.assert_not_called()

    def test_host_controls(self):
        with patch.object(host, "_score") as score:
            for policy in ("test", "rubric", "unknown", None, SPAN_POLICY):
                self.assertIsNone(verify(policy=policy))
            for edit in (dict(version=1), dict(work_id=""), dict(question="unapproved"),
                         dict(work_id="x"*129), dict(route="HIVE-429"), dict(route="HIVE-000"),
                         dict(db="file:x"), dict(expected=[])):
                self.assertIsNone(verify(dict(SQL, **edit)))
            self.assertIsNone(verify(dict(DOC, document="other"), proposal(), SPAN_POLICY))
            self.assertIsNone(verify(DOC, proposal(), SQL_POLICY))
            self.assertIsNone(verify(key=bytearray(KEY)))
            self.assertIsNone(verify(key=KEY[:-1]))
            score.assert_not_called()

    def test_replay_requires_real_rescore_and_original_inputs(self):
        with patch.object(host, "_score", wraps=host._score) as score:
            original = verify(text="```sql\n" + QUERY + "\n```")
            self.assertIsNotNone(original)
            self.assertTrue(replay(original, text="```sql\n" + QUERY + "\n```"))
            self.assertFalse(replay(original, text=OTHER))
            self.assertFalse(replay(original, text="```sql\n" + QUERY + "\n```", key=secrets.token_bytes(32)))
            self.assertEqual(score.call_count, 4)
        with patch.object(host, "_score", side_effect=TimeoutError) as stopped:
            self.assertFalse(replay(original, text="```sql\n" + QUERY + "\n```"))
            stopped.assert_called_once()

    def test_input_route_and_evidence_substitution(self):
        first = verify(DOC, proposal(), SPAN_POLICY)
        self.assertIsNotNone(first)
        self.assertTrue(replay(first, DOC, proposal(), SPAN_POLICY))
        self.assertFalse(replay(first, ALT, proposal(ALT), SPAN_POLICY))
        self.assertFalse(replay(first, dict(DOC, work_id="other"), proposal(), SPAN_POLICY))
        self.assertFalse(replay(first))
        # Filter malformed evidence before grading.
        with patch.object(host, "_score") as score:
            for field in first:
                incomplete = first.copy()
                incomplete.pop(field)
                self.assertFalse(replay(incomplete, DOC, proposal(), SPAN_POLICY))
            for edit in (dict(schema=False), dict(exact=1), dict(accuracy=True), dict(passed=1),
                         dict(accuracy=float("nan")), dict(binding=None), dict(other=1)):
                self.assertFalse(replay(dict(first, **edit), DOC, proposal(), SPAN_POLICY))
            score.assert_not_called()
        # Exercise every remaining field substitution against an authentic fresh result.
        with patch.object(host, "verify", return_value=first):
            for field in ("route", "inspect", "policy", "scorer", "binding"):
                self.assertFalse(replay(dict(first, **{field: "0"*64}), DOC, proposal(), SPAN_POLICY))


class Security(unittest.TestCase):
    def test_producer_projection_and_foreign_objects(self):
        trap = Mock()

        class Foreign(str):
            def __str__(self):
                trap()
                return QUERY

        with patch.object(host, "_score", trap):
            for field in ("target", "policy", "binding", "db", "inputs", "passed", "route", "metadata",
                          "work_id", "accuracy", "case_path", "expected", "schema", "scorer", "env"):
                out = {"completion": QUERY, field: trap}
                self.assertIsNone(host.verify(SQL, out, policy=SQL_POLICY, binding_key=KEY))
            for out in (None, trap, {}, {Foreign("completion"): QUERY}, {"completion": Foreign(QUERY)},
                        {"completion": trap}):
                self.assertIsNone(host.verify(SQL, out, policy=SQL_POLICY, binding_key=KEY))
        trap.assert_not_called()

    def test_mismatch_nonfinite_and_pin_drift(self):
        with patch.object(host, "_preflight", return_value="a"*64):
            for metric in (float("nan"), float("inf"), True, 1, "C", None, -1.0, 0.999, 0.0):
                with patch.object(host, "_score", return_value=metric):
                    self.assertIsNone(verify())
            with patch.object(host, "_score", return_value=1.0):
                self.assertIsNone(verify(text=WRONG))
                self.assertIsNone(verify(DOC, proposal(label="Claim"), SPAN_POLICY))
        with patch.object(host, "_preflight", side_effect=["a"*64, "b"*64]):
            with patch.object(host, "_score", return_value=1.0):
                self.assertIsNone(verify())
        with patch.object(host, "_score") as score:
            with patch.object(host, "_PREFLIGHT", "0"*64):
                self.assertIsNone(verify())
            with patch.object(host, "_PAIR", "0"*64):
                self.assertIsNone(verify())
            with patch.dict(host._PINS, {"evals/hive_sql/task.py": "0"*64}):
                self.assertIsNone(verify())
            score.assert_not_called()

    def test_bad_child_transport(self):
        original = subprocess.CompletedProcess
        with patch.object(host, "_preflight", return_value="a"*64):
            for status, stdout, stderr in ((1, b"", b""), (0, b"[]", b"!"), (0, b"x"*129, b""),
                                           (0, b'["stale","readonly_result_match","C"]', b""),
                                           (0, b"null", b"")):
                with patch.object(subprocess, "run", return_value=original([], status, stdout, stderr)):
                    self.assertIsNone(verify())
            with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("fixed", 1)) as run:
                self.assertIsNone(verify())
                self.assertFalse(Path(run.call_args.kwargs["cwd"]).exists())

    def test_private_child_and_no_module_leak(self):
        shadow = Mock()
        saved = sys.path[:]
        prior = {name for name in sys.modules if name.startswith("inspect_ai")}
        with patch.dict(sys.modules, dict(common=shadow, extractcheck=shadow, sqlcheck=shadow)):
            with patch.object(subprocess, "run", wraps=subprocess.run) as run:
                result = verify(ALT, proposal(ALT), SPAN_POLICY)
                self.assertTrue(result and result["passed"])
                run.assert_called_once()
                command, = run.call_args.args
                options = run.call_args.kwargs
                folder = Path(options["cwd"])
                self.assertEqual(command, [str(host._PYTHON), "-IB", "-S", str(host._THIS)])
                self.assertEqual(folder.parent, host._PACKET)
                self.assertFalse(folder.exists())
                self.assertNotIn(KEY, options["input"])
                self.assertNotIn(b"case_path", options["input"])
                self.assertNotIn(b"expected", options["input"])
                env = options["env"]
                self.assertEqual(env["HOME"], str(folder))
                self.assertFalse(any(k.startswith(("HIVE_", "OPENAI_", "PYTHON", "INSPECT_")) for k in env))
                self.assertEqual(options["timeout"], 50)
                self.assertTrue(options["close_fds"])
            self.assertEqual(prior, {name for name in sys.modules if name.startswith("inspect_ai")})
        self.assertEqual(saved, sys.path)
        self.assertFalse(shadow.mock_calls)
        with patch.dict(sys.modules, {"common": shadow}):
            with self.assertRaises(ValueError):
                host._module("common", "evals/common.py", register=True)

if __name__ == "__main__":
    mode, = sys.argv[1:]
    cases = {"test": Scoring, "contract": Contract, "security": Security}
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(cases[mode])
    output = io.StringIO()
    runner = unittest.TextTestRunner(stream=output, verbosity=2)
    result = runner.run(suite)
    for case, _ in result.errors + result.failures:
        print("FAIL", case.id())
    success = result.wasSuccessful() and result.testsRun and not result.skipped
    print(mode, result.testsRun, "PASS" if success else "FAIL")
    raise SystemExit(0 if success else 1)
