"""Unprivileged in-process fakes only. No service, socket, worker or model launch."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from copy import deepcopy
from datetime import timedelta
from itertools import product
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ops.g1_successor import driver as d
from ops.g1_publication_trial import adapter as a, test_adapter as sample
from ops.model_publication import contracts as c, ledger

DAY, ENDPOINT, RELEASE = sample.DAY, sample.ENDPOINT, sample.RELEASE
LEGACY = "cc993b9abadcabca56cb8d8d0e88cecac93a2b0b7b390c80802a639ece0fae79"
BAD = "f"*64


def rehearsal():
    data = (ROOT/"receipts/g1_sidecar_rehearsal_v2.json").read_bytes().replace(b"\r\n", b"\n")
    c.need(c.sha(data) == "81ecea97bd0c561b7c7f8b4a19b663d5f86a4c89d863d6d691d85082b19cf9eb", "fixture")
    return json.loads(data)["routes"]


class Fixture:
    def __init__(self, host):
        self.host, self.recipe, self.job = host, host.recipe, host.job
        self.audit_sha256 = host.source.sha256
        self.restarts = 0
        self.stop = self.altered = False

    def audit(self, job):
        return self.host.read(job)

    def stopped(self):
        return self.stop

    def restart(self):
        row = self.audit(self.job)
        self.restarts += 1
        if self.altered:
            row["proof"]["workflow"] = BAD
        return row


class Gateway:
    """Direct method calls on unbound endpoint objects. Do not enter HTTPServer."""
    url = ENDPOINT[:-3]

    def __init__(self, mode):
        self.nodes = {}
        self.transport = "ok"
        for name, backend in zip(d.MODELS, d.sc.g1_backends(5007, 5008), strict=True):
            n = object.__new__(d._Endpoint)
            n.gateway, n.name, n.backend, n._mode = self, name, backend, mode
            n.slot = n.fault = n.error = None
            n.hits = n.unstarted_resets = n.denied_catalogues = n.closed_catalogues = 0
            n.sent = threading.Event()
            self.nodes[name] = n

    def audit_network(self):
        return dict(ok=self.transport != "escaped")

    def complete(self, alias, messages, *, max_tokens, timeout):
        c.need(max_tokens == 128 and timeout == 590, "request limits")
        node, = [n for n in self.nodes.values() if n.backend.alias == alias]
        payload = dict(model=node.backend.model, messages=messages, max_tokens=128)
        if self.transport == "inject":
            payload["observer"] = "forged"
        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(node.run_once, c.wire(payload)).result()
        node.sent.set()
        if self.transport == "retry":
            node.hits += 1
        text = result["choices"][0]["message"]["content"]
        if self.transport == "mismatch":
            text += "\n"
        return dict(text=text, finish_reason="stop", usage={k: result["usage"][k]
                    for k in ("prompt_tokens", "completion_tokens")})


class Rig:
    """All substitutes are confined to the successor modules."""
    def __init__(self, test, mode="complete", deny=None):
        self.mode, self.deny = mode, deny
        self.lease, self.events, self.phases = object(), [], []
        self.fake = self.trial = self.grant = None
        self.controls = rehearsal()
        self.now = DAY
        self.fault = None
        self.gateway = Gateway(mode)
        self.stack = ExitStack()
        test.addCleanup(self.stack.close)
        for key, value in dict(_validate=self.validate, _utc=lambda: self.now, _fixture=lambda: Fixture,
                               verify_evidence=lambda: LEGACY, control=self.control,
                               headroom=lambda size: None, admit=self.admit, decide=self.decide).items():
            self.stack.enter_context(patch.object(d, key, value))
        self.stack.enter_context(patch.object(d.worker, "complete", self.complete))

    def start(self):
        flow = d._Flow(self.lease, self.mode)
        self.session = d._Session(flow, self.gateway.nodes, self.gateway)
        return self.session

    def validate(self, lease, phase, scope):
        self.events.append(phase)
        self.phases.append((phase, scope, threading.current_thread()))
        c.need(lease is self.lease and phase != self.deny and scope["mode"] == self.mode, "denied host lease")

    def control(self, nodes, gateway, name, job, packet, mode):
        c.need(nodes is self.gateway.nodes and gateway is self.gateway and mode in ("disabled", "smoke"),
               "wrong control")
        self.events.append(mode)
        trace = deepcopy(self.controls[name][int(mode == "smoke")])
        trace.update(request_id=packet["request_id"])
        return trace, None

    def setup(self, path, recipe=sample.HARBOR, model="nanbeige", *, wrong=False):
        self.start()
        h = self.host = sample.Host(path, recipe)
        self.fixture = Fixture(h)
        source = a.TypedSource(h.job, h.recipe, self.fixture.audit)
        store = ledger.Ledger(path, reopen=source, authority=h.authority, fence=lambda job: h.fence)
        self.trial = a.Trial(store, h.job, recipe, model=model, endpoint=ENDPOINT,
                             day=DAY, release=RELEASE, endorse=self.endorse)
        self.fake = sample.FakeGateway(model, recipe, self.trial.binding, wrong=wrong)
        return self

    def endorse(self, binding, route):
        self.events.append("endorse")
        return self.host.endorse(binding, route)

    def admit(self, name):
        return dict(model=name, sha256=c.MODELS[name], revision=a.REVISIONS[name])

    def decide(self, name, job, rid, count, endpoint, *, admitted, artifacts_sha256):
        b = self.trial.binding
        c.need(admitted and job == b.job and rid == b.request_id and endpoint == ENDPOINT, "decision scope")
        actual = sample.decision(name, b, count, artifacts_sha256)
        self.events.append("decide")
        if self.fault == "decision" and self.events.count("decide") == 2:
            actual["permitted"] = False
        return actual

    def complete(self, grant):
        c.need(type(grant) is d._Grant, "wrong grant")
        self.grant = grant
        name, packet, rid, day = grant.request()
        args = self.fake.arguments
        c.need((name, packet, rid, day) == (args[0], args[1], args[1]["request_id"], DAY), "wrong packet")
        fingerprint = args[3]["candidates_sha256"] if self.fault != "candidates" else BAD
        grant.check(name, packet, rid, day, c.MODELS[name], fingerprint)
        if self.fault == "expired":
            grant._expiry = 0
        if self.fault == "stopped":
            self.fixture.stop = True
        proof = grant.consume(sample.WORKER)
        if self.fault == "midnight":
            self.now = DAY + timedelta(days=1)
        if self.fault == "duplicate":
            grant.consume(sample.WORKER)
        grant.release()
        self.events.append("inert-result")
        inputs, choices, _ = sample.token_data(name, self.trial.binding)
        output, = [path for path, answer in choices if answer.encode() == self.fake.answer]
        pattern = self.fake.trace
        keys = ("appcontainer", "artifact_sha256", "batch_threads", "candidates_sha256", "capabilities",
                "child_launch", "classification_options", "cleanup", "configured", "constrained", "context",
                "context_seq", "cpu_rate_percent", "framed", "gpu_offload", "input_write", "model",
                "model_loaded", "offload", "output_limit", "outside_read", "outside_write", "parallel",
                "peak_bytes", "process_limit", "status", "tcp_loopback", "threads", "worker_connections")
        result = {k: pattern[k] for k in keys}
        result.update(**proof, input_ids=list(inputs), output_ids=list(output), answer=self.fake.answer.decode())
        if self.fault == "raw":
            result["input_ids"][0] += 1
        return result

    def stage(self):
        return self.session.stage(self.fixture, self.trial)


class TestDriver(unittest.TestCase):
    def folder(self):
        return sample.TestBroker.folder(self)

    def test_harbor_and_checklist_stage_with_final_fence(self):
        for recipe, model in product(c.RECIPES, d.MODELS):
            with self.subTest(recipe=recipe, model=model), ExitStack() as patches:
                rig = Rig(self).setup(self.folder(), recipe, model)
                patches.callback(rig.stack.close)
                staged = rig.stage()
                self.assertEqual(rig.events, ["start", "ready", "invoke", "disabled", "decide", "grant",
                                              "decide", "endorse", "launch", "inert-result", "finished"])
                phases = {k: v for k, v, _ in rig.phases}
                self.assertEqual(phases["start"], {"mode": "complete"})
                self.assertEqual(phases["ready"], {"mode": "complete", "endpoint": ENDPOINT})
                self.assertEqual(phases["invoke"], phases["ready"] | dict(
                    model=model, day=DAY.isoformat(), recipe=recipe, job=rig.host.job,
                    audit_sha256=rig.fixture.audit_sha256, binding_sha256=rig.trial.binding.sha256,
                    request_id=rig.trial.binding.request_id, release=RELEASE))
                self.assertEqual(phases["grant"], phases["invoke"] | dict(
                    manifest_sha256=staged["manifest_sha256"], decision_sha256=staged["decision_sha256"]))
                self.assertEqual(phases["launch"], phases["grant"] | dict(
                    worker_sha256=sample.WORKER, launch_decision_sha256=staged["launch_decision_sha256"]))
                self.assertEqual(phases["finished"], phases["launch"])
                for phase, _, thread in rig.phases:
                    self.assertEqual(thread is threading.current_thread(), phase not in ("grant", "launch"))
                self.assertEqual(rig.fixture.restarts, 1)
                self.assertEqual(rig.session.refusal["status"], "REFUSED")
                self.assertEqual(staged["trace_sha256"], c.digest(rig.session.trace))
                self.assertNotIn("answer", rig.session.trace)
                self.assertNotIn("deliver", rig.host.actions)
                self.assertTrue(rig.trial.deliver().new_delivery)
                with self.assertRaises(ValueError):
                    rig.stage()

    def test_vocabulary_only_rehearsal(self):
        rig = Rig(self, "rehearse")
        s = rig.start()
        results = s.rehearse()
        self.assertEqual(rig.events, ["start", "ready", "rehearse", "disabled", "smoke",
                                      "disabled", "smoke", "finished"])
        self.assertEqual(results, rehearsal())
        self.assertIsNone(rig.grant)
        with self.assertRaises(ValueError):
            s.rehearse()

    def test_lease_or_mode_rejected_without_starting_transport(self):
        for phase in ("start", "ready", "rehearse", "finished"):
            rig = Rig(self, "rehearse", deny=phase)
            with self.subTest(phase=phase), self.assertRaisesRegex(ValueError, "host lease"):
                rig.start().rehearse()
            self.assertNotIn("inert-result", rig.events)
        rig = Rig(self)
        with self.assertRaises(ValueError):
            rig.start().rehearse()
        with self.assertRaises(ValueError):
            d._Flow({}, "complete")

    def test_mislabeled_smoke_never_returns_success(self):
        rig = Rig(self, "rehearse")
        rig.controls["nanbeige"][1]["activation"] = True
        with self.assertRaisesRegex(ValueError, "vocabulary"):
            rig.start().rehearse()


    def assert_private(self, rig):
        with self.assertRaisesRegex(ValueError, "absent"):
            rig.trial._store.deliver(rig.host.job)
        with self.assertRaises(ValueError):
            rig.stage()

    def test_host_revocation_at_each_completion_transition(self):
        for phase in ("invoke", "grant", "launch", "finished"):
            rig = Rig(self, deny=phase).setup(self.folder())
            with self.subTest(phase=phase), self.assertRaisesRegex(ValueError, "denied host"):
                rig.stage()
            self.assertEqual(rig.events[-1], phase)
            self.assertEqual("inert-result" in rig.events, phase == "finished")
            self.assertEqual("endorse" in rig.events, phase in ("launch", "finished"))
            self.assert_private(rig)

    def test_launch_and_response_failures(self):
        for fault in ("expired", "stopped", "decision", "midnight", "duplicate", "candidates", "raw"):
            rig = Rig(self).setup(self.folder())
            rig.fault = fault
            with self.subTest(fault=fault), self.assertRaises((ValueError, RuntimeError)):
                rig.stage()
            self.assertEqual("inert-result" in rig.events, fault == "raw")
            self.assertEqual(rig.grant._state, "closed")
            self.assertIsNone(rig.grant._observer)
            self.assert_private(rig)

    def test_hostile_transport(self):
        for case in ("escaped", "inject", "retry", "mismatch"):
            rig = Rig(self).setup(self.folder())
            rig.gateway.transport = case
            with self.subTest(case=case), self.assertRaises((ValueError, RuntimeError)):
                rig.stage()
            self.assertEqual("inert-result" in rig.events, case in ("retry", "mismatch"))
            self.assert_private(rig)

    def test_controller_changed_on_restart(self):
        rig = Rig(self).setup(self.folder(), sample.ORCHARD)
        rig.fixture.altered = True
        with self.assertRaisesRegex(ValueError, "audit"):
            rig.stage()
        self.assertEqual(rig.fixture.restarts, 1)
        self.assertNotIn("finished", rig.events)
        self.assert_private(rig)

    def test_caller_cannot_issue_grant(self):
        for candidate in (None, {}, {"approved": True, "worker_sha256": sample.WORKER}):
            with self.assertRaisesRegex(ValueError, "host grant"):
                d.worker.complete(candidate)
        rig = Rig(self).setup(self.folder())
        with self.assertRaisesRegex(ValueError, "controller"):
            rig.session.stage({"job": rig.host.job}, rig.trial)
        with self.assertRaisesRegex(ValueError, "observer"):
            rig.session.invoke(rig.fixture, rig.trial, lambda *_: True)
        self.assertEqual(rig.events, ["start", "ready"])

    def test_failed_negative_control(self):
        rig = Rig(self).setup(self.folder())
        rig.controls["nanbeige"][0]["model_loaded"] = True
        with self.assertRaisesRegex(ValueError, "control"):
            rig.stage()
        self.assertNotIn("grant", rig.events)
        self.assert_private(rig)

    def test_valid_framing_wrong_labels(self):
        rig = Rig(self).setup(self.folder(), sample.ORCHARD, wrong=True)
        with self.assertRaisesRegex(ValueError, "unexpected answer"):
            rig.stage()
        self.assertEqual(rig.events[-1], "finished")
        self.assert_private(rig)


if __name__ == "__main__":
    unittest.main()
