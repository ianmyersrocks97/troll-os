"""Offline diagnostic for the W28 composition draft. Uses only an approved synthetic pair."""
from contextlib import closing
from pathlib import Path
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scaffold.workspace import meeting_prep as prep


class Composition(unittest.TestCase):
    def setUp(self):
        (ROOT / "runtime").mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=ROOT / "runtime")
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "project.db"
        db = sqlite3.connect(self.path)
        self.addCleanup(db.close)
        self.denied = set()
        self.project = prep.Project(db, lambda pair, scope: pair == "harbor" and scope not in self.denied)

    def test_offline_reopen(self):
        p = self.project
        p.start("harbor", ["C1", "C3"], prep.manifest())
        p.edit(1, "C1", deadline="2027-02-10")
        p.edit(2, "C3", task="Confirm <shuttle> & seats")
        with patch.object(prep.notes, "extract", side_effect=AssertionError("repeated retrieval")):
            self.assertTrue(p.compose())
            opened = p.open()
            self.assertEqual(opened, p.open())
            self.assertFalse(p.compose())
            view = opened["views"]
            deck = view["slidePreview"]
            self.assertEqual(len(deck["markdown"].split("\n\n---\n\n")), 5)
            self.assertIn("2027-02-10", deck["html"])
            self.assertIn("Confirm &lt;shuttle&gt; &amp; seats", deck["html"])
            self.assertNotIn("Collect badges", json.dumps(opened))
            self.assertNotRegex(deck["html"], r"(?i)https?:|src=|href=|url\(|<script")
            for source, task in zip(view["sources"], view["checklist"], strict=True):
                self.assertEqual(source["sources"], task["sources"])
                for cite in source["sources"]:
                    self.assertIn(cite, deck["markdown"])
            browser = subprocess.run(["node", str(Path(__file__).with_name("meeting_deck_check.cjs"))],
                                     input=deck["html"].encode(), timeout=45, capture_output=True)
            self.assertEqual(browser.returncode, 0, browser.stderr)
            print(browser.stdout.decode(), flush=True)
            p.db.close()
            check = subprocess.check_output([sys.executable, "-IB", __file__, "--reopen", str(self.path)],
                                            timeout=20)
            self.assertEqual(json.loads(check), opened)

    def test_recovery(self):
        p = self.project
        p.start("harbor", ["C1", "C3"], prep.manifest())
        p.edit(1, "C1", task="Confirm booking")
        before = p.open()
        p.edit(2, "C1", deadline="2027-02-11")
        current = p.open()["views"]["checklist"]
        self.assertEqual(current[0]["task"], "Confirm booking")
        self.assertTrue(current[0]["conflict"])
        self.assertEqual(current[1], before["views"]["checklist"][1])
        with self.assertRaises(ValueError):
            p.edit(2, "C1", task="Stale edit")
        self.assertEqual(p.undo(3), 4)
        self.assertEqual(before["views"], p.open()["views"])
        def interrupt(items):
            self.denied.add("renderer.available")
            return original(items)
        original = prep.render
        with patch.object(prep, "render", interrupt), self.assertRaises(RuntimeError):
            p.compose()
        self.assertEqual(before["views"], p.open()["views"])
        self.denied.clear()
        self.assertTrue(p.compose())
        self.assertFalse(p.compose())
        self.assertEqual(p.db.execute("SELECT count(*) FROM drafts").fetchone(), (1,))
        self.assertEqual(before["app"], p.open()["app"])
        self.denied.add("project.read")
        self.assertEqual(p.open(), {"unavailable": True})
        with self.assertRaises(PermissionError):
            p.compose()
        self.denied.clear()
        p.save_layout(prep.manifest(("checklist", "sources")), expected=before["app"])
        with self.assertRaises(ValueError):
            p.save_layout(before["app"], expected=before["app"])
        self.assertEqual(list(p.open()["views"]), ["checklist", "sources"])
        with self.assertRaises(ValueError):
            p.compose()

    def test_discard_late_render(self):
        p = self.project
        p.start("harbor", ["C1", "C3"], prep.manifest())
        original = prep.render
        def revise(items):
            with closing(sqlite3.connect(self.path)) as other:
                prep.Project(other, p.permitted).edit(1, "C1", deadline="2027-03-20")
            return original(items)
        with patch.object(prep, "render", revise), self.assertRaisesRegex(ValueError, "stale render"):
            p.compose()
        self.assertEqual(p.db.execute("SELECT count(*) FROM drafts").fetchone(), (0,))
        self.assertTrue(p.compose())
        self.assertIn("2027-03-20", p.open()["views"]["slidePreview"]["html"])

    def test_reject_before_retrieval(self):
        p = self.project
        with patch.object(prep.notes, "extract", side_effect=AssertionError("early execution")):
            for key, value in (("component", "terminal"), ("bindsTo", "deck")):
                app = prep.manifest()
                app["views"][0][key] = value
                with self.assertRaises(ValueError):
                    p.start("harbor", ["C1", "C3"], app)
            app = prep.manifest()
            app["steps"][0]["from"] = ["deck"]
            with self.assertRaises(ValueError):
                p.start("harbor", ["C1", "C3"], app)
            self.denied.add("draft.write")
            with self.assertRaises(PermissionError):
                p.start("harbor", ["C1", "C3"], prep.manifest())
        self.assertEqual(p.db.execute("SELECT count(*) FROM history").fetchone(), (0,))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--reopen"]:
        path = Path(sys.argv[2]).resolve(strict=True)
        prep.require(path.parent.parent == ROOT / "runtime" and path.name == "project.db", "trial only")
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
            with patch.object(prep.notes, "extract", side_effect=AssertionError("repeated retrieval")):
                print(json.dumps(prep.Project(db, lambda pair, scope: pair == "harbor").open()))
    else:
        unittest.main()
