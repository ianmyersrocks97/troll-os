"""Linux bindings for the unmodified, pinned W28 Journey in a single worker."""
import ctypes
import os
from pathlib import Path
import stat

from hive import decision_gateway
from scaffold.durable import genie_workflow as wf
from scaffold.runner import genie_documents as doc
from scaffold.runner.genie_documents import digest, require, sha

POLICY = b"policy_version: 1\n"
NOTES = ("v1.md", "v2.md")
SCOPE = wf.CONSENT


def read(path, limit=131072):
    require(path.resolve(strict=True) == path, "indirect input")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        s = os.fstat(f.fileno())
        require(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and s.st_size <= limit, "unsafe file")
        raw = f.read(limit + 1)
        require(len(raw) == s.st_size and os.path.samestat(s, path.lstat()), "changed file")
        return raw


def directory(path):
    s = path.lstat()
    require(path.resolve(strict=True) == path and stat.S_ISDIR(s.st_mode)
            and s.st_uid == os.getuid() and not s.st_mode & 0o077, "private directory required")
    return s


def publish(source, target, check):
    """Linux renameat2(RENAME_NOREPLACE), then sync affected directories."""
    rename = ctypes.CDLL(None, use_errno=True).renameat2
    check()
    if rename(-100, os.fsencode(source), -100, os.fsencode(target), 1):
        raise OSError(ctypes.get_errno(), "publication conflict")
    for p in {source.parent, target.parent}:
        fd = os.open(p, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def connect(home, release):
    # One isolated Linux interpreter. Bind only platform operations, project
    # inputs and application identity. Keep W04 permission checks and S05 intact.
    wf.read = doc.read = read
    wf.stage._directory = directory
    wf.stage._gateway_module = lambda: decision_gateway
    wf.publish = publish
    doc.TITLES = {"compare": "What changed in the booking deadline?",
                  "checklist": "Check the booking deadlines"}
    doc.SOURCES = {}
    for recipe, labels in (("compare", ("April · before", "May · after")),
                           ("checklist", ("Check April", "Check May"))):
        rows = []
        for filename, label in zip(NOTES, labels):
            path = "os-image/hive/notes/" + filename
            rows.append((path, sha(read(doc.ROOT / path)), "booking closes", 3, label))
        doc.SOURCES[recipe] = tuple(rows)

    def plan(name, scope):
        spec = wf._binding(name, scope, release, sha(read(Path(doc.__file__))))
        for capability in spec["capabilities"]:
            capability.update(devices=["Linux local"], rollback="prior pinned image")
        spec["intent"] = digest({k: v for k, v in spec.items() if k != "intent"})
        return spec

    wf.plan = plan
    wf.awake(home)
    directory(home)
    policy = home / "policy.yaml"
    if not policy.exists():
        require(not any(home.iterdir()), "policy missing from existing state")
        wf.create(policy, POLICY, lambda: wf.awake(home))
    require(read(policy) == POLICY, "policy changed")
    return Notebook(home, wf.files.FileHost(home))


class Notebook(wf.Journey):
    ticket = None

    def retrieve(self, jid):
        previous = self.get(jid)
        if previous["state"] in {"HELD", "ACCEPTED"}:
            return
        ticket = self.claim(previous)
        self.ticket = ticket
        try:
            for i in (1, 2):
                self.rank(ticket, i)
            rows, proof = self.accepted(ticket)
            self.update(self.fence(ticket), "HELD", "compose", checkpoint="retrieved",
                        passages=rows, proof=proof, lease=None)
        finally:
            self.ticket = None

    def continue_once(self, jid):
        rec = self.get(jid)
        if rec["state"] == "ACCEPTED":
            return True
        require(rec["state"] in {"HELD", "QUEUED"} | wf.BUSY and rec.get("proof"),
                "retrieve both passages before resuming")
        if rec["state"] == "HELD":
            self.control(jid, "resume")
        ticket = self.claim(self.get(jid))
        rows, proof = self.accepted(ticket)
        require((rows, proof) == (rec["passages"], rec["proof"]), "checkpoint evidence changed")
        proposal = rec.get("proposal") or self.stage(ticket, None)
        artifact = self.commit(ticket, proposal, None)
        rec = self.permit(ticket, "accept", self.home / jid / "saved")
        self.update(rec, "ACCEPTED", "open", checkpoint="committed", committed=True,
                    artifact=artifact, lease=None, error=None)
        return False

    def document(self, jid):
        result = self.reopen(jid)
        rec = self.get(jid)
        require(result["passages"] == rec["passages"] and result["verdict"] == rec["proof"],
                "checkpoint evidence changed")
        folder = self.home / jid
        if "edited" in rec:
            raw = read(folder / ("edit-" + rec["edited"] + ".md"))
            require(sha(raw) == rec["edited"], "edited bytes changed")
        else:
            raw = read(folder / "saved/report.md")
            if rec["spec"]["recipe"] == "checklist":
                raw = raw.replace(b"## Check ", b"- [ ] Check ")
        return dict(markdown=raw.decode(), sha256=sha(raw), revision=rec.get("revision", 0))

    def save(self, jid, markdown, expected):
        current = self.document(jid)
        require(type(markdown) is str and markdown.strip() and "\x00" not in markdown
                and len(markdown.encode()) <= 16384 and type(expected) is int and expected >= 0, "invalid edit")
        raw = markdown.encode()
        pin = sha(raw)
        if current["sha256"] == pin:
            return True
        require(current["revision"] == expected, "revision changed, reopen first")
        old = self.get(jid)
        path = self.home / jid / ("edit-" + pin + ".md")
        wf.create(path, raw, lambda: self.allow("save", path, digest([jid, expected, pin])))
        require(read(path) == raw, "save verification failed")

        def attach(row):
            require(row == {k: v for k, v in old.items() if k != "event_cursor"}, "stale edit")
            row.update(edited=pin, revision=expected + 1)

        with self.store() as s:
            s.commit_record("genie/" + jid, job_id="delivery/" + jid, event_type="genie.edit",
                            event_id=f"genie.edit.{jid}.{expected}.{pin}", fence={"requirement_revision": 1},
                            mutate=attach)
        require(self.document(jid)["sha256"] == pin, "edit not committed")
        return False

    def describe(self, jid):
        rec = self.get(jid)
        out = self.summary(jid)
        out["checkpoint"] = rec["checkpoint"]
        if rec["state"] == "ACCEPTED":
            out.update(self.document(jid))
        if rec.get("proof") and not rec.get("tombstone"):
            rows, proof = self.accepted(rec)
            require((rows, proof) == (rec["passages"], rec["proof"]), "invalid evidence")
            out.update(passages=rows, proof=proof)
        return out

    def request(self, req):
        op = req["op"]
        duplicate = False
        if op == "health":
            ids = self.ids()
            return dict(last=self.describe(ids[-1]) if ids else None, jobs=ids)
        if op == "start":
            require(req["scope"] == SCOPE and req["sources"] == list(NOTES)
                    and req["recipe"] in doc.SOURCES, "select the two packaged notes and authorize offline use")
            ack = self.submit(req["recipe"])
            jid, duplicate = ack["job"], ack["duplicate"]
            if not self.get(jid).get("proof"):
                self.retrieve(jid)
        else:
            jid = req["job"]
            rec = self.get(jid)
            if op == "pause":
                duplicate = rec["state"] == "HELD"
                require(rec["state"] not in wf.FINAL, "task ended")
                self.retrieve(jid)
            elif op == "resume":
                duplicate = self.continue_once(jid)
            elif op == "cancel":
                duplicate = rec["state"] == "CANCELLED"
                if not duplicate:
                    self.control(jid, "cancel")
            elif op == "save":
                duplicate = self.save(jid, req["markdown"], req["revision"])
            elif op == "reopen":
                require(rec["state"] == "ACCEPTED", "resume before reopening")
            elif op != "review":
                raise ValueError("unsupported action")
        return dict(task=self.describe(jid), duplicate=duplicate)
