"""Synthetic learning contract tests, including a second isolated Python process."""
from datetime import datetime
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scaffold.runner import pantheon_learning as p


class LearningTests(unittest.TestCase):
    def test_reject_tie_restore_anchor_and_retest_after_restart(self):
        count = iter(range(100))
        def observe():
            return p.window(datetime(2026, 12, 16, 23), 0 if next(count) == 47 else 600, False)
        paused = p.run([], observe)
        self.assertEqual((paused["cursor"], paused["status"]), (47, "PAUSED_USER_ACTIVITY"))
        def cold(rows):
            cmd = [sys.executable, "-IB", p.__file__]
            data = subprocess.check_output(cmd, input=p.canonical(rows), timeout=10)
            return json.loads(data)
        done = cold(paused["rows"])
        self.assertEqual(done["rows"][:47], paused["rows"])
        self.assertEqual(done["cursor"], 99)
        self.assertEqual(done["baseline_failed"], [30, 31])
        self.assertEqual(done["branches"][0]["decision"], "drop-tie")
        self.assertEqual(done["branches"][1]["gains"], [30, 31])
        self.assertEqual(done["branches"][1]["failed"], [])
        self.assertEqual(done["active"], p.digest(p.ANCHOR))
        self.assertFalse(done["promoted"])
        self.assertIsNone(done["independent_verdict"])
        self.assertEqual(done["rechecked"], 47)
        retested = cold(done["rows"])
        self.assertEqual(retested["rows"], done["rows"])
        self.assertEqual(retested["rechecked"], 99)
        self.assertGreater(retested["recheck_ns"], 0)
        self.assertEqual(retested["morning"]["dropped"], ["index"])
        self.assertEqual(retested["morning"]["hypotheses"][0]["origin"], "HYP")
        self.assertEqual(retested["morning"]["granted"], [])

    def test_obs_and_unknown_activity(self):
        late = datetime(2026, 12, 16, 23)
        for obs in (None, True, 0):
            self.assertEqual(p.window(late, 600, obs), "OBS_OR_UNKNOWN")
        for idle in (None, -1, float("nan"), float("inf")):
            self.assertEqual(p.window(late, idle, False), "ACTIVITY_UNKNOWN")
        self.assertEqual(p.window(late.replace(hour=7), 600, False), "END_WINDOW")
        self.assertIsNone(p.window(late, 300, False))
        with patch.object(p, "score", side_effect=AssertionError):
            self.assertEqual(p.run([], lambda: "OBS_OR_UNKNOWN")["cursor"], 0)

    def test_every_regression_drops_even_if_more_gains(self):
        compare = p.compare
        def faulty(task, setting):
            if setting == "iso-or-slash" and task.before == p.SUITE[0].before:
                return ()
            return compare(task, setting)
        with patch.object(p, "compare", side_effect=faulty):
            branch = p.run([], lambda: None)["branches"][1]
        self.assertEqual(branch["decision"], "drop-regression")
        self.assertIn(0, branch["regressions"])
        self.assertTrue(branch["gains"])

    def test_resume_rejects_tampered_prefix(self):
        rows = p.run([], lambda: None)["rows"]
        for changes in ({"ok": False}, {"ok": 1}, {"result": ""}, {"index": 1},
                        {"elapsed_ns": -1}, {"suite": ""}, {"setting": "index"}):
            with self.assertRaises(ValueError):
                p.run([dict(rows[0], **changes)], lambda: None)
        with self.assertRaises(ValueError):
            p.run(rows + rows, lambda: None)

    def test_edit_scope(self):
        parent = p.digest(p.ANCHOR)
        for key in ("verifier", "budget", "permissions", "judge", "model", "command"):
            with self.assertRaises(ValueError):
                p.propose(parent, {"comparison": "index", key: True}, 1)
        for wrong, attempt in (("forged", 1), (parent, 3), (parent, True)):
            with self.assertRaises(ValueError):
                p.propose(wrong, {"comparison": "index"}, attempt)

    def test_inert_skill_roundtrip(self):
        self.assertEqual(p.skill_roundtrip()["grants"], [])
        with self.assertRaises(ValueError):
            p.skill_roundtrip(revoked=True)
        with patch.object(p, "PINS", ("", "")), self.assertRaises(ValueError):
            p.skill_roundtrip()

    def test_join_timeout_duplicate_missing_and_conflict(self):
        task = p.FAILURE
        branches = p.split("fake", task, ("left", "right"))
        a = p.Answer(branches[0], 1, task.before[0], "2026/12/21")
        b = p.Answer(branches[1], 1, task.after[0], "2026/12/23")
        partial = p.join(branches, task, [a, a, replace(b, quote="")])
        self.assertEqual(partial["retry"], ["after"])
        self.assertEqual((partial["duplicates"], partial["rejected"]), (1, 1))
        self.assertEqual(set(partial["partial"]), {"before"})
        conflict = p.join(branches, task, [a, b, replace(a, claim="2026/01/01")])
        self.assertEqual(len(conflict["disputes"]["before"]), 2)
        self.assertEqual(conflict["retry"], [])
        self.assertEqual(set(conflict["partial"]), {"after"})
        joined = p.join(branches, task, [b, a])
        self.assertEqual(len(joined["partial"]), 2)
        self.assertFalse(joined["verified"])
        with self.assertRaises(ValueError):
            p.join(branches, task, [replace(a, branch=replace(a.branch, job="other"))])
        with self.assertRaises(ValueError):
            p.join(branches, p.PROBES[0], [a])


if __name__ == "__main__":
    unittest.main()
