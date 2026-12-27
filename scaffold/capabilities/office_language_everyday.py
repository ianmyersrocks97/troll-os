"""Exact local forms for a single selected source or spoken instructions.

No file opens, ambient data, remote effects or permissions are inferred here.
"""
from __future__ import annotations

from datetime import date, timedelta
import re

from .office_language import (_CHANGE, _DATE, _DEC, _DO, _LABEL, _Q, _TEXT, _bounded, _check, _day,
                              _match, _normalize, _number, _schema, _series)

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


def _split(words):
    return re.split(r"\s*[,;]\s*(?:and )?| and ", words, flags=re.I)


def _plain(r, token, limit=128):
    value = r.value(token, limit)
    _check(not re.search(r"[\r\n\t]", value))
    return value


def _column(r, token):
    _check(token in r.quoted or _match(r"[\w-]{1,128}", token))
    return _plain(r, token)


def _csv(r):
    w = r.words
    if m := _match(r"(?:import|load|convert) (.+?) (?:as|to|into) (?:an? )?sqlite table ([A-Za-z]\w{0,39}) "
                   r"with (?:columns?|schema)[: ]+(.+?)[,;]? (?:with |using )?(?:primary )?key ([A-Za-z]\w{0,39})", w):
        schema = _schema(m[3])
        _check(schema.get(m[4]) in ("int", "text") and
               all(_match(r"[A-Za-z][A-Za-z0-9_]{0,39}", v) and not v.lower().startswith("sqlite_") for v in (*schema, m[2])))
        return 144, {"source": r.one(m[1], ".csv"), "name": m[2], "schema": schema, "primary": m[4]}
    field = rf"({_Q}|[\w-]+)"
    prefix = r"(?:(?:show me|show|calculate|compute|give me|what is|what's|find) (?:the )?)?"
    aggregate = rf"(count rows|count the rows|how many rows|sum|total|average|mean|minimum|min|maximum|max)(?: (?:of )?{field})?"
    group = rf"(?: (?:by|grouped by|per|for each) {field})?"
    if m := _match(rf"{prefix}{aggregate}{group} (?:from|in|for|of) ((?!.* (?:grouped by|for each|by|per) ).+)", w):
        operation, column, key, ref = m.groups()
    elif m := _match(rf"{prefix}{aggregate} (?:from|in|for|of) (.+?){group}", w):
        operation, column, ref, key = m.groups()
    elif m := _match(rf"(?:in|using|from) (.+?),? {prefix}{aggregate}{group}", w):
        ref, operation, column, key = m.groups()
    else:
        return None
    op = operation.lower()
    op = {"count the rows": "count rows", "how many rows": "count rows", "total": "sum",
          "mean": "average", "min": "minimum", "max": "maximum"}.get(op, op)
    _check(bool(column) == (op != "count rows"))
    data = {"source": r.one(ref, ".csv"), "aggregate": op}
    if column:
        data["column"] = _column(r, column)
    if key:
        data["group"] = _column(r, key)
    return 156, data


def _selected_text(r):
    w = r.words
    title = rf"(?: (?:named|called|titled) ({_Q}))?"
    creator = rf"(?: by ({_Q}))?"
    if m := (_match(rf"{_CHANGE} (.+?) (?:to|into|as) (?:an? )?(?:epub(?: file)?|e-?book){title}{creator}", w)
             or _match(rf"{_DO} (?:epub|e-?book) (?:from|of) (.+?){title}{creator}", w)):
        data = {"source": r.one(m[1], *_TEXT)}
        if m[2]:
            data["title"] = _plain(r, m[2])
        if m[3]:
            data["author"] = _plain(r, m[3])
        return 52, data
    if m := _match(r"(?:list|extract|show|find|pull out|identify) (?:me )?(?:the |any )?"
                   r"(?:tasks|action items|action lines|to-?dos|due dates|next steps)(?: and due dates)? "
                   r"(?:in|from|inside) (.+)", w):
        return 94, {"source": r.one(m[1], *_TEXT)}
    if m := _match(r"(?:summari[sz]e|condense|give me (?:a |an )?(?:short |extractive )?summary of) (.+?)"
                   r"(?: (?:in|with|using) (?:up to )?([0-9]{1,2}) (?:original )?sentences?)?", w):
        return 430, {"source": r.one(m[1], *_TEXT), "max_sentences": _bounded(m[2] or "3", 1, 10)}
    if m := _match(r"(?:append|add) (.+?) to (?:the end of )?(?:a copy of )?(.+)", w):
        return 17, {"source": r.one(m[2], *_TEXT), "target": "local-buffer", "repeat": 1,
                    "steps": [{"action": "end"}, {"action": "type", "text": r.value(m[1], 2000)}]}
    if m := _match(r"(?:prepend|prefix) (.+?) to (?:a copy of )?(.+)", w):
        return 17, {"source": r.one(m[2], *_TEXT), "target": "local-buffer", "repeat": 1,
                    "steps": [{"action": "select", "start": 0, "end": 0}, {"action": "type", "text": r.value(m[1], 2000)}]}
    if m := _match(r"(?:use|apply|try) (ctrl|alt)\+(shift\+)?([a-z]) (?:to|for) (upper ?case|lower ?case|title case) "
                   r"(?:on |in )?(?:a copy of )?(.+)", w):
        chord = (m[1] + "+" + (m[2] or "") + m[3]).lower()
        return 14, {"source": r.one(m[5], *_TEXT), "target": "local-buffer", "activate": chord,
                    "shortcuts": [{"binding": chord, "action": m[4].lower()[:5]}]}
    if m := _match(r"(?:suggest|propose) folders for (.+?) (?:based on|using|with) (?:keywords? )?(.+)", w):
        taxonomy = []
        for group in re.split(r"\s*;\s*", m[2]):
            part = _match(rf"({_LABEL})\s*(?::| for)\s*(.+)", group)
            _check(part and len(taxonomy) < 32 and all(_normalize(g["id"]) != _normalize(part[1]) for g in taxonomy))
            words = [_plain(r, v, 40) for v in _split(part[2])]
            _check(1 <= len(words) <= 40 and all(_match(r"[\w-]+", word) for word in words))
            taxonomy.append({"id": part[1], "keywords": words})
        return 37, {"files": r.selection(m[1], _TEXT), "taxonomy": taxonomy}


def _permissioned_ocr(r):
    """A positive, unquoted declaration must finish this one request."""
    request = _match(r"(.+?)[,;]? i have permission to use (?:the|this) "
                     r"(?:image|screen[ -]?(?:shot|capture|grab)|file)", r.words)
    if not request:
        return None
    named = _match(r"(?:use )?tesseract *: *(.+)", request[1])
    command = named[1] if named else request[1]
    action = _match(r"(?:use tesseract to )?(?:(?:use )?tesseract on|ocr(?: (?:from|in|on))?|"
                    r"(?:(?:read|extract|recogni[sz]e) (?:the )?(?:text|words)(?: with word boxes)?|"
                    r"identify (?:the )?words and their positions) (?:from|in|on)) (.+)", command)
    if not action and not named:
        return None
    return 18, {"source": r.one(action[1] if action else command, ".png"), "capture_consent": True}


def selected(r):
    w = r.words
    if ocr := _permissioned_ocr(r):
        return ocr
    if m := _match(r"(?:read|decode|scan) (?:the |this )?(?:hive )?qr(?: code)? (?:from|on|in) (.+)", w):
        return 10, {"source": r.one(m[1], ".png")}
    if m := _match(rf"(?:read|inspect|check|show) (?:the )?smart (?:status|snapshot|report) (?:for|of) "
                   rf"({_Q}|{_LABEL}) (?:from|in|using) (.+)", w):
        return 34, {"source": r.one(m[2], ".json"), "device": _plain(r, m[1], 160)}
    if m := _match(r"(?:find|show|look for|list) (?:visually )?similar (?:images|photos|pictures) "
                   r"(?:in|among|from) (.+?) with (?:maximum |max )?hamming(?: distance)? ([0-9]{1,2}) "
                   r"and (?:maximum |max )?colou?r (?:difference|distance) ([0-9]{1,2})", w):
        return 36, {"files": r.selection(m[1], (".png",), minimum=2),
                    "max_hamming": _bounded(m[2], 0, 12), "max_color_distance": _bounded(m[3], 0, 80)}
    if m := _match(rf"(?:write|draft|prepare) (?:an? )?(?:unsent )?reply to (.+?) (?:for|addressed to) "
                   rf"({_Q})(?: saying |:\s*)({_Q})", w):
        return 81, {"source": r.one(m[1], ".eml"), "recipient": _email(r, m[2]), "reply": r.value(m[3], 3500)}
    if m := _match(rf"{_DO} (?:meeting )?minutes (?:from|using) (.+?)[,;]? i have permission to use (?:this file|these captions)", w):
        return 98, {"captions": r.one(m[1], ".vtt"), "consent": True}
    if all(n.lower().endswith(".csv") for n in r.names):
        return _csv(r)
    if all(n.lower().endswith(_TEXT) for n in r.names):
        return _selected_text(r)


def _email(r, token):
    value = _plain(r, token, 160)
    _check(_match(r"[A-Za-z0-9._+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", value))
    return value


def _clock(value):
    _check(_match(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value), "Use a 24-hour clock in HH:MM format.")
    return value


def _zone(value):
    aliases = {"utc": "UTC", "new york": "America/New_York", "chicago": "America/Chicago",
               "los angeles": "America/Los_Angeles", "london": "Europe/London", "paris": "Europe/Paris",
               "berlin": "Europe/Berlin", "tokyo": "Asia/Tokyo", "sydney": "Australia/Sydney",
               "vancouver": "America/Vancouver", "singapore": "Asia/Singapore", "toronto": "America/Toronto",
               "delhi": "Asia/Kolkata", "kolkata": "Asia/Kolkata", "shanghai": "Asia/Shanghai"}
    if value.lower() in aliases:
        return aliases[value.lower()]
    _check(_match(r"[A-Za-z_]+/[A-Za-z_]+(?:/[A-Za-z_]+)?", value))
    return value


def _planning(r):
    w = r.words
    time = r"([0-9]{2}:[0-9]{2})"
    if m := _match(rf"(?:what time (?:is|will) (?:it be )?|convert )({_DATE}) (?:at )?{time} utc (?:in|to) (.+)", w):
        zones = [_zone(z) for z in _split(m[3])]
        _check(len(zones) == len(set(zones)) <= 50)
        return 6, {"timestamp": _day(m[1]) + "T" + _clock(m[2]) + ":00Z", "zones": zones}
    if m := _match(rf"(?:{_DO}|export an?) (?:ics |calendar )?(?:alarm|reminder) file (?:called |for )?"
                   rf"({_Q}) (?:on )?({_DATE}) at {time} ([A-Za-z_/ ]+?)"
                   r"(?: every ([0-9]{1,3}) days? for ([0-9]{1,3}) (?:times|occurrences))?", w):
        return 5, {"id": "reminder", "title": _plain(r, m[1], 100), "local_start": _day(m[2]) + "T" + _clock(m[3]),
                   "zone": _zone(m[4]), "every_days": _bounded(m[5] or "1", 1, 365),
                   "count": _bounded(m[6] or "1", 1, 100)}
    if m := _match(rf"(?:check|review|show me) (?:the |my )?routine ({_Q}) every ([0-9]{{1,3}}) days? "
                   rf"from ({_DATE}) as of ({_DATE})(?:,? completed (?:on )?(.+)|,? (nothing completed))", w):
        completed = [_day(day) for day in _split(m[5])] if m[5] else []
        _check(len(set(completed)) == len(completed))
        return 89, {"today": _day(m[4]), "routines": [{"id": "routine1", "title": _plain(r, m[1]),
                    "every_days": _bounded(m[2], 1, 365), "start": _day(m[3]), "completed": completed}]}
    if m := _match(rf"(?:schedule|plan) (?:my |the )?(day|project {_LABEL}) (?:on )?({_DATE}) "
                   rf"from {time} to {time} utc(?: with |:\s*)(.+)", w):
        day = _day(m[2])
        begin = day + "T" + _clock(m[3]) + ":00Z"
        end = day + "T" + _clock(m[4]) + ":00Z"
        _check(begin < end, "Give a day with an end time after the opening time.")
        tasks, notes = [], []
        personal = m[1].lower() == "day"
        for i, item in enumerate(_split(m[5]), 1):
            part = _match(rf"({_Q}|[\w][\w .'-]{{0,90}}?) (?:for )?([0-9]{{1,3}}) (?:minutes?|mins?)(?: after ({_LABEL}))?", item)
            _check(part and i <= 100)
            label = _plain(r, part[1])
            minutes = _bounded(part[2], 1, 960)
            if personal:
                _check(not part[3])
                notes.append(f"[{minutes}m] {label}")
            else:
                _check(_match(_LABEL, label) and all(t["id"] != label for t in tasks))
                _check(not part[3] or any(t["id"] == part[3] for t in tasks))
                tasks.append({"project": m[1].split()[1], "id": label, "title": label, "minutes": minutes,
                              "after": [part[3]] if part[3] else [], "deadline": end})
        if personal:
            return 95, {"start": begin, "end": end, "notes": notes}
        return 99, {"start": begin, "end": end, "tasks": tasks}
    if m := _match(rf"(?:plan|schedule) (?:my )?study days (.+?) with (?:a )?(?:target|threshold) "
                   r"([0-9]{1,3})%?(?: and scores |:\s*)(.+)", w):
        days = [_day(day) for day in _split(m[1])]
        _check(len(days) == len(set(days)) and days)
        topics = []
        for item in _split(m[3]):
            part = _match(rf"({_LABEL}) ([0-9]{{1,3}})%?(?: after ({_LABEL}))?", item)
            _check(part and len(topics) < 80 and all(t["id"] != part[1] for t in topics))
            _check(not part[3] or any(t["id"] == part[3] for t in topics))
            topics.append({"id": part[1], "score": _bounded(part[2], 0, 100), "requires": [part[3]] if part[3] else []})
        return 138, {"days": days, "threshold": _bounded(m[2], 1, 100), "topics": topics}


def _writing(r):
    w = r.words
    if m := _match(rf"{_DO} (?:unsent )?(?:message|text message|instant message) (?:for|to) "
                   rf"({_Q}|{_LABEL})(?: saying | that says |:\s*)({_Q})", w):
        return 82, {"contacts": [{"id": "contact1", "name": _plain(r, m[1])}], "recipient_id": "contact1",
                    "message": r.value(m[2], 3500)}
    if m := _match(rf"{_DO} (?:vcard|contact card) for ({_Q}) (?:with )?email ({_Q})(?: and phone ({_Q}))?", w):
        entry = {"id": "contact1", "name": _plain(r, m[1], 120), "email": _email(r, m[2])}
        if m[3]:
            entry["phone"] = _plain(r, m[3], 29)
            _check(_match(r"\+?[0-9 ()-]{5,28}", entry["phone"]))
        return 83, {"contacts": [entry]}
    if m := _match(rf"{_DO} (?:form letters|personalized letters) for (.+?) (?:using|with) "
                   rf"(?:the )?(?:template )?({_Q})", w):
        template = r.value(m[2], 3000)
        _check("{{name}}" in template and not re.search(r"[{}]", template.replace("{{name}}", "")))
        persons = _split(m[1])
        _check(1 <= len(persons) <= 48 and all(token in r.quoted for token in persons))
        return 47, {"template": template, "recipients":
                    [{"id": f"contact{i}", "name": _plain(r, name)} for i, name in enumerate(persons, 1)]}
    if m := _match(rf"translate ({_Q}) (?:into|to) ({_LABEL}) using (?:the |my )?(?:glossary|translations?)[: ]+(.+)", w):
        memory = {}
        for item in re.split(r"\s*;\s*", m[3]):
            pair = _match(rf"({_Q})\s*(?:means|=)\s*({_Q})", item)
            _check(pair)
            source = _plain(r, pair[1], 512)
            _check(source not in memory)
            memory[source] = _plain(r, pair[2], 512)
        return 56, {"language": _plain(r, m[2], 35), "document": r.value(m[1], 3000), "memory": memory}
    if m := _match(rf"look up ({_Q}) from ({_LABEL}) (?:to|in) ({_LABEL}) using (?:the |my )?glossary[: ]+(.+)", w):
        rows = []
        _check(m[2].casefold() != m[3].casefold())
        for item in re.split(r"\s*;\s*", m[4]):
            pair = _match(rf"({_Q})\s*(?:means|=)\s*({_Q})", item)
            _check(pair)
            rows.append({"from": m[2], "to": m[3], "word": _plain(r, pair[1], 90),
                         "translation": _plain(r, pair[2], 240), "source": "Supplied glossary"})
        return 124, {"from": m[2], "to": m[3], "word": _plain(r, m[1], 90), "entries": rows}
    if m := _match(rf"{_DO} (beginner|intermediate|advanced) (?:reading guide|guided reading) "
                   rf"for ({_Q}) with (?:the )?(?:glossary|definition)[: ]+(.+)", w):
        glossary = []
        for item in re.split(r"\s*;\s*", m[3]):
            pair = _match(rf"({_Q})\s*(?:means|=)\s*({_Q})", item)
            _check(pair and len(glossary) < 40)
            glossary.append({"term": _plain(r, pair[1], 80), "explanation": _plain(r, pair[2], 300)})
        return 134, {"level": m[1].lower(), "lesson": r.value(m[2], 3000), "glossary": glossary}
    if m := _match(rf"{_DO} (?:cited|quoted) (?:report|pdf) (?:titled |called )?({_Q}) from "
                   rf"(?:source )?({_Q})(?: containing |:\s*)({_Q}) (?:quoting|with quote) ({_Q})", w):
        title = _plain(r, m[1], 50)
        label = _plain(r, m[2], 120)
        body, quote = r.value(m[3], 3500), _plain(r, m[4], 350)
        _check(quote in body and all(v.isascii() for v in (title, label, quote)))
        return 60, {"title": title, "sources": [{"id": "source1", "title": label, "text": body}],
                    "claims": [{"source": "source1", "quote": quote}]}


def _analysis(r):
    w = r.words
    if m := _match(r"(?:check|verify) (?:my |these |the )?(?:linear |algebra )?(?:equation )?steps[: ]+(.+)", w):
        steps = []
        for item in _split(m[1]):
            part = _match(r"(-?[0-9]{0,6}) ?x(?: ?([+-]) ?([0-9]{1,6}))? ?= ?(-?[0-9]{1,6})", item)
            _check(part and len(steps) < 40)
            a = int(part[1] + "1") if part[1] in ("", "-") else int(part[1])
            _check(a)
            steps.append({"a": a, "b": int((part[2] or "") + (part[3] or "0")), "c": int(part[4])})
        _check(len(steps) >= 2)
        return 137, {"steps": steps}
    if m := _match(rf"(?:forecast|project) (?:the )?next ([0-9]{{1,2}}) days? (?:using|from) daily "
                   rf"(?:data|values|samples) (?:from|starting|beginning) (?:on )?({_DATE})[: ]+(.+)", w):
        begin = date.fromisoformat(_day(m[2]))
        values = _series(m[3], 8)
        horizon = _bounded(m[1], 1, 90)
        _check((date.max - begin).days >= len(values) - 1 + horizon)
        return 151, {"horizon": horizon, "observations": [
            {"date": (begin + timedelta(days=i)).isoformat(), "value": v} for i, v in enumerate(values)]}
    if m := _match(rf"(?:cluster|group) (?:the )?(?:values )?(.+?) into ([0-9]{{1,2}}) (?:groups|clusters) "
                   rf"(?:with|using) (?:a )?(?:maximum|max) distance (?:of )?({_DEC})", w):
        values = _series(m[1], 4)
        count, limit = _bounded(m[2], 2, 12), _number(m[3])
        _check(len(set(values)) >= count and 0 <= limit <= 1e9)
        return 152, {"clusters": count, "values": values, "max_distance": limit}
    if m := _match(rf"(?:flag|find|check for) (?:missing values and )?(?:values|numbers|data) outside "
                   rf"(?:the range )?({_DEC}) (?:to|through) ({_DEC})(?: in |:\s*)(.+)", w):
        low, high = _number(m[1]), _number(m[2])
        _check(low <= high)
        rows = []
        for i, word in enumerate(_split(m[3]), 1):
            _check(i <= 500 and _match(rf"(?:missing|blank|{_DEC})", word))
            rows.append({"id": f"row{i}", "value": None if word.lower() in ("missing", "blank") else _number(word)})
        return 158, {"field": "value", "min": low, "max": high, "seen": [], "rows": rows}


def spoken(r):
    return _planning(r) or _writing(r) or _analysis(r)
