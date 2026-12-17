"""Offline authority tests. Only inert redacted fixtures and a synthetic fixed host."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if __name__ == "__main__":
    os.environ.update(TOKENIZERS_PARALLELISM="false", RAYON_NUM_THREADS="1", OMP_NUM_THREADS="1")

import ops
from ops import g1_publication_authority as auth
from ops.g1_publication_trial import adapter, test_adapter as sample
from ops.g1_successor import driver
from ops.model_publication import contracts as c, ledger

DAY, ENDPOINT, RELEASE = sample.DAY, sample.ENDPOINT, sample.RELEASE
BAD = "0"*64
CLEAN = dict(started=True, exit=1, tree_gone=True, port_closed=True,
             scratch_removed=True, key_in_files=False)


class Host:
    """No dispatcher, sockets, executable, weights, or real review."""
    def __init__(self, mode="complete", recipe=sample.HARBOR, model="nanbeige"):
        self.now = time.monotonic_ns()
        self.day, self.allowed, self.on_check = DAY, True, None
        self.approval = dict(mode=mode, review_sha256=RELEASE["evidence_sha256"],
                             base=RELEASE["base"], source_sha256=c.sha(b"test sources"))
        self.guard = self.check
        self.inputs = {}
        if mode == "complete":
            self.approval.update(recipe=recipe, model=model, rehearsal_sha256=RELEASE["rehearsal_sha256"])
            self.audit = sample.audited(recipe)
            self.source = adapter.TypedSource(self.audit["job"], recipe, self.read)
            self.binding = c.bind(self.audit["job"], recipe, self.source(self.audit["job"]))
            self.inputs.update(binding=self.binding, audit_sha256=self.source.sha256, release=deepcopy(RELEASE))

    def read(self, job):
        c.need(job == self.audit["job"], "foreign audit")
        return deepcopy(self.audit)

    def check(self):
        if self.on_check:
            self.on_check()
        return self.allowed

    @contextmanager
    def installed(self):
        host = ModuleType("ops.g1_publication_host")
        host.attested = lambda approval, guard: approval is self.approval and guard is self.guard
        clock = SimpleNamespace(monotonic_ns=lambda: self.now)
        with patch.dict(sys.modules, {"ops.g1_publication_host": host}), \
             patch.object(ops, "g1_publication_host", host, create=True), \
             patch.object(auth, "_day", lambda: self.day), patch.object(auth, "time", clock):
            yield

    @contextmanager
    def session(self):
        with self.installed(), auth.session(self.approval, self.guard, **self.inputs) as live:
            yield live

    def invoke(self):
        b = self.binding
        return dict(mode="complete", endpoint=ENDPOINT, model=self.approval["model"], day=DAY.isoformat(),
                    recipe=b.recipe, job=b.job, binding_sha256=b.sha256, request_id=b.request_id,
                    audit_sha256=self.source.sha256, release=deepcopy(RELEASE))

    def route(self):
        return c.Route(**c.route_inputs(self.binding, self.approval["model"], sample.WORKER,
                                        c.sha(b"fake final decision"), DAY))

    def store(self, live, folder):
        source = adapter.TypedSource(self.binding.job, self.binding.recipe, self.read,
                                     expected_sha256=self.source.sha256)
        return ledger.Ledger(folder, reopen=source, authority=live.authority, fence=live.fence)

    def bind_negative_fixture(self, live):
        # Shape-only fixture strictly for rejected transitions. A successful
        # publication below always uses a real Trial and the full adapter.
        t = object.__new__(adapter.Trial)
        t._binding, t._day, t._endpoint = self.binding, DAY, ENDPOINT
        t._model, t._endorse = self.approval["model"], live.endorse
        t._manifest = dict(mode="complete", model_sha256=c.MODELS[t._model], release=deepcopy(RELEASE))
        return t


def ready(live):
    scope = dict(mode=live.mode)
    driver._validate(live.lease, "start", scope)
    driver._validate(live.lease, "ready", scope | dict(endpoint=ENDPOINT))


def prepared(h, live):
    ready(live)
    t = h.bind_negative_fixture(live)
    live.bind(t)
    invoke = h.invoke()
    driver._validate(live.lease, "invoke", invoke)
    return invoke | dict(manifest_sha256=c.digest(t._manifest), decision_sha256=c.sha(b"fake first decision"))


class TestAuthority(unittest.TestCase):
    def setUp(self):
        self.assertFalse(auth.ACTIVE)
        self.addCleanup(self.assertFalse, auth.ACTIVE)

    def test_exact_host_objects_required(self):
        h = Host("rehearse")
        with h.installed():
            for approval, guard in ((deepcopy(h.approval), h.guard), (h.approval, h.check),
                                    (h.approval, lambda: True)):
                with self.assertRaisesRegex(ValueError, "unreviewed host"), auth.session(approval, guard):
                    self.fail("counterfeit host accepted")
        for handle in (auth.Lease(), None, {}, True):
            with self.assertRaisesRegex(ValueError, "unissued"):
                auth.validate(handle, "start", {"mode": "rehearse"})

    def test_rehearsal_full_lifecycle_no_publication_rights(self):
        h = Host("rehearse")
        with h.session() as live:
            self.assertEqual(live.deadline, h.now + 1200 * 10**9)
            with self.assertRaisesRegex(ValueError, "only one"), auth.session(h.approval, h.guard):
                self.fail("second live lease")
            ready(live)
            scope = dict(mode="rehearse", endpoint=ENDPOINT)
            driver._validate(live.lease, "rehearse", scope)
            driver._validate(live.lease, "finished", scope)
            for action in ("stage", "deliver", "read", "withdraw"):
                with self.assertRaises(ValueError):
                    live.authority(action, None)
            result = live.result()
            self.assertFalse(result["erased"])
            self.assertEqual(result["scope_sha256"], c.digest(scope))
            self.assertEqual([x[0] for x in result["steps"]], ["start", "ready", "rehearse", "finished"])
            result["steps"].clear()
            self.assertEqual(len(live.result()["steps"]), 4)
        self.assertTrue(live.closed)
        with self.assertRaisesRegex(ValueError, "unissued"):
            auth.validate(live.lease, "start", dict(mode="rehearse"))

    def test_approval_fields_release_and_wrong_job(self):
        h = Host()
        for key, value in (("base", "a"*41), ("recipe", sample.ORCHARD), ("model", "alternate"),
                           ("rehearsal_sha256", BAD), ("review_sha256", BAD), ("source_sha256", "xyz"),
                           ("callback", "client")):
            with self.subTest(key=key), patch.dict(h.approval, {key: value}), \
                 self.assertRaises(ValueError), h.session():
                self.fail("malformed approval accepted")
        for key, value in (("binding", replace(h.binding, job="bad")),
                           ("release", RELEASE | {"base": "b"*40}), ("audit_sha256", "bad")):
            with self.subTest(key=key), patch.dict(h.inputs, {key: value}), \
                 self.assertRaises(ValueError), h.session():
                self.fail("malformed claims accepted")
        rehearsal = Host("rehearse")
        rehearsal.inputs["binding"] = h.binding
        with self.assertRaisesRegex(ValueError, "carried authority"), rehearsal.session():
            self.fail("rehearsal accepted Notes binding")

    def test_aborted_and_out_of_sequence_burn_lease(self):
        h = Host("rehearse")
        with self.assertRaisesRegex(ValueError, "incomplete"), h.session():
            pass
        bad = [("ready", {"mode": "rehearse"}), ("start", {"mode": "complete"}),
               ("start", {"mode": "rehearse", "grant": True}), (1, {})]
        for phase, scope in bad:
            with self.subTest(phase=phase), self.assertRaises(ValueError), h.session() as live:
                try:
                    auth.validate(live.lease, phase, scope)
                finally:
                    self.assertTrue(live.closed)
        with self.assertRaisesRegex(ValueError, "sequence"), h.session() as live:
            ready(live)
            auth.validate(live.lease, "ready", dict(mode="rehearse", endpoint=ENDPOINT))

    def test_nonlocal_and_malformed_endpoints(self):
        for endpoint in ("http://localhost:4011/v1", "http://127.0.0.1:4100/v1",
                         "http://127.0.0.1:4097/v1/", "https://127.0.0.1:4097/v1", 4097):
            with self.subTest(endpoint=endpoint), self.assertRaisesRegex(ValueError, "gateway"), \
                 Host("rehearse").session() as live:
                auth.validate(live.lease, "start", {"mode": "rehearse"})
                auth.validate(live.lease, "ready", {"mode": "rehearse", "endpoint": endpoint})

    def test_expiry_rollover_and_guard_failure_are_irreversible(self):
        for fault in ("start", "expiry", "rollover", "exception", "revoked", "truthy"):
            h = Host("rehearse")
            with self.subTest(fault=fault), self.assertRaisesRegex(ValueError, "revoked"), h.session() as live:
                ready(live)
                if fault == "start":
                    h.now = live.deadline
                elif fault == "expiry":
                    h.on_check = lambda: setattr(h, "now", live.deadline)
                elif fault == "rollover":
                    h.on_check = lambda: setattr(h, "day", DAY + timedelta(days=1))
                elif fault == "exception":
                    h.on_check = lambda: c.need(False, "exception")
                else:
                    h.allowed = 1 if fault == "truthy" else False
                with self.assertRaises(ValueError):
                    live.result()
                self.assertTrue(live.closed)
                h.now, h.day, h.allowed, h.on_check = live.deadline - 1, DAY, True, None
                auth.validate(live.lease, "rehearse", dict(mode="rehearse", endpoint=ENDPOINT))

    def test_wrong_trial_and_invocation(self):
        h = Host()
        with self.assertRaisesRegex(ValueError, "unbound trial"), h.session() as live:
            ready(live)
            for key, value in (("_binding", replace(h.binding, job=sample.JOBS[sample.ORCHARD])),
                               ("_day", DAY + timedelta(days=1)), ("_model", "incumbent"),
                               ("_endpoint", "http://127.0.0.1:4080/v1"), ("_endorse", lambda: True)):
                wrong = h.bind_negative_fixture(live)
                setattr(wrong, key, value)
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, "unapproved"):
                    live.bind(wrong)
            wrong = h.bind_negative_fixture(live)
            wrong._manifest["release"]["base"] = "b"*40
            with self.assertRaisesRegex(ValueError, "scope"):
                live.bind(wrong)
            auth.validate(live.lease, "invoke", h.invoke())
        for key, value in (("binding_sha256", BAD), ("request_id", BAD), ("job", sample.JOBS[sample.ORCHARD]),
                           ("recipe", sample.ORCHARD), ("model", "incumbent"), ("audit_sha256", BAD),
                           ("release", RELEASE | {"evidence_sha256": BAD})):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "scope"), h.session() as live:
                ready(live)
                live.bind(h.bind_negative_fixture(live))
                with self.assertRaisesRegex(ValueError, "unapproved"):
                    live.bind(h.bind_negative_fixture(live))
                auth.validate(live.lease, "invoke", h.invoke() | {key: value})

    def test_foreign_worker_and_wrong_launch(self):
        h = Host()
        route = h.route()
        with ThreadPoolExecutor(max_workers=1) as worker, ThreadPoolExecutor(max_workers=1) as foreign:
            with self.assertRaisesRegex(ValueError, "foreign controller"), h.session() as live:
                worker.submit(auth.validate, live.lease, "start", dict(mode="complete")).result()
            with self.assertRaisesRegex(ValueError, "controller thread"), h.session() as live:
                auth.validate(live.lease, "grant", prepared(h, live))
            for key, value in (("decision_sha256", 1), ("manifest_sha256", BAD), ("extra", False)):
                with self.subTest(key=key), self.assertRaises(ValueError), h.session() as live:
                    worker.submit(auth.validate, live.lease, "grant", prepared(h, live) | {key: value}).result()
            for fault in ("missing", "other_thread", "wrong_worker", "wrong_decision", "replay"):
                with self.subTest(fault=fault), self.assertRaises(ValueError), h.session() as live:
                    grant = prepared(h, live)
                    worker.submit(auth.validate, live.lease, "grant", grant).result()
                    with self.assertRaisesRegex(ValueError, "wrong launch"):
                        live.endorse(h.binding, route)
                    with self.assertRaisesRegex(ValueError, "wrong launch"):
                        worker.submit(live.endorse, h.binding, replace(route, prompt_sha256=BAD)).result()
                    if fault != "missing":
                        worker.submit(live.endorse, h.binding, route).result()
                        with self.assertRaisesRegex(ValueError, "wrong launch"):
                            worker.submit(live.endorse, h.binding, route).result()
                    launch = grant | dict(worker_sha256=route.worker_sha256,
                                          launch_decision_sha256=route.decision_sha256)
                    if fault == "wrong_worker":
                        launch["worker_sha256"] = BAD
                    elif fault == "wrong_decision":
                        launch["launch_decision_sha256"] = BAD
                    elif fault == "replay":
                        worker.submit(auth.validate, live.lease, "launch", launch).result()
                    pool = foreign if fault == "other_thread" else worker
                    try:
                        pool.submit(auth.validate, live.lease, "launch", launch).result()
                    finally:
                        self.assertTrue(live.closed)

    def folder(self):
        folder = Path(tempfile.mkdtemp(prefix="g1pub-test-", dir=ledger.SCRATCH))

        def clean():
            c.need(folder.parent == ledger.SCRATCH and folder.resolve(strict=True) == folder
                   and folder.name.startswith("g1pub-test-"), "outside test root")
            for name in (ledger.DATABASE, ledger.DATABASE+"-journal"):
                (folder/name).unlink(missing_ok=True)
            folder.rmdir()
        self.addCleanup(clean)
        return folder

    def drive(self, h, live, folder):
        """Use the successor's real validation entry. The driver never binds a socket."""
        ready(live)
        t = adapter.Trial(h.store(live, folder), h.binding.job, h.binding.recipe,
                          model=h.approval["model"], day=DAY, endpoint=ENDPOINT,
                          release=RELEASE, endorse=live.endorse)
        live.bind(t)
        gateway = sample.FakeGateway(h.approval["model"], h.binding.recipe, t.binding)
        trace = gateway.trace

        def invoke(observer):
            scope = h.invoke()
            driver._validate(live.lease, "invoke", scope)
            grant = scope | dict(manifest_sha256=trace["artifacts_sha256"],
                                 decision_sha256=trace["decision_sha256"])
            launch = grant | dict(worker_sha256=trace["worker_sha256"],
                                  launch_decision_sha256=trace["launch_decision_sha256"])

            def run_endpoint():
                driver._validate(live.lease, "grant", grant)
                response = gateway(observer)
                driver._validate(live.lease, "launch", launch)
                with self.assertRaisesRegex(ValueError, "staging"):
                    live.authority("stage", h.binding)
                return response
            with ThreadPoolExecutor(max_workers=1) as worker:
                response = worker.submit(run_endpoint).result()
            driver._validate(live.lease, "finished", launch)
            return response

        return t.stage(invoke), trace

    def test_real_trial_and_ledger_behind_cleanup_gate(self):
        h = Host(recipe=sample.ORCHARD)
        folder = self.folder()
        job = h.binding.job
        with h.session() as live:
            self.assertEqual(live.deadline, h.now + 1800 * 10**9)
            stage, trace = self.drive(h, live, folder)
            self.assertEqual([s[0] for s in live.steps], ["start", "ready", "invoke", "grant", "launch", "finished"])
            self.assertIsNot(live.owner, live.endpoint_worker)
            store = h.store(live, folder)
            with self.assertRaisesRegex(ValueError, "not delivered"):
                store.reopen(job)
            with self.assertRaisesRegex(ValueError, "no live"):
                store.deliver(job)
            with self.assertRaisesRegex(ValueError, "wrong job"), live.fence(sample.JOBS[sample.HARBOR]):
                self.fail("foreign fence")
            with self.assertRaisesRegex(ValueError, "unbound"):
                live.authority("stage", replace(h.binding, job=sample.JOBS[sample.HARBOR]))
            for key, bad in (("tree_gone", False), ("port_closed", 1), ("scratch_removed", False),
                             ("key_in_files", True), ("key_in_files", 0)):
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, "teardown"):
                    live.allow_delivery(stage, trace, CLEAN | {key: bad})
            for key, bad in [(k, BAD) for k in stage if k.endswith("_sha256") and k != "stage_sha256"] + [
                    ("stage_sha256", "invalid"), ("permanent_activation", 0),
                    ("production_admission", "PASS"), ("release_gate", "PASS")]:
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, "stage identity"):
                    live.allow_delivery(stage | {key: bad}, trace, CLEAN)
            with self.assertRaisesRegex(ValueError, "stage identity"):
                live.allow_delivery(stage, trace | {"request_id": BAD}, CLEAN)
            self.assertIsNone(live.visible)
            with self.assertRaisesRegex(ValueError, "permission transition"):
                live.next_permission("read")
            live.allow_delivery(stage, trace, CLEAN)
            with self.assertRaisesRegex(ValueError, "stage identity"):
                live.allow_delivery(stage, trace, CLEAN)
            with self.assertRaisesRegex(ValueError, "superseded"):
                adapter.deliver(store, job, BAD)
            delivered = adapter.deliver(store, job, stage["stage_sha256"])
            self.assertTrue(delivered.new_delivery)
            receipt = json.loads(delivered.receipt)
            self.assertEqual(receipt["consent_sha256"], live.consent)
            self.assertEqual(receipt["decision_sha256"], stage["launch_decision_sha256"])
            self.assertEqual(receipt["stage_permit_sha256"], stage["stage_permit_sha256"])
            self.assertEqual(receipt["artifact_sha256"], delivered.artifact_sha256)
            duplicate = adapter.deliver(h.store(live, folder), job, stage["stage_sha256"])
            self.assertFalse(duplicate.new_delivery)
            self.assertEqual(duplicate.receipt, delivered.receipt)
            with self.assertRaisesRegex(ValueError, "no live"):
                store.reopen(job)
            with self.assertRaisesRegex(ValueError, "permission transition"):
                live.next_permission("withdraw")
            live.next_permission("read")
            restored = h.store(live, folder).reopen(job)
            self.assertEqual(restored.markdown, delivered.markdown)
            self.assertEqual(restored.receipt, delivered.receipt)
            self.assertFalse(restored.new_delivery)
            with self.assertRaisesRegex(ValueError, "no live"):
                store.withdraw(job)
            live.next_permission("withdraw")
            self.assertTrue(h.store(live, folder).withdraw(job))
            self.assertFalse(store.withdraw(job))
            with closing(sqlite3.connect(store.db.as_uri()+"?mode=ro", uri=True)) as db:
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
                self.assertEqual(db.execute("SELECT state,body,markdown,receipt FROM publication").fetchall(),
                                 [("withdrawn", None, None, None)])
            with self.assertRaisesRegex(ValueError, "withdrawn"):
                store.reopen(job)
            with self.assertRaisesRegex(ValueError, "incomplete"):
                live.result()
            live.next_permission("erased")
            self.assertTrue(live.result()["erased"])
            for action in ("stage", "deliver", "read", "withdraw"):
                with self.assertRaises(ValueError):
                    live.authority(action, h.binding)
        self.assertTrue(live.closed)
        with self.assertRaisesRegex(ValueError, "revoked"):
            live.result()


    def test_transient_revocation_on_commit_rolls_back_delivery(self):
        h = Host(recipe=sample.ORCHARD)
        folder = self.folder()
        job = h.binding.job
        with self.assertRaisesRegex(ValueError, "revoked"), h.session() as live:
            stage, trace = self.drive(h, live, folder)
            store = h.store(live, folder)
            live.allow_delivery(stage, trace, CLEAN)
            checks = []

            def expire_after_fence():
                # Permit lookup, commit fence, then final lookup in the fence.
                checks.append(live.visible)
                if len(checks) == 3:
                    h.allowed = False

            h.on_check = expire_after_fence
            with self.assertRaisesRegex(ValueError, "revoked"):
                adapter.deliver(store, job, stage["stage_sha256"])
            self.assertEqual(checks, ["deliver"]*3)
            self.assertTrue(live.closed)
            with closing(sqlite3.connect(store.db.as_uri()+"?mode=ro", uri=True)) as db:
                self.assertEqual(db.execute("SELECT state,receipt FROM publication").fetchall(),
                                 [("staged", None)])
            h.on_check, h.allowed = None, True
            adapter.deliver(store, job, stage["stage_sha256"])


if __name__ == "__main__":
    unittest.main()
