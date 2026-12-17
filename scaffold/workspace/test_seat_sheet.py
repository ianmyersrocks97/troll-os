"""Read-only sheet tests. No profile, desktop, running Store or model access."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import seat_sheet as sheet
from poseidon import Forge, Image, recipe, digest


class Projection(unittest.TestCase):
    def test_unknown_and_no_synthetic_backfill(self):
        for tree in sheet.project().values():
            self.assertEqual(tree["checked_ids"], [])
            self.assertEqual(tree["recipes"], [])
            for key in ("learning_history", "hardware_ceiling", "affinity", "ready"):
                self.assertIsNone(tree[key])

    def test_draft_and_preferences_stay_independent(self):
        original = recipe()
        changed = sheet.edit(original, height=300)
        self.assertEqual(changed, recipe(800, 300, "PNG", original))
        self.assertEqual(original, recipe())
        self.assertEqual(sheet.edit(changed, height=300), changed)
        for fields in ({"provider": "x"}, {"scope": "all"}, {"width": False}, {"format": "x"}):
            with self.assertRaises(ValueError):
                sheet.edit(original, **fields)
        prefs = {"width": 300}
        view = sheet.project(draft=changed, affinity=prefs)["forge"]
        view["affinity"]["width"] = 1
        self.assertEqual(prefs["width"], 300)
        result = sheet.project(draft=changed, affinity=sheet.reset_affinity())["forge"]
        self.assertEqual(view["draft"], result["draft"])
        self.assertEqual(result["affinity"], {})
        with self.assertRaises(ValueError):
            sheet.project(affinity={"permissions":["write"]})

    def test_forge_real_disposable_receipt_and_queue_revocation(self):
        with tempfile.TemporaryDirectory() as home:
            root = Path(home).resolve()
            path = root / "private-canary.png"
            Image.new("RGB", (90,40), "orange").save(path)
            app = Forge(root / "store")
            try:
                job = app.start([path], recipe())
                self.assertEqual(sheet.project([app.replay(job)])["forge"]["checked_ids"], [])
                app.claim(job)
                app.step(job)
                row = app.replay(job)
                cursor = app.store.db.total_changes
                other = deepcopy(row)
                other["job"] = "1"*32
                other["spec"]["provider"] = "other fixture"
                revision = other["requirement_revision"] = digest(other["spec"])
                other["checkpoint"] = other["results"][0]["effect"] = digest(
                    [other["job"],revision,0,other["inputs"][0]["sha256"]])
                result = sheet.project([row, row, other])["forge"]
                self.assertEqual(len(result["recipes"]), 2)
                self.assertEqual(result["checked_ids"], ["HIVE-242","HIVE-243"])
                self.assertNotIn("private-canary", json.dumps(result))
                self.assertEqual(app.store.db.total_changes, cursor)
                for item in (dict(row, state="FAILED"), dict(row, checkpoint=""), dict(row, results=[])):
                    self.assertEqual(sheet.project([item, row])["forge"]["checked_ids"], [])
                pending = app.start([path], recipe())
                cancelled = app.stop(pending, revoke=True)
                with self.assertRaises(ValueError):
                    app.claim(pending)
                revoked = sheet.project([cancelled,row],ready=True,revoked=True)["forge"]
                self.assertFalse(revoked["ready"])
                self.assertEqual(revoked["checked_ids"], result["checked_ids"])
                self.assertEqual(len(revoked["recipes"]),1)
            finally:
                app.close()

    def test_notes_only_after_reopened_verdict(self):
        report = dict(job="wo-"+"a"*16, artifact="a"*64, recipe="deadlines", fixture=True,
                      passages=[{"text":"private-canary"}],verdict=dict(result="b"*64,
                      permissions=["one","two"],verdicts=["third","fourth"]))
        view = sheet.project(notes_reports=[report,report])["notes"]
        self.assertEqual(view["checked_ids"], ["hive:cap:C07","HIVE-049","HIVE-023"])
        self.assertNotIn("private-canary", json.dumps(view))
        for bad in (dict(report, verdict={}),dict(report,fixture=False),dict(report, state="WITHDRAWN"),
                    dict(report, verdict=dict(report["verdict"],verdicts=["one"]))):
            self.assertEqual(sheet.project(notes_reports=[bad,report])["notes"]["checked_ids"], [])


if __name__ == "__main__":
    unittest.main()
