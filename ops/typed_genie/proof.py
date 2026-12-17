"""Independent projection of reopened, locally verified compute-only deliveries."""
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import re
import sqlite3

from ops.typed_genie.host import RELEASE, require


def changes(sources):
    """Derive the complete multiset delta from original byte lines, independently of Notes.

    The two admitted fixture pairs have one date replacement each. Refuse
    ambiguous pairings instead of guessing or using an expected-answer file.
    """
    sides = []
    for path, pin, raw in sources:
        require(sha256(raw).hexdigest() == pin)
        rows, offset = [], 0
        for line, block in enumerate(raw.splitlines(keepends=True), 1):
            content = block.rstrip(b"\r\n")
            rows.append(dict(path=path, sha256=pin, line=line, offset=offset, length=len(content),
                             text=content.decode("utf-8")))
            offset += len(block)
        sides.append(rows)
    left, right = sides
    common = Counter(r["text"] for r in left) & Counter(r["text"] for r in right)

    def distinct(rows):
        skip = common.copy()
        for row in rows:
            if skip[row["text"]]:
                skip[row["text"]] -= 1
            else:
                yield row

    def dated(row):
        return re.sub(r"\b[0-9]{4}-[0-9]{2}-[0-9]{2}\b", "#", row["text"])

    remaining = list(distinct(right))
    result = []
    for old in distinct(left):
        matches = [r for r in remaining if dated(r) == dated(old)]
        require(len(matches) <= 1)
        after = matches[0] if matches else None
        if after:
            remaining.remove(after)
        result.append(("Changed" if after else "Removed", old, after))
    result.extend(("Added", None, new) for new in remaining)
    return [dict(id=f"C{i}", kind=kind, before=before, after=after)
            for i, (kind, before, after) in enumerate(result, 1)]


def audit(owner, job, *, parent=False):
    """Reopen, compare source bytes, inspect HIVE and DBOS, then reopen once more."""
    from ops import g1_journey as adapter, g1_journey_trial as trial
    from scaffold.runner import genie_notes as notes

    rec = owner.record(job)
    spec = rec["spec"]
    require(rec["state"] == "ACCEPTED" and rec["committed"] is True and not rec["lease"]
            and not rec.get("tombstone"), "output unavailable")
    require(type(rec["attempt"]) is int and 1 <= rec["attempt"] <= 3
            and rec["attempt"] == rec["generation"] and rec["checkpoint"] == "committed")
    recipe, pair, selected = spec["recipe"], spec["pair"], spec["selected"]
    require(not parent or not selected)
    opened = owner.command("open", job)
    saved = owner.home / job / "saved"
    require(opened["path"] == str(saved) and opened["artifact"] == rec["artifact"])
    original = [(path, pin, notes.read(RELEASE / path, 4096)) for path, pin in notes.SOURCES[recipe]]
    expected = changes(original)
    parent_job = None
    if selected:
        parent_job = owner.journey.parent(pair)
        comparison = audit(owner, parent_job, parent=True)
        require(comparison["pair"] == pair and comparison["changes"] == expected)
        expected = [r for r in expected if r["id"] in selected]
        require([r["id"] for r in expected] == selected)
    require(adapter.encode(expected) == adapter.encode(opened["changes"]), "source mismatch")
    files = {k: notes.read(saved / k, 65536) for k in notes.FILES}
    require(notes.verify(recipe, job, files) == opened["passages"])
    raw = notes.read(saved / "receipt.json")
    receipt = json.loads(raw)
    require(receipt["routes_used"] == ["pantheon.lexrank", "HIVE-049", "HIVE-023"]
            and receipt["verdict"] == opened["verdict"]
            and len(set(receipt["verdict"]["verdicts"])) == 2
            and receipt["input_digest"] == spec["intent"]
            and receipt["members"] == {k: sha256(v).hexdigest() for k, v in files.items()}
            and sha256(raw).hexdigest() == rec["proposal"]["digest"])
    for key in ("model_calls", "paid_usd"):
        require(type(receipt["usage"][key]) is int and receipt["usage"][key] == 0)

    # A worker may be refused before DBOS launch. Count launches independently
    # of W28 dispatch attempts, then let the pinned observer cross-check both DBs.
    uri = (owner.home / job / "dbos.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
        row, = db.execute("SELECT recovery_attempts,name,application_name,serialization FROM workflow_status")
        require(row[1:] == ("execute.<locals>.research", "genie-w28", "portable_json"))
        require(type(row[0]) is int and 1 <= row[0] <= rec["attempt"])
        outputs = db.execute(
            "SELECT workflow_uuid, function_id, serialization, application_name, error, child_workflow_id, "
            "CASE WHEN length(output) <= 1024 THEN output END FROM operation_outputs ORDER BY function_id LIMIT 5")
        expected_outputs = [*receipt["verdict"]["verdicts"], rec["proposal"], rec["artifact"]]
        for index, (step, value) in enumerate(zip(outputs, expected_outputs, strict=True), 1):
            require(step[:-1] == (job, index, "portable_json", "genie-w28", None, None))
            require(type(step[-1]) is str, "step mismatch")
            decoded = json.loads(step[-1])
            require(step[-1] == json.dumps(decoded, separators=(",", ":"))
                    and adapter.encode(decoded) == adapter.encode(value), "step mismatch")
    proof = trial.inspect(owner.home, job, opened, recoveries=row[0]-1)
    require(proof["receipt_sha256"] == rec["proposal"]["digest"] and proof["members"] == receipt["members"])
    packet = adapter.request(job, recipe, opened)
    fallback = adapter.resolve(job, recipe, packet["request_id"], None,
                               reopen=lambda jid: owner.command("open", jid))
    require(fallback["answer_sha256"] is None and fallback["labels"] is None
            and fallback["passages"] == opened["passages"] and fallback["artifact"] == rec["artifact"]
            and owner.record(job) == rec)
    return dict(job=job, state="ACCEPTED", pair=pair, recipe=opened["recipe"], selected=selected,
                parent=parent_job, question=spec["request"], changes=expected, attempts=rec["attempt"],
                report=str(saved / "report.md"), pdf=str(saved / "report.pdf"), verified=True,
                proof=proof, request_id=packet["request_id"],
                request_sha256=sha256(adapter.encode(packet)).hexdigest())
