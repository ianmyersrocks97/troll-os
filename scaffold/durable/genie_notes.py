"""Windows-only bindings for the existing single-owner W28 workflow."""
from pathlib import Path
import re

from scaffold.durable import genie_workflow as wf
from scaffold.runner import genie_notes as notes
from scaffold.runner.genie_documents import digest, encode, read, require, sha

SCOPE = "W28-NOTES:synthetic-a2:offline:md+pdf:v1"
LEGACY = "92395e9b8a3b2cd2a0cabe3d20c193b0c615696c72391e1e50b60e5f4223c791"


class Released(wf.Journey):
    """Keep opening committed results from the Windows controller before notes."""
    def previous_delivery(self, rec):
        if super().previous_delivery(rec):
            return True
        spec = rec["spec"]
        return self.home.name in ("local", "desk") and rec["checkpoint"] == "committed" and (
            encode(spec) == encode(wf._binding(spec["recipe"], self.scope, LEGACY, wf.D1_DOCUMENTS)))

    def submit(self, name):
        if self.home.name == "desk":
            for prior in self.ids():
                rec = self.get(prior)
                if rec["spec"]["recipe"] == name and rec["state"] == "ACCEPTED" and self.previous_delivery(rec):
                    self.reopen(prior)
                    return dict(job=prior, duplicate=True, recipe=name)
        return super().submit(name)


def plan(name, scope):
    require(scope == SCOPE and name in notes.SOURCES, "notes scope denied")
    pair, selected = notes.parse(name)
    contract = digest([sha(read(Path(p))) for p in (__file__, notes.__file__)])
    spec = wf._binding(name, wf.CONSENT, wf.version(), contract)
    spec["capabilities"][1].update(adapter="genie_notes", inputs="genie-notes-v1",
                                   outputs="md+static-html+pdf-text-v1", verifier="genie_notes.verify")
    for capability in spec["capabilities"]:
        capability.update(permission=SCOPE, rights="A2 synthetic notes only")
    spec.update(scope=scope, recipe_id="checklist" if selected else "compare", pair=pair, selected=selected,
                manifest=notes.MANIFEST, chunker="utf8-lines-1536-v1",
                request=notes.REQUEST if selected else notes.QUESTION)
    spec["intent"] = digest({k:v for k, v in spec.items() if k not in ("intent", "application")})
    return spec


def connect(home, host, requested):
    """One profile per isolated process, matching linux_journey.connect. Never mix grants."""
    ordinary = Released(home, host)
    trial = home.name.startswith("trial-")
    if trial:
        scopes = {ordinary.get(j)["spec"]["scope"] for j in ordinary.ids()}
        require(len(scopes) <= 1, "mixed profile scopes")
        if SCOPE in scopes:
            requested = True
        elif requested:
            require(not scopes, "mixed profile scopes")
    if home.name != "notes" and not (trial and requested):
        return ordinary
    wf.doc = notes
    wf.plan = plan
    journey = Notes(home, host)
    journey.scope = SCOPE
    return journey


class Notes(wf.Journey):
    def previous_delivery(self, rec):
        return False

    def parent(self, pair):
        matches = [j for j in self.ids() if self.get(j)["spec"]["recipe"] == pair + "-compare"]
        require(len(matches) == 1, "comparison required")
        rec = self.get(matches[0])
        require(rec["state"] == "ACCEPTED" and rec["committed"] and not rec.get("tombstone"),
                "comparison consent unavailable")
        return rec["job"]

    def request(self, action, args):
        if action == "ask":
            require(len(args) == 2 and args[0] in notes.PAIRS and args[1] == notes.QUESTION,
                    "choose an admitted pair and the exact comparison question")
            name = args[0] + "-compare"
        else:
            require(action == "checklist" and len(args) in (3, 4)
                    and (len(args) == 3 or args[3] == notes.REQUEST), "invalid checklist request")
            jid, a, b = args[:3]
            require(a != b and all(re.fullmatch(r"C[1-9]\d?", x) for x in (a, b)), "select two distinct changes")
            comparison = self.reopen(jid)
            pair = comparison["pair"]
            require(jid == self.parent(pair) and {a,b} <= {c["id"] for c in comparison["changes"]},
                    "select two changes from an accepted comparison")
            first, second = sorted((a.lower(), b.lower()), key=lambda x:int(x[1:]))
            name = f"{pair}-checklist-{first}-{second}"
        ack = self.submit(name)
        return dict(job=ack["job"], duplicate=ack["duplicate"])

    def healthy(self, rec, *, reopening=False):
        status = super().healthy(rec, reopening=reopening)
        spec = rec["spec"]
        if spec["selected"]:
            self.parent(spec["pair"])
        if not reopening:
            source = self.home / ("inputs-" + spec["recipe"])
            _, payloads = notes.prepare(spec["recipe"], source)
            require(rec["payloads"] == [sha(x) for x in payloads] and
                    all(read(source / wf.pan.input_name(i)) == x for i, x in enumerate(payloads, 1)),
                    "notes inputs changed")
        return status

    def permit(self, ticket, operation, path):
        if ticket["spec"]["selected"]:
            self.parent(ticket["spec"]["pair"])
        return super().permit(ticket, operation, path)

    def control(self, jid, action):
        result = super().control(jid, action)
        spec = self.get(jid)["spec"]
        if action == "withdraw" and not spec["selected"]:
            for other in self.ids():
                child = self.get(other)["spec"]
                if child["pair"] == spec["pair"] and child["selected"]:
                    super().control(other, "withdraw")
        return result

    def reopen(self, jid):
        result = super().reopen(jid)
        rec = self.get(jid)
        data = notes.evidence(rec["spec"]["recipe"], jid)
        require(data["citations"] == result["passages"] and rec["state"] == "ACCEPTED", "changed comparison")
        return dict(result, **{key:data[key] for key in ("pair", "recipe", "changes", "selected", "fixture",
                                                         "notice", "model_summary", "input_windows")})
