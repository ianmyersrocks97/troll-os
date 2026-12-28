"""Use only the Model Scout's kept, independently approved offline text models."""
from __future__ import annotations

import math
import re
from tempfile import TemporaryDirectory

from scaffold.scout import checks, connected
from .execution import cancelled, stopped
from .productivity_base import entries, load, report, require, text, tools

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
_SPECS = {
    664: ("punctuate my transcript", "Keep the original and add punctuation to a short transcript."),
    668: ("find names in this note", "Review possible names, places and organizations. This can miss personal details."),
    669: ("sort this message", "Compare two to eight categories. A close result stays undecided."),
    720: ("answer from this passage", "Suggest an exact passage or leave the answer blank. Check the quote in context."),
}
_KIND = {664: "punctuation", 668: "names", 669: "sorting", 720: "passage"}


def _case(n, data):
    original = text(data["text"], 1600, multiline=True)
    require(len(original.split()) <= 200, "Use up to 200 words.")
    case = {"text": original}
    if n == 669:
        labels = [text(s, 48) for s in entries(data["labels"], 8)]
        require(len({s.strip().casefold() for s in labels}) == len(labels) >= 2)
        case["labels"] = labels
    if n == 720:
        case["question"] = text(data["question"], 200)
    require(data == case)
    return case


def _result(n, case, said):
    """Bind every output to the actual input. Do not accept generated prose."""
    original = case["text"]
    if n == 664:
        words, copy = original.split(), text(said, 1800).split()
        require(len(words) == len(copy) and all(b == a or b[:-1] == a and b[-1] in ".,?!:;-" for a, b in zip(words, copy)))
        return {"punctuated": said}
    if n == 668:
        tokens = " ".join(re.findall(r"\w+|[^\w\s]", original))
        for kind, name in entries(said, 512, empty=True):
            require(re.fullmatch("[A-Z]{1,3}", kind) and f" {text(name, 1600)} " in f" {tokens} ")
        return {"candidates": said, "review": "Check the original before sharing. Other identifiers may remain."}
    if n == 669:
        labels = case["labels"]
        require(len(entries(said, 8)) == len(labels) and all(type(x) in (int, float) and 0 <= x <= 1 for x in said))
        require(math.isclose(sum(said), 1.0, abs_tol=1e-6))
        ranked = sorted(zip(labels, said), key=lambda pair: pair[1], reverse=True)
        return {"choice": checks._choice(said, labels), "scores": dict(ranked)}
    if said is None:
        return {"answer": None, "span": None}
    a, b = entries(said, 2)
    require(type(a) is type(b) is int and 0 <= a < b <= len(original) and original[a:b].strip())
    return {"answer": original[a:b], "span": [a, b]}


def _run(n, data, root):
    case = _case(n, data)
    key = f"HIVE-{n}"
    with TemporaryDirectory(dir=root, prefix="text-") as scratch:
        said, model = connected.ask(key, case, scratch, cancelled)
    stopped(cancelled)
    require(model["need"] == key and model["check"] == _KIND[n])
    body = {"input": case, "model": {k: model[k] for k in ("repo", "revision")}, **_result(n, case, said)}
    return {"files": [report(root, key.lower(), body)]}


def _check(n, data, result, root):
    case = _case(n, data)
    [file] = result["files"]
    body = load(root, file)
    if n == 669:
        said = [body["scores"][s] for s in case["labels"]]
    else:
        said = body[{664: "punctuated", 668: "candidates", 720: "span"}[n]]
    model = body["model"]
    return (file == f"hive-{n}.json" and text(model["repo"]) and text(model["revision"])
            and body == {"input": case, "model": model, **_result(n, case, said)})


def _example(n, root):
    example = checks.CASES[_KIND[n]][0]
    return {k: example[k] for k in ("text", "question", "labels") if k in example}


TOOLS = tools(_SPECS, _run, _example, _check)
