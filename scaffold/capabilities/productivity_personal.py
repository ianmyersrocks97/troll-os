"""Local household and correspondence operations. No mailbox, network, provider or background job."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from email.parser import BytesParser
from email.policy import SMTP, default
import re
import secrets
from zoneinfo import ZoneInfo

from .core import Blocked
from .productivity_base import (digest, entries, input_text, integer, key, load, read, records, report, require,
                                source, text, tools, write)

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
UTC = timezone.utc

SPECS = {
    81: ("read a saved email|prepare an email draft", "Parse a local single-part EML and prepare a reply draft. Sending and provider receipt checks are unavailable."),
    82: ("draft an instant message", "Select an exact contact and save an unsent message. Provider delivery needs an approved channel."),
    83: ("make an address book|export my contacts", "Local vCard names, phone and email, deduplicated by email. No sync."),
    84: ("add a calendar appointment|create a recurring meeting", "Export occurrences to UTC ICS from a named zone. Ambiguous times or conflicting events need review."),
    85: ("make a checklist|create a task list", "Local text and JSON checklist export, up to 500 tasks with optional dates. No reminders, sync or external task updates."),
    86: ("save a private journal entry", "Single local encrypted note using a separately provisioned note key file. No key recovery or account sync."),
    87: ("organize linked notes|build a notebook", "Plain local text notes with explicit linked IDs and backlinks."),
    88: ("total project time|track working hours", "Offset-stamped closed work intervals. No background timer."),
    89: ("schedule recurring chores|plan my routines", "Local dated schedule at a fixed day interval. No recurring notifications or automation."),
    90: ("find a meeting time|compare free busy calendars", "Intersection of explicitly authorized free intervals. No invitation or booking."),
    91: ("label saved emails|sort my inbox", "Explicit literal subject or sender rules on supplied records. No account access or deletion."),
    92: ("summarize an email thread", "Extractive summaries of explicitly selected messages, with source sentence indices."),
    93: ("draft a reply|compose a thread response", "Reply draft to the last selected sender with a cited excerpt. No delivery."),
    94: ("find tasks in messages|extract due dates", "English cue lines and ISO dates from selected messages or one TXT or Markdown file. Review ambiguous dates and non-task matches. No scheduling."),
    95: ("plan my day from notes", "Timed notes in a single working window. Uses explicit duration tags and busy slots."),
    96: ("search notes by meaning|find related notes", "Local TF-IDF ranking plus supplied concept aliases. Only selected IDs enter the index."),
    97: ("prepare a meeting agenda", "Allocate a fixed minute budget to cited source records. No invitations."),
    98: ("turn meeting captions into minutes|extract meeting action items", "Consented WebVTT captions with speaker tags and time anchors. No uncaptioned speech recognition."),
    99: ("schedule project dependencies|resolve project conflicts", "Greedy single-resource scheduling, explicit dependencies, fixed durations and deadlines. No remote changes."),
    100: ("delegate local tasks|prepare an assistant workflow", "Local note and checklist writes only, with explicit per-operation grants. No provider execution or sends."),
}


def address(value):
    require(re.fullmatch(r"[A-Za-z0-9._+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", text(value, 160)),
            "Enter a single email address without a display name.")
    return value.lower()


def contacts(rows):
    found, duplicates = {}, []
    for row in records(rows, "id name email", 300, unique="id"):
        email = address(row["email"])
        if email in found:
            duplicates.append(row["id"])
            continue
        entry = {"id": row["id"], "name": text(row["name"], 120), "email": email}
        if row.get("phone"):
            require(re.fullmatch(r"\+?[0-9 ()-]{5,28}", row["phone"]))
            entry["phone"] = row["phone"]
        found[email] = entry
    return list(found.values()), duplicates


def _vcard(rows):
    from scaffold.stage6.planning import _fold
    body = []
    for row in rows:
        label = row["name"].replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
        body.extend(["BEGIN:VCARD", "VERSION:4.0", "FN:" + label, "EMAIL:" + row["email"]])
        if row.get("phone"):
            body.append("TEL;VALUE=text:" + row["phone"])
        body.append("END:VCARD")
    return "\r\n".join(_fold(v) for v in body) + "\r\n"


def offset_time(value):
    point = datetime.fromisoformat(text(value, 48))
    require(point.tzinfo is not None and not point.microsecond, "Supply ISO date and time with an explicit offset.")
    return point.astimezone(UTC)


def zone(name):
    require(re.fullmatch(r"[A-Za-z_+-]+(?:/[A-Za-z0-9_+-]+){0,2}", text(name, 64)), "Use a named timezone.")
    return ZoneInfo(name)


def _local_time(day, tz):
    require(day.tzinfo is None and not day.microsecond)
    possible = set()
    for fold in (0, 1):
        utc = day.replace(tzinfo=tz, fold=fold).astimezone(UTC)
        if utc.astimezone(tz).replace(tzinfo=None) == day:
            possible.add(utc)
    require(len(possible) == 1, "Local time is missing or ambiguous at a clock change. Choose another time.")
    return possible.pop()


def intervals(rows):
    result = []
    for row in records(rows, "start end", 500, empty=True):
        start, stop = offset_time(row["start"]), offset_time(row["end"])
        require(start < stop, "A time range ends before it begins.")
        result.append((start, stop))
    return sorted(result)


def _events(d):
    start = datetime.fromisoformat(text(d["local_start"], 24))
    tz = zone(d["zone"])
    days = integer(d["every_days"], 1, 365)
    length = timedelta(minutes=integer(d["minutes"], 1, 1440))
    busy = intervals(d.get("busy", []))
    result = []
    for i in range(integer(d["count"], 1, 100)):
        opening = _local_time(start + timedelta(days=i * days), tz)
        closing = opening + length
        require(not any(opening < end and begin < closing for begin, end in busy),
                "An appointment overlaps an existing busy interval.")
        busy.append((opening, closing))
        result.append({"uid": key(d["id"]) + "-" + str(i) + "@local.invalid", "summary": text(d["title"], 100),
                       "start": opening.replace(tzinfo=None), "end": closing.replace(tzinfo=None)})
    return result


def _tasks(rows):
    items = []
    for row in records(rows, "id task done", 500, unique="id"):
        require(type(row["done"]) is bool)
        due = None if row.get("due") is None else date.fromisoformat(row["due"]).isoformat()
        items.append({"id": row["id"], "task": text(row["task"]), "due": due,
                      "done": row["done"]})
    # Keep the user's order within each day. Undated items follow dated items.
    items.sort(key=lambda r: (r["due"] is None, r["due"]))
    return items


def _checklist(rows):
    return "".join(f"[{'x' if r['done'] else ' '}] " + (r['due'] + "  " if r['due'] else "")
                   + r["task"] + "\n" for r in rows)


def _secret(root, d):
    # Match the existing HV4-01 note envelope. Key material is read from a job-scoped
    # provisioned file, never accepted as conversational input or bundled with the output.
    if d.get("privacy") != "encrypted" or "key_file" not in d or "key" in d or "password" in d:
        raise Blocked("Provide a separate local vault key file through the trusted input surface. Never type keys into a prompt.")
    secret = source(root, d["key_file"], (".key",), 32).read_bytes()
    require(len(secret) == 32)
    return secret


def _next_chores(d):
    today = date.fromisoformat(d["today"])
    rows = []
    for r in records(d["routines"], "id title start every_days completed", 100, unique="id"):
        first = date.fromisoformat(r["start"])
        every = integer(r["every_days"], 1, 365)
        complete = {date.fromisoformat(x) for x in entries(r["completed"], 500, empty=True)}
        require(all(first <= x <= today and (x - first).days % every == 0 for x in complete),
                "A completion does not match the supplied recurrence.")
        due = max(0, (today - first).days // every + 1)
        last = first + timedelta(days=every * (due - 1)) if due else None
        pending = bool(last and last not in complete)
        rows.append({"id": r["id"], "title": text(r["title"]), "completed": len(complete),
                     "missed": max(0, due - len(complete) - int(pending and last == today)),
                     "next": (last if pending else first + timedelta(days=every * due)).isoformat()})
    return rows


def _meeting(d):
    length = timedelta(minutes=integer(d["minutes"], 1, 480))
    people = records(d["attendees"], "id zone authorized free", 30, unique="id")
    attendees = []
    for person in people:
        if person["authorized"] is not True:
            raise Blocked("Every attendee must authorize their provided free/busy intervals.")
        slots = intervals(person["free"])
        require(slots and len(slots) <= 60 and all(a[1] <= b[0] for a, b in zip(slots, slots[1:])),
                "Supply a nonoverlapping list of free intervals per person.")
        attendees.append((person["id"], zone(person["zone"]), slots))
    common = attendees[0][2]
    for _, _, slots in attendees[1:]:
        common = [(max(a, x), min(b, y)) for a, b in common for x, y in slots
                  if max(a, x) + length <= min(b, y)]
    return [{"start": start.isoformat(), "end": (start + length).isoformat(),
             "local_times": {pid: start.astimezone(tz).isoformat() for pid, tz, _ in attendees}}
            for start, end in common if start + length <= end]


def _msg(address_to, subject, body, reply_id=None):
    message = EmailMessage(policy=SMTP)
    message["To"] = address(address_to)
    message["Subject"] = text(subject, 160)
    if reply_id:
        require(re.fullmatch(r"<[A-Za-z0-9_.+-]+@[A-Za-z0-9.-]+>", text(reply_id, 180)))
        message["In-Reply-To"] = reply_id
    message.set_content(text(body, 12000, multiline=True))
    return message.as_bytes()


def _message(root, name):
    msg = BytesParser(policy=default).parsebytes(source(root, name, (".eml",), 1 << 20).read_bytes())
    require(not msg.defects and not msg.is_multipart() and msg.get_content_type() == "text/plain"
            and len(msg.get_all("From", [])) == 1 and len(msg["From"].addresses) == 1
            and len(msg.get_all("Subject", [])) == len(msg.get_all("Message-ID", [])) == 1,
            "Choose a plain-text message with a single sender, subject and message ID.")
    return {"sender": address(msg["From"].addresses[0].addr_spec), "subject": str(msg["Subject"]),
            "id": str(msg["Message-ID"]), "body": text(msg.get_content().strip(), 16000, multiline=True)}


def _selected(d, field):
    allowed = [key(v) for v in entries(d["selected_ids"], 250)]
    items = records(d[field], "id", 500, unique="id")
    found = [row for row in items if row["id"] in allowed]
    require(len(allowed) == len(found), "Select unique IDs present in the supplied local records.")
    return found


def _thread(d):
    messages = _selected(d, "messages")
    for row in messages:
        address(row["sender"])
        text(row["body"], 12000, multiline=True)
        text(row["subject"], 120)
    return messages


def _actions(rows):
    results = []
    for row in rows:
        for line in row["body"].splitlines():
            if not re.search(r"(?i)\b(todo|action|please|must|need to|due|will)\b", line):
                continue
            dates = re.findall(r"\b\d{4}-\d\d-\d\d\b", line)
            ambiguous = bool(re.search(r"(?i)\b(tomorrow|today|next|soon)\b|\b\d{1,2}/\d{1,2}\b", line))
            due = None
            if len(dates) == 1:
                try:
                    due = date.fromisoformat(dates[0]).isoformat()
                except ValueError:
                    pass
            results.append({"source": row["id"], "evidence": line, "due": due, "needs_review": ambiguous or not due})
    return results


def _selected_actions(root, d):
    require(set(d) == {"source"})
    raw = input_text(root, d["source"])
    rows = []
    start = 0
    for index, segment in enumerate(raw.splitlines(keepends=True), 1):
        for candidate in _actions([{"id": f"line{index}", "body": segment}]):
            require(len(rows) < 500, "Choose a shorter document with at most 500 action lines.")
            rows.append({**candidate, "line": index, "start": start, "end": start + len(candidate["evidence"])})
        start += len(segment)
    return {"candidates": rows, "source_sha256": digest(source(root, d["source"])),
            "offset_unit": "decoded characters", "scheduled": False}


def _search(d):
    from sklearn.feature_extraction.text import TfidfVectorizer
    selected = _selected(d, "notes")
    mapping = {}
    aliases = d.get("aliases", {})
    require(isinstance(aliases, dict) and len(aliases) <= 200)
    for alias, concept in aliases.items():
        mapping[key(alias).casefold()] = key(concept).casefold()
    def expand(body):
        words = re.findall(r"\w+", text(body, 20000, multiline=True).casefold())
        return " ".join(mapping.get(w, w) for w in words)
    corpus = [expand(r["text"]) for r in selected]
    model = TfidfVectorizer(token_pattern=r"(?u)\b\w+\b", sublinear_tf=True)
    vectors = model.fit_transform(corpus)
    scores = (vectors @ model.transform([expand(d["query"])]).T).toarray().ravel()
    ranked = sorted([(float(v), row["id"]) for v, row in zip(scores, selected) if v > 0],
                    key=lambda item: (-item[0], item[1]))
    return [{"id": pid, "score": round(score, 7)} for score, pid in ranked[:integer(d["limit"], 1, 50)]]


def _minutes(root, d):
    if d.get("consent") is not True:
        raise Blocked("Confirm permission to process the recording captions.")
    raw = source(root, d["captions"], (".vtt",), 256 << 10).read_text("utf-8-sig")
    blocks = re.split(r"\n[ \t]*\n", raw.strip())
    require(blocks.pop(0).strip() == "WEBVTT" and 1 <= len(blocks) <= 500)
    rows, end = [], 0
    def stamp(value):
        h, m, s, ms = re.fullmatch(r"(\d\d):([0-5]\d):([0-5]\d)\.(\d{3})", value).groups()
        return ((int(h) * 60 + int(m)) * 60 + int(s)) * 1000 + int(ms)
    for i, block in enumerate(blocks):
        timing, sep, words = block.partition("\n")
        start_text, stop_text = timing.split(" --> ")
        start, stop = stamp(start_text), stamp(stop_text)
        require(sep and end <= start < stop)
        end = stop
        cue = re.fullmatch(r"<v ([^<>]{1,70})>([^<>]{1,4000})(?:</v>)?", words.strip())
        require(cue, "Use speaker-tagged WebVTT with HH:MM:SS.mmm timecodes.")
        rows.append({"id": str(i + 1), "speaker": cue[1], "start_ms": start, "end_ms": stop, "body": cue[2].strip()})
    from scaffold.docs_pipeline.local_summary import extractive_summary_contract
    transcript = " ".join(r["body"] for r in rows)
    summary = extractive_summary_contract(transcript, max_sentences=5, max_chars=1800)
    require(summary.get("ok"), "Split long caption passages before summarizing.")
    return {"minutes": rows, "summary": summary["summary"], "actions": _actions(rows)}


def _jobs(n, d):
    if n == 95:
        tasks = []
        for i, note in enumerate(entries(d["notes"], 100)):
            match = re.fullmatch(r"\[(\d{1,3})m\]\s+(.{1,240})", text(note, 250))
            require(match, "Start each note with its estimated duration, for example [20m].")
            tasks.append({"id": str(i + 1), "title": match[2], "minutes": int(match[1]),
                          "deadline": d["end"], "after": [], "project": "day"})
        return tasks
    return records(d["tasks"], "project id title minutes deadline after", 200, unique="id")


def _schedule(n, d):
    cursor, end = offset_time(d["start"]), offset_time(d["end"])
    busy = intervals(d.get("busy", []))
    left = {r["id"]: r for r in _jobs(n, d)}
    done = set()
    planned = []
    while left:
        ready = [row for row in left.values() if set(entries(row["after"], 50, empty=True)) <= done]
        require(ready, "Missing dependency or cycle. No schedule was saved.")
        job = min(ready, key=lambda row: (offset_time(row["deadline"]), row["id"]))
        length = timedelta(minutes=integer(job["minutes"], 1, 960))
        for begin, stop in busy:
            if cursor < stop and cursor + length > begin:
                cursor = stop
        require(cursor + length <= min(end, offset_time(job["deadline"])),
                "The local scheduler could not fit every task before its deadline.")
        planned.append({"id": job["id"], "project": key(job["project"]), "title": text(job["title"]),
                        "start": cursor.isoformat(), "end": (cursor + length).isoformat()})
        cursor += length
        done.add(job["id"])
        del left[job["id"]]
    return planned


def _workflow(root, d):
    allowed = {key(a) for a in entries(d["grants"], 8)}
    if not allowed <= {"save_note", "save_checklist"}:
        raise Blocked("Only a local note or checklist grant can be used.")
    prepared = []
    for i, step in enumerate(records(d["steps"], "id action", 25, unique="id")):
        action = step["action"]
        if action not in allowed:
            raise Blocked("A workflow step lacks explicit permission. Nothing was dispatched.")
        body = text(step["text"], 12000, multiline=True) if action == "save_note" else _checklist(_tasks(step["items"]))
        prepared.append((step["id"], action, f"step-{i+1}.txt", body))
    from .productivity_base import target
    for name in ["receipts.json", *(row[2] for row in prepared)]:
        target(root, name)
    receipts = []
    for sid, action, name, content in prepared:
        write(root, name, content)
        receipts.append({"id": sid, "action": action, "file": name, "sha256": digest(source(root, name))})
    return [report(root, "receipts", receipts)] + [r["file"] for r in receipts]


def operation(n, d, root):
    extra = []
    if n == 81:
        saved = _message(root, d["source"])
        require(address(d["recipient"]) == saved["sender"], "Confirm the original sender as the intended recipient.")
        draft = _msg(saved["sender"], "Re: " + saved["subject"], d["reply"], saved["id"])
        result = {"source": saved, "status": "draft", "sent": False}
        extra.append(write(root, "reply.eml", draft))
    elif n == 82:
        matches = [r for r in records(d["contacts"], "id name", 200, unique="id") if r["id"] == key(d["recipient_id"])]
        require(len(matches) == 1, "Select exactly one contact.")
        result = {"recipient_id": d["recipient_id"], "recipient": text(matches[0]["name"]),
                  "message": text(d["message"], 4096, multiline=True), "sent": False, "status": "draft"}
    elif n == 83:
        people, duplicates = contacts(d["contacts"])
        result = {"contacts": people, "duplicates": duplicates}
        extra.append(write(root, "address-book.vcf", _vcard(people)))
    elif n == 84:
        from scaffold.stage6.planning import DailyPlanner
        ics = DailyPlanner.export_ics(_events(d))
        ics = re.sub(r"(?m)^(DT(?:START|END):\d{8}T\d{6})\r$", r"\1Z\r", ics)
        return {"files": [write(root, "appointments.ics", ics)]}
    elif n == 85:
        result = {"tasks": _tasks(d["tasks"])}
        extra.append(write(root, "checklist.txt", _checklist(result["tasks"])))
    elif n == 86:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        name, nonce = "journal.md.enc", secrets.token_bytes(12)
        key_bytes = _secret(root, d)
        body = text(d["entry"], 64000, multiline=True).encode()
        data = AESGCM(key_bytes).encrypt(nonce, body, name.encode())
        return {"files": [write(root, name, nonce + data)]}
    elif n == 87:
        notes = records(d["notes"], "id title text links", 100, unique="id")
        index = {r["id"]: {"title": text(r["title"]), "file": f"note-{i+1}.txt", "backlinks": []}
                 for i, r in enumerate(notes)}
        for row in notes:
            links = entries(row["links"], 30, empty=True)
            require(set(links) <= index.keys() and len(set(links)) == len(links), "Unknown or repeated note link.")
            index[row["id"]]["links"] = links
            for ref in links:
                index[ref]["backlinks"].append(row["id"])
        for row in notes:
            item = index[row["id"]]
            content = item["title"] + "\n\n" + text(row["text"], 8000, multiline=True)
            links = "".join(f"\n{index[k]['title']} ({index[k]['file']})" for k in item["links"])
            extra.append(write(root, item["file"], content + links))
        result = {"notebook": text(d["notebook"]), "notes": index}
    elif n == 88:
        sessions = records(d["sessions"], "id project start end", 250, unique="id")
        ordered = sorted(sessions, key=lambda s: offset_time(s["start"]))
        totals, previous, result = {}, None, {"sessions": []}
        for row in ordered:
            start, stop = offset_time(row["start"]), offset_time(row["end"])
            require(start < stop and (not previous or start >= previous), "Time ranges must be positive and cannot overlap.")
            project, duration = key(row["project"]), int((stop - start).total_seconds())
            totals[project] = totals.get(project, 0) + duration
            result["sessions"].append({"id": row["id"], "project": project, "seconds": duration,
                                       "start": start.isoformat(), "end": stop.isoformat()})
            previous = stop
        result["project_seconds"] = totals
    elif n == 89:
        result = {"routines": _next_chores(d)}
    elif n == 90:
        result = {"proposed": _meeting(d), "invites_sent": 0}
    elif n == 94 and "source" in d:
        result = _selected_actions(root, d)
    elif n in (91, 92, 93, 94):
        thread = _thread(d)
        if n == 91:
            criteria = records(d["rules"], "field contains label", 40)
            for rule in criteria:
                require(set(rule) == {"field", "contains", "label"} and rule["field"] in ("sender", "subject"))
                text(rule["contains"], 80)
                text(rule["label"], 35)
            result = {"labels": {r["id"]: sorted({rule["label"] for rule in criteria
                       if rule["contains"].casefold() in r[rule["field"]].casefold()}) for r in thread}, "deleted": []}
        elif n == 92:
            from scaffold.docs_pipeline.local_summary import extractive_summary_contract
            result = {"excerpts": []}
            for row in thread:
                summary = extractive_summary_contract(row["body"], max_sentences=2, max_chars=1200)
                require(summary.get("ok"), "Use shorter message sentences to fit the summary.")
                result["excerpts"].append({"source": row["id"], "text": summary["summary"],
                                           "sentences": summary["source_indices"]})
        elif n == 93:
            last = thread[-1]
            recipient = address(d["recipient"])
            require(address(last["sender"]) == recipient, "Confirm the sender of the most recent selected message.")
            excerpt = last["body"].splitlines()[0][:240]
            result = {"to": recipient, "source": last["id"], "excerpt": excerpt, "sent": False}
            content = text(d["reply"], 8000, multiline=True) + "\n\n> " + excerpt
            extra.append(write(root, "response.eml", _msg(recipient, "Re: " + last["subject"], content)))
        else:
            result = {"candidates": _actions(thread)}
    elif n in (95, 99):
        result = {"schedule": _schedule(n, d)}
    elif n == 96:
        result = {"matches": _search(d)}
    elif n == 97:
        budget = integer(d["minutes"], 1, 480)
        rows = records(d["records"], "id subject minutes", 80, unique="id")
        items = [{"source": row["id"], "topic": text(row["subject"], 180), "minutes": integer(row["minutes"], 1, 480)}
                 for row in rows]
        remaining = budget - sum(r["minutes"] for r in items)
        require(remaining >= 0, "The requested agenda exceeds the meeting time.")
        result = {"agenda": items, "remaining_minutes": remaining}
        plain = "\n".join(f"{r['minutes']} min   {r['topic']}   [{r['source']}]" for r in items)
        extra.append(write(root, "agenda.txt", text(d["meeting"]) + "\n\n" + plain))
    elif n == 98:
        result = _minutes(root, d)
    elif n == 100:
        return {"files": _workflow(root, d)}
    return {"files": [report(root, f"local-{n}", result), *extra]}


def verify(n, d, out, root):
    names = out["files"]
    if n == 84:
        from scaffold.stage6.planning import DailyPlanner
        raw = read(root, names[0])
        got = DailyPlanner.parse_ics(raw)
        expected = _events(d)
        return (len(got) == len(expected) == d["count"] and raw.count("Z\r\n") >= 3 * len(got)
                and all(row[k] == want[k] for row, want in zip(got, expected) for k in ("uid", "summary", "start", "end")))
    if n == 86:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        content = source(root, names[0]).read_bytes()
        return (len(names) == 1 and names[0] == "journal.md.enc"
                and AESGCM(_secret(root, d)).decrypt(content[:12], content[12:], names[0].encode()) == d["entry"].encode())
    data = load(root, names[0])
    if n in (81, 93):
        draft = BytesParser(policy=default).parsebytes(source(root, names[1]).read_bytes())
        if data["sent"] or draft["To"] != d["recipient"].lower() or d["reply"] not in draft.get_content():
            return False
        if n == 81:
            return data["source"] == _message(root, d["source"]) and draft["In-Reply-To"] == data["source"]["id"]
        return data["source"] == _thread(d)[-1]["id"] and data["excerpt"] in draft.get_content()
    if n == 82:
        return (data["sent"] is False and data["message"] == d["message"] and data["recipient_id"] == d["recipient_id"]
                and any(r["id"] == data["recipient_id"] and r["name"] == data["recipient"] for r in d["contacts"]))
    if n == 83:
        raw = read(root, names[1]).replace("\r\n ", "")
        return (len(data["contacts"]) == len({r["email"].lower() for r in d["contacts"]})
                == raw.count("BEGIN:VCARD") and all("EMAIL:" + r["email"] + "\r\n" in raw for r in data["contacts"]))
    if n == 85:
        return (data["tasks"] == _tasks(d["tasks"]) and
                read(root, names[1]) == _checklist(data["tasks"]))
    if n == 87:
        index = data["notes"]
        return (set(index) == {r["id"] for r in d["notes"]} and
                all(r["text"] in read(root, index[r["id"]]["file"])
                    and all(r["id"] in index[k]["backlinks"] for k in r["links"]) for r in d["notes"]))
    if n == 88:
        points = intervals(d["sessions"])
        return (sum(data["project_seconds"].values()) == sum((b - a).total_seconds() for a, b in points)
                and all(b <= x for (_, b), (x, _) in zip(points, points[1:])))
    if n == 89:
        return (len(data["routines"]) == len(d["routines"]) and
                all(r["completed"] == len(set(orig["completed"])) and r["next"] not in orig["completed"]
                    and (date.fromisoformat(r["next"]) - date.fromisoformat(orig["start"])).days % orig["every_days"] == 0
                    for r, orig in zip(data["routines"], d["routines"])))
    if n == 90:
        for row in data["proposed"]:
            start, end = offset_time(row["start"]), offset_time(row["end"])
            if end - start != timedelta(minutes=d["minutes"]):
                return False
            for person in d["attendees"]:
                if not person["authorized"] or not any(a <= start < end <= b for a, b in intervals(person["free"])):
                    return False
                if offset_time(row["local_times"][person["id"]]) != start:
                    return False
        return not data["invites_sent"] and data["proposed"] == _meeting(d)
    if n == 91:
        expected = {r["id"]: sorted({rule["label"] for rule in d["rules"]
                    if rule["contains"].casefold() in r[rule["field"]].casefold()}) for r in _thread(d)}
        return data["labels"] == expected and not data["deleted"]
    if n == 92:
        originals = {r["id"]: re.split(r"(?<=[.!?])\s+", r["body"].strip()) for r in _thread(d)}
        return (set(originals) == {r["source"] for r in data["excerpts"]} and all(
            row["text"] == " ".join(originals[row["source"]][i].strip() for i in row["sentences"]) for row in data["excerpts"]))
    if n == 94:
        if "source" in d:
            raw = input_text(root, d["source"])
            return data == _selected_actions(root, d) and all(
                raw[item["start"]:item["end"]] == item["evidence"] for item in data["candidates"])
        return data["candidates"] == _actions(_thread(d))
    if n in (95, 99):
        tasks = {job["id"]: job for job in _jobs(n, d)}
        jobs = data["schedule"]
        complete, cursor = set(), offset_time(d["start"])
        for job in jobs:
            original = tasks[job["id"]]
            begin, end = offset_time(job["start"]), offset_time(job["end"])
            if (not set(original["after"]) <= complete or begin < cursor or end > offset_time(original["deadline"])
                    or end - begin != timedelta(minutes=original["minutes"])
                    or any(begin < b and end > a for a, b in intervals(d.get("busy", [])))):
                return False
            complete.add(job["id"])
            cursor = end
        return set(tasks) == complete and len(jobs) == len(tasks) and cursor <= offset_time(d["end"])
    if n == 96:
        rows = data["matches"]
        return (len(rows) <= d["limit"] and all(r["id"] in d["selected_ids"] for r in rows)
                and [r["score"] for r in rows] == sorted([r["score"] for r in rows], reverse=True)
                and (not d.get("expected_top") or (rows and rows[0]["id"] == d["expected_top"])))
    if n == 97:
        return (sum(r["minutes"] for r in data["agenda"]) + data["remaining_minutes"] == d["minutes"]
                and all(f"[{r['id']}]" in read(root, names[1]) and r["subject"] in read(root, names[1]) for r in d["records"]))
    if n == 98:
        raw = read(root, d["captions"])
        return (d["consent"] and data["summary"] and all(r["body"] in raw and r["speaker"] in raw and r["start_ms"] < r["end_ms"]
                for r in data["minutes"]) and data == _minutes(root, d))
    if n == 100:
        return (len(data) == len(d["steps"]) == len({r["id"] for r in data})
                and all(receipt["id"] == step["id"] and receipt["action"] == step["action"] in d["grants"]
                        and receipt["sha256"] == digest(source(root, receipt["file"]))
                        and read(root, receipt["file"]) == (step["text"] if step["action"] == "save_note"
                                                           else _checklist(_tasks(step["items"])))
                        for receipt, step in zip(data, d["steps"])))
    return False


def example(n, root):
    contacts_in = [{"id": "kai", "name": "Kai", "email": "kai@example.invalid"},
                   {"id": "second", "name": "Kai", "email": "KAI@example.invalid"}]
    checklist = [{"id": "b", "task": "Paint the petals", "due": "2027-01-05", "done": False},
                 {"id": "a", "task": "Sketch the stem", "due": "2027-01-03", "done": True}]
    if n == 81:
        raw = _msg("desk@example.invalid", "Flowers", "Can the roses arrive on Friday?")
        write(root, "received.eml", b"From: team@example.invalid\r\nMessage-ID: <abc@example.invalid>\r\n" + raw)
        return {"source": "received.eml", "recipient": "team@example.invalid", "reply": "Friday morning works."}
    if n == 86:
        write(root, "input.key", secrets.token_bytes(32))
        return {"key_file": "input.key", "entry": "Today the first rose opened.", "privacy": "encrypted"}
    if n == 98:
        captions = ("WEBVTT\n\n00:00:00.000 --> 00:00:04.000\n<v Ari>We have two beds.\n\n"
                    "00:00:05.000 --> 00:00:10.000\n<v Lou>I will bring seeds by 2027-03-19.\n")
        write(root, "agenda.vtt", captions)
        return {"captions": "agenda.vtt", "consent": True}
    thread = {"messages": [{"id": "1", "sender": "kai@example.invalid", "subject": "Flower count", "body": "Six roses. Two lilies."},
              {"id": "2", "sender": "ari@example.invalid", "subject": "Flower count",
               "body": "Please send photos by 2027-03-12.\nTODO check tomorrow."}], "selected_ids": ["1", "2"]}
    window = {"start": "2027-01-02T09:00:00Z", "end": "2027-01-02T11:00:00Z"}
    busy = [{"start": "2027-01-02T09:10:00Z", "end": "2027-01-02T09:20:00Z"}]
    return {
        82: {"contacts": contacts_in, "recipient_id": "kai", "message": "Can you bring a camera?"},
        83: {"contacts": contacts_in},
        84: {"id": "visit", "local_start": "2027-03-13T11:00", "zone": "America/Los_Angeles",
             "title": "Morning walk", "minutes": 20, "count": 3, "every_days": 1},
        85: {"tasks": checklist},
        87: {"notebook": "Studio", "notes": [{"id": "a", "title": "Colors", "text": "Blue petals", "links": ["b"]},
                                            {"id": "b", "title": "Sizes", "text": "Small stems", "links": []}]},
        88: {"sessions": [{"id": "s1", "project": "garden", **window}]},
        89: {"today": "2027-04-10", "routines": [{"id": "water", "title": "Water roses", "start": "2027-04-01",
              "every_days": 3, "completed": ["2027-04-01", "2027-04-01"]}]},
        90: {"minutes": 25, "attendees": [{"id": "a", "authorized": True, "zone": "America/Denver", "free": [window]},
             {"id": "b", "authorized": True, "zone": "Europe/London", "free": [{**window, "start": "2027-01-02T10:15:00Z"}]}]},
        91: {**thread, "rules": [{"field": "sender", "contains": "ari@", "label": "Project"}]},
        92: thread,
        93: {**thread, "recipient": "ari@example.invalid", "reply": "I can share the photos then."},
        94: thread,
        95: {**window, "busy": busy, "notes": ["[10m] Pick stems", "[20m] Photograph them"]},
        96: {"notes": [{"id": "a", "text": "Prune the roses."}, {"id": "b", "text": "Dust the shelves."},
             {"id": "x", "text": "This excluded room mentions flowers."}], "selected_ids": ["a", "b"],
             "query": "Flowers", "aliases": {"roses": "flower", "flowers": "flower"}, "limit": 2, "expected_top": "a"},
        97: {"minutes": 30, "meeting": "Shoot", "records": [{"id": "brief", "subject": "Locations", "minutes": 15},
              {"id": "notes", "subject": "Lighting", "minutes": 10}]},
        99: {**window, "busy": busy, "tasks": [
            {"id": "a", "title": "Prepare set", "project": "setup", "minutes": 20, "deadline": window["end"], "after": []},
            {"id": "b", "title": "Frame scene", "project": "shoot", "minutes": 20, "deadline": window["end"], "after": ["a"]}]},
        100: {"grants": ["save_note", "save_checklist"], "steps": [
            {"id": "one", "action": "save_note", "text": "Clean the lens."},
            {"id": "two", "action": "save_checklist", "items": checklist}]},
    }[n]


TOOLS = tools(SPECS, operation, example, verify)
