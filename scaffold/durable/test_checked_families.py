"""Windows system Python 3.11 -IB. Output only labels, measurements and digests."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import types
import unittest
from unittest.mock import patch

path = Path(__file__).with_name("checked_families.py")
assert path == path.resolve(strict=True) == Path.cwd() / "scaffold/durable/checked_families.py"
host = types.ModuleType("checked_families")
host.__file__ = str(path)
exec(compile(path.read_bytes(), str(path), "exec"), vars(host))
KEY = os.urandom(32)
SQL = "SELECT COUNT(*) FROM customers"
WRONG = "SELECT COUNT(*) - 1 FROM customers"
CASE = {
    "module": "scaffold/durable/receipt_effect.py", "frame": "test_receipt_effect.py",
    "line": 38, "cause_line": 70,
    "cause": "valid receipt with another work ID was treated as partial and renamed",
    "fix": "validate independently of the incoming ID and reject every differing valid receipt",
    "prior": "4c00967e87a87ce4ae0ec2e1d6af29be9cfdf494",
    "revision": "3b7f94fac0e037a74a08b2287929e246251d2780",
    "writer": "bd6eb0425f2de148b1d4a194193fe6e898cfd603238df3469bcc4241d23676c8",
    "oracle": "441f9f7a1fdbb98cfb504c3cbd295d78f1131e917170a443597a38c8b2280a6f",
}


def span(text, start):
    return dict(value=text, quote=text, start=start, end=start + len(text))


def facts(*spans):
    status = "conflict" if len(spans) == 2 else "value"
    return json.dumps(dict(name=None, code=None, city=dict(status=status, spans=spans) if spans else None))


FIRST = facts(span("Oslo", 11))
SECOND = facts(span("Lima", 28))
BOTH = facts(span("Bern", 30), span("York", 6))


def issue(case, work="development"):
    return host.prepare(work, case, binding_key=KEY)


def proposal(request, answer):
    data = answer if isinstance(answer, dict) else {"completion": answer}
    return dict(data, request=request.nonce)


def grade(r, answer):
    return host.verify(r, proposal(r, answer), binding_key=KEY)


def retry(proof, r, answer, key=KEY):
    return host.replay(proof, r, proposal(r, answer), binding_key=key)


class Guarded(unittest.TestCase):
    def setUp(self):
        host._guard()
        self.starts = []
        real = subprocess.Popen

        def observe(command, **kwargs):
            proc = real(command, **kwargs)
            self.starts.append((proc, Path(kwargs["cwd"])))
            return proc

        self.enterContext(patch.object(subprocess, "Popen", observe))

    def tearDown(self):
        for proc, folder in self.starts:
            self.assertIsNotNone(proc.poll())
            if proc.args[0] != host._test._GIT:
                self.assertIn(folder.parent, (host._inspect._PACKET, host._test._PACKET))
                self.assertFalse(folder.exists())
        host._guard()

    def checked(self, request, answer, expected):
        result = grade(request, answer)
        self.assertIsNotNone(result)
        self.assertIs(result["passed"], expected)
        self.assertEqual((result["route"], result["policy"]), request.case[:2])
        self.assertEqual(len(result["binding"]), 64)
        with patch.object(host, "_measure", side_effect=AssertionError), patch.object(
                host, "verify", side_effect=AssertionError):
            before = len(self.starts)
            self.assertIs(retry(result, request, answer), expected)
            self.assertEqual(len(self.starts), before)
        return result, json.loads(result["proof"])


class Trials(Guarded):
    def test_readonly_and_inspect(self):
        for text, value in ((SQL, 40), ("```sql\nselect count(1) from customers\n```", 40),
                            (WRONG, 39)):
            result, child = self.checked(issue(host.SQL), text, value == 40)
            self.assertEqual(result["count"], value)
            self.assertEqual(child["scorer"], "readonly_result_match")
            self.assertEqual(child["accuracy"], float(value == 40))
            print("HIVE-156 readonly rows=1 columns=1 inspect=", child["accuracy"])
        self.assertEqual(len(self.starts), 3)

    def test_cities(self):
        for case, text, passed in ((host.CITY, FIRST, True), (host.REORDERED, SECOND, True),
                                   (host.CITY, facts(span("Lima", 28)), False),
                                   (host.REORDERED, facts(), False)):
            _, child = self.checked(issue(case), text, passed)
            self.assertEqual(child["scorer"], "facts_and_spans")
            self.assertEqual(child["accuracy"], float(passed))
            print("HIVE-429 ordered-source", int(case == host.REORDERED), "inspect=", child["accuracy"])
        self.assertEqual(len(self.starts), 4)

    def test_conflict(self):
        for text, passed in ((BOTH, True), (facts(span("Bern", 30)), False),
                             (facts(span("York", 19), span("Bern", 30)), False),
                             (facts(span("York", 6), span("Bern", 43)), False)):
            _, child = self.checked(issue(host.CONFLICT), text, passed)
            self.assertEqual(set(child), {"passed", "binding"})
            self.assertIs(child["passed"], passed)
            print("HIVE-429 direct conflict passed=", child["passed"])
        self.assertFalse(self.starts)

    def test_trace(self):
        other = dict(CASE, cause_line=63, cause="stale-file cleanup could unlink a concurrent writer's stage",
                     fix="use a unique temporary stage and remove only the writer's own stage")
        for answer, passed in ((CASE, True), (other, False), (dict(CASE, cause_line=71), False)):
            _, child = self.checked(issue(host.TRACE), answer, passed)
            self.assertEqual((child["route"], child["policy"]), ("HIVE-167", "w05-receipt-conflict-v1"))
            self.assertIs(child["passed"], True)
            for phase, code in (("original", 1), ("repaired", 0)):
                report = child[phase]
                self.assertEqual(report["exit"], code)
                self.assertEqual(report["oracle"], CASE["oracle"])
                self.assertEqual(report["case"], "test_receipt_effect.Publication.test_replay_and_conflict")
                self.assertEqual(report["operations"], {"os.link": 1 + code, "os.rename": code})
                print("HIVE-167", phase, "exit=", code, "assertions=", len(report["checks"]),
                      "operations=", report["operations"], "report_sha256=", report["report_sha256"])
            print("HIVE-173 recommendation passed=", passed)
        self.assertEqual(sum(p.args[0] == host._test._PYTHON for p, _ in self.starts), 6)


class Contract(Guarded):
    def test_refuse_before_query_or_child(self):
        r = issue(host.SQL)
        with patch.object(host, "_measure") as check:
            for answer in (None, "", SQL + ";", SQL + " --", "select * from customers", SQL + "\n" + SQL,
                           SQL + "; DELETE FROM customers", "PRAGMA query_only", "ATTACH DATABASE",
                           "file:db", "SELECT 40", SQL.ljust(2049), SQL + "\0", SQL + "\ud800"):
                self.assertIsNone(grade(r, answer))
            for case in (host.CITY, host.CONFLICT):
                doc = issue(case)
                for answer in ("{}", "", FIRST[:-1], '{"city":null,' + FIRST[1:], facts(span("York", True)),
                               facts(span("York", 7)), facts(dict(span("York", 6), value="other")),
                               facts(span("York", 6), span("York", 19))):
                    self.assertIsNone(grade(doc, answer))
            for edit in (dict(line=39), dict(line=True), dict(oracle="x"*64), dict(prior="HEAD"),
                         dict(module="elsewhere.py"), dict(revision="HEAD"), dict(writer="f"*64),
                         dict(patch="diff"), dict(command="run"), dict(cause="arbitrary code")):
                self.assertIsNone(grade(issue(host.TRACE), dict(CASE, **edit)))
            check.assert_not_called()
        self.assertFalse(self.starts)

    def test_pinned_host(self):
        r = issue(host.SQL)
        for bad in ("", "x"*81, "x\n", True):
            self.assertIsNone(issue(host.SQL, bad))
        for case in (list(host.SQL), ("HIVE-156", "unknown", host.SQL[2]), ("HIVE-173", *host.SQL[1:]),
                     (*host.SQL[:2], "new question"), (*host.CITY[:2], "new document")):
            self.assertIsNone(issue(case))
        for edit in (dict(work_id="other"), dict(case=host.CITY), dict(nonce="0"*32),
                     dict(grant="0"*64), dict(issued_ns=r.issued_ns+1)):
            self.assertIsNone(grade(r._replace(**edit), SQL))
        for key in (bytearray(KEY), KEY[:-1], os.urandom(32)):
            self.assertIsNone(host.verify(r, proposal(r, SQL), binding_key=key))
        self.assertIsNone(host.verify(r, proposal(issue(host.SQL), SQL), binding_key=KEY))
        self.assertFalse(self.starts)

    def test_exact_replay(self):
        r = issue(host.SQL)
        result, _ = self.checked(r, SQL, True)
        before = len(self.starts)
        self.assertFalse(retry(result, r, SQL.lower()))
        self.assertFalse(retry(result, r, "SELECT COUNT(1) FROM customers"))
        self.assertFalse(retry(result, r, SQL, os.urandom(32)))
        for swapped in (issue(host.SQL), issue(host.SQL, "other"), issue(host.CITY)):
            self.assertFalse(retry(result, swapped, SQL))
        for edit in (dict(binding="f"*64), dict(policy="unknown"), dict(route="HIVE-173"), dict(count=True),
                     dict(count=39), dict(proof="{}"), dict(passed=1), dict(score=1)):
            self.assertFalse(retry(dict(result, **edit), r, SQL))
        self.assertEqual(len(self.starts), before)

    def test_substitution(self):
        r, second = issue(host.CITY), issue(host.REORDERED)
        good, _ = self.checked(r, FIRST, True)
        swapped, _ = self.checked(second, SECOND, True)
        self.assertFalse(retry(good, second, SECOND))
        self.assertFalse(retry(dict(good, proof=swapped["proof"]), r, FIRST))
        trace = issue(host.TRACE)
        actual, _ = self.checked(trace, CASE, True)
        wrong = dict(CASE, fix=host._FIXES[1])
        mismatch, _ = self.checked(trace, wrong, False)
        self.assertFalse(retry(dict(mismatch, passed=True), trace, wrong))
        self.assertFalse(retry(actual, trace, wrong))
        self.assertFalse(retry(dict(actual, proof=good["proof"]), trace, CASE))
        self.assertFalse(retry(good, issue(host.CONFLICT), BOTH))


class Security(Guarded):
    def test_producer_boundary(self):
        class Foreign(str):
            pass

        for case, answer in ((host.SQL, SQL), (host.CITY, FIRST), (host.CONFLICT, BOTH), (host.TRACE, CASE)):
            r = issue(case)
            data = proposal(r, answer)
            for field in ("binding", "job", "score", "expected", "target", "path", "policy", "env", "sql",
                          "proof", "model", "passed", "repo", "reference", "approval", "executable"):
                self.assertIsNone(host.verify(r, dict(data, **{field: True}), binding_key=KEY))
            for wrong in (None, {}, dict(data, request=Foreign(r.nonce)), {Foreign(k): v for k, v in data.items()}):
                self.assertIsNone(host.verify(r, wrong, binding_key=KEY))
        self.assertFalse(self.starts)

    def test_stale_or_forged_child(self):
        for case, answer, owner in ((host.CONFLICT, BOTH, host._extract), (host.TRACE, CASE, host._test),
                                    (host.SQL, SQL, host._inspect)):
            r = issue(case)
            _, old = self.checked(r, answer, True)
            before = len(self.starts)
            for value in (old, dict(old, binding=None), dict(old, passed=1), None):
                with patch.object(owner, "verify", return_value=value) as verify:
                    self.assertIsNone(grade(r, answer))
                    verify.assert_called_once()
            self.assertEqual(len(self.starts), before)

    def test_expired_and_late(self):
        r = issue(host.CONFLICT)
        good, _ = self.checked(r, BOTH, True)
        end = r.issued_ns + 180_000_000_000
        with patch.object(host.time, "monotonic_ns", return_value=end):
            self.assertIsNone(grade(r, BOTH))
            self.assertFalse(retry(good, r, BOTH))
        with patch.object(host.time, "monotonic_ns", side_effect=[r.issued_ns, end]), patch.object(
                host._extract, "verify", wraps=host._extract.verify) as verifier:
            self.assertIsNone(grade(r, BOTH))
            verifier.assert_called_once()
        r = issue(host.SQL)
        end = r.issued_ns + 180_000_000_000
        with patch.object(host.time, "monotonic_ns", side_effect=[r.issued_ns, end]), patch.object(
                host, "_measure") as query:
            self.assertIsNone(grade(r, SQL))
            query.assert_not_called()
        self.assertFalse(self.starts)

    def test_source_and_stop(self):
        real = Path.exists
        for case, answer in ((host.SQL, SQL), (host.CITY, FIRST), (host.TRACE, CASE), (host.CONFLICT, BOTH)):
            r = issue(case)
            with patch.object(Path, "exists", lambda p: p == host._LEDGER / "STOP" or real(p)):
                self.assertIsNone(grade(r, answer))
        with patch.object(host, "_measure") as query:
            r = issue(host.SQL)
            with patch.object(os.path, "lexists", return_value=True):
                self.assertIsNone(grade(r, SQL))
            for prop in ("_CODE", "_INSPECT_SHA", "_TEST_SHA", "_CATALOG_SHA"):
                with patch.object(host, prop, "f"*64):
                    self.assertIsNone(grade(r, SQL))
            with patch.dict(host._inspect._PINS, {"evals/hive_sql/data/shop.sqlite": "f"*64}):
                self.assertIsNone(grade(r, SQL))
            with patch.object(host._extract, "_PIN", "f"*64):
                self.assertIsNone(grade(r, SQL))
            trace = issue(host.TRACE)
            with patch.object(host, "_TRACE_SHA", "f"*64):
                self.assertIsNone(grade(trace, CASE))
            with patch.object(host._test, "_ORACLE", "f"*64):
                self.assertIsNone(grade(trace, CASE))
            with patch.dict(host._test._WRITERS, {host._test._FIXED: "f"*64}):
                self.assertIsNone(grade(trace, CASE))
            query.assert_not_called()
        self.assertFalse(self.starts)

    def test_real_child_timeout(self):
        # Fault only the first wait on a reviewed W03 trial. Observe real cleanup.
        exchange = host._test._exchange
        children = []

        def expire(proc, limit, payload=b""):
            if not payload:
                return exchange(proc, limit)
            children.append(proc)
            wait = proc.wait

            def fail_wait(timeout=None):
                proc.wait = wait
                raise subprocess.TimeoutExpired("fixed trial", timeout)

            proc.wait = fail_wait
            return exchange(proc, limit, payload)

        with patch.object(host._test, "_exchange", expire):
            self.assertIsNone(grade(issue(host.TRACE), CASE))
        self.assertEqual(len(children), 1)
        self.assertIsNotNone(children[0].poll())

    def test_unavailable_and_disagreement(self):
        with patch.object(host._inspect, "_score", return_value=0.0):
            self.assertIsNone(grade(issue(host.SQL), SQL))
        with patch.object(host._inspect, "_score", side_effect=TimeoutError):
            self.assertIsNone(grade(issue(host.CITY), FIRST))
        with patch.object(host._test, "_sources", side_effect=OSError):
            self.assertIsNone(grade(issue(host.TRACE), CASE))
        with patch.object(host._extract, "_load", side_effect=OSError):
            self.assertIsNone(grade(issue(host.CONFLICT), BOTH))
        self.assertFalse(self.starts)


if __name__ == "__main__":
    mode, = sys.argv[1:]
    groups = {"test": Trials, "contract": Contract, "security": Security}
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(groups[mode])
    result = unittest.TextTestRunner(stream=io.StringIO()).run(suite)
    for case, detail in result.errors + result.failures:
        print("FAIL", case.id(), "locations", *host.re.findall(r'test_checked_families.py", line (\d+)', detail))
    ok = result.testsRun and result.wasSuccessful() and not result.skipped
    print(mode, result.testsRun, "PASS" if ok else "FAIL")
    raise SystemExit(0 if ok else 1)
