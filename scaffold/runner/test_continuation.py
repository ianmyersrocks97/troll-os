"""Fault injection only. Real Store, SQLite, verifier, filesystem and subprocess exit.
The generated model response, resource samples, clock and authorization providers are fixtures.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import continuation as c
q = c.query
SAMPLE = dict(ram_free=4<<30, disk=8<<30, vram_free=250, cpu=10, gpu=1, incumbent=True, service=True)


def simulated(wid, report):
    path = q.safe_work(wid)
    path.mkdir(parents=True, exist_ok=True)
    for i, rows in enumerate(q.ROWS):
        q.data(path / f"{i}.db", rows)
    sql = {"total": "SUM", "lowest": "MIN", "highest": "MAX"}[report]
    effect = path / "effects.log"
    with effect.open("a") as log:
        log.write(f"{wid} execute 01\n")
    rec = dict(work_id=wid, dbos_workflow_id=wid, status="PASS",
               input_digest=hashlib.sha256((q.packet(report)+"\0"+q.digest(path/"0.db")).encode()).hexdigest(),
               usage=dict(paid_usd=0, input_tokens=13, output_tokens=7, total_tokens=20,
                          cached_input_tokens=5, reasoning_output_tokens=3),
               verdict=dict(passed=True, sql=f"SELECT {sql}(qty) FROM bins"),
               routes_used=[dict(model="incumbent", url=q.GATEWAY, served_by=q.MODEL, run_id=wid,
                                 served_by_deployment=q.DEPLOYMENT, kind="gateway", finish_reason="stop",
                                 served_by_api_base="http://127.0.0.1:1234/v1")])
    outfile = path/"receipts"/(wid+".json")
    c.receipt_effect.write_once(outfile, rec)
    where = path/"executor"/wid
    (where/"best").mkdir(parents=True)
    (where/"best/receipt.json").write_bytes(outfile.read_bytes())
    (where/"state.json").write_text(json.dumps(dict(bridge_mode="executor-functions")))
    return 0


def crash(root):
    q.STATE = root
    d = c.Driver(root)
    def stop(wid, report):
        simulated(wid, report)
        os._exit(73)
    with patch.object(c, "run_worker", stop), patch.object(c, "resources", return_value=SAMPLE):
        d.wake()


class Recovery(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name).resolve()
        self.enterContext(patch.object(q, "STATE", self.root))
        self.resources = self.enterContext(patch.object(c, "resources", return_value=SAMPLE))
        self.worker = self.enterContext(patch.object(c, "run_worker", side_effect=simulated))
        self.driver()

    def driver(self, cap=None):
        self.d = c.Driver(self.root, cap)
        self.s = self.d.s
        self.addCleanup(self.s.close)

    def test_parent_changes(self):
        before = c.base()
        j = self.d.add("changing", "total")
        after = dict(before, head="new", parent_files="different")
        def during(wid, report):
            code = simulated(wid, report)
            drift.return_value = after
            self.d.add("other", "lowest")
            return code
        with patch.object(c, "base", return_value=before) as drift:
            self.worker.side_effect = during
            self.d.wake()
            self.assertEqual(self.s.get_job(j)["result"]["reason"], "STALE")
            self.worker.side_effect = simulated
            self.d.wake()
            self.assertEqual(self.s.jobs()[1]["state"], "PROMOTED")
            drift.return_value = dict(after, head="unrelated")
            self.assertTrue(self.d.intact(self.s.jobs()[1]))

    def test_exhausted_context_and_expired_lease(self):
        j = self.d.add("rotate", "lowest")
        old = self.s.claim("old", j)
        self.d.checkpoint(old, history=[dict(debit=8192, pending=False, attempt=1)],
                          attempt=1, context_used=8192, context={"number": 1},
                          lease={"expires": time.time()-5})
        self.s.close()
        self.driver()
        self.d.wake()
        current = self.s.get_job(j)
        self.assertEqual(current["state"], "PROMOTED")
        self.assertEqual(self.d.debit(), 8212)
        self.assertEqual(self.d.meta(current)["context"]["number"], 2)
        self.assertEqual(self.d.meta(current)["context"]["previous_used"], 8192)
        with self.assertRaises(PermissionError):
            self.d.checkpoint(old, forged=True)
        self.assertEqual(self.worker.call_count, 1)

    def test_finite_and_amended_budget(self):
        self.s.set("budget", {"ceiling": 120000, "remaining": 0})
        j = self.d.add("unlimited", "highest")
        self.d.checkpoint(self.s.get_job(j), history=[dict(pending=False, debit=1550539)])
        self.d.wake()
        self.assertEqual(self.d.debit(), 1550559)
        self.assertEqual(self.s.get_job(j)["state"], "PROMOTED")
        sub = self.root / "capped"
        with patch.object(q, "STATE", sub):
            limited = c.Driver(sub, 8192)
            limited.add("first", "total")
            limited.add("next", "highest")
            limited.wake()
            self.assertEqual(limited.debit(), 20)
            self.assertEqual(limited.s.jobs()[1]["result"]["reason"], "finite cap")
            limited.s.close()
            limited = c.Driver(sub)
            self.assertEqual(limited.p["max_total_tokens"], 8192)
            self.assertEqual(limited.wake()["claims"], 0)
            limited.s.close()
        self.assertEqual(self.worker.call_count, 2)

    def test_reviewer_unavailable(self):
        def offline():
            raise ConnectionError
        response = dict(reviewer="grok", status="PASS", binding="a")
        trusted = {"grok": c.binding(response)}
        gate = lambda name, available: c.review_gate(self.s, name, "openai", "a", available, trusted)
        self.assertEqual(gate("r", {"claude": offline})["status"], "BLOCKED")
        self.s.close()
        self.driver()
        self.assertEqual(self.s.get("hx/review/r")["tried"], ["claude"])
        self.d.add("other", "highest")
        self.d.wake()
        self.assertEqual(self.s.jobs()[0]["state"], "PROMOTED")
        self.assertEqual(gate("r", {"grok": lambda: response})["status"], "PASS")
        self.assertEqual(gate("r", {})["tried"], ["claude", "grok"])
        self.assertEqual(gate("wrong", {"claude": lambda: response})["status"], "FAIL")
        self.assertEqual(gate("wrong", {"grok": lambda: response})["status"], "FAIL")

    def test_process_restart_after_effect(self):
        j = self.d.add("receipt", "highest")
        self.d.add("later", "total", ["receipt"])
        p = subprocess.run([sys.executable, "-IB", __file__, "crash", str(self.root)], timeout=60)
        self.assertEqual(p.returncode, 73)
        self.assertEqual(self.s.get_job(j)["state"], "RUNNING")
        self.assertIn(j, self.d.wake()["reclaimed"])
        self.assertEqual([job["state"] for job in self.s.jobs()], ["PROMOTED", "PROMOTED"])
        self.assertEqual(self.worker.call_count, 1)
        self.assertEqual(self.d.debit(), 40)
        self.assertEqual(len((self.root/"runs/HX-LAB-receipt-1/effects.log").read_text().splitlines()), 1)
        self.assertEqual(self.d.wake()["claims"], 0)

    def test_deterministic_and_transient(self):
        j = self.d.add("fail", "highest")
        self.worker.side_effect = ValueError("deterministic")
        self.d.wake()
        self.assertEqual(self.s.get_job(j)["result"]["reason"], "deterministic")
        self.assertEqual(self.d.wake()["claims"], 0)
        k = self.d.add("transient", "lowest")
        self.worker.side_effect = ConnectionError
        self.d.wake()
        self.assertEqual(self.s.get_job(k)["state"], "RETRY_READY")
        self.assertEqual(self.d.wake()["claims"], 0)
        for _ in range(2):
            self.d.checkpoint(self.s.get_job(k), next_eligible=0)
            self.d.wake()
        self.assertEqual(self.s.get_job(k)["state"], "BLOCKED")
        self.assertEqual(self.d.meta(self.s.get_job(k))["attempt"], 3)
        self.assertEqual(self.worker.call_count, 4)

    def test_resource_contention(self):
        self.d.add("limited", "lowest")
        for key in ("ram_free", "disk", "vram_free", "gpu", "cpu", "incumbent", "service"):
            self.resources.return_value = {**SAMPLE, key: 99 if key in ("gpu", "cpu") else 0}
            self.assertEqual(self.d.wake()["claims"], 0)
        self.worker.assert_not_called()
        self.resources.return_value = SAMPLE
        self.d.wake()
        self.assertEqual(self.worker.call_count, 1)

    def test_authority_and_stale_evidence(self):
        ref = dict(reviewer="claude", status="PASS", binding="hash")
        for author, key, trusted in (("anthropic","hash", {"claude":c.binding(ref)}),
                                     ("openai","stale", {"claude":c.binding(ref)}),
                                     ("openai","hash", {})):
            self.assertFalse(c.independent(ref, key, author, trusted))
        for key, value in (("target","production"), ("paid_usd",1), ("paid_usd",None), ("report","shell")):
            jid = self.d.add("deny-"+str(len(self.s.jobs())), "total")
            spec = self.s.get_job(jid)["spec"]
            spec[key] = value
            self.s.db.execute("UPDATE jobs SET spec=? WHERE id=?", (json.dumps(spec), jid))
        self.d.wake()
        self.assertTrue(all(j["state"] == "BLOCKED" for j in self.s.jobs()))
        self.worker.assert_not_called()
        self.d.add("ok", "total")
        self.d.wake()
        rp = self.root / "runs/HX-LAB-ok-1/receipts/HX-LAB-ok-1.json"
        rp.write_text("{}")
        self.d.add("child", "total", ["ok"])
        self.assertEqual(self.d.wake()["claims"], 0)
        self.assertEqual(self.d.export()["jobs"][-2]["status"], "STALE")
        self.assertEqual(self.worker.call_count, 1)

    def test_idle_queue_and_wake(self):
        self.assertEqual(self.d.wake()["claims"], 0)
        self.resources.assert_not_called()
        self.d.add("wake", "total")
        self.assertEqual(self.d.wake()["claims"], 1)
        self.d.add("wake", "total")
        self.assertEqual(self.d.wake()["claims"], 0)
        self.assertEqual(self.worker.call_count, 1)
        self.assertEqual(self.resources.call_count, 1)


if __name__ == "__main__":
    if sys.argv[1:2] == ["crash"]:
        crash(Path(sys.argv[2]))
    else:
        unittest.main(verbosity=2)
