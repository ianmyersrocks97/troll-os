"""Closed, read-only contracts for a derived developer fixture publication."""
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re

from ops import g1_journey as journey, g1_token_gate as gate
from scaffold.runner import genie_notes as notes

RECIPES = ("harbor-compare", "orchard-checklist-c1-c3")
MODELS = {
    "nanbeige": "13e6af49c47760a4f05cb438ca6d0828ff351f937e9f3fd78ae87a54b23c67d8",
    "incumbent": "65d06d31a3977d553cb3af137b5c26b5f1e9297a6aaa29ae7caa98788cde53ab",
}
HOLD = dict(production_admission="BLOCKED", permanent_activation=False, release_gate="NOT_RUN")
wire = journey.encode


def need(ok, why):
    if not ok:
        raise ValueError(why)


def sha(data):
    return sha256(data).hexdigest()


def digest(obj):
    return sha(wire(obj))


def valid_hash(text):
    return type(text) is str and re.fullmatch("[0-9a-f]{64}", text) is not None


def canonical(value, limit):
    need(type(value) is bytes and 0 < len(value) <= limit, "size")
    obj = json.loads(value.decode("ascii"))
    need(type(obj) is dict and value == wire(obj), "noncanonical object")
    return obj


def checked_job(job):
    need(type(job) is str and re.fullmatch("wo-[0-9a-f]{16}", job), "job")
    return job


@dataclass(frozen=True, slots=True)
class Binding:
    job: str
    recipe: str
    request_id: str
    artifact: str
    source_sha256: str
    packet: bytes

    def inputs(self):
        return dict(schema="g1-publication-binding-v1", job=self.job, recipe=self.recipe,
                    request_id=self.request_id, notes_sha256=self.artifact,
                    source_sha256=self.source_sha256, packet_sha256=sha(self.packet))

    @property
    def sha256(self):
        return digest(self.inputs())


@dataclass(frozen=True, slots=True)
class Route:
    model: str
    model_sha256: str
    worker_sha256: str
    decision_sha256: str
    day: date
    prompt_sha256: str

    def inputs(self):
        return dict(model=self.model, model_sha256=self.model_sha256, worker_sha256=self.worker_sha256,
                    decision_sha256=self.decision_sha256, day=self.day.isoformat(),
                    prompt_sha256=self.prompt_sha256, tokenizer_sha256=gate.TOKENIZER[self.model][1])


@dataclass(frozen=True, slots=True)
class Permit:
    """A snapshot returned by the trusted host callback, never decoded from a response."""
    action: str
    binding_sha256: str
    route: Route
    generation: int
    deadline_ns: int
    consent_sha256: str
    allowed: bool
    withdrawn: bool

    def inputs(self):
        return dict(schema="g1-publication-permission-v1", action=self.action,
                    binding_sha256=self.binding_sha256, route=self.route.inputs(),
                    generation=self.generation, deadline_ns=self.deadline_ns,
                    consent_sha256=self.consent_sha256, allowed=self.allowed, withdrawn=self.withdrawn)

    @property
    def sha256(self):
        return digest(self.inputs())


@dataclass(frozen=True, slots=True)
class Completion:
    request_id: str
    decision_sha256: str
    generation: int
    answer: bytes
    stage_permit_sha256: str


@dataclass(frozen=True, slots=True)
class Publication:
    markdown: str
    receipt: bytes
    new_delivery: bool

    @property
    def artifact_sha256(self):
        return sha(self.markdown.encode("utf8"))

    @property
    def receipt_sha256(self):
        return sha(self.receipt)


def source_inputs(recipe, passages):
    """Re-read only the two manifest paths. No input or citation selects a file."""
    need(type(recipe) is str and recipe in RECIPES, "unsupported fixture")
    expected = notes.SOURCES[recipe]
    sources = {}
    for path, pin in expected:
        raw = notes.read(notes.ROOT/path)
        need(sha(raw) == pin, "changed source")
        sources[path] = raw
    need(type(passages) is list and len(passages) == (4 if recipe == RECIPES[0] else 3), "citations")
    for ref in passages:
        need(type(ref) is dict and ref["path"] in sources, "foreign citation")
        raw = sources[ref["path"]]
        pos, length, line = ref["offset"], ref["length"], ref["line"]
        need(type(pos) is type(length) is type(line) is int and pos >= 0 and 0 < length <= len(raw)-pos
             and sha(raw) == ref["sha256"] and raw[pos:pos+length] == ref["text"].encode("utf8")
             and raw[:pos].count(b"\n")+1 == line and (pos == 0 or raw[pos-1] == 10)
             and raw[pos:].splitlines()[0] == raw[pos:pos+length], "source citation")
    return dict(manifest_sha256=notes.MANIFEST, sources=expected, citations_sha256=digest(passages))


def bind(job, recipe, opened):
    checked_job(job)
    need(type(recipe) is str and recipe in RECIPES, "unsupported fixture")
    packet = journey.request(job, recipe, opened)
    gate.checked_message(packet, packet["request_id"])
    need(digest(packet["messages"]) == gate.MESSAGES[recipe], "wrong prompt")
    source = source_inputs(recipe, opened["passages"])
    return Binding(job, recipe, packet["request_id"], opened["artifact"], digest(source), wire(packet))


def route_inputs(binding, model, worker_sha256, decision_sha256, day):
    """Expected bytes only. Host checks actual worker and final HIVE decision independently."""
    need(type(binding) is Binding and type(model) is str and model in MODELS and type(day) is date
         and valid_hash(worker_sha256) and valid_hash(decision_sha256), "route identity")
    packet = canonical(binding.packet, 2048)
    prompt = gate.prompt(model, packet, binding.request_id, day)
    need(binding.recipe in RECIPES and digest(packet["messages"]) == gate.MESSAGES[binding.recipe],
         "prompt scope")
    return dict(model=model, model_sha256=MODELS[model], worker_sha256=worker_sha256,
                decision_sha256=decision_sha256, day=day, prompt_sha256=sha(prompt.encode("utf8")))


def verify_permit(action, binding, permit, now_ns):
    need(type(permit) is Permit and type(permit.action) is str and action == permit.action
         and action in ("stage", "deliver", "read", "withdraw") and permit.allowed is True
         and permit.withdrawn is (action == "withdraw"), "permission")
    need(valid_hash(permit.consent_sha256) and permit.binding_sha256 == binding.sha256
         and type(permit.generation) is int and 0 < permit.generation < 1 << 63
         and type(permit.deadline_ns) is int and now_ns < permit.deadline_ns < 1 << 63, "expired or unbound")
    r = permit.route
    need(type(r) is Route and r == Route(**route_inputs(binding, r.model, r.worker_sha256,
                                                       r.decision_sha256, r.day)), "model or prompt identity")
    return permit


def verify_answer(binding, opened, answer):
    """Classify from the verified worker JSON. All displayed excerpts come from local sources."""
    proof = journey.checked_answer(binding.job, binding.recipe, opened, binding.request_id, answer)
    labels = canonical(answer, 512)
    need(labels == proof["labels"] and proof["artifact"] == binding.artifact and
         digest(source_inputs(binding.recipe, proof["passages"])) == binding.source_sha256, "answer binding")
    checklist = binding.recipe == RECIPES[1]
    title = "Orchard checklist" if checklist else "Harbor comparison"
    lines = ["# " + title, "", "Developer fixture · verified change labels", ""]
    for change, label in sorted(labels.items()):
        lines += [("- [ ] " if checklist else "## ") + change + " · " + label.title(), ""]
        for ref in proof["passages"]:
            if ref["section"].split()[0] != change:
                continue
            side = ref["section"].split()[1].title()
            lines += [f"    {side}  {ref['text']}",
                      f"    {Path(ref['path']).name} L{ref['line']} / byte {ref['offset']} + {ref['length']}",
                      "    SHA-256 " + ref["sha256"], ""]
    result = "\n".join(lines)
    need(len(result.encode("utf8")) <= 8192, "artifact size")
    return result
