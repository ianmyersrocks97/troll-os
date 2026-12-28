"""Plain phrases for planning, run history, model tuning and router checks (676-715).

A phrase must be the whole request. It names at most one selected file, and
nothing else is read from the words except the one number some phrases ask for.
"""
from __future__ import annotations

import re

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_JSON = r"(?: (?:from|in) (?:this|the) (?:json|file))"
_MODEL = r"(?: (?:for|in|of) (?:this|the) (?:onnx )?model)"
_FILE_PHRASES = {
    676: r"(?:pick|choose) the best passages under (?P<token_cap>\d{1,5}) tokens" + _JSON,
    677: r"(?:assign|share out) (?:these |the )?jobs (?:to|across) (?:my )?devices" + _JSON,
    678: r"(?:schedule|plan) (?:these |the )?pipeline (?:jobs|stages)" + _JSON,
    679: r"(?:pack|fit) (?:these |the )?files onto (?:the fewest )?drives" + _JSON,
    680: r"plan my errands" + _JSON,
    681: r"show (?:the )?resource use at each failure" + _JSON,
    685: r"show (?:the )?context waste" + _JSON,
    711: r"split (?:these |the )?work orders by project" + _JSON,
    712: r"replay (?:these |the )?outcomes forward in time" + _JSON,
    713: r"check how reliable the router(?:'s)? confidence is" + _JSON,
    714: r"(?:choose|pick) the (?:escalation|router) cutoff" + _JSON,
    715: r"check which router features matter" + _JSON,
}
# Without a file these read this device's flight recorder.
_HISTORY_PHRASES = {
    682: r"show (?:me )?(?:the |my )?queue wait(?:ing)? times",
    683: r"show (?:me )?what settings (?:have )?changed",
    684: r"(?:show (?:me )?)?how many times (?:was each tool|each tool was) (?:called|used)",
}
_MODEL_PHRASES = {
    706: r"(?:find|show) the slowest operators" + _MODEL,
    707: r"reuse (?:the )?(?:output )?buffers" + _MODEL,
    708: r"cache an optimized copy of this (?:onnx )?model",
    709: r"find the best cpu threads for this (?:onnx )?model under (?P<target_ms>\d{1,6}) (?:ms|milliseconds)",
}


# Ready-made prompts for the tool menu; tool_requests merges these.
REQUESTS = {f"HIVE-{number}": (phrase, (name,) if name else ()) for number, phrase, name in (
    (676, "Pick the best passages under 2048 tokens from this JSON", "passages.json"),
    (677, "Assign these jobs to my devices from this JSON", "fleet.json"),
    (678, "Schedule these pipeline jobs from this JSON", "pipeline.json"),
    (679, "Pack these files onto drives from this JSON", "files.json"),
    (680, "Plan my errands from this JSON", "errands.json"),
    (681, "Show resource use at each failure from this JSON", "failures.json"),
    (682, "Show me the queue wait times", None),
    (683, "Show me what settings changed", None),
    (684, "How many times was each tool called", None),
    (685, "Show the context waste from this JSON", "usage.json"),
    (706, "Find the slowest operators in this ONNX model", "model.onnx"),
    (707, "Reuse output buffers for this model", "model.onnx"),
    (708, "Cache an optimized copy of this model", "model.onnx"),
    (709, "Find the best CPU threads for this model under 200 ms", "model.onnx"),
    (711, "Split these work orders by project from this JSON", "orders.json"),
    (712, "Replay these outcomes forward in time from this JSON", "outcomes.json"),
    (713, "Check how reliable the router confidence is from this JSON", "predictions.json"),
    (714, "Choose the escalation cutoff from this JSON", "decisions.json"),
    (715, "Check which router features matter from this JSON", "features.json"),
)}


def parse(text: str, names: list[str]) -> tuple[int, dict] | None:
    words = re.sub(r"^(?:please[, ]+)?(?:(?:can|could|will|would) you (?:please )?)?", "", text.strip(), flags=re.I)
    words = " ".join(re.sub(r"(?:,? please)?[?.!]*$", "", words, flags=re.I).split())
    suffix = names[0].lower().rpartition(".")[2] if len(names) == 1 else ""

    def match(table):
        for number, pattern in table.items():
            if found := re.fullmatch(pattern, words, re.I):
                return number, {k: int(v) for k, v in found.groupdict().items()}
        return None

    if suffix == "json":
        if found := match(_FILE_PHRASES):
            return found[0], {"source": names[0], **found[1]}
        for number, pattern in _HISTORY_PHRASES.items():
            if re.fullmatch(pattern + _JSON, words, re.I):
                return number, {"source": names[0]}
    if suffix == "onnx" and (found := match(_MODEL_PHRASES)):
        return found[0], {"model": names[0], **found[1]}
    if not names and (found := match(_HISTORY_PHRASES)):
        return found[0], {"history": "recorder"}
    return None
