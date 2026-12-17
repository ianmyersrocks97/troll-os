"""Run: python -IB ops/independent_evaluation/test_independent_evaluation.py
Fake, transient data only (arithmetic ids, hashes of throwaway strings). No network, no git, no
service, no model, no repo file other than this package's sources is read."""
import contextlib
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import preflight as pf
import ratings_rehearsal as rr
import w25_result_check as wc


def run_cli(main, argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


GOOD = {"system": "Linux", "machine": "x86_64", "kernel": "6.18.4-fake", "uid": 1000, "gid": 1000,
        "python": "Python 3.12.3", "lsm": ["lockdown", "landlock"], "abi": 7}


class Preflight(unittest.TestCase):
    def status(self, **over):
        rows = pf.evaluate({**GOOD, **over})
        return {r["check"]: r["status"] for r in rows}

    def test_good_profile_passes(self):
        self.assertEqual(pf.verdict(pf.evaluate(GOOD)), 0)

    def test_each_mismatch_fails(self):
        for k, v, check in [("system", "Windows", "os"), ("machine", "aarch64", "machine"), ("uid", 0, "uid"),
                            ("gid", None, "gid"), ("python", "Python 3.11.9", "system_python"),
                            ("python", None, "system_python"), ("kernel", "6.1.0", "kernel"),
                            ("kernel", "6.180.0", "kernel"), ("lsm", ["lockdown"], "landlock_in_lsm_list"),
                            ("abi", 6, "landlock_abi"), ("abi", "error:errno=38", "landlock_abi")]:
            self.assertEqual(self.status(**{k: v})[check], "FAIL", (k, v))

    def test_landlock_unchecked_is_incomplete_not_pass(self):
        rows = pf.evaluate({**GOOD, "abi": None})
        self.assertEqual(pf.verdict(rows), 2)
        self.assertEqual(self.status(abi=None)["landlock_abi"], "NOT_CHECKED")
        self.assertEqual(self.status(abi=8)["landlock_abi"], "NOT_CHECKED")
        self.assertEqual(self.status(lsm=None)["landlock_in_lsm_list"], "NOT_CHECKED")

    def test_zip_check(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "k.zip"
            with zipfile.ZipFile(p, "w") as z:
                for i in range(3):
                    z.writestr("f%d.txt" % i, "fake-%d" % i)
            old = (pf.ZIP_SHA, pf.ZIP_ENTRIES, pf.ZIP_BYTES)
            try:
                pf.ZIP_SHA, pf.ZIP_ENTRIES, pf.ZIP_BYTES = pf.sha256_file(p), 3, p.stat().st_size
                self.assertEqual(pf.verdict(pf.check_zip(p)), 0)
                pf.ZIP_ENTRIES = 4
                self.assertEqual(pf.verdict(pf.check_zip(p)), 1)
                p.write_bytes(b"not a zip")
                self.assertEqual(pf.verdict(pf.check_zip(p)), 1)
            finally:
                pf.ZIP_SHA, pf.ZIP_ENTRIES, pf.ZIP_BYTES = old

    def test_kit_check(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(os.path.realpath(t))
            (root / pf.SCRATCH).mkdir(parents=True)
            names = ["a/one.txt", "two.txt"]
            for n in names:
                (root / n).parent.mkdir(exist_ok=True)
                (root / n).write_text("fake " + n)
            sums = "".join("%s  %s\n" % (pf.sha256_file(root / n), n) for n in names)
            (root / "SHA256SUMS").write_text(sums)
            old = (pf.KIT_ROOT, pf.SUMS_LINES)
            try:
                pf.KIT_ROOT, pf.SUMS_LINES = str(root.parent) + os.sep, 2
                if str(root).startswith(pf.KIT_ROOT):
                    self.assertEqual(pf.verdict(pf.check_kit(root)), 0)
                    (root / "two.txt").write_text("tampered")
                    rows = pf.check_kit(root)
                    self.assertEqual(pf.verdict(rows), 1)
                    note = [r for r in rows if r["check"] == "sha256sums_match"][0]["note"]
                    self.assertIn("two.txt", note)
                    # traversal and absolute names are failures, never read
                    (root / "SHA256SUMS").write_text(sums.splitlines()[0] + "\n" + "0" * 64 + "  ../x\n")
                    self.assertEqual(pf.verdict(pf.check_kit(root)), 1)
                    # outside the required location
                    pf.KIT_ROOT = "/srv/hive-verify/"
                    self.assertEqual(pf.check_kit(root)[0]["status"], "FAIL")
            finally:
                pf.KIT_ROOT, pf.SUMS_LINES = old


def fake_ratings(items=6, reviewers=3, scale=2):
    return [{"item": "t%d" % i, "reviewer": "u%d" % j, "grade": (i * 7 + j * 3) % (scale + 1)}
            for i in range(items) for j in range(reviewers)]


def blob(o):
    return json.dumps(o).encode()


class Ratings(unittest.TestCase):
    def test_aggregate_is_draft_and_leaks_nothing(self):
        recs = fake_ratings()
        out = rr.aggregate(rr.parse(blob(recs), 2), 2, "0" * 64)
        self.assertEqual((out["rehearsal_draft"], out["genuine_return"], out["admission"], out["contract"], out["score"]),
                         (True, False, False, None, None))
        self.assertEqual(out["counts"], {"records": 18, "items": 6, "reviewers": 3, "complete_items": 6})
        self.assertEqual(sum(out["grade_histogram"]), 18)
        self.assertEqual(out["pair_agreement"]["pairs_compared"], 3)
        text = rr.encode(out).decode()
        self.assertNotIn("t0", text)
        self.assertNotIn("u0", text)
        body = {k: v for k, v in out.items() if k != "draft_sha256"}
        self.assertEqual(out["draft_sha256"], hashlib.sha256(rr.encode(body)).hexdigest())

    def test_exact_fractions(self):
        recs = [{"item": "x", "reviewer": "a", "grade": 1}, {"item": "x", "reviewer": "b", "grade": 1},
                {"item": "y", "reviewer": "a", "grade": 0}, {"item": "y", "reviewer": "b", "grade": 2},
                {"item": "z", "reviewer": "a", "grade": 2}]
        out = rr.aggregate(rr.parse(blob(recs), 2), 2, "0" * 64)
        self.assertEqual(out["pair_agreement"]["min"], "1/2")
        self.assertEqual(out["min_reviewer_coverage"], "2/3")
        self.assertEqual(out["counts"]["complete_items"], 2)

    def test_rejects(self):
        base = fake_ratings(2, 2)
        cases = {
            "not_array": blob({"a": 1}), "record_count": b"[]", "not_json": b"{", "not_utf8": b"\xff",
            "record_not_object": blob([1]), "record_keys": blob([{"item": "a", "reviewer": "b"}]),
            "item": blob([{"item": "", "reviewer": "b", "grade": 0}]),
            "reviewer": blob([{"item": "a", "reviewer": 3, "grade": 0}]),
            "grade": blob([{"item": "a", "reviewer": "b", "grade": 3}]),
            "duplicate_pair": blob(base + [base[0]]), "duplicate_key": b'[{"item":"a","item":"b","reviewer":"r","grade":0}]',
            "too_large": b" " * (rr.MAX_BYTES + 1),
        }
        for code, raw in cases.items():
            with self.assertRaises(rr.Reject, msg=code) as cm:
                rr.parse(raw, 2)
            self.assertEqual(cm.exception.code, code)
        for bad in (True, 1.0, "1", -1, None):
            with self.assertRaises(rr.Reject):
                rr.parse(blob([{"item": "a", "reviewer": "b", "grade": bad}]), 2)
        with self.assertRaises(rr.Reject):
            rr.parse(b'[{"item":"a","reviewer":"b","grade":NaN}]', 2)

    def test_cli_files_and_out_rules(self):
        with tempfile.TemporaryDirectory() as t:
            src = Path(t) / "in.json"
            src.write_bytes(blob(fake_ratings()))
            code, out, _ = run_cli(rr.main, ["aggregate", str(src)])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["schema"], rr.SCHEMA)
            dest = Path(t) / "x.rehearsal-draft.json"
            self.assertEqual(run_cli(rr.main, ["aggregate", str(src), "--out", str(dest)])[0], 0)
            self.assertTrue(dest.is_file())
            self.assertEqual(run_cli(rr.main, ["aggregate", str(src), "--out", str(dest)])[0], 2)  # create-only
            self.assertEqual(run_cli(rr.main, ["aggregate", str(src), "--out", str(Path(t) / "r.json")])[0], 2)
            code, _, err = run_cli(rr.main, ["aggregate", str(Path(t) / "absent.json")])
            self.assertEqual((code, json.loads(err)["code"]), (2, "io"))
            src.write_bytes(blob([{"item": "SECRET", "reviewer": "r", "grade": 9}]))
            code, _, err = run_cli(rr.main, ["aggregate", str(src)])
            self.assertEqual(code, 2)
            self.assertNotIn("SECRET", err)

    def test_missing_lists_facts_and_no_contract(self):
        code, out, _ = run_cli(rr.main, ["missing"])
        o = json.loads(out)
        self.assertEqual((code, o["genuine_contract"]), (0, None))
        self.assertGreaterEqual(len(o["missing"]), 8)


def fake_result(rehearsal=False, n=20):
    h = lambda s: hashlib.sha256(s.encode()).hexdigest()
    pins = {k: h("fake-pin-" + k) for k in wc.PINS}
    o = {"schema": wc.SCHEMA, "rehearsal": rehearsal, "admission": False, "case_count": n,
         "metrics": {"baseline": {"calls": n, "exact": n - 5, "wrong": 5, "unavailable": 0},
                     "selected": {"calls": n, "exact": n, "wrong": 0, "unavailable": 0},
                     "wins": 5, "regressions": 0, "tied": n - 5, "unknown": 0, "exact_delta": 5},
         "hashes": {"corpus": h("fake-corpus"), **pins}}
    o["result_sha256"] = hashlib.sha256(wc.encode(o)).hexdigest()
    return o, pins


class W25Result(unittest.TestCase):
    def setUp(self):
        self.old = dict(wc.PINS)

    def tearDown(self):
        wc.PINS.clear()
        wc.PINS.update(self.old)

    def check(self, o, pins, **kw):
        wc.PINS.update(pins)
        return wc.check(json.dumps(o), **kw)

    def test_valid_sealed(self):
        o, pins = fake_result()
        r = self.check(o, pins, corpus_sha=o["hashes"]["corpus"])
        self.assertEqual((r["valid"], r["digest_ok"], r["admission"], r["favorable_development_observation"]),
                         (True, True, False, True))

    def test_valid_rehearsal_needs_no_corpus_sha(self):
        o, pins = fake_result(True, 10)
        self.assertTrue(self.check(o, pins, rehearsal=True)["valid"])

    def test_problems(self):
        def mutated(fn, **kw):
            o, pins = fake_result()
            fn(o)
            if kw.pop("resign", True):
                o.pop("result_sha256")
                o["result_sha256"] = hashlib.sha256(wc.encode(o)).hexdigest()
            kw.setdefault("corpus_sha", o["hashes"]["corpus"])
            return self.check(o, pins, **kw)["problems"]
        o, pins = fake_result()
        self.assertIn("corpus_sha_not_supplied", self.check(o, pins)["problems"])
        self.assertIn("corpus_sha_mismatch", mutated(lambda o: None, corpus_sha="0" * 64))
        self.assertIn("admission_not_false", mutated(lambda o: o.update(admission=True)))
        self.assertIn("case_count", mutated(lambda o: o.update(case_count=19)))
        self.assertIn("result_digest", mutated(lambda o: o["metrics"].update(tied=0), resign=False))
        self.assertIn("metrics_exact_delta", mutated(lambda o: o["metrics"].update(exact_delta=6)))
        self.assertIn("metrics_selected", mutated(lambda o: o["metrics"]["selected"].update(wrong=1)))
        self.assertIn("metrics_pair_total", mutated(lambda o: o["metrics"].update(tied=0)))
        self.assertIn("pin_mismatch_policy", mutated(lambda o: o["hashes"].update(policy="0" * 64)))
        self.assertIn("hashes_shape", mutated(lambda o: o["hashes"].update(rule="XYZ")))
        self.assertIn("rehearsal_flag_mismatch", mutated(lambda o: o.update(rehearsal=True)))
        self.assertEqual(wc.check("{")["problems"], ["not_json"])
        self.assertEqual(wc.check("[]")["problems"], ["top_level_keys"])

    def test_not_favorable_when_regression(self):
        o, pins = fake_result()
        o["metrics"].update(regressions=1, tied=o["metrics"]["tied"] - 1, exact_delta=4)
        o["metrics"]["selected"].update(exact=19, wrong=1)
        o.pop("result_sha256")
        o["result_sha256"] = hashlib.sha256(wc.encode(o)).hexdigest()
        r = self.check(o, pins, corpus_sha=o["hashes"]["corpus"])
        self.assertTrue(r["valid"])
        self.assertFalse(r["favorable_development_observation"])

    def test_cli_two_lines_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "r.json"
            p.write_text("{}\n{}\n")
            code, out, _ = run_cli(wc.main, [str(p), "--rehearsal"])
            self.assertEqual((code, json.loads(out)["problems"]), (2, ["need_exactly_one_line"]))


class Constraints(unittest.TestCase):
    def test_sources_stay_offline_and_non_destructive(self):
        banned = ["socket", "urllib", "http.client", "requests", "ftplib", "smtplib", "shutil", "os.remove",
                  "os.unlink", "unlink(", "rmtree", "os.system", "shell=True", "write_text", "write_bytes",
                  "git ", "pip ", "chmod", "os.rename", "mkdir"]
        for name in ("preflight.py", "ratings_rehearsal.py", "w25_result_check.py"):
            src = (HERE / name).read_text(encoding="utf-8")
            for b in banned:
                self.assertNotIn(b, src, (name, b))
        # only write path in the package: create-only draft output
        self.assertEqual((HERE / "ratings_rehearsal.py").read_text().count('open(a.out, "x"'), 1)
        for name in ("preflight.py", "w25_result_check.py"):
            self.assertIsNone(re.search(r"open\([^)]*,\s*[\"'][wax+]", (HERE / name).read_text()), name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
