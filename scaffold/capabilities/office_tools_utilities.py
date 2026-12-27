"""Everyday local tools. No desktop injection, unattended work or device grants."""
from __future__ import annotations

import ast
import csv
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO, StringIO
import math
import re
import secrets
import string
import time
from zipfile import ZipFile

from .core import Blocked
from .productivity_base import (digest, entries, integer, key, load, read, records,
                                report, require, source, text, tools, write)
from .productivity_docs import _pdf, _simple, fixture_image, render_docx, docx_text
from .productivity_personal import _events, _local_time, _secret, offset_time, zone

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS = {
    1: ("calculate an expression|scientific calculator", "Finite real arithmetic, trig, logs and integer powers from -8 to 8 using the lesson expression grammar."),
    2: ("convert units|convert measurements", "Built-in length, volume, weight, time, temperature, speed and data units only."),
    3: ("convert currencies|convert my currency", "Dated, caller-supplied exchange rates. No live retrieval or claim of freshness."),
    4: ("start a stopwatch|set a timer", "Foreground timer or stopwatch samples up to 30 seconds. No background alarm."),
    5: ("set recurring reminders|set an alarm", "Exports dated ICS alarms with stable event IDs for manual import. No OS notifications or reboot delivery."),
    6: ("check local time|check world time", "A supplied offset timestamp and named IANA zones."),
    7: ("generate random numbers|generate a password", "Uniform integers or an encrypted generated password. Passwords require a separate local vault key file."),
    8: ("annotate a screenshot|mark a window capture", "Consented PNG capture supplied by the user. Annotates a copy. No live screen access."),
    9: ("record a screen clip|make a screen recording", "Assemble consented, ordered PNG captures into a silent animated GIF. No background recording."),
    10: ("generate a QR code|read a QR code", "Lossless, upright PNGs from the built-in QR byte encoder, level L versions 1–4 with a four-module border."),
    11: ("calculate elapsed time|calculate date duration", "Unambiguous local dates or wall times in a named IANA zone."),
    12: ("convert text encoding|convert number bases", "Integer bases 2–36 or UTF-8, UTF-16, Latin-1 and ASCII files, with strict encoding checks."),
    13: ("recall a snippet|organize clipboard history", "Selected non-sensitive snippets only. No system clipboard access. Exported selections remain in the job."),
    14: ("configure a shortcut|bind keyboard shortcuts", "Configure and activate editor-only shortcuts on a local text copy. No global key bindings."),
    15: ("prepare a document for printing|print a document", "Produce a static PDF print proof and page count. Physical printer and scanner access require a device grant."),
    16: ("check a peripheral|inspect device connection", "Check reconnects against supplied device events and a supported-model list. No hardware control."),
    17: ("replay an editor macro|repeat text edits", "Explicit selection and edit steps in a disposable text buffer. Never injects mouse or keyboard events."),
    18: ("extract text from a screenshot|read screen text", "Consented English PNG and installed Tesseract. Includes word boxes and confidence."),
    19: ("explain an interface|walk me through this screen", "Find a named control in a supplied accessibility tree. No live access or clicks."),
    20: ("build a document workflow|prepare and package a document", "Authorized local text to DOCX, PDF and ZIP pipeline. No app control or external writes."),
}


def number(value, low=-1e12, high=1e12):
    require(type(value) in (float, int) and low <= value <= high and math.isfinite(value), "Supply a finite number in range.")
    return value


def _calculate(d):
    from scaffold.learning.teach_studio import parse_plot_expr, _walk_value
    tree = parse_plot_expr(d["expression"])
    if any(isinstance(node, ast.Name) and node.id == "x" for node in ast.walk(tree)):
        require("x" in d, "Supply the value of x.")
    value = _walk_value(tree, number(d.get("x", 0)))
    require(math.isfinite(value), "The result is outside the real number range.")
    return {"expression": d["expression"], "value": value}


def _fx(d):
    from scaffold.adapters_factory import f13_utils_ext as util
    rates = d["rates"]
    require(isinstance(rates, dict) and 1 <= len(rates) <= 100)
    for currency, rate in rates.items():
        require(re.fullmatch("[A-Z]{3}", currency))
        number(rate, 1e-9, 1e9)
    quote = util.convert_currency_offline(number(d["amount"], 0, 1e9), d["from"], d["to"], rates)
    require(d["from"] in rates and d["to"] in rates)
    return {**quote, "at": offset_time(d["timestamp"]).isoformat(), "source": text(d["source"], 160)}


def _timer(d):
    from scaffold.adapters_factory import f13_utils_ext as util
    from .execution import cancelled, stopped
    ms = integer(d["duration_ms"], 10, 30000)
    kind = d["kind"]
    require(kind in ("timer", "stopwatch"))
    clock = util.FocusChronometer()
    entry = clock.create_timer(text(d["name"], 120), kind=kind,
                               duration_seconds=ms / 1000 if kind == "timer" else None)
    token = entry["timer_id"]
    start = clock.start(token)
    while (remaining := ms / 1000 - (time.monotonic() - start["snapshot_monotonic"])) > 0:
        stopped(cancelled)
        time.sleep(min(remaining, .05))
    stopped(cancelled)
    end = clock.pause(token)
    return {"name": end["name"], "kind": kind, "duration_ms": ms,
            "elapsed_seconds": end["elapsed_seconds"], "start_monotonic": start["snapshot_monotonic"],
            "end_monotonic": end["snapshot_monotonic"], "completed": end["completed"]}


def _alarms(d):
    from scaffold.stage6.planning import DailyPlanner
    if d.get("activate"):
        raise Blocked("Import the exported reminders into a calendar to enable notifications.")
    events = _events({**d, "minutes": 1})
    body = DailyPlanner.export_ics(events)
    body = re.sub(r"(?m)^(DT(?:START|END):\d{8}T\d{6})\r$", r"\1Z\r", body)
    alarm = "BEGIN:VALARM\r\nACTION:DISPLAY\r\nDESCRIPTION:Reminder\r\nTRIGGER:PT0S\r\nEND:VALARM\r\n"
    return body.replace("END:VEVENT", alarm + "END:VEVENT")


def _times(d):
    point = offset_time(d["timestamp"])
    names = entries(d["zones"], 50)
    require(len(names) == len(set(names)))
    return {z: point.astimezone(zone(z)).isoformat() for z in names}


def _random(d, root):
    if d["kind"] == "numbers":
        low, high = integer(d["low"], -10**9, 10**9), integer(d["high"], -10**9, 10**9)
        require(high >= low)
        values = [low + secrets.randbelow(high - low + 1) for _ in range(integer(d["count"], 1, 512))]
        return report(root, "sample", {"numbers": values})
    require(d["kind"] == "password")
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    vault = AESGCM(_secret(root, d))
    alphabet = string.ascii_letters + string.digits + "-_"
    length = integer(d["length"], 20, 128)
    secret = "".join(secrets.choice(alphabet) for _ in range(length)).encode("ascii")
    nonce = secrets.token_bytes(12)
    return write(root, "password.enc", nonce + vault.encrypt(nonce, secret, b"password.enc"))


def image(root, name, maximum=4_000_000):
    from PIL import Image
    path = source(root, name, (".png",))
    with Image.open(path, formats=["PNG"]) as img:
        require(img.width * img.height <= maximum and img.n_frames == 1, "Choose a smaller static PNG.")
        return img.convert("RGB")


def save_image(root, name, img):
    stream = BytesIO()
    img.save(stream, format="PNG")
    return write(root, name, stream.getvalue())


def _consent(d):
    if d.get("capture_consent") is not True or d.get("live"):
        raise Blocked("Choose a saved image with permission to process it. Live capture needs a separate desktop grant.")


def _annotate(root, d):
    from PIL import ImageDraw, ImageFont
    _consent(d)
    img = image(root, d["source"])
    draw = ImageDraw.Draw(img)
    x, y, x2, y2 = (integer(v, 0, 10000) for v in entries(d["box"], 4))
    label = text(d["label"], 50)
    font = ImageFont.load_default(size=18)
    require(label.isascii() and y >= 26 and 8 <= x2 - x and 8 <= y2 - y and x2 < img.width
            and y2 < img.height and x + font.getlength(label) + 12 <= img.width, "Fit the box and its label in the image.")
    draw.rectangle((x, y, x2, y2), outline="#dc202a", width=3)
    draw.rectangle((x, y - 26, x + math.ceil(font.getlength(label)) + 11, y - 1), fill="#431017")
    draw.text((x + 5, y - 24), label, font=font, fill="white")
    return img


def _clip(root, d):
    _consent(d)
    frames = entries(d["frames"], 32)
    require(len(frames) >= 2)
    delay = integer(d["frame_ms"], 50, 2000)
    require(delay % 10 == 0 and len(frames) * delay <= 30_000)
    images = [image(root, file, 1_000_000) for file in frames]
    require(len({x.size for x in images}) == 1 and images[0].tobytes() != images[-1].tobytes(),
            "Use equally sized captures with a visible change from first to last.")
    out = BytesIO()
    images[0].save(out, format="GIF", save_all=True, append_images=images[1:], duration=delay, optimize=False)
    return write(root, "clip.gif", out.getvalue())


def _qr_image(payload, scale=8):
    from scaffold.adapters_factory import f13_utils_ext as util
    from PIL import Image
    matrix, _, _ = util._encode_qr_matrix_pure(text(payload, 78), "L")
    side = len(matrix) + 8
    img = Image.new("L", (side, side), 255)
    for r, row in enumerate(matrix):
        for c, dark in enumerate(row):
            if dark:
                img.putpixel((c + 4, r + 4), 0)
    return img.resize((side * scale, side * scale), Image.Resampling.NEAREST)


def _qr_payload(img):
    """Undo byte placement on an undamaged, canonical HIVE symbol. Re-encode to verify all modules."""
    from scaffold.adapters_factory import f13_utils_ext as util
    require(img.width == img.height and img.width <= 1024)
    for version in range(1, 5):
        side = 17 + 4 * version
        scale, rem = divmod(img.width, side + 8)
        if rem or scale < 1:
            continue
        grid = img.convert("L").resize((side + 8, side + 8))
        center = util._QR_ALIGNMENT_CENTER[version]
        for mask in range(8):
            bits, col, upward = [], side - 1, True
            while col > 0:
                col -= int(col == 6)
                for r in range(side - 1, -1, -1) if upward else range(side):
                    for c in (col, col - 1):
                        if (r == 6 or c == 6 or (r <= 8 and (c <= 8 or c >= side - 8))
                                or (r >= side - 8 and c <= 8)
                                or (center is not None and max(abs(r - center), abs(c - center)) <= 2)):
                            continue
                        dark = grid.getpixel((c + 4, r + 4)) < 128
                        bits.append(str(int(dark ^ util._mask_condition(mask, r, c))))
                col -= 2
                upward = not upward
            if bits[:4] != list("0100"):
                continue
            count = int("".join(bits[4:12]), 2)
            if not 0 < count <= min(78, (len(bits) - 12) // 8):
                continue
            raw = bytes(int("".join(bits[k:k + 8]), 2) for k in range(12, 12 + 8 * count, 8))
            try:
                candidate = raw.decode("utf-8")
                if _qr_image(candidate, scale).convert("RGB").tobytes() == img.tobytes():
                    return candidate
            except ValueError:
                continue
    raise ValueError("Choose a complete, upright lossless QR PNG from this encoder.")


def _elapsed(d):
    tz = zone(d["zone"])
    times = [_local_time(datetime.fromisoformat(text(d[k], 24)), tz) for k in ("start", "end")]
    return {"start_utc": times[0].isoformat(), "end_utc": times[1].isoformat(),
            "seconds": int((times[1] - times[0]).total_seconds())}


def _transcode(root, d):
    from scaffold.adapters_factory import f13_utils_ext as util
    if d["kind"] == "number":
        return util.convert_number_base(text(d["value"], 128), integer(d["from"], 2, 36), integer(d["to"], 2, 36))
    require(d["kind"] == "text")
    encodings = {"ascii", "utf-8", "utf-16", "latin-1"}
    require(d["from"] in encodings and d["to"] in encodings)
    raw = source(root, d["source"], (".txt",)).read_bytes()
    original = raw.decode(d["from"])
    data = original.encode(d["to"])
    require(data.decode(d["to"]) == original)
    return write(root, "converted.txt", data)


def _snippets(d):
    from scaffold.adapters_factory import f13_utils_ext as util
    if d.get("approved") is not True or d.get("watch"):
        raise Blocked("Select approved snippets explicitly. Background clipboard monitoring is unavailable.")
    history = util.EphemeralClipboardHistory(enabled=True, max_entries=100)
    rows = records(d["snippets"], "text sensitive", 100)
    for item in rows:
        require(type(item["sensitive"]) is bool)
        if item["sensitive"] or item.get("source") == "password-manager":
            continue
        history.push(text(item["text"], 2000, multiline=True), hints=[text(item.get("source", "plain"))])
    snippets = [r["text"] for r in history.list_entries()]
    index = integer(d["recall"], 0, len(snippets) - 1)
    return {"newest_first": snippets, "selected": snippets[index], "omitted": len(rows) - len(snippets)}


def _edit(n, d, root):
    if d.get("target") != "local-buffer" or d.get("inject"):
        raise Blocked("Choose the local editor buffer. Live input injection is unavailable.")
    original = text(read(root, d["source"]), 100_000, multiline=True)
    body = original
    bindings = {}
    if n == 14:
        for row in records(d["shortcuts"], "binding action", 24):
            binding = text(row["binding"], 25).lower()
            require(re.fullmatch(r"(ctrl|alt)\+(shift\+)?[a-z]", binding)
                    and binding not in bindings and row["action"] in ("lower", "upper", "title"),
                    "Use distinct editor bindings and supported text actions.")
            bindings[binding] = row["action"]
        chord = d["activate"].lower()
        require(chord in bindings, "The requested shortcut is unbound.")
        action = bindings[chord]
        body = {"lower": str.lower, "upper": str.upper, "title": str.title}[action](body)
        return body, {"shortcuts": bindings, "activated": chord, "action": action}
    steps = records(d["steps"], "action", 100)
    repeat = integer(d["repeat"], 1, 50)
    total = len(steps) * repeat
    stop = integer(d.get("cancel_at", total), 0, total)
    require(total <= 500)
    a = b = len(body)
    for i in range(stop):
        step = steps[i % len(steps)]
        if step["action"] == "select":
            a = integer(step["start"], 0, len(body))
            b = integer(step["end"], a, len(body))
        elif step["action"] == "end":
            a = b = len(body)
        else:
            require(step["action"] == "type", "Only selection and text entry are available.")
            insertion = text(step["text"], 2000, multiline=True)
            body = body[:a] + insertion + body[b:]
            a = b = a + len(insertion)
        require(len(body) <= 100_000, "The edited copy exceeds the buffer limit.")
    return body, {"applied": stop, "cancelled": stop != total, "selection": [a, b]}


def _device(d):
    if d.get("operation") != "inspect":
        raise Blocked("Device changes require a hardware grant. Only supplied state events can be inspected here.")
    allowed = {key(x) for x in entries(d["supported_models"], 100)}
    model, device = key(d["model"]), key(d["device"])
    if model not in allowed:
        raise Blocked("This device model is absent from the supplied support list.")
    connected = None
    reconnected = 0
    previous = None
    for item in records(d["events"], "device at connected", 500):
        if item["device"] != device:
            continue
        at = offset_time(item["at"])
        require((previous is None or at > previous) and type(item["connected"]) is bool)
        reconnected += int(connected is False and item["connected"])
        previous, connected = at, item["connected"]
    require(connected is not None, "No events for the selected device.")
    return {"device": device, "model": model, "last_event_utc": previous.isoformat(),
            "connected_at_last_event": connected, "reconnects": reconnected}


def _ocr(root, d):
    from .local_ocr import recognize
    _consent(d)
    screen = image(root, d["source"])
    buf = BytesIO()
    screen.save(buf, format="PNG")
    # Re-encode a bounded raster. Never give Tesseract a filename that could be a list of sidecar paths.
    result = recognize(root, buf.getvalue(), boxes=True)
    words = []
    for row in csv.DictReader(StringIO(result), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row["level"] != "5" or not (row["text"] or "").strip():
            continue
        words.append({"text": text(row["text"], 500), "confidence": float(row["conf"]),
                      "box": [int(row[k]) for k in ("left", "top", "width", "height")]})
    entries(words, 12000)
    return {"words": words, "text": " ".join(w["text"] for w in words), "source_sha256": digest(source(root, d["source"]))}


def _walkthrough(d):
    if d.get("click"):
        raise Blocked("Walkthroughs do not click controls.")
    nodes = {r["id"]: r for r in records(d["tree"], "id parent label role", 500, unique="id")}
    query = text(d["question"], 250).casefold()
    matches = [row for row in nodes.values() if text(row["label"], 150).casefold() in query]
    require(matches, "Use the exact visible label in the question.")
    length = max(len(m["label"]) for m in matches)
    matches = [r for r in matches if len(r["label"]) == length]
    require(len(matches) == 1, "More than one control matches. Choose a narrower tree.")
    path, current, seen = [], matches[0], set()
    while current:
        require(current["id"] not in seen and current.get("hidden", False) is False)
        seen.add(current["id"])
        path.append({"id": current["id"], "label": text(current["label"], 150), "role": key(current["role"])})
        current = nodes[key(current["parent"])] if current["parent"] is not None else None
    return {"path": path[::-1], "guidance": "Look for " + " → ".join(r["label"] for r in path[::-1]),
            "enabled": matches[0].get("enabled") is True, "performed_actions": []}


def _workflow(d, root):
    goal = text(d["goal"], 250)
    require(all(re.search(pattern, goal, re.I) for pattern in [r"\b(docx|editable|word)\b", r"\bpdf\b", r"\b(zip|archive)\b"]),
            "Request an editable document, PDF and ZIP.")
    if set(entries(d["allowed"], 3)) != {"docx", "pdf", "zip"}:
        raise Blocked("Grant the local document, PDF and ZIP operations for this job.")
    title = text(d["title"], 90)
    raw = source(root, d["source"], (".txt",), 80_000).read_text("utf-8")
    lines = [line for line in text(raw, 80_000, multiline=True).splitlines() if line.strip()]
    require(len(lines) <= 500 and title.isascii() and raw.isascii())
    dag = [{"op": "docx", "needs": []}, {"op": "pdf", "needs": []}, {"op": "zip", "needs": ["docx", "pdf"]}]
    require(type(d["dry_run"]) is bool)
    meta = {"dag": dag, "dry_run": d["dry_run"], "source_sha256": digest(source(root, d["source"]))}
    files = []
    if not d["dry_run"]:
        files.extend([render_docx(root, "document.docx", title, lines), _simple(root, "proof.pdf", title, lines)])
        data = BytesIO()
        with ZipFile(data, "w") as zf:
            for name in files:
                zf.writestr(name, source(root, name).read_bytes())
        files.append(write(root, "document.zip", data.getvalue()))
    return {"files": [report(root, "workflow", meta), *files]}


def operation(n, d, root):
    extra = []
    if n == 1:
        payload = _calculate(d)
    elif n == 2:
        from scaffold.adapters_factory import f13_utils_ext as util
        payload = util.convert_units(number(d["value"]), text(d["from"], 10), text(d["to"], 10))
    elif n == 3:
        payload = _fx(d)
    elif n == 4:
        payload = _timer(d)
    elif n == 5:
        return {"files": [write(root, "reminders.ics", _alarms(d))]}
    elif n == 6:
        payload = _times(d)
    elif n == 7:
        return {"files": [_random(d, root)]}
    elif n == 8:
        img = _annotate(root, d)
        payload = {"original_sha256": digest(source(root, d["source"])), "box": d["box"], "label": d["label"]}
        extra.append(save_image(root, "annotation.png", img))
    elif n == 9:
        return {"files": [_clip(root, d)]}
    elif n == 10:
        if "source" in d:
            require("payload" not in d)
            return {"files": [write(root, "decoded.txt", _qr_payload(image(root, d["source"])))]}
        return {"files": [save_image(root, "qr.png", _qr_image(d["payload"]))]}
    elif n == 11:
        payload = _elapsed(d)
    elif n == 12:
        payload = _transcode(root, d)
        if d["kind"] == "text":
            return {"files": [payload]}
    elif n == 13:
        payload = _snippets(d)
    elif n in (14, 17):
        output, payload = _edit(n, d, root)
        extra.append(write(root, "edited.txt", output))
    elif n == 15:
        if d.get("print") or d.get("device"):
            raise Blocked("Review the PDF before choosing an authorized printer.")
        body = text(read(root, d["source"]), 80_000, multiline=True)
        name = _simple(root, "print-proof.pdf", text(d["title"], 50), body.splitlines())
        payload = {"pages": len(_pdf(root, name)), "spooled": False, "status": "proof only"}
        extra.append(name)
    elif n == 16:
        payload = _device(d)
    elif n == 18:
        payload = _ocr(root, d)
        extra.append(write(root, "recognized.txt", payload["text"]))
    elif n == 19:
        payload = _walkthrough(d)
    else:
        return _workflow(d, root)
    return {"files": [report(root, f"utility-{n:03d}", payload), *extra]}


def verify(n, d, out, root):
    names = out["files"]
    name = names[0]
    row = load(root, name) if name.endswith(".json") else None
    if n == 1:
        return row == _calculate(d)
    if n == 2:
        from scaffold.adapters_factory import f13_utils_ext as util
        back = util.convert_units(row["converted_value"], d["to"], d["from"])
        return (row == util.convert_units(d["value"], d["from"], d["to"])
                and math.isclose(back["converted_value"], d["value"], abs_tol=1e-6, rel_tol=1e-7))
    if n == 3:
        dec = lambda val: Decimal(str(val))
        rates = d["rates"]
        quote = dec(d["amount"]) * dec(rates[d["to"]]) / dec(rates[d["from"]])
        return row == _fx(d) and dec(row["converted_str"]) == quote.quantize(Decimal(".0001"), rounding=ROUND_HALF_UP)
    if n == 4:
        elapsed = row["elapsed_seconds"]
        return (row["kind"] == d["kind"] and row["duration_ms"] == d["duration_ms"]
                and abs(row["end_monotonic"] - row["start_monotonic"] - elapsed) < .00001
                and d["duration_ms"] / 1000 <= elapsed < d["duration_ms"] / 1000 + 2
                and row["completed"] == (d["kind"] == "timer"))
    if n == 5:
        ics = read(root, name)
        return (ics == _alarms(d) and ics.count("\r\nBEGIN:VALARM\r\n") == d["count"]
                and len(set(re.findall(r"(?m)^UID:(.+)", ics))) == d["count"])
    if n == 6:
        return row == _times(d) and all(offset_time(x) == offset_time(d["timestamp"]) for x in row.values())
    if n == 7:
        if d["kind"] == "numbers":
            values = row["numbers"]
            return len(values) == d["count"] and all(type(v) is int and d["low"] <= v <= d["high"] for v in values)
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        raw = source(root, name).read_bytes()
        plain = AESGCM(_secret(root, d)).decrypt(raw[:12], raw[12:], b"password.enc")
        return (name == "password.enc" and len(plain) == d["length"]
                and re.fullmatch(rb"[A-Za-z0-9_-]+", plain) and plain not in raw)
    if n == 8:
        return (row["original_sha256"] == digest(source(root, d["source"]))
                and image(root, names[1]).tobytes() == _annotate(root, d).tobytes())
    if n == 9:
        from PIL import Image
        with Image.open(source(root, name), formats=["GIF"]) as gif:
            elapsed = 0
            for i in range(gif.n_frames):
                gif.seek(i)
                gif.load()
                elapsed += gif.info["duration"]
            return gif.n_frames > 1 and elapsed == len(d["frames"]) * d["frame_ms"] and gif.size == image(root, d["frames"][0]).size
    if n == 10:
        return (read(root, name) == _qr_payload(image(root, d["source"])) if "source" in d
                else _qr_payload(image(root, name)) == d["payload"])
    if n == 11:
        return row == _elapsed(d) and (offset_time(row["end_utc"]) - offset_time(row["start_utc"])).total_seconds() == row["seconds"]
    if n == 12:
        if d["kind"] == "text":
            return source(root, name).read_bytes().decode(d["to"]) == source(root, d["source"]).read_bytes().decode(d["from"])
        return row == _transcode(root, d) and int(row["output"], d["to"]) == int(d["value"], d["from"])
    if n == 13:
        return row == _snippets(d)
    if n in (14, 17):
        return (read(root, names[1]), row) == _edit(n, d, root)
    if n == 15:
        doc = _pdf(root, names[1])
        return row["pages"] == len(doc) and not row["spooled"] and d["title"] in doc[0]
    if n == 16:
        return row == _device(d)
    if n == 18:
        screen = image(root, d["source"])
        for word in row["words"]:
            x, y, w, h = word["box"]
            require(0 <= x < x + w <= screen.width and 0 <= y < y + h <= screen.height and 0 <= word["confidence"] <= 100)
        return (read(root, names[1]) == row["text"] == " ".join(x["text"] for x in row["words"])
                and row["source_sha256"] == digest(source(root, d["source"])))
    if n == 19:
        return row == _walkthrough(d)
    if row["dry_run"] != d["dry_run"] or row["source_sha256"] != digest(source(root, d["source"])):
        return False
    if [node["op"] for node in row["dag"]] != ["docx", "pdf", "zip"] or row["dag"][-1]["needs"] != ["docx", "pdf"]:
        return False
    if d["dry_run"]:
        return len(names) == 1
    with ZipFile(source(root, names[3])) as archive:
        require(archive.namelist() == names[1:3])
        require(all(archive.read(p) == source(root, p).read_bytes() for p in names[1:3]))
    return d["title"] in docx_text(root, names[1]) and d["title"] in _pdf(root, names[2])[0]


def example(n, root):
    fixed = {
        1: {"expression": "sqrt(81) + sin(pi / 2)"},
        2: {"value": 32, "from": "F", "to": "C"},
        3: {"amount": 125, "from": "USD", "to": "EUR", "source": "Provided test table",
            "timestamp": "2026-07-01T10:00:00Z", "rates": {"USD": 1.0, "EUR": 0.9}},
        4: {"kind": "timer", "name": "Focus", "duration_ms": 30},
        5: {"id": "review", "title": "Review", "local_start": "2026-03-07T09:00:00",
            "zone": "America/New_York", "count": 3, "every_days": 1},
        6: {"timestamp": "2026-03-08T07:00:00Z", "zones": ["America/New_York", "Asia/Tokyo"]},
        7: {"kind": "numbers", "low": 2, "high": 99, "count": 20},
        10: {"payload": "HIVE — café #12"},
        11: {"start": "2024-02-28", "end": "2024-03-01", "zone": "UTC"},
        12: {"kind": "number", "value": "FF", "from": 16, "to": 2},
        13: {"approved": True, "snippets": [{"text": "One", "sensitive": False}, {"text": "Skip", "sensitive": True},
                                              {"text": "Two", "sensitive": False}], "recall": 1},
        16: {"operation": "inspect", "supported_models": ["pad-v1"], "device": "p1", "model": "pad-v1",
             "events": [{"device": "p1", "connected": state, "at": f"2026-10-12T12:00:0{i}Z"}
                        for i, state in enumerate([True, False, True])]},
        19: {"question": "Where can I find Export?", "tree": [
            {"id": "m", "parent": None, "label": "File", "role": "menu"},
            {"id": "b", "parent": "m", "label": "Export", "role": "button", "enabled": True}]},
    }
    if n in fixed:
        return fixed[n]
    if n in (8, 9, 18):
        sample = save_image(root, "screen.png", fixture_image(["Screen Review", "Export Files"]))
        if n == 9:
            last = save_image(root, "last.png", fixture_image(["Screen Review", "Save Changes"]))
            return {"frames": [sample, last], "frame_ms": 250, "capture_consent": True}
        d = {"source": sample, "capture_consent": True}
        if n == 8:
            d.update(box=[42, 158, 430, 253], label="Export")
        return d
    file = write(root, "input.txt", "A short draft\nOne review copy.\n")
    return {
        14: {"source": file, "target": "local-buffer", "shortcuts": [{"binding": "Ctrl+U", "action": "upper"}],
             "activate": "ctrl+u"},
        15: {"source": file, "title": "Draft"},
        17: {"source": file, "target": "local-buffer", "repeat": 2,
             "steps": [{"action": "end"}, {"action": "type", "text": "Check\n"}]},
        20: {"source": file, "goal": "Make an editable document and PDF in a ZIP", "title": "Review",
             "allowed": ["docx", "pdf", "zip"], "dry_run": False},
    }[n]


TOOLS = tools(SPECS, operation, example, verify)
