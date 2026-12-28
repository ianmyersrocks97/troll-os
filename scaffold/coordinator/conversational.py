"""Bounded English phrasing for Trollie's deterministic routes. Never rewrites files or literal payloads."""
from __future__ import annotations

import datetime
import re

from scaffold.capabilities.media_language import _SPOKEN, _spoken_quantity
from scaffold.creative.design import ActionError, RequestHint

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_GREETING = re.compile(
    r"^(?:(?:hey|yo|hi|hello|ok(?:ay)?)[\s,!]+)?"
    r"(?:(?:trollie|troll os|tee|genie|hexgenie|hive(?![- ]*\d))\b[\s,!.:-]*)?"
    r"(?:(?:could|can|would|will) you\s+)?(?:please\s+)?", re.I)
_ASIDE = re.compile(r",?\s+(?:real quick|right quick|please|for me)[.!?]?$", re.I)


def request_words(text):
    """Strip leading address/politeness, never search and replace inside supplied text."""
    words = _GREETING.sub("", text.strip(), count=1)
    words = re.sub(r"^i (?:do not|don['’]?t) understand(?: (?:this|it|this (?:note|text)))?[,.;!? -]+"
                   r"(?:(?:can|could|would) you )?(?:please )?(?=summari[sz]e (?:this|the)(?: (?:note|text))?\s*:)",
                   "", words, flags=re.I)
    if re.match(r"^(?:no[,\s]|not\b|never\b|do not\b|don['’]?t\b|i (?:do not|don['’]?t)\b)", words, re.I):
        raise ActionError("Nothing was submitted. Tell me which action you want to take.")
    words = re.sub(r"^whip up\s+", "Make ", words, flags=re.I)
    words = re.sub(r"^gimme\s+", "Give me ", words, flags=re.I)
    if demo := re.fullmatch(r"show me how (?:the )?(.{1,160}?) works[.?!]?", words, re.I):
        if not re.fullmatch(r"(?:(?:this|my|the|our) )?(?:code ?base|repo(?:sitory)?|source code|code project)", demo[1], re.I):
            words = "Show a demo of " + demo[1]
    words = re.sub(r"^(?:give me |tell me )?(?:the )?gist of (?:this|the)(?: (?:note|text))?(?=\s*:)",
                   "Summarize this note", words, flags=re.I)
    return words


def without_aside(words):
    """Try only after full structured parsing misses. Never remove this from a literal payload."""
    return _ASIDE.sub("", words).removesuffix("?")


def spoken_numbers(text):
    """Use only within a numeric grammar. Leave malformed quantities for that grammar to reject."""
    text = re.sub(r"\ba (?=(?:hundred|thousand)\b)", "one ", text)
    return _SPOKEN.sub(lambda match: _spoken_quantity(match[0]), text)


def qr_payload(raw):
    """Distinguish actual data from references to missing data or private information."""
    from scaffold.capabilities.office_language import _QUOTES
    if link := re.fullmatch(r"(?:from|with|using) (.+)", raw, re.I):
        if _QUOTES.fullmatch(link[1]) or re.fullmatch(r"https?://[^\s]+", link[1], re.I):
            raw = link[1]
    if _QUOTES.fullmatch(raw) and raw[1:-1].strip():
        return raw[1:-1]
    if (not raw.strip() or re.fullmatch(r"(?:please|code|for|of)[.?!]*", raw.strip(), re.I)
            or re.match(r"^(?:from|with|using|to|me)\b", raw.strip(), re.I)):
        raise RequestHint("Please put the exact text for the QR code in quotes.")
    if re.match(
            r"^(?:this|that|it|these|those|my|our|your|the|attached|selected|wi[ -]?fi password|"
            r"password|passcode|secret|[\"“”])(?:\b|$)", raw, re.I):
        raise RequestHint("I need the exact QR text. Use non-sensitive words in quotes, like “hello”.")
    return raw


def number_request(words):
    """Return an office numeric request, keeping its range checks in one place."""
    if "random" not in words:
        return words
    match = re.fullmatch(
        r"(give me|pick|choose|make|generate) (.{1,65}?) (random )?(numbers?|integers?) "
        r"(from|between) (.{1,65}?) (to|and) (.{1,65}?)( at random)?", words)
    if match and (match[3] or match[9]):
        verb, count, _, noun, mode, lo, join, hi, _ = match.groups()
        if count in ("a dozen", "one dozen", "dozen"):
            count = "12"
        else:
            count = "1" if count == "a" else spoken_numbers(count)
        return f"{verb} {count} random {noun} {mode} {spoken_numbers(lo)} {join} {spoken_numbers(hi)}"
    return words


_MONTHS = "january february march april may june july august september october november december".split()
_MONTH = {name: i for i, full in enumerate(_MONTHS, 1) for name in (full, full[:3])}
_MONTH["sept"] = 9
_ORDINAL = "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth".split()
_DAY = {name: i for i, name in enumerate(_ORDINAL, 1)}
_DAY.update({"twenty " + name: i for i, name in enumerate(_ORDINAL[:9], 21)})
_DAY.update({"thirtieth": 30, "thirty first": 31})
_DATE = r"([a-z]{3,9})\.? (\d{1,2}(?:st|nd|rd|th)?|[a-z]{3,12}(?:[ -][a-z]{3,12})?)(?:,? (?:in )?(\d{4}))?"


def date_range(words):
    """Accept explicit dates. A shared year can follow both dates. Never infer today's year."""
    match = re.fullmatch(r"(?:how long|(?:how many |count |calculate )?days) (?:from|between) "
                         + _DATE + r" (?:to|and|until) " + _DATE, words)
    if not match:
        return None
    def iso(month, day, year):
        day = day.replace("-", " ")
        if day[0].isdigit():
            day = int(re.match(r"\d+", day)[0])
        else:
            day = _DAY[day] if day in _DAY else int(spoken_numbers(day))
        return datetime.date(int(year), _MONTH[month], day).isoformat()
    try:
        if not match[6]:
            raise ValueError
        start = iso(match[1], match[2], match[3] or match[6])
        end = iso(match[4], match[5], match[6])
    except (KeyError, ValueError):
        raise RequestHint("Give two full dates, including the year, for example March 1 2026 to April 5 2026.") from None
    if start > end:
        raise RequestHint("The end is earlier than the start. Give both years, like December 31 2025 to January 1 2026.")
    return {"start": start, "end": end, "zone": "UTC"}
