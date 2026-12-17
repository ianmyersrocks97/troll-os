"""Real hidden Tk control trials against disposable, closed W28 drafts."""
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from forge_desk import Desk, ROOT, tk
from meeting_panel import CHOICES, Library, notes
from scaffold.runner.genie_documents import read, sha


class DraftTravel(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT / "runtime")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.root = tk.Tk()
        self.root.withdraw()
        self.desk = Desk(self.root, self.home)
        self.addCleanup(self.desk.close)
        self.reopen()

    def reopen(self):
        if self.desk.meeting:
            self.desk.meeting.close()
        self.desk.meeting_button.invoke()
        self.m = self.desk.meeting
        self.m.window.withdraw()

    def choose(self, pair, choice):
        self.m.source.current(notes.PAIRS.index(pair))
        self.m.selection.current(choice)
        self.m.load.invoke()

    def test_all_pairs_and_saved_graphs(self):
        for pair in notes.PAIRS:
            for choice, keys in enumerate(CHOICES):
                self.choose(pair, choice)
                self.assertEqual(self.m.pair, pair)
                self.assertEqual([x["id"] for x in self.m.current["views"]["sources"]], list(keys))
                self.m.entry.insert(0, f"Task {pair} {choice}")
                self.m.task.invoke()
                self.m.deck.invoke()
                deck = self.m.current["views"]["slidePreview"]["markdown"]
                self.assertEqual(len(deck.split("\n\n---\n\n")), 5)
                self.assertIn(f"Task {pair} {choice}", deck)
                if choice == 1:
                    self.m.layout.invoke()
        with patch.object(notes, "extract", side_effect=AssertionError("repeated retrieval")):
            self.reopen()
            self.assertEqual((self.m.pair, self.m.choice), ("atlas", 2))
            for pair in notes.PAIRS:
                for choice in range(3):
                    self.choose(pair, choice)
                    views = self.m.current["views"]
                    self.assertEqual(views["checklist"][0]["task"], f"Task {pair} {choice}")
                    self.assertEqual("slidePreview" in views, choice != 1)
                    if choice != 1:
                        self.m.deck.invoke()
                        self.assertEqual(self.m.project.db.execute("SELECT count(*) FROM drafts").fetchone(), (1,))

    def test_source_revision_and_rollback(self):
        self.choose("atlas", 0)
        m = self.m
        path, pin = notes.SOURCES["atlas-compare"][1]
        m.entry.insert(0, "Keep booking task")
        m.task.invoke()
        m.deck.invoke()
        prior = m.current
        m.entry.insert(0, "2027-08-01")
        m.revise.invoke()
        rows = m.current["views"]
        self.assertTrue(rows["checklist"][0]["conflict"])
        self.assertEqual(rows["checklist"][0]["task"], "Keep booking task")
        self.assertEqual(rows["checklist"][1]["task"], prior["views"]["checklist"][1]["task"])
        self.assertIsNone(rows["slidePreview"])
        digest, body = m.project.db.execute("SELECT pin,body FROM working_sources").fetchone()
        self.assertEqual(sha(body), digest)
        self.assertNotEqual(pin, digest)
        self.assertEqual(sha(read(ROOT / path)), pin)
        self.assertIn(b"2027-08-01", body)
        for row in rows["sources"]:
            actual, start, size = row["sources"][-1].split(":")
            self.assertEqual(actual, digest)
            self.assertEqual(body[int(start):int(start)+int(size)].decode(), row["quote"])
        m.deck.invoke()
        self.assertIn("2027-08-01", m.current["views"]["slidePreview"]["markdown"])
        self.reopen()
        self.m.undo.invoke()
        self.assertEqual(self.m.current["views"], prior["views"])

    def test_withdrawal_all_drafts_and_restart(self):
        self.m.deck.invoke()
        self.choose("harbor", 1)
        self.m.deck.invoke()
        self.m.entry.insert(0, "unsaved task")
        with patch("meeting_panel.messagebox.askyesno", return_value=True):
            self.m.revoke.invoke()
        self.assertEqual(self.m.current, {"unavailable": True})
        self.assertFalse(self.m.body.get("1.0", "end").strip())
        self.assertFalse(self.m.entry.get())
        with self.assertRaises(PermissionError):
            self.m.project.compose()
        self.reopen()
        self.assertEqual(self.m.current, {"unavailable": True})
        self.choose("harbor", 0)
        self.assertEqual(self.m.current, {"unavailable": True})
        self.choose("orchard", 0)
        self.assertIn("sources", self.m.current["views"])
        self.assertNotIn("shuttle", json.dumps(self.m.current))

    def test_other_window_revocation(self):
        self.m.deck.invoke()
        other = Library(self.desk.app)
        try:
            other.withdraw("harbor")
        finally:
            other.index.close()
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and "views" in self.m.current:
            self.root.update()
            time.sleep(.01)
        self.assertEqual(self.m.current, {"unavailable": True})
        self.assertFalse(self.m.body.get("1.0", "end").strip())

    def test_pending_selection_and_invalid_edit(self):
        self.m.entry.insert(0, "Do not apply")
        self.m.selection.current(1)
        self.m.task.invoke()
        self.assertEqual(self.m.current["revision"], 1)
        self.assertIn("Open the chosen draft", self.m.status.cget("text"))
        self.choose("atlas", 2)
        self.m.entry.insert(0, "2027-02-17")
        self.m.revise.invoke()
        self.assertEqual(self.m.current["revision"], 1)
        with self.assertRaises(ValueError):
            self.m.library.load("../test", 1)
        self.assertFalse((self.home / "test").exists())

    def test_damaged_working_copy(self):
        self.m.entry.insert(0, "2027-03-25")
        self.m.revise.invoke()
        self.m.deck.invoke()
        with self.m.project.db as db:
            db.execute("UPDATE working_sources SET body=?", (b"bad",))
        self.m.refresh()
        self.assertEqual(self.m.current, {"unavailable": True})
        self.assertFalse(self.m.body.get("1.0", "end").strip())
        with self.assertRaises(ValueError):
            self.m.project.compose()


if __name__ == "__main__":
    unittest.main()
