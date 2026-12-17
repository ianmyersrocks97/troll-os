"""Explicitly leased G1 successor. No command line, lease creation or fallback."""
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
from pathlib import Path
from types import FunctionType
import re
import threading
import time

from .identity import ROOT, inventory, need

inventory()
from . import worker
from ops import g1_dispatch as frozen
from ops.g1_publication_trial import adapter
from ops.model_publication import contracts as c
from ops.g1_dispatch import (admit, cpu, gate, journey, sc, verify_evidence)
from ops.g1_route_decision import decide
from ops.g1_dispatch import invoke as control
from ops.g1_worker_completion import headroom

digest, wire, sha = c.digest, c.wire, c.sha
MODELS = ("nanbeige", "incumbent")


def _utc():
    return datetime.now(timezone.utc).date()


def _validate(lease, phase, scope):
    # A fixed import, never a callback, path or operation chosen by a message.
    from ops import g1_publication_authority as authority
    need(Path(authority.__file__).resolve(strict=True) == ROOT / "ops/g1_publication_authority.py"
         and type(lease) is authority.Lease, "external host lease required")
    before = wire(scope)
    need(authority.validate(lease, phase, scope) is True and wire(scope) == before, "host lease denied")


def _fixture():
    from ops import g1_publication_source as source
    need(Path(source.__file__).resolve(strict=True) == ROOT / "ops/g1_publication_source/__init__.py",
         "unexpected fixture controller")
    return source.Fixture


def _observer(trial, observer):
    """Require the actual one-shot observer created inside this Trial.stage."""
    need(type(trial) is adapter.Trial and type(observer) is FunctionType
         and any(observer.__code__ is item for item in adapter.Trial.stage.__code__.co_consts)
         and observer.__code__.co_name == "observer", "trusted observer required")
    captured = dict(zip(observer.__code__.co_freevars, observer.__closure__, strict=True))
    need(captured["self"].cell_contents is trial and captured["active"].cell_contents is True
         and captured["attempted"].cell_contents is False, "observer not active")


def _check_source(fixture, trial, *, restart=False):
    b = trial.binding
    need(type(fixture) is _fixture() and fixture.job == b.job and fixture.recipe == b.recipe
         and fixture.stopped() is False, "inactive or foreign Notes controller")
    row = fixture.restart() if restart else fixture.audit(b.job)
    need(digest(row) == fixture.audit_sha256, "Notes audit changed")
    opened = adapter.typed_open(b.job, b.recipe, row)
    need(c.bind(b.job, b.recipe, opened) == b and fixture.stopped() is False, "changed Notes source")
    return digest(row)


class _Flow:
    """External validation is required at every transition. Failure burns the transition."""
    def __init__(self, lease, mode):
        need(type(mode) is str and mode in ("rehearse", "complete"), "unknown mode")
        self._lease = lease
        self.mode = mode
        self._sequence = iter(("start", "ready", "rehearse", "finished") if mode == "rehearse"
                              else ("start", "ready", "invoke", "grant", "launch", "finished"))
        self._code = inventory()
        self._scope = wire(dict(mode=mode))
        self.phase = None
        self.advance("start")
        self._legacy = verify_evidence()
        need(c.valid_hash(self._legacy), "legacy contract")

    @property
    def scope(self):
        return c.canonical(self._scope, 4096)

    def check(self):
        need(self.phase != "denied" and self._code == inventory() and self._legacy == verify_evidence(),
             "trial source or frozen evidence changed")

    def advance(self, phase, **extra):
        need(self.phase != "denied", "denied session")
        self.phase = "denied"
        need(next(self._sequence, None) == phase, "invalid lease transition")
        scope = self.scope
        need(scope.keys().isdisjoint(extra), "scope overwrite")
        expected = wire(scope | extra)
        _validate(self._lease, phase, c.canonical(expected, 4096))
        self._scope, self.phase = expected, phase


class _Grant:
    """Endpoint-thread-only launch. All methods are single-transition or read-only."""
    def __init__(self, session, fixture, trial, observer, manifest, first):
        need(type(session) is _Session and session._flow.phase == "invoke", "not invoked")
        _observer(trial, observer)
        self._session, self._fixture, self._trial = session, fixture, trial
        self._observer = observer
        self._manifest, self._first = wire(manifest), wire(first)
        self._expiry = time.monotonic() + 360
        self._owner = threading.current_thread()
        self._state = "new"

    def _live(self):
        need(threading.current_thread() is self._owner and self._session._active
             and time.monotonic() < self._expiry and self._fixture.stopped() is False
             and self._trial._day == _utc(), "expired, stopped or foreign grant")

    def request(self):
        self._live()
        need(self._state == "new", "grant already used")
        self._state = "preparing"
        t = self._trial
        return t._model, t.packet, t.binding.request_id, t._day

    def _inputs(self):
        t = self._trial
        self._live()
        scope = self._session._flow.scope
        manifest = c.canonical(self._manifest, 2048)
        need(self._manifest == wire(t._manifest) and t._model == scope["model"]
             and t.binding.sha256 == scope["binding_sha256"] and self._fixture.audit_sha256 == scope["audit_sha256"]
             and scope["release"] == manifest["release"] and scope["day"] == manifest["day"]
             and manifest["mode"] == "complete" and manifest["evidence_sha256"] == scope["release"]["evidence_sha256"]
             and t._endpoint == self._session.endpoint == scope["endpoint"], "trial grant mismatch")
        gate.checked_message(t.packet, t.binding.request_id)
        first = adapter._check_decision(c.canonical(self._first, 4096), t._model, t.binding,
                                        t._count, t._endpoint, digest(manifest))
        self._session._flow.check()
        self._live()
        return t, manifest, first

    def check(self, name, packet, request_id, day, model_sha, candidate_sha):
        need(self._state == "preparing", "grant already checked")
        self._state = "consumed"
        t, manifest, first = self._inputs()
        need(name == t._model and wire(packet) == t.binding.packet and request_id == t.binding.request_id
             and day == t._day and model_sha == manifest["model_sha256"] == c.MODELS[name]
             and candidate_sha == manifest["candidates_sha256"], "worker grant binding")
        _observer(t, self._observer)
        self._session._flow.advance("grant", manifest_sha256=digest(manifest),
                                    decision_sha256=first["decision_sha256"])
        self._live()
        self._state = "checked"

    def consume(self, worker_sha):
        need(self._state == "checked", "unavailable launch grant")
        self._state = "consumed"
        t, manifest, first = self._inputs()
        need(c.valid_hash(worker_sha), "invalid executable digest")
        envelope = dict(**manifest, worker_sha256=worker_sha, decision_sha256=first["decision_sha256"])
        final = decide(t._model, t.binding.job, t.binding.request_id, t._count, t._endpoint,
                       admitted=True, artifacts_sha256=digest(envelope))
        final = adapter._check_decision(final, t._model, t.binding, t._count, t._endpoint, digest(envelope))
        self._live()
        _observer(t, self._observer)
        need(self._observer(t._model, t.packet, t._day, manifest, first, worker_sha, final) is True,
             "launch observer denied")
        self._live()
        self._launch = dict(worker_sha256=worker_sha, launch_decision_sha256=final["decision_sha256"])
        self._state = "observed"
        return dict(**self._launch, launch_artifacts_sha256=digest(envelope), launch_binding=final["binding"])

    def release(self):
        need(self._state == "observed", "launch already consumed")
        self._state = "consumed"
        self._inputs()
        self._session._flow.advance("launch", **self._launch)
        self._live()
        self._state = "released"

    def close(self):
        self._state = "closed"
        self._observer = None


class _Endpoint(frozen.Endpoint):
    """Use the frozen peer/HTTP gate. Only the private completion slot changes."""
    def run_once(self, data):
        slot = self.slot
        # The only frozen paths delegated here have no inference capability.
        if type(slot) is dict and slot.get("mode") in ("disabled", "smoke"):
            need(slot["mode"] == "disabled" or self._mode == "rehearse", "wrong probe mode")
            return super().run_once(data)
        self.slot = None
        self.hits += 1
        need(type(slot) is _Turn and self._mode == "complete" and time.monotonic() < slot.expiry,
             "no active request")
        name, trial, first = self.name, slot.trial, slot.first
        packet, day, expected_id = trial.packet, trial._day, trial.binding.request_id
        need(name == trial._model and self.backend.alias == first["alias"] == frozen.routes.ALIASES[name]
             and first["endpoint"] == self.gateway.url + "/v1" == trial._endpoint
             and slot.session._gateway is self.gateway and slot.session._nodes[name] is self,
             "crossed endpoint")
        frozen.exact_request(data, packet, self.backend)
        gate.checked_message(packet, expected_id)
        grant = _Grant(slot.session, slot.fixture, trial, slot.observer, slot.manifest, first)
        try:
            result = worker.complete(grant)
            need(grant._state == "released", "worker not authorized")
        finally:
            grant.close()
        need(result["status"] == "CONSTRAINED_COMPLETION" and result["framed"] is True
             and result["artifact_sha256"] == slot.admission["sha256"] and result["model"] == name
             and result["context"] == 4096 and result["offload"] == 0 and result["parallel"] == 1
             and result["threads"] == 1 and result["batch_threads"] == 1, "runtime mismatch")
        gate.verify_output_ids(name, result["output_ids"])
        answer, count = result["answer"], len(result["output_ids"])
        frozen.boundary(result)
        need(result["cleanup"] is True and result["gpu_offload"] is False, "worker cleanup or CPU")
        vocab = (cpu.METADATA / name / "tokenizer.json").read_bytes()
        n = gate.verify_worker_ids(name, packet, expected_id, day, vocab, result["input_ids"])
        need(n == first["token_count"], "unbound token count")
        self.result = {k: v for k, v in result.items() if k not in ("input_ids", "output_ids", "answer")}
        self.result.update(input_tokens=n, output_tokens=count, input_sha256=digest(result["input_ids"]),
                           answer_sha256=sha(answer.encode("ascii")), output_sha256=digest(result["output_ids"]))
        return {"id": "g1-"+expected_id[:20], "object": "chat.completion", "created": int(time.time()),
                "model": self.backend.model, "choices": [{"index": 0, "finish_reason": "stop",
                "message": {"role": "assistant", "content": answer}}],
                "usage": {"prompt_tokens": n, "completion_tokens": count, "total_tokens": n+count}}


class _Turn:
    """A private, short-lived local object. No HTTP fields can construct a turn."""
    def __init__(self, session, fixture, trial, observer):
        self.session, self.fixture, self.trial, self.observer = session, fixture, trial, observer
        name, b, day = trial._model, trial.binding, trial._day
        need(day == _utc(), "stale date")
        _, ids, _, fingerprint, _ = cpu.prepare(name, trial.packet, b.request_id, day)
        headroom(cpu.MEMORY[name])
        self.admission = admit(name)
        need(self.admission["model"] == name and self.admission["sha256"] == c.MODELS[name]
             and self.admission["revision"] == adapter.REVISIONS[name], "model mismatch")
        release = session._flow.scope["release"]
        self.manifest = dict(mode="complete", model_sha256=self.admission["sha256"],
                             candidates_sha256=fingerprint.hex(), day=day.isoformat(),
                             evidence_sha256=release["evidence_sha256"], release=release,
                             tokenizer_sha256=gate.TOKENIZER[name][1], native_input_sha256=digest(ids))
        need(wire(self.manifest) == wire(trial._manifest) and len(ids) == trial._count, "manifest changed")
        decision = decide(name, b.job, b.request_id, len(ids), session.endpoint, admitted=True,
                          artifacts_sha256=digest(self.manifest))
        self.first = adapter._check_decision(decision, name, b, len(ids), session.endpoint,
                                             digest(self.manifest))

    def run(self):
        t, first = self.trial, self.first
        name = t._model
        gateway, nodes = self.session._gateway, self.session._nodes
        node = nodes[name]
        before = {n: s.hits for n, s in nodes.items()}
        need(all(s.slot is None and s.fault is None for s in nodes.values())
             and gateway.audit_network()["ok"], "occupied or nonlocal")
        resets = node.unstarted_resets
        node.sent.clear()
        node.result = node.error = None
        node.disabled = False
        self.expiry = time.monotonic()+30
        node.slot = self
        start = time.monotonic()
        try:
            reply = gateway.complete(first["alias"], t.packet["messages"], max_tokens=128, timeout=590)
        except sc.SidecarError:
            raise ValueError("gateway refused") from None
        finally:
            node.slot = None
        need(node.sent.wait(3) and gateway.audit_network()["ok"] and
             all(s.fault is None and s.hits == before[n] + int(n == name) for n, s in nodes.items()),
             "incomplete response, fault, escape or retry")
        count = first["token_count"]
        result = node.result
        need(node.error is None and result is not None and reply["finish_reason"] == "stop"
             and result["answer_sha256"] == sha(reply["text"].encode("ascii"))
             and reply["usage"] == {"prompt_tokens": count, "completion_tokens": result["output_tokens"]},
             "gateway reply mismatch")
        trace = dict(model=name, alias=first["alias"], mode="complete", adopted_revision=self.admission["revision"],
                     request_id=t.binding.request_id, day=t._day.isoformat(), token_count=count,
                     input_digest=first["binding"], policy_sha256=first["policy_sha256"],
                     decision_sha256=first["decision_sha256"], artifacts_sha256=digest(self.manifest),
                     manifest=self.manifest, elapsed_s=round(time.monotonic()-start, 3),
                     backend_requests=1, other_backend_requests=0, unstarted_resets=node.unstarted_resets-resets,
                     response_sent=True, denied_catalogues_total=node.denied_catalogues,
                     closed_catalogues_total=node.closed_catalogues)
        trace.update(result)
        return trace, reply["text"].encode("ascii")


class _Session:
    def __init__(self, flow, nodes, gateway):
        self._flow, self._nodes, self._gateway = flow, nodes, gateway
        self._active, self._used = True, False
        self._owner = threading.current_thread()
        self.refusal = self.trace = self.teardown = None
        self.endpoint = gateway.url + "/v1"
        need(re.fullmatch(r"http://127\.0\.0\.1:40[1-9][0-9]/v1", self.endpoint), "gateway endpoint")
        flow.check()
        flow.advance("ready", endpoint=self.endpoint)

    def _take(self, mode):
        need(self._active and self._owner is threading.current_thread() and not self._used,
             "wrong thread or closed session")
        self._used = True
        need(self._flow.mode == mode and self._flow.phase == "ready", "wrong session mode")
        self._flow.check()

    def _control(self, name, job, packet, mode):
        need(mode == "disabled" or (mode == "smoke" and self._flow.mode == "rehearse"
             and packet == journey.synthetic_request()), "control mode")
        trace, answer = control(self._nodes, self._gateway, name, job, packet, mode)
        need(answer is None and trace["mode"] == mode and trace["model"] == name
             and trace["request_id"] == packet["request_id"] and trace["model_loaded"] is False
             and trace["backend_requests"] == 1 and trace["other_backend_requests"] == 0
             and trace["response_sent"] is True and trace["manifest"]["release"] is None
             and trace["manifest"]["evidence_sha256"] == self._flow._legacy, "control mismatch")
        if mode == "disabled":
            need(trace["status"] == "REFUSED", "wrong refusal")
        else:
            frozen.boundary(trace)
            need(trace["activation"] is False and trace["status"] == "VOCAB_ONLY"
                 and trace["cleanup"] is True and trace["gpu_offload"] is False
                 and trace["artifact_sha256"] == cpu.ZERO[name] and trace["output_tokens"] == 0
                 and trace["answer_sha256"] == sha(b"VOCABULARY_ONLY"), "wrong vocabulary result")
        return trace

    def rehearse(self):
        self._take("rehearse")
        self._flow.advance("rehearse")
        packet = journey.synthetic_request()
        job = "wo-" + digest(["public rehearsal", packet])[:16]
        results = {name: [self._control(name, job, packet, mode) for mode in ("disabled", "smoke")]
                   for name in MODELS}
        self._flow.check()
        self._flow.advance("finished")
        return results

    def stage(self, fixture, trial):
        """Preferred entry. Never accept an observer from a transport or caller."""
        need(type(trial) is adapter.Trial and type(fixture) is _fixture(), "typed controller required")
        return trial.stage(lambda observer: self.invoke(fixture, trial, observer))

    def invoke(self, fixture, trial, observer):
        """The callback belongs to a live Trial.stage in this same process."""
        self._take("complete")
        _observer(trial, observer)
        b, name = trial.binding, trial._model
        need(trial._endpoint == self.endpoint and trial._day == _utc() and name in MODELS
             and b.recipe in c.RECIPES, "trial identity")
        audit_sha = _check_source(fixture, trial)
        source = trial._store.open_notes
        need(type(source) is adapter.TypedSource and source.sha256 == audit_sha
             and source._audit == fixture.audit, "different Notes authority")
        self._flow.advance("invoke", model=name, day=trial._day.isoformat(), recipe=b.recipe,
                           job=b.job, audit_sha256=audit_sha, binding_sha256=b.sha256,
                           request_id=b.request_id, release=trial._manifest["release"])
        self.refusal = self._control(name, b.job, trial.packet, "disabled")
        need(self.refusal["day"] == trial._day.isoformat(), "control crossed midnight")
        self._flow.check()
        need(_check_source(fixture, trial) == audit_sha, "changed before dispatch")
        trace, answer = _Turn(self, fixture, trial, observer).run()
        need(self._flow.phase == "launch" and _check_source(fixture, trial, restart=True) == audit_sha,
             "controller restart mismatch")
        self._flow.check()
        self._flow.advance("finished")
        self.trace = c.canonical(wire(trace), 12288)
        return trace, answer


@contextmanager
def service(lease, *, mode):
    """One host lease, two fixed CPU endpoints, one trial. No implicit dispatch."""
    flow = _Flow(lease, mode)
    gateway = session = None
    try:
        with ExitStack() as stack:
            nodes = {}
            for name in MODELS:
                node = stack.enter_context(_Endpoint((sc.LOOPBACK, 0), frozen.Handler))
                node.name, node.slot, node.hits, node.error = name, None, 0, None
                node.fault, node.unstarted_resets, node.sent = None, 0, threading.Event()
                node.denied_catalogues = node.closed_catalogues = 0
                node._mode = mode
                nodes[name] = node
            backends = sc.g1_backends(*(node.server_address[1] for node in nodes.values()))
            gateway = sc.Sidecar(backends)
            for node, backend in zip(nodes.values(), backends, strict=True):
                node.gateway, node.backend = gateway, backend
                thread = threading.Thread(target=node.serve_forever, args=(.1,), daemon=False)
                thread.start()
                stack.callback(thread.join)
                stack.callback(node.shutdown)
            stack.enter_context(gateway)
            need(gateway.audit_network()["ok"], "nonlocal gateway socket")
            session = _Session(flow, nodes, gateway)
            try:
                yield session
                need(flow.phase == "finished" and all(n.slot is None and n.fault is None for n in nodes.values())
                     and gateway.audit_network()["ok"], "incomplete session")
            finally:
                session._active = False
                for node in nodes.values():
                    node.slot = None
    finally:
        if session is not None:
            session.teardown = frozen.cleanup(gateway)
