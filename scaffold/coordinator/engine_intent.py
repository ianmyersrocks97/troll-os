"""Local TEE routes for admitted, faceless creator engines.

Dialog text is data. No custom node, command, model path, server, URL, output
filename or workflow can be chosen by the caller.
"""
from __future__ import annotations

import base64
import os
from pathlib import Path
import re

from scaffold.capabilities.core import Blocked, RecoveryRequired
from scaffold.creative.design import ActionBlocked, ActionError, RequestHint
from scaffold.gateway import creator

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_NAMES = {
    "sdxl-base-1.0": r"sd[ -]?xl(?:[ -]base(?:[ -]1\.0)?)?|s d x l|stable diffusion x ?l",
    "juggernaut-xl": r"juggernaut(?:[ -]?x ?l)?",
    "ltx-2.5-22b-dev-int8": r"(?:ltx|l t x)(?:[ -]?(?:video|2(?:\.5)?)(?:-22b-dev-int8)?)?",
    "ace-step-1.5-turbo": r"ace[ -]?step(?:[ -]?1\.5(?:[ -]turbo)?)?",
    "triposr": r"tripo[ -]?s ?r",
    "voicebox-kokoro-82m": r"(?:voice[ -]?box[ -])?kokoro(?:[ -]82m)?|voice[ -]?box",
    "tesseract-5.4-eng": r"tesseract(?:-5\.4-eng)?",
    "qwen3.5-4b": r"qwen[ -]?(?:3\.5|three point five)(?:[ -]?(?:4|four) ?b)?",
    "gemma-4-e4b-it-qat": r"gemma[ -]?(?:4|four)[ -]?e ?(?:4|four) ?b(?:-it-qat)?",
    "gemma-4-26b-a4b-it-qat": r"gemma[ -]?(?:4|four)[ -]?(?:26|twenty[ -]six) ?b(?:-a4b-it-qat)?",
    "qwen3-reranker-0.6b": r"(?:qwen[ -]?3[ -]?)?re[ -]?ranker(?:-0\.6b)?",
}
_KEYWORDS = {name: re.compile(r"\b(?:" + term + r")\b", re.I) for name, term in _NAMES.items()}
_IMAGE = {".jpg", ".jpeg", ".png", ".webp"}
_REQUEST = re.compile(
    r"^(?:(?:hello |hey )?(?:trollie|troll os|tee|genie|hive|hexgenie)\b[\s,.!:-]*)?"
    r"(?:(?:could|can|would) you )?(?:please )?", re.I
)
_NEGATION = re.compile(r"\b(?:don['’]t|do not|never|cancel|stop|undo|without|instead of)\b", re.I)
_QUESTION = re.compile(r"^(?:what|why|how|when|where|which|is|are|does|explain|tell me about|compare)\b", re.I)
_PRINT_SOURCE = r"(?:sign|label|note|text|image|photo|pic(?:ture)?|screen[ -]?(?:shot|capture|grab))"
_PRINT_TARGET = rf"(?:this|that|it|(?:this|that|the) {_PRINT_SOURCE})"
_READ_PRINT = re.compile(
    rf"(?:(?:tell me )?what (?:does {_PRINT_TARGET} say|{_PRINT_TARGET} says)"
    r"|(?:grab|pull|get|copy|read|extract|transcribe) (?:me )?(?:(?:this|that|the|these) )?"
    r"(?:printed )?(?:text|words|writing|lettering|sign|label|note)"
    rf"(?: (?:off|from|on|in|out of) (?:this|that|the)(?: {_PRINT_SOURCE})?)?)"
    r"(?: for me)?[.?!]*"
)
_ACTION = re.compile(
    r"^(?:use|using|with|via|run|ask|draw|paint|illustrate|generate|render|make|create|"
    r"design|produce|animate|build|turn|reconstruct|model|convert|transform|extract|read|"
    r"narrate|say|speak|voice|rank|rerank|compose|describe|identify|scan|ocr|transcribe)\b", re.I)


_SIZE = re.compile(r"\b(\d{2,5})\s*(?:x|×|by)\s*(\d{2,5})\b", re.I)
_SETTING = re.compile(
    r"\b(?:(seed|steps|frames|seconds)(?: of| to|=)?\s*(\d{1,10})|"
    r"(\d{1,10})[ -]*(steps|frames|seconds|seed))\b", re.I)


def _settings(text, kind):
    """Consume numbers once. Keep quoted scene descriptions out of the settings."""
    from .genie_actions import spoken_settings
    from .operation_intent import command_only
    words = spoken_settings(command_only(text).lower())
    out = {}

    def put(key, value):
        if key in out:
            raise ActionError("Choose one value for each setting.")
        out[key] = int(value)

    def size(m):
        put("width", m[1])
        put("height", m[2])
        return " "

    words = _SIZE.sub(size, words)
    for match in _SETTING.finditer(words):
        put(match[1] or match[4], match[2] or match[3])
    if kind == "video" and "seconds" in out:
        raise ActionError("For LTX, choose 17, 25, 33 or more frames in steps of eight, up to 241.")
    return out


def _spoken_content(words, pattern):
    """Support a spoken instruction without requiring a colon or changing the spoken copy."""
    engine = "(?:" + pattern.pattern + ")"
    verb = r"(?:read(?: aloud)?|say|speak|voice|narrate)"
    lead = re.match(rf"^(?:(?:use|using|ask|with|run)\s+(?:the\s+)?)?{engine}"
                    rf"[\s,]+(?:(?:to|please)\s+)?{verb}\s+(.+)$", words, re.I | re.S)
    tail = re.match(rf"^{verb}\s+(.+?)\s+(?:with|using|via)\s+{engine}[.!]?$", words, re.I | re.S)
    match = lead or tail
    if match is None:
        raise ActionError("Give the words after ‘read’ or a colon.")
    supplied = match[1].strip()
    if (supplied[:1], supplied[-1:]) in {('"', '"'), ("“", "”"), ("‘", "’"), ("'", "'")}:
        supplied = supplied[1:-1].strip()
    if not supplied:
        raise ActionError("Supply the words to read aloud.")
    return supplied


def _pick(head, image, *, generic):
    if _QUESTION.match(head) and not image:
        return None
    named = {key for key, pattern in _KEYWORDS.items() if pattern.search(head)}
    requested = any(_KEYWORDS[key].match(head) or (
        (_ACTION.match(head) or image) and re.search(r"\b(?:with|using|use|via|through|in|ask|run)\s+(?:the\s+)?"
                                                     + _KEYWORDS[key].pattern, head, re.I)) for key in named)
    if requested:
        if len(named) != 1:
            raise ActionError("Choose one engine for this step. You can reuse the result for the next step.")
        return next(iter(named))
    if image:
        # A dimensioned extrusion uses the silhouette. Reconstruction from a
        # photograph cannot honor its specified width or depth.
        if re.search(r"\b(?:extrude|extrusion|extruded)\b", head):
            return None
        # Position and word-box requests need a geometry-aware OCR report,
        # not free-form vision text. Only the permissioned Office route can prepare it.
        if re.search(r"\b(?:word boxes|words and their positions|word positions)\b", head):
            return None
        if _READ_PRINT.fullmatch(head) or re.search(
                r"\b(?:ocr|extract (?:the )?(?:printed )?(?:text|words|lettering)|read (?:the )?(?:text|words|sign|label))\b", head):
            return "tesseract-5.4-eng"
        if (re.search(r"\b(?:mesh|glb|3[ -]?d|three[ -]d(?:imensional)?)\b", head)
                and re.search(r"\b(?:make|model|reconstruct|convert|build|turn|create|transform|generate|into)\b", head)):
            return "triposr"
        if re.search(r"\b(?:describe|what(?:'s| (?:text |words? )?(?:is|are)| does| can)|which|how many|identify|tell me about)\b", head):
            return "qwen3.5-4b"
    if generic:
        if re.match(r"^(?:draw|paint|illustrate)\b|^(?:generate|render|make|create|design)\b.*\b(?:artwork|image|illustration|portrait|painting|poster|picture|2[ -]?d art)\b", head):
            return "sdxl-base-1.0"
        if re.match(r"^(?:animate\b|(?:generate|render|make|create|produce)\b.*\b(?:clip|movie|video|animation|film)\b)", head):
            return "ltx-2.5-22b-dev-int8"
    return None


def prepare(text, body, *, generic=False):
    from .operation_intent import _CAPTURE_GRANT, _operation, attachments, capture_grant, check_single_action, command_only, screen_input
    words = _REQUEST.sub("", text.strip(), count=1)
    check_single_action(words)
    head, sep, _ = command_only(words).partition(":")
    raw_head, content = words[:len(head)], words[len(head) + 1:]
    head = head.strip().lower()
    if _NEGATION.search(head) or not head.strip():
        return None
    raw = body.get("input_files", [])
    single = (type(raw) is list and len(raw) == 1 and isinstance(raw[0], dict)
              and isinstance(raw[0].get("name"), str) and Path(raw[0]["name"]).suffix.lower() in _IMAGE)
    # The permission sentence is not part of the question. Classify the
    # question alone, but check the grant on the original words below.
    if single and not sep:
        head = _CAPTURE_GRANT.sub("", head).rstrip()
    engine = _pick(head, single, generic=generic)
    if not engine:
        return None
    kind = creator.ENGINES[engine][0]
    capture = single and kind in ("ocr", "vision") and screen_input(words, [raw[0]["name"]])
    if capture:
        words = capture_grant(words)
        if kind == "ocr":
            if not sep and _READ_PRINT.fullmatch(head):
                files = attachments(raw)
                name = files[0]["name"]
                if Path(name).suffix.lower() != ".png":
                    raise ActionError("Choose one PNG screen capture to read.")
                return _operation("HIVE-018", False, {"source": name, "capture_consent": True}, files)
            # Leave named file references and word boxes to the Office parser.
            return None
        content = words[len(raw_head) + 1:] if sep else ""
    if engine == "triposr" and re.search(r"\b(?:animate|rig|segment|retopologize|retexture|video)\b", head):
        raise ActionError("TripoSR reconstructs one object from an image. Request the mesh first.")
    files = attachments(raw) if "input_files" in body else []
    needs = kind in ("vision", "ocr", "mesh")
    if needs and not single:
        raise ActionError("Attach one PNG, JPEG or WebP image for this engine.")
    if files and not needs:
        raise ActionError("This engine takes text. Remove the files or choose an image tool.")
    if why := creator.blocked_reason(engine):
        # For a generic request use a kept alternative. Never change a named engine.
        if os.name != "nt" and kind in ("vision", "comfy") and not any(p.search(head) for p in _KEYWORDS.values()):
            alternative = next((key for key, row in creator.ENGINES.items()
                                if key != engine and row[0] == kind and not creator.blocked_reason(key)), None)
            if alternative:
                engine = alternative
            else:
                raise RequestHint(why)
        else:
            raise RequestHint(why)
    pattern = _KEYWORDS[engine]
    prompt = content.strip() if sep else pattern.sub("", words, count=1).strip(" ,.-")
    if not sep:
        prompt = re.sub(r"^(?:use|using|with|ask|run)\s+(?:to\s+)?|(?:\s+(?:using|with|via|in))$",
                        "", prompt, flags=re.I).strip()
    args = {}
    if kind == "vision":
        args["question"] = prompt or "Describe the image in two sentences."
    elif kind == "speech":
        args["text"] = content.strip() if sep else _spoken_content(words, pattern)
    elif kind == "rerank":
        if sep:
            values = [part.strip() for part in content.split("|")]
        else:
            # Dictation needs spoken separators. Only explicit, ordered labels
            # delimit passages. Never split ordinary text at 'and' or pauses.
            items = re.split(r"\b(first passage|next passage)\b", prompt, flags=re.I)
            lead = re.fullmatch(r"(?:the\s+)?(?:query|question)\s+(.+)", items[0].strip(), re.I)
            if (not lead or "|" in prompt or len(items) < 5 or items[1].lower() != "first passage"
                    or any(mark.lower() != "next passage" for mark in items[3::2])):
                raise ActionError("Say ‘Reranker question … first passage … next passage …’ or type "
                                  "‘Reranker: question | first passage | second passage’.")
            values = [lead[1].strip(), *(part.strip() for part in items[2::2])]
        if not 3 <= len(values) <= 17 or not all(values):
            raise ActionError("Supply one query and two to sixteen passages separated by |.")
        args.update(query=values[0], documents=values[1:])
    elif kind in ("comfy", "video", "music"):
        settings = _settings(raw_head, kind)
        if not sep:
            # Don't put explicit control values or engine selection into a scene prompt.
            def remove_unquoted(pattern, value):
                from .operation_intent import command_only
                for m in reversed(list(pattern.finditer(command_only(value)))):
                    value = value[:m.start()] + " " + value[m.end():]
                return value
            prompt = remove_unquoted(_SETTING, remove_unquoted(_SIZE, prompt)).strip(" ,.-")
            prompt = re.sub(r"\s+(?:at|for|with|using|via|in)$", "", prompt, flags=re.I).strip()
        if not prompt or prompt.lower() in {"use", "run", "using", "with", "ask"}:
            raise ActionError("Describe the scene or sound to create.")
        if kind == "music" and re.search(r"\b(?:cover|recreate|remake|imitate|sing|lyrics|vocals|copy|by)\b", prompt, re.I):
            raise ActionError("Describe an original instrumental by mood and instruments.")
        args["caption" if kind == "music" else "prompt"] = prompt
        args.update(settings)
    # Validate text-only and numeric settings before taking a T2 approval. A
    # real, re-encoded local path is validated later in the private worker.
    params = {"engine": engine, "settings": args, "files": files}
    if capture:
        params["capture_consent"] = True
    if os.name != "nt":
        if kind == "speech":
            from scaffold.voice.kokoro_linux import validate
            try:
                validate(args)
            except ValueError as exc:
                raise ActionError(str(exc)) from None
        if kind in ("vision", "comfy"):
            from scaffold.local_models.creator_tools import settings as checked_settings
            try:
                params["settings"] = checked_settings(engine, args)
            except ValueError:
                raise ActionError("Check the picture size, steps, seed and text. Leave out angle brackets in picture prompts.") from None
        return {"action": "engine", "version": 1, "params": params}
    from scaffold.gateway import media_lane
    try:
        if needs:
            if kind == "vision":
                media_lane.SCHEMAS[kind]["question"](args["question"])
        else:
            args = media_lane.validate(engine, args)
    except (OSError, ValueError, RuntimeError, KeyError):
        raise ActionError("These settings are unavailable for " + creator.ENGINES[engine][1] + ". Check sizes, duration and text length.") from None
    params["settings"] = args
    return {"action": "engine", "version": 1, "params": params}


def describe(p):
    kind, label, action = creator.ENGINES[p["engine"]]
    pieces = [action, label]
    if p["files"]:
        pieces.append("one selected image")
    if p.get("capture_consent") is True:
        pieces.append("Screen capture permission confirmed")
    s = p["settings"]
    if kind in ("comfy", "video"):
        pieces.append(f"{s['width']} × {s['height']}, {s['steps']} steps")
    if kind == "video":
        pieces.append(f"{s['frames']} frames, silent")
    if kind == "music":
        pieces.append(f"{s['seconds']} s")
    if "seed" in s:
        pieces.append(f"seed {s['seed']}")
    if kind == "mesh":
        pieces.append("CPU, may take several minutes")
    if kind == "vision":
        pieces.append(creator.VISION_NOTICE)
        if os.name == "nt" and p["engine"] in creator.OFFLOAD:
            pieces.append("Uses CPU and GPU")
    if p["engine"] in creator.CARD_MIB:
        pieces.append(creator.CARD_NOTICE)
    return " · ".join(pieces)


def run(p, out, stop):
    engine = p["engine"]
    files = p["files"]
    if files and creator.ENGINES[engine][0] in ("ocr", "vision"):
        from scaffold.capabilities.capture_policy import require_capture
        require_capture({**p["settings"], "capture_consent": p.get("capture_consent")}, [files[0]["name"]])
    image = base64.b64decode(files[0]["b64"], validate=True) if files else None
    try:
        raw = creator.invoke(engine, p["settings"], out, image=image, stop=stop)
    except RecoveryRequired:
        raise
    except Blocked as exc:
        raise ActionBlocked(str(exc)) from None
    except InterruptedError:
        raise
    except (OSError, ValueError, ImportError):
        raise ActionError("Check the engine installation and selected input.") from None
    target = out / (engine + creator.TYPES[creator.ENGINES[engine][0]])
    with target.open("xb") as stream:
        stream.write(raw)
    return target
