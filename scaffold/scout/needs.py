"""What Troll OS is missing a model for, read from the live catalog. There is no second list.

A need is a catalog row that says it needs an AI model (NEEDS A KEPT MODEL once its ability is built), or a pinned model already
in use that the flight recorder shows failing or running slowly. The search words
come from the catalog's own sentence, so nothing a user typed can reach them.
"""
from __future__ import annotations

import functools
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from scaffold.local_models.service import ENGINE

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P2"
PINS = Path(__file__).resolve().parents[2] / "pins.yaml"
_REASON = re.compile(r"(?:NOT READY: needs an AI model that is not installed|NEEDS A KEPT MODEL): (?:an? )?(?P<what>.+?)\. Size:")
_NAMED = re.compile(r"(?: such as |\s*\()(?P<name>[^()]+)")
_ADDS = re.compile(r"It would add (?P<adds>.+?)\.?$")
# General vocabulary: how a catalog phrase is filed on the public model site, and one word to search with.
# It names no catalog row; a phrase found nowhere here is searched by its own words alone.
_TASKS = (   # what it does, the site's task, one search word, how a trial tests it (checks.py)
    (r"language identification", "audio-classification", "lang", "language"),
    (r"sound event", "audio-classification", "audioset", "sound"),
    (r"punctuation", "token-classification", "punctuat", "punctuation"),
    (r"named-entity", "token-classification", "ner", "names"),
    (r"image-text matching", "zero-shot-image-classification", "", "style"),
    (r"depth estimation", "depth-estimation", "", "depth"),
    (r"zero-shot text", "zero-shot-classification", "", "sorting"),
    (r"open-vocabulary object", "zero-shot-object-detection", "", "prop"),
    (r"table detector", "object-detection", "table", "tables"),
    (r"table structure", "object-detection", "table", "structure"),
    (r"handwriting", "image-to-text", "handwritten", "handwriting"),
    (r"chart-to-table", "", "deplot", "chart"),
    (r"question-answering", "question-answering", "", "passage"),
    (r"^text answers", "text-generation", "", ""),
    (r"rerank", "text-ranking", "", ""),
    (r"vision", "image-text-to-text", "", ""),
    (r"music", "text-to-audio", "music", ""),
)
FAILING_RUNS, FAILING_SHARE, SLOW_MS = 10, .3, 60_000


@dataclass(frozen=True)
class Need:
    id: str
    title: str
    what: str
    adds: str
    proof: str
    task: str
    searches: tuple[tuple[str, str, bool], ...]   # words, task, only repositories with ONNX files
    check: str = ""                               # how a trial tests it; empty when no trial is built
    current: str = ""                             # the model doing this job today, if any


def _plain(text):
    return " ".join(re.findall(r"[A-Za-z0-9][A-Za-z0-9.\-]*", text.replace("/", " ")))


def _need(key, title, what, adds, proof, current=""):
    named = _NAMED.search(what)
    kind = what[:named.start()] if named else what
    task, word, check = next((rest for pattern, *rest in _TASKS if re.search(pattern, kind, re.I)), ("", "", ""))
    words = _plain(named["name"] if named else re.sub(r"\b(?:model|for transcripts|an?)\b", "", kind))
    searches = [(words, "", False)] if named or not task else []
    if task or word:
        searches.append((word, task, True))
        if not named:
            searches.append((word, task, False))
    return Need(key, title, what, adds, proof, task, tuple(dict.fromkeys(searches)), check, current)


def missing(rows=None):
    from scaffold.capabilities.catalog_files import load_rows

    found = []
    for row in load_rows() if rows is None else rows:
        if reason := _REASON.match(row["review_flag"]):
            adds = _ADDS.search(row["review_flag"])
            found.append(_need(row["id"], row["capability"], reason["what"], adds["adds"] if adds else row["output"],
                               row["minimum_proof"]))
    return found


# Local speech aliases only. A search always uses the catalog's own words.
_SPOKEN = {
    "language": ("spoken language", "language detection"),
    "punctuation": ("punctuation", "fixing punctuation"),
    "sound": ("sound events", "sound detection"),
    "style": ("picture styles", "visual style"),
    "depth": ("depth", "near and far"),
    "names": ("names", "finding names"),
    "sorting": ("inbox sorting", "sorting my inbox"),
    "prop": ("finding objects", "finding props"),
    "tables": ("finding tables", "table detection"),
    "structure": ("table structure", "rebuilding tables"),
    "handwriting": ("handwriting", "reading handwriting"),
    "chart": ("reading charts", "charts"),
    "passage": ("exact quotes", "finding answers in text"),
}


@functools.lru_cache(maxsize=1)
def _specialists():
    return {n.id: n for n in missing()}


def search_prompt(key):
    n = _specialists().get(key)
    if not n:
        return "Look for new models"
    return "Find a model for " + _SPOKEN.get(n.check, (n.title,))[0]


def specialist(topic):
    """Resolve an exact catalog name, identifier or spoken alias. Never guess."""
    words = topic.casefold()
    matches = [n for n in _specialists().values()
               if words in (n.title.casefold(), n.id.casefold(), n.id.lower().replace("-", " "),
                            *_SPOKEN.get(n.check, ()))]
    return matches[0] if len(matches) == 1 else None


def in_use(pins=PINS):
    """Pinned models by the job they do: {job: the repository or model name}."""
    if not Path(pins).is_file():
        return {}   # a Troll OS image ships neither models nor the workshop's list of them
    doc = json.loads(Path(pins).read_text(encoding="utf-8"))
    jobs = {"text answers: " + name: pin.get("repository") or name for name, pin in doc.get("models", {}).items()}
    for pin in (doc.get("media_models") or {}).get("files", ()):
        jobs.setdefault(pin["group"], pin["repo"])
    return jobs


def struggling(rows, pins=PINS):
    """Models in use whose own recorded runs keep failing or are slow. Counts only; the recorder holds no content."""
    found = []
    for job, current in in_use(pins).items():
        names = {current.casefold(), current.rpartition("/")[2].casefold(), job.rpartition(": ")[2].casefold()}
        mine = [r for r in rows if r["tool"].casefold() in names and r["result"] != "stopped"]
        bad = sum(r["result"] in ("error", "check_failed") for r in mine)
        slow = sum(r["run_ms"] for r in mine) / len(mine) if mine else 0
        if len(mine) >= FAILING_RUNS and (bad >= FAILING_SHARE * len(mine) or slow > SLOW_MS):
            why = f"{bad} of the last {len(mine)} runs failed" if bad >= FAILING_SHARE * len(mine) else \
                f"the last {len(mine)} runs took {slow / 1000:.0f} seconds on average"
            found.append(_need("USE-" + re.sub(r"[^a-z0-9]+", "-", job.casefold()).strip("-"), "Better model for " + job,
                               job, "a stronger replacement: " + why, "Beat the current model on the same test questions.",
                               current))
    return found


def recorded_rows():
    """The flight recorder's own reader. No recorder on this device means no evidence, so no such needs."""
    from scaffold.capabilities.core import Blocked
    from scaffold.capabilities.run_history import recorder_rows
    try:
        return recorder_rows()
    except (Blocked, OSError, ValueError):
        return []


# On a real PC with the model program: a model to talk to. It is always worth a look, like any other gap.
CHAT = Need("MODEL-CHAT", "Talking with Trollie", "text answers", "plain answers to your questions, on this PC alone",
            "Answer short questions with known answers.", "text-generation", (("instruct gguf", "text-generation", False),), "chat")


def every(rows=None, recorded=None):
    return missing(rows) + struggling(recorded_rows() if recorded is None else recorded) + [CHAT] * os.path.exists(ENGINE)


def allowed_searches(needs=None):
    """The only words that may leave this device."""
    return {search for need in (every() if needs is None else needs) for search in need.searches}
