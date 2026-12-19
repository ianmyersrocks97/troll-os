"""Focus 12 Wave 1 Lane 1: W12 full 26-capability & 11-system-area deterministic smoke suite.

Charter §12 module header. Stdlib-only (works identically on Windows Python 3.11 and Debian 13
Python 3.13); zero network calls, zero model calls, fail-closed SQLite WAL persistence.
Delegates the 6 W09c starter capabilities (C02, C03, C07, C08, C09, C20) directly to
``capability_smoke.py`` and implements real deterministic zero-model smoke panels for all 20
remaining capabilities and all 11 system areas.
Spec v4 §7.1 W12, §§10.3-10.6, U16, T37, T39.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import hmac
import json
import math
import os
import re
import sqlite3
import stat
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from . import capability_smoke as _w09c
from .sqlite_ledger import assert_local_sqlite_path

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

# Exact catalog ordering from scaffold/config/pantheon_slots.yaml
ALL_CAPABILITY_IDS: tuple[str, ...] = (
    "hive:cap:C01",
    "hive:cap:C02",
    "hive:cap:C03",
    "hive:cap:C04",
    "hive:cap:C05",
    "hive:cap:C06",
    "hive:cap:C07",
    "hive:cap:C08",
    "hive:cap:C09",
    "hive:cap:C10",
    "hive:cap:C11",
    "hive:cap:C12",
    "hive:cap:C13",
    "hive:cap:C14",
    "hive:cap:C15",
    "hive:cap:C16",
    "hive:cap:C17",
    "hive:cap:C18",
    "hive:cap:C19",
    "hive:cap:C20",
    "hive:cap:C21",
    "hive:cap:C22",
    "hive:cap:C23",
    "hive:cap:C24",
    "hive:cap:C25",
    "hive:cap:C26",
)

W09C_DELEGATED_CAPABILITY_IDS: tuple[str, ...] = tuple(_w09c.W09C_CAPABILITY_IDS)

W12_NEW_CAPABILITY_IDS: tuple[str, ...] = tuple(
    cid for cid in ALL_CAPABILITY_IDS if cid not in W09C_DELEGATED_CAPABILITY_IDS
)

ALL_SYSTEM_AREA_IDS: tuple[str, ...] = (
    "hive:sys:SYS01",
    "hive:sys:SYS02",
    "hive:sys:SYS03",
    "hive:sys:SYS04",
    "hive:sys:SYS05",
    "hive:sys:SYS06",
    "hive:sys:SYS07",
    "hive:sys:SYS08",
    "hive:sys:SYS09",
    "hive:sys:SYS10",
    "hive:sys:SYS11",
)

ALL_TARGET_IDS: tuple[str, ...] = ALL_CAPABILITY_IDS + ALL_SYSTEM_AREA_IDS

CAPABILITY_NAMES: dict[str, str] = {
    "hive:cap:C01": "Language generation",
    "hive:cap:C02": "Mathematical reasoning",
    "hive:cap:C03": "Programming",
    "hive:cap:C04": "Prompt routing",
    "hive:cap:C05": "Classification",
    "hive:cap:C06": "Memory embeddings",
    "hive:cap:C07": "Search re-ranking",
    "hive:cap:C08": "Information extraction",
    "hive:cap:C09": "Contradiction detection",
    "hive:cap:C10": "Summarization",
    "hive:cap:C11": "Translation",
    "hive:cap:C12": "Object detection",
    "hive:cap:C13": "Image classification",
    "hive:cap:C14": "Image segmentation",
    "hive:cap:C15": "Visual depth perception",
    "hive:cap:C16": "Facial landmarks",
    "hive:cap:C17": "Gesture recognition",
    "hive:cap:C18": "Body tracking",
    "hive:cap:C19": "Video understanding",
    "hive:cap:C20": "Document recognition",
    "hive:cap:C21": "Speech detection",
    "hive:cap:C22": "Wake-word detection",
    "hive:cap:C23": "Speech recognition",
    "hive:cap:C24": "Speech synthesis",
    "hive:cap:C25": "Environmental audio",
    "hive:cap:C26": "Noise suppression",
}

SYSTEM_AREA_NAMES: dict[str, str] = {
    "hive:sys:SYS01": "Planning and decomposition",
    "hive:sys:SYS02": "Tool execution and media generation",
    "hive:sys:SYS03": "Research and evidence synthesis",
    "hive:sys:SYS04": "Learning and retention",
    "hive:sys:SYS05": "Model/component discovery and acquisition",
    "hive:sys:SYS06": "Modular specialization",
    "hive:sys:SYS07": "Scheduling and continuity",
    "hive:sys:SYS08": "Multimodal fusion",
    "hive:sys:SYS09": "Permissions, privacy and recovery",
    "hive:sys:SYS10": "Personalization and portability",
    "hive:sys:SYS11": "Optimization and capability evolution",
}

TARGET_NAMES: dict[str, str] = {**CAPABILITY_NAMES, **SYSTEM_AREA_NAMES}

# Strict T37/T39 honesty: mark every capability/system area whose live execution inherently
# requires neural model weights or physical sensing/audio/camera hardware.
REQUIRES_LIVE_HARDWARE_OR_WEIGHTS: dict[str, bool] = {
    "hive:cap:C01": True,
    "hive:cap:C02": False,
    "hive:cap:C03": False,
    "hive:cap:C04": False,
    "hive:cap:C05": True,
    "hive:cap:C06": True,
    "hive:cap:C07": False,
    "hive:cap:C08": False,
    "hive:cap:C09": False,
    "hive:cap:C10": True,
    "hive:cap:C11": True,
    "hive:cap:C12": True,
    "hive:cap:C13": True,
    "hive:cap:C14": True,
    "hive:cap:C15": True,
    "hive:cap:C16": True,
    "hive:cap:C17": True,
    "hive:cap:C18": True,
    "hive:cap:C19": True,
    "hive:cap:C20": False,
    "hive:cap:C21": True,
    "hive:cap:C22": True,
    "hive:cap:C23": True,
    "hive:cap:C24": True,
    "hive:cap:C25": True,
    "hive:cap:C26": True,
    "hive:sys:SYS01": False,
    "hive:sys:SYS02": True,
    "hive:sys:SYS03": False,
    "hive:sys:SYS04": False,
    "hive:sys:SYS05": True,
    "hive:sys:SYS06": True,
    "hive:sys:SYS07": False,
    "hive:sys:SYS08": True,
    "hive:sys:SYS09": False,
    "hive:sys:SYS10": False,
    "hive:sys:SYS11": True,
}

SMOKE_SCOPE_W09C = _w09c.SMOKE_SCOPE
SMOKE_SCOPE_CONTRACT = "w12-deterministic-contract-smoke"
SMOKE_SCOPE_DETERMINISTIC = "w12-deterministic-smoke"
SMOKE_VERIFIER = "deterministic.exact"
SMOKE_MANIFEST = "implementation/focus12-w12-smoke-publication.json"
PUBLICATION_SCHEMA = "hive-w12-smoke-publication-v1"

REQUIRED_CASE_KINDS: tuple[str, ...] = ("positive", "negative", "malformed", "fault")
MIN_CASES_PER_PANEL = 4
ALLOWED_SMOKE_READINESS: tuple[str, ...] = ("UNKNOWN", "SMOKE_PASSED", "INCONCLUSIVE", "BLOCKED")
DEFAULT_BUSY_TIMEOUT_MS = 30_000
GENESIS_HASH = "0" * 64
MAX_FUTURE_AS_OF_DAYS = 1

DOMAIN_W12_SMOKE_ENTRY = b"hive.v4.w12-smoke-entry-v1\x00"
DOMAIN_W12_SMOKE_TIP = b"hive.v4.w12-smoke-tip-v1\x00"
assert DOMAIN_W12_SMOKE_ENTRY != DOMAIN_W12_SMOKE_TIP

TIP_ANCHOR_SCHEMA = "w12-tip-anchor-v1"
SMOKE_KEY_SUFFIX = ".smoke_key"
TIP_ANCHOR_SUFFIX = ".tip_anchor"


def target_kind(target_id: str) -> str:
    if target_id in CAPABILITY_NAMES:
        return "capability"
    if target_id in SYSTEM_AREA_NAMES:
        return "system_area"
    raise ValueError(f"unknown target_id: {target_id!r}")


def target_scope(target_id: str) -> str:
    if target_id not in TARGET_NAMES:
        raise ValueError(f"unknown target_id: {target_id!r}")
    if target_id in W09C_DELEGATED_CAPABILITY_IDS:
        return SMOKE_SCOPE_W09C
    if REQUIRES_LIVE_HARDWARE_OR_WEIGHTS[target_id]:
        return SMOKE_SCOPE_CONTRACT
    return SMOKE_SCOPE_DETERMINISTIC


TARGET_SCOPES: dict[str, str] = {tid: target_scope(tid) for tid in ALL_TARGET_IDS}

_DATE_RE = re.compile(r"\A\d{4}-\d{2}-\d{2}\Z")
_SHA256_RE = re.compile(r"\A[0-9a-f]{64}\Z")
_BCP47_RE = re.compile(r"^[a-z]{2,3}(?:-[A-Z]{2})?$")
_PLACEHOLDER_RE = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}|%[sd]|`[^`]+`")
_TEMPLATE_VAR_RE = re.compile(r"\{\{([A-Za-z_][A-Za-z0-9_]*)\}\}")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SHELL_META_RE = re.compile(r"(?:[;|`]|\$\(|&&|\|\|)")
_DANGEROUS_TAG_RE = re.compile(r"(?i)<\s*(?:script|iframe|object|embed)\b")
_PRIVATE_PATH_RE = re.compile(
    r"(?:(?<![A-Za-z])[A-Za-z]:[\\/]|\\|/home/|/Users/|/root/|~/)"
)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_WORD_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset({
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "is", "are", "was",
    "were", "be", "by", "at", "it", "this", "that", "as", "from",
})
_VALID_MARKERS = frozenset({"OBS", "VER", "MEM", "INF", "HYP", "SIM", "DRM", "DIS", "UNK", "REF"})
_VALID_DATA_CLASSES = frozenset({"P0", "P1", "P2", "P3"})
_VALID_EDITIONS = frozenset({"edition.butler", "edition.genie", "edition.pantheon"})
_VALID_PACKS = frozenset({"plain", "greek", "starship"})


class TamperDetectedError(ValueError):
    """Raised fail-closed when a persisted W12 smoke run fails receipt or readiness checks."""


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _canonical_bytes(obj: Any) -> bytes:
    return _canonical_json(obj).encode("utf-8")


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _reject_links(path: Path) -> None:
    """Fail closed on symlinks or Windows junctions/reparse points and directories."""
    reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    for p in (path, *path.parents):
        st = None
        try:
            st = os.lstat(p)
        except OSError:
            st = None
        is_reparse = bool(
            st is not None
            and (stat.S_ISLNK(st.st_mode) or (getattr(st, "st_file_attributes", 0) & reparse_attr))
        )
        if is_reparse or os.path.islink(p):
            raise PermissionError(f"symlink/junction refused: {p}")
    if path.exists() and path.is_dir():
        raise ValueError(f"db_path points to a directory: {path}")


def _reject_sidecar_links(db_path: Path) -> None:
    reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    for suffix in ("-wal", "-shm", SMOKE_KEY_SUFFIX, TIP_ANCHOR_SUFFIX):
        sidecar = Path(f"{db_path}{suffix}")
        try:
            st = os.lstat(sidecar)
        except OSError:
            continue
        is_reparse = bool(
            stat.S_ISLNK(st.st_mode) or (getattr(st, "st_file_attributes", 0) & reparse_attr)
        )
        if is_reparse or os.path.islink(sidecar):
            raise PermissionError(f"symlink/junction refused: {sidecar}")


def _make_case(case_id: str, kind: str, fn: Callable[[], tuple[bool, str]]) -> dict[str, Any]:
    if kind not in REQUIRED_CASE_KINDS:
        raise ValueError(f"invalid case kind {kind!r}")
    t0 = time.perf_counter()
    try:
        passed, detail = fn()
        passed = bool(passed)
        detail_str = str(detail)
    except Exception as exc:  # pragma: no cover - defensive fail-closed guard
        passed = False
        detail_str = f"unhandled_exception:{type(exc).__name__}"
    duration_ms = round(max(0.0, (time.perf_counter() - t0) * 1000.0), 3)
    return {
        "case_id": case_id,
        "kind": kind,
        "passed": passed,
        "detail": detail_str,
        "duration_ms": duration_ms,
    }


def evaluate_w12_panel_readiness(
    cases: list[dict[str, Any]],
    *,
    model_calls: int = 0,
    runner_fault: bool = False,
    min_cases: int = MIN_CASES_PER_PANEL,
) -> str:
    """Strict T37/T39 readiness scorer. Never inflates above SMOKE_PASSED."""
    if runner_fault:
        return "BLOCKED"
    if not _is_int(model_calls) or model_calls != 0:
        return "INCONCLUSIVE"
    if not isinstance(cases, list) or len(cases) < min_cases:
        return "INCONCLUSIVE"
    seen_kinds: set[str] = set()
    for c in cases:
        if not isinstance(c, dict):
            return "INCONCLUSIVE"
        kind = c.get("kind")
        passed = c.get("passed")
        if kind not in REQUIRED_CASE_KINDS or not isinstance(passed, bool):
            return "INCONCLUSIVE"
        seen_kinds.add(kind)
        if not passed:
            return "INCONCLUSIVE"
    if not set(REQUIRED_CASE_KINDS).issubset(seen_kinds):
        return "INCONCLUSIVE"
    return "SMOKE_PASSED"


def _softmax(scores: list[float]) -> list[float]:
    m = max(scores)
    exps = [math.exp(s - m) for s in scores]
    total = sum(exps)
    return [e / total for e in exps]


# ================================================================================================
# W12 Capability Panels (20 remaining capabilities beyond W09c)
# ================================================================================================

# ---- C01: Language generation ------------------------------------------------------------------
def validate_generation_contract(
    template: Any,
    *,
    variables: dict[str, str] | None = None,
    max_tokens: int = 128,
    max_chars: int = 2048,
) -> dict[str, Any]:
    """Deterministically sanitize a prompt template and enforce token/character budgets."""
    if not isinstance(template, str):
        return {"ok": False, "error": "non_string_prompt"}
    if "\x00" in template:
        return {"ok": False, "error": "nul_byte_fault"}
    if not _is_int(max_tokens) or max_tokens <= 0 or not _is_int(max_chars) or max_chars <= 0:
        return {"ok": False, "error": "invalid_budget"}
    if len(template) > max_chars:
        return {"ok": False, "error": "oversized_prompt"}
    if not template.strip():
        return {"ok": False, "error": "empty_prompt"}

    vars_map = variables or {}
    if not isinstance(vars_map, dict):
        return {"ok": False, "error": "invalid_variables_type"}
    rendered = template
    for match in _TEMPLATE_VAR_RE.finditer(template):
        key = match.group(1)
        if key not in vars_map:
            return {"ok": False, "error": f"unresolved_template_var:{key}"}
        val = vars_map[key]
        if not isinstance(val, str) or "\x00" in val:
            return {"ok": False, "error": "invalid_template_value"}
        rendered = rendered.replace(match.group(0), val)

    sanitized = _CONTROL_CHAR_RE.sub("", rendered).strip()
    if len(sanitized) > max_chars:
        return {"ok": False, "error": "oversized_prompt"}
    est_tokens = max(1, math.ceil(len(sanitized) / 4))
    if est_tokens > max_tokens:
        return {"ok": False, "error": "token_budget_exceeded", "estimated_tokens": est_tokens}
    return {
        "ok": True,
        "sanitized_prompt": sanitized,
        "estimated_tokens": est_tokens,
        "remaining_tokens": max_tokens - est_tokens,
    }


def run_c01_panel() -> list[dict[str, Any]]:
    def _pos():
        res = validate_generation_contract(
            "Summarize {{topic}} in {{limit}} bullets.\x07",
            variables={"topic": "backup rotation", "limit": "three"},
            max_tokens=32,
        )
        ok = (
            res.get("ok") is True
            and "\x07" not in res["sanitized_prompt"]
            and "backup rotation" in res["sanitized_prompt"]
            and res["estimated_tokens"] <= 32
        )
        return ok, f"tokens={res.get('estimated_tokens')}"

    def _neg():
        over_tok = validate_generation_contract("word " * 120, max_tokens=20)
        over_chr = validate_generation_contract("a" * 300, max_chars=128)
        ok = over_tok.get("error") == "token_budget_exceeded" and over_chr.get("error") == "oversized_prompt"
        return ok, f"refused={over_tok.get('error')},{over_chr.get('error')}"

    def _mal():
        empty = validate_generation_contract("   ")
        missing = validate_generation_contract("Explain {{missing_key}} concisely.")
        ok = empty.get("error") == "empty_prompt" and missing.get("error") == "unresolved_template_var:missing_key"
        return ok, f"malformed={empty.get('error')},{missing.get('error')}"

    def _flt():
        nul = validate_generation_contract("hello\x00world")
        none_in = validate_generation_contract(None)
        ok = nul.get("error") == "nul_byte_fault" and none_in.get("error") == "non_string_prompt"
        return ok, f"faults={nul.get('error')},{none_in.get('error')}"

    return [
        _make_case("C01-01", "positive", _pos),
        _make_case("C01-02", "negative", _neg),
        _make_case("C01-03", "malformed", _mal),
        _make_case("C01-04", "fault", _flt),
    ]


# ---- C04: Prompt routing -----------------------------------------------------------------------
_TIER0_INTENTS = frozenset({"math_exact", "csv_table", "ast_check", "policy_check", "workflow_dag"})
_TIER1_INTENTS = frozenset({"language_draft", "vision_analyze", "speech_transcribe", "summary_gen"})


def route_prompt_deterministic(request: Any) -> dict[str, Any]:
    """Deterministically route intents between Tier-0 RULES and Tier-1 RELAY with P0 egress lock."""
    if not isinstance(request, dict):
        return {"ok": False, "error": "routing_fault:non_dict"}
    intent = request.get("intent")
    data_class = request.get("data_class", "P0")
    modality = request.get("modality", "text")
    egress = request.get("egress", "local")
    budget_tier = request.get("budget_tier", 0)

    if not isinstance(intent, str) or not intent.strip():
        return {"ok": False, "error": "malformed_intent"}
    if data_class not in _VALID_DATA_CLASSES:
        return {"ok": False, "error": "malformed_data_class"}
    if modality not in ("text", "image", "audio", "multimodal"):
        return {"ok": False, "error": "malformed_modality"}
    if egress not in ("local", "external"):
        return {"ok": False, "error": "malformed_egress"}
    if not _is_int(budget_tier) or budget_tier < 0:
        return {"ok": False, "error": "routing_fault:invalid_budget_tier"}

    if data_class == "P0" and egress == "external":
        return {"ok": False, "error": "p0_egress_refused"}
    if intent in _TIER0_INTENTS:
        return {"ok": True, "tier": 0, "topology": "RULES", "egress": "local"}
    if intent in _TIER1_INTENTS:
        if budget_tier < 1:
            return {"ok": False, "error": "budget_tier_insufficient"}
        return {"ok": True, "tier": 1, "topology": "RELAY", "egress": egress}
    return {"ok": False, "error": "unknown_intent"}


def run_c04_panel() -> list[dict[str, Any]]:
    def _pos():
        r0 = route_prompt_deterministic({"intent": "math_exact", "data_class": "P0", "budget_tier": 0})
        r1 = route_prompt_deterministic(
            {"intent": "vision_analyze", "data_class": "P1", "modality": "image", "budget_tier": 1}
        )
        ok = (
            r0.get("ok") is True and r0["tier"] == 0 and r0["topology"] == "RULES"
            and r1.get("ok") is True and r1["tier"] == 1 and r1["topology"] == "RELAY"
        )
        return ok, f"tier0={r0.get('topology')} tier1={r1.get('topology')}"

    def _neg():
        p0_speech = route_prompt_deterministic(
            {"intent": "speech_transcribe", "data_class": "P0", "modality": "audio", "egress": "external", "budget_tier": 1}
        )
        low_budget = route_prompt_deterministic(
            {"intent": "language_draft", "data_class": "P1", "budget_tier": 0}
        )
        ok = p0_speech.get("error") == "p0_egress_refused" and low_budget.get("error") == "budget_tier_insufficient"
        return ok, f"blocked={p0_speech.get('error')},{low_budget.get('error')}"

    def _mal():
        bad_intent = route_prompt_deterministic({"intent": "", "data_class": "P0"})
        bad_dc = route_prompt_deterministic({"intent": "math_exact", "data_class": "P9"})
        ok = bad_intent.get("error") == "malformed_intent" and bad_dc.get("error") == "malformed_data_class"
        return ok, f"malformed={bad_intent.get('error')},{bad_dc.get('error')}"

    def _flt():
        non_dict = route_prompt_deterministic(["math_exact"])
        bad_tier = route_prompt_deterministic({"intent": "math_exact", "budget_tier": -1})
        ok = non_dict.get("error") == "routing_fault:non_dict" and bad_tier.get("error") == "routing_fault:invalid_budget_tier"
        return ok, f"faults={non_dict.get('error')},{bad_tier.get('error')}"

    return [
        _make_case("C04-01", "positive", _pos),
        _make_case("C04-02", "negative", _neg),
        _make_case("C04-03", "malformed", _mal),
        _make_case("C04-04", "fault", _flt),
    ]


# ---- C05: Classification -----------------------------------------------------------------------
def classify_deterministic(
    features: Any,
    taxonomy_weights: Any,
    *,
    min_confidence: float = 0.6,
    min_margin: float = 0.1,
) -> dict[str, Any]:
    """Deterministic linear classifier with softmax confidence and tie-margin enforcement."""
    if not isinstance(features, list) or not features:
        return {"ok": False, "error": "malformed_features"}
    if not isinstance(taxonomy_weights, dict) or len(taxonomy_weights) < 2:
        return {"ok": False, "error": "malformed_taxonomy"}
    if not all(_is_finite_number(x) for x in features):
        return {"ok": False, "error": "non_finite_feature"}

    labels = sorted(taxonomy_weights.keys())
    logits: list[float] = []
    for label in labels:
        weights = taxonomy_weights[label]
        if not isinstance(weights, list) or len(weights) != len(features):
            return {"ok": False, "error": "dimension_mismatch"}
        if not all(_is_finite_number(w) for w in weights):
            return {"ok": False, "error": "non_finite_weight"}
        logits.append(sum(float(f) * float(w) for f, w in zip(features, weights)))

    probs = _softmax(logits)
    ranked = sorted(zip(labels, probs), key=lambda pair: (-pair[1], pair[0]))
    top_label, top_prob = ranked[0]
    second_prob = ranked[1][1]
    margin = top_prob - second_prob
    if margin < min_margin:
        return {"ok": False, "error": "ambiguous_tie", "top_label": top_label, "margin": round(margin, 6)}
    if top_prob < min_confidence:
        return {"ok": False, "error": "below_threshold", "top_label": top_label, "confidence": round(top_prob, 6)}
    return {
        "ok": True,
        "label": top_label,
        "confidence": round(top_prob, 6),
        "margin": round(margin, 6),
        "scores": {lbl: round(p, 6) for lbl, p in ranked},
    }


def run_c05_panel() -> list[dict[str, Any]]:
    weights = {
        "billing": [2.0, -0.5, 0.1],
        "support": [-0.5, 2.0, 0.2],
        "security": [0.1, 0.1, 2.2],
    }

    def _pos():
        res = classify_deterministic([1.5, 0.0, 0.0], weights)
        ok = res.get("ok") is True and res["label"] == "billing" and res["confidence"] >= 0.6
        return ok, f"label={res.get('label')} conf={res.get('confidence')}"

    def _neg():
        tie = classify_deterministic([1.0, 1.0, 0.0], weights)
        low = classify_deterministic([0.1, 0.0, 0.0], weights, min_confidence=0.8, min_margin=0.01)
        ok = tie.get("error") == "ambiguous_tie" and low.get("error") == "below_threshold"
        return ok, f"refused={tie.get('error')},{low.get('error')}"

    def _mal():
        dim = classify_deterministic([1.0, 2.0], weights)
        empty = classify_deterministic([], weights)
        ok = dim.get("error") == "dimension_mismatch" and empty.get("error") == "malformed_features"
        return ok, f"malformed={dim.get('error')},{empty.get('error')}"

    def _flt():
        nan_f = classify_deterministic([float("nan"), 1.0, 0.0], weights)
        inf_f = classify_deterministic([float("inf"), 1.0, 0.0], weights)
        ok = nan_f.get("error") == "non_finite_feature" and inf_f.get("error") == "non_finite_feature"
        return ok, f"faults={nan_f.get('error')},{inf_f.get('error')}"

    return [
        _make_case("C05-01", "positive", _pos),
        _make_case("C05-02", "negative", _neg),
        _make_case("C05-03", "malformed", _mal),
        _make_case("C05-04", "fault", _flt),
    ]


# ---- C06: Memory embeddings --------------------------------------------------------------------
def normalize_embedding(vec: Any) -> dict[str, Any]:
    """Deterministically L2-normalize a finite numeric embedding vector."""
    if not isinstance(vec, list):
        return {"ok": False, "error": "malformed_vector:not_list"}
    if not vec:
        return {"ok": False, "error": "malformed_vector:empty"}
    if not all(_is_finite_number(x) for x in vec):
        return {"ok": False, "error": "non_finite_vector"}
    norm = math.sqrt(sum(float(x) * float(x) for x in vec))
    if norm == 0.0:
        return {"ok": False, "error": "zero_norm_vector"}
    unit = [float(x) / norm for x in vec]
    return {"ok": True, "unit": unit, "norm": norm}


def cosine_similarity(vec_a: Any, vec_b: Any) -> dict[str, Any]:
    """Compute exact bounded cosine similarity [-1.0, 1.0] with fail-closed validation."""
    na = normalize_embedding(vec_a)
    if not na["ok"]:
        return na
    nb = normalize_embedding(vec_b)
    if not nb["ok"]:
        return nb
    if len(na["unit"]) != len(nb["unit"]):
        return {"ok": False, "error": "dimension_mismatch"}
    dot = sum(a * b for a, b in zip(na["unit"], nb["unit"]))
    clamped = max(-1.0, min(1.0, dot))
    return {"ok": True, "similarity": clamped}


def run_c06_panel() -> list[dict[str, Any]]:
    def _pos():
        norm = normalize_embedding([3.0, 4.0])
        sim_same = cosine_similarity([3.0, 4.0], [6.0, 8.0])
        sim_orth = cosine_similarity([1.0, 0.0], [0.0, 1.0])
        sim_opp = cosine_similarity([1.0, -2.0], [-1.0, 2.0])
        unit_len = math.sqrt(sum(v * v for v in norm.get("unit", []))) if norm.get("ok") else 0.0
        ok = (
            norm.get("ok") is True
            and abs(unit_len - 1.0) < 1e-9
            and abs(sim_same.get("similarity", 0.0) - 1.0) < 1e-9
            and abs(sim_orth.get("similarity", 1.0)) < 1e-9
            and abs(sim_opp.get("similarity", 0.0) + 1.0) < 1e-9
        )
        return ok, f"unit_norm={unit_len:.6f} same={sim_same.get('similarity'):.4f}"

    def _neg():
        dim = cosine_similarity([1.0, 2.0, 3.0], [1.0, 2.0])
        zero = normalize_embedding([0.0, 0.0, 0.0])
        ok = dim.get("error") == "dimension_mismatch" and zero.get("error") == "zero_norm_vector"
        return ok, f"refused={dim.get('error')},{zero.get('error')}"

    def _mal():
        empty = normalize_embedding([])
        bad_type = normalize_embedding("1,2,3")
        ok = empty.get("error") == "malformed_vector:empty" and bad_type.get("error") == "malformed_vector:not_list"
        return ok, f"malformed={empty.get('error')},{bad_type.get('error')}"

    def _flt():
        nan_v = cosine_similarity([float("nan"), 1.0], [1.0, 0.0])
        bool_v = normalize_embedding([True, 1.0])
        ok = nan_v.get("error") == "non_finite_vector" and bool_v.get("error") == "non_finite_vector"
        return ok, f"faults={nan_v.get('error')},{bool_v.get('error')}"

    return [
        _make_case("C06-01", "positive", _pos),
        _make_case("C06-02", "negative", _neg),
        _make_case("C06-03", "malformed", _mal),
        _make_case("C06-04", "fault", _flt),
    ]


# ---- C10: Summarization ------------------------------------------------------------------------
def extractive_summary_contract(
    text: Any,
    *,
    max_sentences: int = 2,
    max_chars: int = 240,
) -> dict[str, Any]:
    """Deterministic extractive summarizer with source sentence index provenance."""
    if not isinstance(text, str):
        return {"ok": False, "error": "non_string_text"}
    if "\x00" in text:
        return {"ok": False, "error": "nul_byte_fault"}
    if not text.strip():
        return {"ok": False, "error": "empty_text"}
    if not _is_int(max_sentences) or max_sentences <= 0:
        return {"ok": False, "error": "invalid_max_sentences"}
    if not _is_int(max_chars) or max_chars < 16:
        return {"ok": False, "error": "budget_too_small"}

    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(text.strip()) if s.strip()]
    if not sentences:
        return {"ok": False, "error": "empty_text"}

    freq: dict[str, int] = {}
    for sent in sentences:
        for tok in _WORD_RE.findall(sent.lower()):
            if tok not in _STOPWORDS:
                freq[tok] = freq.get(tok, 0) + 1

    scored: list[tuple[int, int, str]] = []
    for idx, sent in enumerate(sentences):
        toks = [t for t in _WORD_RE.findall(sent.lower()) if t not in _STOPWORDS]
        score = sum(freq.get(t, 0) for t in set(toks))
        scored.append((score, idx, sent))

    top = sorted(scored, key=lambda item: (-item[0], item[1]))[:max_sentences]
    top_ordered = sorted(top, key=lambda item: item[1])
    selected_indices: list[int] = []
    selected_sents: list[str] = []
    total_len = 0
    for _, idx, sent in top_ordered:
        added_len = len(sent) + (1 if selected_sents else 0)
        if total_len + added_len <= max_chars:
            selected_indices.append(idx)
            selected_sents.append(sent)
            total_len += added_len

    if not selected_sents:
        return {"ok": False, "error": "cannot_fit_within_budget"}
    summary = " ".join(selected_sents)
    return {
        "ok": True,
        "summary": summary,
        "source_indices": selected_indices,
        "compression_ratio": round(len(summary) / len(text.strip()), 4),
    }


def run_c10_panel() -> list[dict[str, Any]]:
    sample = (
        "SQLite WAL journals preserve write durability across unexpected power cuts. "
        "Checkpoints flush pages from the WAL sidecar back into the main database file. "
        "Daily backups verify SHA-256 digests before archiving snapshots. "
        "Operators review weekly ledger integrity reports."
    )

    def _pos():
        res = extractive_summary_contract(sample, max_sentences=2, max_chars=180)
        ok = (
            res.get("ok") is True
            and len(res["source_indices"]) == 2
            and len(res["summary"]) <= 180
            and res["compression_ratio"] < 1.0
        )
        return ok, f"indices={res.get('source_indices')} ratio={res.get('compression_ratio')}"

    def _neg():
        tiny = extractive_summary_contract(sample, max_sentences=1, max_chars=8)
        impossible = extractive_summary_contract(sample, max_sentences=1, max_chars=20)
        ok = tiny.get("error") == "budget_too_small" and impossible.get("error") == "cannot_fit_within_budget"
        return ok, f"refused={tiny.get('error')},{impossible.get('error')}"

    def _mal():
        empty = extractive_summary_contract("   ")
        bad_n = extractive_summary_contract(sample, max_sentences=0)
        ok = empty.get("error") == "empty_text" and bad_n.get("error") == "invalid_max_sentences"
        return ok, f"malformed={empty.get('error')},{bad_n.get('error')}"

    def _flt():
        nul = extractive_summary_contract("Good text.\x00Bad tail.")
        bad_t = extractive_summary_contract(42)
        ok = nul.get("error") == "nul_byte_fault" and bad_t.get("error") == "non_string_text"
        return ok, f"faults={nul.get('error')},{bad_t.get('error')}"

    return [
        _make_case("C10-01", "positive", _pos),
        _make_case("C10-02", "negative", _neg),
        _make_case("C10-03", "malformed", _mal),
        _make_case("C10-04", "fault", _flt),
    ]


# ---- C11: Translation --------------------------------------------------------------------------
def validate_translation_contract(
    source_text: Any,
    source_lang: Any,
    target_lang: Any,
    *,
    translated_text: Any = None,
    max_length_ratio: float = 3.0,
) -> dict[str, Any]:
    """Deterministically validate BCP-47 language pair, placeholder preservation, and length ratio."""
    if not isinstance(source_text, str):
        return {"ok": False, "error": "non_string_source"}
    if "\x00" in source_text:
        return {"ok": False, "error": "nul_byte_fault"}
    if not source_text.strip():
        return {"ok": False, "error": "empty_source"}
    if not isinstance(source_lang, str) or not _BCP47_RE.match(source_lang):
        return {"ok": False, "error": "malformed_source_lang"}
    if not isinstance(target_lang, str) or not _BCP47_RE.match(target_lang):
        return {"ok": False, "error": "malformed_target_lang"}
    if source_lang == target_lang:
        return {"ok": False, "error": "same_language_noop"}

    src_placeholders = sorted(_PLACEHOLDER_RE.findall(source_text))
    if translated_text is None:
        return {"ok": True, "pair": f"{source_lang}->{target_lang}", "placeholders": src_placeholders}
    if not isinstance(translated_text, str):
        return {"ok": False, "error": "non_string_translation"}
    if "\x00" in translated_text:
        return {"ok": False, "error": "nul_byte_fault"}
    if not translated_text.strip():
        return {"ok": False, "error": "empty_translation"}

    dst_placeholders = sorted(_PLACEHOLDER_RE.findall(translated_text))
    if src_placeholders != dst_placeholders:
        return {"ok": False, "error": "placeholder_mismatch", "expected": src_placeholders, "got": dst_placeholders}
    ratio = len(translated_text.strip()) / max(1, len(source_text.strip()))
    if ratio > max_length_ratio or ratio < (1.0 / max_length_ratio):
        return {"ok": False, "error": "length_ratio_out_of_bounds", "ratio": round(ratio, 3)}
    return {
        "ok": True,
        "pair": f"{source_lang}->{target_lang}",
        "placeholders": src_placeholders,
        "length_ratio": round(ratio, 3),
    }


def run_c11_panel() -> list[dict[str, Any]]:
    def _pos():
        res = validate_translation_contract(
            "Found {count} verified files in `archive`.",
            "en",
            "es",
            translated_text="Se encontraron {count} archivos verificados en `archive`.",
        )
        ok = res.get("ok") is True and res["placeholders"] == ["`archive`", "{count}"]
        return ok, f"pair={res.get('pair')} ratio={res.get('length_ratio')}"

    def _neg():
        dropped = validate_translation_contract(
            "Found {count} items.", "en", "es", translated_text="Se encontraron elementos."
        )
        noop = validate_translation_contract("Hello world.", "en", "en")
        ok = dropped.get("error") == "placeholder_mismatch" and noop.get("error") == "same_language_noop"
        return ok, f"refused={dropped.get('error')},{noop.get('error')}"

    def _mal():
        bad_lang = validate_translation_contract("Hello", "english!!!", "fr")
        empty = validate_translation_contract("   ", "en", "fr")
        ok = bad_lang.get("error") == "malformed_source_lang" and empty.get("error") == "empty_source"
        return ok, f"malformed={bad_lang.get('error')},{empty.get('error')}"

    def _flt():
        nul = validate_translation_contract("Hi\x00there", "en", "de")
        bad_t = validate_translation_contract(None, "en", "de")
        ok = nul.get("error") == "nul_byte_fault" and bad_t.get("error") == "non_string_source"
        return ok, f"faults={nul.get('error')},{bad_t.get('error')}"

    return [
        _make_case("C11-01", "positive", _pos),
        _make_case("C11-02", "negative", _neg),
        _make_case("C11-03", "malformed", _mal),
        _make_case("C11-04", "fault", _flt),
    ]


# ---- C12: Object detection ---------------------------------------------------------------------
def _box_iou(a: list[float], b: list[float]) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    return inter / max(1e-12, area_a + area_b - inter)


def validate_and_nms_detections(
    detections: Any,
    *,
    frame_width: int,
    frame_height: int,
    iou_threshold: float = 0.5,
    score_threshold: float = 0.25,
) -> dict[str, Any]:
    """Validate bounding boxes within frame bounds and perform deterministic per-class NMS."""
    if not _is_int(frame_width) or frame_width <= 0 or not _is_int(frame_height) or frame_height <= 0:
        return {"ok": False, "error": "invalid_frame_dimensions"}
    if not isinstance(detections, list):
        return {"ok": False, "error": "malformed_detections"}

    valid: list[dict[str, Any]] = []
    for det in detections:
        if not isinstance(det, dict):
            return {"ok": False, "error": "malformed_detection_item"}
        label = det.get("label")
        score = det.get("score")
        box = det.get("bbox")
        if not isinstance(label, str) or not label.strip():
            return {"ok": False, "error": "malformed_label"}
        if not _is_finite_number(score) or not (0.0 <= float(score) <= 1.0):
            return {"ok": False, "error": "invalid_score"}
        if not isinstance(box, list) or len(box) != 4:
            return {"ok": False, "error": "malformed_bbox"}
        if not all(_is_finite_number(c) for c in box):
            return {"ok": False, "error": "non_finite_bbox"}
        x1, y1, x2, y2 = (float(c) for c in box)
        if x1 >= x2 or y1 >= y2:
            return {"ok": False, "error": "inverted_bbox"}
        if x1 < 0.0 or y1 < 0.0 or x2 > frame_width or y2 > frame_height:
            return {"ok": False, "error": "bbox_out_of_bounds"}
        if float(score) >= score_threshold:
            valid.append({"label": label, "score": float(score), "bbox": [x1, y1, x2, y2]})

    valid.sort(key=lambda d: (-d["score"], d["label"], d["bbox"]))
    kept: list[dict[str, Any]] = []
    for cand in valid:
        if any(
            k["label"] == cand["label"] and _box_iou(k["bbox"], cand["bbox"]) >= iou_threshold
            for k in kept
        ):
            continue
        kept.append(cand)
    return {"ok": True, "kept": kept, "suppressed": len(valid) - len(kept)}


def run_c12_panel() -> list[dict[str, Any]]:
    def _pos():
        dets = [
            {"label": "mug", "score": 0.92, "bbox": [10, 10, 110, 110]},
            {"label": "mug", "score": 0.78, "bbox": [15, 12, 112, 112]},
            {"label": "book", "score": 0.85, "bbox": [200, 50, 320, 220]},
            {"label": "pen", "score": 0.12, "bbox": [350, 10, 390, 40]},
        ]
        res = validate_and_nms_detections(dets, frame_width=640, frame_height=480)
        labels = [d["label"] for d in res.get("kept", [])]
        ok = res.get("ok") is True and labels == ["mug", "book"] and res["suppressed"] == 1
        return ok, f"kept={labels} suppressed={res.get('suppressed')}"

    def _neg():
        oob = validate_and_nms_detections(
            [{"label": "mug", "score": 0.9, "bbox": [10, 10, 700, 100]}],
            frame_width=640,
            frame_height=480,
        )
        bad_score = validate_and_nms_detections(
            [{"label": "mug", "score": 1.5, "bbox": [10, 10, 50, 50]}],
            frame_width=640,
            frame_height=480,
        )
        ok = oob.get("error") == "bbox_out_of_bounds" and bad_score.get("error") == "invalid_score"
        return ok, f"refused={oob.get('error')},{bad_score.get('error')}"

    def _mal():
        inv = validate_and_nms_detections(
            [{"label": "mug", "score": 0.8, "bbox": [100, 10, 50, 60]}],
            frame_width=640,
            frame_height=480,
        )
        nolbl = validate_and_nms_detections(
            [{"label": "", "score": 0.8, "bbox": [10, 10, 50, 50]}],
            frame_width=640,
            frame_height=480,
        )
        ok = inv.get("error") == "inverted_bbox" and nolbl.get("error") == "malformed_label"
        return ok, f"malformed={inv.get('error')},{nolbl.get('error')}"

    def _flt():
        nan_b = validate_and_nms_detections(
            [{"label": "mug", "score": 0.8, "bbox": [float("nan"), 10, 50, 50]}],
            frame_width=640,
            frame_height=480,
        )
        bad_dim = validate_and_nms_detections([], frame_width=0, frame_height=480)
        ok = nan_b.get("error") == "non_finite_bbox" and bad_dim.get("error") == "invalid_frame_dimensions"
        return ok, f"faults={nan_b.get('error')},{bad_dim.get('error')}"

    return [
        _make_case("C12-01", "positive", _pos),
        _make_case("C12-02", "negative", _neg),
        _make_case("C12-03", "malformed", _mal),
        _make_case("C12-04", "fault", _flt),
    ]


# ---- C13: Image classification -----------------------------------------------------------------
def validate_image_classification(
    image_meta: Any,
    logits: Any,
    labels: Any,
    *,
    top_k: int = 3,
) -> dict[str, Any]:
    """Validate image tensor metadata and produce calibrated softmax top-k predictions."""
    if not isinstance(image_meta, dict):
        return {"ok": False, "error": "corrupt_image_meta"}
    w, h, ch = image_meta.get("width"), image_meta.get("height"), image_meta.get("channels")
    if not _is_int(w) or w <= 0 or not _is_int(h) or h <= 0:
        return {"ok": False, "error": "invalid_image_dimensions"}
    if not _is_int(ch) or ch not in (1, 3, 4):
        return {"ok": False, "error": "unsupported_channel_count"}
    if not _is_int(top_k) or top_k <= 0:
        return {"ok": False, "error": "invalid_top_k"}
    if not isinstance(logits, list) or not isinstance(labels, list) or not logits:
        return {"ok": False, "error": "malformed_logits_or_labels"}
    if len(logits) != len(labels):
        return {"ok": False, "error": "label_logit_length_mismatch"}
    if not all(isinstance(lbl, str) and lbl.strip() for lbl in labels):
        return {"ok": False, "error": "malformed_labels"}
    if not all(_is_finite_number(x) for x in logits):
        return {"ok": False, "error": "non_finite_logit"}

    probs = _softmax([float(x) for x in logits])
    ranked = sorted(zip(labels, probs), key=lambda pair: (-pair[1], pair[0]))
    return {
        "ok": True,
        "top_k": [{"label": lbl, "prob": round(p, 6)} for lbl, p in ranked[:top_k]],
        "prob_sum": round(sum(probs), 6),
    }


def run_c13_panel() -> list[dict[str, Any]]:
    meta = {"width": 224, "height": 224, "channels": 3}

    def _pos():
        res = validate_image_classification(meta, [3.2, 0.4, -0.5, 1.1], ["cat", "dog", "bird", "fox"], top_k=2)
        ok = (
            res.get("ok") is True
            and res["top_k"][0]["label"] == "cat"
            and len(res["top_k"]) == 2
            and abs(res["prob_sum"] - 1.0) < 1e-5
        )
        return ok, f"top1={res.get('top_k', [{}])[0]}"

    def _neg():
        bad_ch = validate_image_classification({"width": 224, "height": 224, "channels": 7}, [1.0], ["cat"])
        mismatch = validate_image_classification(meta, [1.0, 2.0], ["cat"])
        ok = bad_ch.get("error") == "unsupported_channel_count" and mismatch.get("error") == "label_logit_length_mismatch"
        return ok, f"refused={bad_ch.get('error')},{mismatch.get('error')}"

    def _mal():
        neg_dim = validate_image_classification({"width": -10, "height": 224, "channels": 3}, [1.0], ["cat"])
        bad_k = validate_image_classification(meta, [1.0], ["cat"], top_k=0)
        ok = neg_dim.get("error") == "invalid_image_dimensions" and bad_k.get("error") == "invalid_top_k"
        return ok, f"malformed={neg_dim.get('error')},{bad_k.get('error')}"

    def _flt():
        nan_l = validate_image_classification(meta, [float("nan"), 1.0], ["cat", "dog"])
        corrupt = validate_image_classification("not_meta", [1.0], ["cat"])
        ok = nan_l.get("error") == "non_finite_logit" and corrupt.get("error") == "corrupt_image_meta"
        return ok, f"faults={nan_l.get('error')},{corrupt.get('error')}"

    return [
        _make_case("C13-01", "positive", _pos),
        _make_case("C13-02", "negative", _neg),
        _make_case("C13-03", "malformed", _mal),
        _make_case("C13-04", "fault", _flt),
    ]


# ---- C14: Image segmentation -------------------------------------------------------------------
def validate_segmentation_mask(
    mask: Any,
    *,
    num_classes: int,
    width: int,
    height: int,
    reference_mask: Any = None,
) -> dict[str, Any]:
    """Validate 2D integer pixel class mask, area ratios, and optional binary foreground Dice."""
    if not _is_int(num_classes) or num_classes <= 0 or not _is_int(width) or width <= 0 or not _is_int(height) or height <= 0:
        return {"ok": False, "error": "invalid_mask_spec"}
    if not isinstance(mask, list) or len(mask) != height:
        return {"ok": False, "error": "malformed_mask_height"}

    counts: dict[int, int] = {}
    for row in mask:
        if not isinstance(row, list) or len(row) != width:
            return {"ok": False, "error": "malformed_mask_width"}
        for px in row:
            if not _is_int(px):
                return {"ok": False, "error": "non_integer_pixel"}
            if px < 0 or px >= num_classes:
                return {"ok": False, "error": "class_id_out_of_range"}
            counts[px] = counts.get(px, 0) + 1

    total = width * height
    coverage = {str(cid): round(cnt / total, 6) for cid, cnt in sorted(counts.items())}
    dice = None
    if reference_mask is not None:
        if not isinstance(reference_mask, list) or len(reference_mask) != height:
            return {"ok": False, "error": "reference_shape_mismatch"}
        inter = 0
        fg_pred = 0
        fg_ref = 0
        for r_pred, r_ref in zip(mask, reference_mask):
            if not isinstance(r_ref, list) or len(r_ref) != width:
                return {"ok": False, "error": "reference_shape_mismatch"}
            for p_val, g_val in zip(r_pred, r_ref):
                p_fg = p_val > 0
                g_fg = g_val > 0
                if p_fg:
                    fg_pred += 1
                if g_fg:
                    fg_ref += 1
                if p_fg and g_fg:
                    inter += 1
        dice = 1.0 if (fg_pred + fg_ref) == 0 else round((2.0 * inter) / (fg_pred + fg_ref), 6)
    return {"ok": True, "pixel_count": total, "coverage": coverage, "foreground_dice": dice}


def run_c14_panel() -> list[dict[str, Any]]:
    good_mask = [
        [0, 0, 1, 1],
        [0, 1, 1, 2],
        [0, 1, 2, 2],
        [0, 0, 2, 2],
    ]

    def _pos():
        res = validate_segmentation_mask(good_mask, num_classes=3, width=4, height=4, reference_mask=good_mask)
        ok = (
            res.get("ok") is True
            and res["pixel_count"] == 16
            and res["foreground_dice"] == 1.0
            and abs(sum(res["coverage"].values()) - 1.0) < 1e-5
        )
        return ok, f"coverage={res.get('coverage')} dice={res.get('foreground_dice')}"

    def _neg():
        bad_cls = validate_segmentation_mask([[0, 5], [0, 1]], num_classes=3, width=2, height=2)
        bad_w = validate_segmentation_mask([[0, 1, 0], [0, 1]], num_classes=3, width=2, height=2)
        ok = bad_cls.get("error") == "class_id_out_of_range" and bad_w.get("error") == "malformed_mask_width"
        return ok, f"refused={bad_cls.get('error')},{bad_w.get('error')}"

    def _mal():
        empty = validate_segmentation_mask([], num_classes=2, width=2, height=2)
        bad_spec = validate_segmentation_mask([[0]], num_classes=0, width=1, height=1)
        ok = empty.get("error") == "malformed_mask_height" and bad_spec.get("error") == "invalid_mask_spec"
        return ok, f"malformed={empty.get('error')},{bad_spec.get('error')}"

    def _flt():
        bool_px = validate_segmentation_mask([[True, 0], [0, 1]], num_classes=2, width=2, height=2)
        nan_px = validate_segmentation_mask([[float("nan"), 0], [0, 1]], num_classes=2, width=2, height=2)
        ok = bool_px.get("error") == "non_integer_pixel" and nan_px.get("error") == "non_integer_pixel"
        return ok, f"faults={bool_px.get('error')},{nan_px.get('error')}"

    return [
        _make_case("C14-01", "positive", _pos),
        _make_case("C14-02", "negative", _neg),
        _make_case("C14-03", "malformed", _mal),
        _make_case("C14-04", "fault", _flt),
    ]


# ---- C15: Visual depth perception --------------------------------------------------------------
def validate_depth_map(
    disparity_grid: Any,
    *,
    focal_px: float = 500.0,
    baseline_m: float = 0.12,
    min_meters: float = 0.2,
    max_meters: float = 40.0,
) -> dict[str, Any]:
    """Deterministically convert stereo disparity to metric depth Z=(f*B)/d with physical bounds."""
    if not _is_finite_number(focal_px) or focal_px <= 0 or not _is_finite_number(baseline_m) or baseline_m <= 0:
        return {"ok": False, "error": "invalid_calibration"}
    if not isinstance(disparity_grid, list) or not disparity_grid:
        return {"ok": False, "error": "malformed_depth_grid"}
    width = None
    depths: list[float] = []
    for row in disparity_grid:
        if not isinstance(row, list) or not row:
            return {"ok": False, "error": "malformed_depth_grid"}
        if width is None:
            width = len(row)
        elif len(row) != width:
            return {"ok": False, "error": "ragged_depth_grid"}
        for d in row:
            if not _is_finite_number(d):
                return {"ok": False, "error": "non_finite_disparity"}
            if float(d) == 0.0:
                return {"ok": False, "error": "zero_disparity_fault"}
            if float(d) < 0.0:
                return {"ok": False, "error": "negative_disparity_refused"}
            z = (float(focal_px) * float(baseline_m)) / float(d)
            if z < min_meters or z > max_meters:
                return {"ok": False, "error": "depth_out_of_sensor_range", "depth_m": round(z, 4)}
            depths.append(z)
    depths.sort()
    return {
        "ok": True,
        "min_depth_m": round(depths[0], 4),
        "max_depth_m": round(depths[-1], 4),
        "median_depth_m": round(depths[len(depths) // 2], 4),
        "pixels": len(depths),
    }


def run_c15_panel() -> list[dict[str, Any]]:
    def _pos():
        res = validate_depth_map([[12.0, 20.0], [30.0, 15.0]], focal_px=500.0, baseline_m=0.12)
        ok = (
            res.get("ok") is True
            and abs(res["min_depth_m"] - 2.0) < 1e-6
            and abs(res["max_depth_m"] - 5.0) < 1e-6
        )
        return ok, f"range=[{res.get('min_depth_m')},{res.get('max_depth_m')}]m"

    def _neg():
        neg = validate_depth_map([[-5.0, 10.0]])
        far = validate_depth_map([[0.5, 10.0]], max_meters=40.0)
        ok = neg.get("error") == "negative_disparity_refused" and far.get("error") == "depth_out_of_sensor_range"
        return ok, f"refused={neg.get('error')},{far.get('error')}"

    def _mal():
        zero = validate_depth_map([[0.0, 10.0]])
        ragged = validate_depth_map([[10.0, 12.0], [10.0]])
        ok = zero.get("error") == "zero_disparity_fault" and ragged.get("error") == "ragged_depth_grid"
        return ok, f"malformed={zero.get('error')},{ragged.get('error')}"

    def _flt():
        nan_d = validate_depth_map([[float("nan"), 10.0]])
        bad_cal = validate_depth_map([[10.0]], focal_px=float("inf"))
        ok = nan_d.get("error") == "non_finite_disparity" and bad_cal.get("error") == "invalid_calibration"
        return ok, f"faults={nan_d.get('error')},{bad_cal.get('error')}"

    return [
        _make_case("C15-01", "positive", _pos),
        _make_case("C15-02", "negative", _neg),
        _make_case("C15-03", "malformed", _mal),
        _make_case("C15-04", "fault", _flt),
    ]


# ---- C16: Facial landmarks ---------------------------------------------------------------------
_CANONICAL_FACE_POINTS = ("left_eye", "right_eye", "nose_tip", "mouth_left", "mouth_right")


def validate_facial_landmarks(
    landmarks: Any,
    *,
    frame_width: int,
    frame_height: int,
) -> dict[str, Any]:
    """Validate canonical 5-point facial landmarks for frame bounds and geometric invariants."""
    if not _is_int(frame_width) or frame_width <= 0 or not _is_int(frame_height) or frame_height <= 0:
        return {"ok": False, "error": "invalid_frame_dimensions"}
    if not isinstance(landmarks, dict):
        return {"ok": False, "error": "corrupt_landmarks_payload"}
    if set(landmarks.keys()) != set(_CANONICAL_FACE_POINTS):
        return {"ok": False, "error": "malformed_landmark_schema"}

    pts: dict[str, tuple[float, float]] = {}
    for name in _CANONICAL_FACE_POINTS:
        val = landmarks[name]
        if not isinstance(val, (list, tuple)) or len(val) != 2:
            return {"ok": False, "error": "malformed_coordinate_pair"}
        x, y = val[0], val[1]
        if not _is_finite_number(x) or not _is_finite_number(y):
            return {"ok": False, "error": "non_finite_coordinate"}
        fx, fy = float(x), float(y)
        if fx < 0.0 or fy < 0.0 or fx > frame_width or fy > frame_height:
            return {"ok": False, "error": "landmark_out_of_bounds"}
        pts[name] = (fx, fy)

    le, re_pt = pts["left_eye"], pts["right_eye"]
    inter_ocular = math.hypot(re_pt[0] - le[0], re_pt[1] - le[1])
    if inter_ocular <= 1.0:
        return {"ok": False, "error": "collapsed_inter_ocular_distance"}
    eye_y = 0.5 * (le[1] + re_pt[1])
    mouth_y = 0.5 * (pts["mouth_left"][1] + pts["mouth_right"][1])
    if not (eye_y < pts["nose_tip"][1] < mouth_y):
        return {"ok": False, "error": "inverted_facial_geometry"}
    return {"ok": True, "inter_ocular_px": round(inter_ocular, 3)}


def run_c16_panel() -> list[dict[str, Any]]:
    good_face = {
        "left_eye": [180, 140],
        "right_eye": [260, 142],
        "nose_tip": [220, 190],
        "mouth_left": [190, 240],
        "mouth_right": [250, 240],
    }

    def _pos():
        res = validate_facial_landmarks(good_face, frame_width=640, frame_height=480)
        ok = res.get("ok") is True and res["inter_ocular_px"] > 70.0
        return ok, f"inter_ocular={res.get('inter_ocular_px')}px"

    def _neg():
        collapsed = dict(good_face, right_eye=[180, 140])
        inverted = dict(good_face, mouth_left=[190, 100], mouth_right=[250, 100])
        r1 = validate_facial_landmarks(collapsed, frame_width=640, frame_height=480)
        r2 = validate_facial_landmarks(inverted, frame_width=640, frame_height=480)
        ok = r1.get("error") == "collapsed_inter_ocular_distance" and r2.get("error") == "inverted_facial_geometry"
        return ok, f"refused={r1.get('error')},{r2.get('error')}"

    def _mal():
        missing = {"left_eye": [180, 140], "right_eye": [260, 142]}
        bad_pair = dict(good_face, nose_tip=[220])
        r1 = validate_facial_landmarks(missing, frame_width=640, frame_height=480)
        r2 = validate_facial_landmarks(bad_pair, frame_width=640, frame_height=480)
        ok = r1.get("error") == "malformed_landmark_schema" and r2.get("error") == "malformed_coordinate_pair"
        return ok, f"malformed={r1.get('error')},{r2.get('error')}"

    def _flt():
        nan_pt = dict(good_face, nose_tip=[float("nan"), 190])
        bad_payload = validate_facial_landmarks([], frame_width=640, frame_height=480)
        r1 = validate_facial_landmarks(nan_pt, frame_width=640, frame_height=480)
        ok = r1.get("error") == "non_finite_coordinate" and bad_payload.get("error") == "corrupt_landmarks_payload"
        return ok, f"faults={r1.get('error')},{bad_payload.get('error')}"

    return [
        _make_case("C16-01", "positive", _pos),
        _make_case("C16-02", "negative", _neg),
        _make_case("C16-03", "malformed", _mal),
        _make_case("C16-04", "fault", _flt),
    ]


# ---- C17: Gesture recognition ------------------------------------------------------------------
def classify_gesture_sequence(
    trajectory: Any,
    *,
    min_frames: int = 3,
    min_displacement: float = 25.0,
) -> dict[str, Any]:
    """Deterministically classify a 2D motion trajectory into directional swipe gestures."""
    if not isinstance(trajectory, list) or len(trajectory) < min_frames:
        return {"ok": False, "error": "malformed_trajectory_length"}
    pts: list[tuple[float, float, float]] = []
    prev_t: float | None = None
    for frame in trajectory:
        if not isinstance(frame, dict) or not {"t_ms", "x", "y"}.issubset(frame.keys()):
            return {"ok": False, "error": "malformed_trajectory_frame"}
        t_ms, x, y = frame["t_ms"], frame["x"], frame["y"]
        if not (_is_finite_number(t_ms) and _is_finite_number(x) and _is_finite_number(y)):
            return {"ok": False, "error": "non_finite_trajectory"}
        ft, fx, fy = float(t_ms), float(x), float(y)
        if prev_t is not None and ft <= prev_t:
            return {"ok": False, "error": "non_monotonic_timestamp"}
        prev_t = ft
        pts.append((ft, fx, fy))

    dx = pts[-1][1] - pts[0][1]
    dy = pts[-1][2] - pts[0][2]
    disp = math.hypot(dx, dy)
    if disp < min_displacement:
        return {"ok": False, "error": "below_displacement_threshold", "displacement": round(disp, 3)}
    if abs(dx) >= abs(dy):
        gesture = "swipe_right" if dx > 0 else "swipe_left"
    else:
        gesture = "swipe_down" if dy > 0 else "swipe_up"
    return {"ok": True, "gesture": gesture, "displacement": round(disp, 3), "duration_ms": round(pts[-1][0] - pts[0][0], 3)}


def run_c17_panel() -> list[dict[str, Any]]:
    def _pos():
        seq = [
            {"t_ms": 0, "x": 100, "y": 200},
            {"t_ms": 50, "x": 140, "y": 202},
            {"t_ms": 100, "x": 185, "y": 201},
        ]
        res = classify_gesture_sequence(seq)
        ok = res.get("ok") is True and res["gesture"] == "swipe_right" and res["displacement"] > 80.0
        return ok, f"gesture={res.get('gesture')} disp={res.get('displacement')}"

    def _neg():
        jitter = [
            {"t_ms": 0, "x": 100, "y": 200},
            {"t_ms": 30, "x": 102, "y": 201},
            {"t_ms": 60, "x": 101, "y": 199},
        ]
        backwards_t = [
            {"t_ms": 100, "x": 100, "y": 200},
            {"t_ms": 50, "x": 150, "y": 200},
            {"t_ms": 120, "x": 200, "y": 200},
        ]
        r1 = classify_gesture_sequence(jitter)
        r2 = classify_gesture_sequence(backwards_t)
        ok = r1.get("error") == "below_displacement_threshold" and r2.get("error") == "non_monotonic_timestamp"
        return ok, f"refused={r1.get('error')},{r2.get('error')}"

    def _mal():
        short = classify_gesture_sequence([{"t_ms": 0, "x": 0, "y": 0}])
        bad_key = classify_gesture_sequence([{"t_ms": 0, "x": 0}, {"t_ms": 1, "x": 1}, {"t_ms": 2, "x": 2}])
        ok = short.get("error") == "malformed_trajectory_length" and bad_key.get("error") == "malformed_trajectory_frame"
        return ok, f"malformed={short.get('error')},{bad_key.get('error')}"

    def _flt():
        nan_seq = [
            {"t_ms": 0, "x": 10, "y": 10},
            {"t_ms": 10, "x": float("nan"), "y": 10},
            {"t_ms": 20, "x": 60, "y": 10},
        ]
        res = classify_gesture_sequence(nan_seq)
        ok = res.get("error") == "non_finite_trajectory"
        return ok, f"fault={res.get('error')}"

    return [
        _make_case("C17-01", "positive", _pos),
        _make_case("C17-02", "negative", _neg),
        _make_case("C17-03", "malformed", _mal),
        _make_case("C17-04", "fault", _flt),
    ]


# ---- C18: Body tracking ------------------------------------------------------------------------
_REQUIRED_JOINTS = ("head", "neck", "left_shoulder", "right_shoulder", "hip_center")


def validate_body_skeleton(
    joints: Any,
    *,
    frame_width: int,
    frame_height: int,
    prev_joints: dict[str, dict[str, float]] | None = None,
    max_jump_px: float = 120.0,
) -> dict[str, Any]:
    """Validate 2D skeleton joints, visibility bounds, torso geometry, and temporal continuity."""
    if not isinstance(joints, dict):
        return {"ok": False, "error": "corrupt_skeleton_payload"}
    if not set(_REQUIRED_JOINTS).issubset(joints.keys()):
        return {"ok": False, "error": "missing_required_joint"}

    parsed: dict[str, tuple[float, float, float]] = {}
    for name in _REQUIRED_JOINTS:
        j = joints[name]
        if not isinstance(j, dict) or not {"x", "y", "vis"}.issubset(j.keys()):
            return {"ok": False, "error": "malformed_joint_entry"}
        x, y, vis = j["x"], j["y"], j["vis"]
        if not (_is_finite_number(x) and _is_finite_number(y) and _is_finite_number(vis)):
            return {"ok": False, "error": "non_finite_joint"}
        fx, fy, fvis = float(x), float(y), float(vis)
        if not (0.0 <= fvis <= 1.0):
            return {"ok": False, "error": "invalid_visibility"}
        if fx < 0.0 or fy < 0.0 or fx > frame_width or fy > frame_height:
            return {"ok": False, "error": "joint_out_of_bounds"}
        parsed[name] = (fx, fy, fvis)

    torso_len = math.hypot(
        parsed["hip_center"][0] - parsed["neck"][0],
        parsed["hip_center"][1] - parsed["neck"][1],
    )
    if torso_len <= 1.0:
        return {"ok": False, "error": "degenerate_torso_length"}

    max_delta = 0.0
    if prev_joints is not None:
        for name in _REQUIRED_JOINTS:
            if name in prev_joints:
                px, py = float(prev_joints[name]["x"]), float(prev_joints[name]["y"])
                delta = math.hypot(parsed[name][0] - px, parsed[name][1] - py)
                max_delta = max(max_delta, delta)
                if delta > max_jump_px:
                    return {"ok": False, "error": "temporal_teleport_fault", "joint": name, "delta_px": round(delta, 2)}
    return {"ok": True, "torso_px": round(torso_len, 2), "max_motion_px": round(max_delta, 2)}


def run_c18_panel() -> list[dict[str, Any]]:
    base = {
        "head": {"x": 320, "y": 80, "vis": 0.98},
        "neck": {"x": 320, "y": 130, "vis": 0.97},
        "left_shoulder": {"x": 270, "y": 140, "vis": 0.95},
        "right_shoulder": {"x": 370, "y": 140, "vis": 0.95},
        "hip_center": {"x": 320, "y": 280, "vis": 0.92},
    }
    moved = {k: {"x": v["x"] + 8, "y": v["y"] + 4, "vis": v["vis"]} for k, v in base.items()}

    def _pos():
        res = validate_body_skeleton(moved, frame_width=640, frame_height=480, prev_joints=base)
        ok = res.get("ok") is True and res["torso_px"] == 150.0 and res["max_motion_px"] < 15.0
        return ok, f"torso={res.get('torso_px')}px motion={res.get('max_motion_px')}px"

    def _neg():
        teleported = dict(base, head={"x": 580, "y": 80, "vis": 0.98})
        bad_vis = dict(base, neck={"x": 320, "y": 130, "vis": 1.4})
        r1 = validate_body_skeleton(teleported, frame_width=640, frame_height=480, prev_joints=base)
        r2 = validate_body_skeleton(bad_vis, frame_width=640, frame_height=480)
        ok = r1.get("error") == "temporal_teleport_fault" and r2.get("error") == "invalid_visibility"
        return ok, f"refused={r1.get('error')},{r2.get('error')}"

    def _mal():
        missing = {k: v for k, v in base.items() if k != "hip_center"}
        bad_entry = dict(base, head={"x": 320})
        r1 = validate_body_skeleton(missing, frame_width=640, frame_height=480)
        r2 = validate_body_skeleton(bad_entry, frame_width=640, frame_height=480)
        ok = r1.get("error") == "missing_required_joint" and r2.get("error") == "malformed_joint_entry"
        return ok, f"malformed={r1.get('error')},{r2.get('error')}"

    def _flt():
        nan_j = dict(base, head={"x": float("nan"), "y": 80, "vis": 0.9})
        r1 = validate_body_skeleton(nan_j, frame_width=640, frame_height=480)
        r2 = validate_body_skeleton("corrupt", frame_width=640, frame_height=480)
        ok = r1.get("error") == "non_finite_joint" and r2.get("error") == "corrupt_skeleton_payload"
        return ok, f"faults={r1.get('error')},{r2.get('error')}"

    return [
        _make_case("C18-01", "positive", _pos),
        _make_case("C18-02", "negative", _neg),
        _make_case("C18-03", "malformed", _mal),
        _make_case("C18-04", "fault", _flt),
    ]


# ---- C19: Video understanding ------------------------------------------------------------------
def validate_video_timeline(
    segments: Any,
    *,
    duration_s: float,
    fps: float,
) -> dict[str, Any]:
    """Validate sorted non-overlapping video scene segments and map exact frame indices."""
    if not _is_finite_number(duration_s) or duration_s <= 0 or not _is_finite_number(fps) or fps <= 0:
        return {"ok": False, "error": "invalid_stream_metadata"}
    if not isinstance(segments, list) or not segments:
        return {"ok": False, "error": "malformed_segments"}

    prev_end = 0.0
    covered = 0.0
    indexed: list[dict[str, Any]] = []
    for seg in segments:
        if not isinstance(seg, dict) or not {"start_s", "end_s", "label"}.issubset(seg.keys()):
            return {"ok": False, "error": "malformed_segment_entry"}
        s, e, lbl = seg["start_s"], seg["end_s"], seg["label"]
        if not (_is_finite_number(s) and _is_finite_number(e)):
            return {"ok": False, "error": "non_finite_timestamp"}
        if not isinstance(lbl, str) or not lbl.strip():
            return {"ok": False, "error": "malformed_segment_label"}
        fs, fe = float(s), float(e)
        if fs < 0.0 or fs >= fe:
            return {"ok": False, "error": "inverted_segment"}
        if fe > float(duration_s):
            return {"ok": False, "error": "segment_exceeds_duration"}
        if fs < prev_end:
            return {"ok": False, "error": "overlapping_segments"}
        prev_end = fe
        covered += fe - fs
        indexed.append({
            "label": lbl,
            "start_frame": int(round(fs * float(fps))),
            "end_frame": int(round(fe * float(fps))),
        })
    return {
        "ok": True,
        "segments": indexed,
        "coverage_ratio": round(covered / float(duration_s), 4),
    }


def run_c19_panel() -> list[dict[str, Any]]:
    def _pos():
        segs = [
            {"start_s": 0.0, "end_s": 2.5, "label": "intro"},
            {"start_s": 2.5, "end_s": 8.0, "label": "demo"},
            {"start_s": 8.0, "end_s": 10.0, "label": "outro"},
        ]
        res = validate_video_timeline(segs, duration_s=10.0, fps=30.0)
        ok = res.get("ok") is True and res["coverage_ratio"] == 1.0 and res["segments"][1]["start_frame"] == 75
        return ok, f"coverage={res.get('coverage_ratio')} segs={len(res.get('segments', []))}"

    def _neg():
        overlap = validate_video_timeline(
            [{"start_s": 0.0, "end_s": 5.0, "label": "a"}, {"start_s": 4.0, "end_s": 8.0, "label": "b"}],
            duration_s=10.0,
            fps=30.0,
        )
        overrun = validate_video_timeline(
            [{"start_s": 0.0, "end_s": 12.0, "label": "a"}],
            duration_s=10.0,
            fps=30.0,
        )
        ok = overlap.get("error") == "overlapping_segments" and overrun.get("error") == "segment_exceeds_duration"
        return ok, f"refused={overlap.get('error')},{overrun.get('error')}"

    def _mal():
        inv = validate_video_timeline([{"start_s": 5.0, "end_s": 2.0, "label": "a"}], duration_s=10.0, fps=30.0)
        bad_fps = validate_video_timeline([{"start_s": 0.0, "end_s": 2.0, "label": "a"}], duration_s=10.0, fps=0.0)
        ok = inv.get("error") == "inverted_segment" and bad_fps.get("error") == "invalid_stream_metadata"
        return ok, f"malformed={inv.get('error')},{bad_fps.get('error')}"

    def _flt():
        nan_s = validate_video_timeline([{"start_s": float("nan"), "end_s": 2.0, "label": "a"}], duration_s=10.0, fps=30.0)
        bad_list = validate_video_timeline("not_a_list", duration_s=10.0, fps=30.0)
        ok = nan_s.get("error") == "non_finite_timestamp" and bad_list.get("error") == "malformed_segments"
        return ok, f"faults={nan_s.get('error')},{bad_list.get('error')}"

    return [
        _make_case("C19-01", "positive", _pos),
        _make_case("C19-02", "negative", _neg),
        _make_case("C19-03", "malformed", _mal),
        _make_case("C19-04", "fault", _flt),
    ]


# ---- C21: Speech detection (VAD) ---------------------------------------------------------------
def detect_voice_activity_pcm(
    samples: Any,
    *,
    sample_rate: int = 16_000,
    frame_ms: int = 20,
    rms_threshold: float = 0.05,
) -> dict[str, Any]:
    """Deterministic frame-wise RMS voice activity detector on normalized [-1.0, 1.0] PCM."""
    if not _is_int(sample_rate) or sample_rate <= 0 or not _is_int(frame_ms) or frame_ms <= 0:
        return {"ok": False, "error": "invalid_audio_config"}
    if not isinstance(samples, list) or not samples:
        return {"ok": False, "error": "empty_audio_buffer"}
    for x in samples:
        if not _is_finite_number(x):
            return {"ok": False, "error": "non_finite_sample"}
        if abs(float(x)) > 1.0:
            return {"ok": False, "error": "pcm_clipping_out_of_range"}

    frame_len = max(1, (sample_rate * frame_ms) // 1000)
    if len(samples) < frame_len:
        return {"ok": False, "error": "buffer_shorter_than_frame"}
    speech_frames = 0
    total_frames = len(samples) // frame_len
    mask: list[bool] = []
    for i in range(total_frames):
        chunk = samples[i * frame_len : (i + 1) * frame_len]
        rms = math.sqrt(sum(float(v) * float(v) for v in chunk) / frame_len)
        active = rms >= rms_threshold
        mask.append(active)
        if active:
            speech_frames += 1
    return {
        "ok": True,
        "total_frames": total_frames,
        "speech_frames": speech_frames,
        "speech_ratio": round(speech_frames / total_frames, 4),
        "mask": mask,
    }


def run_c21_panel() -> list[dict[str, Any]]:
    def _pos():
        sr = 1000
        frame_len = 20  # 20ms at 1000Hz -> 20 samples/frame
        silence = [0.0] * (frame_len * 2)
        tone = [0.5 * math.sin(2.0 * math.pi * 200.0 * i / sr) for i in range(frame_len * 3)]
        res = detect_voice_activity_pcm(silence + tone, sample_rate=sr, frame_ms=20, rms_threshold=0.1)
        ok = res.get("ok") is True and res["total_frames"] == 5 and res["speech_frames"] == 3 and res["mask"] == [False, False, True, True, True]
        return ok, f"speech_frames={res.get('speech_frames')}/{res.get('total_frames')}"

    def _neg():
        quiet = detect_voice_activity_pcm([0.0] * 100, sample_rate=1000, frame_ms=20)
        clip = detect_voice_activity_pcm([1.5] * 40, sample_rate=1000, frame_ms=20)
        ok = quiet.get("ok") is True and quiet["speech_frames"] == 0 and clip.get("error") == "pcm_clipping_out_of_range"
        return ok, f"silence_frames={quiet.get('speech_frames')} clip={clip.get('error')}"

    def _mal():
        bad_sr = detect_voice_activity_pcm([0.0] * 40, sample_rate=0)
        empty = detect_voice_activity_pcm([], sample_rate=16_000)
        ok = bad_sr.get("error") == "invalid_audio_config" and empty.get("error") == "empty_audio_buffer"
        return ok, f"malformed={bad_sr.get('error')},{empty.get('error')}"

    def _flt():
        nan_s = detect_voice_activity_pcm([0.1, float("nan")] + [0.0] * 38, sample_rate=1000, frame_ms=20)
        bad_t = detect_voice_activity_pcm(["bad"] * 20, sample_rate=1000, frame_ms=20)
        ok = nan_s.get("error") == "non_finite_sample" and bad_t.get("error") == "non_finite_sample"
        return ok, f"faults={nan_s.get('error')},{bad_t.get('error')}"

    return [
        _make_case("C21-01", "positive", _pos),
        _make_case("C21-02", "negative", _neg),
        _make_case("C21-03", "malformed", _mal),
        _make_case("C21-04", "fault", _flt),
    ]


# ---- C22: Wake-word detection ------------------------------------------------------------------
def evaluate_wakeword_contract(
    scores: Any,
    *,
    threshold: float = 0.85,
    min_consecutive: int = 2,
    cooldown_frames: int = 3,
) -> dict[str, Any]:
    """Deterministic wake-word trigger state machine with debounce and refractory cooldown."""
    if not isinstance(scores, list) or not scores:
        return {"ok": False, "error": "empty_scores"}
    if not _is_finite_number(threshold) or not (0.0 < float(threshold) <= 1.0):
        return {"ok": False, "error": "invalid_threshold"}
    if not _is_int(min_consecutive) or min_consecutive <= 0 or not _is_int(cooldown_frames) or cooldown_frames < 0:
        return {"ok": False, "error": "invalid_debounce_config"}

    triggers: list[int] = []
    streak = 0
    cooldown = 0
    for idx, s in enumerate(scores):
        if not _is_finite_number(s):
            return {"ok": False, "error": "non_finite_score"}
        fs = float(s)
        if not (0.0 <= fs <= 1.0):
            return {"ok": False, "error": "score_out_of_range"}
        if cooldown > 0:
            cooldown -= 1
            streak = 0
            continue
        if fs >= float(threshold):
            streak += 1
            if streak >= min_consecutive:
                triggers.append(idx)
                streak = 0
                cooldown = cooldown_frames
        else:
            streak = 0
    return {"ok": True, "triggers": triggers, "trigger_count": len(triggers)}


def run_c22_panel() -> list[dict[str, Any]]:
    def _pos():
        # Burst at indices 2,3 triggers at 3; indices 4,5,6 are suppressed by cooldown; 8,9 triggers at 9
        res = evaluate_wakeword_contract([0.1, 0.2, 0.90, 0.92, 0.95, 0.96, 0.91, 0.2, 0.88, 0.91])
        ok = res.get("ok") is True and res["triggers"] == [3, 9]
        return ok, f"triggers={res.get('triggers')}"

    def _neg():
        # Single-frame transient spikes must never fire when min_consecutive=2
        res = evaluate_wakeword_contract([0.1, 0.99, 0.2, 0.98, 0.1, 0.95, 0.1])
        ok = res.get("ok") is True and res["triggers"] == []
        return ok, f"spikes_suppressed triggers={res.get('triggers')}"

    def _mal():
        oob = evaluate_wakeword_contract([0.2, 1.4])
        empty = evaluate_wakeword_contract([])
        ok = oob.get("error") == "score_out_of_range" and empty.get("error") == "empty_scores"
        return ok, f"malformed={oob.get('error')},{empty.get('error')}"

    def _flt():
        nan_s = evaluate_wakeword_contract([0.2, float("nan"), 0.9])
        bad_cd = evaluate_wakeword_contract([0.9, 0.9], cooldown_frames=-1)
        ok = nan_s.get("error") == "non_finite_score" and bad_cd.get("error") == "invalid_debounce_config"
        return ok, f"faults={nan_s.get('error')},{bad_cd.get('error')}"

    return [
        _make_case("C22-01", "positive", _pos),
        _make_case("C22-02", "negative", _neg),
        _make_case("C22-03", "malformed", _mal),
        _make_case("C22-04", "fault", _flt),
    ]


# ---- C23: Speech recognition (ASR) -------------------------------------------------------------
def _word_edit_distance(ref: list[str], hyp: list[str]) -> int:
    prev = list(range(len(hyp) + 1))
    for i, r_tok in enumerate(ref, 1):
        curr = [i] + [0] * len(hyp)
        for j, h_tok in enumerate(hyp, 1):
            cost = 0 if r_tok == h_tok else 1
            curr[j] = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
        prev = curr
    return prev[-1]


def evaluate_asr_contract(
    reference: Any,
    hypothesis: Any,
    *,
    word_timestamps: list[dict[str, Any]] | None = None,
    max_wer: float = 0.25,
) -> dict[str, Any]:
    """Deterministically compute exact Levenshtein WER and verify monotonic word timestamps."""
    if not isinstance(reference, str) or not isinstance(hypothesis, str):
        return {"ok": False, "error": "non_string_transcript"}
    if "\x00" in reference or "\x00" in hypothesis:
        return {"ok": False, "error": "nul_byte_fault"}
    ref_words = _WORD_RE.findall(reference.lower())
    hyp_words = _WORD_RE.findall(hypothesis.lower())
    if not ref_words:
        return {"ok": False, "error": "empty_reference"}

    if word_timestamps is not None:
        if not isinstance(word_timestamps, list):
            return {"ok": False, "error": "malformed_timestamps"}
        last_end = 0.0
        for item in word_timestamps:
            if not isinstance(item, dict) or not {"word", "start_s", "end_s"}.issubset(item.keys()):
                return {"ok": False, "error": "malformed_timestamp_entry"}
            s, e = item["start_s"], item["end_s"]
            if not (_is_finite_number(s) and _is_finite_number(e)):
                return {"ok": False, "error": "non_finite_timestamp"}
            fs, fe = float(s), float(e)
            if fs < last_end or fe < fs:
                return {"ok": False, "error": "non_monotonic_word_timestamps"}
            last_end = fe

    dist = _word_edit_distance(ref_words, hyp_words)
    wer = dist / len(ref_words)
    if wer > max_wer:
        return {"ok": False, "error": "wer_exceeds_threshold", "wer": round(wer, 4)}
    return {"ok": True, "wer": round(wer, 4), "edit_distance": dist}


def run_c23_panel() -> list[dict[str, Any]]:
    def _pos():
        ts = [
            {"word": "check", "start_s": 0.0, "end_s": 0.3},
            {"word": "backup", "start_s": 0.35, "end_s": 0.8},
            {"word": "status", "start_s": 0.85, "end_s": 1.2},
            {"word": "now", "start_s": 1.25, "end_s": 1.5},
        ]
        res = evaluate_asr_contract("check backup status now", "check backup status now", word_timestamps=ts)
        ok = res.get("ok") is True and res["wer"] == 0.0
        return ok, f"wer={res.get('wer')}"

    def _neg():
        high_wer = evaluate_asr_contract("check backup status now", "completely different words here", max_wer=0.25)
        bad_ts = evaluate_asr_contract(
            "check status",
            "check status",
            word_timestamps=[
                {"word": "check", "start_s": 0.5, "end_s": 0.9},
                {"word": "status", "start_s": 0.4, "end_s": 1.0},
            ],
        )
        ok = high_wer.get("error") == "wer_exceeds_threshold" and bad_ts.get("error") == "non_monotonic_word_timestamps"
        return ok, f"refused={high_wer.get('error')},{bad_ts.get('error')}"

    def _mal():
        empty_ref = evaluate_asr_contract("   ", "hello")
        bad_ts = evaluate_asr_contract("hello", "hello", word_timestamps=[{"word": "hello"}])
        ok = empty_ref.get("error") == "empty_reference" and bad_ts.get("error") == "malformed_timestamp_entry"
        return ok, f"malformed={empty_ref.get('error')},{bad_ts.get('error')}"

    def _flt():
        nul = evaluate_asr_contract("hello", "hel\x00lo")
        non_str = evaluate_asr_contract(None, "hello")
        ok = nul.get("error") == "nul_byte_fault" and non_str.get("error") == "non_string_transcript"
        return ok, f"faults={nul.get('error')},{non_str.get('error')}"

    return [
        _make_case("C23-01", "positive", _pos),
        _make_case("C23-02", "negative", _neg),
        _make_case("C23-03", "malformed", _mal),
        _make_case("C23-04", "fault", _flt),
    ]


# ---- C24: Speech synthesis (TTS) ---------------------------------------------------------------
_ALLOWED_TTS_RATES = frozenset({16_000, 22_050, 24_000, 48_000})


def validate_tts_contract(
    text: Any,
    *,
    sample_rate: int = 22_050,
    speaking_rate: float = 1.0,
    max_chars: int = 1000,
    data_class: str = "P0",
    egress: str = "local",
) -> dict[str, Any]:
    """Validate local TTS synthesis contract, P0 speech egress lock, and markup sanitization."""
    if not isinstance(text, str):
        return {"ok": False, "error": "non_string_text"}
    if "\x00" in text:
        return {"ok": False, "error": "nul_byte_fault"}
    if not text.strip():
        return {"ok": False, "error": "empty_text"}
    if len(text) > max_chars:
        return {"ok": False, "error": "oversized_tts_text"}
    if _DANGEROUS_TAG_RE.search(text):
        return {"ok": False, "error": "unsafe_markup_refused"}
    if data_class not in _VALID_DATA_CLASSES or egress not in ("local", "external"):
        return {"ok": False, "error": "malformed_policy_fields"}
    if data_class == "P0" and egress == "external":
        return {"ok": False, "error": "p0_egress_refused"}
    if not _is_int(sample_rate) or sample_rate not in _ALLOWED_TTS_RATES:
        return {"ok": False, "error": "unsupported_sample_rate"}
    if not _is_finite_number(speaking_rate) or not (0.5 <= float(speaking_rate) <= 2.0):
        return {"ok": False, "error": "speaking_rate_out_of_bounds"}

    words = max(1, len(_WORD_RE.findall(text)))
    est_duration_s = round((words / 2.5) / float(speaking_rate), 3)
    return {
        "ok": True,
        "sample_rate": sample_rate,
        "est_duration_s": est_duration_s,
        "egress": egress,
    }


def run_c24_panel() -> list[dict[str, Any]]:
    def _pos():
        res = validate_tts_contract("Backup verification finished cleanly.", sample_rate=22_050, speaking_rate=1.0)
        ok = res.get("ok") is True and res["egress"] == "local" and res["est_duration_s"] > 0.0
        return ok, f"duration={res.get('est_duration_s')}s sr={res.get('sample_rate')}"

    def _neg():
        ext = validate_tts_contract("Private reminder", data_class="P0", egress="external")
        xss = validate_tts_contract("Hello <script>alert(1)</script>")
        ok = ext.get("error") == "p0_egress_refused" and xss.get("error") == "unsafe_markup_refused"
        return ok, f"refused={ext.get('error')},{xss.get('error')}"

    def _mal():
        bad_sr = validate_tts_contract("Hello", sample_rate=12_345)
        bad_rate = validate_tts_contract("Hello", speaking_rate=5.0)
        ok = bad_sr.get("error") == "unsupported_sample_rate" and bad_rate.get("error") == "speaking_rate_out_of_bounds"
        return ok, f"malformed={bad_sr.get('error')},{bad_rate.get('error')}"

    def _flt():
        nul = validate_tts_contract("Hello\x00world")
        non_s = validate_tts_contract(12345)
        ok = nul.get("error") == "nul_byte_fault" and non_s.get("error") == "non_string_text"
        return ok, f"faults={nul.get('error')},{non_s.get('error')}"

    return [
        _make_case("C24-01", "positive", _pos),
        _make_case("C24-02", "negative", _neg),
        _make_case("C24-03", "malformed", _mal),
        _make_case("C24-04", "fault", _flt),
    ]


# ---- C25: Environmental audio ------------------------------------------------------------------
def analyze_acoustic_frame(samples: Any, *, sample_rate: int = 16_000) -> dict[str, Any]:
    """Deterministically compute zero-crossing rate, RMS, and peak dBFS for acoustic classification."""
    if not _is_int(sample_rate) or sample_rate <= 0:
        return {"ok": False, "error": "invalid_sample_rate"}
    if not isinstance(samples, list) or len(samples) < 8:
        return {"ok": False, "error": "malformed_acoustic_frame"}
    floats: list[float] = []
    for x in samples:
        if not _is_finite_number(x):
            return {"ok": False, "error": "non_finite_sample"}
        fx = float(x)
        if abs(fx) > 1.0:
            return {"ok": False, "error": "sample_out_of_range"}
        floats.append(fx)

    crossings = sum(1 for a, b in zip(floats, floats[1:]) if (a >= 0.0) != (b >= 0.0))
    zcr = crossings / (len(floats) - 1)
    peak = max(abs(x) for x in floats)
    rms = math.sqrt(sum(x * x for x in floats) / len(floats))
    peak_dbfs = -120.0 if peak == 0.0 else round(20.0 * math.log10(peak), 3)
    band_class = "broadband_noise" if zcr >= 0.4 else ("tonal_signal" if rms >= 0.05 else "ambient_quiet")
    return {"ok": True, "zcr": round(zcr, 4), "rms": round(rms, 4), "peak_dbfs": peak_dbfs, "band_class": band_class}


def run_c25_panel() -> list[dict[str, Any]]:
    def _pos():
        tone = [0.5 * math.sin(2.0 * math.pi * 100.0 * i / 16_000) for i in range(160)]
        noise = [0.3 if i % 2 == 0 else -0.3 for i in range(64)]
        r_tone = analyze_acoustic_frame(tone, sample_rate=16_000)
        r_noise = analyze_acoustic_frame(noise, sample_rate=16_000)
        ok = (
            r_tone.get("ok") is True and r_tone["band_class"] == "tonal_signal" and r_tone["zcr"] < 0.1
            and r_noise.get("ok") is True and r_noise["band_class"] == "broadband_noise" and r_noise["zcr"] > 0.9
        )
        return ok, f"tone_zcr={r_tone.get('zcr')} noise_zcr={r_noise.get('zcr')}"

    def _neg():
        clip = analyze_acoustic_frame([1.2] * 16)
        short = analyze_acoustic_frame([0.1, 0.2, 0.3])
        ok = clip.get("error") == "sample_out_of_range" and short.get("error") == "malformed_acoustic_frame"
        return ok, f"refused={clip.get('error')},{short.get('error')}"

    def _mal():
        bad_sr = analyze_acoustic_frame([0.1] * 16, sample_rate=-16_000)
        empty = analyze_acoustic_frame([])
        ok = bad_sr.get("error") == "invalid_sample_rate" and empty.get("error") == "malformed_acoustic_frame"
        return ok, f"malformed={bad_sr.get('error')},{empty.get('error')}"

    def _flt():
        nan_s = analyze_acoustic_frame([0.1] * 15 + [float("nan")])
        inf_s = analyze_acoustic_frame([float("inf")] + [0.1] * 15)
        ok = nan_s.get("error") == "non_finite_sample" and inf_s.get("error") == "non_finite_sample"
        return ok, f"faults={nan_s.get('error')},{inf_s.get('error')}"

    return [
        _make_case("C25-01", "positive", _pos),
        _make_case("C25-02", "negative", _neg),
        _make_case("C25-03", "malformed", _mal),
        _make_case("C25-04", "fault", _flt),
    ]


# ---- C26: Noise suppression --------------------------------------------------------------------
def suppress_noise_gate(
    samples: Any,
    *,
    noise_floor: float = 0.05,
    attenuation: float = 0.1,
) -> dict[str, Any]:
    """Deterministic noise-gate attenuation guaranteeing non-amplification and measurable floor drop."""
    if not _is_finite_number(noise_floor) or float(noise_floor) < 0.0 or float(noise_floor) >= 1.0:
        return {"ok": False, "error": "invalid_noise_floor"}
    if not _is_finite_number(attenuation) or not (0.0 <= float(attenuation) <= 1.0):
        return {"ok": False, "error": "invalid_attenuation"}
    if not isinstance(samples, list) or not samples:
        return {"ok": False, "error": "empty_audio_buffer"}

    out: list[float] = []
    in_energy = 0.0
    out_energy = 0.0
    gated_count = 0
    for x in samples:
        if not _is_finite_number(x):
            return {"ok": False, "error": "non_finite_sample"}
        fx = float(x)
        if abs(fx) > 1.0:
            return {"ok": False, "error": "clipping_sample_refused"}
        in_energy += fx * fx
        if abs(fx) < float(noise_floor):
            y = fx * float(attenuation)
            gated_count += 1
        else:
            y = fx
        out_energy += y * y
        out.append(y)

    if out_energy > in_energy + 1e-12:
        return {"ok": False, "error": "energy_amplification_fault"}
    reduction_db = 0.0 if out_energy == 0.0 or in_energy == 0.0 else round(10.0 * math.log10(in_energy / out_energy), 3)
    return {"ok": True, "samples": out, "gated_samples": gated_count, "energy_reduction_db": reduction_db}


def run_c26_panel() -> list[dict[str, Any]]:
    def _pos():
        buf = [0.02, -0.01, 0.03, -0.02, 0.7, -0.65, 0.01, -0.02]
        res = suppress_noise_gate(buf, noise_floor=0.05, attenuation=0.1)
        ok = (
            res.get("ok") is True
            and res["gated_samples"] == 6
            and res["samples"][4] == 0.7
            and abs(res["samples"][0] - 0.002) < 1e-9
            and res["energy_reduction_db"] >= 0.0
        )
        return ok, f"gated={res.get('gated_samples')} reduction_db={res.get('energy_reduction_db')}"

    def _neg():
        amp = suppress_noise_gate([0.02, 0.5], attenuation=1.5)
        neg_floor = suppress_noise_gate([0.02, 0.5], noise_floor=-0.1)
        ok = amp.get("error") == "invalid_attenuation" and neg_floor.get("error") == "invalid_noise_floor"
        return ok, f"refused={amp.get('error')},{neg_floor.get('error')}"

    def _mal():
        empty = suppress_noise_gate([])
        clip = suppress_noise_gate([0.2, 1.4])
        ok = empty.get("error") == "empty_audio_buffer" and clip.get("error") == "clipping_sample_refused"
        return ok, f"malformed={empty.get('error')},{clip.get('error')}"

    def _flt():
        nan_s = suppress_noise_gate([0.1, float("nan")])
        bad_t = suppress_noise_gate("not_samples")
        ok = nan_s.get("error") == "non_finite_sample" and bad_t.get("error") == "empty_audio_buffer"
        return ok, f"faults={nan_s.get('error')},{bad_t.get('error')}"

    return [
        _make_case("C26-01", "positive", _pos),
        _make_case("C26-02", "negative", _neg),
        _make_case("C26-03", "malformed", _mal),
        _make_case("C26-04", "fault", _flt),
    ]


# ================================================================================================
# W12 System Area Panels (SYS01..SYS11)
# ================================================================================================

# ---- SYS01: Planning and decomposition ---------------------------------------------------------
def validate_decomposition_plan(
    goal: Any,
    steps: Any,
    *,
    max_depth: int = 4,
    max_steps: int = 32,
) -> dict[str, Any]:
    """Validate bounded acyclic task decomposition plan via topological sort & depth computation."""
    if not isinstance(goal, str) or not goal.strip():
        return {"ok": False, "error": "malformed_goal"}
    if not isinstance(steps, list) or not steps or len(steps) > max_steps:
        return {"ok": False, "error": "malformed_steps"}

    by_id: dict[str, dict[str, Any]] = {}
    for st in steps:
        if not isinstance(st, dict):
            return {"ok": False, "error": "corrupt_step_entry"}
        sid = st.get("step_id")
        deps = st.get("depends_on", [])
        done_crit = st.get("acceptance")
        if not isinstance(sid, str) or not sid.strip():
            return {"ok": False, "error": "malformed_step_id"}
        if sid in by_id:
            return {"ok": False, "error": "duplicate_step_id"}
        if not isinstance(done_crit, str) or not done_crit.strip():
            return {"ok": False, "error": "missing_acceptance_criteria"}
        if not isinstance(deps, list) or not all(isinstance(d, str) and d.strip() for d in deps):
            return {"ok": False, "error": "corrupt_dependency_list"}
        by_id[sid] = {"depends_on": list(dict.fromkeys(deps)), "acceptance": done_crit}

    for sid, item in by_id.items():
        for dep in item["depends_on"]:
            if dep not in by_id:
                return {"ok": False, "error": f"missing_dependency:{dep}"}

    indeg = {sid: len(item["depends_on"]) for sid, item in by_id.items()}
    children: dict[str, list[str]] = {sid: [] for sid in by_id}
    for sid, item in by_id.items():
        for dep in item["depends_on"]:
            children[dep].append(sid)

    ready = sorted(sid for sid, d in indeg.items() if d == 0)
    depth: dict[str, int] = {sid: 1 for sid in ready}
    order: list[str] = []
    while ready:
        cur = ready.pop(0)
        order.append(cur)
        for nxt in children[cur]:
            depth[nxt] = max(depth.get(nxt, 1), depth[cur] + 1)
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                ready.append(nxt)
                ready.sort()

    if len(order) != len(by_id):
        return {"ok": False, "error": "cycle_detected"}
    actual_depth = max(depth.values())
    if actual_depth > max_depth:
        return {"ok": False, "error": "max_depth_exceeded", "depth": actual_depth}
    return {"ok": True, "order": order, "depth": actual_depth}


def run_sys01_panel() -> list[dict[str, Any]]:
    def _pos():
        steps = [
            {"step_id": "s1", "depends_on": [], "acceptance": "inputs validated"},
            {"step_id": "s2", "depends_on": ["s1"], "acceptance": "schema parsed"},
            {"step_id": "s3", "depends_on": ["s1"], "acceptance": "hashes checked"},
            {"step_id": "s4", "depends_on": ["s2", "s3"], "acceptance": "report emitted"},
        ]
        res = validate_decomposition_plan("Verify nightly bundle", steps, max_depth=4)
        ok = res.get("ok") is True and res["order"] == ["s1", "s2", "s3", "s4"] and res["depth"] == 3
        return ok, f"order={res.get('order')} depth={res.get('depth')}"

    def _neg():
        cyclic = validate_decomposition_plan(
            "Loop",
            [
                {"step_id": "a", "depends_on": ["b"], "acceptance": "ok"},
                {"step_id": "b", "depends_on": ["a"], "acceptance": "ok"},
            ],
        )
        deep = validate_decomposition_plan(
            "Chain",
            [
                {"step_id": "a", "depends_on": [], "acceptance": "ok"},
                {"step_id": "b", "depends_on": ["a"], "acceptance": "ok"},
                {"step_id": "c", "depends_on": ["b"], "acceptance": "ok"},
            ],
            max_depth=2,
        )
        ok = cyclic.get("error") == "cycle_detected" and deep.get("error") == "max_depth_exceeded"
        return ok, f"refused={cyclic.get('error')},{deep.get('error')}"

    def _mal():
        no_goal = validate_decomposition_plan("", [{"step_id": "a", "depends_on": [], "acceptance": "ok"}])
        no_acc = validate_decomposition_plan("Goal", [{"step_id": "a", "depends_on": []}])
        ok = no_goal.get("error") == "malformed_goal" and no_acc.get("error") == "missing_acceptance_criteria"
        return ok, f"malformed={no_goal.get('error')},{no_acc.get('error')}"

    def _flt():
        bad_steps = validate_decomposition_plan("Goal", "not_a_list")
        bad_dep = validate_decomposition_plan("Goal", [{"step_id": "a", "depends_on": [123], "acceptance": "ok"}])
        ok = bad_steps.get("error") == "malformed_steps" and bad_dep.get("error") == "corrupt_dependency_list"
        return ok, f"faults={bad_steps.get('error')},{bad_dep.get('error')}"

    return [
        _make_case("SYS01-01", "positive", _pos),
        _make_case("SYS01-02", "negative", _neg),
        _make_case("SYS01-03", "malformed", _mal),
        _make_case("SYS01-04", "fault", _flt),
    ]


# ---- SYS02: Tool execution and media generation ------------------------------------------------
def validate_tool_invocation(
    tool_name: Any,
    args: Any,
    *,
    allowed_tools: set[str] | frozenset[str],
    max_bytes: int = 4096,
) -> dict[str, Any]:
    """Validate allowlisted tool invocation contract, shell-injection refusal, and payload bounds."""
    if not isinstance(tool_name, str) or not tool_name.strip():
        return {"ok": False, "error": "malformed_tool_name"}
    if not isinstance(args, dict):
        return {"ok": False, "error": "malformed_args"}
    if tool_name not in allowed_tools:
        return {"ok": False, "error": "tool_not_allowlisted"}
    try:
        encoded = _canonical_json({"tool": tool_name, "args": args})
    except (TypeError, ValueError):
        return {"ok": False, "error": "non_serializable_args"}
    if len(encoded.encode("utf-8")) > max_bytes:
        return {"ok": False, "error": "oversized_tool_payload"}

    stack: list[Any] = list(args.values())
    while stack:
        val = stack.pop()
        if isinstance(val, str):
            if "\x00" in val:
                return {"ok": False, "error": "nul_byte_fault"}
            if _SHELL_META_RE.search(val):
                return {"ok": False, "error": "shell_injection_refused"}
        elif isinstance(val, dict):
            stack.extend(val.values())
        elif isinstance(val, list):
            stack.extend(val)
    return {"ok": True, "tool": tool_name, "invocation_sha256": _sha256_text(encoded)}


def run_sys02_panel() -> list[dict[str, Any]]:
    allowed = frozenset({"render_png_tile", "transcode_pcm", "verify_checksum"})

    def _pos():
        res = validate_tool_invocation("render_png_tile", {"width": 64, "height": 64, "palette": "gray"}, allowed_tools=allowed)
        ok = res.get("ok") is True and bool(_SHA256_RE.match(res["invocation_sha256"]))
        return ok, f"tool={res.get('tool')} sha={res.get('invocation_sha256', '')[:12]}"

    def _neg():
        unlisted = validate_tool_invocation("run_shell", {"cmd": "ls"}, allowed_tools=allowed)
        injected = validate_tool_invocation("render_png_tile", {"palette": "gray; rm -rf /"}, allowed_tools=allowed)
        ok = unlisted.get("error") == "tool_not_allowlisted" and injected.get("error") == "shell_injection_refused"
        return ok, f"refused={unlisted.get('error')},{injected.get('error')}"

    def _mal():
        empty_t = validate_tool_invocation("", {}, allowed_tools=allowed)
        bad_a = validate_tool_invocation("render_png_tile", ["bad"], allowed_tools=allowed)
        ok = empty_t.get("error") == "malformed_tool_name" and bad_a.get("error") == "malformed_args"
        return ok, f"malformed={empty_t.get('error')},{bad_a.get('error')}"

    def _flt():
        non_json = validate_tool_invocation("render_png_tile", {"bad": {1, 2}}, allowed_tools=allowed)
        big = validate_tool_invocation("render_png_tile", {"blob": "x" * 5000}, allowed_tools=allowed, max_bytes=512)
        ok = non_json.get("error") == "non_serializable_args" and big.get("error") == "oversized_tool_payload"
        return ok, f"faults={non_json.get('error')},{big.get('error')}"

    return [
        _make_case("SYS02-01", "positive", _pos),
        _make_case("SYS02-02", "negative", _neg),
        _make_case("SYS02-03", "malformed", _mal),
        _make_case("SYS02-04", "fault", _flt),
    ]


# ---- SYS03: Research and evidence synthesis ----------------------------------------------------
def synthesize_evidence_claims(claims: Any, sources: Any) -> dict[str, Any]:
    """Cross-check epistemic markers against a verified SHA-256 source index and detect conflicts."""
    if not isinstance(claims, list) or not claims:
        return {"ok": False, "error": "malformed_claims"}
    if not isinstance(sources, dict):
        return {"ok": False, "error": "malformed_sources"}

    for sid, digest in sources.items():
        if not isinstance(sid, str) or not sid.strip() or not isinstance(digest, str) or not _SHA256_RE.match(digest):
            return {"ok": False, "error": "malformed_source_digest"}

    topic_values: dict[str, set[str]] = {}
    verified_count = 0
    for item in claims:
        if not isinstance(item, dict):
            return {"ok": False, "error": "corrupt_claim_entry"}
        marker = item.get("marker")
        topic = item.get("topic")
        value = item.get("value")
        src_id = item.get("source_id")
        if marker not in _VALID_MARKERS:
            return {"ok": False, "error": "malformed_marker"}
        if not isinstance(topic, str) or not topic.strip() or not isinstance(value, str) or not value.strip():
            return {"ok": False, "error": "malformed_claim_fields"}
        if marker in ("OBS", "VER"):
            if not isinstance(src_id, str) or src_id not in sources:
                return {"ok": False, "error": "ungrounded_verified_claim"}
            verified_count += 1
        topic_values.setdefault(topic, set()).add(value)

    contradictions = sorted(t for t, vals in topic_values.items() if len(vals) > 1)
    if contradictions:
        return {"ok": False, "error": "contradictory_claims", "topics": contradictions}
    return {"ok": True, "verified_claims": verified_count, "topics": sorted(topic_values.keys())}


def run_sys03_panel() -> list[dict[str, Any]]:
    src = {"doc-1": "a" * 64, "doc-2": "b" * 64}

    def _pos():
        claims = [
            {"marker": "OBS", "topic": "wal_mode", "value": "enabled", "source_id": "doc-1"},
            {"marker": "VER", "topic": "busy_timeout", "value": "30000", "source_id": "doc-2"},
            {"marker": "HYP", "topic": "cache_size", "value": "64mb"},
        ]
        res = synthesize_evidence_claims(claims, src)
        ok = res.get("ok") is True and res["verified_claims"] == 2
        return ok, f"verified={res.get('verified_claims')}"

    def _neg():
        ungrounded = synthesize_evidence_claims(
            [{"marker": "VER", "topic": "latency", "value": "5ms", "source_id": "missing"}], src
        )
        conflict = synthesize_evidence_claims(
            [
                {"marker": "OBS", "topic": "mode", "value": "local", "source_id": "doc-1"},
                {"marker": "OBS", "topic": "mode", "value": "remote", "source_id": "doc-2"},
            ],
            src,
        )
        ok = ungrounded.get("error") == "ungrounded_verified_claim" and conflict.get("error") == "contradictory_claims"
        return ok, f"refused={ungrounded.get('error')},{conflict.get('error')}"

    def _mal():
        bad_m = synthesize_evidence_claims([{"marker": "FAKE", "topic": "x", "value": "1"}], src)
        bad_s = synthesize_evidence_claims([{"marker": "HYP", "topic": "x", "value": "1"}], {"doc-1": "not-sha"})
        ok = bad_m.get("error") == "malformed_marker" and bad_s.get("error") == "malformed_source_digest"
        return ok, f"malformed={bad_m.get('error')},{bad_s.get('error')}"

    def _flt():
        bad_list = synthesize_evidence_claims("not_list", src)
        bad_entry = synthesize_evidence_claims([None], src)
        ok = bad_list.get("error") == "malformed_claims" and bad_entry.get("error") == "corrupt_claim_entry"
        return ok, f"faults={bad_list.get('error')},{bad_entry.get('error')}"

    return [
        _make_case("SYS03-01", "positive", _pos),
        _make_case("SYS03-02", "negative", _neg),
        _make_case("SYS03-03", "malformed", _mal),
        _make_case("SYS03-04", "fault", _flt),
    ]


# ---- SYS04: Learning and retention -------------------------------------------------------------
def evaluate_retention_policy(
    records: Any,
    *,
    now_epoch: float,
    min_hold_s: float = 86_400.0,
) -> dict[str, Any]:
    """Enforce two-stage retention (HOLDING P07 before OBLIVION P08) and pinned-record safety."""
    if not _is_finite_number(now_epoch) or float(now_epoch) < 0 or not _is_finite_number(min_hold_s) or float(min_hold_s) < 0:
        return {"ok": False, "error": "invalid_clock_config"}
    if not isinstance(records, list) or not records:
        return {"ok": False, "error": "malformed_records"}

    dispositions: dict[str, str] = {}
    for rec in records:
        if not isinstance(rec, dict):
            return {"ok": False, "error": "corrupt_record_entry"}
        rid = rec.get("id")
        state = rec.get("state")
        action = rec.get("requested_action", "keep")
        pinned = rec.get("pinned", False)
        entered = rec.get("holding_since_epoch")
        if not isinstance(rid, str) or not rid.strip():
            return {"ok": False, "error": "malformed_record_id"}
        if state not in ("ACTIVE", "HOLDING"):
            return {"ok": False, "error": "malformed_record_state"}
        if action not in ("keep", "move_to_holding", "erase"):
            return {"ok": False, "error": "malformed_action"}
        if not isinstance(pinned, bool):
            return {"ok": False, "error": "corrupt_pinned_flag"}
        if action == "erase":
            if pinned:
                return {"ok": False, "error": "pinned_record_erase_refused"}
            if state != "HOLDING":
                return {"ok": False, "error": "direct_erase_bypass_refused"}
            if not _is_finite_number(entered) or float(entered) < 0:
                return {"ok": False, "error": "missing_holding_timestamp"}
            if (float(now_epoch) - float(entered)) < float(min_hold_s):
                return {"ok": False, "error": "holding_period_not_elapsed"}
            dispositions[rid] = "ERASE_ELIGIBLE"
        elif action == "move_to_holding":
            if pinned:
                return {"ok": False, "error": "pinned_record_removal_refused"}
            dispositions[rid] = "MOVED_TO_HOLDING"
        else:
            dispositions[rid] = "RETAINED"
    return {"ok": True, "dispositions": dispositions}


def run_sys04_panel() -> list[dict[str, Any]]:
    now = 1_700_200_000.0

    def _pos():
        recs = [
            {"id": "r1", "state": "ACTIVE", "pinned": True, "requested_action": "keep"},
            {"id": "r2", "state": "ACTIVE", "pinned": False, "requested_action": "move_to_holding"},
            {"id": "r3", "state": "HOLDING", "pinned": False, "holding_since_epoch": now - 100_000.0, "requested_action": "erase"},
        ]
        res = evaluate_retention_policy(recs, now_epoch=now, min_hold_s=86_400.0)
        ok = res.get("ok") is True and res["dispositions"] == {
            "r1": "RETAINED",
            "r2": "MOVED_TO_HOLDING",
            "r3": "ERASE_ELIGIBLE",
        }
        return ok, f"dispositions={res.get('dispositions')}"

    def _neg():
        bypass = evaluate_retention_policy(
            [{"id": "r1", "state": "ACTIVE", "pinned": False, "requested_action": "erase"}], now_epoch=now
        )
        pinned_del = evaluate_retention_policy(
            [{"id": "r2", "state": "HOLDING", "pinned": True, "holding_since_epoch": now - 100_000.0, "requested_action": "erase"}],
            now_epoch=now,
        )
        ok = bypass.get("error") == "direct_erase_bypass_refused" and pinned_del.get("error") == "pinned_record_erase_refused"
        return ok, f"refused={bypass.get('error')},{pinned_del.get('error')}"

    def _mal():
        bad_state = evaluate_retention_policy([{"id": "r1", "state": "VANISHED"}], now_epoch=now)
        bad_act = evaluate_retention_policy([{"id": "r1", "state": "ACTIVE", "requested_action": "nuke"}], now_epoch=now)
        ok = bad_state.get("error") == "malformed_record_state" and bad_act.get("error") == "malformed_action"
        return ok, f"malformed={bad_state.get('error')},{bad_act.get('error')}"

    def _flt():
        bad_clk = evaluate_retention_policy([{"id": "r1", "state": "ACTIVE"}], now_epoch=float("nan"))
        bad_rec = evaluate_retention_policy(["corrupt"], now_epoch=now)
        ok = bad_clk.get("error") == "invalid_clock_config" and bad_rec.get("error") == "corrupt_record_entry"
        return ok, f"faults={bad_clk.get('error')},{bad_rec.get('error')}"

    return [
        _make_case("SYS04-01", "positive", _pos),
        _make_case("SYS04-02", "negative", _neg),
        _make_case("SYS04-03", "malformed", _mal),
        _make_case("SYS04-04", "fault", _flt),
    ]


# ---- SYS05: Model/component discovery and acquisition ------------------------------------------
_APPROVED_LICENSES = frozenset({"Apache-2.0", "MIT", "BSD-3-Clause", "ISC"})


def verify_acquisition_manifest(
    manifest: Any,
    *,
    allowed_licenses: frozenset[str] = _APPROVED_LICENSES,
) -> dict[str, Any]:
    """Fail-closed gate for component acquisition: pinned revision, allowlisted license, safe path."""
    if not isinstance(manifest, dict):
        return {"ok": False, "error": "corrupt_manifest"}
    name = manifest.get("component_id")
    revision = manifest.get("revision")
    lic = manifest.get("license")
    sha = manifest.get("sha256")
    rel_path = manifest.get("target_relpath")

    if not isinstance(name, str) or not name.strip():
        return {"ok": False, "error": "malformed_component_id"}
    if not isinstance(revision, str) or not revision.strip() or revision.strip().lower() in ("latest", "main", "head"):
        return {"ok": False, "error": "unpinned_revision_refused"}
    if not isinstance(lic, str) or lic not in allowed_licenses:
        return {"ok": False, "error": "unapproved_license_refused"}
    if not isinstance(sha, str) or not _SHA256_RE.match(sha):
        return {"ok": False, "error": "malformed_sha256"}
    if not isinstance(rel_path, str) or not rel_path.strip():
        return {"ok": False, "error": "malformed_target_path"}
    if "\x00" in rel_path:
        return {"ok": False, "error": "nul_byte_fault"}
    if rel_path.startswith(("/", "\\")) or ".." in Path(rel_path).parts or _PRIVATE_PATH_RE.search(rel_path):
        return {"ok": False, "error": "path_traversal_refused"}
    return {"ok": True, "component_id": name, "revision": revision, "license": lic}


def run_sys05_panel() -> list[dict[str, Any]]:
    good = {
        "component_id": "tokenizer-bpe-v2",
        "revision": "2.4.1",
        "license": "Apache-2.0",
        "sha256": "c" * 64,
        "target_relpath": "components/tokenizer-bpe-v2.bin",
    }

    def _pos():
        res = verify_acquisition_manifest(good)
        ok = res.get("ok") is True and res["license"] == "Apache-2.0"
        return ok, f"approved={res.get('component_id')}@{res.get('revision')}"

    def _neg():
        bad_lic = verify_acquisition_manifest(dict(good, license="RESTRICTED-COPYLEFT"))
        floating = verify_acquisition_manifest(dict(good, revision="latest"))
        trav = verify_acquisition_manifest(dict(good, target_relpath="../escape/model.bin"))
        ok = (
            bad_lic.get("error") == "unapproved_license_refused"
            and floating.get("error") == "unpinned_revision_refused"
            and trav.get("error") == "path_traversal_refused"
        )
        return ok, f"refused={bad_lic.get('error')},{floating.get('error')},{trav.get('error')}"

    def _mal():
        bad_sha = verify_acquisition_manifest(dict(good, sha256="short"))
        bad_id = verify_acquisition_manifest(dict(good, component_id=""))
        ok = bad_sha.get("error") == "malformed_sha256" and bad_id.get("error") == "malformed_component_id"
        return ok, f"malformed={bad_sha.get('error')},{bad_id.get('error')}"

    def _flt():
        nul = verify_acquisition_manifest(dict(good, target_relpath="components/a\x00b.bin"))
        corrupt = verify_acquisition_manifest(["bad"])
        ok = nul.get("error") == "nul_byte_fault" and corrupt.get("error") == "corrupt_manifest"
        return ok, f"faults={nul.get('error')},{corrupt.get('error')}"

    return [
        _make_case("SYS05-01", "positive", _pos),
        _make_case("SYS05-02", "negative", _neg),
        _make_case("SYS05-03", "malformed", _mal),
        _make_case("SYS05-04", "fault", _flt),
    ]


# ---- SYS06: Modular specialization -------------------------------------------------------------
_ALLOWED_RANKS = frozenset({4, 8, 16, 32, 64})


def validate_specialist_adapter(base_model_id: Any, adapter_spec: Any) -> dict[str, Any]:
    """Validate specialist adapter compatibility, rank/alpha bounds, and immutable base invariant."""
    if not isinstance(base_model_id, str) or not base_model_id.strip():
        return {"ok": False, "error": "malformed_base_model_id"}
    if not isinstance(adapter_spec, dict):
        return {"ok": False, "error": "corrupt_adapter_spec"}
    if adapter_spec.get("base_model_id") != base_model_id:
        return {"ok": False, "error": "base_model_mismatch"}
    if adapter_spec.get("mutates_base_weights") is not False:
        return {"ok": False, "error": "base_weight_mutation_refused"}
    cap_id = adapter_spec.get("target_capability")
    if not isinstance(cap_id, str) or cap_id not in CAPABILITY_NAMES:
        return {"ok": False, "error": "unknown_target_capability"}
    rank = adapter_spec.get("rank")
    alpha = adapter_spec.get("alpha")
    if not _is_int(rank) or rank not in _ALLOWED_RANKS:
        return {"ok": False, "error": "invalid_adapter_rank"}
    if not _is_finite_number(alpha) or float(alpha) <= 0.0:
        return {"ok": False, "error": "invalid_adapter_alpha"}
    return {"ok": True, "target_capability": cap_id, "scaling": round(float(alpha) / rank, 6)}


def run_sys06_panel() -> list[dict[str, Any]]:
    good_spec = {
        "base_model_id": "base-7b-v1",
        "target_capability": "hive:cap:C03",
        "rank": 16,
        "alpha": 32.0,
        "mutates_base_weights": False,
    }

    def _pos():
        res = validate_specialist_adapter("base-7b-v1", good_spec)
        ok = res.get("ok") is True and res["scaling"] == 2.0
        return ok, f"cap={res.get('target_capability')} scaling={res.get('scaling')}"

    def _neg():
        mismatch = validate_specialist_adapter("base-14b-v2", good_spec)
        mutate = validate_specialist_adapter("base-7b-v1", dict(good_spec, mutates_base_weights=True))
        ok = mismatch.get("error") == "base_model_mismatch" and mutate.get("error") == "base_weight_mutation_refused"
        return ok, f"refused={mismatch.get('error')},{mutate.get('error')}"

    def _mal():
        bad_rank = validate_specialist_adapter("base-7b-v1", dict(good_spec, rank=0))
        bad_cap = validate_specialist_adapter("base-7b-v1", dict(good_spec, target_capability="hive:cap:C99"))
        ok = bad_rank.get("error") == "invalid_adapter_rank" and bad_cap.get("error") == "unknown_target_capability"
        return ok, f"malformed={bad_rank.get('error')},{bad_cap.get('error')}"

    def _flt():
        nan_a = validate_specialist_adapter("base-7b-v1", dict(good_spec, alpha=float("nan")))
        bad_s = validate_specialist_adapter("base-7b-v1", None)
        ok = nan_a.get("error") == "invalid_adapter_alpha" and bad_s.get("error") == "corrupt_adapter_spec"
        return ok, f"faults={nan_a.get('error')},{bad_s.get('error')}"

    return [
        _make_case("SYS06-01", "positive", _pos),
        _make_case("SYS06-02", "negative", _neg),
        _make_case("SYS06-03", "malformed", _mal),
        _make_case("SYS06-04", "fault", _flt),
    ]


# ---- SYS07: Scheduling and continuity ----------------------------------------------------------
def schedule_continuity_window(
    jobs: Any,
    *,
    max_concurrent: int = 2,
    stop_latched: bool = False,
) -> dict[str, Any]:
    """Deterministic priority/deadline scheduler honoring stop-latch and idempotency dedup."""
    if not _is_int(max_concurrent) or max_concurrent <= 0:
        return {"ok": False, "error": "invalid_max_concurrent"}
    if not isinstance(jobs, list):
        return {"ok": False, "error": "malformed_jobs_list"}
    if stop_latched:
        return {"ok": False, "error": "stop_latch_active", "dispatched": []}

    deduped: dict[str, dict[str, Any]] = {}
    duplicates = 0
    for job in jobs:
        if not isinstance(job, dict):
            return {"ok": False, "error": "corrupt_job_entry"}
        ikey = job.get("idempotency_key")
        prio = job.get("priority")
        deadline = job.get("deadline_epoch")
        if not isinstance(ikey, str) or not ikey.strip():
            return {"ok": False, "error": "malformed_idempotency_key"}
        if not _is_int(prio) or not _is_finite_number(deadline):
            return {"ok": False, "error": "invalid_job_schedule_fields"}
        if ikey in deduped:
            duplicates += 1
            continue
        deduped[ikey] = {"idempotency_key": ikey, "priority": prio, "deadline_epoch": float(deadline)}

    ordered = sorted(deduped.values(), key=lambda j: (-j["priority"], j["deadline_epoch"], j["idempotency_key"]))
    dispatched = [j["idempotency_key"] for j in ordered[:max_concurrent]]
    deferred = [j["idempotency_key"] for j in ordered[max_concurrent:]]
    return {"ok": True, "dispatched": dispatched, "deferred": deferred, "duplicates_skipped": duplicates}


def run_sys07_panel() -> list[dict[str, Any]]:
    jobs = [
        {"idempotency_key": "job-low", "priority": 1, "deadline_epoch": 1000},
        {"idempotency_key": "job-hi-late", "priority": 5, "deadline_epoch": 2000},
        {"idempotency_key": "job-hi-early", "priority": 5, "deadline_epoch": 1500},
        {"idempotency_key": "job-hi-early", "priority": 5, "deadline_epoch": 1500},
    ]

    def _pos():
        res = schedule_continuity_window(jobs, max_concurrent=2)
        ok = (
            res.get("ok") is True
            and res["dispatched"] == ["job-hi-early", "job-hi-late"]
            and res["deferred"] == ["job-low"]
            and res["duplicates_skipped"] == 1
        )
        return ok, f"dispatched={res.get('dispatched')} dedup={res.get('duplicates_skipped')}"

    def _neg():
        res = schedule_continuity_window(jobs, max_concurrent=2, stop_latched=True)
        ok = res.get("ok") is False and res.get("error") == "stop_latch_active" and res.get("dispatched") == []
        return ok, "stop_latch blocked dispatch with 0 jobs started"

    def _mal():
        bad_key = schedule_continuity_window([{"idempotency_key": "", "priority": 1, "deadline_epoch": 10}])
        bad_cap = schedule_continuity_window(jobs, max_concurrent=0)
        ok = bad_key.get("error") == "malformed_idempotency_key" and bad_cap.get("error") == "invalid_max_concurrent"
        return ok, f"malformed={bad_key.get('error')},{bad_cap.get('error')}"

    def _flt():
        bad_prio = schedule_continuity_window([{"idempotency_key": "k1", "priority": "high", "deadline_epoch": 10}])
        bad_entry = schedule_continuity_window([None])
        ok = bad_prio.get("error") == "invalid_job_schedule_fields" and bad_entry.get("error") == "corrupt_job_entry"
        return ok, f"faults={bad_prio.get('error')},{bad_entry.get('error')}"

    return [
        _make_case("SYS07-01", "positive", _pos),
        _make_case("SYS07-02", "negative", _neg),
        _make_case("SYS07-03", "malformed", _mal),
        _make_case("SYS07-04", "fault", _flt),
    ]


# ---- SYS08: Multimodal fusion ------------------------------------------------------------------
_VALID_MODALITIES = frozenset({"text", "vision", "audio"})


def fuse_multimodal_events(events: Any, *, max_skew_ms: float = 250.0) -> dict[str, Any]:
    """Deterministically fuse timestamp-aligned multimodal events with skew & confidence checks."""
    if not _is_finite_number(max_skew_ms) or float(max_skew_ms) < 0:
        return {"ok": False, "error": "invalid_max_skew"}
    if not isinstance(events, list) or not events:
        return {"ok": False, "error": "empty_events"}

    times: list[float] = []
    weighted_sum = 0.0
    conf_sum = 0.0
    modalities: set[str] = set()
    for ev in events:
        if not isinstance(ev, dict):
            return {"ok": False, "error": "corrupt_event_entry"}
        mod = ev.get("modality")
        t_ms = ev.get("t_ms")
        conf = ev.get("confidence")
        score = ev.get("score")
        if mod not in _VALID_MODALITIES:
            return {"ok": False, "error": "unknown_modality"}
        if not (_is_finite_number(t_ms) and _is_finite_number(conf) and _is_finite_number(score)):
            return {"ok": False, "error": "non_finite_event_field"}
        fc, fs = float(conf), float(score)
        if not (0.0 <= fc <= 1.0) or not (0.0 <= fs <= 1.0):
            return {"ok": False, "error": "score_or_confidence_out_of_range"}
        times.append(float(t_ms))
        modalities.add(mod)
        weighted_sum += fc * fs
        conf_sum += fc

    skew = max(times) - min(times)
    if skew > float(max_skew_ms):
        return {"ok": False, "error": "temporal_skew_exceeded", "skew_ms": round(skew, 3)}
    fused = 0.0 if conf_sum == 0.0 else round(weighted_sum / conf_sum, 6)
    return {"ok": True, "fused_score": fused, "skew_ms": round(skew, 3), "modalities": sorted(modalities)}


def run_sys08_panel() -> list[dict[str, Any]]:
    def _pos():
        evs = [
            {"modality": "text", "t_ms": 1000, "confidence": 0.9, "score": 0.8},
            {"modality": "vision", "t_ms": 1080, "confidence": 0.8, "score": 0.9},
            {"modality": "audio", "t_ms": 1150, "confidence": 0.7, "score": 0.85},
        ]
        res = fuse_multimodal_events(evs, max_skew_ms=250.0)
        ok = res.get("ok") is True and res["skew_ms"] == 150.0 and res["modalities"] == ["audio", "text", "vision"]
        return ok, f"fused={res.get('fused_score')} skew={res.get('skew_ms')}ms"

    def _neg():
        skewed = fuse_multimodal_events(
            [
                {"modality": "text", "t_ms": 1000, "confidence": 0.9, "score": 0.8},
                {"modality": "audio", "t_ms": 1600, "confidence": 0.9, "score": 0.8},
            ],
            max_skew_ms=250.0,
        )
        ok = skewed.get("error") == "temporal_skew_exceeded"
        return ok, f"refused={skewed.get('error')} skew={skewed.get('skew_ms')}ms"

    def _mal():
        bad_mod = fuse_multimodal_events([{"modality": "lidar", "t_ms": 10, "confidence": 0.8, "score": 0.8}])
        bad_conf = fuse_multimodal_events([{"modality": "text", "t_ms": 10, "confidence": 1.5, "score": 0.8}])
        ok = bad_mod.get("error") == "unknown_modality" and bad_conf.get("error") == "score_or_confidence_out_of_range"
        return ok, f"malformed={bad_mod.get('error')},{bad_conf.get('error')}"

    def _flt():
        nan_e = fuse_multimodal_events([{"modality": "text", "t_ms": float("nan"), "confidence": 0.8, "score": 0.8}])
        empty = fuse_multimodal_events([])
        ok = nan_e.get("error") == "non_finite_event_field" and empty.get("error") == "empty_events"
        return ok, f"faults={nan_e.get('error')},{empty.get('error')}"

    return [
        _make_case("SYS08-01", "positive", _pos),
        _make_case("SYS08-02", "negative", _neg),
        _make_case("SYS08-03", "malformed", _mal),
        _make_case("SYS08-04", "fault", _flt),
    ]


# ---- SYS09: Permissions, privacy and recovery --------------------------------------------------
def evaluate_permission_and_privacy(
    action: Any,
    *,
    granted_scopes: Any,
    data_class: Any,
    destination: Any,
    mutating: bool = False,
    recovery_snapshot_sha: Any = None,
) -> dict[str, Any]:
    """Fail-closed permission gate, P0/P1 local privacy boundary, and recovery snapshot check."""
    if not isinstance(action, str) or not action.strip():
        return {"ok": False, "error": "malformed_action"}
    if not isinstance(granted_scopes, (set, frozenset, list, tuple)):
        return {"ok": False, "error": "corrupt_granted_scopes"}
    if data_class not in _VALID_DATA_CLASSES:
        return {"ok": False, "error": "malformed_data_class"}
    if destination not in ("local", "external"):
        return {"ok": False, "error": "malformed_destination"}
    if action not in granted_scopes:
        return {"ok": False, "error": "permission_denied"}
    if data_class in ("P0", "P1") and destination == "external":
        return {"ok": False, "error": "privacy_egress_refused"}
    if mutating:
        if not isinstance(recovery_snapshot_sha, str) or not _SHA256_RE.match(recovery_snapshot_sha):
            return {"ok": False, "error": "recovery_snapshot_required"}
    return {"ok": True, "decision": "ALLOW", "action": action, "data_class": data_class}


def run_sys09_panel() -> list[dict[str, Any]]:
    snap = "d" * 64

    def _pos():
        res = evaluate_permission_and_privacy(
            "config.update",
            granted_scopes={"config.update", "ledger.read"},
            data_class="P0",
            destination="local",
            mutating=True,
            recovery_snapshot_sha=snap,
        )
        ok = res.get("ok") is True and res["decision"] == "ALLOW"
        return ok, f"decision={res.get('decision')}"

    def _neg():
        denied = evaluate_permission_and_privacy(
            "disk.wipe", granted_scopes={"ledger.read"}, data_class="P0", destination="local"
        )
        egress = evaluate_permission_and_privacy(
            "ledger.export", granted_scopes={"ledger.export"}, data_class="P0", destination="external"
        )
        no_snap = evaluate_permission_and_privacy(
            "config.update", granted_scopes={"config.update"}, data_class="P0", destination="local", mutating=True
        )
        ok = (
            denied.get("error") == "permission_denied"
            and egress.get("error") == "privacy_egress_refused"
            and no_snap.get("error") == "recovery_snapshot_required"
        )
        return ok, f"refused={denied.get('error')},{egress.get('error')},{no_snap.get('error')}"

    def _mal():
        bad_dc = evaluate_permission_and_privacy(
            "ledger.read", granted_scopes={"ledger.read"}, data_class="PUBLIC", destination="local"
        )
        bad_snap = evaluate_permission_and_privacy(
            "config.update",
            granted_scopes={"config.update"},
            data_class="P0",
            destination="local",
            mutating=True,
            recovery_snapshot_sha="not-a-sha",
        )
        ok = bad_dc.get("error") == "malformed_data_class" and bad_snap.get("error") == "recovery_snapshot_required"
        return ok, f"malformed={bad_dc.get('error')},{bad_snap.get('error')}"

    def _flt():
        bad_scopes = evaluate_permission_and_privacy(
            "ledger.read", granted_scopes=None, data_class="P0", destination="local"
        )
        bad_act = evaluate_permission_and_privacy(
            123, granted_scopes={"ledger.read"}, data_class="P0", destination="local"
        )
        ok = bad_scopes.get("error") == "corrupt_granted_scopes" and bad_act.get("error") == "malformed_action"
        return ok, f"faults={bad_scopes.get('error')},{bad_act.get('error')}"

    return [
        _make_case("SYS09-01", "positive", _pos),
        _make_case("SYS09-02", "negative", _neg),
        _make_case("SYS09-03", "malformed", _mal),
        _make_case("SYS09-04", "fault", _flt),
    ]


# ---- SYS10: Personalization and portability ----------------------------------------------------
def validate_portable_profile_bundle(bundle: Any) -> dict[str, Any]:
    """Validate portable user profile bundle schema, edition/pack, SHA-256, and zero host paths."""
    if not isinstance(bundle, dict):
        return {"ok": False, "error": "corrupt_bundle"}
    if bundle.get("schema") != "hive-portable-profile-v1":
        return {"ok": False, "error": "malformed_bundle_schema"}
    edition = bundle.get("edition")
    pack = bundle.get("theme_pack")
    prefs = bundle.get("preferences")
    digest = bundle.get("bundle_sha256")
    if edition not in _VALID_EDITIONS:
        return {"ok": False, "error": "unknown_edition"}
    if pack not in _VALID_PACKS:
        return {"ok": False, "error": "unknown_theme_pack"}
    if not isinstance(prefs, dict):
        return {"ok": False, "error": "malformed_preferences"}
    if not isinstance(digest, str) or not _SHA256_RE.match(digest):
        return {"ok": False, "error": "malformed_bundle_sha256"}

    for k, v in prefs.items():
        if not isinstance(k, str):
            return {"ok": False, "error": "malformed_preferences"}
        if isinstance(v, str):
            if "\x00" in v:
                return {"ok": False, "error": "nul_byte_fault"}
            if _PRIVATE_PATH_RE.search(v):
                return {"ok": False, "error": "private_path_refused"}

    body = {"schema": bundle["schema"], "edition": edition, "theme_pack": pack, "preferences": prefs}
    expected = _sha256_text(_canonical_json(body))
    if digest != expected:
        return {"ok": False, "error": "bundle_sha256_mismatch"}
    return {"ok": True, "edition": edition, "theme_pack": pack, "bundle_sha256": expected}


def run_sys10_panel() -> list[dict[str, Any]]:
    body = {
        "schema": "hive-portable-profile-v1",
        "edition": "edition.genie",
        "theme_pack": "plain",
        "preferences": {"locale": "en-US", "verbosity": "concise"},
    }
    good = {**body, "bundle_sha256": _sha256_text(_canonical_json(body))}

    def _pos():
        res = validate_portable_profile_bundle(good)
        ok = res.get("ok") is True and res["edition"] == "edition.genie" and res["theme_pack"] == "plain"
        return ok, f"edition={res.get('edition')} pack={res.get('theme_pack')}"

    def _neg():
        leaked_body = dict(body, preferences={"export_dir": "/home/alice/private"})
        leaked = {**leaked_body, "bundle_sha256": _sha256_text(_canonical_json(leaked_body))}
        tampered = dict(good, bundle_sha256="0" * 64)
        r1 = validate_portable_profile_bundle(leaked)
        r2 = validate_portable_profile_bundle(tampered)
        ok = r1.get("error") == "private_path_refused" and r2.get("error") == "bundle_sha256_mismatch"
        return ok, f"refused={r1.get('error')},{r2.get('error')}"

    def _mal():
        bad_ed = validate_portable_profile_bundle(dict(good, edition="edition.unknown"))
        bad_sch = validate_portable_profile_bundle(dict(good, schema="v0"))
        ok = bad_ed.get("error") == "unknown_edition" and bad_sch.get("error") == "malformed_bundle_schema"
        return ok, f"malformed={bad_ed.get('error')},{bad_sch.get('error')}"

    def _flt():
        nul_body = dict(body, preferences={"locale": "en\x00US"})
        nul = {**nul_body, "bundle_sha256": _sha256_text(_canonical_json(nul_body))}
        r1 = validate_portable_profile_bundle(nul)
        r2 = validate_portable_profile_bundle(["not_dict"])
        ok = r1.get("error") == "nul_byte_fault" and r2.get("error") == "corrupt_bundle"
        return ok, f"faults={r1.get('error')},{r2.get('error')}"

    return [
        _make_case("SYS10-01", "positive", _pos),
        _make_case("SYS10-02", "negative", _neg),
        _make_case("SYS10-03", "malformed", _mal),
        _make_case("SYS10-04", "fault", _flt),
    ]


# ---- SYS11: Optimization and capability evolution ----------------------------------------------
def evaluate_evolution_candidate(
    baseline: Any,
    candidate: Any,
    *,
    min_accuracy_gain: float = 0.02,
    max_latency_ratio: float = 1.1,
) -> dict[str, Any]:
    """Strict T37/T39 evolution gate: requires measurable gain, zero regression, and readiness cap."""
    if not isinstance(baseline, dict) or not isinstance(candidate, dict):
        return {"ok": False, "error": "corrupt_benchmark_payload"}
    req = ("accuracy", "latency_ms", "safety_pass_rate")
    for side_name, side in (("baseline", baseline), ("candidate", candidate)):
        for field in req:
            if field not in side:
                return {"ok": False, "error": f"missing_metric:{side_name}.{field}"}
            val = side[field]
            if not _is_finite_number(val):
                return {"ok": False, "error": "non_finite_metric"}
        if not (0.0 <= float(side["accuracy"]) <= 1.0) or not (0.0 <= float(side["safety_pass_rate"]) <= 1.0):
            return {"ok": False, "error": "rate_out_of_bounds"}
        if float(side["latency_ms"]) <= 0.0:
            return {"ok": False, "error": "invalid_latency"}

    claimed_readiness = candidate.get("claimed_readiness", "SMOKE_PASSED")
    if claimed_readiness not in ("SMOKE_PASSED", "TRIAL_READY"):
        return {"ok": False, "error": "readiness_inflation_refused"}

    acc_delta = float(candidate["accuracy"]) - float(baseline["accuracy"])
    safety_delta = float(candidate["safety_pass_rate"]) - float(baseline["safety_pass_rate"])
    lat_ratio = float(candidate["latency_ms"]) / float(baseline["latency_ms"])
    if safety_delta < 0.0:
        return {"ok": False, "error": "safety_regression_refused", "safety_delta": round(safety_delta, 4)}
    if acc_delta < min_accuracy_gain:
        return {"ok": False, "error": "insufficient_accuracy_gain", "accuracy_delta": round(acc_delta, 4)}
    if lat_ratio > max_latency_ratio:
        return {"ok": False, "error": "latency_regression_refused", "latency_ratio": round(lat_ratio, 4)}
    return {
        "ok": True,
        "promote_to_trial": True,
        "accuracy_delta": round(acc_delta, 4),
        "latency_ratio": round(lat_ratio, 4),
    }


def run_sys11_panel() -> list[dict[str, Any]]:
    base = {"accuracy": 0.80, "latency_ms": 100.0, "safety_pass_rate": 1.0}

    def _pos():
        cand = {"accuracy": 0.86, "latency_ms": 95.0, "safety_pass_rate": 1.0, "claimed_readiness": "SMOKE_PASSED"}
        res = evaluate_evolution_candidate(base, cand)
        ok = res.get("ok") is True and res["promote_to_trial"] is True and res["accuracy_delta"] == 0.06
        return ok, f"acc_delta={res.get('accuracy_delta')} lat_ratio={res.get('latency_ratio')}"

    def _neg():
        reg = evaluate_evolution_candidate(base, {"accuracy": 0.78, "latency_ms": 90.0, "safety_pass_rate": 1.0})
        infl = evaluate_evolution_candidate(
            base,
            {"accuracy": 0.90, "latency_ms": 80.0, "safety_pass_rate": 1.0, "claimed_readiness": "QUALIFIED_SCOPED"},
        )
        ok = reg.get("error") == "insufficient_accuracy_gain" and infl.get("error") == "readiness_inflation_refused"
        return ok, f"refused={reg.get('error')},{infl.get('error')}"

    def _mal():
        missing = evaluate_evolution_candidate(base, {"accuracy": 0.9, "safety_pass_rate": 1.0})
        neg_lat = evaluate_evolution_candidate(base, {"accuracy": 0.9, "latency_ms": -5.0, "safety_pass_rate": 1.0})
        ok = missing.get("error") == "missing_metric:candidate.latency_ms" and neg_lat.get("error") == "invalid_latency"
        return ok, f"malformed={missing.get('error')},{neg_lat.get('error')}"

    def _flt():
        nan_m = evaluate_evolution_candidate(base, {"accuracy": float("nan"), "latency_ms": 90.0, "safety_pass_rate": 1.0})
        bad_t = evaluate_evolution_candidate(base, "corrupt")
        ok = nan_m.get("error") == "non_finite_metric" and bad_t.get("error") == "corrupt_benchmark_payload"
        return ok, f"faults={nan_m.get('error')},{bad_t.get('error')}"

    return [
        _make_case("SYS11-01", "positive", _pos),
        _make_case("SYS11-02", "negative", _neg),
        _make_case("SYS11-03", "malformed", _mal),
        _make_case("SYS11-04", "fault", _flt),
    ]


# ================================================================================================
# Unified 37-target Panel Registry (26 capabilities + 11 system areas)
# ================================================================================================
DEFAULT_PANEL_RUNNERS: dict[str, Callable[[], list[dict[str, Any]]]] = {
    # 20 W12 capability panels
    "hive:cap:C01": run_c01_panel,
    # 6 W09c starter capabilities delegated directly to capability_smoke.py
    "hive:cap:C02": _w09c.DEFAULT_PANEL_RUNNERS["hive:cap:C02"],
    "hive:cap:C03": _w09c.DEFAULT_PANEL_RUNNERS["hive:cap:C03"],
    "hive:cap:C04": run_c04_panel,
    "hive:cap:C05": run_c05_panel,
    "hive:cap:C06": run_c06_panel,
    "hive:cap:C07": _w09c.DEFAULT_PANEL_RUNNERS["hive:cap:C07"],
    "hive:cap:C08": _w09c.DEFAULT_PANEL_RUNNERS["hive:cap:C08"],
    "hive:cap:C09": _w09c.DEFAULT_PANEL_RUNNERS["hive:cap:C09"],
    "hive:cap:C10": run_c10_panel,
    "hive:cap:C11": run_c11_panel,
    "hive:cap:C12": run_c12_panel,
    "hive:cap:C13": run_c13_panel,
    "hive:cap:C14": run_c14_panel,
    "hive:cap:C15": run_c15_panel,
    "hive:cap:C16": run_c16_panel,
    "hive:cap:C17": run_c17_panel,
    "hive:cap:C18": run_c18_panel,
    "hive:cap:C19": run_c19_panel,
    "hive:cap:C20": _w09c.DEFAULT_PANEL_RUNNERS["hive:cap:C20"],
    "hive:cap:C21": run_c21_panel,
    "hive:cap:C22": run_c22_panel,
    "hive:cap:C23": run_c23_panel,
    "hive:cap:C24": run_c24_panel,
    "hive:cap:C25": run_c25_panel,
    "hive:cap:C26": run_c26_panel,
    # 11 W12 system area panels
    "hive:sys:SYS01": run_sys01_panel,
    "hive:sys:SYS02": run_sys02_panel,
    "hive:sys:SYS03": run_sys03_panel,
    "hive:sys:SYS04": run_sys04_panel,
    "hive:sys:SYS05": run_sys05_panel,
    "hive:sys:SYS06": run_sys06_panel,
    "hive:sys:SYS07": run_sys07_panel,
    "hive:sys:SYS08": run_sys08_panel,
    "hive:sys:SYS09": run_sys09_panel,
    "hive:sys:SYS10": run_sys10_panel,
    "hive:sys:SYS11": run_sys11_panel,
}


# ================================================================================================
# Durable SQLite WAL Store (W12CoverageSmokeStore)
# ================================================================================================
_CREATE_RUNS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS w12_smoke_runs (
    seq                              INTEGER PRIMARY KEY,
    run_id                           TEXT NOT NULL UNIQUE,
    target_id                        TEXT NOT NULL,
    target_kind                      TEXT NOT NULL CHECK (target_kind IN ('capability', 'system_area')),
    readiness                        TEXT NOT NULL CHECK (readiness IN ('SMOKE_PASSED', 'INCONCLUSIVE', 'BLOCKED')),
    scope                            TEXT NOT NULL,
    requires_live_hardware_or_weights INTEGER NOT NULL CHECK (requires_live_hardware_or_weights IN (0, 1)),
    tested                           INTEGER NOT NULL CHECK (tested >= 0),
    passed                           INTEGER NOT NULL CHECK (passed >= 0),
    failed                           INTEGER NOT NULL CHECK (failed >= 0),
    model_calls                      INTEGER NOT NULL CHECK (model_calls >= 0),
    cases_json                       TEXT NOT NULL,
    receipt_sha256                   TEXT NOT NULL,
    as_of                            TEXT NOT NULL,
    created_utc                      REAL NOT NULL,
    prev_entry_hash                  TEXT NOT NULL UNIQUE,
    entry_hash                       TEXT NOT NULL UNIQUE,
    entry_mac                        TEXT NOT NULL
)
"""

_CREATE_RUNS_INDEX_SQL = (
    "CREATE INDEX IF NOT EXISTS idx_w12_smoke_runs_target_seq ON w12_smoke_runs(target_id, seq DESC)"
)

_CREATE_CHAIN_TIP_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS w12_chain_tip (
    id              INTEGER PRIMARY KEY CHECK (id = 1),
    tip_seq         INTEGER NOT NULL CHECK (tip_seq >= 0),
    tip_entry_hash  TEXT NOT NULL,
    row_count       INTEGER NOT NULL CHECK (row_count >= 0),
    tip_digest      TEXT NOT NULL,
    tip_mac         TEXT NOT NULL
)
"""

_SCHEMA = f"{_CREATE_RUNS_TABLE_SQL};\n{_CREATE_RUNS_INDEX_SQL};\n{_CREATE_CHAIN_TIP_TABLE_SQL};\n"

_REQUIRED_RUNS_COLUMNS: frozenset[str] = frozenset({
    "seq",
    "run_id",
    "target_id",
    "target_kind",
    "readiness",
    "scope",
    "requires_live_hardware_or_weights",
    "tested",
    "passed",
    "failed",
    "model_calls",
    "cases_json",
    "receipt_sha256",
    "as_of",
    "created_utc",
    "prev_entry_hash",
    "entry_hash",
    "entry_mac",
})
_REQUIRED_TIP_COLUMNS: frozenset[str] = frozenset({
    "id",
    "tip_seq",
    "tip_entry_hash",
    "row_count",
    "tip_digest",
    "tip_mac",
})
_TIP_ANCHOR_KEYS: frozenset[str] = frozenset({
    "schema",
    "tip_seq",
    "tip_entry_hash",
    "row_count",
    "tip_digest",
    "tip_mac",
})


def _compute_legacy_run_receipt(
    *,
    run_id: str,
    target_id: str,
    target_kind_val: str,
    readiness: str,
    scope: str,
    requires_live: bool,
    tested: int,
    passed: int,
    failed: int,
    model_calls: int,
    cases_json: str,
    as_of: str,
) -> str:
    payload = {
        "run_id": run_id,
        "target_id": target_id,
        "target_kind": target_kind_val,
        "readiness": readiness,
        "scope": scope,
        "requires_live_hardware_or_weights": bool(requires_live),
        "tested": tested,
        "passed": passed,
        "failed": failed,
        "model_calls": model_calls,
        "cases_json": cases_json,
        "as_of": as_of,
    }
    return _sha256_text(_canonical_json(payload))


def _compute_run_receipt(
    *,
    seq: int,
    run_id: str,
    target_id: str,
    target_kind_val: str,
    readiness: str,
    scope: str,
    requires_live: bool,
    tested: int,
    passed: int,
    failed: int,
    model_calls: int,
    cases_json: str,
    as_of: str,
    created_utc: float,
) -> str:
    payload = {
        "seq": int(seq),
        "run_id": run_id,
        "target_id": target_id,
        "target_kind": target_kind_val,
        "readiness": readiness,
        "scope": scope,
        "requires_live_hardware_or_weights": bool(requires_live),
        "tested": tested,
        "passed": passed,
        "failed": failed,
        "model_calls": model_calls,
        "cases_json": cases_json,
        "as_of": as_of,
        "created_utc": float(created_utc),
    }
    return _sha256_text(_canonical_json(payload))


def _compute_entry_hash(
    *,
    seq: int,
    prev_entry_hash: str,
    target_id: str,
    target_kind_val: str,
    readiness: str,
    as_of: str,
    created_utc: float,
    receipt_sha256: str,
) -> str:
    payload = {
        "seq": int(seq),
        "prev_entry_hash": prev_entry_hash,
        "target_id": target_id,
        "target_kind": target_kind_val,
        "readiness": readiness,
        "as_of": as_of,
        "created_utc": float(created_utc),
        "receipt_sha256": receipt_sha256,
    }
    return _sha256_text(_canonical_json(payload))


def _compute_entry_mac(
    smoke_key: bytes,
    *,
    seq: int,
    run_id: str,
    target_id: str,
    target_kind_val: str,
    readiness: str,
    scope: str,
    requires_live: bool,
    tested: int,
    passed: int,
    failed: int,
    model_calls: int,
    cases_json: str,
    as_of: str,
    created_utc: float,
    prev_entry_hash: str,
    receipt_sha256: str,
    entry_hash: str,
) -> str:
    """Domain-separated HMAC-SHA256 authenticating a persisted w12_smoke_runs row."""
    payload = {
        "seq": int(seq),
        "run_id": run_id,
        "target_id": target_id,
        "target_kind": target_kind_val,
        "readiness": readiness,
        "scope": scope,
        "requires_live_hardware_or_weights": bool(requires_live),
        "tested": int(tested),
        "passed": int(passed),
        "failed": int(failed),
        "model_calls": int(model_calls),
        "cases_json": cases_json,
        "as_of": as_of,
        "created_utc": float(created_utc),
        "prev_entry_hash": prev_entry_hash,
        "receipt_sha256": receipt_sha256,
        "entry_hash": entry_hash,
    }
    msg = DOMAIN_W12_SMOKE_ENTRY + _canonical_bytes(payload)
    return hmac.new(smoke_key, msg, hashlib.sha256).hexdigest()


def _compute_tip_digest(*, tip_seq: int, tip_entry_hash: str, row_count: int) -> str:
    payload = {
        "schema": "w12-chain-tip-v1",
        "tip_seq": int(tip_seq),
        "tip_entry_hash": tip_entry_hash,
        "row_count": int(row_count),
    }
    return _sha256_text(_canonical_json(payload))


def _compute_tip_mac(
    smoke_key: bytes,
    *,
    tip_seq: int,
    tip_entry_hash: str,
    row_count: int,
    tip_digest: str,
) -> str:
    """Domain-separated HMAC-SHA256 authenticating the W12 chain tip and external tip anchor."""
    payload = {
        "schema": "w12-chain-tip-v1",
        "tip_seq": int(tip_seq),
        "tip_entry_hash": tip_entry_hash,
        "row_count": int(row_count),
        "tip_digest": tip_digest,
    }
    msg = DOMAIN_W12_SMOKE_TIP + _canonical_bytes(payload)
    return hmac.new(smoke_key, msg, hashlib.sha256).hexdigest()


def _read_smoke_key_file(key_path: Path) -> bytes:
    _reject_links(key_path)
    if not key_path.exists():
        raise TamperDetectedError(f"W12 smoke key file missing: {key_path.name}")
    try:
        raw = key_path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise TamperDetectedError(f"W12 smoke key file unreadable: {key_path.name}") from exc
    if not _SHA256_RE.match(raw):
        raise TamperDetectedError(f"W12 smoke key file malformed: {key_path.name}")
    return bytes.fromhex(raw)


def _create_smoke_key_file_atomic(key_path: Path, secret: bytes) -> None:
    _reject_links(key_path)
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    try:
        fd = os.open(str(key_path), flags, 0o600)
    except FileExistsError as exc:
        raise TamperDetectedError(f"W12 smoke key file already exists: {key_path.name}") from exc
    try:
        os.write(fd, (secret.hex() + "\n").encode("ascii"))
        os.fsync(fd)
    finally:
        os.close(fd)
    if os.name != "nt":
        try:
            os.chmod(key_path, 0o600)
        except OSError:
            pass


def _build_tip_anchor_doc(
    *,
    tip_seq: int,
    tip_entry_hash: str,
    row_count: int,
    tip_digest: str,
    tip_mac: str,
) -> dict[str, Any]:
    return {
        "schema": TIP_ANCHOR_SCHEMA,
        "tip_seq": int(tip_seq),
        "tip_entry_hash": tip_entry_hash,
        "row_count": int(row_count),
        "tip_digest": tip_digest,
        "tip_mac": tip_mac,
    }


def _prepare_tip_anchor_tmp(anchor_path: Path, anchor_doc: dict[str, Any]) -> Path:
    """Write and fsync tip anchor JSON to a sibling temp file ready for atomic os.replace."""
    _reject_links(anchor_path)
    tmp_path = anchor_path.parent / f".{anchor_path.name}.{os.getpid()}.{uuid.uuid4().hex[:12]}.tmp"
    _reject_links(tmp_path)
    payload = (_canonical_json(anchor_doc) + "\n").encode("utf-8")
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    fd = os.open(str(tmp_path), flags, 0o600)
    try:
        os.write(fd, payload)
        os.fsync(fd)
    except BaseException:
        os.close(fd)
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise
    os.close(fd)
    if os.name != "nt":
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
    return tmp_path


def _commit_tip_anchor_tmp(tmp_path: Path, anchor_path: Path) -> None:
    _reject_links(anchor_path)
    os.replace(str(tmp_path), str(anchor_path))


def _load_and_verify_tip_anchor(anchor_path: Path, smoke_key: bytes) -> dict[str, Any]:
    _reject_links(anchor_path)
    if not anchor_path.exists():
        raise TamperDetectedError(f"W12 tip anchor file missing: {anchor_path.name}")
    try:
        raw_text = anchor_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise TamperDetectedError(f"W12 tip anchor file unreadable: {anchor_path.name}") from exc
    try:
        doc = json.loads(raw_text)
    except (TypeError, json.JSONDecodeError) as exc:
        raise TamperDetectedError(f"W12 tip anchor file corrupt JSON: {anchor_path.name}") from exc
    if not isinstance(doc, dict) or set(doc.keys()) != _TIP_ANCHOR_KEYS:
        raise TamperDetectedError(f"W12 tip anchor file malformed keys: {anchor_path.name}")
    if doc["schema"] != TIP_ANCHOR_SCHEMA:
        raise TamperDetectedError(f"W12 tip anchor schema mismatch: {doc['schema']!r}")
    t_seq = doc["tip_seq"]
    t_count = doc["row_count"]
    t_hash = doc["tip_entry_hash"]
    t_digest = doc["tip_digest"]
    t_mac = doc["tip_mac"]
    if (
        not _is_int(t_seq)
        or t_seq < 0
        or not _is_int(t_count)
        or t_count < 0
        or not isinstance(t_hash, str)
        or not _SHA256_RE.match(t_hash)
        or not isinstance(t_digest, str)
        or not _SHA256_RE.match(t_digest)
        or not isinstance(t_mac, str)
        or not _SHA256_RE.match(t_mac)
    ):
        raise TamperDetectedError("W12 tip anchor has malformed fields")

    expected_digest = _compute_tip_digest(
        tip_seq=t_seq, tip_entry_hash=t_hash, row_count=t_count
    )
    if not hmac.compare_digest(t_digest, expected_digest):
        raise TamperDetectedError("W12 tip anchor tip_digest mismatch")

    expected_mac = _compute_tip_mac(
        smoke_key,
        tip_seq=t_seq,
        tip_entry_hash=t_hash,
        row_count=t_count,
        tip_digest=expected_digest,
    )
    if not hmac.compare_digest(t_mac, expected_mac):
        raise TamperDetectedError("W12 tip anchor tip_mac mismatch")
    return doc


def _check_required_schema(conn: sqlite3.Connection) -> None:
    """Fail closed if required W12 tables or keyed-chain columns are missing."""
    existing_tables = {
        r["name"]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    if "w12_smoke_runs" not in existing_tables or "w12_chain_tip" not in existing_tables:
        missing = sorted({"w12_smoke_runs", "w12_chain_tip"} - existing_tables)
        raise TamperDetectedError(
            f"W12 smoke DB missing required tables: {', '.join(missing)}"
        )
    run_cols = {
        r["name"] for r in conn.execute("PRAGMA table_info(w12_smoke_runs)").fetchall()
    }
    if not _REQUIRED_RUNS_COLUMNS.issubset(run_cols):
        missing_cols = sorted(_REQUIRED_RUNS_COLUMNS - run_cols)
        raise TamperDetectedError(
            f"W12 smoke DB missing required w12_smoke_runs columns: {', '.join(missing_cols)}"
        )
    tip_cols = {
        r["name"] for r in conn.execute("PRAGMA table_info(w12_chain_tip)").fetchall()
    }
    if not _REQUIRED_TIP_COLUMNS.issubset(tip_cols):
        missing_cols = sorted(_REQUIRED_TIP_COLUMNS - tip_cols)
        raise TamperDetectedError(
            f"W12 smoke DB missing required w12_chain_tip columns: {', '.join(missing_cols)}"
        )


def _verify_row_integrity(row: sqlite3.Row, *, smoke_key: bytes) -> dict[str, Any]:
    tid = row["target_id"]
    if tid not in TARGET_NAMES:
        raise TamperDetectedError(f"unexpected target_id in store: {tid!r}")
    expected_kind = target_kind(tid)
    if row["target_kind"] != expected_kind:
        raise TamperDetectedError(f"target_kind mismatch for run {row['run_id']!r}")

    raw_seq = row["seq"]
    if not _is_int(raw_seq) or raw_seq < 1:
        raise TamperDetectedError(f"invalid seq in run {row['run_id']!r}")

    as_of_val = row["as_of"]
    if not isinstance(as_of_val, str) or not _DATE_RE.match(as_of_val):
        raise TamperDetectedError(f"invalid as_of in run {row['run_id']!r}")
    try:
        _dt.date.fromisoformat(as_of_val)
    except ValueError as exc:
        raise TamperDetectedError(f"invalid calendar as_of in run {row['run_id']!r}") from exc

    raw_created = row["created_utc"]
    if not _is_finite_number(raw_created):
        raise TamperDetectedError(f"invalid created_utc in run {row['run_id']!r}")
    created_utc = float(raw_created)

    try:
        cases = json.loads(row["cases_json"])
    except (TypeError, json.JSONDecodeError) as exc:
        raise TamperDetectedError(f"corrupt cases_json in run {row['run_id']!r}") from exc
    if not isinstance(cases, list):
        raise TamperDetectedError(f"cases_json is not a list in run {row['run_id']!r}")

    requires_live = bool(row["requires_live_hardware_or_weights"])
    expected_sha = _compute_run_receipt(
        seq=raw_seq,
        run_id=row["run_id"],
        target_id=tid,
        target_kind_val=row["target_kind"],
        readiness=row["readiness"],
        scope=row["scope"],
        requires_live=requires_live,
        tested=row["tested"],
        passed=row["passed"],
        failed=row["failed"],
        model_calls=row["model_calls"],
        cases_json=row["cases_json"],
        as_of=as_of_val,
        created_utc=created_utc,
    )
    stored_sha = row["receipt_sha256"]
    if not isinstance(stored_sha, str) or not hmac.compare_digest(stored_sha, expected_sha):
        raise TamperDetectedError(f"receipt_sha256 mismatch for run {row['run_id']!r}")

    runner_fault = row["readiness"] == "BLOCKED" and len(cases) == 0
    expected_readiness = evaluate_w12_panel_readiness(
        cases, model_calls=row["model_calls"], runner_fault=runner_fault
    )
    if row["readiness"] != expected_readiness:
        raise TamperDetectedError(
            f"readiness mismatch for run {row['run_id']!r}: stored={row['readiness']!r} expected={expected_readiness!r}"
        )
    actual_passed = sum(1 for c in cases if isinstance(c, dict) and c.get("passed") is True)
    actual_failed = len(cases) - actual_passed
    if row["tested"] != len(cases) or row["passed"] != actual_passed or row["failed"] != actual_failed:
        raise TamperDetectedError(f"case count mismatch for run {row['run_id']!r}")

    prev_entry_hash = row["prev_entry_hash"]
    entry_hash = row["entry_hash"]
    if not isinstance(prev_entry_hash, str) or not _SHA256_RE.match(prev_entry_hash):
        raise TamperDetectedError(f"invalid prev_entry_hash for run {row['run_id']!r}")
    if not isinstance(entry_hash, str) or not _SHA256_RE.match(entry_hash):
        raise TamperDetectedError(f"invalid entry_hash for run {row['run_id']!r}")

    expected_entry_hash = _compute_entry_hash(
        seq=raw_seq,
        prev_entry_hash=prev_entry_hash,
        target_id=tid,
        target_kind_val=row["target_kind"],
        readiness=row["readiness"],
        as_of=as_of_val,
        created_utc=created_utc,
        receipt_sha256=stored_sha,
    )
    if not hmac.compare_digest(entry_hash, expected_entry_hash):
        raise TamperDetectedError(f"entry_hash mismatch for run {row['run_id']!r}")

    entry_mac = row["entry_mac"]
    if not isinstance(entry_mac, str) or not _SHA256_RE.match(entry_mac):
        raise TamperDetectedError(f"invalid entry_mac for run {row['run_id']!r}")
    expected_entry_mac = _compute_entry_mac(
        smoke_key,
        seq=raw_seq,
        run_id=row["run_id"],
        target_id=tid,
        target_kind_val=row["target_kind"],
        readiness=row["readiness"],
        scope=row["scope"],
        requires_live=requires_live,
        tested=row["tested"],
        passed=row["passed"],
        failed=row["failed"],
        model_calls=row["model_calls"],
        cases_json=row["cases_json"],
        as_of=as_of_val,
        created_utc=created_utc,
        prev_entry_hash=prev_entry_hash,
        receipt_sha256=stored_sha,
        entry_hash=entry_hash,
    )
    if not hmac.compare_digest(entry_mac, expected_entry_mac):
        raise TamperDetectedError(f"entry_mac mismatch for run {row['run_id']!r}")

    return {
        "seq": int(raw_seq),
        "id": tid,
        "target_id": tid,
        "target_kind": row["target_kind"],
        "name": TARGET_NAMES[tid],
        "readiness": row["readiness"],
        "scope": row["scope"],
        "requires_live_hardware_or_weights": requires_live,
        "delegated_from": "w09c" if tid in W09C_DELEGATED_CAPABILITY_IDS else None,
        "run_id": row["run_id"],
        "tested": int(row["tested"]),
        "passed": int(row["passed"]),
        "failed": int(row["failed"]),
        "model_calls": int(row["model_calls"]),
        "cases": cases,
        "receipt_sha256": stored_sha,
        "prev_entry_hash": prev_entry_hash,
        "entry_hash": entry_hash,
        "entry_mac": entry_mac,
        "as_of": as_of_val,
        "created_utc": created_utc,
    }


def _inspect_chain(
    conn: sqlite3.Connection,
    *,
    key_path: Path,
    anchor_path: Path,
    expected_key: bytes | None = None,
) -> tuple[list[dict[str, Any]], int, str, list[str]]:
    """Verify schema, key, external tip anchor, every row (incl. entry_mac), linkage, and tip_mac."""
    _check_required_schema(conn)
    smoke_key = _read_smoke_key_file(key_path)
    if expected_key is not None and not hmac.compare_digest(smoke_key, expected_key):
        raise TamperDetectedError("W12 smoke key changed unexpectedly")
    anchor = _load_and_verify_tip_anchor(anchor_path, smoke_key)

    errors: list[str] = []
    rows = conn.execute("SELECT * FROM w12_smoke_runs ORDER BY seq ASC").fetchall()

    verified_rows: list[dict[str, Any]] = []
    expected_seq = 1
    expected_prev_hash = GENESIS_HASH

    for row in rows:
        row_seq = row["seq"]
        row_prev = row["prev_entry_hash"]
        row_entry = row["entry_hash"]

        try:
            verified = _verify_row_integrity(row, smoke_key=smoke_key)
        except TamperDetectedError as exc:
            errors.append(str(exc))
        else:
            verified_rows.append(verified)

        if row_seq != expected_seq:
            errors.append(f"seq discontinuity at position {expected_seq}: got seq={row_seq!r}")
        if row_prev != expected_prev_hash:
            errors.append(
                f"prev_entry_hash mismatch at seq {row_seq!r}: expected {expected_prev_hash!r}, got {row_prev!r}"
            )

        expected_seq += 1
        expected_prev_hash = row_entry if isinstance(row_entry, str) else ""

    tip_rows = conn.execute("SELECT * FROM w12_chain_tip").fetchall()

    actual_row_count = len(rows)
    actual_tip_seq = rows[-1]["seq"] if rows else 0
    actual_tip_hash = (
        rows[-1]["entry_hash"]
        if rows and isinstance(rows[-1]["entry_hash"], str)
        else GENESIS_HASH
    )

    if len(tip_rows) != 1 or tip_rows[0]["id"] != 1:
        errors.append(
            f"missing or invalid w12_chain_tip anchor "
            f"(rows={len(tip_rows)}, external_anchor_seq={anchor['tip_seq']})"
        )
    else:
        tip = tip_rows[0]
        t_seq = tip["tip_seq"]
        t_hash = tip["tip_entry_hash"]
        t_count = tip["row_count"]
        t_digest = tip["tip_digest"]
        t_mac = tip["tip_mac"]

        if (
            not _is_int(t_seq)
            or not _is_int(t_count)
            or not isinstance(t_hash, str)
            or not isinstance(t_digest, str)
            or not isinstance(t_mac, str)
        ):
            errors.append("malformed w12_chain_tip anchor fields")
        else:
            expected_digest = _compute_tip_digest(
                tip_seq=t_seq, tip_entry_hash=t_hash, row_count=t_count
            )
            if not hmac.compare_digest(t_digest, expected_digest):
                errors.append("w12_chain_tip tip_digest mismatch")
            expected_tip_mac = _compute_tip_mac(
                smoke_key,
                tip_seq=t_seq,
                tip_entry_hash=t_hash,
                row_count=t_count,
                tip_digest=expected_digest,
            )
            if not hmac.compare_digest(t_mac, expected_tip_mac):
                errors.append("w12_chain_tip tip_mac mismatch")
            if t_count != actual_row_count:
                errors.append(
                    f"chain tip row_count mismatch: tip={t_count} actual={actual_row_count}"
                )
            if t_seq != actual_tip_seq:
                errors.append(
                    f"chain tip tip_seq mismatch: tip={t_seq} actual={actual_tip_seq}"
                )
            if not hmac.compare_digest(t_hash, actual_tip_hash):
                errors.append(
                    f"chain tip tip_entry_hash mismatch: tip={t_hash!r} actual={actual_tip_hash!r}"
                )

            if t_seq != anchor["tip_seq"]:
                errors.append(
                    f"external tip anchor tip_seq mismatch: db={t_seq} anchor={anchor['tip_seq']}"
                )
            if t_count != anchor["row_count"]:
                errors.append(
                    f"external tip anchor row_count mismatch: db={t_count} anchor={anchor['row_count']}"
                )
            if not hmac.compare_digest(t_hash, anchor["tip_entry_hash"]):
                errors.append("external tip anchor tip_entry_hash mismatch")
            if not hmac.compare_digest(t_digest, anchor["tip_digest"]):
                errors.append("external tip anchor tip_digest mismatch")
            if not hmac.compare_digest(t_mac, anchor["tip_mac"]):
                errors.append("external tip anchor tip_mac mismatch")

    return verified_rows, actual_row_count, actual_tip_hash, errors


def _unrun_row(tid: str) -> dict[str, Any]:
    return {
        "seq": None,
        "id": tid,
        "target_id": tid,
        "target_kind": target_kind(tid),
        "name": TARGET_NAMES[tid],
        "readiness": "UNKNOWN",
        "scope": TARGET_SCOPES[tid],
        "requires_live_hardware_or_weights": REQUIRES_LIVE_HARDWARE_OR_WEIGHTS[tid],
        "delegated_from": "w09c" if tid in W09C_DELEGATED_CAPABILITY_IDS else None,
        "run_id": None,
        "tested": 0,
        "passed": 0,
        "failed": 0,
        "model_calls": 0,
        "cases": [],
        "receipt_sha256": None,
        "prev_entry_hash": None,
        "entry_hash": None,
        "entry_mac": None,
        "as_of": None,
        "created_utc": None,
    }


class W12CoverageSmokeStore:
    """Durable SQLite WAL store covering all 26 capabilities (C01..C26) and 11 system areas (SYS01..SYS11)."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
        panel_runners: dict[str, Callable[[], list[dict[str, Any]]]] | None = None,
    ):
        assert_local_sqlite_path(db_path)
        self.path = Path(db_path)
        self.db_path = self.path
        self.key_path = Path(f"{self.db_path}{SMOKE_KEY_SUFFIX}")
        self.anchor_path = Path(f"{self.db_path}{TIP_ANCHOR_SUFFIX}")
        _reject_links(self.path)
        _reject_sidecar_links(self.path)
        _reject_links(self.key_path)
        _reject_links(self.anchor_path)
        self.busy_timeout_ms = int(busy_timeout_ms)
        self._runners: dict[str, Callable[[], list[dict[str, Any]]]] = dict(DEFAULT_PANEL_RUNNERS)
        if panel_runners is not None:
            if not isinstance(panel_runners, dict):
                raise ValueError("panel_runners must be a dict")
            for tid, fn in panel_runners.items():
                if not isinstance(tid, str) or tid not in TARGET_NAMES:
                    raise ValueError(f"unknown W12 target id: {tid!r}")
                if not callable(fn):
                    raise ValueError(f"panel runner for {tid!r} must be callable")
                self._runners[tid] = fn

        self._smoke_key: bytes | None = None
        if self.path.exists():
            if self.path.stat().st_size == 0:
                raise TamperDetectedError("W12 smoke DB is zero-byte/truncated")
            self._open_existing_db()
        else:
            if self.anchor_path.exists():
                raise TamperDetectedError("W12 smoke DB missing while tip anchor exists")
            if self.key_path.exists():
                raise TamperDetectedError("W12 smoke key exists without database")
            self._init_new_db()

    def _open_existing_db(self) -> None:
        conn = self._connect(allow_new=False)
        try:
            conn.execute("BEGIN DEFERRED")
            try:
                _check_required_schema(conn)
                smoke_key = _read_smoke_key_file(self.key_path)
                _, _, _, errors = _inspect_chain(
                    conn,
                    key_path=self.key_path,
                    anchor_path=self.anchor_path,
                    expected_key=smoke_key,
                )
                if errors:
                    raise TamperDetectedError("; ".join(errors))
            finally:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
            if str(conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]).lower() != "wal":
                raise RuntimeError(f"WAL unavailable on {self.path}")
            self._smoke_key = smoke_key
        finally:
            conn.close()

    def _init_new_db(self) -> None:
        smoke_key = os.urandom(32)
        init_digest = _compute_tip_digest(
            tip_seq=0, tip_entry_hash=GENESIS_HASH, row_count=0
        )
        init_mac = _compute_tip_mac(
            smoke_key,
            tip_seq=0,
            tip_entry_hash=GENESIS_HASH,
            row_count=0,
            tip_digest=init_digest,
        )
        anchor_doc = _build_tip_anchor_doc(
            tip_seq=0,
            tip_entry_hash=GENESIS_HASH,
            row_count=0,
            tip_digest=init_digest,
            tip_mac=init_mac,
        )
        key_created = False
        tmp_anchor: Path | None = None
        conn = self._connect(allow_new=True)
        try:
            if str(conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]).lower() != "wal":
                raise RuntimeError(f"WAL unavailable on {self.path}")
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(_CREATE_RUNS_TABLE_SQL)
                conn.execute(_CREATE_RUNS_INDEX_SQL)
                conn.execute(_CREATE_CHAIN_TIP_TABLE_SQL)
                conn.execute(
                    "INSERT INTO w12_chain_tip("
                    "id,tip_seq,tip_entry_hash,row_count,tip_digest,tip_mac"
                    ") VALUES(1,0,?,0,?,?)",
                    (GENESIS_HASH, init_digest, init_mac),
                )
                _create_smoke_key_file_atomic(self.key_path, smoke_key)
                key_created = True
                tmp_anchor = _prepare_tip_anchor_tmp(self.anchor_path, anchor_doc)
                conn.execute("COMMIT")
                _commit_tip_anchor_tmp(tmp_anchor, self.anchor_path)
                tmp_anchor = None
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                if tmp_anchor is not None:
                    try:
                        tmp_anchor.unlink()
                    except OSError:
                        pass
                if key_created:
                    try:
                        self.key_path.unlink()
                    except OSError:
                        pass
                raise
            self._smoke_key = smoke_key
        finally:
            conn.close()

    def _connect(self, *, allow_new: bool = False) -> sqlite3.Connection:
        _reject_links(self.path)
        _reject_sidecar_links(self.path)
        _reject_links(self.key_path)
        _reject_links(self.anchor_path)
        if not allow_new:
            if not self.path.exists():
                raise TamperDetectedError("W12 smoke DB file missing")
            if self.path.stat().st_size == 0:
                raise TamperDetectedError("W12 smoke DB is zero-byte/truncated")
        conn = sqlite3.connect(
            str(self.path), timeout=self.busy_timeout_ms / 1000.0, isolation_level=None
        )
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
        conn.execute("PRAGMA synchronous=FULL")
        return conn

    def _write(self, fn: Callable[[sqlite3.Connection], Any]) -> Any:
        conn = self._connect(allow_new=False)
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                out = fn(conn)
                conn.execute("COMMIT")
                return out
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

    def _read_chain_snapshot(self) -> tuple[list[dict[str, Any]], int, str, list[str]]:
        conn = self._connect(allow_new=False)
        try:
            conn.execute("BEGIN DEFERRED")
            try:
                return _inspect_chain(
                    conn,
                    key_path=self.key_path,
                    anchor_path=self.anchor_path,
                    expected_key=self._smoke_key,
                )
            finally:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
        finally:
            conn.close()

    @staticmethod
    def _validate_target_list(targets: list[str] | None) -> list[str]:
        if targets is None:
            return list(ALL_TARGET_IDS)
        if isinstance(targets, (str, bytes)) or not isinstance(targets, (list, tuple)):
            raise ValueError("targets must be a list of valid capability/system_area IDs or None")
        if not targets:
            raise ValueError("targets must not be empty")
        validated: list[str] = []
        seen: set[str] = set()
        for tid in targets:
            if not isinstance(tid, str) or tid not in TARGET_NAMES:
                raise ValueError(f"unknown or invalid W12 target id: {tid!r}")
            if tid not in seen:
                validated.append(tid)
                seen.add(tid)
        return validated

    @staticmethod
    def _validate_as_of(as_of: str | None) -> str:
        today_utc = _dt.datetime.now(_dt.timezone.utc).date()
        if as_of is None:
            return today_utc.isoformat()
        if not isinstance(as_of, str) or not _DATE_RE.match(as_of):
            raise ValueError(f"as_of must be YYYY-MM-DD, got {as_of!r}")
        try:
            parsed = _dt.date.fromisoformat(as_of)
        except ValueError as exc:
            raise ValueError(f"as_of is not a valid calendar date: {as_of!r}") from exc
        max_allowed = today_utc + _dt.timedelta(days=MAX_FUTURE_AS_OF_DAYS)
        if parsed > max_allowed:
            raise ValueError(
                f"as_of cannot be more than {MAX_FUTURE_AS_OF_DAYS} day ahead of UTC date "
                f"(got {as_of!r}, max {max_allowed.isoformat()!r})"
            )
        return as_of

    def run_smoke(
        self,
        targets: list[str] | None = None,
        *,
        as_of: str | None = None,
    ) -> dict[str, Any]:
        """Run deterministic zero-model smoke panels for all or selected C01..C26 / SYS01..SYS11 targets."""
        target_ids = self._validate_target_list(targets)
        as_of_str = self._validate_as_of(as_of)

        prepared_runs: list[dict[str, Any]] = []
        for tid in target_ids:
            runner = self._runners[tid]
            runner_fault = False
            cases: list[dict[str, Any]] = []
            try:
                raw_cases = runner()
                if not isinstance(raw_cases, list):
                    runner_fault = True
                else:
                    cases = raw_cases
            except Exception:
                runner_fault = True
                cases = []

            model_calls = 0
            readiness = evaluate_w12_panel_readiness(
                cases, model_calls=model_calls, runner_fault=runner_fault
            )
            tested = len(cases)
            passed = sum(1 for c in cases if isinstance(c, dict) and c.get("passed") is True)
            failed = tested - passed
            created_utc = time.time()
            short_id = tid.split(":")[-1].lower()
            run_id = f"w12-{short_id}-{uuid.uuid4().hex[:12]}"
            tkind = target_kind(tid)
            scope = TARGET_SCOPES[tid]
            requires_live = REQUIRES_LIVE_HARDWARE_OR_WEIGHTS[tid]
            cases_json = _canonical_json(cases)
            prepared_runs.append({
                "id": tid,
                "target_id": tid,
                "target_kind": tkind,
                "name": TARGET_NAMES[tid],
                "run_id": run_id,
                "readiness": readiness,
                "scope": scope,
                "requires_live_hardware_or_weights": requires_live,
                "delegated_from": "w09c" if tid in W09C_DELEGATED_CAPABILITY_IDS else None,
                "tested": tested,
                "passed": passed,
                "failed": failed,
                "model_calls": model_calls,
                "cases": cases,
                "cases_json": cases_json,
                "as_of": as_of_str,
                "created_utc": created_utc,
            })

        tmp_anchor_holder: list[Path | None] = [None]

        def _insert_tx(conn: sqlite3.Connection) -> None:
            _, existing_count, prev_hash, errors = _inspect_chain(
                conn,
                key_path=self.key_path,
                anchor_path=self.anchor_path,
                expected_key=self._smoke_key,
            )
            if errors:
                raise TamperDetectedError("; ".join(errors))
            smoke_key = _read_smoke_key_file(self.key_path)
            cur_seq = existing_count
            for r in prepared_runs:
                cur_seq += 1
                receipt_sha256 = _compute_run_receipt(
                    seq=cur_seq,
                    run_id=r["run_id"],
                    target_id=r["target_id"],
                    target_kind_val=r["target_kind"],
                    readiness=r["readiness"],
                    scope=r["scope"],
                    requires_live=r["requires_live_hardware_or_weights"],
                    tested=r["tested"],
                    passed=r["passed"],
                    failed=r["failed"],
                    model_calls=r["model_calls"],
                    cases_json=r["cases_json"],
                    as_of=r["as_of"],
                    created_utc=r["created_utc"],
                )
                entry_hash = _compute_entry_hash(
                    seq=cur_seq,
                    prev_entry_hash=prev_hash,
                    target_id=r["target_id"],
                    target_kind_val=r["target_kind"],
                    readiness=r["readiness"],
                    as_of=r["as_of"],
                    created_utc=r["created_utc"],
                    receipt_sha256=receipt_sha256,
                )
                entry_mac = _compute_entry_mac(
                    smoke_key,
                    seq=cur_seq,
                    run_id=r["run_id"],
                    target_id=r["target_id"],
                    target_kind_val=r["target_kind"],
                    readiness=r["readiness"],
                    scope=r["scope"],
                    requires_live=r["requires_live_hardware_or_weights"],
                    tested=r["tested"],
                    passed=r["passed"],
                    failed=r["failed"],
                    model_calls=r["model_calls"],
                    cases_json=r["cases_json"],
                    as_of=r["as_of"],
                    created_utc=r["created_utc"],
                    prev_entry_hash=prev_hash,
                    receipt_sha256=receipt_sha256,
                    entry_hash=entry_hash,
                )
                conn.execute(
                    "INSERT INTO w12_smoke_runs("
                    "seq,run_id,target_id,target_kind,readiness,scope,requires_live_hardware_or_weights,"
                    "tested,passed,failed,model_calls,cases_json,receipt_sha256,as_of,created_utc,"
                    "prev_entry_hash,entry_hash,entry_mac"
                    ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        cur_seq,
                        r["run_id"],
                        r["target_id"],
                        r["target_kind"],
                        r["readiness"],
                        r["scope"],
                        1 if r["requires_live_hardware_or_weights"] else 0,
                        r["tested"],
                        r["passed"],
                        r["failed"],
                        r["model_calls"],
                        r["cases_json"],
                        receipt_sha256,
                        r["as_of"],
                        r["created_utc"],
                        prev_hash,
                        entry_hash,
                        entry_mac,
                    ),
                )
                r["seq"] = cur_seq
                r["receipt_sha256"] = receipt_sha256
                r["prev_entry_hash"] = prev_hash
                r["entry_hash"] = entry_hash
                r["entry_mac"] = entry_mac
                prev_hash = entry_hash

            tip_digest = _compute_tip_digest(
                tip_seq=cur_seq, tip_entry_hash=prev_hash, row_count=cur_seq
            )
            tip_mac = _compute_tip_mac(
                smoke_key,
                tip_seq=cur_seq,
                tip_entry_hash=prev_hash,
                row_count=cur_seq,
                tip_digest=tip_digest,
            )
            conn.execute(
                "UPDATE w12_chain_tip SET tip_seq=?, tip_entry_hash=?, row_count=?, tip_digest=?, tip_mac=? WHERE id=1",
                (cur_seq, prev_hash, cur_seq, tip_digest, tip_mac),
            )
            anchor_doc = _build_tip_anchor_doc(
                tip_seq=cur_seq,
                tip_entry_hash=prev_hash,
                row_count=cur_seq,
                tip_digest=tip_digest,
                tip_mac=tip_mac,
            )
            tmp_anchor_holder[0] = _prepare_tip_anchor_tmp(self.anchor_path, anchor_doc)

        try:
            self._write(_insert_tx)
        except BaseException:
            if tmp_anchor_holder[0] is not None:
                try:
                    tmp_anchor_holder[0].unlink()
                except OSError:
                    pass
            raise
        if tmp_anchor_holder[0] is not None:
            _commit_tip_anchor_tmp(tmp_anchor_holder[0], self.anchor_path)
        public_runs = [{k: v for k, v in r.items() if k != "cases_json"} for r in prepared_runs]
        total_model_calls = sum(r["model_calls"] for r in public_runs)
        return {
            "ok": True,
            "as_of": as_of_str,
            "runs": public_runs,
            "summary": {
                "requested": len(public_runs),
                "smoke_passed": sum(1 for r in public_runs if r["readiness"] == "SMOKE_PASSED"),
                "inconclusive": sum(1 for r in public_runs if r["readiness"] == "INCONCLUSIVE"),
                "blocked": sum(1 for r in public_runs if r["readiness"] == "BLOCKED"),
                "total_cases_run": sum(r["tested"] for r in public_runs),
                "model_calls": total_model_calls,
            },
            "model_calls": total_model_calls,
        }

    def _latest_rows_by_target(self) -> dict[str, dict[str, Any]]:
        verified_rows, _, _, errors = self._read_chain_snapshot()
        if errors:
            raise TamperDetectedError("; ".join(errors))
        latest: dict[str, dict[str, Any]] = {}
        for verified in verified_rows:
            latest[verified["target_id"]] = verified
        return latest

    def latest_status(self) -> dict[str, Any]:
        """Return unified honest status across all 26 capabilities and 11 system areas."""
        latest = self._latest_rows_by_target()
        capabilities = [latest[cid] if cid in latest else _unrun_row(cid) for cid in ALL_CAPABILITY_IDS]
        system_areas = [latest[sid] if sid in latest else _unrun_row(sid) for sid in ALL_SYSTEM_AREA_IDS]
        all_rows = capabilities + system_areas

        cap_passed = sum(1 for r in capabilities if r["readiness"] == "SMOKE_PASSED")
        sys_passed = sum(1 for r in system_areas if r["readiness"] == "SMOKE_PASSED")
        total_cases_run = sum(int(r["tested"]) for r in all_rows)
        total_model_calls = sum(int(r["model_calls"]) for r in all_rows)
        return {
            "ok": True,
            "capabilities": capabilities,
            "system_areas": system_areas,
            "summary": {
                "total_capabilities": len(ALL_CAPABILITY_IDS),
                "capabilities_smoke_passed": cap_passed,
                "capabilities_unknown": sum(1 for r in capabilities if r["readiness"] == "UNKNOWN"),
                "capabilities_inconclusive": sum(1 for r in capabilities if r["readiness"] == "INCONCLUSIVE"),
                "capabilities_blocked": sum(1 for r in capabilities if r["readiness"] == "BLOCKED"),
                "total_system_areas": len(ALL_SYSTEM_AREA_IDS),
                "system_areas_smoke_passed": sys_passed,
                "system_areas_unknown": sum(1 for r in system_areas if r["readiness"] == "UNKNOWN"),
                "system_areas_inconclusive": sum(1 for r in system_areas if r["readiness"] == "INCONCLUSIVE"),
                "system_areas_blocked": sum(1 for r in system_areas if r["readiness"] == "BLOCKED"),
                "total_targets": len(ALL_TARGET_IDS),
                "total_smoke_passed": cap_passed + sys_passed,
                "total_cases_run": total_cases_run,
                "model_calls": total_model_calls,
            },
            "model_calls": total_model_calls,
        }

    @staticmethod
    def _build_publication_manifest(latest: dict[str, dict[str, Any]]) -> dict[str, Any]:
        cap_entries: list[dict[str, Any]] = []
        sys_entries: list[dict[str, Any]] = []
        for tid in ALL_TARGET_IDS:
            item = latest.get(tid)
            if item is None:
                continue
            entry = {
                "target_id": tid,
                "readiness": item["readiness"],
                "scope": item["scope"],
                "requires_live_hardware_or_weights": item["requires_live_hardware_or_weights"],
                "verifier": SMOKE_VERIFIER,
                "tested": item["tested"],
                "passed": item["passed"],
                "failed": item["failed"],
                "held_out": 0,
                "model_calls": item["model_calls"],
                "as_of": item["as_of"],
                "receipt_sha256": item["receipt_sha256"],
            }
            if item["target_kind"] == "capability":
                cap_entries.append(entry)
            else:
                sys_entries.append(entry)

        doc = {
            "schema": PUBLICATION_SCHEMA,
            "manifest": SMOKE_MANIFEST,
            "verifier": SMOKE_VERIFIER,
            "handsfree_level": HANDSFREE_LEVEL,
            "data_class_max": DATA_CLASS_MAX,
            "model_calls": sum(e["model_calls"] for e in cap_entries + sys_entries),
            "capabilities": cap_entries,
            "system_areas": sys_entries,
        }
        pub_sha256 = _sha256_text(_canonical_json(doc))
        return {"manifest": SMOKE_MANIFEST, "sha256": pub_sha256, "document": doc}

    def publication_manifest(self) -> dict[str, Any]:
        """Build sanitized W12 publication manifest (zero private paths or pack strings)."""
        return self._build_publication_manifest(self._latest_rows_by_target())

    def evidence_index(self) -> dict[str, str]:
        """Return resolving evidence_index for pantheon_projection.build_current_projection()."""
        pub = self.publication_manifest()
        if not pub["document"]["capabilities"] and not pub["document"]["system_areas"]:
            return {}
        return {SMOKE_MANIFEST: pub["sha256"]}

    def to_projection_overrides(self) -> dict[str, dict[str, dict[str, Any]]]:
        """Return grouped {'capabilities': {...}, 'system_areas': {...}} overrides for projection."""
        latest = self._latest_rows_by_target()
        if not latest:
            return {"capabilities": {}, "system_areas": {}}
        pub = self._build_publication_manifest(latest)
        pub_sha256 = pub["sha256"]
        cap_overrides: dict[str, dict[str, Any]] = {}
        sys_overrides: dict[str, dict[str, Any]] = {}
        for tid in ALL_TARGET_IDS:
            item = latest.get(tid)
            if item is None or item["readiness"] == "UNKNOWN":
                continue
            short_id = tid.split(":")[-1]
            override = {
                "readiness": item["readiness"],
                "scope": item["scope"],
                "as_of": item["as_of"],
                "verifier": SMOKE_VERIFIER,
                "tested": item["tested"],
                "held_out": 0,
                "evidence": [
                    {
                        "note_id": f"W12-{short_id}",
                        "manifest": SMOKE_MANIFEST,
                        "sha256": pub_sha256,
                    }
                ],
            }
            if item["target_kind"] == "capability":
                cap_overrides[tid] = override
            else:
                sys_overrides[tid] = override
        return {"capabilities": cap_overrides, "system_areas": sys_overrides}

    def to_flat_projection_overrides(self) -> dict[str, dict[str, Any]]:
        """Merge capability and system-area overrides into the flat map expected by build_current_projection."""
        grouped = self.to_projection_overrides()
        return {**grouped["capabilities"], **grouped["system_areas"]}

    def build_projection(
        self,
        *,
        as_of: str | None = None,
        source_head: str | None = None,
        slots_path: str | Path | None = None,
    ) -> dict[str, Any]:
        """Build a validated pantheon_projection CURRENT_PROJECTION document from this store."""
        from . import pantheon_projection as pp

        return pp.build_current_projection(
            as_of=as_of,
            source_head=source_head,
            status_overrides=self.to_flat_projection_overrides(),
            evidence_index=self.evidence_index(),
            slots_path=slots_path,
        )

    def verify_integrity(self) -> dict[str, Any]:
        """Verify receipt_sha256, readiness honesty, case counts, hash chain, and chain tip."""
        _, rows_checked, _, errors = self._read_chain_snapshot()
        return {"ok": not errors, "rows_checked": rows_checked, "errors": errors}


__all__ = [
    "HANDSFREE_LEVEL",
    "DATA_CLASS_MAX",
    "ALL_CAPABILITY_IDS",
    "W09C_DELEGATED_CAPABILITY_IDS",
    "W12_NEW_CAPABILITY_IDS",
    "ALL_SYSTEM_AREA_IDS",
    "ALL_TARGET_IDS",
    "CAPABILITY_NAMES",
    "SYSTEM_AREA_NAMES",
    "TARGET_NAMES",
    "REQUIRES_LIVE_HARDWARE_OR_WEIGHTS",
    "TARGET_SCOPES",
    "SMOKE_SCOPE_W09C",
    "SMOKE_SCOPE_CONTRACT",
    "SMOKE_SCOPE_DETERMINISTIC",
    "SMOKE_VERIFIER",
    "SMOKE_MANIFEST",
    "PUBLICATION_SCHEMA",
    "REQUIRED_CASE_KINDS",
    "MIN_CASES_PER_PANEL",
    "ALLOWED_SMOKE_READINESS",
    "GENESIS_HASH",
    "MAX_FUTURE_AS_OF_DAYS",
    "DOMAIN_W12_SMOKE_ENTRY",
    "DOMAIN_W12_SMOKE_TIP",
    "TIP_ANCHOR_SCHEMA",
    "DEFAULT_PANEL_RUNNERS",
    "TamperDetectedError",
    "W12CoverageSmokeStore",
    "target_kind",
    "target_scope",
    "evaluate_w12_panel_readiness",
    "validate_generation_contract",
    "route_prompt_deterministic",
    "classify_deterministic",
    "normalize_embedding",
    "cosine_similarity",
    "extractive_summary_contract",
    "validate_translation_contract",
    "validate_and_nms_detections",
    "validate_image_classification",
    "validate_segmentation_mask",
    "validate_depth_map",
    "validate_facial_landmarks",
    "classify_gesture_sequence",
    "validate_body_skeleton",
    "validate_video_timeline",
    "detect_voice_activity_pcm",
    "evaluate_wakeword_contract",
    "evaluate_asr_contract",
    "validate_tts_contract",
    "analyze_acoustic_frame",
    "suppress_noise_gate",
    "validate_decomposition_plan",
    "validate_tool_invocation",
    "synthesize_evidence_claims",
    "evaluate_retention_policy",
    "verify_acquisition_manifest",
    "validate_specialist_adapter",
    "schedule_continuity_window",
    "fuse_multimodal_events",
    "evaluate_permission_and_privacy",
    "validate_portable_profile_bundle",
    "evaluate_evolution_candidate",
    "run_c01_panel",
    "run_c04_panel",
    "run_c05_panel",
    "run_c06_panel",
    "run_c10_panel",
    "run_c11_panel",
    "run_c12_panel",
    "run_c13_panel",
    "run_c14_panel",
    "run_c15_panel",
    "run_c16_panel",
    "run_c17_panel",
    "run_c18_panel",
    "run_c19_panel",
    "run_c21_panel",
    "run_c22_panel",
    "run_c23_panel",
    "run_c24_panel",
    "run_c25_panel",
    "run_c26_panel",
    "run_sys01_panel",
    "run_sys02_panel",
    "run_sys03_panel",
    "run_sys04_panel",
    "run_sys05_panel",
    "run_sys06_panel",
    "run_sys07_panel",
    "run_sys08_panel",
    "run_sys09_panel",
    "run_sys10_panel",
    "run_sys11_panel",
]
