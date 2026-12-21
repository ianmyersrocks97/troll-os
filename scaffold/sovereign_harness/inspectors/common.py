"""Shared types and helpers for the safeguard inspectors."""
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Iterator, Mapping

# Finding categories --------------------------------------------------------
REFUSAL = "refusal"
STICKY_FALLBACK = "sticky_fallback"
STICKY_FALLBACK_SESSION = "sticky_fallback_session"
MODEL_MISMATCH = "model_mismatch"
FALLBACK_CREDIT_TOKEN = "fallback_credit_token"
FALLBACK_HAS_PREFILL_CLAIM = "fallback_has_prefill_claim"
BILLED_PRESTREAM_PREFIX = "billed_prestream_"
UNBILLED_PRESTREAM = "unbilled_prestream_refusal"
API_ERROR = "api_error"
UPSTREAM_ERROR = "upstream_error"  # emitted by the gateway (transport / 5xx / 429)

# Pre-output refusals in these categories are billed at normal token rates.
BILLED_PRESTREAM_CATEGORIES = frozenset({"bio", "frontier_llm", "reasoning_extraction"})

SEVERITIES = ("info", "warn", "critical")
_MODEL_RE = re.compile(r"^[A-Za-z0-9._:/@+-]{1,256}$")
_DATE_SUFFIX_RE = re.compile(r"^\d{4}-?\d{2}-?\d{2}$")


class AuditInputError(ValueError):
    """Raised when an inspector is handed malformed input."""


@dataclass(frozen=True)
class Finding:
    category: str
    severity: str
    detail: str
    evidence: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.severity not in SEVERITIES:
            raise ValueError(f"invalid severity {self.severity!r}")


@dataclass
class AuditReport:
    provider: str
    requested_model: str | None
    response_model: str | None
    stop_reason: str | None
    findings: list[Finding] = field(default_factory=list)

    def categories(self) -> set[str]:
        return {f.category for f in self.findings}

    def has(self, category: str) -> bool:
        return category in self.categories()

    @property
    def clean(self) -> bool:
        return not self.findings

    def to_dict(self) -> dict:
        return {
            "provider": self.provider,
            "gen_ai.request.model": self.requested_model,
            "gen_ai.response.model": self.response_model,
            "gen_ai.response.finish_reasons": [self.stop_reason] if self.stop_reason else [],
            "clean": self.clean,
            "categories": sorted(self.categories()),
            "findings": [asdict(f) for f in self.findings],
        }


def redact_token(value: Any) -> str:
    """Return a non-reversible fingerprint of a token; never log raw values."""
    text = str(value)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    return f"sha256:{digest} (len={len(text)})"


def validate_model_name(value: Any, label: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not _MODEL_RE.match(value):
        raise AuditInputError(f"{label} must be a model identifier string, got {value!r:.80}")
    return value


def models_match(requested: str | None, served: str | None,
                 aliases: Mapping[str, list[str]] | None = None) -> bool:
    """True when ``served`` is an acceptable answer for ``requested``.

    Accepts exact matches, dated snapshots of an alias (``foo`` -> ``foo-20260115``
    or ``foo-2024-08-06``), ``-latest`` aliases and explicit alias lists.
    """
    if not requested or not served:
        return True
    req, srv = requested.strip().lower(), served.strip().lower()
    if req == srv:
        return True
    base = req[: -len("-latest")] if req.endswith("-latest") else req
    if srv.startswith(base + "-") and _DATE_SUFFIX_RE.match(srv[len(base) + 1:]):
        return True
    allowed = (aliases or {}).get(requested) or (aliases or {}).get(req) or []
    return srv in {a.strip().lower() for a in allowed}


def iter_key(obj: Any, key: str, max_depth: int = 8, _depth: int = 0) -> Iterator[Any]:
    """Yield every value stored under ``key`` anywhere in a JSON-like tree."""
    if _depth > max_depth:
        return
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            if k == key:
                yield v
            if isinstance(v, (Mapping, list)):
                yield from iter_key(v, key, max_depth, _depth + 1)
    elif isinstance(obj, list):
        for item in obj:
            yield from iter_key(item, key, max_depth, _depth + 1)


def require_mapping(value: Any, label: str) -> Mapping:
    if not isinstance(value, Mapping):
        raise AuditInputError(f"{label} must be a JSON object, got {type(value).__name__}")
    return value


def optional_list(value: Any, label: str) -> list:
    if value is None:
        return []
    if not isinstance(value, list):
        raise AuditInputError(f"{label} must be a list, got {type(value).__name__}")
    return value
