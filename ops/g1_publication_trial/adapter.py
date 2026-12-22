"""One trusted G1 invoke -> a private, verified developer-fixture publication.

No transport, grants, model admission or live dispatch here. The driver owns the
gate, the one-shot observer reference and the authenticated Notes child.
"""
from datetime import date
from math import isfinite
import os
from pathlib import Path
import re
from threading import Lock
import time

from ops import g1_dispatch as dispatch
from ops.model_publication import contracts as c, ledger
from scaffold.runner.file_primitives import _pack

need, wire, digest, sha = c.need, c.wire, c.digest, c.sha
REVISIONS = {
    "nanbeige": "fe50591c889c2beeb957f0bc39a9bec23783846f",
    "incumbent": "21f8a86825e36be34d24601e6d5ab45e2d366f4b",
}
# The host also checks its *entire* reviewed release before loading any code.
# Enforce the contract revisions used here even across a different driver.
PINS = {
    "ops/g1_dispatch.py": "c3e712433cc0f26133dddcfb14cf20f636eb7ab43f89a67892e61fb258a5e1f6",
    "ops/g1_worker_completion.py": "7817e1e1eb83407f71ea7ef7a99bf7623f897b93ec9166bd01936ec583e3706c",
    "ops/g1_token_gate.py": "8be70d1a4b8ca35f2b13bb79954ae1dcaedd088f4e8857d66bd0849bab6d92ba",
    "ops/g1_journey.py": "fe9b56afd04b16e4ac2876e2457ba700660a9d1865be93a3ba721778aed4ab00",
    "ops/g1_route_decision.py": "af8bb95f5ba55d250be5fd71d4d62266c20da14d033e313dd8aa6e9dc743fe47",
    "ops/model_publication/contracts.py": "937a250cb81e26c355a46888b17359ba9d8491041a4c499752b6fa77ac928f91",
    "ops/model_publication/ledger.py": "9747668d148aedff7da5c39ff5e6b2cb35ed624c1e7bc9322c75adb9e4712d87",
    "scaffold/runner/genie_notes.py": "231c40783cc267943d9139c7cf708e28a5f7eb0ce64e29c83802a76ba0f92ff3",
    "tools/g1_token_candidates.py": "45a84278e65883d30e99d116be2e690951a3aa513ccc2281d1f8981692e27bc2",
}


def _guard():
    here = Path(__file__).resolve().parent
    need(not os.path.lexists(here / "STOP"), "STOP")
    for rel, pin in PINS.items():
        path = here.parents[1] / rel
        need(path.resolve(strict=True) == path and dispatch.worker.source_hash(path) == pin,
             "frozen dependency changed " + rel)


def _object(value, limit):
    need(type(value) is dict, "object required")
    return c.canonical(wire(value), limit)


def typed_open(job, recipe, audited):
    """Adapt a fresh, trusted typed_genie.proof.audit return, never a client payload.

    Reconstruct locally from fixed files. Paths carried by audit are never opened.
    The child has already verified its HIVE state, DBOS history and checklist parent.
    """
    c.checked_job(job)
    need(type(recipe) is str and recipe in c.RECIPES, "fixture")
    audit = _object(audited, 16384)
    proof = audit.get("proof")
    attempts, parent = audit.get("attempts"), audit.get("parent")
    need(type(proof) is dict and type(attempts) is int and 1 <= attempts <= 3, "Notes proof")
    recovery = proof.get("recoveries")
    need(type(recovery) is int and 0 <= recovery < attempts and c.valid_hash(proof.get("workflow"))
         and c.valid_hash(proof.get("receipt_sha256")), "Notes workflow")
    data = c.notes.evidence(recipe, job)
    if data["selected"]:
        need(c.checked_job(parent) != job, "checklist parent")
    else:
        need(parent is None, "comparison parent")
    files = c.notes.render(recipe, job, data["citations"])
    artifact = sha(_pack(tuple((k, files[k]) for k in c.notes.FILES)))
    opened = dict(data, artifact=artifact, passages=data["citations"])
    binding = c.bind(job, recipe, opened)
    expected_proof = dict(job=job, artifact=artifact, model_calls=0, workflow=proof["workflow"],
                          recoveries=recovery, dbos_steps=["rank", "rank", "seal", "deliver"],
                          acceptances=1, members={k: sha(v) for k, v in files.items()},
                          receipt_sha256=proof["receipt_sha256"])
    for key in ("report", "pdf"):
        need(type(audit.get(key)) is str and 0 < len(audit[key]) <= 1024, "Notes display field")
    expected = dict(job=job, state="ACCEPTED", pair=data["pair"], recipe=data["recipe"],
                    selected=data["selected"], parent=parent, attempts=attempts, verified=True,
                    question=c.notes.REQUEST if data["selected"] else c.notes.QUESTION,
                    report=audit["report"], pdf=audit["pdf"], changes=data["changes"],
                    proof=expected_proof, request_id=binding.request_id, request_sha256=sha(binding.packet))
    need(wire(audit) == wire(expected), "Notes audit mismatch")
    return opened


class TypedSource:
    """Pin the exact audited state across live reopen calls and host restarts."""

    def __init__(self, job, recipe, audit, *, expected_sha256=None):
        need(callable(audit), "trusted audit required")
        self._job, self._recipe, self._audit = job, recipe, audit
        row = _object(audit(job), 16384)
        typed_open(job, recipe, row)
        self.sha256 = digest(row)
        if expected_sha256 is not None:
            need(c.valid_hash(expected_sha256) and expected_sha256 == self.sha256, "stale Notes audit")

    def __call__(self, job):
        need(job == self._job, "foreign Notes job")
        row = _object(self._audit(job), 16384)
        need(digest(row) == self.sha256, "changed Notes audit")
        return typed_open(job, self._recipe, row)


def _check_decision(actual, model, binding, count, endpoint, artifact):
    """Check supplied evidence against the same pure policy inputs as HIVE."""
    _, route, payload = dispatch.routes._inputs(
        model, binding.job, binding.request_id, count, endpoint, True, artifact)
    alias = route["alias"]
    raw = dict(schema_version="hive-decision-gateway-v1", kind="MODEL_ROUTE",
               outcome=alias, evidence=[alias], policy_version=1,
               reasons=["lowest estimated cost $0.000000 among 1 eligible"],
               inputs_sha256=digest(dict(kind="MODEL_ROUTE", payload=payload)))
    expected = dict(**route, decision=raw, decision_sha256=digest(raw),
                    binding=payload["input_digest"], permitted=True)
    need(wire(_object(actual, 4096)) == wire(expected), "HIVE decision mismatch")
    return expected


def _transport(trace, model):
    value = trace.get("elapsed_s")
    need(type(value) is float and isfinite(value) and 0 < value <= 600, "trial duration")
    peak = trace.get("peak_bytes")
    need(type(peak) is int and 0 < peak <= dispatch.cpu.MEMORY[model], "worker memory")
    tcp = trace.get("tcp_loopback")
    need(tcp in dispatch.cpu.NETWORK.values(), "worker isolation")
    counts = {k: trace.get(k) for k in
              ("unstarted_resets", "denied_catalogues_total", "closed_catalogues_total")}
    need(all(type(n) is int and 0 <= n < 1 << 31 for n in counts.values())
         and counts["closed_catalogues_total"] <= counts["denied_catalogues_total"], "transport counters")
    return dict(elapsed_s=value, peak_bytes=peak, tcp_loopback=tcp, **counts)


class Trial:
    """An in-process driver and authority must be injected by the trusted host."""

    def __init__(self, store, job, recipe, *, model, day, endpoint, release, endorse):
        _guard()
        need(type(store) is ledger.Ledger and callable(endorse), "trusted store and endorser")
        need(type(model) is str and model in REVISIONS and type(day) is date, "route")
        release = _object(release, 512)
        need(release.keys() == {"base", "evidence_sha256", "rehearsal_sha256"}
             and type(release["base"]) is str and re.fullmatch("[0-9a-f]{40}", release["base"])
             and c.valid_hash(release["evidence_sha256"]) and c.valid_hash(release["rehearsal_sha256"]),
             "reviewed release required")
        self._store, self._endorse = store, endorse
        self._model, self._day, self._endpoint = model, day, endpoint
        self._binding = store.prepare(job, recipe)
        rid = self.binding.request_id
        # Uses the hash-pinned tokenizer JSON only. No GGUF, process or worker.
        _, ids, choices, fingerprint, _ = dispatch.cpu.prepare(model, self.packet, rid, day)
        need(len(choices) == (27 if recipe == c.RECIPES[0] else 9), "candidate count")
        self._paths = {text.encode("ascii"): path for path, text in choices.items()}
        need(len(self._paths) == len(choices), "ambiguous answer")
        self._count = len(ids)
        self._manifest = dict(mode="complete", model_sha256=c.MODELS[model],
                              candidates_sha256=fingerprint.hex(), day=day.isoformat(),
                              evidence_sha256=release["evidence_sha256"], release=release,
                              tokenizer_sha256=dispatch.gate.TOKENIZER[model][1],
                              native_input_sha256=digest(ids))
        dispatch.routes._inputs(model, job, rid, self._count, endpoint, True, digest(self._manifest))
        self._lock, self._taken, self._stage = Lock(), False, None

    @property
    def binding(self):
        return self._binding

    @property
    def packet(self):
        return c.canonical(self.binding.packet, 2048)

    def _fresh(self):
        _guard()
        b = self.binding
        need(self._store.prepare(b.job, b.recipe) == b, "stale Notes")

    def _observe(self, name, packet, day, manifest, initial_decision, worker_sha256, launch_decision):
        b = self.binding
        need(type(name) is str and name == self._model and type(day) is date and day == self._day
             and wire(_object(packet, 2048)) == b.packet and c.valid_hash(worker_sha256)
             and wire(_object(manifest, 2048)) == wire(self._manifest), "launch scope")
        args = (name, b, self._count, self._endpoint)
        first = _check_decision(initial_decision, *args, digest(self._manifest))
        envelope = dict(**self._manifest, worker_sha256=worker_sha256,
                        decision_sha256=first["decision_sha256"])
        final = _check_decision(launch_decision, *args, digest(envelope))
        route = c.Route(**c.route_inputs(b, name, worker_sha256, final["decision_sha256"], day))
        self._fresh()
        permit = self._endorse(b, route)
        c.verify_permit("stage", b, permit, time.monotonic_ns())
        need(permit.route == route and self._store._permit("stage", b) == permit, "unendorsed launch")
        return first, final, permit

    def _verify(self, reply, observation):
        need(type(reply) is tuple and len(reply) == 2, "complete response required")
        trace, answer = reply
        trace = _object(trace, 12288)
        need(type(answer) is bytes and 0 < len(answer) <= 512 and answer in self._paths,
             "invalid framed candidate")
        first, final, permit = observation
        model, manifest, count = self._model, self._manifest, self._count
        ids = self._paths[answer]
        dispatch.gate.verify_output_ids(model, list(ids))
        expected = dict(
            model=model, alias=first["alias"], mode="complete", adopted_revision=REVISIONS[model],
            day=self._day.isoformat(), request_id=self.binding.request_id, token_count=count,
            input_digest=first["binding"], policy_sha256=first["policy_sha256"],
            decision_sha256=first["decision_sha256"], artifacts_sha256=first["artifacts_sha256"],
            manifest=manifest, backend_requests=1, other_backend_requests=0, model_loaded=True,
            response_sent=True, appcontainer=True, capabilities=0, child_launch="denied", cleanup=True,
            classification_options=len(self._paths), candidates_sha256=manifest["candidates_sha256"],
            configured=dict(check_tensors=1, gpu_layers=0, load=0, offload_kv=0, offload_ops=0, vocab_only=0),
            constrained=True, cpu_rate_percent=20, gpu_offload=False, input_sha256=manifest["native_input_sha256"],
            input_tokens=count, input_write="denied", outside_read="denied", outside_write="denied",
            process_limit=1, worker_connections=0, status="CONSTRAINED_COMPLETION", framed=True,
            batch_threads=1, context=4096, context_seq=4096, offload=0, output_limit=128,
            parallel=1, threads=1, output_tokens=len(ids), output_sha256=digest(ids), answer_sha256=sha(answer),
            artifact_sha256=permit.route.model_sha256, worker_sha256=permit.route.worker_sha256,
            launch_artifacts_sha256=final["artifacts_sha256"], launch_binding=final["binding"],
            launch_decision_sha256=permit.route.decision_sha256, **_transport(trace, model))
        need(wire(trace) == wire(expected), "invoke evidence mismatch")
        dispatch.boundary(trace)
        return trace, answer

    def stage(self, call):
        """Run trusted call(observer) once. Return only hashes and the permanent hold."""
        with self._lock:
            need(not self._taken and callable(call), "single use")
            self._taken = True
        self._fresh()
        active, attempted, invalid = True, False, False
        observation = None

        def observer(name, packet, day, manifest, initial_decision, worker_sha256, launch_decision):
            nonlocal attempted, invalid, observation
            # The gateway may call this from its server thread. Do not hold the
            # state lock around a Notes child or authority callback.
            with self._lock:
                if not active or attempted:
                    invalid = True
                    raise ValueError("duplicate or late launch")
                attempted = True
            checked = self._observe(name, packet, day, manifest, initial_decision,
                                    worker_sha256, launch_decision)
            with self._lock:
                need(active and not invalid, "observer outlived invocation")
                observation = checked
            return True

        try:
            reply = call(observer)
        finally:
            with self._lock:
                active = False
        need(not invalid and observation is not None, "missing or repeated launch")
        trace, answer = self._verify(reply, observation)
        first, final, permit = observation
        b = self.binding
        self._fresh()
        c.verify_permit("stage", b, permit, time.monotonic_ns())
        stage = self._store.stage(b, c.Completion(b.request_id, permit.route.decision_sha256,
                                                  permit.generation, answer, permit.sha256))
        self._stage = stage
        return dict(stage_sha256=stage, binding_sha256=b.sha256, stage_permit_sha256=permit.sha256,
                    release_sha256=digest(self._manifest["release"]), trace_sha256=digest(trace),
                    manifest_sha256=digest(self._manifest), answer_sha256=sha(answer),
                    input_sha256=trace["input_sha256"], output_sha256=trace["output_sha256"],
                    model_sha256=permit.route.model_sha256, worker_sha256=permit.route.worker_sha256,
                    decision_sha256=first["decision_sha256"], launch_decision_sha256=final["decision_sha256"],
                    **c.HOLD)

    def deliver(self):
        """Only this trial's private stage may become visible, even after a competing restage."""
        need(self._stage is not None, "nothing staged")
        return deliver(self._store, self.binding.job, self._stage)


def deliver(store, job, expected_stage):
    """After restart use the stage digest retained in trusted host state."""
    _guard()
    need(type(store) is ledger.Ledger and c.valid_hash(expected_stage), "stage identity")
    # Same atomic stage comparison as Ledger.publish, separated across calls.
    return store._result(job, "deliver", expected_stage=expected_stage)
