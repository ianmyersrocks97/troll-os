"""Windows-only bindings for the existing single-owner W28 workflow."""
from pathlib import Path
import re
import secrets

from scaffold.durable import genie_workflow as wf
from scaffold.durable.genie_versions import RECOVERY_VERSION
from scaffold.runner import genie_notes as notes
from scaffold.runner.genie_documents import digest, encode, read, require, sha

SCOPE = "W28-NOTES:synthetic-a2:offline:md+pdf:v1"
LEGACY = "92395e9b8a3b2cd2a0cabe3d20c193b0c615696c72391e1e50b60e5f4223c791"


# Session 15 and 7ce978b shared the Notes sources and app identity. The reviewed
# file_pack source was checked out as CRLF on Windows and LF in the a2 tree.
PREVIOUS_NOTES = "039eedba7d779e59fa1191c882fe1330b97e1178227d9eba97e826a0575c2bb6"
PREVIOUS_PACKERS = (
    "5d009c7cf1e0233c9442baa2c05d30fbf7bdd8912348b3aa33b70ff6eac48cec",
    "ee9b79105e7daa3847e41b335aa213274d4a7099aae9ffd239cd72e9cc4df2c1",
)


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
    if re.fullmatch(notes.LAB, pair):
        spec["manifest"] = digest(spec["inputs"])
    if "-deadlines-" in name:
        spec.update(recipe_id="deadlines", request=notes.CORRECTION,
                    supersedes="wo-" + name.rsplit("-", 1)[1], revision=2)
    spec["intent"] = intent(spec)
    return spec


def intent(spec):
    return digest({k:v for k, v in spec.items() if k not in ("intent", "application")})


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
    notes.SOURCES.home = home
    wf.doc = notes
    wf.plan = plan
    journey = Notes(home, host)
    journey.scope = SCOPE
    return journey


class Notes(wf.Journey):
    def previous_delivery(self, rec):
        if (self.scope != SCOPE or rec["checkpoint"] != "committed" or
                rec["state"] not in {"ACCEPTED", "WITHDRAWN"} or
                (rec["state"] == "ACCEPTED" and (not rec["committed"] or rec.get("tombstone"))) or
                (rec["state"] == "WITHDRAWN" and not rec.get("tombstone"))):
            return False
        # The withdrawn form is only for retrying cleanup of a formerly committed export.
        spec = rec["spec"]
        pair, _ = notes.parse(spec["recipe"])
        if pair not in notes.PAIRS or spec["application"] != RECOVERY_VERSION:
            return False
        expected = plan(spec["recipe"], SCOPE)
        expected["application"] = RECOVERY_VERSION
        expected["capabilities"][1]["digest"] = PREVIOUS_NOTES
        for packer in PREVIOUS_PACKERS:
            expected["capabilities"][2]["digest"] = packer
            expected["intent"] = intent(expected)
            if encode(spec) == encode(expected):
                return True
        return False

    def parent(self, pair):
        matches = [j for j in self.ids() if self.get(j)["spec"]["recipe"] == pair + "-compare"]
        require(len(matches) == 1, "comparison required")
        rec = self.get(matches[0])
        require(rec["state"] == "ACCEPTED" and rec["committed"] and not rec.get("tombstone"),
                "comparison consent unavailable")
        return rec["job"]

    def request(self, action, args):
        if action == "sample":
            require(not args, "sample takes no arguments")
            pair = "lab" + secrets.token_hex(4)
            for i, raw in enumerate(notes.sample(pair), 1):
                path = self.home / f"{pair}-v{i}.txt"
                wf.create(path, raw, lambda: self.allow("submit", path, sha(raw)))
            name = pair + "-compare"
        elif action == "correct":
            require(len(args) == 2 and args[1] == notes.CORRECTION, "use the exact deadline correction")
            jid = args[0]
            rec = self.get(jid)
            pair = rec["spec"]["pair"]
            require(re.fullmatch(notes.LAB, pair) and rec["spec"]["recipe"] == pair + "-compare"
                    and rec["state"] in {"QUEUED", "HELD", "CLAIMED", "STAGED", "CANCELLED"}
                    and not (self.home / jid / "saved").exists(), "correction unavailable")
            name = pair + "-deadlines-" + jid[3:]
            notes.extract(name)
            if rec["state"] != "CANCELLED":
                self.replacing = jid
                try:
                    self.control(jid, "cancel")
                finally:
                    self.replacing = None
            self.check_revision(plan(name, self.scope))
        elif action == "ask":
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

    def update(self, old, state, action, **changes):
        # Record consent for the exact successor in the same fenced Store transition as cancellation.
        if state == "CANCELLED" and old["job"] == getattr(self, "replacing", None):
            changes["correction"] = notes.CORRECTION
        return super().update(old, state, action, **changes)

    def check_revision(self, spec):
        if "supersedes" in spec:
            old = self.get(spec["supersedes"])
            require(old["spec"]["recipe"] == spec["pair"] + "-compare" and old["state"] == "CANCELLED"
                    and old.get("correction") == notes.CORRECTION
                    and old["tombstone"] and old["spec"]["inputs"] == spec["inputs"]
                    and not (self.home / old["job"] / "saved").exists(), "superseded target conflict")

    def slides(self, jid):
        report = self.reopen(jid)
        require(report["recipe"] == "deadlines", "deadline checklist required")
        return dict(job=jid, artifact=report["artifact"],
                    slides=[dict(title=c["kind"], citations=notes.citations([c])) for c in report["changes"]])

    def healthy(self, rec, *, reopening=False):
        self.check_revision(rec["spec"])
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
        self.check_revision(ticket["spec"])
        if ticket["spec"]["selected"]:
            self.parent(ticket["spec"]["pair"])
        return super().permit(ticket, operation, path)

    def control(self, jid, action):
        result = super().control(jid, action)
        spec = self.get(jid)["spec"]
        if action == "withdraw" and not spec["selected"]:
            for other in self.ids():
                child = self.get(other)["spec"]
                if child["pair"] == spec["pair"] and (child["selected"] or child.get("supersedes") == jid):
                    super().control(other, "withdraw")
        return result

    def reopen(self, jid):
        result = super().reopen(jid)
        rec = self.get(jid)
        data = notes.evidence(rec["spec"]["recipe"], jid)
        require(data["citations"] == result["passages"] and rec["state"] == "ACCEPTED", "changed comparison")
        return dict(result, **{key:data[key] for key in ("pair", "recipe", "changes", "selected", "fixture",
                                                         "notice", "model_summary", "input_windows")})
