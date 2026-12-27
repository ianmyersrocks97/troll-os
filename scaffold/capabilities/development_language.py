"""Translate local numeric programming requests into the existing closed Rule and build tools.

No source from an attachment is imported. Jobs open only the selected temporary
copies, and all generated code still passes the independent tool checks.
"""
from __future__ import annotations

from pathlib import Path
import re

from scaffold.creative.design import ActionError
from .formula import Rule

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_INTEGER = r"-?\d{1,7}"
_NAME = r"[a-z][a-z0-9_]{0,31}"
_NUMBERS = r"[-+\d, \tand]+"
_CONNECT = r" (?:for|on|with)(?: inputs?| values?)? "
_WHAT = r"(?:a |this |the |my |our |selected )?(?:selected )?(?:numeric |python )?(?:function|rule|module|file)"
_PROGRAM = r"(?:make|create|generate|build|implement|write)(?: me)? (?:an? |the )?"
_EXPRESSION = r"(.{1,512}?)"


def _numbers(phrase, limit=128):
    row = [v.strip() for v in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+|\s+", phrase.strip(), flags=re.I)]
    if (not 1 <= len(row) <= limit or not all(re.fullmatch(_INTEGER, x) for x in row)
            or any(abs(int(v)) > 1_000_000 for v in row)):
        raise ActionError(f"Give 1 to {limit} whole numbers between minus one million and one million.")
    return [int(v) for v in row]


def _tests(phrase):
    parts = re.split(r"\s*(?:[,;]\s*(?:and\s+)?|\s+and\s+)\s*", phrase.strip(), flags=re.I)
    tests = []
    for value in parts:
        match = re.fullmatch(rf"({_INTEGER})\s*(?:->|→|=>|=|gives|yields|maps to|returns)\s*(-?\d{{1,16}})", value, re.I)
        if not match or abs(int(match[1])) > 1_000_000 or abs(int(match[2])) > 10**15:
            raise ActionError("Give checks in pairs, for example 0 gives 1 and 2 gives 5.")
        tests.append({"x":int(match[1]),"expected":int(match[2])})
    if len(tests) > 128 or len({t["x"] for t in tests}) != len(tests):
        raise ActionError("Give up to 128 checks with distinct inputs.")
    return tests


def _expression(words, name="calculate"):
    result = words.lower().strip()
    for pattern, token in [(r"(?:the )?(?:input|number|value)", "x"),
                           (r"(?:is )?less than", "<"), (r"(?:is )?greater than", ">"),
                           ("multiplied by|times", "*"), ("plus", "+"), ("minus", "-"),
                           ("floor divided by|integer divided by", "//"), ("modulo", "%")]:
        result = re.sub(r"\b(?:" + pattern + r")\b",token,result)
    result = re.sub(r"\b(?:double|twice) x\b", "(2*x)", result)
    result = re.sub(r"\b(?:triple|three \*) x\b", "(3*x)", result)
    if not re.fullmatch(r"[a-z0-9 +*/%\-<>=!()]+", result) or re.search(r"(?:/|%) *0\b",result):
        raise ActionError("Use an integer formula with x and no calls or commands.")
    try:
        Rule.build(name,result)
    except (ValueError, SyntaxError, RecursionError, ArithmeticError):
        raise ActionError("Use one named integer formula with x, such as x times 3 plus 2.") from None
    return result


def _inline(s):
    if m := re.fullmatch(rf"(?:run|evaluate|calculate) (?:the |a )?(?:numeric )?(?:function|formula|rule) "
                         rf"(?:(?:called |named )?({_NAME})(?:\(x\))? (?:=|is|as|that returns|using) )?{_EXPRESSION}{_CONNECT}({_NUMBERS})",s,re.I):
        name = (m[1] or "calculate").lower()
        return 161, dict(name=name, expression=_expression(m[2],name), inputs=_numbers(m[3]))
    if m := re.fullmatch(rf"{_PROGRAM}native (?:tool|calculator|utility)(?: that)? (?:(?:multiply|multiplies) (?:a number|the input|x) by|using x times) "
                         rf"({_INTEGER})(?:(?: and| then)? (adds?|subtracts?|plus|minus) ({_INTEGER}))?",s,re.I):
        factor = int(m[1])
        offset = int(m[3] or 0) * (-1 if (m[2] or "").lower().startswith(("sub","minus")) else 1)
        if abs(factor) > 100_000 or abs(offset) > 100_000:
            raise ActionError("Use a multiplier and offset within 100,000.")
        return 163, dict(multiplier=factor, offset=offset)
    if m := re.fullmatch(rf"{_PROGRAM}(?:(unit tests? for) )?(?:(numeric |python )?function|formula|rule|calculator release|calculator app) "
                         rf"(?:called |named )?({_NAME})(?:\(x\))? (?:=|is|as|that returns|using) {_EXPRESSION}"
                         rf"[,;]? (?:with |and |for )?(?:check|tests?|cases?|examples?|where)[: ]+(.+)",s,re.I):
        name = m[3].lower()
        args = dict(name=name,expression=_expression(m[4],name),tests=_tests(m[5]))
        if re.search(r"\bcalculator (?:app|release)\b", s,re.I):
            if m[1]:
                raise ActionError("Choose a release or a set of tests.")
            args.update(inputs=[row["x"] for row in args["tests"]],brief=f"Calculate {name} for a supplied integer.")
            return 180, args
        return (174 if m[1] else 172), args
    if m := re.fullmatch(rf"(?:combine|chain|compose) (?:two )?(?:functions|formulas|rules)[: ]+{_EXPRESSION} "
                         rf"(?:then|followed by) {_EXPRESSION}{_CONNECT}({_NUMBERS})",s,re.I):
        return 178, {"name":"first_rule","expression":_expression(m[1]),"then":_expression(m[2]),"inputs":_numbers(m[3])}
    if m := re.fullmatch(rf"(?:optimize|benchmark|compare|speed up) (?:a |the )?(?:loop|lookups?) "
                         rf"(?:in|using|on|for) ({_NUMBERS}) (?:looking for|with queries|to find|searching for) ({_NUMBERS})",s,re.I):
        return 176, {"values":_numbers(m[1],4096),"queries":_numbers(m[2],1024)}


def parse(words, names):
    s = re.sub(r"^(?:(?:can|would|could) you )?(?:please )?", "", words.strip(), flags=re.I).rstrip(".!?")
    if not names:
        return _inline(s)
    if len(names) == 2 and all(Path(n).suffix.lower() in (".md",".txt",".py") for n in names):
        if re.fullmatch(r"(?:make|create|show|build|export) (?:a |the )?(?:local )?git (?:history|diff) "
                        r"(?:from|for|of|between) (?:these |the |my )?(?:two |both )?(?:selected )?(?:files|versions|revisions|drafts)(?: in order)?",s,re.I):
            return 164, {"before":names[0],"after":names[1]}
    manifests = [f for f in names if Path(f).suffix.lower()==".json"]
    if len(manifests)==1 and len(names) >=2 and all(Path(f).suffix.lower() in (".json",".py") for f in names):
        if re.fullmatch(r"(?:lock|pin|bundle) (?:my |the |these )?(?:software )?(?:dependencies|modules|packages) (?:from|using|against) (?:the |this |my )?(?:selected |attached )?(?:manifest|lock file)",s,re.I):
            return 166, {"manifest":manifests[0]}
        if re.fullmatch(r"(?:audit|review|check) (?:my |the )?(?:dependency versions|dependencies|packages) (?:against|using) (?:the |these |my )?(?:selected |attached )?(?:advisories|advisory list|advisory file)",s,re.I):
            return 177, {"manifest":manifests[0]}
    if len(names) != 1 or Path(names[0]).suffix.lower()!=".py":
        return None
    args = {"source":names[0]}
    if m := re.fullmatch(rf'(?:fix|repair) (?:the )?division (?:by zero|error) (?:in|for) {_WHAT} (?:returning|using) ({_INTEGER}) (?:at|on|for) zero[,;]? (?:test|check|for) (?:inputs )?({_NUMBERS})[,;]? (?:from )?(?:trace|error)[: ]+"([^"]{{1,2048}})"',s,re.I):
        xs = _numbers(m[2].rstrip(", "))
        if "ZeroDivisionError" not in m[3] or 0 not in xs or not any(xs):
            raise ActionError("Include the reported ZeroDivisionError, zero and a nonzero test input.")
        return 173,dict(args,input=0,trace=m[3],fallback=_numbers(m[1])[0],inputs=xs)
    if m := re.fullmatch(rf"(?:change|edit|update|replace) (?:the )?(?:function |rule )?({_NAME}) "
                       rf"(?:in (?:this |my |the )?(?:file|module) )?(?:to return|to use|with) {_EXPRESSION}",s,re.I):
        return 162, dict(args,symbol=m[1].lower(),replacement=_expression(m[2]))
    if m := re.fullmatch(rf"(?:test|run (?:unit )?tests on|check) {_WHAT} (?:with |using |against )?(?:tests |examples |cases )?(.+)",s,re.I):
        return 167, dict(args,tests=_tests(m[1]))
    if m := re.fullmatch(rf"(?:debug|inspect) {_WHAT} (?:at|on) (?:return )?line (\d{{1,4}}) (?:with|for|at) (?:x ?= ?|input )?({_INTEGER})",s,re.I):
        return 168, dict(args,line=int(m[1]),x=_numbers(m[2])[0])
    if m := re.fullmatch(rf"(?:refactor|rename) (?:the )?(?:parameter|argument|input) (?:of|in) {_WHAT} (?:to|as) ({_NAME}){_CONNECT}({_NUMBERS})",s,re.I):
        return 175, dict(args,new_argument=m[1].lower(),inputs=_numbers(m[2]))
    if m := re.fullmatch(rf"(format|lint|profile|time|measure (?:code |branch )?coverage (?:of|for)|"
                       rf"package|migrate|split) {_WHAT}{_CONNECT}({_NUMBERS})",s,re.I):
        number = {"format":165,"lint":165,"profile":169,"time":169,"measure":170,"package":171,"migrate":179,"split":179}
        return number[m[1].lower().split()[0]], dict(args,inputs=_numbers(m[2]))
    return None
