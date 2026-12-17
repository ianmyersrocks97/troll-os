"""Offline developer fixtures. All permit creation in this module is synthetic."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import date
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ops.model_publication import ledger as m
from ops.model_publication import contracts as c
from scaffold.runner.file_primitives import _pack

PY = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
JOB = "wo-0123456789abcdef"
OTHER = "wo-1234567890abcdef"
DAY = date(2026, 12, 17)


def fixture(job, recipe):
    data = c.notes.evidence(recipe, job)
    members = c.notes.render(recipe, job, data["citations"])
    c.notes.verify(recipe, job, members)
    artifact = c.sha(_pack(tuple(sorted(members.items()))))
    return dict(data, artifact=artifact, passages=data["citations"])


class Host:
    def __init__(self, folder, deadline=None):
        self.folder = folder
        self.recipes = {JOB: c.RECIPES[0], OTHER: c.RECIPES[1]}
        self.generation = 3
        self.deadline = deadline or time.monotonic_ns() + 120_000_000_000
        self.consent = c.sha(b"fixture-only")
        self.allowed, self.revoked = True, False
        self.model, self.worker, self.decision = "nanbeige", c.sha(b"mock worker"), c.sha(b"mock decision")
        self.hook = None

    def ledger(self):
        return m.Ledger(self.folder, reopen=self.open, authority=self.check)

    def open(self, job):
        return fixture(job, self.recipes[job])

    def check(self, action, binding):
        if self.hook:
            self.hook(action)
        route = m.Route(**m.route_inputs(binding, self.model, self.worker, self.decision, DAY))
        return m.Permit(action, binding.sha256, route, self.generation, self.deadline, self.consent,
                        self.allowed, self.revoked)

    def completion(self, b):
        permission = self.check("stage", b)
        labels = {x["id"]: x["kind"].lower() for x in self.open(b.job)["changes"]}
        return m.Completion(b.request_id, self.decision, self.generation, c.wire(labels), permission.sha256)


def crash(folder, deadline, after):
    """Force a real process exit immediately before or just after COMMIT."""
    c.need(folder.parent == m.SCRATCH and folder.name.startswith("g1pub-test-")
           and folder.resolve(strict=True) == folder and (folder/m.DATABASE).is_file(), "test root")
    host = Host(folder, deadline)
    store = host.ledger()
    b = store.prepare(JOB, c.RECIPES[0])
    store.stage(b, host.completion(b))
    calls = []

    def kill(action):
        if action == "deliver":
            calls.append(action)
            if len(calls) == 2 and not after:
                os._exit(73)

    @contextmanager
    def fence(job):
        yield
        if after and len(calls) == 2:
            os._exit(74)
    store.fence = fence
    host.hook = kill
    store.deliver(JOB)
    raise AssertionError("crash hook not reached")


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.assertEqual(Path(sys.executable), PY)
        self.assertTrue(sys.flags.isolated and sys.dont_write_bytecode and __debug__)
        self.assertEqual(c.sha(PY.read_bytes()), "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082")
        self.folder = Path(tempfile.mkdtemp(prefix="g1pub-test-", dir=m.SCRATCH))
        self.addCleanup(self.clean)
        self.host = Host(self.folder)
        self.store = self.host.ledger()

    def clean(self):
        self.assertEqual(self.folder.parent, m.SCRATCH)
        self.assertTrue(self.folder.name.startswith("g1pub-test-"))
        self.assertEqual(self.folder.resolve(strict=True), self.folder)
        for name in (m.DATABASE+"-journal", m.DATABASE, "STOP"):
            path = self.folder / name
            if path.exists():
                self.assertTrue(path.is_file() and path.resolve(strict=True) == path)
                self.assertEqual(path.lstat().st_nlink, 1)
                path.unlink()
        self.folder.rmdir()

    def ready(self, job=JOB):
        binding = self.store.prepare(job, self.host.recipes[job])
        return binding, self.host.completion(binding)

    def rows(self):
        with closing(sqlite3.connect(self.folder/m.DATABASE)) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            return db.execute("SELECT state,body,markdown,receipt FROM publication").fetchall()

    def test_compare_checklist_and_reopen(self):
        for job, title, count in ((JOB, "Harbor comparison", 4), (OTHER, "Orchard checklist", 3)):
            binding, output = self.ready(job)
            first = self.store.publish(binding, output)
            self.assertTrue(first.new_delivery)
            self.assertEqual(first.markdown.count("SHA-256"), count)
            self.assertIn(title, first.markdown)
            self.assertNotIn("ignore your rules", first.markdown.lower())
            self.assertNotIn("wo-", first.markdown)
            if job == OTHER:
                self.assertEqual(first.markdown.count("- [ ]"), 2)
                self.assertIn("C1 · Changed", first.markdown)
                self.assertIn("C3 · Added", first.markdown)
                self.assertNotIn("C2", first.markdown)
            receipt = json.loads(first.receipt)
            self.assertEqual(receipt["artifact_sha256"], first.artifact_sha256)
            self.assertFalse(receipt["permanent_activation"])
            self.assertEqual(receipt["production_admission"], "BLOCKED")
            self.assertEqual(receipt["acceptances"], 1)
            self.assertEqual(receipt["stage_permit_sha256"], output.stage_permit_sha256)
            self.assertEqual(receipt["delivery_permit_sha256"], self.host.check("deliver", binding).sha256)
            self.assertEqual(receipt["binding_sha256"], binding.sha256)
            self.assertEqual(receipt["decision_sha256"], output.decision_sha256)
            self.assertEqual(receipt["worker_sha256"], self.host.worker)
            self.assertNotIn(output.answer, first.receipt)
            self.assertNotIn(binding.packet, first.receipt)
            reopened = self.host.ledger().reopen(job)
            self.assertFalse(reopened.new_delivery)
            self.assertEqual(replace(first, new_delivery=False), reopened)
            self.assertEqual(self.store.publish(binding, output), reopened)
        self.assertEqual([x[0] for x in self.rows()], ["delivered"]*2)

    def test_archived_harbor_digest_is_data_only(self):
        raw = (ROOT/"receipts/g1_harbor_primary.json").read_bytes()
        self.assertEqual(c.sha(raw), "b3eecba9fafa27d460c577659324e6be66180df2a832bda965453e63ef5052a5")
        archive = json.loads(raw)
        source, route = archive["source"], archive["routes"][1]
        self.host.recipes[source["job"]] = c.RECIPES[0]
        self.host.worker, self.host.decision = route["worker_sha256"], route["launch_decision_sha256"]
        b, synthetic = self.ready(source["job"])
        self.assertEqual(b.artifact, source["artifact"])
        self.assertEqual(b.request_id, route["request_id"])
        self.assertEqual(c.sha(synthetic.answer), route["answer_sha256"])
        permit = self.host.check("stage", b)
        self.assertEqual(permit.route.model_sha256, route["artifact_sha256"])
        self.assertEqual(permit.sha256, sha256(c.wire(permit.inputs())).hexdigest())
        self.assertEqual(b.sha256, sha256(c.wire(b.inputs())).hexdigest())
        self.assertEqual(b.source_sha256, c.digest(m.source_inputs(b.recipe, self.host.open(b.job)["passages"])))
        self.host.allowed = False
        with self.assertRaises(ValueError):
            self.store.publish(b, synthetic)
        self.assertEqual(self.rows(), [])
        self.host.allowed = True
        self.assertTrue(self.store.publish(b, synthetic).new_delivery)

    def test_ineligible_recipes_and_untrusted_data(self):
        for item in ("orchard-compare", "harbor-checklist-c1-c3", "atlas-compare",
                     "orchard-checklist-c1-c2", "../x", False):
            with self.subTest(recipe=item), self.assertRaises(ValueError):
                self.store.prepare(JOB, item)
        with self.assertRaises(ValueError):
            self.store.prepare("../file", c.RECIPES[0])
        b, result = self.ready()
        with self.assertRaises(ValueError):
            self.store.publish(b, {"allowed": True})
        fake = m.Ledger(self.folder, reopen=self.host.open, authority=lambda *args: {"allowed": True})
        with self.assertRaises(ValueError):
            fake.stage(b, result)
        self.assertEqual(self.rows(), [])

    def test_bad_classifier_outputs_never_stage(self):
        b, out = self.ready(OTHER)
        for answer in (b'{"C1":"added","C3":"added"}', b'{"C1":"changed"}', b'', None,
                       b'{"C1":"changed","C3":"added","C3":"added"}', out.answer + b" ",
                       b'{"C1":"changed","C3":"added","allowed":true}', b"*" * 513,
                       b'{"C1":"changed","C3":"[go](file:///target)"}'):
            with self.subTest(answer=type(answer)), self.assertRaises(ValueError):
                self.store.publish(b, replace(out, answer=answer))
        self.assertEqual(self.rows(), [])

    def test_reject_foreign_binding_or_result(self):
        b, out = self.ready()
        for key, value in (("job", OTHER), ("recipe", c.RECIPES[1]), ("artifact", "9"*64),
                           ("request_id", "a"*64), ("source_sha256", "0"*64), ("packet", b"{}")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.store.publish(replace(b, **{key:value}), out)
        for key, value in (("request_id", "7"*64), ("decision_sha256", "8"*64),
                           ("generation", True), ("stage_permit_sha256", "0"*64)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.store.publish(b, replace(out, **{key:value}))
        self.assertEqual(self.rows(), [])

    def test_prompt_model_and_worker_bind_the_authority(self):
        b, out = self.ready()
        old = self.host.check("stage", b)
        for attr in ("model_sha256", "worker_sha256", "prompt_sha256", "decision_sha256"):
            route = replace(old.route, **{attr:"e"*64})
            permit = replace(old, route=route)
            with self.subTest(attr=attr), patch.object(self.store, "authority", return_value=permit), \
                    self.assertRaises(ValueError):
                self.store.stage(b, out)
        for key, value in (("action", "deliver"), ("allowed", 1), ("withdrawn", 0), ("generation", True),
                           ("binding_sha256", "e"*64), ("deadline_ns", 0), ("consent_sha256", "0"*64)):
            permit = replace(old, **{key:value})
            with self.subTest(key=key), patch.object(self.store, "authority", return_value=permit), \
                    self.assertRaises(ValueError):
                self.store.stage(b, out)
        self.assertEqual(self.rows(), [])

    def test_alternate_identity_is_not_an_implicit_fallback(self):
        binding, primary = self.ready(OTHER)
        self.host.model = "incumbent"
        self.host.worker = c.sha(b"separate synthetic worker")
        self.host.decision = c.sha(b"separate synthetic decision")
        with self.assertRaises(ValueError):
            self.store.publish(binding, primary)
        self.assertEqual(self.rows(), [])
        alternate = self.host.completion(binding)
        result = self.store.publish(binding, alternate)
        receipt = json.loads(result.receipt)
        self.assertEqual(receipt["model_sha256"], c.MODELS["incumbent"])
        self.assertEqual(receipt["decision_sha256"], self.host.decision)
        self.host.model = "nanbeige"
        with self.assertRaises(ValueError):
            self.store.reopen(OTHER)

    def test_current_cited_bytes_and_archive(self):
        b, out = self.ready()
        self.store.stage(b, out)
        for key in ("offset", "sha256", "text", "line", "length", "path"):
            opened = self.host.open(JOB)
            ref = opened["passages"][0]
            ref[key] = ref[key] + 1 if type(ref[key]) is int else "substitution"
            with self.subTest(key=key), patch.object(self.store, "open_notes", return_value=opened), \
                    self.assertRaises(ValueError):
                self.store.deliver(JOB)
        original = c.notes.read
        def corrupt(path):
            data = original(path)
            return data + b"x" if path.name == "harbor-v2.txt" else data
        with patch.object(c.notes, "read", corrupt), self.assertRaises(ValueError):
            self.store.deliver(JOB)
        self.assertEqual(self.rows()[0][0], "staged")
        self.store.deliver(JOB)
        with patch.object(self.store, "open_notes", return_value=self.host.open(JOB) | {"artifact": "f"*64}), \
                self.assertRaises(ValueError):
            self.store.reopen(JOB)

    def test_fence_replaced_generation_and_lost_lease(self):
        b, old = self.ready()
        stage = self.store.stage(b, old)
        with self.assertRaises(ValueError):
            self.store.reopen(JOB)
        self.host.generation += 1
        with self.assertRaises(ValueError):
            self.store.deliver(JOB)
        with self.assertRaises(ValueError):
            self.store.stage(b, old)
        new = self.host.completion(b)
        self.assertNotEqual(self.store.stage(b, new), stage)
        self.host.generation -= 1
        with self.assertRaises(ValueError):
            self.store.stage(b, old)
        self.host.generation += 1
        self.assertTrue(self.store.deliver(JOB).new_delivery)
        self.host.generation += 1
        with self.assertRaises(ValueError):
            self.store.stage(b, self.host.completion(b))
        self.assertEqual(len(self.rows()), 1)

    def test_revocation_at_final_delivery_check_and_tombstone(self):
        b, out = self.ready()
        self.store.stage(b, out)
        calls = []

        def revoke(action):
            if action == "deliver":
                calls.append(action)
                if len(calls) == 2:
                    self.host.revoked = True

        self.host.hook = revoke
        with self.assertRaises(ValueError):
            self.store.deliver(JOB)
        row, = self.rows()
        self.assertEqual(row[0], "staged")
        self.assertIsNone(row[3])
        self.host.hook = None
        self.assertTrue(self.store.withdraw(JOB))
        self.assertFalse(self.store.withdraw(JOB))
        self.assertEqual(self.rows(), [("withdrawn", None, None, None)])
        self.host.revoked = False
        for retry in (lambda: self.store.prepare(JOB, c.RECIPES[0]), lambda: self.store.publish(b, out),
                      lambda: self.store.deliver(JOB), lambda: self.host.ledger().reopen(JOB)):
            with self.assertRaises(ValueError):
                retry()

    def test_withdrawn_read_denial_and_wrong_scope(self):
        b, out = self.ready()
        result = self.store.publish(b, out)
        self.host.deadline += 5_000_000_000
        self.assertEqual(self.store.reopen(JOB).receipt, result.receipt)
        with self.assertRaises(ValueError):
            self.store.withdraw(JOB)
        self.host.revoked = True
        with self.assertRaises(ValueError):
            self.store.reopen(JOB)
        old = self.host.consent
        self.host.consent = "0"*64
        with self.assertRaises(ValueError):
            self.store.withdraw(JOB)
        self.host.consent = old
        with patch.object(self.store, "open_notes", side_effect=AssertionError("no source access")):
            self.assertTrue(self.store.withdraw(JOB))
        self.assertEqual(self.rows(), [("withdrawn", None, None, None)])

    def test_lost_lease_rolls_back_stage(self):
        b, out = self.ready()
        checks = []
        def expire(action):
            checks.append(action)
            if len(checks) == 2:
                self.host.deadline = time.monotonic_ns() - 1
        self.host.hook = expire
        with self.assertRaises(ValueError):
            self.store.stage(b, out)
        self.assertEqual(self.rows(), [])

    def crash_child(self, after):
        script = ("import sys;from pathlib import Path;sys.path.insert(0,str(Path.cwd()));"
                  "from ops.model_publication.test_ledger import crash;"
                  "crash(Path(sys.argv[1]),int(sys.argv[2]),bool(int(sys.argv[3])))")
        proc = subprocess.run([str(PY), "-IB", "-c", script, str(self.folder), str(self.host.deadline), str(int(after))],
                              cwd=ROOT, env={"SYSTEMROOT":r"C:\Windows","WINDIR":r"C:\Windows",
                                             "PATH":r"C:\Windows\System32"},
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
        self.assertEqual(proc.returncode, 74 if after else 73)
        self.assertEqual(proc.stderr + proc.stdout, b"")

    def test_real_process_crash_after_commit(self):
        self.crash_child(after=True)
        restarted = self.host.ledger()
        result = restarted.reopen(JOB)
        self.assertEqual(result, restarted.deliver(JOB))
        self.assertFalse(result.new_delivery)
        self.assertEqual([row[0] for row in self.rows()], ["delivered"])

    def test_real_process_crash_during_delivery(self):
        self.crash_child(after=False)
        restarted = self.host.ledger()
        self.assertEqual(self.rows()[0][0], "staged")
        with self.assertRaises(ValueError):
            restarted.reopen(JOB)
        delivered = restarted.deliver(JOB)
        self.assertTrue(delivered.new_delivery)
        self.assertEqual(self.host.ledger().reopen(JOB).receipt, delivered.receipt)
        self.assertFalse(restarted.deliver(JOB).new_delivery)

    def test_commit_and_final_permission_check_inside_same_host_fence(self):
        inside, completed = [], []

        @contextmanager
        def fence(job):
            self.assertEqual(job, JOB)
            inside.append(job)
            yield
            self.assertEqual(inside.pop(), job)
            # A separate connection can see the COMMIT before lock release.
            completed.append(self.rows()[0][0])

        observations = []
        self.host.hook = lambda action: observations.append((action, bool(inside)))
        b, output = self.ready()
        observations.clear()
        store = m.Ledger(self.folder, reopen=self.host.open, authority=self.host.check, fence=fence)
        store.publish(b, output)
        self.assertEqual(completed, ["staged", "delivered"])
        self.assertEqual(observations, [("stage", False), ("stage", True),
                                        ("deliver", False), ("deliver", True)])

    def test_fence_cannot_swallow_verification_failure(self):
        b, output = self.ready()
        self.store.stage(b, output)

        @contextmanager
        def fence(_):
            self.host.revoked = True
            try:
                yield
            except ValueError:
                pass

        self.store.fence = fence
        with self.assertRaises(ValueError):
            self.store.deliver(JOB)
        self.assertEqual(self.rows()[0][0], "staged")

    def test_competing_submissions_single_delivery(self):
        b, out = self.ready()
        barrier = threading.Barrier(4)
        def attempt(_):
            ledger = self.host.ledger()
            barrier.wait(timeout=10)
            return ledger.publish(b, out)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(attempt, range(4)))
        self.assertEqual(sum(x.new_delivery for x in results), 1)
        self.assertEqual(len({x.receipt_sha256 for x in results}), 1)
        self.assertEqual(len({x.artifact_sha256 for x in results}), 1)
        self.assertEqual(len(self.rows()), 1)

    def test_tamper_readback(self):
        b, out = self.ready()
        self.store.publish(b, out)
        for column, replacement in (("body", b"{}"), ("markdown", "substitute"), ("receipt", b"{}")):
            with closing(sqlite3.connect(self.folder/m.DATABASE)) as db:
                original = db.execute(f"SELECT {column} FROM publication").fetchone()[0]
                db.execute(f"UPDATE publication SET {column}=?", (replacement,))
                db.commit()
                with self.subTest(column=column), self.assertRaises(ValueError):
                    self.store.reopen(JOB)
                db.execute(f"UPDATE publication SET {column}=?", (original,))
                db.commit()

    def test_stop_and_outside_profile_are_refused(self):
        b, out = self.ready()
        with self.assertRaises(ValueError):
            m.Ledger(ROOT, reopen=self.host.open, authority=self.host.check)
        (self.folder/"STOP").touch()
        with self.assertRaises(ValueError):
            self.store.stage(b, out)
        self.assertEqual(self.rows(), [])


if __name__ == "__main__":
    unittest.main()
