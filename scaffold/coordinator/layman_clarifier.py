"""Unified layman's-terms clarifier and zero-unwanted-action gate for Trollie.

Every software capability on this PC (HIVE-001..720, creator engines, desktop apps,
and OS controls) is searchable in plain English. Ambiguous, broad, destructive, or
underspecified requests always return structured clarification options instead of
guessing or executing anything. Resolving clarification never executes an action:
it only produces a clarified draft for the normal T2 plan-review and A9 confirmation.
"""
from __future__ import annotations

import functools
import hashlib
import hmac
import re
import unicodedata
from typing import Any

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_MAX_CANDIDATES = 6
_MAX_PROMPT_LEN = 512
_MAX_LABEL_LEN = 120
_MAX_SUMMARY_LEN = 240
_MAX_QUESTION_LEN = 360
_MAX_ID_LEN = 64
_MAX_CATEGORY_LEN = 40
_MAX_MISSING_LEN = 8
_CONTROL_OR_BIDI = re.compile(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]")
_DRAFT_ID_RE = re.compile(r"^[a-f0-9]{16,32}$")
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")

_ADDRESS_PREFIX = re.compile(
    r"^(?:(?:hey|yo|hi|hello|ok(?:ay)?)[\s,!]+)?"
    r"(?:(?:trollie|troll os|troy|tee|genie|hexgenie|hive(?![- ]*\d))\b[\s,!.:-]*)?"
    r"(?:(?:could|can|would|will) you\s+)?(?:please\s+)?",
    re.I,
)

# Standalone or leading hesitation/cancellation/negation cues.
_ABORT_EXACT = re.compile(
    r"^(?:no|nope|nah|cancel|stop|halt|wait|hold on|never ?mind|forget it|"
    r"actually no|not that|stop that|don['’]?t do that|do not do that|"
    r"don['’]?t do anything|nothing|skip it|back out)[.!?]*$",
    re.I,
)
_ABORT_LEAD = re.compile(
    r"^(?:wait|hold on|never ?mind|cancel(?: that| it)?|actually,? no|not that|"
    r"no(?:\s*,|\s+thanks\b)|"
    r"don['’]?t|do not|never|stop(?!\s+(?:motion|watch|frame)))"
    r"(?:\b|,|\s)",
    re.I,
)
def _normalize_unicode(text: str) -> str:
    # Normalize compatibility forms, apostrophes, and every Unicode dash/slash to spaces.
    s = unicodedata.normalize("NFKC", str(text or ""))
    s = re.sub(r"[\u2018\u2019\u02bc\uff07]", "'", s)
    return "".join(" " if (unicodedata.category(ch) == "Pd" or ch in "/\u2212") else ch for ch in s)


def _normalize_negation_text(text: str) -> str:
    return _normalize_unicode(text)


_NEGATION_RE = re.compile(
    r"\b(?:no|nope|nah|not|nor|none|never|nothing|nobody|neither|"
    r"don['’]?t|doesn['’]?t|didn['’]?t|won['’]?t|wouldn['’]?t|can['’]?t|cannot|"
    r"couldn['’]?t|shouldn['’]?t|isn['’]?t|aren['’]?t|wasn['’]?t|weren['’]?t|ain['’]?t|"
    r"haven['’]?t|hasn['’]?t|hadn['’]?t|mustn['’]?t|needn['’]?t|mightn['’]?t|"
    r"do not|did not|does not|would not|will not|should not|could not|"
    r"have not|has not|had not|must not|need not|"
    r"except(?: for)?|apart from|aside from|save for|barring|minus|"
    r"without|besides|exclud(?:e|es|ing|ed)|reject(?:s|ing|ed)?|skip(?:s|ping|ped)?|wrong|"
    r"forget(?:s|ting)?|forgot(?:ten)?|never ?mind|scratch that|"
    r"off the table|out of the question|out of bounds|not an option|no go|"
    r"disregard(?:s|ing|ed)?|set aside|put aside|toss(?:es|ing|ed)?(?: aside| out)?|"
    r"throw(?:s|ing)? (?:out|away)|threw (?:out|away)|bin(?:s|ning|ned)?|trash(?:es|ing|ed)?|"
    r"avoid(?:s|ing|ed)?|omit(?:s|ting|ted)?|ignor(?:e|es|ing|ed)|pass(?:es|ing|ed)? on|"
    r"stay(?:s|ing|ed)? away|keep(?:s|ing)? away|kept away|steer(?:s|ing|ed)? clear|"
    r"leave(?:s)? out|leaving out|left out|rule(?:s)? out|ruling out|ruled out|"
    r"keep(?:s)? out|keeping out|kept out|cross(?:es|ing|ed)? (?:out|off)|count(?:s|ing|ed)? out|opt(?:s|ed|ing)? out|"
    r"strike out|striking out|struck out|"
    r"drop(?:s|ping|ped)?|discard(?:s|ing|ed)?|ditch(?:es|ing|ed)?|nix(?:es|ing|ed)?|veto(?:es|ing|ed)?|"
    r"refus(?:e|es|ing|ed)|declin(?:e|es|ing|ed)|dismiss(?:es|ing|ed)?|eliminat(?:e|es|ing|ed)|"
    r"forbid(?:s|ding|den)?|scratch(?:es|ing|ed)?|cancel(?:s|ling|led|ing|ed)?|against|"
    r"(?:leave|leaves|leaving|left|rule|rules|ruling|ruled|count|counts|counting|counted|keep|keeps|keeping|kept|cut|cuts|cutting|cross|crosses|crossing|crossed|take|takes|taking|took|strike|strikes|striking|struck|knock|knocks|knocking|knocked|scratch|scratches|scratching|scratched)\s+(?:\S+\s+){1,24}(?:out|off)|"
    r"hold off|not yet|undecided|anything else|something else|not sure|"
    r"other than|instead of|rather than|rather not|anything but|everything but)\b",
    re.I,
)

# High-impact verbs that must always clarify target + scope before planning.
_DESTRUCTIVE_RE = re.compile(
    r"\b(?:delete|remove|erase|wipe|destroy|purge|clean ?up|declutter|clear out|"
    r"overwrite|replace all|reset|format|uninstall|publish|post|upload|send|email|"
    r"message|install|upgrade|change my settings|tweak settings|fix everything)\b",
    re.I,
)

# Broad / vague phrases that should always ask the user what they mean.
_BROAD_RE = re.compile(
    r"^(?:fix (?:it|this|that|the (?:audio|sound|video|photo|picture|image|file|pc|computer|app|mic|camera|stuff|things?))|"
    r"make (?:it|this|that|things?) (?:(?:look|sound|feel|work|run)\s+)?(?:better|good|nicer|prettier|cleaner|faster|louder|quieter|smaller|bigger)|"
    r"clean ?up (?:my )?(?:files?|stuff|folders?|pc|computer|downloads|desktop|photos?|videos?|everything|old stuff)|"
    r"delete (?:my |the )?(?:old |extra |unused |bad |junk )?(?:files?|stuff|folders?|photos?|videos?|apps?|everything)|"
    r"open (?:my )?(?:stuff|things?|app|file|project|settings?)|"
    r"edit (?:it|this|that|my (?:file|photo|video|audio|doc(?:ument)?|project))|"
    r"do (?:it|that|something|my work)|"
    r"update (?:my )?(?:stuff|settings?|apps?|everything)|"
    r"help(?: me)? with (?:my )?(?:files?|audio|video|photos?|pc|computer|controller|gestures?))$"
    ,
    re.I,
)

_ORDINAL_WORDS = {
    "1": 1, "one": 1, "first": 1, "1st": 1, "option 1": 1, "number 1": 1, "number one": 1, "the first": 1, "the first one": 1,
    "2": 2, "two": 2, "second": 2, "2nd": 2, "option 2": 2, "number 2": 2, "number two": 2, "the second": 2, "the second one": 2,
    "3": 3, "three": 3, "third": 3, "3rd": 3, "option 3": 3, "number 3": 3, "number three": 3, "the third": 3, "the third one": 3,
    "4": 4, "four": 4, "fourth": 4, "4th": 4, "option 4": 4, "number 4": 4, "number four": 4, "the fourth": 4, "the fourth one": 4,
    "5": 5, "five": 5, "fifth": 5, "5th": 5, "option 5": 5, "number 5": 5, "number five": 5, "the fifth": 5, "the fifth one": 5,
    "6": 6, "six": 6, "sixth": 6, "6th": 6, "option 6": 6, "number 6": 6, "number six": 6, "the sixth": 6, "the sixth one": 6,
}

_STOP_TOKENS = frozenset({
    "a", "an", "the", "my", "our", "your", "this", "that", "these", "those", "it",
    "to", "for", "of", "in", "on", "with", "at", "by", "from", "and", "or", "is", "are",
    "be", "do", "me", "please", "want", "like", "need", "help", "can", "could", "would",
    "make", "get", "some", "something", "stuff", "things", "old", "new", "just", "now",
})

# Plain-English synonyms -> canonical capability search terms.
_SYNONYMS: dict[str, tuple[str, ...]] = {
    "shrink": ("resize", "compress", "smaller", "scale"),
    "smaller": ("resize", "compress", "scale"),
    "bigger": ("upscale", "enlarge", "scale", "resize"),
    "compress": ("compress", "shrink", "optimize"),
    "photo": ("image", "picture", "photo"),
    "pic": ("image", "picture", "photo"),
    "picture": ("image", "picture", "photo"),
    "image": ("image", "picture", "photo"),
    "louder": ("audio", "volume", "gain", "normalize", "loudness"),
    "quieter": ("audio", "volume", "gain", "quiet"),
    "noise": ("audio", "denoise", "clean", "speech"),
    "sound": ("audio", "sound", "music", "voice"),
    "audio": ("audio", "sound", "music", "voice"),
    "voice": ("voice", "speech", "narration", "transcribe", "dictate"),
    "cut": ("trim", "clip", "split", "video"),
    "trim": ("trim", "clip", "cut", "video"),
    "clip": ("video", "clip", "trim", "film"),
    "movie": ("video", "film", "animation"),
    "video": ("video", "film", "clip", "obs"),
    "song": ("music", "audio", "instrumental", "track"),
    "beat": ("music", "bpm", "instrumental", "loop"),
    "track": ("music", "audio", "track"),
    "3d": ("3d", "mesh", "model", "sculta", "rose"),
    "sculpt": ("3d", "sculta", "model", "mesh"),
    "model": ("3d", "model", "mesh", "scout"),
    "draw": ("illustration", "2d", "sketch", "rose", "png"),
    "sketch": ("illustration", "2d", "draw", "rose"),
    "poster": ("illustration", "image", "pdf", "design"),
    "scan": ("ocr", "tesseract", "table", "read", "pdf"),
    "table": ("table", "csv", "spreadsheet", "reader"),
    "read": ("ocr", "read", "pdf", "summarize", "table"),
    "record": ("obs", "record", "capture", "video"),
    "stream": ("obs", "stream", "broadcast", "scene"),
    "controller": ("xbox", "gamepad", "paddle", "controller", "input", "gesture"),
    "xbox": ("xbox", "gamepad", "paddle", "controller", "input"),
    "paddle": ("xbox", "gamepad", "paddle", "controller", "input"),
    "gamepad": ("xbox", "gamepad", "paddle", "controller", "input"),
    "gesture": ("gesture", "hand", "camera", "lab", "input"),
    "gestures": ("gesture", "hand", "camera", "lab", "input"),
    "hand": ("gesture", "hand", "camera", "lab"),
    "files": ("file", "folder", "backup", "windows", "cleanup"),
    "file": ("file", "folder", "document", "pdf"),
    "clean": ("cleanup", "duplicate", "file", "organize", "audio"),
    "fix": ("repair", "audio", "image", "video", "file", "check"),
    "delete": ("delete", "remove", "uninstall", "cleanup"),
    "remove": ("remove", "uninstall", "delete", "cleanup"),
    "settings": ("settings", "controller", "offline", "safety", "tuning"),
    "offline": ("offline", "network", "privacy"),
    "backup": ("backup", "restore", "safety"),
    "install": ("install", "app", "model", "scout"),
    "uninstall": ("uninstall", "remove", "app"),
    "app": ("app", "apps", "open", "launch"),
    "game": ("game", "sandbox", "haunt", "play"),
    "sandbox": ("sandbox", "box", "world", "game"),
    "haunt": ("haunt", "companion", "game"),
}

_DESKTOP_ENTRIES: tuple[dict[str, Any], ...] = (
    {
        "id": "desktop:apps",
        "label": "Browse installed apps",
        "category": "desktop",
        "summary": "Open the Apps picker to launch or review installed software.",
        "canonical_prompt": "Open apps",
        "desktop_picker_query": "",
        "keywords": ("app", "apps", "open", "launch", "program", "software"),
        "needs_file": False,
        "destructive": False,
    },
    {
        "id": "desktop:gesture-lab",
        "label": "Open Gesture Lab",
        "category": "input",
        "summary": "Practice and test camera hand gestures before enabling manual gesture editing.",
        "canonical_prompt": "Open Gesture Lab",
        "desktop_picker_query": "Gesture Lab",
        "keywords": ("gesture", "hand", "camera", "lab", "sign", "controller", "input", "edit"),
        "needs_file": False,
        "destructive": False,
    },
    {
        "id": "desktop:controller-settings",
        "label": "Open controller & input settings",
        "category": "input",
        "summary": "Review Xbox controller with 4 back paddles (P1-P4) and hand gesture bindings.",
        "canonical_prompt": "Open controller settings",
        "desktop_picker_query": "Settings",
        "keywords": ("xbox", "controller", "gamepad", "paddle", "input", "settings", "button", "remap"),
        "needs_file": False,
        "destructive": False,
    },
    {
        "id": "desktop:sandbox",
        "label": "Open Troll OS Sandbox (Box World)",
        "category": "game",
        "summary": "Launch the 3D Sandbox / Box World environment.",
        "canonical_prompt": "Open Sandbox",
        "desktop_picker_query": "Troll OS Sandbox",
        "keywords": ("sandbox", "box", "world", "3d", "game", "play"),
        "needs_file": False,
        "destructive": False,
    },
    {
        "id": "desktop:haunt",
        "label": "Open HAUNT Companion",
        "category": "game",
        "summary": "Open the HAUNT Companion entry in Apps.",
        "canonical_prompt": "Open HAUNT",
        "desktop_picker_query": "HAUNT Companion",
        "keywords": ("haunt", "companion", "horror", "game"),
        "needs_file": False,
        "destructive": False,
    },
    {
        "id": "desktop:windows-files",
        "label": "Browse Windows files (read-only)",
        "category": "files",
        "summary": "Show Windows drives read-only so you can choose files to copy into Troll OS.",
        "canonical_prompt": "Show my Windows files",
        "keywords": ("windows", "drive", "disk", "file", "files", "folder", "copy"),
        "needs_file": False,
        "destructive": False,
    },
    {
        "id": "desktop:obs-import",
        "label": "Import OBS scenes from Windows",
        "category": "video",
        "summary": "Preview bringing OBS recording and streaming scenes over from Windows.",
        "canonical_prompt": "Import my OBS scenes",
        "keywords": ("obs", "record", "stream", "scene", "video", "broadcast"),
        "needs_file": False,
        "destructive": False,
    },
    {
        "id": "desktop:offline-switch",
        "label": "Check Offline Switch status",
        "category": "safety",
        "summary": "Check whether Troll OS is currently online or offline.",
        "canonical_prompt": "Am I offline",
        "keywords": ("offline", "online", "network", "internet", "privacy", "settings"),
        "needs_file": False,
        "destructive": False,
    },
    {
        "id": "desktop:model-scout",
        "label": "Ask Model Scout for model status",
        "category": "models",
        "summary": "Review models available for local tasks. Nothing downloads without your password and yes.",
        "canonical_prompt": "What models can I use?",
        "keywords": ("model", "models", "scout", "download", "ai", "install"),
        "needs_file": False,
        "destructive": False,
    },
    {
        "id": "desktop:self-tuning",
        "label": "Review self-tuning status",
        "category": "settings",
        "summary": "Read what Troll OS has tuned or roll back the last tuning change.",
        "canonical_prompt": "What have you tuned",
        "keywords": ("tune", "tuning", "speed", "faster", "settings", "rollback", "reset"),
        "needs_file": False,
        "destructive": False,
    },
    {
        "id": "desktop:backup-safety",
        "label": "Check backup & safety status",
        "category": "safety",
        "summary": "Open Safety to review STOP status, backups, and recovery options.",
        "canonical_prompt": "Open settings",
        "desktop_picker_query": "Settings",
        "keywords": ("backup", "restore", "safety", "stop", "recovery", "reset", "settings"),
        "needs_file": False,
        "destructive": False,
    },
    {
        "id": "desktop:uninstall-app",
        "label": "Review removing an installed app",
        "category": "desktop",
        "summary": "Choose a specific app in Apps before anything is uninstalled (your files stay).",
        "canonical_prompt": "Open apps",
        "desktop_picker_query": "",
        "keywords": ("delete", "remove", "uninstall", "app", "software", "cleanup"),
        "needs_file": False,
        "destructive": True,
    },
)

_STUDIO_ENTRIES: tuple[dict[str, Any], ...] = (
    {
        "id": "studio:rose-3d",
        "label": "Create a 3D model (GLB)",
        "category": "3d",
        "summary": "Generate a local 3D rose model and export a GLB after review.",
        "canonical_prompt": "Make a 3D blue rose with 21 petals",
        "keywords": ("3d", "model", "glb", "sculpt", "rose", "mesh"),
        "needs_file": False,
        "destructive": False,
    },
    {
        "id": "studio:sculta",
        "label": "Model a CAD part with Sculta",
        "category": "3d",
        "summary": "Design a parametric 3D part from exact millimeter dimensions.",
        "canonical_prompt": "Make a blue 120 by 80 by 8 mm mounting plate with four 6 mm holes",
        "keywords": ("3d", "part", "cad", "sculta", "plate", "model", "sculpt"),
        "needs_file": False,
        "destructive": False,
    },
    {
        "id": "studio:illustration",
        "label": "Draw a 2D illustration (PNG)",
        "category": "image",
        "summary": "Render a 2D illustration on this device after you confirm the details.",
        "canonical_prompt": "Draw a 2D coral rose with 18 petals",
        "keywords": ("draw", "sketch", "illustration", "poster", "2d", "image", "picture", "png"),
        "needs_file": False,
        "destructive": False,
    },
    {
        "id": "studio:film",
        "label": "Render a short video film (MP4)",
        "category": "video",
        "summary": "Create a short animated video clip locally with FFmpeg.",
        "canonical_prompt": "Make a 5 second movie of a gold rose",
        "keywords": ("video", "film", "movie", "clip", "animate", "mp4"),
        "needs_file": False,
        "destructive": False,
    },
    {
        "id": "studio:music",
        "label": "Compose an instrumental loop (WAV)",
        "category": "audio",
        "summary": "Generate an original instrumental track at your chosen mood, BPM, and length.",
        "canonical_prompt": "Create a dreamy instrumental loop at 88 BPM for 12 seconds",
        "keywords": ("music", "song", "beat", "track", "audio", "loop", "instrumental", "sound"),
        "needs_file": False,
        "destructive": False,
    },
    {
        "id": "studio:game",
        "label": "Build a playable browser game",
        "category": "game",
        "summary": "Build an offline browser game preview after confirming theme details.",
        "canonical_prompt": "Build a game about a purple rose",
        "keywords": ("game", "build", "play", "browser", "interactive"),
        "needs_file": False,
        "destructive": False,
    },
    {
        "id": "studio:pdf",
        "label": "Create a PDF document",
        "category": "document",
        "summary": "Turn supplied text into a clean local PDF document.",
        "canonical_prompt": "Make a PDF called Notes:",
        "keywords": ("pdf", "document", "write", "report", "notes", "file"),
        "needs_file": False,
        "destructive": False,
    },
    {
        "id": "studio:summarize",
        "label": "Summarize supplied text",
        "category": "document",
        "summary": "Summarize notes you paste or attach, with sentence references.",
        "canonical_prompt": "Summarize this note:",
        "keywords": ("summarize", "summary", "gist", "read", "notes", "text", "document"),
        "needs_file": False,
        "destructive": False,
    },
)


def _clean_plain(value: Any, max_len: int, field: str) -> str:
    if not isinstance(value, str) or _CONTROL_OR_BIDI.search(value):
        raise ValueError(f"Invalid {field}")
    text = " ".join(value.split())
    if len(text) > max_len:
        raise ValueError(f"{field} exceeds maximum length")
    return text


def _raw_tokens(text: str) -> set[str]:
    base = [w.removesuffix("s") if len(w) > 3 else w for w in re.findall(r"[a-z0-9]+", text.casefold())]
    return {word for word in base if word not in _STOP_TOKENS}


def _tokens(text: str) -> set[str]:
    expanded: set[str] = set()
    for word in _raw_tokens(text):
        expanded.add(word)
        for syn in _SYNONYMS.get(word, ()):
            expanded.add(syn.removesuffix("s") if len(syn) > 3 else syn)
    return expanded


def _strip_prefix(text: str) -> str:
    return _ADDRESS_PREFIX.sub("", " ".join(text.split()), count=1).strip()


def _draft_id(round_num: int, candidate_ids: list[str]) -> str:
    raw = (f"r{round_num}::" + "|".join(candidate_ids)).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


def sign_draft_id(secret: bytes, profile_id: str, generation: Any, round_num: int, candidate_ids: list[str]) -> str:
    """Bind a clarification draft to the router secret, profile, STOP/profile generation, round, and candidate IDs."""
    payload = f"{profile_id}|{generation!r}|r{round_num}|{'|'.join(candidate_ids)}".encode("utf-8")
    return hmac.new(secret, payload, hashlib.sha256).hexdigest()[:24]


def _make_draft_id(round_num: int, candidate_ids: list[str], binding: tuple[bytes, str, Any] | None) -> str:
    if binding is not None:
        secret, profile_id, generation = binding
        return sign_draft_id(secret, profile_id, generation, round_num, candidate_ids)
    return _draft_id(round_num, candidate_ids)


@functools.lru_cache(maxsize=1)
def unified_catalog() -> tuple[dict[str, Any], ...]:
    """Read-only index across HIVE-001..720, creator engines/studios, and desktop actions."""
    items: list[dict[str, Any]] = [*_DESKTOP_ENTRIES, *_STUDIO_ENTRIES]

    try:
        from scaffold.coordinator.engine_intent import _NAMES as ENGINE_NAMES
        from scaffold.gateway import creator

        for eng_id, _pattern in sorted(ENGINE_NAMES.items()):
            info = creator.ENGINES.get(eng_id)
            if not info:
                continue
            kind, label, action = info
            kw = _raw_tokens(f"{eng_id} {kind} {label} {action}")
            items.append({
                "id": f"engine:{eng_id}",
                "label": label[:_MAX_LABEL_LEN],
                "category": str(kind)[:_MAX_CATEGORY_LEN],
                "summary": str(action)[:_MAX_SUMMARY_LEN],
                "canonical_prompt": f"Use {label} to {str(action).lower()}"[:_MAX_PROMPT_LEN],
                "keywords": tuple(sorted(kw)),
                "needs_file": kind in ("ocr", "3d", "rerank"),
                "destructive": False,
            })
    except Exception:
        pass

    try:
        from scaffold.adapters_factory.catalog_registry import load_catalog_rows
        from scaffold.capabilities.operations import OPERATIONS

        for row in load_catalog_rows():
            hive_id = row.get("id", "")
            if not _SAFE_ID_RE.fullmatch(hive_id):
                continue
            cap = str(row.get("capability") or hive_id).strip()
            family = str(row.get("family") or "tool").strip().lower()
            op = OPERATIONS.get(hive_id)
            aliases = " ".join(op.aliases) if op is not None else ""
            raw_input = str(row.get("input") or "").lower()
            needs_file = any(tok in raw_input for tok in ("image", "photo", "pdf", "audio", "video", "file", "recording", "mesh", "csv"))
            destructive = any(tok in cap.lower() for tok in ("delete", "remove", "wipe", "overwrite", "reset", "purge", "uninstall"))
            items.append({
                "id": hive_id,
                "label": f"{hive_id} · {cap}"[:_MAX_LABEL_LEN],
                "category": family[:_MAX_CATEGORY_LEN] or "tool",
                "summary": (cap + (f" (needs: {raw_input[:80]})" if raw_input else ""))[:_MAX_SUMMARY_LEN],
                "canonical_prompt": f"Run an example of {hive_id}" if op is not None else f"How do I use {hive_id}?",
                "keywords": tuple(sorted(_raw_tokens(f"{hive_id} {cap} {family} {aliases}"))),
                "needs_file": needs_file,
                "destructive": destructive,
            })
    except Exception:
        pass

    return tuple(items)


@functools.lru_cache(maxsize=1)
def catalog_by_id() -> dict[str, dict[str, Any]]:
    """Read-only lookup table from trusted capability ID to catalog entry."""
    return {entry["id"]: entry for entry in unified_catalog()}


def sanitize_clarification_context(
    raw: Any,
    *,
    binding: tuple[bytes, str, Any] | None = None,
) -> dict[str, Any]:
    """Strictly validate bounded, P0-safe clarification state and reconstruct trusted candidates."""
    if not isinstance(raw, dict):
        raise ValueError("clarification_context must be an object")
    allowed_top = {"draft_id", "candidates", "round"}
    if not set(raw).issubset(allowed_top):
        raise ValueError("Unsupported fields in clarification_context")
    draft_id = _clean_plain(raw.get("draft_id", ""), 32, "draft_id")
    if not _DRAFT_ID_RE.fullmatch(draft_id):
        raise ValueError("Invalid clarification draft_id")
    round_num = raw.get("round", 1)
    if type(round_num) is not int or not 1 <= round_num <= 5:
        raise ValueError("Invalid clarification round")
    raw_cands = raw.get("candidates")
    if not isinstance(raw_cands, list) or not 1 <= len(raw_cands) <= _MAX_CANDIDATES:
        raise ValueError("clarification candidates must contain 1 to 6 items")
    by_id = catalog_by_id()
    cleaned: list[dict[str, Any]] = []
    allowed_cand = {"index", "id", "label", "category", "summary", "canonical_prompt"}
    candidate_ids: list[str] = []
    for expected_idx, entry in enumerate(raw_cands, start=1):
        if not isinstance(entry, dict) or not set(entry).issubset(allowed_cand):
            raise ValueError("Invalid clarification candidate")
        idx = entry.get("index", expected_idx)
        if type(idx) is not int or idx != expected_idx:
            raise ValueError("Clarification candidate indices must be sequential from 1")
        cid = _clean_plain(entry.get("id", ""), _MAX_ID_LEN, "candidate.id")
        if not _SAFE_ID_RE.fullmatch(cid):
            raise ValueError("Invalid clarification candidate id")
        # Validate syntactic safety of client fields even though trusted values are reconstructed below.
        _clean_plain(entry.get("label", ""), _MAX_LABEL_LEN, "candidate.label")
        _clean_plain(entry.get("category", "general"), _MAX_CATEGORY_LEN, "candidate.category")
        _clean_plain(entry.get("summary", ""), _MAX_SUMMARY_LEN, "candidate.summary")
        _clean_plain(entry.get("canonical_prompt", ""), _MAX_PROMPT_LEN, "candidate.canonical_prompt")
        trusted = by_id.get(cid)
        if trusted is None:
            raise ValueError("Unknown clarification candidate id")
        candidate_ids.append(cid)
        cleaned.append({
            "index": idx,
            "id": trusted["id"],
            "label": trusted["label"],
            "category": trusted["category"],
            "summary": trusted["summary"],
            "canonical_prompt": trusted["canonical_prompt"],
        })
    if binding is not None:
        secret, profile_id, generation = binding
        expected_id = sign_draft_id(secret, profile_id, generation, round_num, candidate_ids)
        if not hmac.compare_digest(draft_id, expected_id):
            raise ValueError("Clarification expired or does not match this session. Ask again.")
    return {
        "draft_id": draft_id,
        "round": round_num,
        "candidates": cleaned,
    }


def _score_catalog(text: str, *, destructive_only: bool = False) -> list[dict[str, Any]]:
    raw_q = _raw_tokens(text)
    if not raw_q:
        return []
    exp_q = _tokens(text)
    syn_q = exp_q - raw_q
    scored: list[tuple[float, dict[str, Any]]] = []
    for entry in unified_catalog():
        kw = set(entry["keywords"])
        raw_hit = raw_q & kw
        syn_hit = syn_q & kw
        if not raw_hit and not syn_hit:
            continue
        score = 2.0 * len(raw_hit) + 0.6 * min(3, len(syn_hit))
        # Favor desktop/studio entries for everyday phrasing and exact category hits.
        cat = entry["category"].lower()
        if cat in raw_q:
            score += 0.8
        elif cat in syn_q:
            score += 0.4
        if entry["id"].startswith(("desktop:", "studio:")):
            score += 1.5
        if destructive_only and entry["destructive"]:
            score += 1.0
        # Slight penalty for long catalog rows that matched only one weak token.
        score -= min(0.3, len(kw) * 0.005)
        scored.append((score, entry))
    scored.sort(
        key=lambda pair: (
            -pair[0],
            0 if pair[1]["id"].startswith(("desktop:", "studio:")) else (1 if pair[1]["id"].startswith("engine:") else 2),
            pair[1]["id"],
        )
    )
    out: list[dict[str, Any]] = []
    seen_labels: set[str] = set()
    for _score, entry in scored:
        key = entry["label"].casefold()
        if key in seen_labels:
            continue
        seen_labels.add(key)
        out.append(entry)
        if len(out) >= 4:
            break
    return out


def _build_clarification(
    entries: list[dict[str, Any]],
    *,
    destructive: bool = False,
    missing_fields: list[str] | None = None,
    round_num: int = 1,
    question_override: str | None = None,
    binding: tuple[bytes, str, Any] | None = None,
) -> dict[str, Any]:
    candidates = [
        {
            "index": i,
            "id": e["id"],
            "label": e["label"],
            "category": e["category"],
            "summary": e["summary"],
            "canonical_prompt": e["canonical_prompt"],
        }
        for i, e in enumerate(entries[:4], start=1)
    ]
    missing = list(missing_fields or [])
    if any(e.get("needs_file") for e in entries[:4]) and "file" not in missing:
        missing.append("file")
    if question_override:
        question = question_override
    elif destructive:
        question = "That could change or remove files, apps, or settings. Which exact option did you mean?"
    elif missing:
        question = "I want to make sure I pick the right tool before drafting a plan. Which option fits what you want?"
    else:
        question = "A few tools could match that. Which one did you mean?"
    lines = [question]
    for c in candidates:
        lines.append(f"{c['index']}. {c['label']} - {c['summary']}")
    lines.append("Say a number (or describe it in more detail), or say cancel. Nothing will run until you clarify and approve the plan.")
    bounded_round = min(round_num, 5)
    return {
        "action": "clarify",
        "why_line": "\n".join(lines),
        "clarification": {
            "draft_id": _make_draft_id(bounded_round, [c["id"] for c in candidates], binding),
            "round": bounded_round,
            "question": question[:_MAX_QUESTION_LEN],
            "candidates": candidates,
            "missing_fields": missing[:_MAX_MISSING_LEN],
            "can_answer_by_voice": True,
            "destructive_warning": bool(destructive),
        },
    }


def _fallback_choices(text: str, destructive: bool) -> list[dict[str, Any]]:
    matches = _score_catalog(text, destructive_only=destructive)
    if matches:
        return matches
    if destructive:
        return [e for e in _DESKTOP_ENTRIES if e["id"] in ("desktop:uninstall-app", "desktop:backup-safety", "desktop:windows-files")]
    return [e for e in (*_DESKTOP_ENTRIES[:3], *_STUDIO_ENTRIES[:1])]


def _is_abort(words: str) -> bool:
    if not words:
        return False
    return bool(_ABORT_EXACT.fullmatch(words) or _ABORT_LEAD.match(words))


def is_abort_request(text: str) -> bool:
    """True when plain user text is a standalone cancel/wait/negation phrase."""
    return _is_abort(_strip_prefix(str(text or "")).strip())


def _resolved_choice(chosen: dict[str, Any]) -> dict[str, Any]:
    trusted = catalog_by_id().get(chosen["id"], chosen)
    if "desktop_picker_query" in trusted:
        return {
            "action": "desktop_picker",
            "desktop_picker_query": trusted["desktop_picker_query"],
            "why_line": f"Opening the Apps picker for {trusted['label']}. Choose an app yourself to launch it.",
            "chosen": chosen,
        }
    return {"action": "resolved", "canonical_text": trusted["canonical_prompt"], "chosen": chosen}


_SELECT_FILLER_WORDS = frozenset({
    "open", "launch", "start", "run", "use", "pick", "choose", "select", "show", "go",
    "to", "the", "a", "an", "my", "this", "that", "one", "option", "choice", "please",
    "pls", "yes", "yeah", "yep", "ok", "okay", "sure", "do", "it", "me", "for", "i",
    "want", "need", "like", "just",
})


def _candidate_match_words(candidate: dict[str, Any]) -> set[str]:
    trusted = catalog_by_id().get(candidate["id"], candidate)
    parts = [str(candidate.get("label") or ""), str(candidate.get("category") or "")]
    kw = trusted.get("keywords") or ()
    if kw:
        parts.append(" ".join(str(k) for k in kw))
    words: set[str] = set()
    for w in re.findall(r"[a-z0-9]+", _normalize_unicode(" ".join(parts)).casefold()):
        if w in _STOP_TOKENS:
            continue
        words.add(w)
        if len(w) > 3:
            words.add(w.removesuffix("s"))
    return words


_ALLOWED_NON_ASCII = frozenset("\u2018\u2019\u02bc\uff07\u201c\u201d\u2026\u2212")


def _non_ascii_tokens(text: str) -> set[str]:
    out: set[str] = set()
    for src in (str(text or ""), _normalize_unicode(text)):
        for ch in src.casefold():
            if ord(ch) < 128 or ch in _ALLOWED_NON_ASCII:
                continue
            cat = unicodedata.category(ch)
            if cat == "Pd" or cat[0] == "Z":
                continue
            out.add(ch)
    return out


def resolve_clarification(
    reply_text: str,
    clarification_context: dict[str, Any],
    *,
    binding: tuple[bytes, str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve a user's voice/text clarification reply into a draft (never executes)."""
    ctx = sanitize_clarification_context(clarification_context, binding=binding)
    cleaned = _strip_prefix(_normalize_unicode(reply_text)).strip()
    cleaned = " ".join(cleaned.split())
    if _is_abort(cleaned):
        return {
            "action": "abort",
            "why_line": "Okay, I stopped and did nothing. Tell me what you want to do instead.",
            "clarification": None,
        }
    if _NEGATION_RE.search(cleaned):
        return _build_clarification(
            ctx["candidates"],
            missing_fields=["choice"],
            round_num=ctx["round"] + 1,
            question_override="I did not pick a rejected option. Say the number you want, describe what you DO want, or say cancel.",
            binding=binding,
        )
    low = cleaned.casefold().rstrip(".!?")
    chosen_idx = _ORDINAL_WORDS.get(low)
    if chosen_idx is None:
        m = re.fullmatch(r"(?:option|choice|number|pick|item|#)\s*([1-6])", low)
        if m:
            chosen_idx = int(m[1])
    if chosen_idx is not None:
        chosen = next((c for c in ctx["candidates"] if c["index"] == chosen_idx), None)
        if chosen is not None:
            return _resolved_choice(chosen)
        return _build_clarification(
            ctx["candidates"],
            missing_fields=["choice"],
            round_num=ctx["round"] + 1,
            binding=binding,
        )

    # Match by candidate label/category/keywords ONLY when every leftover word is in a small allowlist.
    reply_tokens = _tokens(cleaned)
    reply_words = [w.strip("'") for w in re.findall(r"[a-z0-9']+", cleaned.casefold()) if w.strip("'")]
    reply_non_ascii = _non_ascii_tokens(reply_text)
    any_cand_overlap = False
    if reply_tokens and reply_words:
        hits = []
        for c in ctx["candidates"]:
            cand_text = f"{c['label']} {c['category']} {c['summary']}"
            overlap = len(reply_tokens & _tokens(cand_text))
            if overlap > 0:
                any_cand_overlap = True
            cand_words = _candidate_match_words(c)
            if not cand_words:
                continue
            cand_non_ascii = _non_ascii_tokens(cand_text)
            matched = 0
            leftover = bool(reply_non_ascii - cand_non_ascii)
            if not leftover:
                for w in reply_words:
                    ws = w.removesuffix("s") if len(w) > 3 else w
                    if w in cand_words or ws in cand_words:
                        matched += 1
                    elif w not in _SELECT_FILLER_WORDS:
                        leftover = True
                        break
            if matched > 0 and not leftover:
                hits.append((matched, c))
        hits.sort(key=lambda pair: (-pair[0], pair[1]["index"]))
        if len(hits) == 1 or (len(hits) > 1 and hits[0][0] > hits[1][0]):
            return _resolved_choice(hits[0][1])

    if reply_non_ascii and re.search(
        r"(?:#|\b(?:option|choice|number|pick|item|one|two|three|four|five|six|first|second|third|fourth|fifth|sixth|[1-6](?:st|nd|rd|th)?)\b)",
        low,
    ):
        any_cand_overlap = True

    # If the reply named a candidate with unapproved extra words, ask again rather than guessing or falling through.
    if any_cand_overlap:
        return _build_clarification(
            ctx["candidates"],
            missing_fields=["choice"],
            round_num=ctx["round"] + 1,
            question_override="I was not sure whether you wanted one of these options. Say the number you want, say open with the option name, or say cancel.",
            binding=binding,
        )

    # Otherwise, treat longer specific text as a fresh refined draft for planning.
    if len(cleaned.split()) >= 3:
        return {"action": "resolved", "canonical_text": cleaned, "chosen": None}
    return _build_clarification(
        ctx["candidates"],
        missing_fields=["choice"],
        round_num=ctx["round"] + 1,
        binding=binding,
    )


def evaluate_layman_request(
    text: str,
    *,
    has_files: bool = False,
    has_arguments: bool = False,
    clarification_context: dict[str, Any] | None = None,
    force_clarify: bool = False,
    binding: tuple[bytes, str, Any] | None = None,
) -> dict[str, Any] | None:
    """Return abort/clarify/desktop_picker/resolved guidance, or None when exact/model planning may proceed."""
    if clarification_context is not None:
        return resolve_clarification(text, clarification_context, binding=binding)
    words = _strip_prefix(str(text or "")).strip()
    if not words:
        return None
    if _is_abort(words):
        return {
            "action": "abort",
            "why_line": "Okay, I stopped and did nothing. Tell me what you want to do instead.",
            "clarification": None,
        }
    if has_arguments:
        return None

    low = words.casefold().rstrip(".!?")
    destructive = bool(_DESTRUCTIVE_RE.search(low))
    broad = bool(_BROAD_RE.fullmatch(low))
    if destructive or broad:
        choices = _fallback_choices(words, destructive=destructive)
        missing = ["target"] if (broad or not has_files) else []
        if destructive and "confirmation" not in missing:
            missing.append("scope")
        return _build_clarification(choices, destructive=destructive, missing_fields=missing, binding=binding)

    # Multi-candidate everyday phrasing (e.g. "shrink my photo", "clean audio", "xbox paddles")
    # when exact deterministic routes missed.
    tokens = _tokens(words)
    if force_clarify or (tokens & set(_SYNONYMS) and len(words.split()) <= 8 and not has_files):
        matches = _score_catalog(words)
        if matches:
            missing = ["file"] if any(m.get("needs_file") for m in matches[:2]) and not has_files else []
            return _build_clarification(matches, destructive=False, missing_fields=missing, binding=binding)
        if force_clarify:
            return _build_clarification(_fallback_choices(words, destructive=False), missing_fields=["details"], binding=binding)
    return None
