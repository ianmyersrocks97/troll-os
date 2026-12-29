"""Rule out unsuitable models by fixed rules, keep every reason, and write the card for the few that remain.

Only structured fields from the public listing are read. The model page's own prose
is never fetched, and anything quoted from its fields is a claim by its makers.
"""
from __future__ import annotations

import math
import re

from scaffold.gateway.model_fit_trial import SAFE_VRAM_CEILING_GIB

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P2"
GB = 1 << 30
# Licences that allow business use of the weights without copyleft. Everything else needs a person to read it.
LICENCES = {"apache-2.0": "Apache-2.0", "mit": "MIT", "bsd-2-clause": "BSD-2-Clause", "bsd-3-clause": "BSD-3-Clause",
            "cc-by-4.0": "CC BY 4.0 (credit the makers)", "cc0-1.0": "CC0 (public domain)", "isc": "ISC"}
CPU_BYTES = 3 * GB            # a trial runs on the processor inside 8 GB of memory
CARD_BYTES = int(SAFE_VRAM_CEILING_GIB / 1.2 * GB)   # weights plus working space on the 16 GB card
SMALL = ("config.json", "tokenizer.json", "tokenizer_config.json", "preprocessor_config.json", "special_tokens_map.json")
TEXT_TASKS = ("token-classification", "zero-shot-classification", "question-answering", "text-classification")
_PLAIN_ONNX = ("onnx/model.onnx", "model.onnx")
_WEIGHTS = re.compile(r"model(?:-\d{5}-of-\d{5})?\.safetensors")
_HEX = {"sha256": re.compile(r"[0-9a-f]{64}"), "git-sha1": re.compile(r"[0-9a-f]{40}")}


class Rejected(ValueError):
    """Why a model is not offered, in plain words."""


def require(ok, reason):
    if not ok:
        raise Rejected(reason)


def published_files(detail):
    """{name: {name, bytes, hash}} for files whose size and hash the site publishes."""
    found = {}
    for f in detail.get("siblings") or ():
        lfs = f.get("lfs")
        kind, value = ("sha256", lfs.get("sha256")) if isinstance(lfs, dict) else ("git-sha1", f.get("blobId"))
        size = lfs.get("size") if isinstance(lfs, dict) else f.get("size")
        if type(size) is int and size > 0 and isinstance(value, str) and _HEX[kind].fullmatch(value):
            found[f["rfilename"]] = {"name": f["rfilename"], "bytes": size, "hash": f"{kind}:{value}"}
    return found


def _names(entry):
    return [f["rfilename"] for f in entry.get("siblings") or () if isinstance(f, dict) and isinstance(f.get("rfilename"), str)]


def _weights(names, chat=False):
    """The one set of weights we would use: a plain ONNX file with its data, else all safetensors parts. For a chat model
    every whole GGUF file, of which judge() takes one."""
    if chat:
        whole = [n for n in names if n.casefold().endswith(".gguf") and not re.search(r"mmproj|-of-\d{5}|imatrix|\bdraft|\bmtp", n, re.I)]
        return ("gguf", whole) if whole else ("", [])
    onnx = next((n for n in _PLAIN_ONNX if n in names), None)
    if onnx is None:
        single = [n for n in names if n.endswith(".onnx")]
        onnx = single[0] if len(single) == 1 else None
    if onnx:
        return "onnx", [n for n in names if n == onnx or n.startswith(onnx + "_data") or n == onnx + ".data"]
    halves = [next((n for n in (f"onnx/{h}.onnx", f"{h}.onnx") if n in names), None) for h in ("encoder_model", "decoder_model")]
    if all(halves):
        return "onnx", [n for n in names if any(n == h or n.startswith(h + "_data") or n == h + ".data" for h in halves)]
    if parts := [n for n in names if _WEIGHTS.fullmatch(n)]:
        return "safetensors", parts
    return "", []


def listing(entry, need):
    """Rules that a search result can already fail."""
    card = entry.get("cardData") if isinstance(entry.get("cardData"), dict) else {}
    require(not entry.get("gated") and not entry.get("private") and not entry.get("disabled"),
            "It is locked: the makers want an account or an agreement first.")
    licence = card.get("license")
    require(isinstance(licence, str) and licence.strip(), "Its page states no licence.")
    licence = licence.strip().casefold()
    require("agpl" not in licence, "Its licence is AGPL, which Troll OS does not ship.")
    require(not re.search(r"-nc\b|non-?commercial", licence), "Its licence forbids commercial use.")
    require(licence in LICENCES, f"Its licence is unclear for us: “{plain(licence, 30)}”. A person would have to read it.")
    names = _names(entry)
    form, weights = _weights(names, need.check == "chat")
    require(weights, "It has no whole GGUF file, the kind the local model program runs." if need.check == "chat" else "Its ONNX files are in several parts that we cannot tell apart." if any(n.endswith(".onnx") for n in names)
            else "It has no safe weights file (ONNX or safetensors). Pickle files are never opened.")
    require(form != "safetensors" or not ({"custom_code"} & set(entry.get("tags") or ())
                                          or any(n.endswith(".py") for n in names)),
            "It only runs with the makers' own program code, which Troll OS never runs.")
    if form == "onnx" and need.check in ("handwriting", "chart"):
        require({"encoder_model.onnx", "decoder_model.onnx"} <= {n.rpartition("/")[2] for n in weights},
                "This reader needs a separate ONNX encoder and decoder.")
    require(need.check != "style" or not re.search(r"-(?:text|vision)(?:-|$)", entry["id"], re.I),
            "It is only half of a picture-and-text model, so it cannot compare the two.")
    require(re.fullmatch(r"[0-9a-f]{40}", str(entry.get("sha"))), "It has no exact revision to pin.")
    languages = card.get("language")
    languages = {languages} if isinstance(languages, str) else {x for x in languages or () if isinstance(x, str)}
    require(need.task == "audio-classification" or not languages or languages & {"en", "multilingual"},
            "It was made for another language, not English.")
    return licence


def judge(entry, detail, need):
    """The full check of one exact revision. Returns the candidate, or raises Rejected."""
    require(detail.get("id") == entry.get("id") and detail.get("sha") == entry.get("sha"), "Its exact revision is not available.")
    merged = {**entry, **{k: detail[k] for k in ("gated", "private", "disabled", "cardData", "siblings", "tags") if k in detail}}
    licence = listing(merged, need)
    names, files = _names(merged), published_files(detail)
    form, weights = _weights(names, need.check == "chat")
    if form == "gguf":   # the biggest one that fits the card: fewer bits per number make a model smaller and a little worse
        sizes = {n: files[n]["bytes"] for n in weights if n in files}
        require(sizes, "The site publishes no size and SHA-256 for its weights, so a download could not be checked.")
        weights = [max((n for n in sizes if sizes[n] <= CARD_BYTES), key=sizes.get, default=min(sizes, key=sizes.get))]
    require(all(w in files and files[w]["hash"].startswith("sha256:") for w in weights),
            "The site publishes no size and SHA-256 for its weights, so a download could not be checked.")
    folder = weights[0].rpartition("/")[0]
    small = [] if form == "gguf" else [next((n for n in (f"{folder}/{s}" if folder else s, s) if n in files), None) for s in SMALL]
    wanted = [files[n] for n in dict.fromkeys(weights + [n for n in small if n])]
    size = sum(f["bytes"] for f in wanted)
    heavy = sum(files[w]["bytes"] for w in weights)
    require(heavy <= CARD_BYTES, f"It is too big for this PC: {heavy / GB:.1f} GB of weights for a 16 GB graphics card.")
    if form == "safetensors":
        library = "PyTorch and Transformers"
    elif form == "gguf":
        library = ""   # it runs on the model service
    elif heavy > CPU_BYTES:
        library = "ONNX Runtime for the graphics card"
    elif (need.task in TEXT_TASKS or need.check in ("chart", "prop", "handwriting")) and "tokenizer.json" not in {f["name"].rpartition("/")[2] for f in wanted}:
        library = "Transformers (it has no ready-made tokenizer file)"
    else:
        library = ""
    card = merged.get("cardData") or {}
    return {"need": need.id, "repo": merged["id"], "revision": merged["sha"], "licence": LICENCES[licence], "form": form,
            "files": wanted, "bytes": size, "library": library, "downloads": entry.get("downloads") or 0,
            "updated": str(entry.get("lastModified") or "")[:10], "claims": claims(card), "based_on": base(card),
            "adds": need.adds}


def plain(text, limit=80):
    """A quoted field: one short line, no markup, no links."""
    return " ".join(re.sub(r"[^\w .,%+\-/()]|https?|www", " ", str(text)).split())[:limit].strip()


def base(card):
    value = card.get("base_model")
    value = value[0] if isinstance(value, list) and value else value
    return plain(value, 100) if isinstance(value, str) else ""


def claims(card):
    """What the makers say they tested on, from the listing's result table, else its training data names."""
    lines = []
    index = card.get("model-index")
    for model in index if isinstance(index, list) else ():
        for result in (model.get("results") or ()) if isinstance(model, dict) else ():
            if not isinstance(result, dict):
                continue
            where = result.get("dataset") if isinstance(result.get("dataset"), dict) else {}
            for metric in result.get("metrics") or ():
                if isinstance(metric, dict) and type(metric.get("value")) in (int, float) and math.isfinite(metric["value"]):
                    lines.append(f"{plain(metric.get('name') or metric.get('type'), 30)} {metric['value']:.4g} "
                                 f"on {plain(where.get('name') or where.get('type'), 40)}")
    if lines:
        return "; ".join(lines[:3])
    data = card.get("datasets")
    data = [data] if isinstance(data, str) else [d for d in data or () if isinstance(d, str)]
    return ("trained on " + ", ".join(plain(d, 40) for d in data[:3]) + "; no test scores listed") if data else ""


def order(entry, need):
    """Best first: files we can run, a name that fits the need, then how widely it is used."""
    def words(text):
        return {w[:5] for w in re.findall(r"[a-z]+|\d+", text.casefold())} - {"a", "such", "as", "model", "onnx", "for"}
    name, wanted = words(entry["id"].partition("/")[2]), words(need.what)
    fit = len(name & wanted) / (len(wanted) or 1) - .08 * len(name - wanted)
    form, _ = _weights(_names(entry), need.check == "chat")
    return -(1.0 * (form in ("onnx", "gguf")) + (entry.get("pipeline_tag") == need.task) + 1.5 * fit + .15 * math.log10(1 + (entry.get("downloads") or 0)))


def card(candidate, number=None):
    c = candidate
    head = f"{number}. " if number else ""
    return "\n".join(filter(None, (
        f"{head}{c['repo']}",
        f"   What it would add: {c['adds']}.",
        f"   Size: {size(c['bytes'])}. Licence: {c['licence']}. Exact revision: {c['revision']}.",
        f"   Converted from or based on: {c['based_on']}. Its own licence was not checked separately." if c["based_on"] else "",
        f"   The makers claim: {c['claims']}." if c["claims"] else "   The makers list no test results.",
        "   Not checked by us: whether it works, how good it is, how fast it is, and what it was trained on.",
        f"   Needs a library that is not installed: {c['library']}." if c["library"] else "")))


def size(count):
    if count < 1 << 20:
        return f"{max(count, 103) / 1024:.1f} KB"
    return f"{count / GB:.2f} GB" if count >= GB else f"{count / (1 << 20):.0f} MB"
