"""Local conversational model requests. Names select an admitted action, never a URL or a model path."""
from __future__ import annotations

from pathlib import Path
import re

from scaffold.creative.design import ActionError

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


def _bounded(text, max_len):
    value = text.strip()
    if not value or len(value) > max_len:
        raise ActionError(f"Supply nonempty text of at most {max_len} characters for each part.")
    return value


def _parts(text, limit=8):
    docs = [_bounded(v, 1000) for v in text.split("|")]
    if not 3 <= len(docs) <= limit + 1:
        raise ActionError(f"Separate a query and 2 to {limit} passages with |.")
    return {"query": _bounded(docs[0], 512), "documents": docs[1:]}


def _two(text):
    prompts = [_bounded(v, 1000) for v in text.split("|")]
    if len(prompts) != 2 or prompts[0] == prompts[1]:
        raise ActionError("Give two distinct requests separated by |.")
    return {"prompts": prompts}


def _labels(words):
    labels = [_bounded(s, 48) for s in re.split(r"\s*,\s*(?:or\s+)?|\s+or\s+", words, flags=re.I)]
    if not 2 <= len(labels) <= 8 or len(set(s.casefold() for s in labels)) != len(labels):
        raise ActionError("Give two to eight different categories separated by commas.")
    return labels


def parse(words, names):
    words = re.sub(r"^(?:(?:could|can|would) you )?(?:please )?", "", words.strip(), flags=re.I)
    head, sep, tail = words.partition(":")
    label = head.strip().lower().rstrip("!?.")
    if not names:
        if m := re.fullmatch(r"(?:punctuate|add punctuation to)(?: (?:my|this|the))?(?: (?:transcript|note|text))?[:, ]+\s*(.+)", words, re.I | re.S):
            return 664, {"text": _bounded(m[1], 1600)}
        if m := re.fullmatch(r"(?:find|highlight|flag) (?:the )?names in (?:this|my|the) (?:text|note|message)[:, ]+\s*(.+)", words, re.I | re.S):
            return 668, {"text": _bounded(m[1], 1600)}
        if sep and (m := re.fullmatch(r"(?:sort|classify) (?:this|my|the) (?:message|note) (?:into|as) (.+)", head, re.I)):
            return 669, {"text": _bounded(tail, 1600), "labels": _labels(m[1])}
        if m := re.fullmatch(r"(?:answer|find the answer) (?:from|in) (?:this|the) (?:passage|text|note)[:, ]+\s*(.+?\?)\s+(.+)", words, re.I | re.S):
            return 720, {"question": _bounded(m[1], 200), "text": _bounded(m[2], 1600)}
    if len(names) == 1:
        ext = Path(names[0]).suffix.lower()
        if ext in (".jpg", ".png", ".jpeg"):
            # The coordinator validates capture grants independently before approving a plan.
            request = re.sub(r"[,;]?\s+i have permission to use (?:the|this) (?:image|screen[ -]?(?:shot|capture|grab)|file)[.!]?$",
                             "", words, flags=re.I).rstrip("?.!")
            image = r"(?:this|the|my) (?:photo|image|picture|page|screenshot)"
            if re.fullmatch(rf"(?:find|locate|show|mark) (?:the |all )?tables? (?:on|in) {image}", request, re.I):
                return 716, {"image": names[0]}
            if re.fullmatch(r"(?:read|transcribe|decipher) (?:my|this|the) (?:handwritten (?:line|note|text)|handwriting)", request, re.I):
                return 718, {"image": names[0]}
            if re.fullmatch(r"(?:turn|convert|make) (?:this|the|my) (?:chart|plot|graph) into a table|(?:extract|recover|read) (?:the )?(?:data|numbers|values) from (?:this|the|my) (?:chart|plot|graph)", request, re.I):
                return 719, {"image": names[0]}
            if m := re.fullmatch(rf"(?:find|locate|mark|point out) (?:the |a |an )?([\w -]{{1,64}}) (?:in|on) {image}", request, re.I):
                if not re.search(r"\b(?:words?|text|handwriting|numbers?|codes?|links?|faces?|tables?|names?)\b", m[1], re.I):
                    return 670, {"image": names[0], "query": _bounded(m[1], 64)}
            if re.fullmatch(rf"(?:compare|check|estimate) depth(?: from left to right)? (?:in|on) {image}", request, re.I):
                return 667, {"image": names[0]}
            if m := re.fullmatch(rf"(?:compare|check|rank) styles (?:in|for) {image}[:, ]+(.+)", request, re.I):
                return 666, {"image": names[0], "labels": _labels(m[1])}
        if ext in (".jpg", ".png", ".jpeg", ".webp") and re.fullmatch(
                r"(?:answer (?:a |this )?question about|ask (?:about|the model about)) (?:my |an? |this |the )?(?:image|photo|picture)", label):
            return 407, {"image": names[0], "question": _bounded(tail, 800)}
        if ext == ".wav" and not sep:
            for number, pattern in (
                (663, r"(?:what language is (?:this|the|my) (?:clip|recording|audio)(?: in)?|identify the language in this recording)"),
                (665, r"(?:mark|bookmark|find|locate) (?:the )?(?:sounds|sound events|noises) in (?:this|my|the) (?:clip|recording|audio)"),
            ):
                if match := re.fullmatch(pattern + r"([?,.]? with my consent)?", label):
                    if not match[1]:
                        raise ActionError("Confirm local processing by adding 'with my consent' to the request.")
                    return number, {"audio": names[0], "consent": True}
            if label in ("transcribe my wav with my consent", "dictate a note with my consent"):
                return 408, {"audio": names[0], "consent": True}
            if label in ("transcribe my wav", "transcribe a recording", "dictate a note"):
                raise ActionError("Confirm consent before transcribing a selected recording.")
    if not sep or (not tail.strip() and names):
        if re.fullmatch(r"(?:compare|analy[sz]e|check) (?:my |the |these )?(?:(?:model )?quantization|expert (?:placement|offload))s?(?: (?:trials|measurements|variants|results))?(?: (?:in|from|using) (?:the |this |my )?(?:selected |attached )?(?:json|file|json file))?", label):
            if len(names) != 1 or Path(names[0]).suffix.lower() != ".json":
                raise ActionError("Choose one JSON file containing the paired measurements.")
            return (414 if "quantization" in label else 416), {"file": names[0]}
        if names:
            return None
        if m := re.fullmatch(r"(?:test|probe|time|check|benchmark) (?:the |my |a |an )?"
                             r"(7|8|12|13|14|seven|eight|twelve|thirteen|fourteen)[ -]?(?:b|billion)(?: parameter)?(?: local)? model", label):
            return (402 if m[1] in ("7", "8", "seven", "eight") else 403), {"prompt": "What is 17 times 23? Answer with the single number only."}
        if re.fullmatch(r"(?:measure|time|test) (?:the |my |a )?dense (?:model offload|offloaded model)", label):
            return 404, {"prompt": "What is 17 times 23? Answer with the single number only."}
        if re.fullmatch(r"(?:check|test|verify) (?:my |the )?local (?:cpu |small |language )?model (?:endpoint|connection|health)", label):
            return 412, {"prompt": "Reply with the number 7."}
        if re.fullmatch(r"(?:check|test|measure) (?:the )?(?:exclusive )?gpu (?:schedule|scheduler|exclusivity|lease)", label):
            return 417, {"jobs": ["first", "second"]}
        # Dictation need not include a literal colon.
        if m := re.fullmatch(r"(?:ask|tell) (?:the |my )?(small local model|local cpu model|nanbeige|big local model|qwen4)(?: to)? (.+)", words, re.I | re.S):
            return (405 if m[1].lower() in ("big local model", "qwen4") else 401), {"prompt": _bounded(m[2], 1400)}
        return None
    if names:
        return None
    if re.fullmatch(r"(?:ask|use|run) (?:the |my )?(?:small local model|local cpu model|nanbeige)", label):
        return 401, {"prompt": _bounded(tail, 1400)}
    if re.fullmatch(r"(?:ask|use|run) (?:the |my )?(?:big local model|qwen4(?: model)?)", label):
        return 405, {"prompt": _bounded(tail, 1400)}
    if re.fullmatch(r"(?:find|rank|embed|compare) (?:the )?(?:most )?(?:similar |related )?(?:passages|documents)(?: (?:with|using) nomic)?", label):
        if label.startswith("compare ") and "|" not in tail and "nomic" not in label:
            return None  # The document comparison tool handles “A versus B”.
        return 409, _parts(tail)
    if re.fullmatch(r"(?:rerank (?:these )?(?:passages|documents)|rank documents by relevance)", label):
        return 410, _parts(tail, 16)
    if label == "recommend a local tool":
        return 418, {"prompt": _bounded(tail, 1400)}
    if re.fullmatch(r"(?:suggest|choose|recommend) (?:a |the )?(?:local )?tool(?: for (?:this|me)| from a request)?", label):
        return 411, {"prompt": _bounded(tail, 1400)}
    if re.fullmatch(r"(?:route|classify) (?:a |this |my )?(?:local )?(?:job|request)", label):
        return 418, {"prompt": _bounded(tail, 1400)}
    if re.fullmatch(r"(?:measure|time) (?:local )?(?:prefill and generation|prompt and decode|generation speed)", label):
        return 413, {"prompt": _bounded(tail, 1400)}
    if re.fullmatch(r"(?:measure|test) (?:two|2) (?:model |cpu )?(?:context )?slots", label):
        return 415, _two(tail)
    if re.fullmatch(r"(?:ask|run|use) (?:two|2) (?:model |cpu )?contexts(?: in parallel)?", label):
        return 419, _two(tail)
    if re.fullmatch(r"(?:ask|use|compare) (?:the )?(?:large|big) and small (?:local )?models", label):
        return 420, {"prompt": _bounded(tail, 1400)}
    return None
