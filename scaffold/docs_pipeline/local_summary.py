"""Extractive sentence selection shared with the deterministic C10 checks.
Keep summary imports independent of optional ML, renderer and evaluation stacks.
"""
from __future__ import annotations

import re
from typing import Any

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_WORD_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset({
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "is", "are", "was",
    "were", "be", "by", "at", "it", "this", "that", "as", "from",
})


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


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
