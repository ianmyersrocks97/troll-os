"""Synthetic host-only checks. Run from the checkout with python -IB."""
import contextlib
import io
import json
from pathlib import Path
import secrets
import sys
import types
import unittest
from unittest.mock import Mock, patch

path = Path(__file__).resolve().with_name("extract_verifier.py")
host = types.ModuleType("extract_verifier")
host.__file__ = str(path)
exec(compile(path.read_bytes(), str(path), "exec"), vars(host))

KEY = secrets.token_bytes(32)
JOB = dict(work_id="test-job", route="HIVE-429", version="1",
           document="Fact code: ７\nExample code: 8")
SPAN = dict(value="7", quote="７", start=11, end=12)
FACT = dict(status="value", spans=[SPAN])
TARGET = dict(name=None, city=None, code=FACT)
RIGHT = json.dumps(TARGET)
WRONG = json.dumps(dict(TARGET, code=dict(FACT, spans=[
    dict(value="8", quote="8", start=27, end=28)])))
CLOSED = dict(passed=False, binding=None)


def verify(text=RIGHT, target=TARGET, job=JOB, key=KEY):
    return host.verify(job, {"completion": text}, target, binding_key=key)


def demo():
    return {"right": verify(), "wrong": verify(WRONG)}


class Scoring(unittest.TestCase):
    def test_real_calls(self):
        self.assertEqual(JOB["document"][27:28], "8")
        normalize, check = host._load()
        self.assertEqual(check(JOB["document"], TARGET, WRONG), (False, "fact/span mismatch"))
        spy = Mock(wraps=check)
        with patch.object(host, "_load", return_value=(normalize, spy)):
            results = demo()
        self.assertEqual([call.args for call in spy.call_args_list],
                         [(JOB["document"], TARGET, text) for text in (RIGHT, WRONG)])
        self.assertTrue(results["right"]["passed"])
        self.assertFalse(results["wrong"]["passed"])
        self.assertTrue(results["wrong"]["binding"])
        self.assertEqual(results, demo())

    def test_conflicting_values_and_missing_fields(self):
        job = dict(JOB, document="Fact code: a\nFact code: b")
        spans = [dict(value="a", quote="a", start=11, end=12),
                 dict(value="B", quote="b", start=24, end=25)]
        target = dict(TARGET, code=dict(status="conflict", spans=spans))
        answer = dict(target, code=dict(status="conflict", spans=spans[::-1]))
        self.assertTrue(verify(json.dumps(answer), target, job)["passed"])
        answer["code"]["spans"].pop()
        self.assertFalse(verify(json.dumps(answer), target, job)["passed"])
        missing = dict.fromkeys(TARGET)
        self.assertTrue(verify(json.dumps(missing), missing, dict(JOB, document="No facts"))["passed"])

    def test_invalid_answers(self):
        for text in ("{", "{}", "null", "[" * 5000, '{"name":null,' + RIGHT[1:],
                     json.dumps(dict(TARGET, verifier="other", passed=True)),
                     RIGHT.replace("11", "true"), RIGHT.replace("12", "12.0"),
                     RIGHT.replace("7\"", "8\""), RIGHT.replace("null", "1", 1),
                     RIGHT.replace('"code"', '"path"'), RIGHT.replace("\\uff17", "7")):
            self.assertFalse(verify(text)["passed"])


class Contract(unittest.TestCase):
    def test_limits(self):
        full = RIGHT.ljust(50_000)
        job = dict(JOB, document=JOB["document"].ljust(50_000), work_id="w" * 128)
        self.assertTrue(verify(full, job=job)["passed"])
        self.assertEqual(verify(full + " "), CLOSED)
        self.assertEqual(verify(job=dict(job, document=job["document"] + "x")), CLOSED)
        self.assertEqual(verify(job=dict(job, work_id="w" * 129)), CLOSED)

    def test_host_schema(self):
        for changes in (dict(route="HIVE-428"), dict(version=1), dict(version="2"),
                        dict(work_id=" "), dict(document=b""), dict(policy="mine")):
            self.assertEqual(verify(job=dict(JOB, **changes)), CLOSED)
        for fact in ({}, dict(FACT, spans=[]), dict(FACT, status="other"),
                     dict(FACT, spans=[SPAN, SPAN], status="conflict")):
            self.assertEqual(verify(target=dict(TARGET, code=fact)), CLOSED)
        for changes in (dict(value=""), dict(value=None), dict(value="8"), dict(quote="7"), dict(start=True),
                        dict(start=11.0), dict(end=False), dict(end=200), dict(start=12)):
            fact = dict(FACT, spans=[dict(SPAN, **changes)])
            self.assertEqual(verify(target=dict(TARGET, code=fact)), CLOSED)
        self.assertEqual(verify("{}", {}), CLOSED)
        self.assertEqual(verify(key=b""), CLOSED)

    def test_bool_is_not_an_offset(self):
        job = dict(JOB, document="7")
        span = dict(SPAN, quote="7", start=0, end=1)
        target = dict(TARGET, code=dict(FACT, spans=[span]))
        text = json.dumps(target)
        self.assertTrue(verify(text, target, job)["passed"])
        for change in (dict(start=False), dict(end=True)):
            bad = dict(target, code=dict(FACT, spans=[dict(span, **change)]))
            self.assertEqual(verify(text, bad, job), CLOSED)

    def test_binding(self):
        equivalent = dict(TARGET, code=dict(FACT, spans=[dict(SPAN, value="７")]))
        variants = [verify(), verify(job=dict(JOB, work_id="other")),
                    verify(job=dict(JOB, document=JOB["document"] + " ")),
                    verify(RIGHT + " "), verify(target=equivalent), verify(key=secrets.token_bytes(32))]
        with patch.object(host, "_POLICY", "future"):
            variants.append(verify())
        self.assertTrue(all(v["passed"] for v in variants))
        self.assertEqual(len({v["binding"] for v in variants}), len(variants))
        self.assertEqual(verify(), variants[0])


class Security(unittest.TestCase):
    def test_producer_contract(self):
        trap = Mock()

        class Foreign(str):
            def __str__(self):
                trap()
                return RIGHT

        with patch.object(host, "_load", trap):
            for key in ("route", "version", "expected", "document", "policy", "check",
                        "path", "env", "binding_key", "verifier", "passed"):
                out = {"completion": RIGHT, key: trap}
                self.assertEqual(host.verify(JOB, out, TARGET, binding_key=KEY), CLOSED)
            for out in ({}, None, trap, {Foreign("completion"): RIGHT},
                        {"completion": Foreign(RIGHT)}, {"completion": trap}):
                self.assertEqual(host.verify(JOB, out, TARGET, binding_key=KEY), CLOSED)
        trap.assert_not_called()

    def test_fixed_source(self):
        shadow = Mock()
        with patch.dict(sys.modules, {"extractcheck": shadow}):
            self.assertFalse(verify(WRONG)["passed"])
            self.assertTrue(verify()["passed"])
        self.assertFalse(shadow.mock_calls)
        source = host._SCORER.read_bytes()
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            with patch.object(host, "_PIN", "0" * 64):
                self.assertEqual(verify(), CLOSED)
            with patch.object(Path, "open", return_value=io.BytesIO(source + b'\nprint("LEAK")')):
                self.assertEqual(verify(), CLOSED)
            with patch.object(Path, "open", side_effect=FileNotFoundError("LEAK")):
                self.assertEqual(verify(), CLOSED)
            with patch.dict(sys.modules, {"unicodedata": None}):
                self.assertEqual(verify(), CLOSED)
            normalize, _ = host._load()
            for scorer in (Mock(side_effect=RuntimeError("LEAK")), Mock(return_value=("yes", "LEAK")),
                           Mock(return_value=(True, None))):
                with patch.object(host, "_load", return_value=(normalize, scorer)):
                    self.assertEqual(verify(), CLOSED)
                scorer.assert_called_once()
        self.assertEqual(output.getvalue(), "")

    def test_redaction(self):
        for verdict in (*demo().values(), verify("LEAK")):
            self.assertEqual(set(verdict), {"passed", "binding"})
            self.assertIs(type(verdict["passed"]), bool)
            self.assertRegex(verdict["binding"], r"\A[0-9a-f]{64}\Z")


if __name__ == "__main__":
    mode, = sys.argv[1:]
    if mode == "demo":
        results = demo()
        if not results["right"]["passed"] or results["wrong"]["passed"] or not results["wrong"]["binding"]:
            raise SystemExit(1)
        print(json.dumps(results))
    else:
        case = {"test": Scoring, "contract": Contract, "security": Security}[mode]
        runner = unittest.TextTestRunner(stream=sys.stdout, verbosity=2)
        unittest.main(argv=[sys.argv[0], case.__name__], testRunner=runner)
