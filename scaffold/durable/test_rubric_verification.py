"""Public in-memory synthetic rehearsal. No real ratings, effects or receipts."""
import contextlib
import copy
import hashlib
import hmac
import io
import json
from pathlib import Path
import secrets
import sys
import types
import unittest
from unittest.mock import Mock, patch

path = Path(__file__).resolve().with_name("rubric_verification.py")
host = types.ModuleType("rubric_verification")
host.__file__ = str(path)
exec(compile(path.read_bytes(), str(path), "exec"), vars(host))

KEY = secrets.token_bytes(32)
JOB = dict(work_id="synthetic-city", route="HIVE-429", version="1",
           document="Fact city: Oslo\nClaim city: Lima\n")


def proposal(city):
    start = JOB["document"].index(city)
    span = dict(start=start, end=start + len(city), quote=city, value=city)
    return dict(completion=json.dumps(dict(name=None, code=None, city=dict(status="value", spans=[span]))))


RIGHT, WRONG = proposal("Oslo"), proposal("Lima")
TARGET = json.loads(RIGHT["completion"])


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def cohort(start):
    return tuple(host.Pair(digest(f"Fact city: City{2*i}\nClaim city: City{2*i+1}\n"), mark, mark, mark)
                 for i, mark in enumerate((0, 1, 2, 1, 2), start))


E = host.Evidence(("synthetic", "HIVE-429", "city-coverage-support-v1", "example-v1", "calibration-v1"),
                  ("synthetic-worker", "synthetic-anchor", "synthetic-left", "synthetic-right"),
                  digest(RIGHT["completion"]), (10, 70, 93), cohort(0), cohort(5), (2, 2))


def packet(e=E, out=RIGHT, job=JOB):
    # The host alone seals generated test controls, including deliberately bad cases.
    binding = host._host.verify(job, out, TARGET, binding_key=KEY)["binding"]
    fields = [host._pin, E.scope, (80, 75, 75, 20, 75, 90, 30, 7), "synthetic-input", binding, e]
    wire = json.dumps(fields, sort_keys=True, separators=(",", ":")).encode()
    return host.Synthetic(e, hmac.digest(KEY, wire, "sha256").hex())


def verify(control=None, out=RIGHT, job=JOB, today=100, key=KEY):
    result = host.verify(job, out, binding_key=key, today=today, synthetic=control)
    if result["score"] is not None or "passed" in result:
        raise AssertionError("rubric granted credit")
    return result


def assess(**changes):
    return verify(packet(E._replace(**changes)))


def tail(rows, *labels):
    return rows[:5-len(labels)] + tuple(p._replace(left=l, right=r)
                                       for p, (l, r) in zip(rows[-len(labels):], labels))


class Scoring(unittest.TestCase):
    def test_synthetic_perfection_still_unknown(self):
        result = verify(packet())
        self.assertEqual(result["reason"], "missing_human_anchors")
        self.assertEqual(result["simulation"], dict(coverage=1, calibration=1, agreement=1,
                                                    drift=0, would_meet=True))
        self.assertTrue(result["incumbent"]["passed"])
        for out in (RIGHT, WRONG, dict(completion="{"), dict(completion='{"city":null,' + RIGHT["completion"][1:])):
            actual = host._host.verify(JOB, out, TARGET, binding_key=KEY)
            fallback = verify(out=out)
            self.assertEqual(fallback["incumbent"], actual)
            self.assertEqual(fallback["reason"], "missing_human_anchors")
            self.assertIsNone(fallback["simulation"])

    def test_wrong_supported_span_despite_high_marks(self):
        e = E._replace(proposal_sha256=digest(WRONG["completion"]))
        result = verify(packet(e, WRONG), WRONG)
        self.assertEqual(JOB["document"][28:32], "Lima")
        self.assertFalse(result["incumbent"]["passed"])
        self.assertIsNotNone(result["incumbent"]["binding"])
        self.assertEqual(result["reason"], "exact_mismatch")
        self.assertEqual(result["simulation"], dict(coverage=1, calibration=1, agreement=1,
                                                    drift=0, would_meet=False))

    def test_inclusive_limits_and_drift(self):
        # Four pairs of five. Three agree. Three left and four right labels match anchors.
        ref, cal = (tail(group, (0, 1), (None, 2)) for group in (E.reference, E.calibration))
        result = assess(reference=ref, calibration=cal)
        self.assertEqual(result["simulation"], dict(coverage=4/5, calibration=3/4, agreement=3/4,
                                                    drift=0, would_meet=True))
        edge = assess(calibration=tail(E.calibration, (0, 2)))
        self.assertEqual(edge["simulation"], dict(coverage=1, calibration=4/5, agreement=4/5,
                                                  drift=1/5, would_meet=True))
        # Equal means hide a reviewer swap. Both individual rates moved by 1/4.
        moved = assess(reference=ref, calibration=tail(E.calibration, (1, 0), (2, None)))
        self.assertEqual(moved["reason"], "drift")
        self.assertEqual(moved["simulation"]["drift"], 1/4)
        self.assertFalse(moved["simulation"]["would_meet"])

    def test_abstentions(self):
        for labels, reason in (
                (((None, 1), (None, 2)), "insufficient_coverage"),
                (((0, 0), (0, 0)), "uncalibrated"),
                (((0, 1), (2, 0)), "disagreement"),
                (((None, None),) * 5, "insufficient_pairs")):
            result = assess(calibration=tail(E.calibration, *labels))
            self.assertEqual(result["reason"], reason)
            self.assertFalse((result["simulation"] or {}).get("would_meet"))
        self.assertEqual(assess(marks=(1, 1))["reason"], "low_marks")
        self.assertEqual(assess(marks=(2, 1))["reason"], "disputed")  # mean 75%


class Contract(unittest.TestCase):
    def test_dates_and_applicability(self):
        for dates in ((9, 70, 93), (10, 69, 93), (10, 70, 92)):
            self.assertEqual(assess(days=dates)["reason"], "stale")
        for dates in ((70, 70, 93), (10, 99, 93), (10, 70, 101)):
            self.assertEqual(assess(days=dates)["reason"], "invalid_chronology")
        for i in range(len(E.scope)):
            scope = list(E.scope)
            scope[i] = ("human", "ALT:HIVE-566", "other", "relaxed", "calibration-v2")[i]
            self.assertEqual(assess(scope=tuple(scope))["reason"], "invalid_evidence")
        for job in ({}, dict(JOB, route="HIVE-566"), dict(JOB, version="2"),
                    dict(JOB, document=JOB["document"] + " ")):
            self.assertEqual(verify(packet(), job=job)["reason"], "unsupported_case")

    def test_independence_and_contamination(self):
        for index in (0, 1, 2):
            roles = E.roles[:3] + (E.roles[index],)
            self.assertEqual(assess(roles=roles)["reason"], "dependent_or_unknown_panel")
        for item in (E.reference[0].item, E.calibration[0].item, digest(JOB["document"]),
                     E.proposal_sha256, "0"*64, "bad"):
            rows = E.calibration[:4] + (E.calibration[4]._replace(item=item),)
            self.assertEqual(assess(calibration=rows)["reason"], "invalid_evidence")
        for rows in (E.calibration, E.reference[::-1], E.reference[:-1], (), E.reference * 2):
            self.assertEqual(assess(reference=rows)["reason"], "invalid_evidence")

    def test_exact_replay_no_writes(self):
        control = packet()
        inputs = copy.deepcopy((JOB, RIGHT, control))
        events = []
        recording = False

        def audit(event, args):
            if recording and (event == "open" or event.startswith(("os.", "socket.", "subprocess."))):
                events.append((event, args[:2]))

        sys.addaudithook(audit)
        with patch.object(host._host, "verify", wraps=host._host.verify) as spy:
            recording = True
            try:
                first = verify(control)
                second = verify(control)
                same = host.audit_matches(first["audit"], JOB, RIGHT, binding_key=KEY, today=100, synthetic=control)
            finally:
                recording = False
            self.assertEqual(spy.call_count, 3)
        self.assertEqual(events, [("open", (str(host._host._SCORER), "r"))] * 3)
        self.assertEqual(inputs, (JOB, RIGHT, control))
        self.assertEqual(first, second)
        self.assertTrue(same)

    def test_replay_rejects_changed_inputs(self):
        original = packet()
        tag = verify(original)["audit"]
        changed = dict(completion=RIGHT["completion"] + " ")
        job = dict(JOB, work_id="changed")
        # Change all three labels together. Aggregate metrics stay identical.
        row = E.calibration[-1]._replace(anchor=1, left=1, right=1)
        other = E._replace(calibration=E.calibration[:-1] + (row,))
        self.assertEqual(verify(packet(other))["simulation"], verify(original)["simulation"])
        # The new incumbent accepts the whitespace. Even resealing a stale digest must fail.
        stale = verify(packet(E, changed), changed)
        self.assertTrue(stale["incumbent"]["passed"])
        self.assertEqual(stale["reason"], "invalid_evidence")
        for key, case, out, control, today in (
                (KEY, JOB, changed, packet(E._replace(proposal_sha256=digest(changed["completion"])), changed), 100),
                (KEY, job, RIGHT, packet(job=job), 100), (KEY, JOB, RIGHT, packet(other), 100),
                (KEY, JOB, RIGHT, original, 101), (secrets.token_bytes(32), JOB, RIGHT, original, 100)):
            self.assertFalse(host.audit_matches(tag, case, out, binding_key=key, today=today, synthetic=control))
        self.assertEqual(verify(original, job=job)["reason"], "invalid_evidence")
        self.assertEqual(verify(original._replace(evidence=other))["reason"], "invalid_evidence")


class Security(unittest.TestCase):
    def test_invalid_and_untrusted(self):
        control = packet()
        for extra in ("score", "passed", "threshold", "binding_key", "route", "reviewer", "synthetic", "expected"):
            self.assertIsNone(verify(control, dict(RIGHT, **{extra: True}))["incumbent"])
        for invalid in (True, 1.0, -1, 3, float("nan"), float("inf"), "1", None):
            for edit in (dict(marks=(2, invalid)),
                         dict(reference=(E.reference[0]._replace(anchor=invalid),) + E.reference[1:])):
                self.assertEqual(assess(**edit)["reason"], "invalid_evidence")
            if invalid is not None:
                altered = E.calibration[0]._replace(left=invalid)
                self.assertEqual(assess(calibration=(altered,) + E.calibration[1:])["reason"], "invalid_evidence")
        for day in (True, 70.0, -1, 2**31, float("nan"), float("inf"), "70", None):
            self.assertEqual(assess(days=(10, day, 93))["reason"], "invalid_evidence")
        trap = Mock()
        for bad in (trap, {}, verify(control), dict(passed=True, score=1), control._replace(tag=trap),
                    control._replace(evidence=E._replace(reference=(trap,)*5)),
                    tuple.__new__(host.Synthetic, (*control, trap))):
            self.assertEqual(verify(bad)["reason"], "invalid_evidence")
        self.assertFalse(trap.mock_calls)

    def test_policy_and_bad_bindings(self):
        control = packet()
        for tag in (None, "", b"0"*64, "0"*64, "x"*65, "\u2603"*64):
            self.assertIsNone(verify(control._replace(tag=tag))["audit"])
            self.assertFalse(host.audit_matches(tag, JOB, RIGHT, binding_key=KEY, today=100, synthetic=control))
        with patch.object(host, "_LIMITS", (0, 0, 0, 100, 0, 99, 99, 99)):
            self.assertEqual(verify(control)["reason"], "invalid_evidence")
        with patch.object(host._host, "_PIN", "0"*64):
            self.assertIsNone(verify(control)["incumbent"])

    def test_redaction(self):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
            for result in (verify(packet()), verify(), assess(marks=(2, 1)), verify(out={"completion": "LEAK"})):
                self.assertEqual(set(result), {"score", "reason", "simulation", "audit", "incumbent"})
                if result["simulation"]:
                    self.assertEqual(set(result["simulation"]), {"coverage", "calibration", "agreement",
                                                                 "drift", "would_meet"})
                for hidden in (*E.roles, E.proposal_sha256, "Oslo", "Lima", "LEAK", KEY.hex()):
                    self.assertNotIn(hidden, json.dumps(result))
        self.assertEqual(stream.getvalue(), "")


if __name__ == "__main__":
    mode, = sys.argv[1:]
    case = {"test": Scoring, "contract": Contract, "security": Security}[mode]
    runner = unittest.TextTestRunner(stream=sys.stdout, verbosity=2)
    unittest.main(argv=[sys.argv[0], case.__name__], testRunner=runner)
