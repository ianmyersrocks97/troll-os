"""Single sealed HIVE owner per restart. DBOS cannot supply text, paths, or proposals."""
import os
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract as c
import guest_env as env
import recovery


def binding(record, recipe, release):
    spec = record["spec"]
    c.need(not record.get("tombstone") and spec["recipe"] == c.recipe(recipe)
           and spec["scope"] == c.SCOPE and spec["application"] == c.PAYLOAD
           and spec["inputs"] == c.NOTES, "foreign-input")
    return c.start(dict(job=record["job"], intent=spec["intent"], version=c.version(release)))


def verdict(value):
    c.need(type(value) is str and value.startswith("hive:verdict:"), "verdict")
    return c.digest(value.removeprefix("hive:verdict:"))


def verify_sources(rows):
    c.need(type(rows) is list and len(rows) == 2, "passages")
    for row, (name, pin) in zip(rows, c.NOTES.items(), strict=True):
        lines = env.frozen(c.PRODUCT / name, pin).splitlines(keepends=True)
        offset, body = sum(map(len, lines[:2])), lines[2].rstrip(b"\r\n")
        c.need(row["path"] == name and row["sha256"] == pin and row["line"] == 3 and row["offset"] == offset
               and row["length"] == len(body) and row["text"].encode("utf-8") == body, "source-bytes")


def publication(book, jid, complete):
    rec = book.get(jid)
    c.need(rec["state"] == ("ACCEPTED" if complete else "STAGED")
           and rec["committed"] is complete and not rec.get("edited") and not rec.get("tombstone"), "delivery")
    book.healthy(rec, reopening=complete)
    saved = book.home / jid / "saved"
    env.private(saved)
    proposal = rec["proposal"]
    rows, receipt = book.inspect(rec, saved, proposal)
    verify_sources(rows)
    proof = rec["proof"]
    c.need(rec["passages"] == rows and receipt["verdict"] == proof
           and len(proof["verdicts"]) == len(proof["permissions"]) == 2
           and receipt["usage"]["model_calls"] == receipt["usage"]["paid_usd"] == 0
           and receipt["routes_used"] == ["pantheon.lexrank", "HIVE-049", "HIVE-023"], "delivery-proof")
    members = {}
    for name in ("report.md", "report.html", "evidence.json", "receipt.json"):
        path = saved / name
        stat = path.lstat()
        pin = proposal["digest"] if name == "receipt.json" else receipt["members"][name]
        c.need(path.resolve(strict=True) == path and stat.st_nlink == 1 and stat.st_size <= 131072
               and c.sha(path.read_bytes()) == c.digest(pin), "delivery-bytes")
        members[name] = [pin, stat.st_dev, stat.st_ino, stat.st_mtime_ns]
    with book.store() as store:
        accepted = sum(e["event_type"] == "genie.accepted" for e in store.iter_events("delivery/" + jid))
        c.need(accepted == int(complete), "duplicate-acceptance")
    hashes = [verdict(s) for s in proof["verdicts"]] + [c.sha(c.encode(proposal)), c.digest(proposal["artifact"])]
    return dict(job=jid, intent=rec["spec"]["intent"], hashes=hashes, members=members, database=rec["database"])


def effect(book, ticket, step):
    """Only these four native actions can cross the pipe. Reuse W04/S05 and the W28 lease."""
    jid = ticket["job"]
    c.stop(book.home)
    rec = book.fence(ticket)
    with book.store():
        if step in ("rank1", "rank2"):
            book.ticket = ticket
            try:
                return verdict(book.rank(ticket, 1 if step == "rank1" else 2))
            finally:
                book.ticket = None
        if step == "seal":
            rows, proof = book.accepted(ticket)
            verify_sources(rows)
            book.update(rec, "CLAIMED", "make", checkpoint="retrieved", passages=rows, proof=proof)
            proposal = book.stage(ticket, None)
            return c.sha(c.encode(proposal))
        c.need(step == "deliver", "effect")
        c.need(rec["proposal"]["folder"] == "files-" + jid[3:], "stage-identity")
        return c.digest(book.commit(ticket, rec["proposal"], None))


def operate(book, child, phase, start, prior):
    fresh = phase == "interrupt"
    jid = start["job"]
    before = book.get(jid)
    c.need(before["state"] == ("QUEUED" if fresh else "STAGED")
           and before["attempt"] == (0 if fresh else 1), "attempt")
    db = recovery.database(book.home, start, before["database"])
    if fresh:
        c.need(db.stat().st_size == 0, "unexpected-state")
    else:
        c.need(publication(book, jid, False) == prior, "recovery-identity")
        recovery.verify(db, start, prior["hashes"], False)

    budget = c.headroom(book.home)
    ticket = book.claim(before)
    folder = book.home / jid
    book.healthy(ticket)
    book.permit(ticket, "workflow", folder)
    hashes = [] if fresh else list(prior["hashes"][:3])
    c.send(child.stdin, dict(phase=phase, submission=start, identity=before["database"],
                             prior=[] if fresh else prior["hashes"]))
    for op in c.OPS if fresh else c.OPS[3:]:
        request = c.read(child.stdout)
        c.action(request, op, hashes[2] if op == "deliver" else None)
        if op == "deliver":
            c.need(c.sha(c.encode(book.fence(ticket)["proposal"])) == hashes[2], "seal-drift")
        value = effect(book, ticket, op)
        hashes.append(value)
        c.send(child.stdin, {"step": op, "hash": value})
    if not fresh:
        result = c.read(child.stdout)
        c.need(result == {"step": "finished", "hash": hashes[3]}, "dbos-result")
    child.stdin.close()
    c.need(child.stdout.read(1) == b"" and child.wait(timeout=6) == (75 if fresh else 0), "dbos-exit")
    book.healthy(ticket)
    current = publication(book, jid, False)
    c.need(current["hashes"] == hashes and (fresh or current == prior), "changed-delivery")
    db = recovery.database(book.home, start, ticket["database"])
    recovery.verify(db, start, hashes, not fresh)
    if not fresh:
        rec = book.permit(ticket, "accept", folder / "saved")
        book.update(rec, "ACCEPTED", "open", checkpoint="committed", committed=True, artifact=hashes[3],
                    lease=None, error=None)
        c.need(publication(book, jid, True) == current, "acceptance-changed")
    return current, budget


def phase(request, home, release, child, inventory):
    # Container-level UID and root checks precede direct use of the existing lab Worker API.
    env.confine(home)
    yaml_version = env.activate("hive", inventory)
    from scaffold.workspace import linux_genie as controller
    worker = controller.Worker(home, True)
    identity = controller.validate(home, True)
    c.need(controller.release() == c.PAYLOAD, "release")
    worker.initialize(identity, c.PAYLOAD)
    book = worker.book
    recipe = c.recipe(request["recipe"])
    role = request["phase"]
    prior = request["prior"]
    c.need(book.scope == c.SCOPE and not book.local, "scope")
    if role == "interrupt":
        c.need(prior is None and not book.ids(), "nonempty-home")
        # Input parity with the existing v1 endpoint. Its automatic resume would bypass DBOS.
        parsed = controller.parse(c.encode(dict(v=1, op="start", recipe=recipe, scope=c.SCOPE,
                                                 sources=["v1.md", "v2.md"], question=controller.QUESTIONS[recipe])))
        c.need(parsed["recipe"] == recipe and parsed["scope"] == book.scope, "fixture-request")
        ack = book.submit(recipe)
        c.need(not ack["duplicate"], "duplicate-job")
        jid = ack["job"]
    else:
        jid = prior["job"]
    c.need(book.ids() == [jid], "jobs")
    start = binding(book.get(jid), recipe, release)
    if role == "reopen":
        current = publication(book, jid, True)
        c.need(current == prior, "reopen-drift")
        path = recovery.database(home, start, current["database"])
        recovery.verify(path, start, current["hashes"], True)
        before = book.get(jid)
        task = book.request(dict(op="reopen", job=jid))["task"]
        c.need(task["digest"] == current["hashes"][3] and task["revision"] == 0
               and task["attempts"] == task["generation"] == 2
               and task["state"] == "ACCEPTED" and book.get(jid) == before, "native-reopen")
        raw = (home / jid / "saved/report.md").read_bytes()
        if recipe == "checklist":
            raw = raw.replace(b"## Check ", b"- [ ] Check ")
        c.need(task["markdown"].encode() == raw and task["sha256"] == c.sha(raw), "document-readback")
        budget = None
    else:
        current, budget = operate(book, child, role, start, prior)
    c.need(controller.validate(home, True) == identity and controller.release() == c.PAYLOAD, "postflight")
    return dict(phase=role, recipe=recipe, result=current, budget=budget, yaml=yaml_version)


def main():
    release = env.bootstrap("hive_phase.py", child=True)
    home = Path.cwd()
    request = c.read(sys.stdin.buffer)
    c.need(sys.stdin.buffer.read(1) == b"" and set(request) == {"recipe", "phase", "prior", "seal"}
           and request["phase"] in c.PHASES and c.recipe(request["recipe"])
           and c.digest(request["seal"]) == env.state_seal(home), "phase-request")
    if request["phase"] == "interrupt":
        c.need(request["prior"] is None and not any(home.iterdir()), "initial-home")
    inventory = env.material()
    child = None
    with os.fdopen(os.dup(1), "wb", buffering=0) as out:
        os.dup2(2, 1)
        try:
            if request["phase"] != "reopen":
                child = env.spawn("workflow.py", home)
            result = phase(request, home, release, child, inventory)
            c.send(out, result)
        finally:
            env.finish(child)


if __name__ == "__main__":
    main()
