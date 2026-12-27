"""Plain requests for the work queue, record recovery and code history tools (621-630, 671-675).

Whole-sentence matches only. Attached files supply data; their contents never choose a tool.
"""
from __future__ import annotations

from pathlib import PurePath
import re

from scaffold.creative.design import ActionError

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_THESE = r"(?:this|these|the|my)(?: attached| selected)?"
_QUEUE = rf"(?: in {_THESE} (?:work )?(?:queue|jobs|work orders|file))?"
_BUNDLE = rf"(?:in|from) {_THESE}(?: repository| git)? bundle"
_WORD = r"[\"“']?([^\"“”']{1,200}?)[\"”']?"
_REF = r"([A-Za-z0-9][A-Za-z0-9._/~^-]{0,99}?)"

# Editable examples for the tool picker, merged into coordinator/tool_requests.py.
REQUESTS = {f"HIVE-{n}": row for n, row in {
    621: ("Explain why these jobs are waiting on each other", ("queue.json",)),
    622: ("Which of these jobs can run together?", ("queue.json",)),
    623: ("How soon can these jobs finish?", ("queue.json",)),
    624: ("What does changing parser affect in these jobs?", ("queue.json",)),
    625: ("Simplify this activity map", ("queue.json",)),
    626: ("Find the error fragment 4F9A in these records", ("records.json",)),
    627: ("Show me the passage about \"timeout\" in this log", ("run.log",)),
    628: ("Make an edit packet from base.json to phone.json", ("base.json", "phone.json")),
    629: ("Review the edit packet packet.json against desktop.json", ("packet.json", "desktop.json")),
    630: ("Roll back the session in packet.json on current.json", ("packet.json", "current.json")),
    671: ("Make a separate checkout named fix-1 from main in this bundle", ("project.bundle",)),
    672: ("Compare the patches from main to old with main to new in this bundle", ("project.bundle",)),
    673: ("Find the commit where total.py stopped containing \"return 2\" in this bundle", ("project.bundle",)),
    674: ("Who last changed lines 1 to 2 of notes.txt in this bundle?", ("project.bundle",)),
    675: ("Prepare an offline handoff of main from this bundle", ("project.bundle",)),
}.items()}


def _need(condition, message):
    if not condition:
        raise ActionError(message)


def _one(names, suffix, what):
    _need(len(names) == 1 and PurePath(names[0]).suffix.lower() == suffix, f"Attach one {what}.")
    return names[0]


def _pair(names, first, second):
    found = {name.casefold(): name for name in names}
    wanted = [first.strip().casefold(), second.strip().casefold()]
    _need(len(names) == 2 and wanted[0] != wanted[1] and set(wanted) == set(found),
          "Attach the two JSON files and name both of them in the request.")
    return [found[name] for name in wanted]


def _search(names):
    if len(names) == 1 and names[0].lower().endswith(".json"):
        return {"records": names[0]}
    _need(names and all(PurePath(n).suffix.lower() in (".txt", ".log", ".md") for n in names),
          "Attach a records JSON file, or one or more text or log files.")
    return {"files": list(names)}


def parse(words, names):
    s = re.sub(r"^(?:(?:can|could|would|will) you )?(?:please )?", "", " ".join(words.split()).rstrip("?!."),
               flags=re.I)

    def match(pattern):
        return re.fullmatch(pattern, s, re.I)

    for number, pattern in (
            (621, rf"(?:explain|show) why {_THESE} (?:jobs|work orders) (?:are )?"
                  r"(?:waiting|blocked|stuck)(?: on each other)?"),
            (622, rf"which(?: of {_THESE})? (?:jobs|work orders) can (?:run|go) together{_QUEUE}"),
            (623, rf"how soon can {_THESE} (?:jobs|work orders) (?:all )?finish"),
            (625, rf"simplify {_THESE} (?:activity|work) map")):
        if match(pattern):
            return number, {"graph": _one(names, ".json", "work queue as a JSON file")}
    if m := match(rf"what (?:does|would|will) changing (.{{1,400}}?) (?:affect|touch){_QUEUE}"):
        return 624, {"graph": _one(names, ".json", "work queue as a JSON file"),
                     "changed": [x for x in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", m[1]) if x]}
    records = rf"{_THESE} (?:records?|logs?|reports?|files?)"
    if m := match(rf"find (?:the )?(?:(?:error|code) )?fragment {_WORD} in {records}"):
        return 626, dict(_search(names), fragment=m[1])
    if m := match(rf"(?:show|quote)(?: me)? the (?:evidence|passage|excerpt) (?:about|for|mentioning) "
                  rf"{_WORD} in {records}"):
        return 627, dict(_search(names), query=m[1])
    if m := match(rf"(?:make|pack) (?:an? )?(?:offline )?edit packet from {_WORD} to {_WORD}"):
        old, new = _pair(names, m[1], m[2])
        return 628, {"baseline": old, "edited": new}
    if m := match(rf"review (?:the )?edit packet {_WORD} against {_WORD}"):
        packet, desktop = _pair(names, m[1], m[2])
        return 629, {"packet": packet, "desktop": desktop}
    if m := match(rf"roll back (?:the )?session in {_WORD} on {_WORD}"):
        packet, current = _pair(names, m[1], m[2])
        return 630, {"packet": packet, "current": current}

    what = "Git bundle file (it ends in .bundle)"
    if m := match(rf"(?:make|create) a separate checkout (?:named|called) ([A-Za-z0-9_-]{{1,64}})"
                  rf"(?: from {_REF})? {_BUNDLE}"):
        return 671, {"bundle": _one(names, ".bundle", what), "order": m[1], **({"base": m[2]} if m[2] else {})}
    if m := match(rf"compare (?:the )?patches from {_REF} to {_REF} with {_REF} to {_REF} {_BUNDLE}"):
        return 672, {"bundle": _one(names, ".bundle", what), "old": [m[1], m[2]], "new": [m[3], m[4]]}
    if m := match(rf"find (?:the )?(?:first )?commit where {_WORD} (stopped|started) containing "
                  rf"[\"“](.{{1,500}}?)[\"”] {_BUNDLE}"):
        rule = "contains" if m[2].lower() == "stopped" else "lacks"
        return 673, {"bundle": _one(names, ".bundle", what), "check": {"file": m[1], rule: m[3]}}
    if m := match(rf"who (?:last )?changed lines? (\d{{1,7}})(?: to (\d{{1,7}}))? of {_WORD} {_BUNDLE}"):
        return 674, {"bundle": _one(names, ".bundle", what), "file": m[3],
                     "start": int(m[1]), "end": int(m[2] or m[1])}
    if m := match(rf"(?:prepare|make) an offline (?:repository )?handoff of {_REF}(?: since {_REF})? {_BUNDLE}"):
        return 675, {"bundle": _one(names, ".bundle", what), "refs": [m[1]],
                     **({"baseline": m[2]} if m[2] else {})}
    return None
