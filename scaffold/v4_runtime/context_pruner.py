"""Deterministic, privacy-safe context excerpt pruning under the 2,048-token local cap (HIVE-676).

Charter §12 invariants:
- HANDSFREE_LEVEL = "H3", DATA_CLASS_MAX = "P0".
- Pure stdlib, zero network, zero model calls, zero persistence of prompt/excerpt text.
- Packs the highest-relevance candidate excerpts alongside the user prompt so the combined input
  strictly fits inside `max_total_tokens` (capped at MAX_LOCAL_INPUT_TOKENS = 2048) and respects
  an optional `max_excerpt_tokens` budget (e.g. tuned by SelfTuner).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Callable, Sequence

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"

DEFAULT_MAX_TOTAL_TOKENS = 2048
DEFAULT_MAX_EXCERPT_TOKENS = 1024
MIN_EXCERPT_TOKENS = 128

_WORD_RE = re.compile(r"[a-z0-9_]{2,}", re.I)
_TOKEN_RE = re.compile(r"\w+|[^\w\s]")
_STOPWORDS = frozenset({
    "the", "and", "for", "that", "with", "this", "from", "have", "are", "was", "were", "will",
    "would", "could", "should", "into", "about", "what", "when", "where", "which", "your", "our",
    "not", "but", "can", "all", "any", "its", "use", "using", "used", "then", "than", "also",
})


def estimate_tokens(text: str, token_counter: Callable[[str], int] | None = None) -> int:
    """Matches DirectRouter._count_input_tokens so packed prompts never trip _InputLimitExceeded."""
    if callable(token_counter):
        return int(token_counter(text))
    if not text:
        return 0
    return max(len(text.encode("utf-8")) // 3 + 1, len(_TOKEN_RE.findall(text)))


def _terms(text: str) -> list[str]:
    return [w.lower() for w in _WORD_RE.findall(text) if w.lower() not in _STOPWORDS]


@dataclass(frozen=True)
class PruneResult:
    prompt: str
    selected_indices: tuple[int, ...]
    selected_count: int
    dropped_count: int
    tokens_before: int
    tokens_after: int
    tokens_saved: int
    excerpt_budget: int
    total_budget: int
    budget_exceeded: bool = False

    def telemetry(self) -> dict[str, int | bool]:
        """Metadata-only numbers/flags safe for flight_recorder / why_log (never contains text)."""
        return {
            "selected_count": self.selected_count,
            "dropped_count": self.dropped_count,
            "tokens_before": self.tokens_before,
            "tokens_after": self.tokens_after,
            "tokens_saved": self.tokens_saved,
            "excerpt_budget": self.excerpt_budget,
            "total_budget": self.total_budget,
            "budget_exceeded": self.budget_exceeded,
        }


def select_excerpts(
    query: str,
    excerpts: Sequence[str],
    *,
    max_excerpt_tokens: int = DEFAULT_MAX_EXCERPT_TOKENS,
    max_total_tokens: int = DEFAULT_MAX_TOTAL_TOKENS,
    token_counter: Callable[[str], int] | None = None,
) -> PruneResult:
    """Select the highest-relevance excerpts that fit cleanly within the local token budget.

    Preserves the original relative order of selected excerpts in the assembled prompt.
    If an individual excerpt is too large for the remaining budget but is the top match,
    it is cleanly truncated on a word boundary to fit rather than dropping all context.
    """
    if not isinstance(query, str):
        raise TypeError("query must be a string")
    if isinstance(excerpts, (str, bytes)):
        raise TypeError("excerpts must be a sequence of strings, not a bare string or bytes")
    total_cap = max(1, min(int(max_total_tokens), DEFAULT_MAX_TOTAL_TOKENS))
    excerpt_cap = max(0, min(int(max_excerpt_tokens), total_cap))
    # Preserve original indices across blank/non-string entries.
    indexed_excerpts: list[tuple[int, str]] = [
        (orig_idx, x.strip())
        for orig_idx, x in enumerate(excerpts)
        if isinstance(x, str) and x.strip()
    ]
    clean_excerpts = [text for _, text in indexed_excerpts]

    query_tokens = estimate_tokens(query, token_counter)
    full_joined = _assemble(query, clean_excerpts) if clean_excerpts else query
    tokens_before = estimate_tokens(full_joined, token_counter)

    if not indexed_excerpts or excerpt_cap == 0:
        return PruneResult(
            prompt=query,
            selected_indices=(),
            selected_count=0,
            dropped_count=len(indexed_excerpts),
            tokens_before=tokens_before,
            tokens_after=query_tokens,
            tokens_saved=max(0, tokens_before - query_tokens),
            excerpt_budget=excerpt_cap,
            total_budget=total_cap,
            budget_exceeded=query_tokens > total_cap,
        )

    header_overhead = estimate_tokens("Context excerpts:\n\n---\nRequest:\n", token_counter) + 12
    available_for_excerpts = min(excerpt_cap, max(0, total_cap - query_tokens - header_overhead))
    if available_for_excerpts <= 0:
        return PruneResult(
            prompt=query,
            selected_indices=(),
            selected_count=0,
            dropped_count=len(indexed_excerpts),
            tokens_before=tokens_before,
            tokens_after=query_tokens,
            tokens_saved=max(0, tokens_before - query_tokens),
            excerpt_budget=0,
            total_budget=total_cap,
            budget_exceeded=query_tokens > total_cap,
        )

    q_terms = set(_terms(query))
    doc_terms = [set(_terms(ex)) for _, ex in indexed_excerpts]
    n_docs = len(indexed_excerpts)
    df: dict[str, int] = {}
    for dt in doc_terms:
        for t in dt:
            df[t] = df.get(t, 0) + 1

    scored: list[tuple[float, int, str, int]] = []
    for (orig_idx, ex), dt in zip(indexed_excerpts, doc_terms):
        tok = estimate_tokens(ex, token_counter)
        if q_terms:
            overlap = q_terms & dt
            idf_sum = sum(math.log((n_docs + 1) / (df.get(t, 0) + 1)) + 1.0 for t in overlap)
            # Mild density normalization so concise, targeted excerpts beat verbose padding.
            score = idf_sum / math.sqrt(max(1, tok))
        else:
            score = 1.0 / (orig_idx + 1)
        scored.append((score, orig_idx, ex, tok))

    # Deterministic tie-break: higher score first, then earlier original index.
    scored.sort(key=lambda item: (-item[0], item[1]))

    chosen: list[tuple[int, str]] = []
    used = 0
    for _score, orig_idx, ex, tok in scored:
        if used + tok <= available_for_excerpts:
            chosen.append((orig_idx, ex))
            used += tok
        elif not chosen and available_for_excerpts >= 24:
            clipped = _clip_to_tokens(ex, available_for_excerpts, token_counter)
            if clipped:
                chosen.append((orig_idx, clipped))
                used += estimate_tokens(clipped, token_counter)
                break
            # Unclippable single-word oversized excerpt: continue so smaller fitting excerpts can still win.
            continue

    chosen.sort(key=lambda item: item[0])
    selected_texts = [text for _, text in chosen]
    assembled = _assemble(query, selected_texts) if selected_texts else query

    # Final hard guard: guarantee tokens_after <= total_cap even with custom token_counter.
    while selected_texts and estimate_tokens(assembled, token_counter) > total_cap:
        chosen.pop()
        selected_texts = [text for _, text in chosen]
        assembled = _assemble(query, selected_texts) if selected_texts else query

    tokens_after = estimate_tokens(assembled, token_counter)
    return PruneResult(
        prompt=assembled,
        selected_indices=tuple(idx for idx, _ in chosen),
        selected_count=len(chosen),
        dropped_count=len(clean_excerpts) - len(chosen),
        tokens_before=tokens_before,
        tokens_after=tokens_after,
        tokens_saved=max(0, tokens_before - tokens_after),
        excerpt_budget=available_for_excerpts,
        total_budget=total_cap,
        budget_exceeded=tokens_after > total_cap,
    )


def _assemble(query: str, excerpts: Sequence[str]) -> str:
    joined = "\n\n".join(f"[{i + 1}] {ex}" for i, ex in enumerate(excerpts))
    return f"Context excerpts:\n{joined}\n\n---\nRequest:\n{query}"


def _clip_to_tokens(text: str, budget: int, token_counter: Callable[[str], int] | None) -> str:
    words = text.split()
    lo, hi, best = 0, len(words), ""
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = " ".join(words[:mid])
        if candidate and estimate_tokens(candidate, token_counter) <= budget:
            best = candidate
            lo = mid + 1
        else:
            hi = mid - 1
    return best
