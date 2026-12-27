"""Translate one web design or local service check into a bounded HIVE operation.

Keep display copy and field values quoted. Only explicit .test names and
documentation addresses are accepted. Nothing here accepts a live target.
"""
from __future__ import annotations

import re

from scaffold.creative.design import ActionError

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_BUILD = r"(?:make|build|create|generate|design|prepare|write)(?: me)? (?:an? |the )?"
_TITLE = r'(?:called|named|titled|for) "([^"\n]{1,140})"'
_LEAD = r' (?:with |and )?(?:intro|introduction|description) "([^"\n]{1,1400})"'
_KEY = r"[a-z0-9][a-z0-9_.-]{0,63}"
_TEST = r"(?:[a-z0-9][a-z0-9-]{0,48}\.){1,4}test"
_PICKED = r"(?:(?:the|this|my|that|our) )?(?:(?:selected|attached|local) )?"
_SEP = re.compile(r' *(?:, *(?:and )?| and )', re.I)


def _rows(phrase, pattern, limit):
    """Match the complete list and always consume a separator between entries."""
    rule = re.compile(pattern, re.I)
    rows = []
    start = 0
    while len(rows) < limit:
        m = rule.match(phrase, start)
        if not m:
            break
        rows.append(m.groups())
        if m.end() == len(phrase):
            return rows
        separator = _SEP.match(phrase, m.end())
        if not separator:
            break
        start = separator.end()
    raise ActionError(f"Give up to {limit} entries in the same format, separated by commas.")


def _items(phrase, maximum=40):
    return [item for (item,) in _rows(phrase, r'"([^"\n]{1,180})"', maximum)]


def _site(s):
    if m := re.fullmatch(
        rf"{_BUILD}(static (?:site|website|web page)|responsive (?:layout|page|website)|"
        rf"web page|website|(?:static )?(?:release|ci) check) {_TITLE}{_LEAD}"
        r" (?:and |with )?(?:cards?|sections?)[: ]+(.+)", s, re.I,
    ):
        kind, title, intro, cards = m.groups()
        if "check" in kind.lower():
            checks = re.fullmatch(r'(.+?) (?:requiring|checking for) (".+")', cards, re.I)
            if not checks:
                raise ActionError("Say which text to check for and put it in quotes.")
            cards = checks[1]
            required = _items(checks[2], 12)
            number = 198
        else:
            number = 182 if kind.lower().startswith("responsive") else 181
        sections = _rows(cards, r'"([^"\n]{1,120})" *(?:with|:|saying|containing) *"([^"\n]{1,900})"', 36)
        args = dict(title=title, intro=intro, cards=[dict(title=t, text=v) for t, v in sections])
        if number == 198:
            args["required"] = required
        return number, args
    if m := re.fullmatch(
        rf"{_BUILD}(checklist app|checklist web app|browser checklist|offline checklist app|"
        rf"offline web app|pwa) {_TITLE}(?:{_LEAD})? (?:and |with )?(?:items|tasks)[: ]+(.+)", s, re.I,
    ):
        offline = m[1].lower().startswith(("offline", "pwa"))
        return (188 if offline else 185), dict(title=m[2], intro=m[3] or "Check off each task as you go.",
                                               items=_items(m[4]))
    if m := re.fullmatch(
        rf'{_BUILD}(?:disclosure|expandable answer|faq)(?: component)? (?:for |with |question )?'
        r'"([^"\n]{1,512})" (?:and |with )?(?:answer|saying|showing) "([^"\n]{1,512})"', s, re.I,
    ):
        return 195, dict(title=m[1][:140], intro="Expand for details.", summary=m[1], answer=m[2])


def _selected(s, names):
    if len(names) == 2 and all(name.lower().endswith(".html") for name in names):
        if re.fullmatch(r"(?:stage|version|package) (?:these |the |my )?(?:two )?(?:html files|pages|sites)"
                        r"[, ]+current (?:one )?first(?: and (?:the )?(?:old|previous) (?:one )?second)?", s, re.I):
            return 191, {"current": names[0], "previous": names[1]}
    if len(names) != 1 or not names[0].lower().endswith(".html"):
        return None
    page = rf"{_PICKED}(?:html(?: file| page)?|web page|page|website|site|article)"
    if re.fullmatch(rf"(?:preview|check|serve) {page}(?: locally| offline)?", s, re.I):
        return 183, {"source": names[0]}
    if re.fullmatch(rf"(?:make {page} accessible|(?:improve|fix) (?:the )?(?:reading order|accessibility) (?:of|for|in) {page})", s, re.I):
        return 197, {"source": names[0]}
    if m := re.fullmatch(rf"(?:time|benchmark|measure(?: local)? (?:request times|latency) (?:for|on)) {page} "
                         r"(?:with |using |over )?([1-8]) (?:local )?(?:requests|times|trials|loads)", s, re.I):
        return 193, {"source": names[0], "requests": int(m[1])}


def _services(s):
    if m := re.fullmatch(r"(?:check|test) (?:a |the )?(?:local )?(?:http|json) (?:request|response|endpoint)"
                         r" (?:with )?fields?[: ]+(.+)", s, re.I):
        entries = _rows(m[1], rf'({_KEY}) *(?:=|is|:) *"([^"\n]{{1,96}})"', 12)
        if len(dict(entries)) != len(entries):
            raise ActionError("Give each field one value.")
        return 184, {"fields": dict(entries)}
    if m := re.fullmatch(rf"{_BUILD}(?:local |sqlite )?(?:task |tasks )?(?:api|database api)"
                         r" (?:with |for )?(?:tasks? |titles? )?(.+)", s, re.I):
        return 186, {"titles": _items(m[1], 20)}
    if m := re.fullmatch(rf"(?:check|test) (?:local )?(?:session|sign in|access) (?:roles|permissions|policy)"
                         rf" (?:allow|allowing|for) ({_KEY}) (?:and )?(?:deny|denying|against) ({_KEY})", s, re.I):
        return 187, dict(required=m[1], visitor=m[2])
    if m := re.fullmatch(rf"{_BUILD}(?:local )?(?:caddy|reverse|tls) proxy (?:for )?({_TEST}) (?:on |to )?"
                         r"(?:local )?port ([0-9]{4,5})", s, re.I):
        if not 1024 <= int(m[2]) <= 65535:
            raise ActionError("Choose a local port from 1024 to 65535.")
        return 190, dict(domain=m[1].lower(), port=int(m[2]))
    if m := re.fullmatch(rf"{_BUILD}(?:test )?(?:dns (?:records?|zone)|zone file) for ({_TEST}) "
                         r"(?:with )?ttl ([0-9]{2,5})(?: seconds)?[, ]+(.*)", s, re.I):
        entries = _rows(m[3], rf"({_KEY}) (?:to|points to|=) (192\.0\.2\.[1-9][0-9]{{0,2}})", 32)
        if not 60 <= int(m[2]) <= 86400 or any(int(ip.split(".")[-1]) > 254 for _, ip in entries):
            raise ActionError("Use 60 to 86400 seconds and addresses from 192.0.2.1 through 192.0.2.254.")
        return 192, dict(zone=m[1].lower(), ttl=int(m[2]), records=[dict(name=k, target=v) for k, v in entries])
    if m := re.fullmatch(r"(?:measure|check|calculate|summari[sz]e) (?:service )?(?:uptime|health)"
                         r" (?:with|for|from) (?:http )?(?:statuses |status codes )?([0-9, ]{3,2560})"
                         r"(?:and )?alert(?:ing)? after ([0-9]{1,2}) (?:errors|failures)", s, re.I):
        parts = re.split(r"[, ]+", m[1].strip(" ,"))
        if not (1 <= len(parts) <= 512 and all(re.fullmatch("[1-5][0-9]{2}", p) for p in parts)
                and 1 <= int(m[2]) <= 32):
            raise ActionError("Supply HTTP status codes and an alert threshold from 1 to 32.")
        return 194, dict(statuses=list(map(int, parts)), alert_after=int(m[2]))
    if m := re.fullmatch(r"(?:map|rename) (?:the )?(?:json|api) (?:fields?|values?)[: ]+(.+)", s, re.I):
        rows = _rows(m[1], rf'({_KEY}) *(?:=|:) *"([^"\n]{{1,512}})" (?:to|as) ({_KEY})', 32)
        if len({k for k, _, _ in rows}) != len(rows) or len({k for _, _, k in rows}) != len(rows):
            raise ActionError("Use each source and target only once.")
        return 196, dict(response={s: v for s, v, _ in rows}, fields=[dict(source=s, target=t) for s, _, t in rows])
    if m := re.fullmatch(r'(?:test|simulate) (?:a |the )?(?:sandbox |practice )?checkout for "([^"\n]{1,100})" '
                         r"(?:with )?(\d{1,4}) in stock[, ]+(\d{1,4}) (?:ordered|units|items) (?:at|for) "
                         r"(\d{1,7}) cents(?: each)?", s, re.I):
        if not (1 <= int(m[3]) <= int(m[2]) <= 1000 and 1 <= int(m[4]) <= 1_000_000):
            raise ActionError("Choose a positive test price and an order within the available stock.")
        return 199, dict(title=m[1], stock=int(m[2]), quantity=int(m[3]), cents=int(m[4]))
    if m := re.fullmatch(r"(?:simulate|test|rehearse) (?:a |the )?(?:local )?(?:rollout|rollback|deployment)"
                         r" (?:for|with|of) (.+)", s, re.I):
        rows = _rows(m[1], rf"({_KEY}) (?:from )?({_KEY}) to ({_KEY}) (healthy|unhealthy|failed)", 16)
        return 200, {"services": [dict(name=k, current=v, next=w, healthy=h.lower() == "healthy")
                                  for k, v, w, h in rows]}


def parse(words, names):
    s = re.sub(r"^(?:(?:can|would|could) you )?(?:please )?", "", words.strip(), flags=re.I).rstrip(".!?")
    s = s.replace("“", '"').replace("”", '"')
    if names:
        return _selected(s, names)
    return _site(s) or _services(s)
