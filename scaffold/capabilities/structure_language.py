"""Plain requests for PDF structure (686-690), local page replays (656-660) and a table in a picture (717).

Whole-sentence matches only. Attached files supply data; their contents never choose a tool.
Page replays use the defaults: every control, the input and output elements, and #events.
"""
from __future__ import annotations

from pathlib import PurePath
import re

from scaffold.creative.design import ActionError

from .web_replay import LOCALES

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_ZONE = r"([A-Za-z_]+(?:/[A-Za-z0-9_+\-]+){1,2}|UTC)"
_INSTANT = r"(\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d)?(?:Z|[+-]\d\d:\d\d))"

# Editable examples for the tool picker, merged into coordinator/tool_requests.py.
REQUESTS = {f"HIVE-{n}": row for n, row in {
    656: ("Find overlapping controls on this page", ("menu.html",)),
    657: ("Show this page at 2026-03-01T00:30:00Z in America/Los_Angeles and Asia/Tokyo", ("event.html",)),
    658: ("Audit the number formats on this page for en-US and de-DE", ("price.html",)),
    659: ("Replay the location path in path.json on this page", ("fence.html", "path.json")),
    660: ("Audit the light and dark themes of this page", ("themes.html",)),
    686: ("Find printed page 1 in this PDF", ("book.pdf",)),
    687: ("List reading ranges from the bookmarks in this PDF", ("report.pdf",)),
    688: ("List the files embedded in this PDF", ("paper.pdf",)),
    689: ("Compare the form fields in old-form.pdf and new-form.pdf", ("old-form.pdf", "new-form.pdf")),
    690: ("Check this PDF for conflicting metadata", ("memo.pdf",)),
    717: ("Rebuild the table in this picture", ("table.png",)),
}.items()}


def _one(names, suffixes, what):
    if len(names) != 1 or PurePath(names[0]).suffix.lower() not in suffixes:
        raise ActionError(f"Attach one {what}.")
    return names[0]


def _page(names):
    return _one(names, (".html", ".htm"), "self-contained HTML page")


def parse(words, names):
    s = re.sub(r"^(?:(?:can|could|would|will) you )?(?:please )?", "", " ".join(words.split()).rstrip("?!."),
               flags=re.I)

    def match(pattern):
        return re.fullmatch(pattern, s, re.I)

    if match(r"(?:find|check for) (?:missed|overlapping)(?: or (?:missed|overlapping))? "
             r"(?:controls|touch targets) on this page"):
        return 656, {"page": _page(names)}
    if m := match(rf"show this page at {_INSTANT} in {_ZONE} and {_ZONE}"):
        return 657, {"page": _page(names), "instant": m[1].upper(), "zones": [m[2], m[3]]}
    if m := match(r"audit the number formats? on this page(?: for ([a-z]{2}-[a-z]{2}) and ([a-z]{2}-[a-z]{2}))?"):
        found = {x.lower(): x for x in LOCALES}
        args = {"page": _page(names)}
        if m[1]:
            args["locales"] = [found.get(m[i].lower(), m[i]) for i in (1, 2)]
        return 658, args
    if m := match(r"replay the (?:location|geofence) path in (.{1,120}?\.json) on this page"):
        found = {name.casefold(): name for name in names}
        path = found.pop(m[1].casefold(), None)
        if path is None:
            raise ActionError("Attach the page and the path file, and name the path file in the request.")
        return 659, {"page": _page(list(found.values())), "path": path}
    if match(r"audit the (?:light and dark|dark and light) themes (?:of|on) this page"):
        return 660, {"page": _page(names)}

    # A screen capture needs the permission sentence at the end; the coordinator checks it.
    if match(r"rebuild (?:the |this )?table(?: structure)?(?: (?:in|from|of) (?:this|the) (?:picture|image|photo|table|"
             r"screen[ -]?(?:shot|capture|grab)))?(?:[,;]? i have permission to use (?:the|this) "
             r"(?:image|screen[ -]?(?:shot|capture|grab)|file))?"):
        return 717, {"image": _one(names, (".png", ".jpg", ".jpeg"), "PNG or JPG picture of one table")}

    pdf = ("PDF", "file")
    if m := match(r"(?:find|look up) printed page ([A-Za-z0-9\-]{1,30}) in this pdf"):
        return 686, {"pdf": _one(names, (".pdf",), " ".join(pdf)), "reference": m[1]}
    for number, pattern in (
            (686, r"list the (?:printed )?page labels (?:in|of) this pdf"),
            (687, r"(?:list|show) (?:the )?reading ranges (?:from|using) the bookmarks (?:in|of) this pdf"),
            (688, r"list the (?:files|supplements) embedded in this pdf"),
            (690, r"check this pdf for conflicting (?:document )?metadata")):
        if match(pattern):
            return number, {"pdf": _one(names, (".pdf",), "PDF file")}
    if m := match(r"compare the form (?:fields|templates) in (.{1,120}?\.pdf) and (.{1,120}?\.pdf)"):
        found = {name.casefold(): name for name in names}
        wanted = [m[1].casefold(), m[2].casefold()]
        if len(names) != 2 or set(wanted) != set(found) or wanted[0] == wanted[1]:
            raise ActionError("Attach the two PDF forms and name both of them, older first.")
        return 689, {"before": found[wanted[0]], "after": found[wanted[1]]}
    return None
