"""WO-18 host fixtures. No server, VM, live T3 session or installation."""
import json
from pathlib import Path
import runpy
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
stage = runpy.run_path(str(ROOT / "os-image/scripts/pantheon_stage.py"))
bind = runpy.run_path(str(ROOT / "os-image/t3/job_review.py"))["bind"]
sys.path.insert(0, str(ROOT))
from scaffold.runner.test_pantheon_memory import pinned_store


class Staging(unittest.TestCase):
    def test_candidate_parity_and_rollback(self):
        raw, hashes = stage["bundle"]()
        self.assertEqual((raw, hashes), stage["bundle"]())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for target in stage["TARGETS"]:
                dest = root / target
                result = stage["stage"](raw, hashes, target, dest)
                self.assertEqual(result["supplement"], stage["sha"](raw))
                self.assertFalse(result["installed"])
                with self.assertRaises(ValueError):
                    stage["stage"](raw, hashes, target, dest)
        self.assertFalse(root.exists())

    def test_wrong_file_or_target_refused_before_write(self):
        raw, hashes = stage["bundle"]()
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp).resolve() / "scratch"
            changed = dict(hashes)
            changed[next(iter(changed))] = "wrong"
            for target, manifest in (("other", hashes), ("fedora-bootc", changed),
                                     ("debian-live-build", {"../unexpected": ""})):
                with self.assertRaises(ValueError):
                    stage["stage"](raw, manifest, target, dest)
                self.assertFalse(dest.exists())


class Review(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = pinned_store()(Path(tmp.name))
        self.addCleanup(self.db.close)

    def create(self, job, notes):
        key = ("genie/" if notes else "forge/") + job
        event_job = ("delivery/" if notes else "") + job
        spec = {"request":"private-canary"} if notes else {"width":800,"height":800,"format":"PNG"}
        self.db.db.execute("BEGIN IMMEDIATE")
        self.db.commit_in_txn(key, create=True, job_id=event_job, event_id=job+".first",
                              event_type="submitted", fence=None,
                              mutate=lambda r:r.update(job=job,state="QUEUED",spec=spec))
        self.db.db.execute("COMMIT")
        return key, event_job

    def test_reconnect_and_redaction(self):
        for job in ("wo-" + "1"*16, "2"*32):
            key, event_job = self.create(job, job.startswith("wo-"))
            def connect():
                return bind(self.db, "c"*32, job, lambda: True)
            first = connect()()
            self.assertNotIn("private-canary", json.dumps(first))
            self.db.commit_record(key, fence=None, event_id=job+".next", event_type="progress",
                                  job_id=event_job, mutate=lambda r:r.update(state="HELD"))
            before = self.db.db.total_changes
            second = connect()(first["cursor"])
            self.assertEqual(first["thread"], second["thread"])
            self.assertEqual(second["diff"], {"state":["QUEUED", "HELD"]})
            self.assertEqual(second["actions"], [])
            self.assertEqual(second["approval"], "required")
            self.assertEqual(connect()(second["cursor"])["diff"], {})
            self.assertEqual(self.db.db.total_changes, before)
            self.assertEqual(self.db.project_job(event_job)["typed_events"], 2)

    def test_denied_session_and_torn_history(self):
        job = "3"*32
        key, _ = self.create(job, False)
        for active, cursor in ((False, 0), (True, 100), (True, True)):
            with self.assertRaises(ValueError):
                bind(self.db, "a"*32, job, lambda: active)(cursor)
        self.db.set(key, dict(self.db.get(key), state="ACCEPTED"))
        with self.assertRaises(ValueError):
            bind(self.db, "a"*32, job, lambda: True)()


if __name__ == "__main__":
    unittest.main()
