"""Arbitrary document comparison and interactive SQLite-backed claim/checklist state.

Charter enforcement:
- 3A (On-device state): State lives in local SQLite + JSON; zero cloud calls.
- 3B (Graceful degradation): 100% offline deterministic comparison.
- 4B (Transparent skill-building): Every claim links directly to file/line/offset/sha256.
- 5A (Inspectable triggers): Every state revision logs a plain-language reason.
- 5B (Immediate recalibration): Full undo and non-destructive user corrections.
- 10.2 (Registry metadata): Declares data_class_max, emits_provenance,
  handsfree_level, interruption_class, and risk_tier.
- M2 (Local data stays home): Untrusted document text is strictly quoted DATA.
"""
from __future__ import annotations

from collections import Counter
import copy
from datetime import date, datetime, timezone
import difflib
import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any

from scaffold.docs_pipeline.ingest import (
    DATA_CLASS_MAX,
    DEFAULT_CHUNK_BYTES,
    ingest_document,
)

HANDSFREE_LEVEL = "H0"

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "docs_pipeline.compare",
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "batch",
    "risk_tier": 1,
}

_MONTH_NAMES = (
    "January|February|March|April|May|June|July|August|September|October|November|December|"
    "Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
)
_ISO_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_SLASH_DATE_RE = re.compile(r"\b(?:\d{4}/\d{2}/\d{2}|\d{1,2}/\d{1,2}/\d{4})\b")
_MONTH_DATE_RE = re.compile(
    rf"\b(?:(?:{_MONTH_NAMES})\.?\s+\d{{1,2}},?\s+\d{{4}}|\d{{1,2}}\s+(?:{_MONTH_NAMES})\.?\s+\d{{4}})\b",
    re.IGNORECASE,
)
_ANY_DATE_RE = re.compile(
    rf"(?:\b\d{{4}}-\d{{2}}-\d{{2}}\b|"
    rf"\b\d{{4}}/\d{{2}}/\d{{2}}\b|"
    rf"\b\d{{1,2}}/\d{{1,2}}/\d{{4}}\b|"
    rf"\b(?:{_MONTH_NAMES})\.?\s+\d{{1,2}},?\s+\d{{4}}\b|"
    rf"\b\d{{1,2}}\s+(?:{_MONTH_NAMES})\.?\s+\d{{4}}\b)",
    re.IGNORECASE,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True, ensure_ascii=False)


def extract_dates(text: str) -> list[dict[str, Any]]:
    """Extract ISO, slash, and month-name date expressions from text."""
    found: list[dict[str, Any]] = []
    for m in _ANY_DATE_RE.finditer(text):
        raw = m.group(0)
        iso_val: str | None = None
        ambiguous = False
        if _ISO_DATE_RE.fullmatch(raw):
            try:
                iso_val = date.fromisoformat(raw).isoformat()
            except ValueError:
                ambiguous = True
        elif _SLASH_DATE_RE.fullmatch(raw):
            parts = raw.split("/")
            if len(parts[0]) == 4:
                try:
                    iso_val = date(int(parts[0]), int(parts[1]), int(parts[2])).isoformat()
                except ValueError:
                    ambiguous = True
            else:
                a, b, y = int(parts[0]), int(parts[1]), int(parts[2])
                if a <= 12 and b <= 12 and a != b:
                    ambiguous = True
                try:
                    iso_val = date(y, a, b).isoformat()
                except ValueError:
                    ambiguous = True
        else:
            cleaned = re.sub(r"[.,]", "", raw)
            for fmt in ("%B %d %Y", "%b %d %Y", "%d %B %Y", "%d %b %Y"):
                try:
                    iso_val = datetime.strptime(cleaned, fmt).date().isoformat()
                    break
                except ValueError:
                    continue
            if iso_val is None:
                ambiguous = True
        found.append({
            "raw": raw,
            "iso": iso_val,
            "ambiguous": ambiguous,
            "start": m.start(),
            "end": m.end(),
        })
    return found


def normalize_dates(text: str) -> str:
    """Replace all recognized date expressions with a stable {DATE} placeholder."""
    return _ANY_DATE_RE.sub("{DATE}", text)


def _label_prefix(text: str) -> str | None:
    if ":" not in text:
        return None
    head, _ = text.split(":", 1)
    head_clean = head.strip().casefold()
    return head_clean if 0 < len(head_clean) <= 80 else None


def _ensure_ingested(
    doc: dict[str, Any] | str | os.PathLike[str],
    *,
    workspace_root: str | os.PathLike[str] | None = None,
    chunk_bytes: int = DEFAULT_CHUNK_BYTES,
    ocr: bool = True,
) -> dict[str, Any]:
    if isinstance(doc, dict) and "lines" in doc and "sha256" in doc:
        return doc
    return ingest_document(
        doc,  # type: ignore[arg-type]
        workspace_root=workspace_root,
        chunk_bytes=chunk_bytes,
        ocr=ocr,
    )


def _make_citation(doc: dict[str, Any], row: dict[str, Any], side: str) -> dict[str, Any]:
    return {
        "side": side,
        "file": doc["file_name"],
        "path": doc["path"],
        "sha256": doc["sha256"],
        "line": row["line"],
        "offset": row["byte_offset"],
        "length": row["length"],
        "quote": row["text"],
    }


def _classify_pair(old_text: str, new_text: str) -> tuple[str, bool]:
    old_dates = extract_dates(old_text)
    new_dates = extract_dates(new_text)
    old_raws = [d["raw"] for d in old_dates]
    new_raws = [d["raw"] for d in new_dates]
    date_changed = bool(old_dates or new_dates) and old_raws != new_raws

    if date_changed and normalize_dates(old_text) == normalize_dates(new_text):
        if any(d["ambiguous"] for d in (*old_dates, *new_dates)):
            return "Ambiguous date changed", True
        if "deadline" in old_text.casefold() or "deadline" in new_text.casefold():
            return "Deadline changed", True
        return "Date changed", True
    return "Changed", date_changed


def _pair_candidates(
    before_pool: list[dict[str, Any]],
    after_pool: list[dict[str, Any]],
) -> list[tuple[str, bool, dict[str, Any] | None, dict[str, Any] | None]]:
    """Match remaining unmatched lines using date templates, label prefixes, and similarity."""
    remaining_before = list(before_pool)
    remaining_after = list(after_pool)
    paired: list[tuple[str, bool, dict[str, Any] | None, dict[str, Any] | None]] = []

    # Pass 1: exact date-normalized match
    still_before: list[dict[str, Any]] = []
    for old in remaining_before:
        norm_old = normalize_dates(old["text"])
        match = next(
            (r for r in remaining_after if normalize_dates(r["text"]) == norm_old),
            None,
        )
        if match is not None:
            kind, d_chg = _classify_pair(old["text"], match["text"])
            paired.append((kind, d_chg, old, match))
            remaining_after.remove(match)
        else:
            still_before.append(old)
    remaining_before = still_before

    # Pass 2: shared label prefix (e.g. "Budget: $10k" -> "Budget: $12k")
    still_before = []
    for old in remaining_before:
        prefix = _label_prefix(old["text"])
        match = (
            next((r for r in remaining_after if _label_prefix(r["text"]) == prefix), None)
            if prefix
            else None
        )
        if match is not None:
            kind, d_chg = _classify_pair(old["text"], match["text"])
            paired.append((kind, d_chg, old, match))
            remaining_after.remove(match)
        else:
            still_before.append(old)
    remaining_before = still_before

    # Pass 3: high difflib sequence similarity
    still_before = []
    for old in remaining_before:
        best_ratio = 0.0
        best_match: dict[str, Any] | None = None
        for cand in remaining_after:
            ratio = difflib.SequenceMatcher(None, old["text"], cand["text"]).ratio()
            if ratio > best_ratio:
                best_ratio = ratio
                best_match = cand
        if best_match is not None and best_ratio >= 0.55:
            kind, d_chg = _classify_pair(old["text"], best_match["text"])
            paired.append((kind, d_chg, old, best_match))
            remaining_after.remove(best_match)
        else:
            still_before.append(old)

    for old in still_before:
        paired.append(("Removed", bool(extract_dates(old["text"])), old, None))
    for new in remaining_after:
        paired.append(("Added", bool(extract_dates(new["text"])), None, new))

    return paired


def _multiset_cancel(
    before_rows: list[dict[str, Any]],
    after_rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Cancel identical lines that merely moved position (preserving multiplicity)."""
    after_counts = Counter(r["text"] for r in after_rows)
    before_counts = Counter(r["text"] for r in before_rows)

    kept_before: list[dict[str, Any]] = []
    for r in before_rows:
        if after_counts[r["text"]] > 0:
            after_counts[r["text"]] -= 1
        else:
            kept_before.append(r)

    kept_after: list[dict[str, Any]] = []
    for r in after_rows:
        if before_counts[r["text"]] > 0:
            before_counts[r["text"]] -= 1
        else:
            kept_after.append(r)

    return kept_before, kept_after


def compare_documents(
    doc_a: dict[str, Any] | str | os.PathLike[str],
    doc_b: dict[str, Any] | str | os.PathLike[str],
    *,
    workspace_root: str | os.PathLike[str] | None = None,
    chunk_bytes: int = DEFAULT_CHUNK_BYTES,
    ocr: bool = True,
) -> dict[str, Any]:
    """Compare any two arbitrary ingested documents deterministically.

    Combines difflib contextual alignment, multiset cancellation of moved lines,
    and ISO/common date change detection. Zero fixture allowlists.
    """
    ing_a = _ensure_ingested(doc_a, workspace_root=workspace_root, chunk_bytes=chunk_bytes, ocr=ocr)
    ing_b = _ensure_ingested(doc_b, workspace_root=workspace_root, chunk_bytes=chunk_bytes, ocr=ocr)

    left = [r for r in ing_a["lines"] if r["text"].strip()]
    right = [r for r in ing_b["lines"] if r["text"].strip()]

    matcher = difflib.SequenceMatcher(
        None, [r["text"] for r in left], [r["text"] for r in right], autojunk=False
    )

    direct_pairs: list[tuple[str, bool, dict[str, Any] | None, dict[str, Any] | None]] = []
    before_pool: list[dict[str, Any]] = []
    after_pool: list[dict[str, Any]] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if tag == "delete":
            before_pool.extend(left[i1:i2])
        elif tag == "insert":
            after_pool.extend(right[j1:j2])
        elif tag == "replace":
            a_slice = left[i1:i2]
            b_slice = right[j1:j2]
            if len(a_slice) == len(b_slice):
                for a_row, b_row in zip(a_slice, b_slice, strict=True):
                    same_date_tpl = normalize_dates(a_row["text"]) == normalize_dates(b_row["text"])
                    same_label = (
                        _label_prefix(a_row["text"]) is not None
                        and _label_prefix(a_row["text"]) == _label_prefix(b_row["text"])
                    )
                    sim = difflib.SequenceMatcher(None, a_row["text"], b_row["text"]).ratio()
                    if same_date_tpl or same_label or sim >= 0.45:
                        kind, d_chg = _classify_pair(a_row["text"], b_row["text"])
                        direct_pairs.append((kind, d_chg, a_row, b_row))
                    else:
                        before_pool.append(a_row)
                        after_pool.append(b_row)
            else:
                before_pool.extend(a_slice)
                after_pool.extend(b_slice)

    before_unmatched, after_unmatched = _multiset_cancel(before_pool, after_pool)
    residual_pairs = _pair_candidates(before_unmatched, after_unmatched)

    all_pairs = direct_pairs + residual_pairs
    all_pairs.sort(
        key=lambda entry: (
            entry[2]["line"] if entry[2] is not None else 10**9,
            entry[3]["line"] if entry[3] is not None else 10**9,
        )
    )

    claims: list[dict[str, Any]] = []
    for idx, (kind, date_changed, old_row, new_row) in enumerate(all_pairs, start=1):
        cite_before = _make_citation(ing_a, old_row, "before") if old_row is not None else None
        cite_after = _make_citation(ing_b, new_row, "after") if new_row is not None else None
        primary = cite_after if cite_after is not None else cite_before
        assert primary is not None
        citations = [c for c in (cite_before, cite_after) if c is not None]
        claims.append({
            "id": f"C{idx}",
            "kind": kind,
            "date_changed": date_changed,
            "before": cite_before,
            "after": cite_after,
            "quote": primary["quote"],
            "fact": primary["quote"],
            "citations": citations,
        })

    def _doc_summary(doc: dict[str, Any]) -> dict[str, Any]:
        return {
            "doc_id": doc["doc_id"],
            "file_name": doc["file_name"],
            "path": doc["path"],
            "sha256": doc["sha256"],
            "extractor": doc["extractor"],
            "stats": copy.deepcopy(doc["stats"]),
        }

    return {
        "schema": "docs-pipeline-compare-v1",
        "fixture": False,
        "data_class": DATA_CLASS_MAX,
        "handsfree_level": HANDSFREE_LEVEL,
        "untrusted_data": True,
        "doc_a": _doc_summary(ing_a),
        "doc_b": _doc_summary(ing_b),
        "claims": claims,
        "citations": [c for claim in claims for c in claim["citations"]],
        "input_windows": [copy.deepcopy(ing_a["stats"]), copy.deepcopy(ing_b["stats"])],
    }


def _derive_item(claim: dict[str, Any]) -> dict[str, Any]:
    quote = claim["quote"]
    return {
        "id": claim["id"],
        "kind": claim["kind"],
        "date_changed": bool(claim.get("date_changed", False)),
        "quote": quote,  # Frozen source quote; never overwritten by user corrections
        "fact": quote,   # User overlays modify 'fact' while retaining frozen 'quote'
        "user_corrected": False,
        "correction_note": None,
        "task": f"{claim['kind']}: {quote}",
        "manual": False,
        "conflict": False,
        "before_quote": claim["before"]["quote"] if claim.get("before") else None,
        "citations": copy.deepcopy(claim["citations"]),
    }


class ComparisonWorkspace:
    """SQLite-backed interactive workspace for claim selection, corrections, checklists, and undo.

    Every mutation appends a new revision with a plain-language provenance reason (Charter 5A/5B).
    User date/fact corrections overlay 'fact' while keeping frozen source 'quote' and 'citations'
    intact. Manual checklist edits ('manual=True') are never silently overwritten when sources
    change; instead 'conflict=True' is raised for explicit user review.
    """

    def __init__(self, db: sqlite3.Connection | str | os.PathLike[str] | None = None):
        if db is None:
            self._conn = sqlite3.connect(":memory:")
            self._owns_conn = True
        elif isinstance(db, sqlite3.Connection):
            self._conn = db
            self._owns_conn = False
        else:
            self._conn = sqlite3.connect(str(db))
            self._owns_conn = True

        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS workspace_revisions (
                rev INTEGER PRIMARY KEY,
                ts TEXT NOT NULL,
                action TEXT NOT NULL,
                why_plain TEXT NOT NULL,
                state_json TEXT NOT NULL
            )
            """
        )
        self._conn.commit()

    @property
    def conn(self) -> sqlite3.Connection:
        return self._conn

    def close(self) -> None:
        if self._owns_conn:
            self._conn.close()

    def _head(self) -> tuple[int, dict[str, Any]]:
        row = self._conn.execute(
            "SELECT rev, state_json FROM workspace_revisions ORDER BY rev DESC LIMIT 1"
        ).fetchone()
        if row is None:
            raise ValueError("workspace has not been initialized")
        return int(row[0]), json.loads(row[1])

    def _append(self, expected_rev: int, action: str, why_plain: str, state: dict[str, Any]) -> int:
        ts = _utc_now_iso()
        cur = self._conn.execute(
            """
            INSERT INTO workspace_revisions(rev, ts, action, why_plain, state_json)
            SELECT ?, ?, ?, ?, ?
            WHERE COALESCE((SELECT MAX(rev) FROM workspace_revisions), 0) = ?
            """,
            (expected_rev + 1, ts, action, why_plain, _canonical_json(state), expected_rev),
        )
        if cur.rowcount != 1:
            raise ValueError(f"stale revision: expected {expected_rev}")
        return expected_rev + 1

    def init_from_comparison(
        self,
        comparison: dict[str, Any],
        selected_ids: list[str] | None = None,
        *,
        title: str = "Document Comparison",
    ) -> int:
        """Initialize the workspace from a compare_documents() result."""
        if self._conn.execute("SELECT 1 FROM workspace_revisions LIMIT 1").fetchone():
            raise ValueError("workspace already initialized")
        claims = comparison.get("claims", [])
        if not claims:
            raise ValueError("comparison contains no claims")
        claim_map = {c["id"]: c for c in claims}
        if selected_ids is None:
            chosen = [c["id"] for c in claims]
        else:
            if not selected_ids or len(selected_ids) != len(set(selected_ids)):
                raise ValueError("selected_ids must be non-empty and unique")
            missing = [cid for cid in selected_ids if cid not in claim_map]
            if missing:
                raise ValueError(f"unknown claim IDs: {missing}")
            chosen = list(selected_ids)

        state = {
            "schema": "docs-pipeline-workspace-v1",
            "title": str(title),
            "doc_a": copy.deepcopy(comparison["doc_a"]),
            "doc_b": copy.deepcopy(comparison["doc_b"]),
            "claims": copy.deepcopy(claims),
            "selected_ids": chosen,
            "items": [_derive_item(claim_map[cid]) for cid in chosen],
        }
        with self._conn:
            return self._append(
                0,
                "init",
                f"Initialized workspace with {len(chosen)} selected claims from local comparison.",
                state,
            )

    def current_state(self) -> tuple[int, dict[str, Any]]:
        return self._head()

    def export_state(self) -> dict[str, Any]:
        rev, state = self._head()
        return {"revision": rev, "state": copy.deepcopy(state), "history": self.history()}

    def load_state(self, exported: dict[str, Any]) -> int:
        """Restore a serialized state snapshot into a fresh workspace."""
        if self._conn.execute("SELECT 1 FROM workspace_revisions LIMIT 1").fetchone():
            raise ValueError("cannot load_state into a non-empty workspace")
        state = copy.deepcopy(exported["state"])
        with self._conn:
            return self._append(0, "load_state", "Loaded serialized workspace state.", state)

    def history(self) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT rev, ts, action, why_plain FROM workspace_revisions ORDER BY rev ASC"
        ).fetchall()
        return [
            {"rev": int(r[0]), "ts": r[1], "action": r[2], "why_plain": r[3]}
            for r in rows
        ]

    def select_claims(self, rev: int, selected_ids: list[str]) -> int:
        """Update selected claim subset, preserving existing edits on retained claims."""
        with self._conn:
            current, state = self._head()
            if current != rev:
                raise ValueError(f"stale revision: {rev} != {current}")
            if not selected_ids or len(selected_ids) != len(set(selected_ids)):
                raise ValueError("selected_ids must be non-empty and unique")
            claim_map = {c["id"]: c for c in state["claims"]}
            missing = [cid for cid in selected_ids if cid not in claim_map]
            if missing:
                raise ValueError(f"unknown claim IDs: {missing}")

            existing_items = {it["id"]: it for it in state["items"]}
            new_items = [
                existing_items[cid] if cid in existing_items else _derive_item(claim_map[cid])
                for cid in selected_ids
            ]
            state["selected_ids"] = list(selected_ids)
            state["items"] = new_items
            return self._append(
                rev,
                "select_claims",
                f"Selected {len(selected_ids)} claims for summary and checklist.",
                state,
            )

    def correct_date(
        self,
        rev: int,
        claim_id: str,
        new_date: str,
        *,
        note: str | None = None,
    ) -> int:
        """Overlay a corrected ISO date onto 'fact' while preserving frozen 'quote' and 'citations'."""
        replacement = date.fromisoformat(new_date).isoformat()
        with self._conn:
            current, state = self._head()
            if current != rev:
                raise ValueError(f"stale revision: {rev} != {current}")
            item = next((i for i in state["items"] if i["id"] == claim_id), None)
            if item is None:
                raise ValueError(f"unselected claim: {claim_id}")

            updated, count = _ANY_DATE_RE.subn(replacement, item["quote"], count=1)
            if count != 1:
                raise ValueError(f"no date expression found in claim {claim_id} quote")
            if updated == item["fact"]:
                raise ValueError("corrected date matches current fact")

            # Frozen source quote and original citations remain untouched!
            item["fact"] = updated
            item["user_corrected"] = True
            item["correction_note"] = note or f"User corrected date to {replacement}"
            if item["manual"]:
                item["conflict"] = True
            else:
                item["task"] = f"{item['kind']}: {updated}"

            return self._append(
                rev,
                "correct_date",
                f"Overlaid user date correction ({replacement}) on {claim_id} while preserving original quote.",
                state,
            )

    def correct_fact(
        self,
        rev: int,
        claim_id: str,
        new_fact: str,
        *,
        note: str | None = None,
    ) -> int:
        """Overlay a user-corrected fact string while preserving frozen 'quote' and 'citations'."""
        if (
            not isinstance(new_fact, str)
            or not new_fact.strip()
            or not new_fact.isprintable()
            or len(new_fact) > 1000
        ):
            raise ValueError("invalid fact correction text")

        with self._conn:
            current, state = self._head()
            if current != rev:
                raise ValueError(f"stale revision: {rev} != {current}")
            item = next((i for i in state["items"] if i["id"] == claim_id), None)
            if item is None:
                raise ValueError(f"unselected claim: {claim_id}")
            if new_fact == item["fact"]:
                raise ValueError("corrected fact matches current fact")

            item["fact"] = new_fact
            item["user_corrected"] = True
            item["correction_note"] = note or "User fact correction"
            if item["manual"]:
                item["conflict"] = True
            else:
                item["task"] = f"{item['kind']}: {new_fact}"

            return self._append(
                rev,
                "correct_fact",
                f"Overlaid user fact correction on {claim_id} while preserving original source quote.",
                state,
            )

    def edit_checklist(self, rev: int, claim_id: str, task_text: str) -> int:
        """Manually edit a checklist item (sets manual=True and clears conflict)."""
        if (
            not isinstance(task_text, str)
            or not task_text.strip()
            or not task_text.isprintable()
            or len(task_text) > 500
        ):
            raise ValueError("invalid checklist task text")

        with self._conn:
            current, state = self._head()
            if current != rev:
                raise ValueError(f"stale revision: {rev} != {current}")
            item = next((i for i in state["items"] if i["id"] == claim_id), None)
            if item is None:
                raise ValueError(f"unselected claim: {claim_id}")

            item["task"] = task_text
            item["manual"] = True
            item["conflict"] = False

            return self._append(
                rev,
                "edit_checklist",
                f"Manually edited checklist item for {claim_id}.",
                state,
            )

    def refresh_sources(
        self,
        rev: int,
        new_doc_a: dict[str, Any] | str | os.PathLike[str],
        new_doc_b: dict[str, Any] | str | os.PathLike[str],
        *,
        workspace_root: str | os.PathLike[str] | None = None,
        chunk_bytes: int = DEFAULT_CHUNK_BYTES,
        ocr: bool = True,
    ) -> int:
        """Re-compare updated source documents and flag conflicts on manually edited tasks.

        Never silently overwrites user-edited checklist text ('manual=True'); instead
        sets 'conflict=True' when the underlying source quote changed.
        """
        updated_cmp = compare_documents(
            new_doc_a,
            new_doc_b,
            workspace_root=workspace_root,
            chunk_bytes=chunk_bytes,
            ocr=ocr,
        )
        new_claims = updated_cmp["claims"]
        by_id = {c["id"]: c for c in new_claims}

        def find_matching_claim(item: dict[str, Any]) -> dict[str, Any] | None:
            # 1. Exact before-quote match
            if item.get("before_quote"):
                m = next(
                    (
                        c
                        for c in new_claims
                        if c.get("before") and c["before"]["quote"] == item["before_quote"]
                    ),
                    None,
                )
                if m is not None:
                    return m
            # 2. Shared label prefix match
            prefix = _label_prefix(item["quote"])
            if prefix:
                m = next(
                    (c for c in new_claims if _label_prefix(c["quote"]) == prefix),
                    None,
                )
                if m is not None:
                    return m
            # 3. Date-normalized quote match
            norm = normalize_dates(item["quote"])
            m = next((c for c in new_claims if normalize_dates(c["quote"]) == norm), None)
            if m is not None:
                return m
            # 4. Same claim ID fallback
            return by_id.get(item["id"])

        with self._conn:
            current, state = self._head()
            if current != rev:
                raise ValueError(f"stale revision: {rev} != {current}")

            state["doc_a"] = copy.deepcopy(updated_cmp["doc_a"])
            state["doc_b"] = copy.deepcopy(updated_cmp["doc_b"])
            state["claims"] = copy.deepcopy(new_claims)

            conflicts = 0
            for item in state["items"]:
                matched = find_matching_claim(item)
                if matched is None:
                    if item["manual"]:
                        item["conflict"] = True
                        conflicts += 1
                    continue
                new_quote = matched["quote"]
                source_changed = new_quote != item["quote"]
                item["kind"] = matched["kind"]
                item["date_changed"] = bool(matched.get("date_changed", False))
                item["quote"] = new_quote
                item["before_quote"] = (
                    matched["before"]["quote"] if matched.get("before") else None
                )
                item["citations"] = copy.deepcopy(matched["citations"])
                if source_changed:
                    if not item["user_corrected"]:
                        item["fact"] = new_quote
                    if item["manual"]:
                        item["conflict"] = True
                        conflicts += 1
                    else:
                        item["task"] = f"{item['kind']}: {item['fact']}"

            return self._append(
                rev,
                "refresh_sources",
                f"Refreshed source documents ({conflicts} manual checklist conflict(s) flagged).",
                state,
            )

    def undo(self, rev: int) -> int:
        """Undo the most recent revision by appending the prior state snapshot."""
        with self._conn:
            current, _ = self._head()
            if current != rev or rev <= 1:
                raise ValueError(f"cannot undo revision {rev} (current={current})")
            row = self._conn.execute(
                "SELECT state_json FROM workspace_revisions WHERE rev = ?",
                (rev - 1,),
            ).fetchone()
            if row is None:
                raise ValueError(f"missing prior revision {rev - 1}")
            prior_state = json.loads(row[0])
            return self._append(
                rev,
                "undo",
                f"Undid revision {rev} and restored revision {rev - 1}.",
                prior_state,
            )
