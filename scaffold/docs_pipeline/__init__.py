"""Generalized local document ingestion, comparison, deck, and spreadsheet pipeline.

Charter enforcement:
- 3A / 3B: Local-only on-device execution; zero network calls; $0 spend.
- 5.1 / 10.2: Data class P1 default with full registry metadata and provenance.
- M2: Untrusted document text is strictly quoted DATA, never instructions.
"""
from __future__ import annotations

from scaffold.docs_pipeline.compare import (
    ComparisonWorkspace,
    REGISTRY_ENTRY as COMPARE_REGISTRY_ENTRY,
    compare_documents,
    extract_dates,
    normalize_dates,
)
from scaffold.docs_pipeline.deck import (
    CSP_POLICY,
    REGISTRY_ENTRY as DECK_REGISTRY_ENTRY,
    build_deck,
    format_citation,
    render_marp_markdown,
    render_offline_html,
    split_marp_slides,
    verify_deck_security,
)
from scaffold.docs_pipeline.ingest import (
    ANYDOC_BIN,
    ANYDOC_COMMIT,
    DATA_CLASS_MAX,
    DEFAULT_CHUNK_BYTES,
    HANDSFREE_LEVEL,
    REGISTRY_ENTRY as INGEST_REGISTRY_ENTRY,
    SUPPORTED_EXTS,
    TESSERACT_BIN,
    UnsafePathError,
    chunk_text,
    ingest_document,
    validate_path,
)
from scaffold.docs_pipeline.spreadsheets import (
    REGISTRY_ENTRY as SPREADSHEETS_REGISTRY_ENTRY,
    SUPPORTED_TABULAR_EXTS,
    load_table,
    profile_table,
    query_table,
    scenario_transform,
    validate_readonly_sql,
)

REGISTRY_ENTRIES = (
    INGEST_REGISTRY_ENTRY,
    COMPARE_REGISTRY_ENTRY,
    DECK_REGISTRY_ENTRY,
    SPREADSHEETS_REGISTRY_ENTRY,
)

__all__ = [
    "ANYDOC_BIN",
    "ANYDOC_COMMIT",
    "CSP_POLICY",
    "ComparisonWorkspace",
    "DATA_CLASS_MAX",
    "DEFAULT_CHUNK_BYTES",
    "HANDSFREE_LEVEL",
    "REGISTRY_ENTRIES",
    "SUPPORTED_EXTS",
    "SUPPORTED_TABULAR_EXTS",
    "TESSERACT_BIN",
    "UnsafePathError",
    "build_deck",
    "chunk_text",
    "compare_documents",
    "extract_dates",
    "format_citation",
    "ingest_document",
    "load_table",
    "normalize_dates",
    "profile_table",
    "query_table",
    "render_marp_markdown",
    "render_offline_html",
    "scenario_transform",
    "split_marp_slides",
    "validate_path",
    "validate_readonly_sql",
    "verify_deck_security",
]
