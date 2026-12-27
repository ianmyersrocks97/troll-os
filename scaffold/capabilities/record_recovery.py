"""HIVE-626..630: find text in records and reconcile offline registry edits.

Search uses a throwaway in-memory SQLite FTS5 index. Edits travel in our own
change journal (this Python has no SQLite changesets): every change keeps the
whole row before and after, and a digest over the journal catches damage.
A list argument may be given inline or as the name of an attached JSON file.
"""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
import sqlite3

from .core import Blocked, Tool
from .productivity_base import load, read, report, require, text

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
FORMAT = "hive-journal-1"
MAX_ROWS = 5000


def _rows(value, root):
    """{id: row} from a registry: {"records":[...]} or the list itself."""
    if isinstance(value, str):
        value = load(root, value)
    if type(value) is dict:
        value = value.get("records")
    require(type(value) is list and len(value) <= MAX_ROWS, f"Give a records list of at most {MAX_ROWS} rows.")
    out = {}
    for row in value:
        require(type(row) is dict, "Each record must be an object with an id.")
        key = text(row.get("id"), 128)
        require(key not in out, "Two records share one id.")
        out[key] = row
    return out


def _documents(d, root):
    """{id: text} from records, or one document per attached text file."""
    require(type(d) is dict, "Give records or text files to search.")
    if "files" in d:
        require(type(d["files"]) is list and 0 < len(d["files"]) <= 16, "Choose 1 to 16 text files.")
        docs = {name: read(root, name) for name in d["files"]}
    else:
        docs = {k: row.get("text") for k, row in _rows(d.get("records"), root).items()}
    require(docs and all(isinstance(v, str) and v for v in docs.values()), "Every record needs some text.")
    return docs


def _index(docs, tokenizer):
    db = sqlite3.connect(":memory:")
    db.execute(f"create virtual table t using fts5(id unindexed, body, tokenize='{tokenizer}')")
    db.executemany("insert into t values (?, ?)", docs.items())
    return db


def _phrase(value):
    return '"' + value.replace('"', '""') + '"'


def _lookup_run(d, root):
    docs = _documents(d, root)
    fragment = text(d.get("fragment"), 200)
    if len(fragment) < 3:
        # Trigrams need three characters. Shorter fragments go to a plain scan.
        route, found = "plain scan", [k for k, v in docs.items() if fragment.casefold() in v.casefold()]
    else:
        with closing(_index(docs, "trigram")) as db:
            route = "trigram index"
            found = [r[0] for r in db.execute("select id from t where t match ?", (_phrase(fragment),))]
    return {"files": [report(root, "record-matches", {"fragment": fragment, "route": route, "ids": sorted(found)})]}


def _excerpt_run(d, root):
    docs = _documents(d, root)
    query = text(d.get("query"), 200)
    with closing(_index(docs, "unicode61")) as db:
        rows = db.execute("select id, snippet(t, 1, '[', ']', '…', 24) from t where t match ? order by rank limit 20",
                          (_phrase(query),)).fetchall()
    return {"files": [report(root, "record-excerpts",
                             {"query": query, "excerpts": [{"id": i, "passage": p} for i, p in rows]})]}


def _seal(changes):
    return hashlib.sha256(json.dumps(changes, sort_keys=True, ensure_ascii=False, allow_nan=False)
                          .encode()).hexdigest()


def _journal(old, new):
    changes = [{"id": k, "before": old.get(k), "after": new.get(k)}
               for k in sorted(old.keys() | new.keys()) if old.get(k) != new.get(k)]
    return {"format": FORMAT, "changes": changes, "sha256": _seal(changes)}


def _changes(value, root):
    """Accept only our own complete journal."""
    packet = load(root, value) if isinstance(value, str) else value
    if type(packet) is not dict or packet.get("format") != FORMAT or type(packet.get("changes")) is not list:
        raise Blocked("This is not a HIVE edit packet. Only journals made by HIVE-628 are accepted.")
    changes = packet["changes"]
    if not all(type(c) is dict and set(c) == {"id", "before", "after"} for c in changes):
        raise Blocked("This packet is compact: it lacks the earlier or later rows, so it cannot be trusted or undone.")
    if packet.get("sha256") != _seal(changes):
        raise Blocked("The edit packet is damaged or was altered after it was made.")
    require(0 < len(changes) <= MAX_ROWS and len({c["id"] for c in changes}) == len(changes)
            and all(row is None or type(row) is dict and row.get("id") == c["id"]
                    for c in changes for row in (c["before"], c["after"])),
            "The edit packet has no changes or mismatched rows.")
    return changes


def _packet_run(d, root):
    require(type(d) is dict and "baseline" in d and "edited" in d, "Give the earlier copy and the edited copy.")
    old, new = _rows(d["baseline"], root), _rows(d["edited"], root)
    packet = _journal(old, new)
    if not packet["changes"]:
        raise Blocked("The two copies hold the same records. There is nothing to pack.")
    return {"files": [report(root, "edit-packet", packet)]}


_ABSENT = object()


def _review_run(d, root):
    require(type(d) is dict and "packet" in d and "desktop" in d, "Give the edit packet and the desktop copy.")
    changes, live = _changes(d["packet"], root), _rows(d["desktop"], root)
    conflicts, clean = [], []
    for c in changes:
        key, before, after, here = c["id"], c["before"], c["after"], live.get(c["id"])
        if here == after:
            continue
        if before is None or after is None or here is None:  # row added or removed on either side
            (clean if here == before else conflicts).append(
                {"id": key, "field": None, "base": before, "incoming": after, "desktop": here})
            continue
        for field in sorted(before.keys() | after.keys()):
            b, a, h = (row.get(field, _ABSENT) for row in (before, after, here))
            if a == b or h == a:
                continue
            entry = {"id": key, "field": field, "base": None if b is _ABSENT else b,
                     "incoming": None if a is _ABSENT else a, "desktop": None if h is _ABSENT else h}
            (clean if h == b else conflicts).append(entry)
    return {"files": [report(root, "edit-review",
                             {"conflicts": conflicts, "safe_to_apply": clean, "desktop_changed": False})]}


def _undo_run(d, root):
    require(type(d) is dict and "packet" in d and "current" in d, "Give the edit packet and the current copy.")
    changes, live = _changes(d["packet"], root), _rows(d["current"], root)
    later = [c["id"] for c in changes if live.get(c["id"]) != c["after"]]
    if later:
        raise Blocked("Nothing was undone. These records changed after that session, so a later edit would be lost: "
                      + ", ".join(later[:8]) + ".")
    restored = dict(live)
    for c in changes:
        if c["before"] is None:
            restored.pop(c["id"])
        else:
            restored[c["id"]] = c["before"]
    return {"files": [report(root, "restored-registry", {"records": list(restored.values())}),
                      report(root, "inverse-packet", _journal(live, restored))]}


# --- independent checks: plain Python over the inputs, no SQLite and no journal code ---
def _json(root, value):
    return json.loads((root / value).read_text(encoding="utf-8-sig")) if isinstance(value, str) else value


def _table(root, value):
    value = _json(root, value)
    return {r["id"]: r for r in (value["records"] if isinstance(value, dict) else value)}


def _texts(d, root):
    if "files" in d:
        return {n: (root / n).read_bytes().decode("utf-8") for n in d["files"]}
    return {k: r["text"] for k, r in _table(root, d["records"]).items()}


def _lookup_check(d, result, root):
    out = _json(root, result["files"][0])
    wanted = sorted(k for k, v in _texts(d, root).items() if d["fragment"].lower() in v.lower())
    return out["ids"] == wanted


def _excerpt_check(d, result, root):
    out, docs = _json(root, result["files"][0]), _texts(d, root)
    words = d["query"].casefold().split()
    for row in out["excerpts"]:
        source = docs[row["id"]]
        plain = row["passage"].strip("…").replace("[", "").replace("]", "")
        if plain not in source.replace("[", "").replace("]", "") or "[" not in row["passage"]:
            return False
    # every record holding the exact words must be offered (up to the limit of 20)
    holding = [k for k, v in docs.items() if " ".join(words) in " ".join(v.casefold().split())]
    return len(holding) > 20 or set(holding) <= {r["id"] for r in out["excerpts"]}


def _packet_check(d, result, root):
    copy = _table(root, d["baseline"])
    for c in _json(root, result["files"][0])["changes"]:
        if copy.get(c["id"]) != c["before"]:
            return False
        copy.pop(c["id"], None)
        if c["after"] is not None:
            copy[c["id"]] = c["after"]
    return copy == _table(root, d["edited"])


def _review_check(d, result, root):
    out, live = _json(root, result["files"][0]), _table(root, d["desktop"])
    conflicts, clean = set(), set()
    for c in _json(root, d["packet"])["changes"]:
        b, a, h = c["before"], c["after"], live.get(c["id"])
        if h == a:
            continue
        if None in (a, b, h):
            (clean if h == b else conflicts).add((c["id"], None))
            continue
        for f in set(a) | set(b):
            new, old, here = [(f in row, row.get(f)) for row in (a, b, h)]
            if new != old and new != here:
                (clean if here == old else conflicts).add((c["id"], f))
    return (out["desktop_changed"] is False
            and {(r["id"], r["field"]) for r in out["conflicts"]} == conflicts
            and {(r["id"], r["field"]) for r in out["safe_to_apply"]} == clean
            and all(r["desktop"] == (live.get(r["id"]) if r["field"] is None else live[r["id"]].get(r["field"]))
                    for r in out["conflicts"]))


def _undo_check(d, result, root):
    live = _table(root, d["current"])
    expected = dict(live)
    for c in _json(root, d["packet"])["changes"]:
        expected.pop(c["id"], None)
        if c["before"] is not None:
            expected[c["id"]] = c["before"]
    back = _table(root, result["files"][0])
    for c in _json(root, result["files"][1])["changes"]:  # the inverse really leads there
        live.pop(c["id"], None)
        if c["after"] is not None:
            live[c["id"]] = c["after"]
    return back == expected == live


# --- examples ---
_BASE = [{"id": "scanner", "state": "ready", "owner": "Studio"}, {"id": "printer", "state": "ready"}]
_EDITED = [{"id": "scanner", "state": "repair", "owner": "Studio"}, {"id": "lamp", "state": "new"}]
_REPORTS = [{"id": "run-7", "text": "Start. " + "Warm up finished. " * 40 + "Failed with code ERR_GPU_4F9A1 at the end."},
            {"id": "run-8", "text": "Finished cleanly."}]


def _lookup_example(root):
    return {"records": _REPORTS, "fragment": "4F9A"}


def _excerpt_example(root):
    return {"records": _REPORTS, "query": "ERR_GPU_4F9A1"}


def _packet_example(root):
    return {"baseline": _BASE, "edited": _EDITED}


def _review_example(root):
    desktop = [{"id": "scanner", "state": "loaned", "owner": "Studio"}, _BASE[1]]
    return {"packet": _journal({r["id"]: r for r in _BASE}, {r["id"]: r for r in _EDITED}), "desktop": desktop}


def _undo_example(root):
    return {"packet": _journal({r["id"]: r for r in _BASE}, {r["id"]: r for r in _EDITED}), "current": _EDITED}


_SEARCH = "Searches only the records or text files you supply, in memory."
_EDITS = f"Works on copies of up to {MAX_ROWS} records keyed by id. Your live registry is never written."

TOOLS = [
    Tool(626, _lookup_run, _lookup_example, _lookup_check, scope="bounded",
         limits=_SEARCH + " Fragments under three characters use a plain scan.", aliases=("find an error fragment",)),
    Tool(627, _excerpt_run, _excerpt_example, _excerpt_check, scope="bounded",
         limits=_SEARCH + " Matches the words as a phrase, at most 20 records.", aliases=("quote the evidence",)),
    Tool(628, _packet_run, _packet_example, _packet_check, scope="bounded",
         limits=_EDITS + " The packet holds whole rows, so it is as private as they are.",
         aliases=("make an offline edit packet",)),
    Tool(629, _review_run, _review_example, _review_check, scope="bounded",
         limits=_EDITS + " It reports conflicts and applies nothing.", aliases=("review divergent edits",)),
    Tool(630, _undo_run, _undo_example, _undo_check, scope="bounded",
         limits=_EDITS + " Undoes only an intact HIVE packet, all or nothing. The digest detects damage, "
                         "not a deliberate forgery.",
         aliases=("roll back this registry session",)),
]
