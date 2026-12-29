"""Plain-language and typed, file-scoped entry points to HIVE's installed tools.

Plans carry just the action, scope and signature. User settings and input bytes
stay in the private pending job, never a transferable recipe or model prompt.
"""
from __future__ import annotations

import base64
import binascii
import functools
import json
import re
import tempfile
from pathlib import Path, PureWindowsPath

from scaffold.capabilities.capture_policy import require_capture, screen_input
from scaffold.capabilities.core import Blocked, RecoveryRequired, confined
from scaffold.capabilities.execution import CheckFailed, deliver, execute, stopped
from scaffold.capabilities.operations import OPERATIONS, example_requirement, get_tool, unavailable
from scaffold.creative.design import ActionBlocked, ActionError, RequestHint
from .conversational import date_range, number_request, qr_payload, request_words, spoken_numbers, without_aside

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
INPUT_BYTES = 32 * 1024 * 1024
MAX_SETTINGS = 65536
_ID = re.compile(r"\bhive[\s-]*(\d{1,3})\b", re.I)
_PREFIX = re.compile(r"^(?:hey\s+)?(?:trollie|troll os|tee|genie|hexgenie|hive(?![- ]*\d))\b[\s,!.:-]*", re.I)
_EXAMPLE = re.compile(r"^(?:(?:please )?(?:run|show(?: me)?|use|give me|try|test|demonstrate) )?"
                      r"(?:(?:an?|the) )?(?:isolated |sample )?(?:example|demo)(?: (?:of|for|using|with))?\s+", re.I)
_DIGIT_WORDS = {word: str(i) for i, word in enumerate("zero one two three four five six seven eight nine".split())}
_NUMBER = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)"
_CALC = re.compile(r"^(?:what(?:'s| is)|calculate|compute|evaluate|solve|work out)\s+(.+)$", re.I)
_UNITS = re.compile(rf"^(?:convert |what(?:'s| is) )?({_NUMBER})\s*°?([a-zA-Z]+)\s+(?:to|in|into)\s+°?([a-zA-Z]+)$")
_UNIT_NAMES = {
    "celsius": "C", "fahrenheit": "F", "c": "C", "f": "F", "kelvin": "K",
    "inches": "in", "inch": "in", "feet": "ft", "foot": "ft", "meters": "m", "metres": "m",
    "miles": "mi", "mile": "mi", "kilometers": "km", "kilometres": "km",
    "centimeters": "cm", "millimeters": "mm", "kilograms": "kg", "pounds": "lb", "grams": "g",
}
_NAME = re.compile(r"[\w\- ()@+,.'\[\]]{1,114}", re.UNICODE)


def attachments(raw):
    if type(raw) is not list or not 1 <= len(raw) <= 16:
        raise ActionError("Attach one to sixteen files.")
    seen, result, total = set(), [], 0
    for entry in raw:
        if type(entry) is not dict or set(entry) != {"name", "b64"}:
            raise ActionError("Attach named files with their contents.")
        name, value = entry["name"], entry["b64"]
        if (type(name) is not str or not _NAME.fullmatch(name) or name.startswith((".", " "))
                or name.endswith((" ", ".")) or PureWindowsPath(name).is_reserved()
                or len(name.encode("utf-8")) > 220 or name.casefold() in seen):
            raise ActionError("Choose distinct, plain file names without folders or drive letters.")
        seen.add(name.casefold())
        try:
            if type(value) is not str or not value:
                raise ValueError
            data = base64.b64decode(value, validate=True)
        except (ValueError, binascii.Error):
            raise ActionError("The attached file contents could not be read.") from None
        total += len(data)
        if total > INPUT_BYTES:
            raise ActionError("Attach at most 32 MiB in total.")
        result.append({"name": name, "b64": value})
    return result


@functools.lru_cache(maxsize=1)
def _rows():
    from scaffold.adapters_factory.catalog_registry import load_catalog_rows
    return {row["id"]: row for row in load_catalog_rows()}


def normalized(s):
    return " ".join(re.findall(r"[\w]+", s.casefold()))


@functools.lru_cache(maxsize=1)
def _names():
    index = {}
    for key, tool in OPERATIONS.items():
        for phrase in (*tool.aliases, _rows()[key]["capability"]):
            index.setdefault(normalized(phrase), set()).add(key)
    return index


def _key(words):
    if match := _ID.fullmatch(words):
        return f"HIVE-{int(match[1]):03d}"
    simplified = re.sub(r"^(?:please |could you |can you )?(?:run |use |open )?", "", words, flags=re.I)
    if match := _ID.fullmatch(simplified):
        return f"HIVE-{int(match[1]):03d}"
    keys = _names().get(normalized(simplified), set()) or _names().get(normalized(words), set())
    if len(keys) == 1:
        return next(iter(keys))
    if len(keys) > 1:
        raise ActionError("Choose a tool by number. Matches include " + ", ".join(sorted(keys)[:4]) + ".")
    return None


def _parse_math(words):
    words = re.sub(r"^how (?:hot|cold|much|far|long) is ", "", words)
    words = re.sub(r",? what(?:['’]s| is) (?:that|it) in ", " in ", words)
    words = re.sub(r"\bdegrees? ", "", words).replace("’", "'")
    # In “add two and three” the conjunction separates two complete quantities.
    # In “one hundred and three” it belongs to just one quantity.
    if words.startswith("add ") and len(words) <= 240:
        for split in re.finditer(r" and ", words):
            a, b = spoken_numbers(words[4:split.start()]), spoken_numbers(words[split.end():])
            if re.fullmatch(_NUMBER, a) and re.fullmatch(_NUMBER, b):
                return 1, {"expression": f"{a} + {b}"}
    words = spoken_numbers(words)
    unit = _UNITS.fullmatch(words)
    if unit:
        a, b = (_UNIT_NAMES.get(x.lower(), x) for x in unit.groups()[1:])
        return 2, {"value": float(unit[1]), "from": a, "to": b}
    match = _CALC.fullmatch(words)
    expression = match[1] if match else words
    if pair := re.fullmatch(rf"(multiply|divide|add|subtract) ({_NUMBER}) (by|and|to|from) ({_NUMBER})", expression):
        op, left, join, right = pair.groups()
        if op == "subtract" and join == "from":
            expression = f"{right} - {left}"
        elif (op in ("multiply", "divide") and join == "by") or (op == "add" and join in ("to", "and")):
            symbol = {"multiply": "*", "divide": "/", "add": "+"}[op]
            expression = f"{left} {symbol} {right}"
    for phrase, symbol in (("multiplied by", "*"), ("divided by", "/"), ("plus", "+"),
                           ("minus", "-"), ("times", "*"), ("over", "/"), ("squared", "**2")):
        expression = re.sub(rf"\b{phrase}\b", symbol, expression)
    expression = expression.replace("×", "*").replace("÷", "/").replace("−", "-")
    expression = re.sub(r"(?<=\d)\s*x\s*(?=\d)", "*", expression)
    if (len(expression) <= 240 and re.search(r"\d", expression) and not re.search(r"\d\s+\d", expression)
            and re.fullmatch(r"(?:(?:sin|cos|sqrt|log|exp|abs|pi|tan)|[0-9\s.+*/()\-^])+",
                             expression) and (match or re.search(r"[\d)]\s*[-+*/^]|[a-z]\(", expression))):
        return 1, {"expression": expression.replace("^", "**")}
    return None


def _common(text, names):
    low = text.lower().strip().rstrip("?.!")
    if not names:
        if math := _parse_math(low):
            return math
        if re.fullmatch(r"(?:please )?(?:check|verify|inspect) (?:the )?(?:hexgenie (?:linux environment|wsl2? distro)|wsl2? filesystem boundary)", low):
            from scaffold.capabilities.platform_wsl import REQUEST
            return 232, dict(REQUEST)
        if qr := re.fullmatch(r"(?:create|make|generate|encode) (?:me )?(?:a |one of those )?"
                              r"(?:q ?r(?: code)?|scannable square(?: things?| codes?)?)(?: for| of)?\s*:?\s+(.+)", text, re.I):
            return 10, {"payload": qr_payload(qr[1])}
        if qr := re.fullmatch(r"(?:turn|put|encode|convert) (?:the (?:words?|text) )?(.+?) (?:in|into|as) (?:a )?q ?r(?: code)?[?.!]?", text, re.I):
            return 10, {"payload": qr_payload(qr[1])}
        if timer := re.fullmatch(r"(?:(?:set|start) (?:a )?(?:timer for )?|give me a timer for )(\d{1,3})[\s-]*(?:seconds?|s)(?: timer)?", spoken_numbers(low)):
            if not 1 <= int(timer[1]) <= 30:
                raise ActionError("This foreground timer supports one to thirty seconds.")
            return 4, {"kind": "timer", "name": "Timer", "duration_ms": int(timer[1]) * 1000}
        # Parse the literal script before studio keyword matching, including language/rate settings.
        from scaffold.capabilities.media_language import NARRATION, _soundtrack, _spoken
        if re.match(NARRATION + r"\b", text, re.I):
            from .engine_intent import _KEYWORDS
            head, colon, script = text.partition(":")
            command = command_only(head)
            if not colon and _key(text.strip().rstrip("?.!")):
                return None  # “Narrate this lesson” is a tool's own name, not words to say.
            if any(pattern.search(command) for pattern in _KEYWORDS.values()):
                return None  # Named engines keep their own eligibility and settings checks.
            if not colon:
                speech = re.fullmatch(r"(?:read (?:(?:this|the) )?(?:text )?(?:aloud|out loud)|say|narrate|speak)\s+(.+)", text, re.I)
                if not speech:
                    return None
                head, script = "say", speech[1]
            script = re.sub(r"[\r\n\t]+", " ", script.strip())
            parsed = _soundtrack(_spoken(head) + ": " + script)
            if not parsed:
                raise ActionError("Give a narration and its exact words, like “Read aloud: A new day.”")
            return parsed
        if dates := date_range(low):
            return 11, dates
        if dates := re.fullmatch(r"(?:(?:calculate|count|compute|how many) )?(?:the )?(?:number of )?"
                                 r"(?:days between|date duration)\s+(\d{4}-\d\d-\d\d)\s+(?:to|and)\s+(\d{4}-\d\d-\d\d)", low):
            return 11, {"start": dates[1], "end": dates[2], "zone": "UTC"}
    return None


def _project_choice(words, names):
    from scaffold.capabilities.development_language import parse as development
    from scaffold.capabilities.web_language import parse as web
    return development(words, names) or web(words, names)


def _plain_request(words, names, *, prefer_studio=False):
    # Only retry a complete closed grammar. Literal requests, e.g. "Say:
    # please", always win on the first pass. Never rewrite what goes to
    # the creative planner, engine, consent checks or free-form model.
    short = without_aside(words)
    if short != words and not _CAPTURE_GRANT.search(short):
        try:
            choice = _match_plain(words, names, prefer_studio=prefer_studio)
        except ActionError:
            # Keep the original diagnostic if the shorter form isn't a complete action.
            if choice := _match_plain(short, names, prefer_studio=prefer_studio):
                return choice
            raise
        if choice:
            return choice
        words = short
    return _match_plain(words, names, prefer_studio=prefer_studio)


def _match_plain(words, names, *, prefer_studio):
    from scaffold.capabilities.media_language import parse as media_choice
    from scaffold.capabilities.performance_language import parse as performance_choice
    from scaffold.capabilities.platform_language import parse as platform_choice
    from scaffold.capabilities.inference_language import parse as model_choice
    from scaffold.capabilities.office_language import parse as office_choice
    from scaffold.capabilities.knowledge_language import parse as knowledge_choice
    from scaffold.capabilities.devices_language import parse as device_choice
    from scaffold.capabilities.business_language import parse as business_choice
    from scaffold.capabilities.file_pair_language import parse as pair_choice
    from scaffold.capabilities.utilities_language import parse as utility_choice
    from scaffold.capabilities.work_code_language import parse as work_code_choice
    from scaffold.capabilities.recording_language import parse as recording_choice
    from scaffold.capabilities.spatial_language import parse as spatial_choice
    from scaffold.capabilities.structure_language import parse as structure_choice
    from scaffold.capabilities.library_language import parse as library_choice
    if not names and "random" in words.casefold():
        low = words.lower().strip().rstrip("?.!")
        expanded = number_request(low)
        if expanded != low:
            if (choice := office_choice(expanded, names)) and choice[0] == 7:
                return choice
            raise ActionError("Give a count from 1 to 512 and a range from the lower number to the higher one.")
    return (work_code_choice(words, names) or performance_choice(words, names) or recording_choice(words, names)
            or spatial_choice(words, names) or structure_choice(words, names) or library_choice(words, names)
            or _project_choice(words, names) or office_choice(words, names)
            or knowledge_choice(words, names) or device_choice(words, names)
            or business_choice(words, names) or pair_choice(words, names)
            or model_choice(words, names) or _common(words, names) or utility_choice(words, names)
            or platform_choice(words, names) or media_choice(words, names, prefer_studio=prefer_studio))


_FOLLOW_ON = re.compile(
    r"(?:\b(?:and then|then|and|also|plus|afterwards?|next|followed by)\b|[.,;!?&|\r\n])\s*"
    r"(?:(?:please|now|just|then|also|go ahead and|[a-z]+ly)\s+)*"
    r"(?:upload|download|send|e-?mail|publish|post|share|submit|sign|install|execute|overwrite|"
    r"delete|erase|launch|run|grant|authorize|pay|wire|open|print|forward|tweet|transfer|"
    r"remove|move|make|create|convert|export|save|edit|encrypt|copy|rename|start|"
    r"connect|start streaming|go live)\b", re.I)
# Separate a request from instructions that follow it before matching verbs.
# A list of allowed filler words never covers all spoken phrasing. Search the
# entire unquoted remainder once, including across clauses and line breaks.
_CLAUSE = re.compile(r"[;,!?&|\r\n]|(?<!\d)\.(?!\d)|\b(?:and|then|also|plus|after|afterwards?|next|followed by)\b", re.I)
_SIDE_EFFECT = re.compile(
    r"\b(?:upload|download|send|publish|post|submit|install|execute|overwrite|delete|erase|launch|"
    r"grant|authori[sz]e|wire|forward|tweet|connect|go live|e-?mail (?:it|this|them)|share (?:it|this|them))\b", re.I)
_LITERAL_JOB = re.compile(
    r"^(?:(?:can|would|could|will) you )?(?:please )?(?:read aloud|say\b|narrate\b|"
    r"(?:create|make|generate|write|prepare|draft|encode|turn|convert)(?: me)? (?:a |an |the |my )?"
    r"(?:word(?: document| file)?|docx|pdf|checklist|qr(?: code)?|voiceover)\b)", re.I)


def command_only(text):
    """Mask quoted data before testing for extra actions or an engine name."""
    from scaffold.capabilities.office_language import _QUOTES
    return _QUOTES.sub(lambda m: " " * len(m[0]), text)


_CAPTURE_GRANT = re.compile(
    r"[,;]?\s+i have permission to use (?:the|this) (?:image|screen[ -]?(?:shot|capture|grab)|file)[.!]?\s*$",
    re.I,
)


def capture_grant(words):
    match = _CAPTURE_GRANT.search(words)
    if match and _CAPTURE_GRANT.search(command_only(words)) and not re.search(
            r"\b(?:not|no|never|don['’]t|without|unless|if)\b", command_only(words[:match.start()]), re.I):
        return words[:match.start()].rstrip()
    raise ActionError("Screen captures need permission. If authorized, finish with “I have permission to use this image”.")


def check_single_action(text):
    command = _PREFIX.sub("", command_only(text).strip()).strip()
    head, sep, tail = command.partition(":")
    if sep and _ID.fullmatch(head.strip()):
        command = _PREFIX.sub("", tail.strip()).strip()
    # The consent prefix modifies the one request that follows it. Strip
    # it for the chain check only. Each actual tool still validates consent.
    if re.match(r"^(?:i|these|this|with|please)\b", command, re.I):
        from scaffold.capabilities.media_language import _prefix as media_prefix
        from scaffold.capabilities.platform_language import _LOCAL as local_grant
        command = re.sub(r"^please[,;.!:]\s*", "", command, flags=re.I)
        command, _, _ = media_prefix(local_grant.sub("", command))
    if re.search(r'["“”]', command):
        raise ActionError("Close the quotes around the words you want to use.")
    literal = _LITERAL_JOB.match(command)
    boundary = _CLAUSE.search(command)
    if ((boundary and _SIDE_EFFECT.search(command, boundary.end()))
            or _FOLLOW_ON.search(command) or re.search(r"\$\(|\b(?:powershell|cmd(?:\.exe)?)\b", command, re.I)
            or (literal and re.search(r"\b(?:then|without|instead|shell)\b", command, re.I))):
        raise ActionError("Ask for one action at a time. Put literal text in quotes.")


def structured_request(text):
    """A complete structured request outranks a keyword in its content."""
    words = _PREFIX.sub("", text.strip()).strip()
    if _EXAMPLE.match(words):
        return None
    # A complete typed request takes precedence over a keyword in a title,
    # MIDI setting, model timing report or dimensioned CAD description.
    choice = _plain_request(words, [], prefer_studio=True)
    if choice:
        number, args = choice
        return _operation(f"HIVE-{number:03d}", False, args, [])
    return None


def explicit_operation(text):
    """Make examples and settings authoritative before any prose classifier."""
    words = _PREFIX.sub("", text.strip()).strip()
    head, sep, tail = words.partition(":")
    return bool(_EXAMPLE.match(words) or _ID.search(command_only(words).partition(":")[0])
                or (sep and tail.lstrip().startswith("{")))


def _names_tool(text, body):
    """An installed tool already understands these words with these attachments."""
    words = _PREFIX.sub("", text.strip()).strip()
    names = [entry["name"] for entry in attachments(body["input_files"])] if "input_files" in body else []
    return bool(_key(words.rstrip("?!.")) or _plain_request(words, names))


def resolve_request(text, body, *, code_match=None):
    """Shared entry point for a new typed or dictated request. Never approves a job."""
    from .engine_intent import prepare as creator
    from .genie_actions import recognize
    text = request_words(text)
    custom = "input_files" in body or "arguments" in body
    explicit = explicit_operation(text)
    recipe = None
    if not explicit and "arguments" not in body:
        check_single_action(text)
        if not custom:
            recipe = structured_request(text)
        if recipe is None:
            recipe = creator(text, body)
        # Code maps come after every installed tool. They never take its request.
        if recipe is None:
            from .code_memory import prepare as code_request
            recipe = code_request(text, body, code_match=code_match, claimed=lambda: _names_tool(text, body))
    if recipe is None and not (custom or explicit):
        recipe = recognize(text)
    if recipe is None:
        recipe = prepare(text, body)
    if explicit and recipe is None:
        raise ActionError("Name one HIVE tool and supply its settings, or ask for an example.")
    if recipe is None and not custom:
        recipe = creator(text, body, generic=True)
    return recipe


def _example_number(heading):
    """Spoken tool numbers select isolated examples only. No owner files or settings."""
    # The explicit digit form separates pairs like fourteen and forty.
    # Keep it exclusive to isolated examples. Never repair partial readings.
    if digits := re.fullmatch(r"tool\s+digits\s+(.+)", heading, re.I):
        parts = digits[1].lower().split()
        if len(parts) != 3 or not all(part in _DIGIT_WORDS for part in parts):
            raise ActionError("Say three digits, for example tool digits zero four zero.")
        return "HIVE-" + "".join(_DIGIT_WORDS[part] for part in parts)
    match = re.fullmatch(r"(?:hive|tool)\s+(?:number\s+)?(.+)", heading, re.I)
    if not match:
        return None
    from scaffold.capabilities.media_language import spoken_integer
    raw = match[1]
    try:
        n = int(raw) if re.fullmatch(r"[0-9]{1,3}", raw) else spoken_integer(raw)
    except ValueError:
        return None
    return f"HIVE-{n:03d}"


def _demo_name(name):
    """Resolve only exact names for a demo, never the closest search result."""
    name = re.sub(r"^the ", "", name, flags=re.I)
    if name.casefold() == "calculator":
        name = "scientific calculator"
    return _key(name) or _example_number(name)


_SETUP = {
    "docker": 189, "podman": 189, "containers": 189, "an android emulator": 206,
    "wsl": 232, "wsl2": 232, "my 3d printer": 273, "3d printing": 273,
    "video calls": 341, "a video meeting": 341, "going live": 345, "live streaming": 345,
    "livestreaming": 345, "vr": 364, "my headset": 364, "online multiplayer": 366,
    "multiplayer": 366, "pairing my phone": 612, "pairing my android": 612,
    "offline android": 613, "offline android tasks": 613,
    "android emulator": 206, "3d printer": 273, "video conferencing": 341,
    "video meetings": 341, "virtual reality": 364, "android pairing": 612,
}


# Only complete, unambiguous requests. A live job must never silently become
# a demo, and an attached file, command or URL cannot extend this vocabulary.
_EXTERNAL_REQUESTS = {
    189: r"(?:start|run|launch|fire up) (?:a |my |the )?(?:docker |podman )?container",
    206: r"(?:start|run|launch|open|fire up) (?:an |my |the )?android emulator",
    232: r"(?:open|start|run) (?:wsl(?: ?2)?|linux (?:on|inside) windows)",
    273: r"(?:start|run) (?:my |the |a )?3[ -]?d print|(?:use|operate) (?:my |the |a )?3[ -]?d printer",
    341: r"(?:join|connect to) (?:my |the |a )?(?:video call|video meeting|video conference|zoom (?:meeting|call)|google meet)",
    345: r"(?:start|broadcast) (?:my |the |a )?live ?stream|(?:go live|start streaming) on (?:twitch|youtube|a streaming platform)",
    364: r"(?:play|launch|start) (?:my |a )?(?:vr|virtual reality) game|play (?:in )?vr",
    366: r"(?:join|play) (?:an |my )?online (?:multiplayer )?game|play (?:online multiplayer|multiplayer online)",
    612: r"(?:pair|link|hook up) (?:my |an )?(?:android(?: phone| client)?|phone)(?: (?:to|with) (?:trollie|troll os))?",
    613: r"run (?:a |an |my |the )?offline (?:android task|task on (?:my )?android(?: phone)?)",
}


def _external_help(words):
    topic = re.sub(r"^(?:can i|how (?:can|do) i|what do i need to) ", "", words)
    for number, pattern in _EXTERNAL_REQUESTS.items():
        if re.fullmatch(pattern, topic):
            key = f"HIVE-{number:03d}"
            if key in OPERATIONS and (reason := unavailable(OPERATIONS[key])):
                return f"{key} - {_rows()[key]['capability']}. {reason}"
    return None


def setup_help(words):
    """A question about readiness must never become an approval prompt."""
    from .engine_intent import _KEYWORDS
    from scaffold.gateway import creator
    match = re.fullmatch(r"(?:what do i need (?:for|to use)|can i use|are we set up for|"
                         r"why (?:isn't|is not|can't i use)|is) (.{1,105}?)"
                         r"(?: (?:ready|working|available|installed|set up))?(?: (?:here|on troll os))?", words)
    if not match:
        return None
    topic = match[1]
    for name, pattern in _KEYWORDS.items():
        if pattern.fullmatch(topic):
            kind, label, action = creator.ENGINES[name]
            if reason := creator.blocked_reason(name):
                return reason if label in reason else f"{label}. {reason}"
            return f"{label} is available to try. {action}. You will see the plan before anything runs."
    if topic in _SETUP:
        key = f"HIVE-{_SETUP[topic]:03d}"
    elif re.fullmatch(r"(?:hive|tool)[ -].+", topic):
        key = _demo_name(topic)
    else:
        return None
    if key not in OPERATIONS:
        return None
    tool = OPERATIONS[key]
    caption = _rows()[key]["capability"]
    if reason := unavailable(tool) or example_requirement(tool):
        return f"{key} - {caption}. {reason}"
    return f"{key} - {caption}. Ask for a demo of {key} to see the plan before running it."


def example_help(text):
    """Read-only catalog discovery. Never prepare a proposal from a keyword match."""
    words = without_aside(request_words(text)).strip().lower().rstrip("?.!")
    if re.fullmatch(r"(?:what can you do|help(?: me(?: out)?)?|(?:show me|list) (?:demos|examples))", words):
        return ("Try “What is six times four?” or “Sketch a purple rose”. "
                "Say “Show me demos for photos” to find tools, or “How do I use tool number twelve?”. "
                "Choose Add files and a code folder to try “Map this codebase”.")
    if answer := _external_help(words) or setup_help(words):
        return answer
    query = re.fullmatch(r"(?:(?:show me|list|find) (?:demos|examples) (?:for|about|of)|"
                         r"how (?:do|can) i use|what can you do with) (.{1,160})", words)
    if not query:
        return None
    topic = query[1]
    exact = _demo_name(topic)
    if exact and exact in OPERATIONS:
        candidates = [exact]
    else:
        # Match full words (including simple plurals) only to suggest names.
        terms = {w.removesuffix("s") for w in normalized(topic).split() if w not in ("the", "a", "my")}
        candidates = sorted({key for label, keys in _names().items()
                             if terms and terms <= {w.removesuffix("s") for w in label.split()}
                             for key in keys})
    if not candidates:
        return "Try a shorter topic, like “Show me demos for images”, or ask for a tool number."
    suggestions = []
    for key in candidates:
        tool = OPERATIONS[key]
        reason = unavailable(tool) or example_requirement(tool)
        if reason:
            if len(candidates) == 1:
                return f"{key} · {_rows()[key]['capability']}. {reason}"
            continue
        labels = (*tool.aliases, _rows()[key]["capability"])
        label = next((normalized(n) for n in labels if _names()[normalized(n)] == {key}), key)
        suggestions.append(f"“Demo of {label}” ({key})")
        if len(suggestions) == 3:
            break
    if not suggestions:
        return "These examples need additional inputs or software. Try “Find tools for images” for details."
    return "For a sample, say " + " or ".join(suggestions) + ". Review the plan before running it."


def prepare(text, body):
    """Return a closed recipe, or None to let another local parser handle the request."""
    words = _PREFIX.sub("", text.strip()).strip()
    names = []
    files = attachments(body["input_files"]) if "input_files" in body else []
    names = [entry["name"] for entry in files]
    args = body.get("arguments")
    if "arguments" in body and (type(args) is not dict or not args or len(json.dumps(args, allow_nan=False)) > MAX_SETTINGS):
        raise ActionError("Supply a small object with the settings for one operation.")
    example = bool(_EXAMPLE.match(words))
    query = _EXAMPLE.sub("", words, count=1).strip().rstrip("?!.")
    if example:
        query = without_aside(query)
    head, sep, tail = query.partition(":")
    key = _demo_name(head.strip()) if example else _key(head.strip())
    if (not key and re.search(r"\b(?:do not|don['’]t|never|cancel|stop|undo)\b",
                              command_only(words).partition(":")[0], re.I)):
        if files or args or example or explicit_operation(text):
            raise ActionError("Nothing was submitted. Describe one action to perform on the inputs.")
        return None
    if example:
        if files or args or sep:
            raise ActionError("Examples use isolated sample inputs. Remove personal files and settings first.")
        if not key:
            raise ActionError("Name one installed tool or a HIVE number for the example.")
    elif key and sep and tail.lstrip().startswith("{"):
        if args:
            raise ActionError("Provide settings only once.")
        from .f17_http import parse_strict_json
        try:
            args = parse_strict_json(tail.strip().encode("utf-8"))
        except ValueError:
            raise ActionError("Check the named settings after the tool name.") from None
        if type(args) is not dict or not args:
            raise ActionError("Provide a settings object.")
    elif sep and tail.lstrip().startswith("{"):
        raise ActionError("Name the HIVE tool for these settings, or use its number.")
    elif args is None:
        check_single_action(words)
        # A named action can itself provide the verb. Strip only a literal ID.
        original_tail = words.partition(":")[2].strip()
        request = _PREFIX.sub("", original_tail).strip() if key and sep and _ID.search(head) else words
        if key in ("HIVE-414", "HIVE-416") and files and (not sep or not original_tail):
            request = OPERATIONS[key].aliases[0]
        choice = _plain_request(request, names)
        if not choice and key and sep and request != original_tail:
            choice = _plain_request(original_tail, names)
        if choice:
            number, args = choice
            if key and key != f"HIVE-{number:03d}":
                raise ActionError("The requested action differs from the selected tool. Choose one tool.")
            key = f"HIVE-{number:03d}"
    if not key:
        if files or args:
            raise ActionError("Name an installed tool and the action to perform on these inputs.")
        return None
    if key in ("HIVE-018", "HIVE-053", "HIVE-076", "HIVE-407", "HIVE-666", "HIVE-667", "HIVE-670", "HIVE-716", "HIVE-717", "HIVE-718", "HIVE-719") and files:
        if key == "HIVE-018" or screen_input(words, names, args):
            if not args or args.get("capture_consent") is not True:
                if body.get("arguments") is not None or (sep and tail.lstrip().startswith("{")) or not args:
                    raise ActionError("Confirm permission to read this screen capture before continuing.")
                capture_grant(words)
                args = dict(args, capture_consent=True)
                if key == "HIVE-407" and "question" in args:
                    args["question"] = capture_grant(args["question"])
    return _operation(key, example, args, files)


def _operation(key, example, args, files):
    if key not in OPERATIONS:
        flag = _rows().get(key, {}).get("review_flag", "")
        if flag.startswith("NOT READY:"):
            raise ActionError(f"{key} is not ready:{flag.partition(':')[2]}")
        raise ActionError("That operation is unavailable in this installation.")
    if reason := unavailable(OPERATIONS[key]):
        raise RequestHint(f"{key} is unavailable. {reason}")
    if example and (requirement := example_requirement(OPERATIONS[key])):
        raise ActionError(f"{key} example is unavailable. {requirement}")
    if key in ("HIVE-332", "HIVE-408") and files and (args or {}).get("consent") is not True:
        raise ActionError("Confirm consent before transcribing a selected recording.")
    if key in ("HIVE-663", "HIVE-665") and not example and (args or {}).get("consent") is not True:
        raise ActionError("Confirm consent before analyzing a selected recording.")
    row = _rows()[key]
    if not args and not example:
        if requirement := example_requirement(OPERATIONS[key]):
            raise ActionError(f"{key} needs {row['input']}. {requirement}")
        raise ActionError(f"{key} needs {row['input']}. Supply the inputs or ask for an example of {key}.")
    return {"version": 1, "action": "operation", "params": {
        "key": key, "example": example, "arguments": args, "files": files,
    }}


def describe(p):
    tool = get_tool(p["key"])
    caption = _rows()[tool.id]["capability"]
    kind = "Isolated example" if p["example"] else "Local job"
    if p["files"]:
        kind += f" with {len(p['files'])} selected file(s)"
    parts = [kind, tool.id, caption]
    if tool.scope == "bounded":
        parts.append("Limited scope")
    # Never display free text, filenames, prompt excerpts or untrusted field values here.
    args = p["arguments"] or {}
    if tool.number == 231 and args.get("check") == "linux-isolation":
        parts.append("Check Linux process isolation and read-only mount flags. No WSL session.")
    if args.get("capture_consent") is True:
        parts.append("Screen capture permission confirmed")
    if tool.number == 242:
        size = args.get("size")
        if type(size) is list and len(size) == 2 and all(type(v) is int and 0 < v <= 8192 for v in size):
            parts.append(f"{size[0]} × {size[1]} px")
        if type(args.get("long_edge")) is int and 0 < args["long_edge"] <= 8192:
            parts.append(f"Long edge {args['long_edge']} px")
        if type(args.get("rotate")) is int and args["rotate"] in (-270, -180, -90, 90, 180, 270):
            turn = args["rotate"]
            parts.append(f"{abs(turn)}° " + ("clockwise" if turn < 0 else "counterclockwise"))
    if tool.number == 243 and args.get("format") in ("png", "jpeg", "webp"):
        parts.append(args["format"].upper())
    if tool.number == 249 and type(args.get("scale")) is int and args["scale"] in (2, 3, 4):
        parts.append(f"Scale {args['scale']}×")
    if tool.limits:
        parts.append(tool.limits)
    return " · ".join(parts)


def run(params, out, stop):
    tool = get_tool(params["key"])
    with tempfile.TemporaryDirectory(prefix="inputs-", suffix="-", dir=out) as tmp:
        root = Path(tmp)
        try:
            for entry in params["files"]:
                stopped(stop)
                path = confined(root, entry["name"], must_exist=False)
                with path.open("xb") as stream:
                    stream.write(base64.b64decode(entry["b64"], validate=True))
            data = tool.example(root) if params["example"] else params["arguments"]
            if not params["example"] and tool.number in (18, 53, 76, 407, 666, 667, 670, 716, 717, 718, 719):
                require_capture(data, [e["name"] for e in params["files"]])
            if not params["example"] and tool.number in (28, 40, 86):
                from scaffold.capabilities.file_pair_language import bind
                data = bind(tool.number, data, root, [e["name"] for e in params["files"]], stop)
            receipt = execute(tool, data, root, check=stop)
            return deliver(receipt, root, out, check=stop)
        except RecoveryRequired:
            raise
        except Blocked as e:
            raise ActionBlocked(str(e)) from None
        except CheckFailed:
            raise ActionError("The tool could not verify its output. No file was saved.") from None
        except InterruptedError:
            raise
        except FileNotFoundError:
            raise ActionError(f"{tool.id} needs a selected file or a local program that is unavailable.") from None
        except OSError:
            raise ActionError(f"{tool.id} could not access local storage or its installed components.") from None
        except (ValueError, KeyError, TypeError):
            raise ActionError(f"Check the inputs for {tool.id}. It requires {_rows()[tool.id]['input']}.") from None
