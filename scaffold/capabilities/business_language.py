"""Local business requests. A chosen data file supplies records, never permission."""
from __future__ import annotations

import re

from .office_language import _Q, _Request, _Unrecognized, _check, _match
from .productivity_base import require, source

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

# These are complete requests. Match the entire request before interpreting
# any grant. A quote, label, filename or field inside the file cannot grant it.
_REQUESTS = {
    481: ("Deduplicate my customer list by email|Create a names only copy of my customer list", "contacts"),
    482: ("Prepare a sales quote from this order|Make a quote and order form from this file",
          "id version recipient currency items tax_bps"),
    485: ("Check the address and parcel history in this file|Prepare an unpaid address proof from my order",
          "order carrier options address history"),
    486: ("Check this appointment list for conflicts|Check my booking changes", "resource changes"),
    488: ("Check this monthly trial balance|Check my journal entries for a balanced month", "month journal"),
    490: ("Fill an application draft from this form|Check the required fields in this application", "fields values"),
    491: ("Summarize my survey answers|Make a feedback survey from this file", "title questions responses"),
    492: ("Draft product copy from these facts|Write a product description from this file",
          "name facts style max_chars"),
    493: ("Sort my support tickets using these policies|Draft replies for these support tickets", "policies tickets"),
    495: ("Organize my trip from these bookings|Check my itinerary for travel conflicts", "bookings legs"),
    496: ("Organize these medical records for review|List the observations in these records by date", "records"),
    497: ("Compare the two contract versions in this file|Show changes in these clauses",
          "jurisdiction old_version new_version old new"),
    498: ("Check these competitor quotes against their sources|Prepare market evidence from these excerpts",
          "question sources claims"),
    499: ("Build a launch plan from my project file|Plan my launch from these tasks and risks",
          "start end brief tasks risks months history_cents scenarios"),
    500: ("Reconcile these orders against the stock copy|Rehearse this local order workflow",
          "customers stock orders"),
}
_LOOKUP = {word.casefold(): number for number, (choices, _) in _REQUESTS.items() for word in choices.split("|")}
_PRIVATE = frozenset({481, 485, 496})
_PERMISSION = "I have permission to process these records locally"
_RECONCILE = "I approve reading customer IDs, adjusting a stock copy and writing a draft ledger"
_GRANTS = ("read_customer_ids", "adjust_stock_copy", "write_draft_ledger")


def _settings(n):
    if n in _PRIVATE:
        return {"authorized": True, **({"view": "names_only"} if n == 481 else {})}
    if n == 500:
        return {"grants": list(_GRANTS)}
    return {}


def _selected(words, names):
    # Only exact labels below, including the noun "launch plan". Never
    # interpret an embedded command or accept a permission suffix.
    words = re.sub(r"^(?:(?:can|could|will|would) you )?(?:please[, ]+)?", "",
                   " ".join(words.split()).rstrip("?.!"), flags=re.I)
    for sentence, allowed in ((_PERMISSION, _PRIVATE), (_RECONCILE, {500})):
        if words.casefold().startswith(sentence.casefold()):
            suffix = words[len(sentence):]
            if not suffix.startswith((". ", ", ")):
                return None
            number = _LOOKUP.get(suffix[2:].casefold())
            if number not in allowed:
                return None
            break
    else:
        number = _LOOKUP.get(words.casefold())
        if number is None:
            return None
        _check(number not in _PRIVATE, "State that you have permission to process these records locally.")
        _check(number != 500, "Approve reading customer IDs, adjusting a stock copy and writing a draft ledger.")
    _check(len(names) == 1 and names[0].casefold().endswith(".json"),
           "Choose one JSON file with these fields — " + ", ".join(_REQUESTS[number][1].split()) + ".")
    return number, {"business_file": names[0], **_settings(number)}


def parse(words, names):
    try:
        if names:
            return _selected(words, names)
        r = _Request(words, names)
        if m := _match(rf"(?:write|draft|make) (?:a )?(compact|catalog) (?:product )?description for ({_Q})"
                       rf" (?:using|from) ({_Q}(?:,? (?:and )?{_Q}){{0,9}})(?: (?:in|up to) (\d{{2,4}}) characters)?", r.words):
            chars = int(m[4] or 512)
            _check(12 <= chars <= 2048, "Use a description limit of 12 to 2048 characters.")
            return 492, {"name": r.value(m[2], 100), "facts": [r.value(q[0], 180) for q in re.finditer(_Q, m[3])],
                         "style": m[1].lower(), "max_chars": chars}
        if m := _match(rf"(?:make|create|draft) (?:a )?survey (?:called|titled) ({_Q}) asking ({_Q})"
                       rf" with (?:options |answers )?({_Q}) or ({_Q})", r.words):
            choices = [r.value(k, 80) for k in (m[3], m[4])]
            _check(choices[0] != choices[1], "Use two different survey answers.")
            return 491, {"title": r.value(m[1], 180), "responses": [],
                         "questions": [{"id": "q1", "prompt": r.value(m[2], 240), "options": choices}]}
        if m := _match(rf"compare (?:this |the )?clause in ({_Q}) from ({_Q}) to ({_Q})", r.words):
            return 497, {"jurisdiction": r.value(m[1]), "old_version": "original", "new_version": "revision",
                         "old": [{"id": "1", "text": r.value(m[2], 1000)}],
                         "new": [{"id": "1", "text": r.value(m[3], 1000)}]}
        if number := _LOOKUP.get(r.words.casefold()):
            _check(False, "Choose one JSON file with these fields — " + ", ".join(_REQUESTS[number][1].split()) + ".")
    except _Unrecognized:
        return None
    return None


def bind(n, d, root):
    """Run and verify from the same bounded, user-selected data schema."""
    if "business_file" not in d:
        return d
    from scaffold.coordinator.f17_http import parse_strict_json

    require(n in _REQUESTS)
    controls = _settings(n)
    require(set(d) == {"business_file", *controls} and
            all(type(d[k]) is type(v) and d[k] == v for k, v in controls.items()),
            "Supply the matching permissions separately from the file.")
    data = parse_strict_json(source(root, d["business_file"], (".json",), 512 * 1024).read_bytes())
    required = set(_REQUESTS[n][1].split())
    optional = {"avoid"} if n == 492 else set()
    require(type(data) is dict and required <= data.keys() <= required | optional,
            "Check the fields in the selected business records. Do not include permissions in the file.")
    return {**data, **controls}
