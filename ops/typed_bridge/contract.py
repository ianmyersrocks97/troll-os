"""Closed packet grammar and bounded, path-free projection for a local desktop."""
from hashlib import sha256
import json
import re

SCHEMA = "typed-bridge-v1"
MAX_INPUT = 512
MAX_OUTPUT = 24 * 1024
MAX_MARKDOWN = 8192
PAIR = ("harbor", "orchard")
IDS = ("C1", "C2", "C3")
SIDES = ("before", "after")
KEYS = {
    "compare": ("pair",),
    "checklist": ("job", "selected"),
    "open": ("job",),
    "cite": ("job", "change", "side"),
    "status": (),
    "restart": (),
}
SAFETY = dict(schema=SCHEMA, fixture=True, activation=False, production_admission="BLOCKED", model_calls=0)
MESSAGES = {
    "bad_request": "Use a supported sample, job and selection.",
    "bad_launcher": "The local Notes runtime could not be verified.",
    "busy": "A local Notes operation is already running. Try status shortly.",
    "stopped": "Notes processing is paused by a local stop flag.",
    "unavailable": "This job or its verified files are unavailable. Check status.",
    "missing_side": "There is no cited passage on that side of this change.",
    "pending": "The job has no verified result yet. Check status before restarting.",
    "timeout": "Notes took too long. Check status before retrying.",
}


class Refusal(ValueError):
    pass


def require(condition, why="unavailable"):
    if not condition:
        raise Refusal(why)


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


def output(data):
    raw = encode(data) + b"\n"
    require(len(raw) <= MAX_OUTPUT)
    return raw


def failure(reason):
    reason = reason if reason in MESSAGES else "unavailable"
    return output(dict(SAFETY, ok=False, error=reason, message=MESSAGES[reason]))


def _unique(entries):
    require(len(entries) == len(dict(entries)), "bad_request")
    return dict(entries)


def _number(_text):
    raise Refusal("bad_request")


def job(value):
    return type(value) is str and re.fullmatch("wo-[a-f0-9]{16}", value) is not None


def digest(value):
    return type(value) is str and re.fullmatch("[a-f0-9]{64}", value) is not None


def selection(value):
    return type(value) is list and len(value) == 2 and all(c in IDS for c in value) and value[0] != value[1]


def parse(raw):
    """Decode exactly one object. The caller already limits the pipe read."""
    require(type(raw) is bytes and 0 < len(raw) <= MAX_INPUT, "bad_request")
    try:
        packet = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_int=_number,
                            parse_float=_number, parse_constant=_number)
    except (ValueError, RecursionError):
        raise Refusal("bad_request") from None
    require(type(packet) is dict and packet.get("schema") == SCHEMA, "bad_request")
    action = packet.get("action")
    require(type(action) is str and action in KEYS and set(packet) == {"schema", "action", *KEYS[action]},
            "bad_request")
    if "job" in packet:
        require(job(packet["job"]), "bad_request")
    if action == "compare":
        require(packet["pair"] in PAIR, "bad_request")
    if action == "checklist":
        require(selection(packet["selected"]), "bad_request")
    if action == "cite":
        require(packet["change"] in IDS and packet["side"] in SIDES, "bad_request")
    return packet


def command(packet):
    action = packet["action"]
    if action == "compare":
        return [action, packet["pair"]]
    if action == "checklist":
        return [action, packet["job"], *packet["selected"]]
    if action in ("cite", "open"):
        # A citation is projected only after verifying the complete report.
        return ["open", packet["job"]]
    require(action in ("status", "restart"))
    return [action]


def inventory(result):
    rows = result["jobs"]
    require(type(rows) is list and len(rows) <= 8)
    seen, recipes, cards = set(), set(), []
    for row in rows:
        jid = row["job"]
        require(job(jid) and jid not in seen)
        seen.add(jid)
        state = row["state"]
        require(state in ("QUEUED", "CLAIMED", "STAGED", "HELD", "PARKED", "ACCEPTED", "CANCELLED", "WITHDRAWN"))
        require(row["verified"] is (state == "ACCEPTED") and type(row["attempts"]) is int
                and 0 <= row["attempts"] <= 3)
        if row["verified"]:
            require(row["attempts"] > 0 and digest(row["receipt_sha256"]))
        match = re.fullmatch(r"(harbor|orchard)-(compare|checklist-c([12])-c([23]))", row["recipe"])
        require(match and row["recipe"] not in recipes)
        recipes.add(row["recipe"])
        pair, _, one, two = match.groups()
        selected = ["C" + one, "C" + two] if one else []
        require(not selected or selection(selected))
        cards.append(dict(job=jid, pair=pair, recipe="checklist" if selected else "compare", selected=selected,
                          state=state, attempts=row["attempts"], verified=row["verified"]))
    return {"jobs": cards}


def source(row, expected, raw):
    path, pin = expected
    require(row["path"] == path and row["sha256"] == pin == sha256(raw).hexdigest())
    require(all(type(row[k]) is int for k in ("line", "length", "offset")))
    lines = raw.splitlines(keepends=True)
    require(1 <= row["line"] <= len(lines) and 0 < row["length"] <= 512)
    index = row["line"] - 1
    line = lines[index].rstrip(b"\r\n")
    require(row["offset"] == sum(map(len, lines[:index])) and row["length"] == len(line))
    text = line.decode("utf-8")
    require(row["text"] == text and text.isprintable() and text.isascii())
    short = path.rsplit("/", 1)[-1]
    require(re.fullmatch(r"(harbor|orchard)-v[12]\.txt", short))
    return dict(file=short, sha256=pin, line=index+1, offset=row["offset"], length=len(line), text=text)


def report(packet, result, home, notes):
    """Only original verified bytes may cross this boundary. Never follow a returned path."""
    action = packet["action"]
    if result.get("state") in ("QUEUED", "CLAIMED", "STAGED", "HELD", "PARKED"):
        raise Refusal("pending")
    require(result["verified"] is True and result["state"] == "ACCEPTED")
    jid, pair, selected, parent = (result[k] for k in ("job", "pair", "selected", "parent"))
    require(job(jid) and pair in PAIR)
    require((selected == [] and parent is None)
            or (selection(selected) and selected == sorted(selected) and job(parent) and parent != jid))
    kind = "checklist" if selected else "compare"
    name = pair + "-" + kind + "".join("-" + c.lower() for c in selected)
    require(result["recipe"] == kind)
    if action == "compare":
        require(not selected and packet["pair"] == pair)
    elif action == "checklist":
        require(parent == packet["job"] and selected == sorted(packet["selected"]))
    else:
        require(action in ("open", "cite") and jid == packet["job"])

    # The CLI already reopened through W28, HIVE, DBOS and the G1 observer.
    # Independently match the exact request and regenerated export against the seal.
    checked = result["proof"]
    require(checked["job"] == jid and type(checked["acceptances"]) is int and checked["acceptances"] == 1
            and type(checked["model_calls"]) is int and checked["model_calls"] == 0
            and checked["dbos_steps"] == ["rank", "rank", "seal", "deliver"])
    saved = home / jid / "saved"
    require(result["report"] == str(saved / "report.md"))
    data = notes.evidence(name, jid)
    require(data["fixture"] is True and data["model_summary"] is None
            and encode(data["changes"]) == encode(result["changes"]))
    files = notes.render(name, jid, data["citations"])
    require(notes.verify(name, jid, files) == data["citations"])
    require(checked["members"] == {k: sha256(v).hexdigest() for k, v in files.items()})
    markdown = notes.read(saved / "report.md", MAX_MARKDOWN)
    require(markdown == files["report.md"] and 0 < len(markdown) <= MAX_MARKDOWN)
    receipt = notes.read(saved / "receipt.json")
    require(sha256(receipt).hexdigest() == checked["receipt_sha256"])
    seal = json.loads(receipt)
    require(seal["work_id"] == jid and seal["status"] == "PASS" and seal["members"] == checked["members"]
            and seal["artifact"] == checked["artifact"])
    text = markdown.decode("utf-8")
    require(all(c == "\n" or " " <= c <= "~" for c in text) and all(c not in text for c in ("\\", "://", "<", ">")))

    rows = []
    sources = notes.SOURCES[name]
    require([row["id"] for row in data["changes"]] == (selected or list(IDS)))
    for change in data["changes"]:
        require(change["kind"] in ("Added", "Changed", "Removed"))
        row = dict(id=change["id"], kind=change["kind"])
        for index, side in enumerate(SIDES):
            path, pin = sources[index]
            require(path == f"{notes.BASE}/{pair}-v{index+1}.txt" and digest(pin))
            value = change[side]
            row[side] = None if value is None else source(value, (path, pin), notes.read(notes.ROOT / path, 4096))
        rows.append(row)
    if action == "cite":
        change, side = packet["change"], packet["side"]
        passage = next((r[side] for r in rows if r["id"] == change), None)
        require(passage is not None, "missing_side")
        return dict(job=jid, verified=True, change=change, side=side, source=passage)
    return dict(job=jid, state="ACCEPTED", verified=True, pair=pair, recipe=kind, selected=selected, parent=parent,
                changes=rows, markdown=text, markdown_sha256=checked["members"]["report.md"],
                receipt_sha256=checked["receipt_sha256"])
