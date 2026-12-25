"""BYOK cloud dry preview (COMP-12 / A1 / D16).

Strictly ZERO network imports, ZERO API key input/storage fields, ZERO send methods.
Never edits any file pinned by scaffold/workspace/provider_settings.py.
Shows the exact redacted payload, data scope, and cost estimate (or "unknown" when no verified
price source is supplied). P0 / speech / sensor-derived payloads can never become sendable.
"""
from __future__ import annotations

import math
import re
from typing import Any, Mapping

from scaffold.harmonia.egress import normalize_data_class
from scaffold.v4_runtime.router import NEVER_EGRESS_CLASSES

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P1"

_REDACTION_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    ("pem_private_key", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----", re.S), "[REDACTED:PRIVATE_KEY]"),
    ("bearer_token", re.compile(r"\bBearer\s+[A-Za-z0-9._\-+/=]{8,}\b", re.I), "Bearer [REDACTED:TOKEN]"),
    ("api_key", re.compile(r"\b(?:sk|pk|ghp|gho|xoxb|xoxp|AKIA|AIza|nvapi-|hf_|github_pat_|glpat-)[A-Za-z0-9_\-]{12,}\b"), "[REDACTED:API_KEY]"),
    ("email", re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"), "[REDACTED:EMAIL]"),
    ("ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED:SSN]"),
    ("card_number", re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b"), "[REDACTED:CARD]"),
)


def _estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, len(text.encode("utf-8")) // 3 + 1)


def redact_sensitive(text: str) -> tuple[str, list[dict[str, Any]]]:
    """Deterministically redact secrets and common PII tokens from text."""
    out = text
    hits: list[dict[str, Any]] = []
    for kind, pattern, replacement in _REDACTION_RULES:
        out, count = pattern.subn(replacement, out)
        if count:
            hits.append({"kind": kind, "count": count})
    return out, hits


def build_byok_preview(
    text: str,
    *,
    data_class: str | None = None,
    provider: str = "unconfigured",
    model: str = "unconfigured",
    price_table: Mapping[str, Mapping[str, Any]] | None = None,
    expected_output_tokens: int = 256,
) -> dict[str, Any]:
    """Build a read-only dry preview of what an opt-in BYOK call would send (never sends)."""
    if not isinstance(text, str):
        raise ValueError("text must be a string")
    raw_pc = data_class.strip().lower() if isinstance(data_class, str) else data_class
    pc = raw_pc if raw_pc in NEVER_EGRESS_CLASSES else normalize_data_class(data_class)

    base = {
        "d16_enforced": True,
        "live_send_enabled": False,
        "api_key_accepted": False,
        "provider": str(provider),
        "model": str(model),
        "data_class": pc,
        "data_scope": "local_only" if (pc == "P0" or pc in NEVER_EGRESS_CLASSES) else f"redacted_{pc}_preview",
    }

    if pc == "P0" or pc in NEVER_EGRESS_CLASSES:
        return {
            **base,
            "would_be_sendable": False,
            "blocked_reason": "P0 data never leaves the device" if pc == "P0" else f"{pc} data never leaves the device",
            "redacted_payload": None,
            "redactions": [],
            "estimated_input_tokens": 0,
            "estimated_output_tokens": 0,
            "estimated_cost_usd": "unknown",
            "price_source": "unknown",
        }

    redacted, hits = redact_sensitive(text)
    in_tok = _estimate_tokens(redacted)
    out_tok = max(0, int(expected_output_tokens))

    cost: float | str = "unknown"
    price_source = "unknown"
    if price_table and provider in price_table:
        row = price_table[provider]
        in_rate = row.get("input_usd_per_1m")
        out_rate = row.get("output_usd_per_1m")
        src = row.get("source")
        if (
            isinstance(in_rate, (int, float)) and not isinstance(in_rate, bool) and math.isfinite(in_rate) and in_rate >= 0
            and isinstance(out_rate, (int, float)) and not isinstance(out_rate, bool) and math.isfinite(out_rate) and out_rate >= 0
            and isinstance(src, str) and src.strip()
        ):
            cost = round((in_tok * in_rate + out_tok * out_rate) / 1_000_000.0, 6)
            price_source = src.strip()

    return {
        **base,
        "would_be_sendable": True,
        "blocked_reason": None,
        "redacted_payload": redacted,
        "redactions": hits,
        "estimated_input_tokens": in_tok,
        "estimated_output_tokens": out_tok,
        "estimated_cost_usd": cost,
        "price_source": price_source,
        "notice": "Dry preview only. D16 blocks live API keys and remote sends until the owner adds a key and spend cap.",
    }
