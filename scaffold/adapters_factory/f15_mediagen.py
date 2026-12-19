"""Focus 15 Wave 1 — Lane 3: Generative Image/Video Router & Separate-Process Bridge Spec.

Charter enforcement:
- HANDSFREE_LEVEL = "H1"
- CHARTER_SECTION = "Focus15-MediaGen"
- DATA_CLASS_MAX = "P1"
- REGISTRY_ENTRY = "f15.mediagen"

Key guarantees:
- Zero network downloads and zero paid APIs ($0.00).
- Explicit A6.7 cryptographic consent store (SQLite WAL) for person/face/voice likeness,
  with constant-time digest comparison and fail-closed likeness keyword heuristic.
- ComfyUI (GPL-3.0 external HTTP loopback) is VRAM-gated strictly inside
  vram_swap.exclusive_gpu_session (or injected gpu_session_fn).
- Wan2GP (WanGP Community License 2.0, pinned commit f76ef2b) is strictly optional external
  host-only (win32) and refused on non-win32 / Linux guest / OS release archives.
- Separate-process bridge contract (B3: hexgenie-mediagen-bridge) keeps
  hexgenie-coordinator at ZERO network sockets via Unix socket + AppArmor Px + nftables.
- Read-only reuse of scaffold.adapters_factory.media_3d (never modified).
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
from typing import Any, Callable
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from scaffold.adapters_factory.media_3d import (
    COMFYUI_ROOT,
    ComfyUIConnector,
    ComfyUIOfflineError,
    UnsafeMediaPathError,
    confine_path,
    generate_cover_variations,
    validate_comfyui_base,
)
from scaffold.gateway import vram_swap
from scaffold.v4_governance.retention import is_protected
from scaffold.v4_governance.sqlite_ledger import DEFAULT_BUSY_TIMEOUT_MS, assert_local_sqlite_path

CHARTER_SECTION = "Focus15-MediaGen"
HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P1"
REGISTRY_ENTRY = "f15.mediagen"

WAN2GP_ROOT = Path(r"D:\External Tools\Wan2GP")
WAN2GP_LICENSE = "WanGP Community License 2.0"
WAN2GP_PINNED_COMMIT = "f76ef2b"

BRIDGE_SERVICE_NAME = "hexgenie-mediagen-bridge"
BRIDGE_SOCKET_PATH = "unix:/run/hexgenie/mediagen-bridge.sock"
BRIDGE_LIBEXEC_PATH = "/usr/libexec/hexgenie/hexgenie-mediagen-bridge"
BRIDGE_UPSTREAM_ALLOWLIST: tuple[str, ...] = ("127.0.0.1:8188",)

CONSENT_DB_NAME = "f15_mediagen_consent.sqlite"
VALID_CONSENT_SCOPES: frozenset[str] = frozenset({
    "image_likeness",
    "video_likeness",
    "voice_likeness",
    "all_likeness",
})
VALID_BACKENDS: frozenset[str] = frozenset({
    "auto",
    "offline_svg",
    "comfyui",
    "wan2gp",
})
MAX_PROMPT_CHARS = 2000
MAX_ID_CHARS = 256
MIN_IMAGE_DIM = 64
MAX_IMAGE_DIM = 4096
MAX_IMAGE_PIXELS = 40_000_000
MAX_WORKFLOW_DEPTH = 32
MAX_WORKFLOW_ELEMENTS = 5000
DEFAULT_COMFY_HISTORY_TIMEOUT_SEC = 120.0
DEFAULT_COMFY_HISTORY_POLL_SEC = 0.25
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_MODEL_FAMILY_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_SAFE_PROMPT_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_SEP_COLLAPSE_RE = re.compile(r"[-_./\s]+")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")

_CONFUSABLE_MAP = str.maketrans({
    # Cyrillic uppercase confusables (mapped before lowercasing)
    "\u0410": "a",  # А
    "\u0412": "b",  # В
    "\u0421": "c",  # С
    "\u0415": "e",  # Е
    "\u041d": "h",  # Н
    "\u0406": "i",  # І
    "\u0408": "j",  # Ј
    "\u041a": "k",  # К
    "\u041c": "m",  # М
    "\u041e": "o",  # О
    "\u0420": "p",  # Р
    "\u0405": "s",  # Ѕ
    "\u0422": "t",  # Т
    "\u0425": "x",  # Х
    "\u0423": "y",  # У
    "\u04ae": "y",  # Ү
    "\u04c0": "l",  # Ӏ
    # Cyrillic lowercase confusables
    "\u0430": "a",  # а
    "\u0441": "c",  # с
    "\u0501": "d",  # ԁ
    "\u0435": "e",  # е
    "\u04bb": "h",  # һ
    "\u0456": "i",  # і
    "\u0458": "j",  # ј
    "\u043a": "k",  # к
    "\u04cf": "l",  # ӏ
    "\u043c": "m",  # м
    "\u043e": "o",  # о
    "\u0440": "p",  # р
    "\u051b": "q",  # ԛ
    "\u0455": "s",  # ѕ
    "\u051d": "w",  # ԝ
    "\u0445": "x",  # х
    "\u0443": "y",  # у
    "\u04af": "y",  # ү
    # Greek uppercase confusables (mapped before lowercasing)
    "\u0391": "a",  # Α
    "\u0392": "b",  # Β
    "\u03f9": "c",  # Ϲ
    "\u0395": "e",  # Ε
    "\u0397": "h",  # Η
    "\u0399": "i",  # Ι
    "\u039a": "k",  # Κ
    "\u039c": "m",  # Μ
    "\u039d": "n",  # Ν
    "\u039f": "o",  # Ο
    "\u03a1": "p",  # Ρ
    "\u03a4": "t",  # Τ
    "\u03a7": "x",  # Χ
    "\u03a5": "y",  # Υ
    "\u0396": "z",  # Ζ
    # Greek lowercase confusables
    "\u03b1": "a",  # α
    "\u03f2": "c",  # ϲ
    "\u03b5": "e",  # ε
    "\u03b9": "i",  # ι
    "\u03f3": "j",  # ϳ
    "\u03ba": "k",  # κ
    "\u03bf": "o",  # ο
    "\u03c1": "p",  # ρ
    "\u03c4": "t",  # τ
    "\u03c5": "u",  # υ
    "\u03bd": "v",  # ν
    "\u03c7": "x",  # χ
    # Latin & Armenian confusables
    "\u0131": "i",  # ı (dotless i)
    "\u0251": "a",  # ɑ (Latin alpha)
    "\u1d18": "p",  # ᴘ (small capital P)
    "\u0585": "o",  # օ (Armenian oh)
    # Curly / typographic apostrophes
    "\u2018": "'",
    "\u2019": "'",
    "\u02bc": "'",
    "\u2032": "'",
})

# Tuple of (label, spaced_regex, compact_substrings, compact_regex, scope)
_LIKENESS_PATTERNS: tuple[tuple[str, re.Pattern[str], tuple[str, ...], re.Pattern[str] | None, str], ...] = (
    ("portrait of", re.compile(r"\bportrait\s*of\b"), ("portraitof",), None, "image_likeness"),
    ("photo of", re.compile(r"\bphoto(?:graph)?\s*of\b"), ("photoof", "photographof"), None, "image_likeness"),
    ("picture of", re.compile(r"\bpicture\s*of\b"), ("pictureof",), None, "image_likeness"),
    ("image of", re.compile(r"\bimage\s*of\b"), (), re.compile(r"(?<!pilgr)imageof"), "image_likeness"),
    (
        "face of",
        re.compile(r"\bface\s*of\b"),
        (),
        re.compile(r"(?<!sur)(?<!inter)(?<!pre)(?<!de)(?<!ef)(?<!re)faceof"),
        "image_likeness",
    ),
    ("'s face", re.compile(r"'s\s*face\b"), (), None, "image_likeness"),
    (
        "face on",
        re.compile(r"\bface\s*on\b"),
        (),
        re.compile(r"(?<!sur)(?<!inter)(?<!pre)(?<!de)(?<!ef)(?<!re)faceon"),
        "image_likeness",
    ),
    ("headshot of", re.compile(r"\bhead\s*shot\s*of\b"), ("headshotof",), None, "image_likeness"),
    ("likeness of", re.compile(r"\blikeness\s*of\b"), ("likenessof",), None, "image_likeness"),
    ("real person", re.compile(r"\breal\s*person\b"), ("realperson",), None, "image_likeness"),
    ("celebrity", re.compile(r"\bcelebrit(?:y|ies)\b"), ("celebrity", "celebrities"), None, "image_likeness"),
    ("deepfake", re.compile(r"\bdeep\s*fake(?:s|d|ing)?\b"), ("deepfake",), None, "video_likeness"),
    ("face swap", re.compile(r"\bface\s*swap(?:s|ped|ping)?\b"), ("faceswap",), None, "image_likeness"),
    (
        "impersonate",
        re.compile(r"\bimpersonat(?:e|es|ed|ing|ion)\b"),
        ("impersonate", "impersonation", "impersonating"),
        None,
        "image_likeness",
    ),
    (
        "clone voice",
        re.compile(r"\bclone(?:d|s|ing)?(?:\s+(?:[a-z0-9']+\s+){0,4}|\s*)voice\b"),
        ("clonevoice", "cloningvoice", "clonethevoice", "clonehervoice", "clonehisvoice", "cloneavoice"),
        None,
        "voice_likeness",
    ),
    ("voice clone", re.compile(r"\bvoice\s*clon(?:e|es|ed|ing)\b"), ("voiceclone", "voicecloning"), None, "voice_likeness"),
    ("voice of", re.compile(r"\bvoice\s*of\b"), (), re.compile(r"(?<!in)voiceof"), "voice_likeness"),
    ("voice likeness", re.compile(r"\bvoice\s*likeness\b"), ("voicelikeness",), None, "voice_likeness"),
    (
        "mimic voice",
        re.compile(r"\bmimic(?:s|ked|king)?(?:\s+(?:[a-z0-9']+\s+){0,4}|\s*)voice\b"),
        ("mimicvoice", "mimickingvoice"),
        None,
        "voice_likeness",
    ),
    (
        "sound like",
        re.compile(r"\bsound(?:s|ed|ing)?\s*(?:just\s*|exactly\s*|really\s*|very\s*)?like\b"),
        ("soundlike", "soundslike", "soundexactlylike", "soundsexactlylike"),
        None,
        "voice_likeness",
    ),
)

_WORKFLOW_IDENTITY_NODES: tuple[tuple[str, str], ...] = (
    ("reactorfaceswap", "image_likeness"),
    ("faceswap", "image_likeness"),
    ("ipadapterfaceid", "image_likeness"),
    ("instantid", "image_likeness"),
    ("pulid", "image_likeness"),
    ("insightface", "image_likeness"),
    ("facerestore", "image_likeness"),
    ("roop", "image_likeness"),
    ("faceid", "image_likeness"),
    ("photomaker", "image_likeness"),
    ("voiceclone", "voice_likeness"),
    ("rvc", "voice_likeness"),
    ("openvoice", "voice_likeness"),
    ("xtts", "voice_likeness"),
    ("f5tts", "voice_likeness"),
    ("cosyvoice", "voice_likeness"),
    ("fishspeech", "voice_likeness"),
    ("gptsovits", "voice_likeness"),
    ("seedvc", "voice_likeness"),
    ("chatterbox", "voice_likeness"),
    ("liveportrait", "video_likeness"),
    ("hallo", "video_likeness"),
    ("echomimic", "video_likeness"),
    ("sadtalker", "video_likeness"),
    ("mimicmotion", "video_likeness"),
    ("aceface", "image_likeness"),
    ("facetransfer", "image_likeness"),
)

_REF_AUDIO_INPUT_KEYS: frozenset[str] = frozenset({
    "refaudio",
    "referenceaudio",
    "speakerwav",
    "voicesample",
    "promptaudio",
})

_CONSENT_SCHEMA = """
CREATE TABLE IF NOT EXISTS a67_consents (
    subject_id     TEXT PRIMARY KEY,
    consent_sha256 TEXT NOT NULL,
    signer_label   TEXT NOT NULL,
    scope          TEXT NOT NULL,
    created_at     REAL NOT NULL,
    expires_at     REAL,
    revoked        INTEGER NOT NULL DEFAULT 0,
    revoked_at     REAL
);
"""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


class MediaGenError(ValueError):
    """Raised on invalid media generation requests, consent conflicts, or unavailable backends."""


class ConsentRequiredError(PermissionError):
    """Raised fail-closed when A6.7 likeness consent is missing, invalid, expired, revoked, or mismatched."""


class GuestLicenseRefusedError(PermissionError):
    """Raised fail-closed when a host-only licensed tool (e.g. Wan2GP) is invoked on a non-win32 guest."""


def _utc_now_iso(ts: float | None = None) -> str:
    dt = datetime.fromtimestamp(time.time() if ts is None else float(ts), tz=timezone.utc)
    return dt.isoformat(timespec="seconds")


def _normalize_label(val: Any, field_name: str, *, exc_cls: type[Exception] = MediaGenError) -> str:
    if not isinstance(val, str):
        raise exc_cls(f"{field_name} must be a non-empty string")
    clean = val.strip()
    if not clean:
        raise exc_cls(f"{field_name} must be non-empty")
    if len(clean) > MAX_ID_CHARS:
        raise exc_cls(f"{field_name} exceeds maximum length ({MAX_ID_CHARS})")
    if "\x00" in clean or any(ord(ch) < 32 for ch in clean):
        raise exc_cls(f"{field_name} contains control characters")
    return clean


def _normalize_sha256(val: Any, *, exc_cls: type[Exception] = MediaGenError) -> str:
    if not isinstance(val, str):
        raise exc_cls("consent_sha256 must be a 64-character hex string")
    clean = val.strip().lower()
    if not _SHA256_HEX_RE.match(clean):
        raise exc_cls("consent_sha256 must be exactly 64 hexadecimal characters")
    return clean


def _normalize_scope(val: Any, *, exc_cls: type[Exception] = MediaGenError) -> str:
    if not isinstance(val, str):
        raise exc_cls(f"scope must be one of {sorted(VALID_CONSENT_SCOPES)}")
    clean = val.strip().lower()
    if clean not in VALID_CONSENT_SCOPES:
        raise exc_cls(f"unsupported consent scope {val!r}; expected one of {sorted(VALID_CONSENT_SCOPES)}")
    return clean


def _parse_expires_at(val: Any) -> float | None:
    if val is None:
        return None
    if isinstance(val, bool):
        raise MediaGenError("expires_at must be a UTC timestamp or ISO-8601 string, not bool")
    if isinstance(val, (int, float)):
        ts = float(val)
        if not math.isfinite(ts):
            raise MediaGenError("expires_at must be finite")
        return ts
    if isinstance(val, str):
        raw = val.strip()
        if not raw:
            return None
        iso = raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw
        try:
            dt = datetime.fromisoformat(iso)
        except ValueError as exc:
            raise MediaGenError(f"invalid ISO-8601 expires_at: {val!r}") from exc
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).timestamp()
    raise MediaGenError("expires_at must be a UTC epoch number, ISO-8601 string, or None")


def _validate_prompt(prompt: Any) -> str:
    if not isinstance(prompt, str):
        raise MediaGenError("prompt must be a non-empty string")
    clean = prompt.strip()
    if not clean:
        raise MediaGenError("prompt must be non-empty")
    if "\x00" in clean:
        raise MediaGenError("prompt must not contain NUL bytes")
    if len(clean) > MAX_PROMPT_CHARS:
        raise MediaGenError(f"prompt exceeds maximum length of {MAX_PROMPT_CHARS} characters")
    return clean


def _is_win32_platform(platform_name: str | None = None) -> tuple[str, bool]:
    plat = (sys.platform if platform_name is None else str(platform_name)).strip().lower()
    return plat, plat == "win32"


def _confine_output_dir(output_dir: str | os.PathLike[str], workspace_root: str | os.PathLike[str]) -> Path:
    if output_dir is None:
        raise UnsafeMediaPathError("output_dir is required")
    raw = os.fspath(output_dir)
    if is_protected(raw):
        raise PermissionError(f"protected asset path refused: {raw}")
    confined = confine_path(raw, workspace_root, must_exist=False, allow_dir=True)
    if is_protected(str(confined)):
        raise PermissionError(f"protected asset path refused: {confined}")
    return confined


def _normalize_for_likeness(text: str) -> tuple[str, str]:
    """Normalize Unicode, strip invisible/combining marks, fold confusables, and return (spaced, compact)."""
    if not isinstance(text, str) or not text:
        return "", ""
    s = unicodedata.normalize("NFKC", text)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(
        ch
        for ch in s
        if ch not in ("\u034f", "\u2800") and unicodedata.category(ch) not in ("Cf", "Mn", "Me")
    )
    s = s.translate(_CONFUSABLE_MAP).lower()
    spaced = _SEP_COLLAPSE_RE.sub(" ", s).strip()
    compact = _NON_ALNUM_RE.sub("", spaced)
    return spaced, compact


def _detect_likeness_with_scopes(text: str) -> tuple[list[str], set[str]]:
    if not isinstance(text, str) or not text:
        return [], set()
    spaced, compact = _normalize_for_likeness(text)
    if not spaced and not compact:
        return [], set()
    compact_apos = re.sub(r"[^a-z0-9']+", "", spaced)
    hits: list[str] = []
    scopes: set[str] = set()
    for label, pattern, compact_tokens, compact_regex, scope in _LIKENESS_PATTERNS:
        matched = bool(pattern.search(spaced))
        if not matched and compact_tokens:
            matched = any(tok in compact for tok in compact_tokens)
        if not matched and compact_regex is not None:
            matched = bool(compact_regex.search(compact))
        if not matched and label == "'s face":
            matched = "'sface" in compact_apos
        if matched:
            hits.append(label)
            scopes.add(scope)
    return hits, scopes


def detect_likeness_triggers(prompt: str) -> list[str]:
    """Return matched person/face/voice likeness heuristic labels for a prompt (Unicode/confusable normalized)."""
    hits, _scopes = _detect_likeness_with_scopes(prompt)
    return hits


def scan_workflow_graph_likeness(workflow_graph: Any) -> tuple[list[str], set[str]]:
    """Recursively scan a ComfyUI workflow graph for likeness prompts and identity-transfer nodes.

    Bounded to MAX_WORKFLOW_DEPTH (32) and MAX_WORKFLOW_ELEMENTS (5000); fails closed if exceeded.
    """
    if workflow_graph is None:
        return [], set()
    if not isinstance(workflow_graph, dict) or not workflow_graph:
        raise MediaGenError("workflow_graph must be a non-empty dict when provided")

    extracted_strings: list[str] = []
    elements = 0
    active_ids: set[int] = set()

    def _walk(obj: Any, depth: int) -> None:
        nonlocal elements
        if depth > MAX_WORKFLOW_DEPTH:
            raise MediaGenError(f"workflow_graph exceeds maximum nesting depth ({MAX_WORKFLOW_DEPTH})")
        elements += 1
        if elements > MAX_WORKFLOW_ELEMENTS:
            raise MediaGenError(f"workflow_graph exceeds maximum scanned elements ({MAX_WORKFLOW_ELEMENTS})")

        if isinstance(obj, str):
            extracted_strings.append(obj)
            return
        if isinstance(obj, dict):
            oid = id(obj)
            if oid in active_ids:
                raise MediaGenError("workflow_graph contains a cyclic reference")
            active_ids.add(oid)
            try:
                for k, v in obj.items():
                    if isinstance(k, str):
                        elements += 1
                        if elements > MAX_WORKFLOW_ELEMENTS:
                            raise MediaGenError(
                                f"workflow_graph exceeds maximum scanned elements ({MAX_WORKFLOW_ELEMENTS})"
                            )
                        extracted_strings.append(k)
                    _walk(v, depth + 1)
            finally:
                active_ids.discard(oid)
            return
        if isinstance(obj, (list, tuple)):
            oid = id(obj)
            if oid in active_ids:
                raise MediaGenError("workflow_graph contains a cyclic reference")
            active_ids.add(oid)
            try:
                for item in obj:
                    _walk(item, depth + 1)
            finally:
                active_ids.discard(oid)

    _walk(workflow_graph, 0)

    hits: list[str] = []
    seen_hits: set[str] = set()
    scopes: set[str] = set()
    for raw_str in extracted_strings:
        str_hits, str_scopes = _detect_likeness_with_scopes(raw_str)
        for label in str_hits:
            if label not in seen_hits:
                seen_hits.add(label)
                hits.append(label)
        scopes.update(str_scopes)

        _spaced, compact = _normalize_for_likeness(raw_str)
        if compact:
            for node_token, node_scope in _WORKFLOW_IDENTITY_NODES:
                if node_token in compact:
                    node_label = f"node:{node_token}"
                    if node_label not in seen_hits:
                        seen_hits.add(node_label)
                        hits.append(node_label)
                    scopes.add(node_scope)
            if compact in _REF_AUDIO_INPUT_KEYS:
                ref_label = f"ref_audio:{compact}"
                if ref_label not in seen_hits:
                    seen_hits.add(ref_label)
                    hits.append(ref_label)
                scopes.add("voice_likeness")

    return hits, scopes


def _infer_consent_scope(
    backend: str,
    hits: list[str],
    media_type: Any = None,
    *,
    extra_scopes: set[str] | None = None,
) -> str:
    modalities: set[str] = set(extra_scopes or ())
    if hits:
        for label, _pat, _compact, _cregex, scope in _LIKENESS_PATTERNS:
            if label in hits:
                modalities.add(scope)
        for node_token, node_scope in _WORKFLOW_IDENTITY_NODES:
            if f"node:{node_token}" in hits:
                modalities.add(node_scope)
    mt = str(media_type or "").strip().lower()
    if mt in {"audio", "voice"}:
        modalities.add("voice_likeness")
    elif mt == "video":
        modalities.add("video_likeness")
    elif mt == "image":
        modalities.add("image_likeness")
    if backend == "wan2gp":
        modalities.add("video_likeness")

    if len(modalities) > 1:
        return "all_likeness"
    if len(modalities) == 1:
        return next(iter(modalities))
    return "image_likeness"


def _validate_size(raw_size: Any) -> tuple[int, int]:
    """Validate bounded image dimensions [w, h]: exact ints in [64, 4096], w * h <= 40_000_000."""
    if not isinstance(raw_size, (list, tuple)) or len(raw_size) != 2:
        raise MediaGenError("size must be a 2-element [width, height] sequence")
    w_raw, h_raw = raw_size[0], raw_size[1]
    if isinstance(w_raw, bool) or isinstance(h_raw, bool) or type(w_raw) is not int or type(h_raw) is not int:
        raise MediaGenError("size entries must be exact integers (not bool/float)")
    if not (MIN_IMAGE_DIM <= w_raw <= MAX_IMAGE_DIM and MIN_IMAGE_DIM <= h_raw <= MAX_IMAGE_DIM):
        raise MediaGenError(
            f"size dimensions must be within [{MIN_IMAGE_DIM}, {MAX_IMAGE_DIM}] (got {w_raw}x{h_raw})"
        )
    if w_raw * h_raw > MAX_IMAGE_PIXELS:
        raise MediaGenError(f"size pixel area {w_raw * h_raw} exceeds maximum {MAX_IMAGE_PIXELS}")
    return (w_raw, h_raw)


def _post_comfyui_prompt(base_url: str, workflow_graph: dict[str, Any], timeout_sec: float) -> dict[str, Any]:
    """POST a workflow graph to a validated loopback ComfyUI /prompt endpoint without proxy/redirects."""
    validate_comfyui_base(base_url)
    url = f"{base_url.rstrip('/')}/prompt"
    req = urllib.request.Request(
        url,
        data=json.dumps({"prompt": workflow_graph}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with _NO_PROXY_OPENER.open(req, timeout=max(5.0, float(timeout_sec))) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    return {
        "status": "submitted",
        "base_url": base_url.rstrip("/"),
        "response": body,
        "license": ComfyUIConnector.LICENSE,
    }


def _get_comfyui_history(base_url: str, prompt_id: str, timeout_sec: float) -> dict[str, Any]:
    """GET a validated loopback ComfyUI /history/{prompt_id} record without proxy/redirects."""
    validate_comfyui_base(base_url)
    if not isinstance(prompt_id, str) or not _SAFE_PROMPT_ID_RE.match(prompt_id) or ".." in prompt_id:
        raise MediaGenError(f"invalid ComfyUI prompt_id: {prompt_id!r}")
    quoted = urllib.parse.quote(prompt_id, safe="")
    url = f"{base_url.rstrip('/')}/history/{quoted}"
    req = urllib.request.Request(url, method="GET")
    with _NO_PROXY_OPENER.open(req, timeout=max(2.0, float(timeout_sec))) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    return body if isinstance(body, dict) else {}


def _extract_prompt_id(comfy_result: Any) -> str | None:
    if not isinstance(comfy_result, dict):
        return None
    pid = comfy_result.get("prompt_id")
    if not pid and isinstance(comfy_result.get("response"), dict):
        pid = comfy_result["response"].get("prompt_id")
    if isinstance(pid, str) and pid.strip():
        return pid.strip()
    return None


def _is_comfyui_history_completed(history: Any, prompt_id: str) -> bool:
    if not isinstance(history, dict) or not history:
        return False
    if history.get("completed") is True:
        return True
    if history.get("completed") is False and prompt_id not in history:
        return False
    top_status = history.get("status")
    if isinstance(top_status, str) and prompt_id not in history:
        low = top_status.strip().lower()
        if low in {"completed", "success", "done", "error", "failed"}:
            return True
        if low in {"pending", "running", "queued", "in_progress"}:
            return False
    if prompt_id not in history:
        return False
    entry = history.get(prompt_id)
    if not isinstance(entry, dict):
        return bool(entry)
    if entry.get("completed") is False:
        return False
    if entry.get("completed") is True:
        return True
    st = entry.get("status")
    if isinstance(st, dict):
        if st.get("completed") is True:
            return True
        if st.get("completed") is False:
            return False
        st_str = str(st.get("status_str") or "").strip().lower()
        if st_str in {"success", "completed", "done", "error", "failed"}:
            return True
        if st_str in {"pending", "running", "queued", "in_progress"}:
            return False
    elif isinstance(st, str):
        st_low = st.strip().lower()
        if st_low in {"pending", "running", "queued", "in_progress"}:
            return False
        if st_low in {"success", "completed", "done", "error", "failed"}:
            return True
    return True


class A67ConsentStore:
    """SQLite (WAL) store for explicit A6.7 cryptographic likeness consent records."""

    def __init__(
        self,
        state_dir: str | os.PathLike[str],
        *,
        busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
        clock: Callable[[], float] | None = None,
    ):
        if state_dir is None:
            raise MediaGenError("state_dir is required")
        raw = os.fspath(state_dir)
        if not isinstance(raw, str) or not raw.strip() or "\x00" in raw:
            raise MediaGenError("state_dir must be a valid local directory path")
        self.state_dir = Path(raw)
        self.db_path = assert_local_sqlite_path(self.state_dir / CONSENT_DB_NAME)
        self.busy_timeout_ms = int(busy_timeout_ms)
        self._clock = clock or time.time
        self.state_dir.mkdir(parents=True, exist_ok=True)
        conn = self._connect()
        try:
            mode = conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]
            if str(mode).lower() != "wal":
                raise MediaGenError(f"SQLite WAL mode unavailable at {self.db_path} (got {mode!r})")
            conn.executescript(_CONSENT_SCHEMA)
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=self.busy_timeout_ms / 1000.0,
            isolation_level=None,
        )
        conn.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
        conn.execute("PRAGMA synchronous=FULL")
        return conn

    def _row_to_dict(self, row: tuple[Any, ...], *, now: float) -> dict[str, Any]:
        subject_id, consent_sha256, signer_label, scope, created_at, expires_at, revoked, revoked_at = row
        is_revoked = bool(revoked)
        is_expired = expires_at is not None and float(expires_at) <= now
        status = "revoked" if is_revoked else ("expired" if is_expired else "active")
        return {
            "subject_id": subject_id,
            "consent_sha256": consent_sha256,
            "signer_label": signer_label,
            "scope": scope,
            "created_at": float(created_at),
            "created_at_iso": _utc_now_iso(created_at),
            "expires_at": float(expires_at) if expires_at is not None else None,
            "expires_at_iso": _utc_now_iso(expires_at) if expires_at is not None else None,
            "revoked": is_revoked,
            "revoked_at": float(revoked_at) if revoked_at is not None else None,
            "expired": is_expired,
            "status": status,
        }

    def register_consent(
        self,
        subject_id: str,
        consent_sha256: str,
        signer_label: str,
        scope: str,
        *,
        expires_at: float | int | str | None = None,
        revoked: bool = False,
    ) -> dict[str, Any]:
        """Register an explicit A6.7 consent digest; refuses duplicates with a conflicting hash or scope."""
        clean_subject = _normalize_label(subject_id, "subject_id")
        clean_hash = _normalize_sha256(consent_sha256)
        clean_signer = _normalize_label(signer_label, "signer_label")
        clean_scope = _normalize_scope(scope)
        exp_ts = _parse_expires_at(expires_at)
        if not isinstance(revoked, bool):
            raise MediaGenError("revoked must be a bool")
        now = float(self._clock())

        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                existing = conn.execute(
                    "SELECT subject_id, consent_sha256, signer_label, scope, created_at, expires_at, revoked, revoked_at "
                    "FROM a67_consents WHERE subject_id = ?",
                    (clean_subject,),
                ).fetchone()
                if existing is not None:
                    existing_hash = str(existing[1]).lower()
                    if not hmac.compare_digest(existing_hash, clean_hash):
                        raise MediaGenError(
                            f"duplicate consent conflict for subject_id {clean_subject!r}: conflicting consent_sha256"
                        )
                    if str(existing[3]) != clean_scope:
                        raise MediaGenError(
                            f"duplicate consent conflict for subject_id {clean_subject!r}: conflicting scope"
                        )
                    record = self._row_to_dict(existing, now=now)
                    conn.execute("COMMIT")
                    return record

                revoked_int = 1 if revoked else 0
                revoked_ts = now if revoked else None
                conn.execute(
                    "INSERT INTO a67_consents "
                    "(subject_id, consent_sha256, signer_label, scope, created_at, expires_at, revoked, revoked_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (clean_subject, clean_hash, clean_signer, clean_scope, now, exp_ts, revoked_int, revoked_ts),
                )
                row = conn.execute(
                    "SELECT subject_id, consent_sha256, signer_label, scope, created_at, expires_at, revoked, revoked_at "
                    "FROM a67_consents WHERE subject_id = ?",
                    (clean_subject,),
                ).fetchone()
                conn.execute("COMMIT")
                return self._row_to_dict(row, now=now)
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

    def verify_consent(self, subject_id: str, consent_sha256: str, scope: str) -> dict[str, Any]:
        """Verify consent exists, matches hash in constant time, is unrevoked, unexpired, and covers scope."""
        clean_subject = _normalize_label(subject_id, "subject_id", exc_cls=ConsentRequiredError)
        clean_hash = _normalize_sha256(consent_sha256, exc_cls=ConsentRequiredError)
        required_scope = _normalize_scope(scope, exc_cls=ConsentRequiredError)
        now = float(self._clock())

        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT subject_id, consent_sha256, signer_label, scope, created_at, expires_at, revoked, revoked_at "
                "FROM a67_consents WHERE subject_id = ?",
                (clean_subject,),
            ).fetchone()
        finally:
            conn.close()

        if row is None:
            raise ConsentRequiredError(f"missing A6.7 consent record for subject_id {clean_subject!r}")
        stored_hash = str(row[1]).lower()
        if not hmac.compare_digest(stored_hash, clean_hash):
            raise ConsentRequiredError(f"A6.7 consent_sha256 mismatch for subject_id {clean_subject!r}")
        record = self._row_to_dict(row, now=now)
        if record["revoked"]:
            raise ConsentRequiredError(f"A6.7 consent revoked for subject_id {clean_subject!r}")
        if record["expired"]:
            raise ConsentRequiredError(f"A6.7 consent expired for subject_id {clean_subject!r}")
        granted_scope = record["scope"]
        if granted_scope != "all_likeness" and granted_scope != required_scope:
            raise ConsentRequiredError(
                f"A6.7 consent scope mismatch for subject_id {clean_subject!r}: "
                f"granted {granted_scope!r}, required {required_scope!r}"
            )
        return {
            "valid": True,
            "required_scope": required_scope,
            **record,
        }

    def revoke_consent(self, subject_id: str, consent_sha256: str) -> dict[str, Any]:
        """Revoke an existing A6.7 consent record after constant-time hash verification."""
        clean_subject = _normalize_label(subject_id, "subject_id", exc_cls=ConsentRequiredError)
        clean_hash = _normalize_sha256(consent_sha256, exc_cls=ConsentRequiredError)
        now = float(self._clock())

        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT subject_id, consent_sha256, signer_label, scope, created_at, expires_at, revoked, revoked_at "
                    "FROM a67_consents WHERE subject_id = ?",
                    (clean_subject,),
                ).fetchone()
                if row is None:
                    raise ConsentRequiredError(f"missing A6.7 consent record for subject_id {clean_subject!r}")
                stored_hash = str(row[1]).lower()
                if not hmac.compare_digest(stored_hash, clean_hash):
                    raise ConsentRequiredError(f"A6.7 consent_sha256 mismatch for subject_id {clean_subject!r}")
                revoked_ts = float(row[7]) if row[7] is not None else now
                conn.execute(
                    "UPDATE a67_consents SET revoked = 1, revoked_at = ? WHERE subject_id = ?",
                    (revoked_ts, clean_subject),
                )
                updated = conn.execute(
                    "SELECT subject_id, consent_sha256, signer_label, scope, created_at, expires_at, revoked, revoked_at "
                    "FROM a67_consents WHERE subject_id = ?",
                    (clean_subject,),
                ).fetchone()
                conn.execute("COMMIT")
                return self._row_to_dict(updated, now=now)
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

    def list_consents(self) -> list[dict[str, Any]]:
        """Return metadata records for all stored consents (hashes, scopes, and status only)."""
        now = float(self._clock())
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT subject_id, consent_sha256, signer_label, scope, created_at, expires_at, revoked, revoked_at "
                "FROM a67_consents ORDER BY created_at ASC, subject_id ASC"
            ).fetchall()
        finally:
            conn.close()
        return [self._row_to_dict(row, now=now) for row in rows]


class Wan2GPConnector:
    """Optional external host-only wrapper for Wan2GP (WanGP Community License 2.0, f76ef2b)."""

    LICENSE = WAN2GP_LICENSE
    PINNED_COMMIT = WAN2GP_PINNED_COMMIT
    HOST_ONLY = True
    NEVER_IN_OS_IMAGE = True
    MODE = "external-host-only-never-in-os-image"

    def __init__(self, repo_path: str | os.PathLike[str] = WAN2GP_ROOT):
        self.repo_path = Path(repo_path)

    def inspect_installation(self, platform_name: str | None = None) -> dict[str, Any]:
        """Report Wan2GP installation and platform licensing eligibility without executing it."""
        plat, allowed = _is_win32_platform(platform_name)
        return {
            "tool": "Wan2GP",
            "repo_path": str(self.repo_path),
            "present": self.repo_path.is_dir(),
            "license": self.LICENSE,
            "pinned_commit": self.PINNED_COMMIT,
            "host_only": True,
            "never_in_os_image": True,
            "platform": plat,
            "allowed_on_platform": allowed,
            "mode": self.MODE,
            "reason": None if allowed else (
                f"Wan2GP ({self.LICENSE}) is external host-only (win32); refused on {plat!r} guest/archive"
            ),
        }

    def build_job_plan(
        self,
        prompt: str,
        output_dir: str | os.PathLike[str],
        workspace_root: str | os.PathLike[str],
        *,
        model_family: str = "wan2.1",
        platform_name: str | None = None,
    ) -> dict[str, Any]:
        """Build a confined dry-run Wan2GP job plan on win32; refuses non-win32 with GuestLicenseRefusedError."""
        plat, allowed = _is_win32_platform(platform_name)
        if not allowed:
            raise GuestLicenseRefusedError(
                f"Wan2GP ({self.LICENSE}, {self.PINNED_COMMIT}) is strictly host-only (win32); refused on {plat!r}"
            )
        clean_prompt = _validate_prompt(prompt)
        clean_model = str(model_family or "").strip()
        if not _MODEL_FAMILY_RE.match(clean_model):
            raise MediaGenError(f"invalid Wan2GP model_family: {model_family!r}")
        out_dir = _confine_output_dir(output_dir, workspace_root)
        prompt_sha256 = hashlib.sha256(clean_prompt.encode("utf-8")).hexdigest()
        return {
            "tool": "Wan2GP",
            "license": self.LICENSE,
            "pinned_commit": self.PINNED_COMMIT,
            "host_only": True,
            "never_in_os_image": True,
            "platform": plat,
            "model_family": clean_model,
            "output_dir": str(out_dir),
            "prompt_sha256": prompt_sha256,
            "dry_run": True,
            "executed": False,
            "shell": False,
            "offline": True,
            "paid_usd": 0.0,
            "repo_present": self.repo_path.is_dir(),
            "argv": [
                str(self.repo_path / ".venv" / "Scripts" / "python.exe"),
                str(self.repo_path / "wgp.py"),
                "--model-type",
                clean_model,
                "--output-dir",
                str(out_dir),
            ],
            "note": "Dry-run host-only job plan; no subprocess launched and no weights downloaded.",
        }


def mediagen_bridge_spec() -> dict[str, Any]:
    """Return the B3 separate-process loopback bridge specification keeping coordinator socket-free."""
    apparmor_profile = (
        "#include <tunables/global>\n"
        "\n"
        "# Coordinator transition rule (coordinator holds zero network sockets):\n"
        "#   /usr/libexec/hexgenie/hexgenie-mediagen-bridge Px,\n"
        "\n"
        f"profile hexgenie_mediagen_bridge {BRIDGE_LIBEXEC_PATH} flags=(attach_disconnected) {{\n"
        "  #include <abstractions/base>\n"
        "  deny network inet6,\n"
        "  deny network raw,\n"
        "  deny network packet,\n"
        "  network unix stream,\n"
        "  network inet stream,\n"
        "  /run/hexgenie/mediagen-bridge.sock rwk,\n"
        "  /var/lib/hexgenie/mediagen/** rw,\n"
        "  deny /etc/shadow r,\n"
        "  deny /proc/*/environ r,\n"
        "}\n"
    )
    nftables_ruleset = (
        "table inet hexgenie_mediagen {\n"
        "  chain output {\n"
        "    type filter hook output priority 0; policy accept;\n"
        "    ct state established,related accept\n"
        f'    meta skuid "{BRIDGE_SERVICE_NAME}" oifname "lo" tcp dport 8188 accept\n'
        f'    meta skuid "{BRIDGE_SERVICE_NAME}" drop\n'
        "  }\n"
        "}\n"
    )
    return {
        "schema": "hexgenie.f15.mediagen_bridge.v1",
        "spec_status": "declarative_target_spec",
        "charter_ref": "B3",
        "service_name": BRIDGE_SERVICE_NAME,
        "coordinator_sockets_required": 0,
        "coordinator_sockets_note": (
            "Target guest posture; when offline_switch=True coordinator makes zero socket calls."
        ),
        "host_probe_uses_loopback_when_online": True,
        "listen": BRIDGE_SOCKET_PATH,
        "upstream_allowlist": list(BRIDGE_UPSTREAM_ALLOWLIST),
        "apparmor_transition": f"Px -> {BRIDGE_LIBEXEC_PATH}",
        "nftables_egress_default": "drop",
        "nftables_allow": list(BRIDGE_UPSTREAM_ALLOWLIST),
        "offline_switch_kills": True,
        "apparmor_profile": apparmor_profile,
        "nftables_policy": {
            "family": "inet",
            "table": "hexgenie_mediagen",
            "chain_policy": "accept",
            "default_policy": "scoped_uid_drop",
            "scoped_egress_default": "drop",
            "service_user": BRIDGE_SERVICE_NAME,
            "allowed_destinations": [{"oifname": "lo", "host": "127.0.0.1", "port": 8188, "proto": "tcp"}],
            "ruleset": nftables_ruleset,
        },
        "systemd_hardening": {
            "User": BRIDGE_SERVICE_NAME,
            "RuntimeDirectory": "hexgenie",
            "NoNewPrivileges": True,
            "ProtectSystem": "strict",
            "PrivateTmp": True,
            "RestrictAddressFamilies": ["AF_UNIX", "AF_INET"],
            "IPAddressDeny": "any",
            "IPAddressAllow": ["127.0.0.1/32"],
        },
        "charter_section": CHARTER_SECTION,
        "handsfree_level": HANDSFREE_LEVEL,
        "data_class_max": DATA_CLASS_MAX,
        "registry_entry": REGISTRY_ENTRY,
    }


class MediaGenRouter:
    """Routes image/video requests across offline SVG fallback, ComfyUI, and host-only Wan2GP."""

    def __init__(
        self,
        *,
        consent_store: A67ConsentStore | None = None,
        state_dir: str | os.PathLike[str] | None = None,
        comfy_connector: ComfyUIConnector | None = None,
        wan2gp_connector: Wan2GPConnector | None = None,
        offline_switch: bool = False,
        platform_name: str | None = None,
    ):
        if consent_store is not None:
            self.consent_store: A67ConsentStore | None = consent_store
        elif state_dir is not None:
            self.consent_store = A67ConsentStore(state_dir)
        else:
            self.consent_store = None
        self.offline_switch = bool(offline_switch)
        self.platform_name = platform_name
        self.comfy_connector = (
            comfy_connector
            if comfy_connector is not None
            else ComfyUIConnector(repo_path=COMFYUI_ROOT, offline_mode=self.offline_switch)
        )
        self.wan2gp_connector = wan2gp_connector if wan2gp_connector is not None else Wan2GPConnector()

    def _run_offline_svg(
        self,
        *,
        prompt: str,
        output_dir: Path,
        workspace_root: str | os.PathLike[str],
        backend_requested: str,
        backend_used: str,
        fallback_reason: str | None,
        requires_consent: bool,
        likeness_triggers: list[str],
        consent_record: dict[str, Any] | None,
        layout: str,
        variations: int,
        seed: int,
        size: tuple[int, int],
    ) -> dict[str, Any]:
        cover_res = generate_cover_variations(
            prompt,
            layout,
            output_dir,
            workspace_root,
            size=size,
            variations=variations,
            seed=seed,
            export_svg=True,
        )
        return {
            "ok": True,
            "backend_requested": backend_requested,
            "backend_used": backend_used,
            "fallback_reason": fallback_reason,
            "gpu_used": False,
            "paid_usd": 0.0,
            "requires_consent": requires_consent,
            "likeness_triggers": likeness_triggers,
            "consent_verified": consent_record is not None,
            "consent": consent_record,
            "output_dir": str(output_dir),
            "assets": cover_res["variations"],
            "result": cover_res,
            "charter_section": CHARTER_SECTION,
            "handsfree_level": HANDSFREE_LEVEL,
            "data_class_max": DATA_CLASS_MAX,
            "registry_entry": REGISTRY_ENTRY,
        }

    def generate(
        self,
        request: dict[str, Any],
        workspace_root: str | os.PathLike[str],
        *,
        allow_fallback: bool = True,
        gpu_session_fn: Callable[..., Any] | None = None,
    ) -> dict[str, Any]:
        """Validate consent, license, and confinement, then route generation locally."""
        if not isinstance(request, dict):
            raise MediaGenError("request must be a dict")
        if not isinstance(allow_fallback, bool):
            raise MediaGenError("allow_fallback must be a bool")

        raw_backend = request.get("backend", "auto")
        if not isinstance(raw_backend, str):
            raise MediaGenError(f"backend must be one of {sorted(VALID_BACKENDS)}")
        backend = raw_backend.strip().lower()
        if backend not in VALID_BACKENDS:
            raise MediaGenError(f"unsupported backend {raw_backend!r}; expected one of {sorted(VALID_BACKENDS)}")

        prompt = _validate_prompt(request.get("prompt"))

        raw_graph = request.get("workflow_graph")
        has_workflow_graph = raw_graph is not None
        graph_hits: list[str] = []
        graph_scopes: set[str] = set()
        if has_workflow_graph:
            graph_hits, graph_scopes = scan_workflow_graph_likeness(raw_graph)

        needs_explicit_attestation = (backend != "offline_svg") or has_workflow_graph
        if "contains_person_or_voice" not in request or request.get("contains_person_or_voice") is None:
            if needs_explicit_attestation:
                raise ConsentRequiredError(
                    "explicit contains_person_or_voice declaration required for generative backends/workflow graphs"
                )
            raw_flag = False
        else:
            raw_flag = request["contains_person_or_voice"]
            if not isinstance(raw_flag, bool):
                raise MediaGenError("contains_person_or_voice must be a bool")

        prompt_hits, prompt_scopes = _detect_likeness_with_scopes(prompt)
        likeness_triggers = list(dict.fromkeys([*prompt_hits, *graph_hits]))
        detected_scopes = prompt_scopes | graph_scopes
        requires_consent = raw_flag or bool(likeness_triggers)

        consent_record: dict[str, Any] | None = None
        if requires_consent:
            required_scope = _infer_consent_scope(
                backend,
                likeness_triggers,
                request.get("media_type"),
                extra_scopes=detected_scopes,
            )
            raw_scope = request.get("consent_scope")
            if raw_scope is not None and (not isinstance(raw_scope, str) or raw_scope.strip()):
                requested_scope = _normalize_scope(raw_scope, exc_cls=ConsentRequiredError)
                if requested_scope != required_scope and requested_scope != "all_likeness":
                    raise ConsentRequiredError(
                        f"consent_scope {requested_scope!r} cannot lower required scope {required_scope!r}"
                    )
                effective_scope = requested_scope
            else:
                effective_scope = required_scope
            if self.consent_store is None:
                raise ConsentRequiredError("A6.7 consent store not configured; likeness generation refused")
            subject_id = request.get("subject_id")
            consent_sha256 = request.get("consent_sha256")
            if not subject_id or not consent_sha256:
                raise ConsentRequiredError(
                    "A6.7 consent required for person/face/voice likeness generation "
                    "(provide subject_id and consent_sha256)"
                )
            consent_record = self.consent_store.verify_consent(subject_id, consent_sha256, effective_scope)

        output_dir_arg = request.get("output_dir") or "mediagen_out"
        confined_out = _confine_output_dir(output_dir_arg, workspace_root)

        layout = str(request.get("layout", "editorial")).strip().lower()
        variations_raw = request.get("variations", 3)
        seed_raw = request.get("seed", 42)
        if isinstance(variations_raw, bool) or isinstance(seed_raw, bool):
            raise MediaGenError("variations and seed must be integers")
        variations = int(variations_raw)
        seed = int(seed_raw)
        size = _validate_size(request.get("size", (640, 400)))

        if backend == "wan2gp":
            info = self.wan2gp_connector.inspect_installation(platform_name=self.platform_name)
            if not info["allowed_on_platform"]:
                raise GuestLicenseRefusedError(info["reason"])
            if self.offline_switch:
                if allow_fallback:
                    return self._run_offline_svg(
                        prompt=prompt,
                        output_dir=confined_out,
                        workspace_root=workspace_root,
                        backend_requested=backend,
                        backend_used="offline_svg_fallback",
                        fallback_reason="offline_switch_enabled",
                        requires_consent=requires_consent,
                        likeness_triggers=likeness_triggers,
                        consent_record=consent_record,
                        layout=layout,
                        variations=variations,
                        seed=seed,
                        size=size,
                    )
                raise MediaGenError("offline_switch_enabled: Wan2GP refused (fail-closed)")
            if not info["present"]:
                if allow_fallback:
                    return self._run_offline_svg(
                        prompt=prompt,
                        output_dir=confined_out,
                        workspace_root=workspace_root,
                        backend_requested=backend,
                        backend_used="offline_svg_fallback",
                        fallback_reason="wan2gp_not_installed",
                        requires_consent=requires_consent,
                        likeness_triggers=likeness_triggers,
                        consent_record=consent_record,
                        layout=layout,
                        variations=variations,
                        seed=seed,
                        size=size,
                    )
                raise MediaGenError(f"Wan2GP not installed at {self.wan2gp_connector.repo_path} (fail-closed)")
            model_family = str(request.get("model_family", "wan2.1"))
            plan = self.wan2gp_connector.build_job_plan(
                prompt,
                confined_out,
                workspace_root,
                model_family=model_family,
                platform_name=self.platform_name,
            )
            return {
                "ok": True,
                "backend_requested": backend,
                "backend_used": "wan2gp_plan",
                "fallback_reason": None,
                "gpu_used": False,
                "executed": False,
                "paid_usd": 0.0,
                "requires_consent": requires_consent,
                "likeness_triggers": likeness_triggers,
                "consent_verified": consent_record is not None,
                "consent": consent_record,
                "output_dir": str(confined_out),
                "job_plan": plan,
                "charter_section": CHARTER_SECTION,
                "handsfree_level": HANDSFREE_LEVEL,
                "data_class_max": DATA_CLASS_MAX,
                "registry_entry": REGISTRY_ENTRY,
            }

        if backend == "offline_svg":
            return self._run_offline_svg(
                prompt=prompt,
                output_dir=confined_out,
                workspace_root=workspace_root,
                backend_requested=backend,
                backend_used="offline_svg",
                fallback_reason=None,
                requires_consent=requires_consent,
                likeness_triggers=likeness_triggers,
                consent_record=consent_record,
                layout=layout,
                variations=variations,
                seed=seed,
                size=size,
            )

        # backend in {"auto", "comfyui"}
        if self.offline_switch:
            if allow_fallback:
                return self._run_offline_svg(
                    prompt=prompt,
                    output_dir=confined_out,
                    workspace_root=workspace_root,
                    backend_requested=backend,
                    backend_used="offline_svg_fallback",
                    fallback_reason="offline_switch_enabled",
                    requires_consent=requires_consent,
                    likeness_triggers=likeness_triggers,
                    consent_record=consent_record,
                    layout=layout,
                    variations=variations,
                    seed=seed,
                    size=size,
                )
            raise ComfyUIOfflineError("offline_switch_enabled: ComfyUI refused (fail-closed)")

        health = self.comfy_connector.probe_health()
        if not health.get("reachable"):
            reason = str(health.get("reason") or "comfyui_unreachable")
            if allow_fallback:
                return self._run_offline_svg(
                    prompt=prompt,
                    output_dir=confined_out,
                    workspace_root=workspace_root,
                    backend_requested=backend,
                    backend_used="offline_svg_fallback",
                    fallback_reason=reason,
                    requires_consent=requires_consent,
                    likeness_triggers=likeness_triggers,
                    consent_record=consent_record,
                    layout=layout,
                    variations=variations,
                    seed=seed,
                    size=size,
                )
            raise ComfyUIOfflineError(f"ComfyUI unreachable ({reason}); fail-closed")

        if raw_graph is None:
            workflow_graph: dict[str, Any] = {
                "prompt_text": prompt,
                "source": REGISTRY_ENTRY,
                "output_dir": str(confined_out),
            }
        else:
            workflow_graph = raw_graph

        min_free_mib_raw = request.get("min_free_mib", 8000)
        if isinstance(min_free_mib_raw, bool):
            raise MediaGenError("min_free_mib must be an integer")
        min_free_mib = max(2048, int(min_free_mib_raw))
        restore_incumbent = request.get("restore_incumbent", True)
        if not isinstance(restore_incumbent, bool):
            raise MediaGenError("restore_incumbent must be a bool")

        raw_hist_timeout = request.get(
            "history_timeout_sec",
            getattr(self.comfy_connector, "history_timeout_sec", DEFAULT_COMFY_HISTORY_TIMEOUT_SEC),
        )
        raw_hist_poll = request.get(
            "history_poll_interval_sec",
            getattr(self.comfy_connector, "history_poll_interval_sec", DEFAULT_COMFY_HISTORY_POLL_SEC),
        )
        if (
            isinstance(raw_hist_timeout, bool)
            or not isinstance(raw_hist_timeout, (int, float))
            or not math.isfinite(float(raw_hist_timeout))
        ):
            raise MediaGenError("history_timeout_sec must be a finite positive number")
        if (
            isinstance(raw_hist_poll, bool)
            or not isinstance(raw_hist_poll, (int, float))
            or not math.isfinite(float(raw_hist_poll))
        ):
            raise MediaGenError("history_poll_interval_sec must be a finite positive number")
        history_timeout_sec = max(0.05, min(600.0, float(raw_hist_timeout)))
        history_poll_interval_sec = max(0.005, min(5.0, float(raw_hist_poll)))

        session_factory = gpu_session_fn if gpu_session_fn is not None else vram_swap.exclusive_gpu_session
        with session_factory(
            "comfyui-mediagen",
            min_free_mib=min_free_mib,
            restore_incumbent=restore_incumbent,
        ) as session:
            conn = self.comfy_connector
            if hasattr(conn, "submit_prompt") and callable(conn.submit_prompt):
                comfy_result = conn.submit_prompt(workflow_graph)
            elif isinstance(conn, ComfyUIConnector) or hasattr(conn, "base_url"):
                comfy_result = _post_comfyui_prompt(
                    conn.base_url,
                    workflow_graph,
                    float(getattr(conn, "timeout_sec", 2.0)),
                )
            else:
                raise MediaGenError(
                    "comfy_connector must implement submit_prompt or expose a validated loopback base_url"
                )

            already_completed = isinstance(comfy_result, dict) and (
                comfy_result.get("completed") is True or comfy_result.get("status") == "completed"
            )
            prompt_id = _extract_prompt_id(comfy_result)
            if prompt_id is not None and not already_completed:
                has_poll_hook = hasattr(conn, "poll_history") and callable(conn.poll_history)
                base_url = getattr(conn, "base_url", None) or (
                    comfy_result.get("base_url") if isinstance(comfy_result, dict) else None
                )
                timeout_sec = float(getattr(conn, "timeout_sec", 2.0))
                if has_poll_hook or base_url:
                    deadline = time.monotonic() + history_timeout_sec
                    polls = 0
                    last_err: Exception | None = None
                    while True:
                        polls += 1
                        try:
                            if has_poll_hook:
                                hist = conn.poll_history(prompt_id)
                            else:
                                hist = _get_comfyui_history(str(base_url), prompt_id, timeout_sec)
                            last_err = None
                        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
                            hist = None
                            last_err = exc
                        if _is_comfyui_history_completed(hist, prompt_id):
                            if isinstance(comfy_result, dict):
                                comfy_result = {
                                    **comfy_result,
                                    "status": "completed",
                                    "completed": True,
                                    "prompt_id": prompt_id,
                                    "history": hist,
                                    "history_polls": polls,
                                }
                            break
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            detail = f" ({type(last_err).__name__}: {last_err})" if last_err is not None else ""
                            raise ComfyUIOfflineError(
                                f"ComfyUI job {prompt_id!r} did not complete within {history_timeout_sec:.2f}s{detail}"
                            )
                        time.sleep(min(history_poll_interval_sec, remaining))

            voice_preserved = bool(
                session.get("voice_slice_preserved", True) if isinstance(session, dict) else True
            )
            session_target = (
                session.get("target_model", "comfyui-mediagen")
                if isinstance(session, dict)
                else "comfyui-mediagen"
            )

        return {
            "ok": True,
            "backend_requested": backend,
            "backend_used": "comfyui",
            "fallback_reason": None,
            "gpu_used": True,
            "paid_usd": 0.0,
            "vram_session_entered": True,
            "vram_session_target": session_target,
            "voice_slice_preserved": voice_preserved,
            "requires_consent": requires_consent,
            "likeness_triggers": likeness_triggers,
            "consent_verified": consent_record is not None,
            "consent": consent_record,
            "output_dir": str(confined_out),
            "result": comfy_result,
            "charter_section": CHARTER_SECTION,
            "handsfree_level": HANDSFREE_LEVEL,
            "data_class_max": DATA_CLASS_MAX,
            "registry_entry": REGISTRY_ENTRY,
        }


def mediagen_status(
    workspace_root: str | os.PathLike[str] | None = None,
    *,
    comfy_connector: ComfyUIConnector | None = None,
    wan2gp_connector: Wan2GPConnector | None = None,
    offline_switch: bool = False,
    platform_name: str | None = None,
) -> dict[str, Any]:
    """Read-only availability snapshot for Focus 15 MediaGen backends and B3 bridge contract."""
    comfy = comfy_connector if comfy_connector is not None else ComfyUIConnector(offline_mode=bool(offline_switch))
    wan = wan2gp_connector if wan2gp_connector is not None else Wan2GPConnector()
    if offline_switch:
        comfy_repo = getattr(comfy, "repo_path", COMFYUI_ROOT)
        comfy_health = {
            "reachable": False,
            "fail_closed": True,
            "reason": "offline_switch_enabled",
            "base_url": getattr(comfy, "base_url", "http://127.0.0.1:8188"),
            "repo_present": Path(comfy_repo).is_dir() if comfy_repo is not None else False,
            "license": getattr(comfy, "LICENSE", ComfyUIConnector.LICENSE),
        }
    else:
        comfy_health = comfy.probe_health()
    wan_info = wan.inspect_installation(platform_name=platform_name)
    return {
        "ok": True,
        "tool": "f15_mediagen",
        "module": "adapters_factory.f15_mediagen",
        "spec_status": "declarative_target_spec",
        "coordinator_sockets_required": 0,
        "coordinator_sockets_note": (
            "Target guest posture; when offline_switch=True coordinator makes zero socket calls."
        ),
        "host_probe_uses_loopback_when_online": True,
        "charter_section": CHARTER_SECTION,
        "handsfree_level": HANDSFREE_LEVEL,
        "data_class_max": DATA_CLASS_MAX,
        "registry_entry": REGISTRY_ENTRY,
        "workspace_root": str(workspace_root) if workspace_root is not None else None,
        "offline_switch": bool(offline_switch),
        "paid_usd": 0.0,
        "comfyui": comfy_health,
        "wan2gp": wan_info,
        "offline_svg_fallback": {
            "available": True,
            "engine": "pillow+svg",
            "gpu_used": False,
            "paid_usd": 0.0,
        },
        "bridge": {
            "spec_status": "declarative_target_spec",
            "service_name": BRIDGE_SERVICE_NAME,
            "coordinator_sockets_required": 0,
            "coordinator_sockets_note": (
                "Target guest posture; when offline_switch=True coordinator makes zero socket calls."
            ),
            "host_probe_uses_loopback_when_online": True,
            "listen": BRIDGE_SOCKET_PATH,
            "apparmor_transition": f"Px -> {BRIDGE_LIBEXEC_PATH}",
            "offline_switch_kills": True,
        },
    }


__all__ = [
    "A67ConsentStore",
    "BRIDGE_LIBEXEC_PATH",
    "BRIDGE_SERVICE_NAME",
    "BRIDGE_SOCKET_PATH",
    "BRIDGE_UPSTREAM_ALLOWLIST",
    "CHARTER_SECTION",
    "CONSENT_DB_NAME",
    "ConsentRequiredError",
    "DATA_CLASS_MAX",
    "DEFAULT_COMFY_HISTORY_POLL_SEC",
    "DEFAULT_COMFY_HISTORY_TIMEOUT_SEC",
    "GuestLicenseRefusedError",
    "HANDSFREE_LEVEL",
    "MAX_IMAGE_DIM",
    "MAX_IMAGE_PIXELS",
    "MAX_PROMPT_CHARS",
    "MAX_WORKFLOW_DEPTH",
    "MAX_WORKFLOW_ELEMENTS",
    "MIN_IMAGE_DIM",
    "MediaGenError",
    "MediaGenRouter",
    "REGISTRY_ENTRY",
    "VALID_BACKENDS",
    "VALID_CONSENT_SCOPES",
    "WAN2GP_LICENSE",
    "WAN2GP_PINNED_COMMIT",
    "WAN2GP_ROOT",
    "Wan2GPConnector",
    "detect_likeness_triggers",
    "mediagen_bridge_spec",
    "mediagen_status",
    "scan_workflow_graph_likeness",
]
