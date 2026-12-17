"""Fake in-process launches only. Read pinned fixture and tokenizer bytes, never GGUF."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from datetime import date
from functools import lru_cache
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ops.g1_publication_trial import adapter as a
from ops.model_publication import contracts as c, ledger
from scaffold.runner.file_primitives import _pack

DAY = date(2026, 12, 17)
HARBOR, ORCHARD = c.RECIPES
JOBS = {HARBOR: "wo-0123456789abcdef", ORCHARD: "wo-1234567890abcdef"}
PARENT = "wo-34567890abcdef01"
ENDPOINT = "http://127.0.0.1:4097/v1"
WORKER = c.sha(b"inert test worker")
RELEASE = dict(base="a"*40, evidence_sha256=c.sha(b"test evidence"),
               rehearsal_sha256=c.sha(b"test rehearsal"))
OTHER = "0"*64


def audited(recipe):
    job = JOBS[recipe]
    data = c.notes.evidence(recipe, job)
    files = c.notes.render(recipe, job, data["citations"])
    artifact = c.sha(_pack(tuple(sorted(files.items()))))
    opened = dict(data, artifact=artifact, passages=data["citations"])
    packet = c.journey.request(job, recipe, opened)
    proof = dict(job=job, artifact=artifact, model_calls=0, workflow=c.sha(b"test workflow"),
                 recoveries=1, dbos_steps=["rank", "rank", "seal", "deliver"], acceptances=1,
                 members={k: c.sha(v) for k, v in files.items()}, receipt_sha256=c.sha(b"test receipt"))
    return dict(job=job, state="ACCEPTED", pair=data["pair"], recipe=data["recipe"],
                selected=data["selected"], parent=PARENT if data["selected"] else None,
                question=c.notes.REQUEST if data["selected"] else c.notes.QUESTION,
                changes=data["changes"], attempts=2, report="inert/report.md", pdf="inert/report.pdf",
                verified=True, proof=proof, request_id=packet["request_id"], request_sha256=c.digest(packet))


def decision(name, b, count, artifact):
    # Synthetic answer to the pure HIVE policy request, no decision subprocess.
    _, route, payload = a.dispatch.routes._inputs(name, b.job, b.request_id, count, ENDPOINT, True, artifact)
    decision = dict(schema_version="hive-decision-gateway-v1", kind="MODEL_ROUTE",
                    outcome=route["alias"], evidence=[route["alias"]], policy_version=1,
                    reasons=["lowest estimated cost $0.000000 among 1 eligible"],
                    inputs_sha256=c.digest(dict(kind="MODEL_ROUTE", payload=payload)))
    return dict(**route, decision=decision, decision_sha256=c.digest(decision),
                binding=c.digest(route), permitted=True)


@lru_cache(4)
def token_data(name, binding):
    # Cache just the immutable tables on the fake gateway side, not in Trial.
    _, ids, paths, fingerprint, _ = a.dispatch.cpu.prepare(
        name, json.loads(binding.packet), binding.request_id, DAY)
    return tuple(ids), tuple(paths.items()), fingerprint.hex()


class FakeGateway:
    def __init__(self, name, recipe, binding, *, wrong=False):
        raw = (ROOT / "receipts/g1_orchard_failover.json").read_bytes().replace(b"\r\n", b"\n")
        c.need(c.sha(raw) == "5b77853f5b304b62043c5ad190837e2b7c8014f027aa72b171e8f92ef73805ed",
               "historical trace schema changed")
        # Use the real v2 transport shape as a schema fixture. Existing accepted
        # classifications and their route, timing, memory and worker are discarded.
        trace, = [r for r in json.loads(raw)["routes"] if r["model"] == name and r["model_loaded"]]
        del trace["classification"]
        inputs, choices, fingerprint = token_data(name, binding)
        labels = {row["id"]: row["kind"].lower() for row in c.notes.evidence(recipe, binding.job)["changes"]}
        if wrong:
            labels["C1"] = "removed" if labels["C1"] != "removed" else "added"
        self.answer = c.wire(labels)
        outputs, = [path for path, candidate in choices if candidate.encode("ascii") == self.answer]
        count, input_hash = len(inputs), c.digest(inputs)
        manifest = dict(mode="complete", model_sha256=c.MODELS[name], day=DAY.isoformat(),
                        candidates_sha256=fingerprint, release=deepcopy(RELEASE),
                        evidence_sha256=RELEASE["evidence_sha256"], native_input_sha256=input_hash,
                        tokenizer_sha256=c.gate.TOKENIZER[name][1])
        first = decision(name, binding, count, c.digest(manifest))
        envelope = dict(**manifest, worker_sha256=WORKER, decision_sha256=first["decision_sha256"])
        launch = decision(name, binding, count, c.digest(envelope))
        self.arguments = [name, json.loads(binding.packet), DAY, manifest, first, WORKER, launch]
        trace.update(manifest=deepcopy(manifest), request_id=binding.request_id, day=DAY.isoformat(),
                     token_count=count, input_tokens=count, input_sha256=input_hash, elapsed_s=1.125,
                     peak_bytes=1 << 30, output_tokens=len(outputs), output_sha256=c.digest(outputs),
                     candidates_sha256=fingerprint, classification_options=len(choices), worker_sha256=WORKER,
                     answer_sha256=c.sha(self.answer), decision_sha256=first["decision_sha256"],
                     artifacts_sha256=first["artifacts_sha256"], policy_sha256=first["policy_sha256"],
                     input_digest=first["binding"], launch_artifacts_sha256=launch["artifacts_sha256"],
                     launch_binding=launch["binding"], launch_decision_sha256=launch["decision_sha256"])
        self.trace = trace

    def __call__(self, observer):
        c.need(observer(*self.arguments) is True, "rejected")
        return self.trace, self.answer


class Host:
    """An in-memory test authority. No code under test issues a grant."""
    def __init__(self, folder, recipe=HARBOR):
        self.folder, self.recipe, self.job = folder, recipe, JOBS[recipe]
        self.audit = audited(recipe)
        self.source = a.TypedSource(self.job, recipe, self.read)
        self.routed = None
        self.lease = 1
        self.deadline = time.monotonic_ns() + 300_000_000_000
        self.revoked = False
        self.allowed = True
        self.fence = threading.RLock()
        self.actions = []

    def read(self, job):
        c.need(job == self.job, "unknown test job")
        return deepcopy(self.audit)

    def ledger(self):
        source = a.TypedSource(self.job, self.recipe, self.read, expected_sha256=self.source.sha256)
        return ledger.Ledger(self.folder, reopen=source, authority=self.authority,
                             fence=lambda job: self.fence)

    def authority(self, action, binding):
        self.actions.append(action)
        c.need(self.routed is not None and binding.job == self.job, "no current authority")
        return c.Permit(action, binding.sha256, self.routed, self.lease, self.deadline,
                        c.digest(["synthetic consent", self.source.sha256]), self.allowed, self.revoked)

    def endorse(self, binding, route):
        c.need(route.worker_sha256 == WORKER and self.routed is None, "untrusted or duplicate worker")
        self.routed = route
        return self.authority("stage", binding)

    def trial(self, model="nanbeige", *, wrong=False):
        trial = a.Trial(self.ledger(), self.job, self.recipe, model=model, day=DAY,
                        endpoint=ENDPOINT, release=RELEASE, endorse=self.endorse)
        return trial, FakeGateway(model, self.recipe, trial.binding, wrong=wrong)


class TestBroker(unittest.TestCase):
    def folder(self):
        path = Path(tempfile.mkdtemp(prefix="g1pub-test-", dir=ledger.SCRATCH))

        def discard():
            c.need(path.resolve(strict=True) == path and path.parent == ledger.SCRATCH
                   and path.name.startswith("g1pub-test-"), "test folder")
            for name in (ledger.DATABASE, ledger.DATABASE + "-journal", "STOP"):
                (path / name).unlink(missing_ok=True)
            path.rmdir()
        self.addCleanup(discard)
        return path

    def absent(self, host):
        with self.assertRaisesRegex(ValueError, "absent"):
            host.ledger().deliver(host.job)

    def test_both_recipes_both_routes_restart(self):
        for recipe in (HARBOR, ORCHARD):
            for model in c.MODELS:
                with self.subTest(recipe=recipe, model=model):
                    h = Host(self.folder(), recipe)
                    t, fake = h.trial(model)
                    original = t.packet
                    original["messages"].clear()
                    self.assertTrue(t.packet["messages"])
                    # Endpoint.run_once can run on a different thread.
                    with ThreadPoolExecutor(max_workers=1) as pool:
                        evidence = t.stage(lambda observe: pool.submit(fake, observe).result())
                    self.assertTrue(all(c.valid_hash(v) for k, v in evidence.items() if k not in c.HOLD))
                    self.assertEqual(evidence["trace_sha256"], c.digest(fake.trace))
                    self.assertEqual(evidence["answer_sha256"], c.sha(fake.answer))
                    self.assertEqual(evidence["worker_sha256"], WORKER)
                    self.assertEqual(evidence["model_sha256"], c.MODELS[model])
                    self.assertEqual(evidence["launch_decision_sha256"], h.routed.decision_sha256)
                    self.assertNotIn("deliver", h.actions)
                    with self.assertRaisesRegex(ValueError, "not delivered"):
                        h.ledger().reopen(h.job)
                    with self.assertRaisesRegex(ValueError, "superseded"):
                        a.deliver(h.ledger(), h.job, OTHER)
                    delivery = a.deliver(h.ledger(), h.job, evidence["stage_sha256"])
                    self.assertTrue(delivery.new_delivery)
                    self.assertFalse(t.deliver().new_delivery)
                    with self.assertRaisesRegex(ValueError, "single use"):
                        t.stage(fake)
                    read = h.ledger().reopen(h.job)
                    self.assertFalse(read.new_delivery)
                    self.assertEqual(read.receipt, delivery.receipt)
                    self.assertEqual(read.markdown, delivery.markdown)
                    receipt = json.loads(read.receipt)
                    self.assertEqual(receipt["decision_sha256"], evidence["launch_decision_sha256"])
                    for k in ("stage_sha256", "answer_sha256", "binding_sha256", "stage_permit_sha256",
                              "model_sha256", "worker_sha256", *c.HOLD):
                        self.assertEqual(receipt[k], evidence[k])
                    self.assertEqual(receipt["artifact_sha256"], delivery.artifact_sha256)
                    self.assertEqual(receipt["acceptances"], 1)
                    self.assertIn("C1", read.markdown)
                    self.assertIn("C3", read.markdown)
                    self.assertEqual("C2" in read.markdown, recipe == HARBOR)
                    self.assertEqual("- [ ]" in read.markdown, recipe == ORCHARD)

    def test_wrong_label_full_valid_candidate_and_hashes(self):
        for recipe in c.RECIPES:
            h = Host(self.folder(), recipe)
            t, fake = h.trial(wrong=True)
            with self.assertRaisesRegex(ValueError, "classif|incorrect|answer|verif|evidence|label"):
                t.stage(fake)
            self.assertIn("stage", h.actions)
            self.absent(h)

    def test_wrong_hash_no_persistence(self):
        h = Host(self.folder(), ORCHARD)
        t, fake = h.trial()
        fake.trace["output_sha256"] = OTHER
        with self.assertRaisesRegex(ValueError, "invoke evidence"):
            t.stage(fake)
        self.absent(h)

    def test_revoked_before_delivery_and_after_restart(self):
        h = Host(self.folder(), ORCHARD)
        t, fake = h.trial()
        staged = t.stage(fake)
        h.revoked = True
        with self.assertRaisesRegex(ValueError, "permission"):
            t.deliver()
        self.assertTrue(h.ledger().withdraw(h.job))
        h.revoked = False
        with self.assertRaisesRegex(ValueError, "withdrawn"):
            a.deliver(h.ledger(), h.job, staged["stage_sha256"])
        with self.assertRaisesRegex(ValueError, "withdrawn"):
            h.ledger().prepare(h.job, ORCHARD)


    def test_audit_job_recipe_parent_identity_and_citations(self):
        row = audited(ORCHARD)
        job = JOBS[ORCHARD]
        source = a.TypedSource(job, ORCHARD, lambda _: row)
        self.assertEqual(source(job)["selected"], ["C1", "C3"])
        for field, bad in (("parent", job), ("selected", ["C1", "C2"]), ("verified", 1),
                           ("attempts", True), ("state", "STAGED"), ("request_sha256", OTHER),
                           ("request_id", OTHER), ("job", JOBS[HARBOR]), ("extra", {})):
            with self.subTest(field=field), self.assertRaises(ValueError):
                a.typed_open(job, ORCHARD, row | {field: bad})
        for field, bad in (("members", {}), ("recoveries", 2), ("acceptances", True),
                           ("dbos_steps", ["deliver"]), ("artifact", OTHER), ("model_calls", 1)):
            forged = row | {"proof": row["proof"] | {field: bad}}
            with self.subTest(field=field), self.assertRaises(ValueError):
                a.typed_open(job, ORCHARD, forged)
        modified = deepcopy(row)
        modified["changes"][0]["before"]["offset"] += 1
        with self.assertRaises(ValueError):
            a.typed_open(job, ORCHARD, modified)
        for replacement in ({"parent": JOBS[HARBOR]}, {"proof": row["proof"] | {"receipt_sha256": OTHER}},
                            {"proof": row["proof"] | {"workflow": OTHER}}):
            changed = row | replacement
            with self.assertRaisesRegex(ValueError, "stale"):
                a.TypedSource(job, ORCHARD, lambda _: changed, expected_sha256=source.sha256)
        row["parent"] = JOBS[HARBOR]
        with self.assertRaisesRegex(ValueError, "changed"):
            source(job)

    def test_reject_prelaunch_mismatch(self):
        h = Host(self.folder())
        t, fake = h.trial()
        args = fake.arguments
        for index, value in ((0, "incumbent"), (1, args[1] | {"offload": False}), (2, date(2026, 12, 18)),
                             (3, args[3] | {"release": RELEASE | {"base": "b"*40}}),
                             (4, args[4] | {"permitted": False}), (5, OTHER), (6, args[4]),
                             (6, args[6] | {"decision_sha256": OTHER}),
                             (6, args[6] | {"endpoint": "http://127.0.0.1:4098/v1"}),
                             (6, args[6] | {"decision": args[6]["decision"] | {"evidence": []}})):
            bad = deepcopy(args)
            bad[index] = value
            with self.subTest(index=index), self.assertRaises(ValueError):
                t._observe(*bad)
        self.assertEqual(h.actions, [])
        h.allowed = False
        with self.assertRaisesRegex(ValueError, "permission"):
            t.stage(fake)
        self.absent(h)

    def test_no_authority_from_response_or_duplicate_observer(self):
        for mode in ("missing", "duplicate", "swallowed", "never_returned"):
            h = Host(self.folder())
            t, fake = h.trial()
            observers = []

            def forged(callback):
                observers.append(callback)
                if mode == "duplicate":
                    fake(callback)
                    with self.assertRaises(ValueError):
                        fake(callback)
                elif mode == "swallowed":
                    fake.arguments[6]["permitted"] = False
                    with self.assertRaises(ValueError):
                        fake(callback)
                elif mode == "never_returned":
                    fake(callback)
                    raise ValueError("gateway aborted")
                return fake.trace, fake.answer

            with self.subTest(mode=mode), self.assertRaises(ValueError):
                t.stage(forged)
            with self.assertRaisesRegex(ValueError, "late"):
                fake(observers[0])
            with self.assertRaisesRegex(ValueError, "single use"):
                t.stage(fake)
            self.absent(h)

    def test_trace_closed_fields_and_values(self):
        h = Host(self.folder(), ORCHARD)
        t, fake = h.trial()
        observation = t._observe(*fake.arguments)
        fields = [k for k in fake.trace if k.endswith("sha256")]
        fields.extend(["request_id", "input_digest", "launch_binding"])
        for key, value in ([(k, OTHER) for k in fields] + [
                ("response_sent", 1), ("backend_requests", True), ("other_backend_requests", 1),
                ("model_loaded", False), ("gpu_offload", True), ("appcontainer", False),
                ("capabilities", False), ("elapsed_s", float("nan")), ("elapsed_s", 0.0),
                ("closed_catalogues_total", 99), ("unstarted_resets", -1), ("output_tokens", 129),
                ("worker_connections", 1), ("input_write", "allowed"), ("peak_bytes", 6 << 30),
                ("tcp_loopback", "open"), ("activation", True), ("classification", "VERIFIED"),
                ("status", "REFUSED"), ("mode", "smoke"), ("adopted_revision", "b"*40),
                ("manifest", fake.trace["manifest"] | {"tokenizer_sha256": OTHER})]):
            with self.subTest(key=key), self.assertRaises(ValueError):
                t._verify((fake.trace | {key: value}, fake.answer), observation)
        for bad in (fake.answer + b"\n", b"{}", b"x"*513, None, fake.answer.decode(), {"grant": True}):
            with self.assertRaises(ValueError):
                t._verify((fake.trace, bad), observation)
        self.absent(h)

    def test_revoked_or_changed_while_model_would_run(self):
        for mode in ("withdrawn", "expired", "generation", "notes", "route", "STOP"):
            h = Host(self.folder())
            t, fake = h.trial()

            def edited(observer):
                result = fake(observer)
                if mode == "withdrawn":
                    h.revoked = True
                elif mode == "expired":
                    h.deadline = time.monotonic_ns() - 1
                elif mode == "generation":
                    h.lease += 1
                elif mode == "notes":
                    h.audit["proof"]["workflow"] = OTHER
                elif mode == "route":
                    h.routed = replace(h.routed, worker_sha256=OTHER)
                else:
                    (h.folder / "STOP").touch(exist_ok=False)
                return result

            with self.subTest(mode=mode), self.assertRaises(ValueError):
                t.stage(edited)
            (h.folder / "STOP").unlink(missing_ok=True)
            h.audit = audited(HARBOR)
            self.absent(h)


if __name__ == "__main__":
    unittest.main()
