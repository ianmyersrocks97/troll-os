"""Focus 13 Wave 1 — Lane 2: Office & PDF Studio (Permissive-License, Cross-OS Parity).

Charter enforcement (Charter §12 / Focus 13):
- §3A (On-device state): All DOCX, PDF, OCR sidecar, local Ed25519 signature,
  and offline translation checks execute 100% locally within confined workspace roots.
- §3B (Graceful degradation): Zero network calls; $0 spend; offline translation
  fails closed cleanly when host-only argostranslate is absent (never importing torch).
- §5.1 (Data classes): Personal work documents default to class P1 (DATA_CLASS_MAX="P1").
- §5A (Inspectable triggers): Every operation returns structured SHA-256 provenance
  and verifies source immutability on read/transform/sign operations.
- §10.2 / §12 (Registry metadata): Declares HANDSFREE_LEVEL="H1", DATA_CLASS_MAX="P1",
  emits_provenance=True, and risk_tier=1.
- D13 (Permissive Guest Policy): NEVER imports or invokes OCRmyPDF, Ghostscript (gs), or
  PyMuPDF (fitz / pymupdf). Uses 100% stdlib + pinned external binaries (qpdf,
  tesseract via subprocess shell=False) + Pillow + cryptography (Ed25519).
- M2 (Untrusted data): Extracted document/OCR text is always marked untrusted_data=True
  and mail-merge uses strict single-pass {{field}} substitution with zero eval/Jinja.
- Retention protection: Refuses protected owner assets on BOTH raw and resolved paths.
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any, Sequence
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape as _xml_escape
import zipfile
import zlib

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

from scaffold.adapters_factory.media_3d import (
    UnsafeMediaPathError,
    confine_path,
    sha256_file,
)
from scaffold.docs_pipeline.ingest import (
    TESSERACT_BIN,
    UnsafePathError,
    sha256_bytes,
    validate_path,
)
from scaffold.v4_governance.retention import is_protected

CHARTER_SECTION = "§12"
HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P1"

DEFAULT_SUBPROCESS_TIMEOUT = 60
MAX_DOCX_COMPRESSED_BYTES = 25 * 1024 * 1024
MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_XML_PART_BYTES = 16 * 1024 * 1024
MAX_ZIP_ENTRIES = 512
MAX_COMPRESSION_RATIO = 100.0
MAX_XML_DEPTH = 128

DOCX_EXTS = frozenset({".docx"})
PDF_EXTS = frozenset({".pdf"})
IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp", ".webp"})
TEXT_SIDECAR_EXTS = frozenset({".txt", ".md"})
JSON_EXTS = frozenset({".json"})

FORBIDDEN_AGPL_MODULES = frozenset({"fitz", "pymupdf", "ocrmypdf", "ghostscript"})
FORBIDDEN_KEY_TOKENS = ("release", "rauc", "dev.key")
DENIED_KEY_FINGERPRINTS: frozenset[str] = frozenset()
_DEFAULT_SYSTEM_RAUC_CERT_PATHS: tuple[Path, ...] = (
    Path("/etc/rauc/keyring.pem"),
    Path("/etc/rauc/cert.pem"),
    Path("/etc/hexgenie/release-keyring.pem"),
)
_PEM_BLOCK_RE = re.compile(
    rb"-----BEGIN ([A-Z0-9 ]+)-----[\s\S]*?-----END \1-----"
)

_PAGE_RANGE_RE = re.compile(r"^[1-9]\d*(?:-[1-9]\d*)?(?:,[1-9]\d*(?:-[1-9]\d*)?)*$")
_MERGE_FIELD_RE = re.compile(r"\{\{\s*([A-Za-z0-9_.-]+)\s*\}\}")
_LANG_RE = re.compile(r"^[A-Za-z0-9_+]{2,32}$")
_XML_CTRL_RE = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]")
_XML_FORBIDDEN_DECL_RE = re.compile(
    r"<!\s*(?:DOCTYPE|ENTITY|ELEMENT|ATTLIST)\b", re.IGNORECASE
)
_XML_ENTITY_REF_RE = re.compile(r"&([A-Za-z_][A-Za-z0-9._-]*);")
_PREDEFINED_XML_ENTITIES = frozenset({"amp", "lt", "gt", "quot", "apos"})
_PDF_VERSION_RE = re.compile(rb"%PDF-(\d+\.\d+)")
_PDF_PAGE_OBJ_RE = re.compile(rb"/Type\s*/Page(?![A-Za-z0-9_])")
_PDF_PAGES_COUNT_RE = re.compile(rb"/Type\s*/Pages\b[^>]*/Count\s+(\d+)")
_PDF_ENCRYPT_RE = re.compile(rb"/Encrypt\b")

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_DC_NS = "http://purl.org/dc/elements/1.1/"
_CP_NS = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
_DCTERMS_NS = "http://purl.org/dc/terms/"
_DETERMINISTIC_ZIP_DT = (2026, 1, 1, 0, 0, 0)

_COMMON_QPDF_PATHS: tuple[Path, ...] = (
    Path(r"C:\Program Files\qpdf\bin\qpdf.exe"),
    Path(r"C:\Program Files (x86)\qpdf\bin\qpdf.exe"),
    Path("/usr/bin/qpdf"),
    Path("/usr/local/bin/qpdf"),
)

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "docs_pipeline.office_studio",
    "role_id": "docs",
    "charter_section": CHARTER_SECTION,
    "charter_subsections": ["3A", "3B", "5.1", "5A", "10.2", "12", "D13", "M2", "M3"],
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "batch",
    "risk_tier": 1,
    "license_policy": "zero_agpl",
    "forbidden_agpl": sorted(FORBIDDEN_AGPL_MODULES),
    "tools": {
        "ooxml_pure_python": {
            "license": "PSF-2.0 (stdlib)",
            "mode": "in-process-stdlib",
            "cross_os": True,
        },
        "pdf_pure_python": {
            "license": "PSF-2.0 (stdlib)",
            "mode": "in-process-stdlib",
            "cross_os": True,
        },
        "qpdf": {
            "license": "Apache-2.0",
            "mode": "external-subprocess-shell-false",
        },
        "tesseract": {
            "path": str(TESSERACT_BIN),
            "license": "Apache-2.0",
            "mode": "external-subprocess-shell-false",
        },
        "ed25519_local_sign": {
            "license": "Apache-2.0/BSD-3-Clause",
            "mode": "in-process-user-key-only",
            "risk_tier": 2,
        },
        "argostranslate": {
            "license": "MIT",
            "mode": "host-only-optional-fail-closed",
        },
    },
}


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class OfficeStudioError(RuntimeError):
    """Base error for Office & PDF Studio operations."""


class ProtectedAssetError(PermissionError):
    """Raised when a raw or resolved path references a protected owner asset."""


class ReleaseKeyRefusedError(PermissionError):
    """Raised when a signing request references a release, RAUC, or dev.key key."""


class UnsafeArchiveError(ValueError):
    """Raised when a DOCX/ZIP archive fails Zip-Slip, size-cap, or XXE/XML-bomb checks."""


class BackendUnavailableError(OfficeStudioError):
    """Raised fail-closed when a required external binary backend is not installed."""

    def __init__(self, tool: str, reason: str) -> None:
        super().__init__(reason)
        self.tool = tool
        self.reason = reason

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": False,
            "error": "backend_unavailable",
            "available": False,
            "tool": self.tool,
            "reason": self.reason,
        }


# Backwards-compatible alias matching specification wording
BackendUnavailable = BackendUnavailableError


# ---------------------------------------------------------------------------
# Internal Helpers: Provenance, Confinement, Protected-Asset Defense
# ---------------------------------------------------------------------------

def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _same_path(a: Path, b: Path) -> bool:
    return os.path.normcase(str(a.resolve(strict=False))) == os.path.normcase(
        str(b.resolve(strict=False))
    )


def _assert_not_protected(*candidates: str | os.PathLike[str] | None) -> None:
    """Refuse protected owner assets on BOTH raw and resolved paths."""
    for item in candidates:
        if item is None:
            continue
        raw = os.fspath(item)
        if is_protected(raw):
            raise ProtectedAssetError(f"protected_asset_refused: {raw}")


def _confine_read(
    path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    allowed_exts: frozenset[str] | None = None,
    max_bytes: int = MAX_DOCX_UNCOMPRESSED_BYTES,
) -> Path:
    """Confine an existing readable file inside workspace_root and enforce retention protection."""
    _assert_not_protected(path)
    # Reuse both media_3d.confine_path (colon/ADS + symlink checks) and ingest.validate_path
    confined = confine_path(path, workspace_root, must_exist=True, allow_dir=False)
    validated = validate_path(confined, workspace_root=workspace_root, max_bytes=max_bytes)
    _assert_not_protected(confined, validated)
    if allowed_exts is not None and validated.suffix.lower() not in allowed_exts:
        raise UnsafePathError(
            f"unsupported file extension '{validated.suffix}' (allowed: {sorted(allowed_exts)})"
        )
    return validated


def _confine_write(
    path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    allowed_exts: frozenset[str] | None = None,
    allow_dir: bool = False,
) -> Path:
    """Confine a write target inside workspace_root and enforce retention protection."""
    _assert_not_protected(path)
    resolved = confine_path(path, workspace_root, must_exist=False, allow_dir=allow_dir)
    _assert_not_protected(resolved)
    if not allow_dir and allowed_exts is not None:
        if resolved.suffix.lower() not in allowed_exts:
            raise UnsafePathError(
                f"unsupported output extension '{resolved.suffix}' (allowed: {sorted(allowed_exts)})"
            )
    if allow_dir:
        resolved.mkdir(parents=True, exist_ok=True)
    else:
        resolved.parent.mkdir(parents=True, exist_ok=True)
    # Re-verify resolved path after mkdir in case of race/symlink
    real_parent = resolved.parent.resolve(strict=True)
    root = Path(os.fspath(workspace_root)).resolve(strict=True)
    if not real_parent.is_relative_to(root):
        raise UnsafeMediaPathError(f"output parent escapes workspace_root: {resolved}")
    _assert_not_protected(real_parent, resolved)
    return resolved


def _assert_source_unchanged(source: Path, before_sha: str, context: str) -> str:
    after_sha = sha256_file(source)
    if after_sha != before_sha:
        raise OfficeStudioError(
            f"source immutability violated during {context}: {before_sha} != {after_sha}"
        )
    return after_sha


def _clean_xml_text(text: str) -> str:
    cleaned = _XML_CTRL_RE.sub("", str(text))
    return _xml_escape(cleaned, {'"': "&quot;", "'": "&apos;"})


def _make_provenance(tool: str, why_plain: str, *, risk_tier: int = 1, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    prov: dict[str, Any] = {
        "ts": _utc_now_iso(),
        "module": "docs_pipeline.office_studio",
        "tool": tool,
        "charter_section": CHARTER_SECTION,
        "data_class": DATA_CLASS_MAX,
        "handsfree_level": HANDSFREE_LEVEL,
        "risk_tier": risk_tier,
        "zero_agpl": True,
        "offline_only": True,
        "why_plain": why_plain,
    }
    if extra:
        prov.update(extra)
    return prov


# ---------------------------------------------------------------------------
# 1. Pure-Python OOXML (.docx) Authoring, Safe Reading, Markdown & Mail-Merge
# ---------------------------------------------------------------------------

_CONTENT_TYPES_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    '<Override PartName="/word/styles.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
    '<Override PartName="/docProps/core.xml" '
    'ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
    "</Types>"
)

_ROOT_RELS_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
    'Target="word/document.xml"/>'
    '<Relationship Id="rId2" '
    'Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" '
    'Target="docProps/core.xml"/>'
    "</Relationships>"
)

_DOC_RELS_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
    'Target="styles.xml"/>'
    "</Relationships>"
)

_STYLES_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    f'<w:styles xmlns:w="{_W_NS}">'
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
    '<w:name w:val="Normal"/>'
    '<w:rPr><w:sz w:val="22"/><w:szCs w:val="22"/></w:rPr>'
    "</w:style>"
    '<w:style w:type="paragraph" w:styleId="Title">'
    '<w:name w:val="Title"/><w:basedOn w:val="Normal"/>'
    '<w:rPr><w:b/><w:sz w:val="36"/><w:szCs w:val="36"/></w:rPr>'
    "</w:style>"
    '<w:style w:type="paragraph" w:styleId="Heading1">'
    '<w:name w:val="heading 1"/><w:basedOn w:val="Normal"/>'
    '<w:rPr><w:b/><w:sz w:val="32"/><w:szCs w:val="32"/></w:rPr>'
    "</w:style>"
    '<w:style w:type="paragraph" w:styleId="Heading2">'
    '<w:name w:val="heading 2"/><w:basedOn w:val="Normal"/>'
    '<w:rPr><w:b/><w:sz w:val="28"/><w:szCs w:val="28"/></w:rPr>'
    "</w:style>"
    '<w:style w:type="paragraph" w:styleId="Heading3">'
    '<w:name w:val="heading 3"/><w:basedOn w:val="Normal"/>'
    '<w:rPr><w:b/><w:sz w:val="24"/><w:szCs w:val="24"/></w:rPr>'
    "</w:style>"
    '<w:style w:type="paragraph" w:styleId="ListBullet">'
    '<w:name w:val="List Bullet"/><w:basedOn w:val="Normal"/>'
    '<w:pPr><w:ind w:left="720" w:hanging="360"/></w:pPr>'
    "</w:style>"
    "</w:styles>"
)


def _render_docx_paragraph(text: str, style: str = "Normal") -> str:
    safe_style = style if style in {"Normal", "Title", "Heading1", "Heading2", "Heading3", "ListBullet"} else "Normal"
    lines = str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    runs: list[str] = []
    for idx, line in enumerate(lines):
        if idx > 0:
            runs.append("<w:br/>")
        escaped = _clean_xml_text(line)
        runs.append(f'<w:t xml:space="preserve">{escaped}</w:t>')
    ppr = f'<w:pPr><w:pStyle w:val="{safe_style}"/></w:pPr>' if safe_style != "Normal" else ""
    return f"<w:p>{ppr}<w:r>{''.join(runs)}</w:r></w:p>"


def _build_core_xml(title: str, metadata: dict[str, Any] | None) -> str:
    meta = dict(metadata or {})
    creator = _clean_xml_text(str(meta.get("author") or meta.get("creator") or "HexGenieOS"))
    subject = _clean_xml_text(str(meta.get("subject") or ""))
    description = _clean_xml_text(str(meta.get("description") or ""))
    created = _clean_xml_text(str(meta.get("created") or _utc_now_iso()))
    modified = _clean_xml_text(str(meta.get("modified") or created))
    safe_title = _clean_xml_text(title)
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<cp:coreProperties xmlns:cp="{_CP_NS}" xmlns:dc="{_DC_NS}" '
        f'xmlns:dcterms="{_DCTERMS_NS}" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        f"<dc:title>{safe_title}</dc:title>"
        f"<dc:creator>{creator}</dc:creator>"
        f"<dc:subject>{subject}</dc:subject>"
        f"<dc:description>{description}</dc:description>"
        f'<dcterms:created xsi:type="dcterms:W3CDTF">{created}</dcterms:created>'
        f'<dcterms:modified xsi:type="dcterms:W3CDTF">{modified}</dcterms:modified>'
        "</cp:coreProperties>"
    )


def _normalize_heading_spec(item: Any) -> tuple[int, str, int | None]:
    """Return (level, text, before_index)."""
    if isinstance(item, str):
        return (1, item, None)
    if isinstance(item, (tuple, list)) and len(item) >= 2:
        lvl = max(1, min(3, int(item[0])))
        return (lvl, str(item[1]), None)
    if isinstance(item, dict):
        lvl = max(1, min(3, int(item.get("level", 1))))
        txt = str(item.get("text", ""))
        b_idx = item.get("before_index")
        return (lvl, txt, int(b_idx) if b_idx is not None else None)
    raise ValueError(f"unsupported heading entry: {item!r}")


def create_docx(
    title: str,
    paragraphs: Sequence[str | dict[str, Any]],
    output_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    metadata: dict[str, Any] | None = None,
    headings: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Build a standards-compliant valid .docx ZIP using pure Python stdlib.

    Contains [Content_Types].xml, _rels/.rels, word/document.xml, word/styles.xml,
    word/_rels/document.xml.rels, and docProps/core.xml with full XML escaping
    and SHA-256 provenance.
    """
    dst = _confine_write(output_path, workspace_root, allowed_exts=DOCX_EXTS)
    if not isinstance(paragraphs, (list, tuple)):
        raise ValueError("paragraphs must be a list or tuple")

    title_str = str(title or "")
    body_xml_parts: list[str] = []
    heading_count = 0
    paragraph_count = 0

    if title_str.strip():
        body_xml_parts.append(_render_docx_paragraph(title_str, style="Title"))

    leading_headings: list[tuple[int, str]] = []
    indexed_headings: dict[int, list[tuple[int, str]]] = {}
    if headings:
        for h_item in headings:
            lvl, h_txt, b_idx = _normalize_heading_spec(h_item)
            if not h_txt:
                continue
            if b_idx is None:
                leading_headings.append((lvl, h_txt))
            else:
                indexed_headings.setdefault(b_idx, []).append((lvl, h_txt))

    for lvl, h_txt in leading_headings:
        body_xml_parts.append(_render_docx_paragraph(h_txt, style=f"Heading{lvl}"))
        heading_count += 1

    for idx, entry in enumerate(paragraphs):
        if idx in indexed_headings:
            for lvl, h_txt in indexed_headings[idx]:
                body_xml_parts.append(_render_docx_paragraph(h_txt, style=f"Heading{lvl}"))
                heading_count += 1
        if isinstance(entry, dict):
            p_text = str(entry.get("text", ""))
            p_style = str(entry.get("style", "Normal"))
            body_xml_parts.append(_render_docx_paragraph(p_text, style=p_style))
            if p_style.startswith("Heading"):
                heading_count += 1
            else:
                paragraph_count += 1
        else:
            body_xml_parts.append(_render_docx_paragraph(str(entry), style="Normal"))
            paragraph_count += 1

    # Trailing headings targeting index >= len(paragraphs)
    for b_idx in sorted(k for k in indexed_headings if k >= len(paragraphs)):
        for lvl, h_txt in indexed_headings[b_idx]:
            body_xml_parts.append(_render_docx_paragraph(h_txt, style=f"Heading{lvl}"))
            heading_count += 1

    sect_pr = (
        '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/>'
        '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440"/></w:sectPr>'
    )
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{_W_NS}"><w:body>'
        f"{''.join(body_xml_parts)}{sect_pr}"
        "</w:body></w:document>"
    )
    core_xml = _build_core_xml(title_str, metadata)

    parts: list[tuple[str, bytes]] = [
        ("[Content_Types].xml", _CONTENT_TYPES_XML.encode("utf-8")),
        ("_rels/.rels", _ROOT_RELS_XML.encode("utf-8")),
        ("word/document.xml", document_xml.encode("utf-8")),
        ("word/styles.xml", _STYLES_XML.encode("utf-8")),
        ("word/_rels/document.xml.rels", _DOC_RELS_XML.encode("utf-8")),
        ("docProps/core.xml", core_xml.encode("utf-8")),
    ]

    with zipfile.ZipFile(dst, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, payload in parts:
            zi = zipfile.ZipInfo(filename=arcname, date_time=_DETERMINISTIC_ZIP_DT)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, payload)

    written = dst.read_bytes()
    digest = sha256_bytes(written)
    return {
        "schema": "office-studio-docx-create-v1",
        "path": str(dst),
        "file_name": dst.name,
        "sha256": digest,
        "size_bytes": len(written),
        "title": title_str,
        "paragraph_count": paragraph_count,
        "heading_count": heading_count,
        "parts": [name for name, _ in parts],
        "provenance": _make_provenance(
            "ooxml_pure_python",
            "Created standards-compliant .docx locally with pure-Python OOXML writer.",
        ),
    }


def _validate_zip_entry_name(name: str) -> None:
    if not name or "\x00" in name:
        raise UnsafeArchiveError(f"invalid zip entry name: {name!r}")
    if name.startswith(("/", "\\")):
        raise UnsafeArchiveError(f"Zip-Slip absolute path rejected: {name!r}")
    if len(name) >= 2 and name[0].isalpha() and name[1] == ":":
        raise UnsafeArchiveError(f"Zip-Slip drive path rejected: {name!r}")
    if "\\" in name:
        raise UnsafeArchiveError(f"Zip-Slip backslash path rejected: {name!r}")
    parts = name.split("/")
    if any(p == ".." for p in parts):
        raise UnsafeArchiveError(f"Zip-Slip traversal entry rejected: {name!r}")


def _read_zip_member_bounded(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    *,
    max_part_bytes: int,
) -> bytes:
    """Decompress a single ZIP member with a strict streaming byte cap (defeats forged headers)."""
    if info.file_size > max_part_bytes:
        raise UnsafeArchiveError(
            f"zip entry '{info.filename}' exceeds uncompressed limit ({info.file_size} > {max_part_bytes})"
        )
    buf = bytearray()
    with zf.open(info, "r") as stream:
        while True:
            chunk = stream.read(65536)
            if not chunk:
                break
            buf.extend(chunk)
            if len(buf) > max_part_bytes:
                raise UnsafeArchiveError(
                    f"zip entry '{info.filename}' actual decompressed bytes exceed limit ({max_part_bytes})"
                )
    return bytes(buf)


def _safe_parse_xml(raw_bytes: bytes, *, part_name: str, max_bytes: int = MAX_XML_PART_BYTES) -> ET.Element:
    """Parse XML with strict XXE, DTD/ENTITY expansion, and depth/size bomb refusal."""
    if len(raw_bytes) > max_bytes:
        raise UnsafeArchiveError(f"XML part '{part_name}' exceeds byte limit ({len(raw_bytes)} > {max_bytes})")
    if b"\x00" in raw_bytes and not (
        raw_bytes.startswith(b"\xff\xfe") or raw_bytes.startswith(b"\xfe\xff")
    ):
        raise UnsafeArchiveError(f"XML part '{part_name}' contains NUL bytes")
    try:
        if raw_bytes.startswith((b"\xff\xfe", b"\xfe\xff")):
            text = raw_bytes.decode("utf-16")
        else:
            text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise UnsafeArchiveError(f"XML part '{part_name}' is not valid UTF-8/UTF-16") from exc

    if _XML_FORBIDDEN_DECL_RE.search(text):
        raise UnsafeArchiveError(
            f"XML bomb / XXE declaration (<!DOCTYPE / <!ENTITY) refused in '{part_name}'"
        )

    for match in _XML_ENTITY_REF_RE.finditer(text):
        ent = match.group(1)
        if ent not in _PREDEFINED_XML_ENTITIES:
            raise UnsafeArchiveError(
                f"custom XML entity reference '&{ent};' refused in '{part_name}'"
            )

    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise UnsafeArchiveError(f"malformed XML in '{part_name}': {exc}") from exc

    # Verify bounded nesting depth
    stack: list[tuple[ET.Element, int]] = [(root, 1)]
    while stack:
        node, depth = stack.pop()
        if depth > MAX_XML_DEPTH:
            raise UnsafeArchiveError(f"XML nesting depth exceeded ({MAX_XML_DEPTH}) in '{part_name}'")
        for child in node:
            stack.append((child, depth + 1))

    return root


def read_docx_text(
    docx_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    max_uncompressed_bytes: int = MAX_DOCX_UNCOMPRESSED_BYTES,
    max_xml_bytes: int = MAX_XML_PART_BYTES,
) -> dict[str, Any]:
    """Safely read word/document.xml from a .docx with Zip-Slip & XML bomb defenses.

    Works identically on Windows and Debian 13 with zero external binaries.
    """
    src = _confine_read(
        docx_path,
        workspace_root,
        allowed_exts=DOCX_EXTS,
        max_bytes=MAX_DOCX_COMPRESSED_BYTES,
    )
    before_sha = sha256_file(src)
    size_bytes = src.stat().st_size

    if not zipfile.is_zipfile(src):
        raise UnsafeArchiveError(f"file is not a valid ZIP/DOCX archive: {src.name}")

    try:
        zf = zipfile.ZipFile(src, mode="r")
    except (zipfile.BadZipFile, zlib.error, EOFError) as exc:
        raise UnsafeArchiveError(f"corrupt DOCX ZIP archive: {exc}") from exc

    try:
        with zf:
            infos = zf.infolist()
            if len(infos) > MAX_ZIP_ENTRIES:
                raise UnsafeArchiveError(
                    f"DOCX contains too many ZIP entries ({len(infos)} > {MAX_ZIP_ENTRIES})"
                )

            total_declared_uncompressed = 0
            info_by_name: dict[str, zipfile.ZipInfo] = {}
            for info in infos:
                _validate_zip_entry_name(info.filename)
                unix_mode = (info.external_attr >> 16) & 0o170000
                if unix_mode == 0o120000:
                    raise UnsafeArchiveError(f"Zip-Slip symlink entry rejected: {info.filename!r}")
                total_declared_uncompressed += max(0, info.file_size)
                if total_declared_uncompressed > max_uncompressed_bytes:
                    raise UnsafeArchiveError(
                        f"DOCX uncompressed size exceeds cap ({total_declared_uncompressed} > {max_uncompressed_bytes})"
                    )
                if info.file_size > 1024 * 1024 and info.compress_size > 0:
                    ratio = info.file_size / float(info.compress_size)
                    if ratio > MAX_COMPRESSION_RATIO:
                        raise UnsafeArchiveError(
                            f"Zip-bomb compression ratio refused ({ratio:.1f}x > {MAX_COMPRESSION_RATIO}x) on '{info.filename}'"
                        )
                if info.filename in info_by_name:
                    raise UnsafeArchiveError(f"duplicate ZIP entry rejected: {info.filename!r}")
                info_by_name[info.filename] = info

            if "word/document.xml" not in info_by_name:
                raise UnsafeArchiveError("DOCX missing required 'word/document.xml' part")

            doc_bytes = _read_zip_member_bounded(
                zf,
                info_by_name["word/document.xml"],
                max_part_bytes=min(max_xml_bytes, max_uncompressed_bytes),
            )
            doc_root = _safe_parse_xml(doc_bytes, part_name="word/document.xml", max_bytes=max_xml_bytes)

            metadata: dict[str, str] = {}
            if "docProps/core.xml" in info_by_name:
                core_bytes = _read_zip_member_bounded(
                    zf,
                    info_by_name["docProps/core.xml"],
                    max_part_bytes=min(max_xml_bytes, 1024 * 1024),
                )
                core_root = _safe_parse_xml(core_bytes, part_name="docProps/core.xml", max_bytes=1024 * 1024)
                for tag_key, fq_tag in (
                    ("title", f"{{{_DC_NS}}}title"),
                    ("creator", f"{{{_DC_NS}}}creator"),
                    ("subject", f"{{{_DC_NS}}}subject"),
                    ("description", f"{{{_DC_NS}}}description"),
                    ("created", f"{{{_DCTERMS_NS}}}created"),
                    ("modified", f"{{{_DCTERMS_NS}}}modified"),
                ):
                    el = core_root.find(fq_tag)
                    if el is not None and el.text:
                        metadata[tag_key] = el.text
    except (zipfile.BadZipFile, zlib.error, EOFError) as exc:
        raise UnsafeArchiveError(f"corrupt DOCX ZIP archive: {exc}") from exc

    w_p = f"{{{_W_NS}}}p"
    w_ppr = f"{{{_W_NS}}}pPr"
    w_pstyle = f"{{{_W_NS}}}pStyle"
    w_val = f"{{{_W_NS}}}val"
    w_t = f"{{{_W_NS}}}t"
    w_br = f"{{{_W_NS}}}br"
    w_tab = f"{{{_W_NS}}}tab"

    paragraphs: list[str] = []
    structured_paragraphs: list[dict[str, str]] = []
    for p_el in doc_root.iter(w_p):
        style = "Normal"
        ppr = p_el.find(w_ppr)
        if ppr is not None:
            ps = ppr.find(w_pstyle)
            if ps is not None and ps.attrib.get(w_val):
                style = ps.attrib[w_val]
        chunks: list[str] = []
        for elem in p_el.iter():
            if elem.tag == w_t and elem.text:
                chunks.append(elem.text)
            elif elem.tag == w_br:
                chunks.append("\n")
            elif elem.tag == w_tab:
                chunks.append("\t")
        para_text = "".join(chunks)
        paragraphs.append(para_text)
        structured_paragraphs.append({"style": style, "text": para_text})

    full_text = "\n".join(paragraphs)
    after_sha = _assert_source_unchanged(src, before_sha, "read_docx_text")
    return {
        "schema": "office-studio-docx-read-v1",
        "path": str(src),
        "file_name": src.name,
        "sha256": after_sha,
        "size_bytes": size_bytes,
        "source_immutable": True,
        "untrusted_data": True,
        "text": full_text,
        "paragraphs": paragraphs,
        "structured_paragraphs": structured_paragraphs,
        "metadata": metadata,
        "parts": sorted(info_by_name.keys()),
        "provenance": _make_provenance(
            "ooxml_pure_python",
            "Read .docx text locally with Zip-Slip and XML-bomb defenses.",
        ),
    }


def markdown_to_docx(
    md_text: str,
    output_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    title: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Convert Markdown headings (#, ##, ###), bullets, and paragraphs into a clean .docx."""
    if not isinstance(md_text, str):
        raise ValueError("md_text must be a string")

    normalized = md_text.replace("\r\n", "\n").replace("\r", "\n")
    items: list[dict[str, str]] = []
    para_buf: list[str] = []
    derived_title = title
    heading_stats = 0
    bullet_stats = 0
    para_stats = 0

    def flush_para() -> None:
        nonlocal para_stats
        if para_buf:
            items.append({"style": "Normal", "text": " ".join(para_buf)})
            para_stats += 1
            para_buf.clear()

    for raw_line in normalized.split("\n"):
        stripped = raw_line.strip()
        if not stripped:
            flush_para()
            continue

        h_match = re.match(r"^(#{1,3})\s+(.*)$", stripped)
        if h_match:
            flush_para()
            level = len(h_match.group(1))
            h_text = h_match.group(2).strip()
            if level == 1 and derived_title is None:
                derived_title = h_text
            items.append({"style": f"Heading{level}", "text": h_text})
            heading_stats += 1
            continue

        b_match = re.match(r"^[-*+]\s+(.*)$", stripped)
        if b_match:
            flush_para()
            items.append({"style": "ListBullet", "text": f"• {b_match.group(1).strip()}"})
            bullet_stats += 1
            continue

        para_buf.append(stripped)

    flush_para()

    doc_title = ""
    # If caller explicitly passed a title that wasn't already emitted as Heading1, keep it as Title;
    # otherwise store derived_title in core metadata without duplicating the H1 paragraph.
    meta = dict(metadata or {})
    if title is not None and title.strip():
        doc_title = title.strip()
    elif derived_title:
        meta.setdefault("subject", derived_title)

    res = create_docx(
        title=doc_title,
        paragraphs=items,
        output_path=output_path,
        workspace_root=workspace_root,
        metadata=meta,
    )
    res["schema"] = "office-studio-md-to-docx-v1"
    res["markdown_sha256"] = sha256_bytes(md_text.encode("utf-8"))
    res["conversion_stats"] = {
        "headings": heading_stats,
        "bullets": bullet_stats,
        "paragraphs": para_stats,
    }
    res["provenance"] = _make_provenance(
        "ooxml_pure_python",
        "Converted Markdown headings, bullets, and paragraphs into a clean .docx locally.",
    )
    return res


def _substitute_fields_once(template: str, record: dict[str, Any], *, record_index: int) -> str:
    """Deterministic single-pass {{field}} substitution with zero eval or Jinja execution."""
    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in record:
            raise ValueError(f"missing merge field '{key}' in record {record_index}")
        val = record[key]
        if val is None:
            return ""
        if isinstance(val, (dict, list)):
            raise ValueError(f"merge field '{key}' in record {record_index} must be scalar")
        return str(val)

    return _MERGE_FIELD_RE.sub(_replace, template)


def _safe_slug(raw: str, fallback: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", str(raw or "")).strip("._-")
    if not cleaned or ".." in cleaned:
        return fallback
    return cleaned[:64]


def mail_merge_template(
    template_text_or_docx: str | os.PathLike[str],
    records: Sequence[dict[str, Any]],
    output_dir: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    output_format: str = "docx",
    filename_template: str | None = None,
    title_template: str | None = None,
) -> dict[str, Any]:
    """Deterministic {{field}} mail-merge (zero eval/Jinja) producing .docx or .md letters + SHA-256 manifest."""
    fmt = str(output_format or "").strip().lower()
    if fmt not in {"docx", "md"}:
        raise ValueError(f"unsupported output_format '{output_format}' (must be 'docx' or 'md')")
    if not isinstance(records, (list, tuple)) or len(records) == 0:
        raise ValueError("records must be a non-empty list of dicts")
    for idx, rec in enumerate(records):
        if not isinstance(rec, dict):
            raise ValueError(f"record at index {idx} must be a dict")

    out_dir = _confine_write(output_dir, workspace_root, allow_dir=True)

    # Determine whether template_text_or_docx is a .docx path or inline template text
    template_source_kind = "text"
    template_source_sha256: str
    template_structured: list[dict[str, str]] | None = None
    template_text: str

    is_docx_path = isinstance(template_text_or_docx, os.PathLike) or (
        isinstance(template_text_or_docx, str)
        and "\n" not in template_text_or_docx
        and template_text_or_docx.strip().lower().endswith(".docx")
    )
    if is_docx_path:
        doc_info = read_docx_text(template_text_or_docx, workspace_root)
        template_source_kind = "docx"
        template_source_sha256 = doc_info["sha256"]
        template_structured = doc_info["structured_paragraphs"]
        template_text = doc_info["text"]
    else:
        if not isinstance(template_text_or_docx, str) or not template_text_or_docx.strip():
            raise ValueError("template_text_or_docx must be a non-empty string or .docx path")
        template_text = template_text_or_docx
        template_source_sha256 = sha256_bytes(template_text.encode("utf-8"))

    ext = ".docx" if fmt == "docx" else ".md"
    generated: list[dict[str, Any]] = []
    used_names: set[str] = set()

    for idx, rec in enumerate(records, start=1):
        if filename_template:
            raw_stem = _substitute_fields_once(filename_template, rec, record_index=idx - 1)
            stem = _safe_slug(raw_stem, f"letter_{idx:03d}")
        else:
            hint = rec.get("id") or rec.get("recipient_id") or rec.get("name") or f"record_{idx:03d}"
            stem = _safe_slug(f"letter_{idx:03d}_{hint}", f"letter_{idx:03d}")
        if stem.lower().endswith(ext):
            stem = stem[: -len(ext)]
        filename = f"{stem}{ext}"
        if filename.lower() in used_names:
            filename = f"{stem}_{idx:03d}{ext}"
        used_names.add(filename.lower())

        target_path = out_dir / filename
        # Enforce strict confinement inside both out_dir and workspace_root + protected check
        confined_target = _confine_write(target_path, workspace_root, allowed_exts={ext})
        if not confined_target.is_relative_to(out_dir.resolve(strict=True)):
            raise UnsafeMediaPathError(f"mail-merge output escapes output_dir: {filename}")

        if fmt == "md":
            rendered = _substitute_fields_once(template_text, rec, record_index=idx - 1)
            rendered_bytes = rendered.encode("utf-8")
            confined_target.write_bytes(rendered_bytes)
            file_sha = sha256_bytes(rendered_bytes)
            file_size = len(rendered_bytes)
        else:
            doc_title = ""
            if title_template:
                doc_title = _substitute_fields_once(title_template, rec, record_index=idx - 1)
            if template_structured is not None:
                merged_paras = [
                    {
                        "style": item["style"],
                        "text": _substitute_fields_once(item["text"], rec, record_index=idx - 1),
                    }
                    for item in template_structured
                ]
                res = create_docx(
                    title=doc_title,
                    paragraphs=merged_paras,
                    output_path=confined_target,
                    workspace_root=workspace_root,
                )
            else:
                rendered = _substitute_fields_once(template_text, rec, record_index=idx - 1)
                res = markdown_to_docx(
                    rendered,
                    confined_target,
                    workspace_root,
                    title=doc_title or None,
                )
            file_sha = res["sha256"]
            file_size = res["size_bytes"]

        generated.append(
            {
                "index": idx - 1,
                "filename": confined_target.name,
                "path": str(confined_target),
                "sha256": file_sha,
                "size_bytes": file_size,
            }
        )

    manifest_path = _confine_write(out_dir / "manifest.json", workspace_root, allowed_exts=JSON_EXTS)
    manifest_payload = {
        "schema": "office-studio-mail-merge-manifest-v1",
        "generated_at_utc": _utc_now_iso(),
        "template_source_kind": template_source_kind,
        "template_source_sha256": template_source_sha256,
        "output_format": fmt,
        "count": len(generated),
        "items": generated,
        "evaluation_engine": "strict-regex-single-pass-no-eval",
    }
    manifest_bytes = (json.dumps(manifest_payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    manifest_path.write_bytes(manifest_bytes)
    manifest_sha = sha256_bytes(manifest_bytes)

    return {
        "schema": "office-studio-mail-merge-v1",
        "output_dir": str(out_dir),
        "output_format": fmt,
        "count": len(generated),
        "items": generated,
        "manifest_path": str(manifest_path),
        "manifest_sha256": manifest_sha,
        "provenance": _make_provenance(
            "ooxml_pure_python",
            "Executed deterministic single-pass mail-merge without eval/Jinja execution.",
        ),
    }


# ---------------------------------------------------------------------------
# 2. PDF Studio (Pure-Python Writer/Inspector + External qpdf + Tesseract)
# ---------------------------------------------------------------------------

def find_qpdf_binary(override: str | os.PathLike[str] | None = None) -> Path | None:
    """Locate external qpdf binary without shell invocation. Returns None if absent."""
    if override is not None:
        p = Path(override)
        return p if p.is_file() else None
    found = shutil.which("qpdf")
    if found:
        return Path(found)
    for cand in _COMMON_QPDF_PATHS:
        if cand.is_file():
            return cand
    return None


def find_tesseract_binary(override: str | os.PathLike[str] | None = None) -> Path | None:
    """Locate external tesseract binary without shell invocation. Returns None if absent."""
    if override is not None:
        p = Path(override)
        return p if p.is_file() else None
    found = shutil.which("tesseract")
    if found:
        return Path(found)
    if TESSERACT_BIN.is_file():
        return TESSERACT_BIN
    for cand in (Path("/usr/bin/tesseract"), Path("/usr/local/bin/tesseract")):
        if cand.is_file():
            return cand
    return None


def _pdf_escape_literal(text: str) -> bytes:
    """Escape text for a PDF 1.4 Type1 Helvetica WinAnsi literal string."""
    safe = str(text).replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    # Replace characters outside printable ASCII/Latin-1 cleanly for Type1 Helvetica
    encoded = safe.encode("latin-1", errors="replace").decode("latin-1")
    encoded = encoded.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return encoded.encode("latin-1")


def create_simple_pdf(
    title: str,
    lines: Sequence[str],
    output_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    author: str = "HexGenieOS",
    lines_per_page: int = 44,
) -> dict[str, Any]:
    """Pure-Python valid PDF 1.4 writer (zero external deps) for reports/letters/fixtures."""
    dst = _confine_write(output_path, workspace_root, allowed_exts=PDF_EXTS)
    if not isinstance(lines, (list, tuple)):
        raise ValueError("lines must be a list or tuple of strings")
    per_page = max(1, min(80, int(lines_per_page)))
    title_str = str(title or "")
    str_lines = [str(line) for line in lines]

    # Partition lines into pages (at least 1 page even when lines is empty)
    pages_lines: list[list[str]] = []
    if not str_lines:
        pages_lines.append([])
    else:
        for i in range(0, len(str_lines), per_page):
            pages_lines.append(str_lines[i : i + per_page])

    # Object layout:
    # 1: Catalog, 2: Pages, 3: Font (Helvetica), 4: Info
    # For page p (0-based): obj_page = 5 + 2*p, obj_stream = 6 + 2*p
    page_obj_ids = [5 + 2 * i for i in range(len(pages_lines))]
    kids_ref = " ".join(f"{oid} 0 R" for oid in page_obj_ids).encode("ascii")

    objects: list[tuple[int, bytes]] = [
        (1, b"<< /Type /Catalog /Pages 2 0 R >>"),
        (2, b"<< /Type /Pages /Kids [ " + kids_ref + b" ] /Count " + str(len(pages_lines)).encode("ascii") + b" >>"),
        (3, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"),
        (
            4,
            b"<< /Title ("
            + _pdf_escape_literal(title_str)
            + b") /Author ("
            + _pdf_escape_literal(author)
            + b") /Producer (HexGenieOS Pure-Python PDF 1.4 Writer) >>",
        ),
    ]

    for p_idx, p_lines in enumerate(pages_lines):
        page_oid = 5 + 2 * p_idx
        stream_oid = 6 + 2 * p_idx
        cmds: list[bytes] = [b"BT"]
        y = 750
        if p_idx == 0 and title_str.strip():
            cmds.append(b"/F1 16 Tf")
            cmds.append(f"54 {y} Td".encode("ascii"))
            cmds.append(b"(" + _pdf_escape_literal(title_str) + b") Tj")
            y -= 28
            cmds.append(b"/F1 11 Tf")
            cmds.append(b"0 -28 Td")
        else:
            cmds.append(b"/F1 11 Tf")
            cmds.append(f"54 {y} Td".encode("ascii"))

        for line_idx, line in enumerate(p_lines):
            if line_idx > 0:
                cmds.append(b"0 -15 Td")
            cmds.append(b"(" + _pdf_escape_literal(line) + b") Tj")
        cmds.append(b"ET")
        stream_data = b"\n".join(cmds) + b"\n"

        page_dict = (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 3 0 R >> >> "
            b"/Contents " + str(stream_oid).encode("ascii") + b" 0 R >>"
        )
        stream_obj = (
            b"<< /Length "
            + str(len(stream_data)).encode("ascii")
            + b" >>\nstream\n"
            + stream_data
            + b"endstream"
        )
        objects.append((page_oid, page_dict))
        objects.append((stream_oid, stream_obj))

    buf = bytearray()
    buf.extend(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: dict[int, int] = {}
    for oid, body in objects:
        offsets[oid] = len(buf)
        buf.extend(f"{oid} 0 obj\n".encode("ascii"))
        buf.extend(body)
        buf.extend(b"\nendobj\n")

    xref_offset = len(buf)
    total_objs = len(objects) + 1
    buf.extend(f"xref\n0 {total_objs}\n".encode("ascii"))
    buf.extend(b"0000000000 65535 f \n")
    for oid in range(1, total_objs):
        buf.extend(f"{offsets[oid]:010d} 00000 n \n".encode("ascii"))

    buf.extend(
        (
            f"trailer\n<< /Size {total_objs} /Root 1 0 R /Info 4 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )

    pdf_bytes = bytes(buf)
    dst.write_bytes(pdf_bytes)
    digest = sha256_bytes(pdf_bytes)
    return {
        "schema": "office-studio-pdf-create-v1",
        "path": str(dst),
        "file_name": dst.name,
        "sha256": digest,
        "size_bytes": len(pdf_bytes),
        "pdf_version": "1.4",
        "page_count": len(pages_lines),
        "title": title_str,
        "line_count": len(str_lines),
        "provenance": _make_provenance(
            "pdf_pure_python",
            "Generated valid PDF 1.4 locally using pure-Python writer (zero external deps).",
        ),
    }


def _assert_valid_pdf_header(raw: bytes, name: str) -> str:
    head = raw[:1024]
    match = _PDF_VERSION_RE.search(head)
    if not match:
        raise ValueError(f"not a valid PDF file (missing %PDF- header): {name}")
    return match.group(1).decode("ascii")


def _pure_python_pdf_page_count(raw: bytes) -> int:
    """Count PDF pages using /Type /Page object scan with /Pages /Count fallback."""
    direct_pages = len(_PDF_PAGE_OBJ_RE.findall(raw))
    if direct_pages > 0:
        return direct_pages
    counts = [int(m.group(1)) for m in _PDF_PAGES_COUNT_RE.finditer(raw)]
    if counts:
        return max(counts)
    return 0


def inspect_pdf(
    pdf_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    qpdf_bin: str | os.PathLike[str] | None = None,
    timeout: int = DEFAULT_SUBPROCESS_TIMEOUT,
) -> dict[str, Any]:
    """Inspect a PDF's size, SHA-256, version, page count, and encryption status.

    Uses external qpdf --show-npages (shell=False) when installed, falling back
    deterministically to pure-Python /Type /Page inspection when qpdf is absent.
    """
    src = _confine_read(pdf_path, workspace_root, allowed_exts=PDF_EXTS)
    raw = src.read_bytes()
    before_sha = sha256_bytes(raw)
    pdf_version = _assert_valid_pdf_header(raw, src.name)
    encrypted = bool(_PDF_ENCRYPT_RE.search(raw))

    page_count: int
    page_count_source: str
    qpdf_exe = find_qpdf_binary(qpdf_bin)
    if qpdf_exe is not None and not str(src).startswith("-"):
        proc = subprocess.run(
            [str(qpdf_exe), "--show-npages", str(src)],
            shell=False,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip().isdigit():
            page_count = int(proc.stdout.strip())
            page_count_source = "qpdf"
        else:
            page_count = _pure_python_pdf_page_count(raw)
            page_count_source = "pure-python-fallback"
        enc_proc = subprocess.run(
            [str(qpdf_exe), "--is-encrypted", str(src)],
            shell=False,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        # qpdf --is-encrypted exits 0 if encrypted, 2 if not encrypted
        if enc_proc.returncode == 0:
            encrypted = True
        elif enc_proc.returncode == 2:
            encrypted = False
    else:
        page_count = _pure_python_pdf_page_count(raw)
        page_count_source = "pure-python-fallback"

    after_sha = _assert_source_unchanged(src, before_sha, "inspect_pdf")
    return {
        "schema": "office-studio-pdf-inspect-v1",
        "path": str(src),
        "file_name": src.name,
        "size_bytes": len(raw),
        "sha256": after_sha,
        "pdf_version": pdf_version,
        "page_count": page_count,
        "encrypted": encrypted,
        "page_count_source": page_count_source,
        "qpdf_available": qpdf_exe is not None,
        "source_immutable": True,
        "provenance": _make_provenance(
            page_count_source,
            "Inspected local PDF metadata without modifying source file.",
        ),
    }


def validate_page_range(page_range: str) -> str:
    """Strictly validate PDF page range syntax (e.g. '1-2', '1,3') and reject flag injection."""
    if not isinstance(page_range, str):
        raise ValueError("page_range must be a string")
    cleaned = page_range.strip()
    if not cleaned:
        raise ValueError("page_range must not be empty")
    if cleaned.startswith("-") or not _PAGE_RANGE_RE.fullmatch(cleaned):
        raise ValueError(
            f"invalid page_range {page_range!r}: must match positive integers/ranges like '1-2' or '1,3'"
        )
    for segment in cleaned.split(","):
        if "-" in segment:
            start_s, end_s = segment.split("-", 1)
            start_n, end_n = int(start_s), int(end_s)
            if start_n > end_n or end_n > 100000:
                raise ValueError(f"invalid page_range segment {segment!r}")
        else:
            if int(segment) > 100000:
                raise ValueError(f"page number too large in page_range: {segment!r}")
    return cleaned


def merge_pdfs(
    pdf_paths: Sequence[str | os.PathLike[str]],
    output_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    qpdf_bin: str | os.PathLike[str] | None = None,
    timeout: int = DEFAULT_SUBPROCESS_TIMEOUT,
) -> dict[str, Any]:
    """Merge multiple confined PDFs via external qpdf subprocess (shell=False)."""
    if not isinstance(pdf_paths, (list, tuple)) or len(pdf_paths) < 2:
        raise ValueError("pdf_paths must contain at least 2 PDF files to merge")

    sources: list[Path] = []
    before_shas: list[str] = []
    for p in pdf_paths:
        src = _confine_read(p, workspace_root, allowed_exts=PDF_EXTS)
        raw_head = src.read_bytes()[:1024]
        _assert_valid_pdf_header(raw_head, src.name)
        if str(src).startswith("-"):
            raise UnsafePathError(f"path starting with '-' rejected for subprocess safety: {src}")
        sources.append(src)
        before_shas.append(sha256_file(src))

    dst = _confine_write(output_path, workspace_root, allowed_exts=PDF_EXTS)
    if str(dst).startswith("-"):
        raise UnsafePathError(f"output path starting with '-' rejected: {dst}")
    for src in sources:
        if _same_path(src, dst):
            raise ValueError("output_path must differ from all input pdf_paths (source immutability)")

    qpdf_exe = find_qpdf_binary(qpdf_bin)
    if qpdf_exe is None:
        raise BackendUnavailableError(
            "qpdf",
            "qpdf binary not found on PATH or standard install paths; cannot merge PDFs",
        )

    cmd = [
        str(qpdf_exe),
        "--empty",
        "--pages",
        *[str(s) for s in sources],
        "--",
        str(dst),
    ]
    proc = subprocess.run(
        cmd,
        shell=False,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if proc.returncode not in (0, 3) or not dst.is_file():
        err = (proc.stderr or proc.stdout or "").strip()[-800:]
        raise OfficeStudioError(f"qpdf merge failed (rc={proc.returncode}): {err}")

    inputs_report: list[dict[str, Any]] = []
    for src, b_sha in zip(sources, before_shas):
        a_sha = _assert_source_unchanged(src, b_sha, "merge_pdfs")
        inputs_report.append({"path": str(src), "sha256": a_sha})

    out_sha = sha256_file(dst)
    return {
        "schema": "office-studio-pdf-merge-v1",
        "output_path": str(dst),
        "file_name": dst.name,
        "sha256": out_sha,
        "size_bytes": dst.stat().st_size,
        "input_count": len(sources),
        "inputs": inputs_report,
        "source_immutable": True,
        "provenance": _make_provenance(
            "qpdf",
            "Merged local PDFs via external qpdf subprocess (shell=False) without mutating inputs.",
            extra={"qpdf_executable": str(qpdf_exe), "isolation": "external-subprocess-shell-false"},
        ),
    }


def split_pdf_pages(
    pdf_path: str | os.PathLike[str],
    page_range: str,
    output_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    qpdf_bin: str | os.PathLike[str] | None = None,
    timeout: int = DEFAULT_SUBPROCESS_TIMEOUT,
) -> dict[str, Any]:
    """Extract a strictly validated page_range from a confined PDF via external qpdf (shell=False)."""
    safe_range = validate_page_range(page_range)
    src = _confine_read(pdf_path, workspace_root, allowed_exts=PDF_EXTS)
    _assert_valid_pdf_header(src.read_bytes()[:1024], src.name)
    if str(src).startswith("-"):
        raise UnsafePathError(f"path starting with '-' rejected: {src}")
    before_sha = sha256_file(src)

    dst = _confine_write(output_path, workspace_root, allowed_exts=PDF_EXTS)
    if str(dst).startswith("-"):
        raise UnsafePathError(f"output path starting with '-' rejected: {dst}")
    if _same_path(src, dst):
        raise ValueError("output_path must differ from pdf_path (source immutability)")

    qpdf_exe = find_qpdf_binary(qpdf_bin)
    if qpdf_exe is None:
        raise BackendUnavailableError(
            "qpdf",
            "qpdf binary not found on PATH or standard install paths; cannot split PDF",
        )

    cmd = [
        str(qpdf_exe),
        "--empty",
        "--pages",
        str(src),
        safe_range,
        "--",
        str(dst),
    ]
    proc = subprocess.run(
        cmd,
        shell=False,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if proc.returncode not in (0, 3) or not dst.is_file():
        err = (proc.stderr or proc.stdout or "").strip()[-800:]
        raise OfficeStudioError(f"qpdf split failed (rc={proc.returncode}): {err}")

    after_sha = _assert_source_unchanged(src, before_sha, "split_pdf_pages")
    out_sha = sha256_file(dst)
    return {
        "schema": "office-studio-pdf-split-v1",
        "source_path": str(src),
        "source_sha256": after_sha,
        "output_path": str(dst),
        "file_name": dst.name,
        "sha256": out_sha,
        "size_bytes": dst.stat().st_size,
        "page_range": safe_range,
        "source_immutable": True,
        "provenance": _make_provenance(
            "qpdf",
            "Split local PDF page range via external qpdf subprocess (shell=False).",
            extra={"qpdf_executable": str(qpdf_exe), "isolation": "external-subprocess-shell-false"},
        ),
    }


def ocr_image_to_text_sidecar(
    image_path: str | os.PathLike[str],
    output_txt: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    lang: str = "eng",
    tesseract_bin: str | os.PathLike[str] | None = None,
    timeout: int = DEFAULT_SUBPROCESS_TIMEOUT,
) -> dict[str, Any]:
    """Run external Tesseract OCR (shell=False, ZERO OCRmyPDF/Ghostscript) and write UTF-8 sidecar."""
    if not isinstance(lang, str) or not _LANG_RE.fullmatch(lang.strip()):
        raise ValueError(f"invalid tesseract language code: {lang!r}")
    safe_lang = lang.strip()

    src = _confine_read(image_path, workspace_root, allowed_exts=IMAGE_EXTS)
    if str(src).startswith("-"):
        raise UnsafePathError(f"image path starting with '-' rejected: {src}")
    before_sha = sha256_file(src)

    dst = _confine_write(output_txt, workspace_root, allowed_exts=TEXT_SIDECAR_EXTS)
    if _same_path(src, dst):
        raise ValueError("output_txt must differ from image_path")

    tess_exe = find_tesseract_binary(tesseract_bin)
    if tess_exe is None:
        raise BackendUnavailableError(
            "tesseract",
            "tesseract binary not found on PATH or standard install paths; cannot run OCR sidecar",
        )

    cmd = [str(tess_exe), str(src), "stdout", "-l", safe_lang]
    proc = subprocess.run(
        cmd,
        shell=False,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()[-800:]
        raise OfficeStudioError(f"tesseract OCR failed (rc={proc.returncode}): {err}")

    ocr_text = proc.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")
    out_bytes = ocr_text.encode("utf-8")
    dst.write_bytes(out_bytes)
    out_sha = sha256_bytes(out_bytes)
    after_sha = _assert_source_unchanged(src, before_sha, "ocr_image_to_text_sidecar")

    return {
        "schema": "office-studio-ocr-sidecar-v1",
        "source_path": str(src),
        "source_sha256": after_sha,
        "source_immutable": True,
        "output_path": str(dst),
        "output_sha256": out_sha,
        "size_bytes": len(out_bytes),
        "lang": safe_lang,
        "char_count": len(ocr_text),
        "text": ocr_text,
        "untrusted_data": True,
        "provenance": _make_provenance(
            "tesseract",
            "Generated UTF-8 OCR sidecar via external Tesseract subprocess (zero OCRmyPDF/Ghostscript).",
            extra={"tesseract_executable": str(tess_exe), "isolation": "external-subprocess-shell-false"},
        ),
    }


# ---------------------------------------------------------------------------
# 3. User-Key Local Document Signature Record (T2, Ed25519)
# ---------------------------------------------------------------------------

def _assert_user_key_only(*hints: Any) -> None:
    """Refuse any key label, path, or hint referencing release, RAUC, or dev.key."""
    for h in hints:
        if h is None:
            continue
        if isinstance(h, bytes):
            low = h.decode("utf-8", errors="ignore").lower()
        else:
            low = str(h).lower()
        for tok in FORBIDDEN_KEY_TOKENS:
            if tok in low:
                raise ReleaseKeyRefusedError(
                    f"user_key_only: key reference containing '{tok}' is strictly refused"
                )


def _canonical_signature_payload(fields: dict[str, Any]) -> bytes:
    canonical = {
        "algorithm": "Ed25519",
        "file_name": str(fields["file_name"]),
        "file_sha256": str(fields["file_sha256"]),
        "file_size_bytes": int(fields["file_size_bytes"]),
        "proposal_id": str(fields["proposal_id"]),
        "schema": "hive-local-doc-sig-v1",
        "signed_at_utc": str(fields["signed_at_utc"]),
        "signer_label": str(fields["signer_label"]),
    }
    return json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _load_ed25519_private_key(pem_input: str | bytes) -> ed25519.Ed25519PrivateKey:
    _assert_user_key_only(pem_input)
    raw = pem_input.encode("utf-8") if isinstance(pem_input, str) else bytes(pem_input)
    if b"-----BEGIN" not in raw:
        raise ValueError("user_private_key_pem must be a valid PEM-encoded Ed25519 private key")
    try:
        key = serialization.load_pem_private_key(raw, password=None)
    except Exception as exc:
        raise ValueError(f"failed to parse Ed25519 private key PEM: {exc}") from exc
    if not isinstance(key, ed25519.Ed25519PrivateKey):
        raise ValueError("signing requires an Ed25519 private key")
    return key


def _load_ed25519_public_key(pem_input: str | bytes) -> ed25519.Ed25519PublicKey:
    raw = pem_input.encode("utf-8") if isinstance(pem_input, str) else bytes(pem_input)
    if b"-----BEGIN" not in raw:
        raise ValueError("user_public_key_pem must be a valid PEM-encoded Ed25519 public key")
    try:
        key = serialization.load_pem_public_key(raw)
    except Exception as exc:
        raise ValueError(f"failed to parse Ed25519 public key PEM: {exc}") from exc
    if not isinstance(key, ed25519.Ed25519PublicKey):
        raise ValueError("verification requires an Ed25519 public key")
    return key


def _ed25519_pub_fingerprint(pub: ed25519.Ed25519PublicKey) -> str:
    raw_pub = pub.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return sha256_bytes(raw_pub)


def _extract_key_fingerprints_from_pem(raw_pem: bytes) -> set[str]:
    """Extract SHA-256 hex fingerprints of raw public key bytes from PEM certs/keys."""
    fps: set[str] = set()
    for match in _PEM_BLOCK_RE.finditer(raw_pem):
        block = match.group(0)
        label = match.group(1)
        try:
            if b"CERTIFICATE" in label:
                pub = x509.load_pem_x509_certificate(block).public_key()
            elif b"PUBLIC KEY" in label:
                pub = serialization.load_pem_public_key(block)
            elif b"PRIVATE KEY" in label:
                pub = serialization.load_pem_private_key(block, password=None).public_key()
            else:
                continue
            if isinstance(pub, ed25519.Ed25519PublicKey):
                fps.add(_ed25519_pub_fingerprint(pub).lower())
            else:
                der = pub.public_bytes(
                    encoding=serialization.Encoding.DER,
                    format=serialization.PublicFormat.SubjectPublicKeyInfo,
                )
                fps.add(sha256_bytes(der).lower())
        except Exception:
            continue
    return fps


def load_system_denied_key_fingerprints(
    extra_cert_paths: Sequence[str | os.PathLike[str]] | str | os.PathLike[str] | None = None,
) -> set[str]:
    """Return SHA-256 hex fingerprints of denied release/RAUC public keys.

    Combines static DENIED_KEY_FINGERPRINTS with any present system RAUC/release
    keyrings (e.g. /etc/rauc/keyring.pem) and optional caller-supplied cert/key paths.
    """
    denied: set[str] = {
        str(fp).strip().lower() for fp in DENIED_KEY_FINGERPRINTS if str(fp).strip()
    }
    candidates: list[Path] = list(_DEFAULT_SYSTEM_RAUC_CERT_PATHS)
    if extra_cert_paths is not None:
        if isinstance(extra_cert_paths, (str, os.PathLike)):
            candidates.append(Path(extra_cert_paths))
        else:
            for item in extra_cert_paths:
                if item is not None:
                    candidates.append(Path(item))

    for cand in candidates:
        try:
            if cand.is_file():
                denied.update(_extract_key_fingerprints_from_pem(cand.read_bytes()))
        except OSError:
            continue
    return denied


def prepare_document_signing(
    file_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    signer_label: str,
    key_path_hint: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Confine a local document, refuse release/RAUC labels, and compute its SHA-256 without writing."""
    if not isinstance(signer_label, str) or not signer_label.strip():
        raise ValueError("signer_label is required")
    _assert_user_key_only(signer_label, key_path_hint)
    src = _confine_read(file_path, workspace_root)
    digest = sha256_file(src)
    return {
        "file_path": str(src),
        "file_name": src.name,
        "file_sha256": digest,
        "size_bytes": src.stat().st_size,
        "signer_label": signer_label.strip(),
    }


def validate_signing_inputs(
    file_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    user_private_key_pem: str | bytes,
    signer_label: str,
    sig_output_path: str | os.PathLike[str] | None = None,
    key_path_hint: str | os.PathLike[str] | None = None,
    denied_fingerprints: Sequence[str] | set[str] | frozenset[str] | None = None,
    denied_cert_paths: Sequence[str | os.PathLike[str]] | str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Validate private key PEM, release/RAUC denylist, and output path confinement before consuming a T2 proposal."""
    if not isinstance(signer_label, str) or not signer_label.strip():
        raise ValueError("signer_label is required")
    _assert_user_key_only(signer_label, key_path_hint, user_private_key_pem)
    priv_key = _load_ed25519_private_key(user_private_key_pem)
    pub_fp = _ed25519_pub_fingerprint(priv_key.public_key()).lower()

    effective_denied = load_system_denied_key_fingerprints(extra_cert_paths=denied_cert_paths)
    if denied_fingerprints:
        effective_denied.update(
            str(fp).strip().lower() for fp in denied_fingerprints if str(fp).strip()
        )
    if pub_fp in effective_denied:
        raise ReleaseKeyRefusedError(
            f"user_key_only: Ed25519 key fingerprint {pub_fp[:16]}... is on the release/RAUC denylist"
        )

    src = _confine_read(file_path, workspace_root)
    default_sig = src.with_name(f"{src.name}.sig.json")
    sig_dst = _confine_write(
        sig_output_path if sig_output_path is not None else default_sig,
        workspace_root,
        allowed_exts=JSON_EXTS,
    )
    if _same_path(src, sig_dst):
        raise ValueError("sig_output_path must differ from file_path")
    return {"public_key_fingerprint_sha256": pub_fp, "sig_path": str(sig_dst)}


def sign_document_local(
    file_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    user_private_key_pem: str | bytes,
    signer_label: str,
    proposal_id: str,
    sig_output_path: str | os.PathLike[str] | None = None,
    key_path_hint: str | os.PathLike[str] | None = None,
    denied_fingerprints: Sequence[str] | set[str] | frozenset[str] | None = None,
    denied_cert_paths: Sequence[str | os.PathLike[str]] | str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Produce a detached Ed25519 JSON signature receipt (.sig.json) for a local document (T2).

    Requires an explicit non-empty proposal_id (T2) and strictly refuses any
    key path/label referencing release, RAUC, or dev.key, as well as any Ed25519
    key whose raw public-key SHA-256 fingerprint appears on the release/RAUC denylist.
    """
    if not isinstance(proposal_id, str) or not proposal_id.strip():
        raise PermissionError("T2 proposal_id is required for local document signing")
    if not isinstance(signer_label, str) or not signer_label.strip():
        raise ValueError("signer_label is required")

    _assert_user_key_only(signer_label, key_path_hint, user_private_key_pem)
    priv_key = _load_ed25519_private_key(user_private_key_pem)
    pub_fp = _ed25519_pub_fingerprint(priv_key.public_key()).lower()

    effective_denied = load_system_denied_key_fingerprints(extra_cert_paths=denied_cert_paths)
    if denied_fingerprints:
        effective_denied.update(
            str(fp).strip().lower() for fp in denied_fingerprints if str(fp).strip()
        )
    if pub_fp in effective_denied:
        raise ReleaseKeyRefusedError(
            f"user_key_only: Ed25519 key fingerprint {pub_fp[:16]}... is on the release/RAUC denylist"
        )

    src = _confine_read(file_path, workspace_root)
    before_sha = sha256_file(src)
    size_bytes = src.stat().st_size

    default_sig = src.with_name(f"{src.name}.sig.json")
    sig_dst = _confine_write(
        sig_output_path if sig_output_path is not None else default_sig,
        workspace_root,
        allowed_exts=JSON_EXTS,
    )
    if _same_path(src, sig_dst):
        raise ValueError("sig_output_path must differ from file_path")

    signed_at = _utc_now_iso()
    receipt_core = {
        "schema": "hive-local-doc-sig-v1",
        "algorithm": "Ed25519",
        "file_name": src.name,
        "file_sha256": before_sha,
        "file_size_bytes": size_bytes,
        "signer_label": signer_label.strip(),
        "proposal_id": proposal_id.strip(),
        "signed_at_utc": signed_at,
    }
    payload_bytes = _canonical_signature_payload(receipt_core)
    sig_bytes = priv_key.sign(payload_bytes)

    receipt = {
        **receipt_core,
        "public_key_fingerprint_sha256": pub_fp,
        "signature_b64": base64.b64encode(sig_bytes).decode("ascii"),
        "signature_hex": sig_bytes.hex(),
    }
    receipt_bytes = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode("utf-8")
    sig_dst.write_bytes(receipt_bytes)
    sig_sha = sha256_bytes(receipt_bytes)

    after_sha = _assert_source_unchanged(src, before_sha, "sign_document_local")
    return {
        "schema": "office-studio-sign-v1",
        "file_path": str(src),
        "file_sha256": after_sha,
        "sig_path": str(sig_dst),
        "sig_sha256": sig_sha,
        "signer_label": receipt_core["signer_label"],
        "proposal_id": receipt_core["proposal_id"],
        "public_key_fingerprint_sha256": pub_fp,
        "receipt": receipt,
        "source_immutable": True,
        "provenance": _make_provenance(
            "ed25519_local_sign",
            "Signed local document SHA-256 with user Ed25519 key into detached .sig.json receipt.",
            risk_tier=2,
            extra={"proposal_id": receipt_core["proposal_id"]},
        ),
    }


def verify_document_signature(
    file_path: str | os.PathLike[str],
    sig_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    user_public_key_pem: str | bytes,
) -> dict[str, Any]:
    """Verify a detached Ed25519 .sig.json receipt against a local document and public key."""
    src = _confine_read(file_path, workspace_root)
    sig_file = _confine_read(sig_path, workspace_root, allowed_exts=JSON_EXTS)
    pub_key = _load_ed25519_public_key(user_public_key_pem)
    pub_fp = _ed25519_pub_fingerprint(pub_key)

    try:
        receipt = json.loads(sig_file.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError(f"invalid signature receipt JSON: {exc}") from exc
    if not isinstance(receipt, dict) or receipt.get("schema") != "hive-local-doc-sig-v1":
        raise ValueError("unsupported or malformed signature receipt schema")

    required_keys = (
        "algorithm",
        "file_name",
        "file_sha256",
        "file_size_bytes",
        "signer_label",
        "proposal_id",
        "signed_at_utc",
        "signature_b64",
    )
    missing = [k for k in required_keys if k not in receipt]
    if missing:
        raise ValueError(f"signature receipt missing required fields: {missing}")

    actual_sha = sha256_file(src)
    expected_sha = str(receipt["file_sha256"])
    sha256_match = actual_sha == expected_sha

    try:
        sig_bytes = base64.b64decode(str(receipt["signature_b64"]), validate=True)
    except Exception:
        sig_bytes = b""

    payload_bytes = _canonical_signature_payload(receipt)
    signature_valid = False
    if len(sig_bytes) == 64:
        try:
            pub_key.verify(sig_bytes, payload_bytes)
            signature_valid = True
        except InvalidSignature:
            signature_valid = False

    receipt_fp = receipt.get("public_key_fingerprint_sha256")
    key_fingerprint_match = (receipt_fp is None) or (str(receipt_fp) == pub_fp)

    valid = bool(signature_valid and sha256_match and key_fingerprint_match)
    if valid:
        reason = "verified"
    elif not sha256_match:
        reason = "file_sha256_mismatch"
    elif not signature_valid:
        reason = "invalid_ed25519_signature"
    else:
        reason = "public_key_fingerprint_mismatch"

    return {
        "schema": "office-studio-verify-v1",
        "valid": valid,
        "signature_valid": signature_valid,
        "sha256_match": sha256_match,
        "key_fingerprint_match": key_fingerprint_match,
        "reason": reason,
        "file_path": str(src),
        "sig_path": str(sig_file),
        "expected_sha256": expected_sha,
        "actual_sha256": actual_sha,
        "signer_label": str(receipt["signer_label"]),
        "proposal_id": str(receipt["proposal_id"]),
        "signed_at_utc": str(receipt["signed_at_utc"]),
        "provenance": _make_provenance(
            "ed25519_local_sign",
            "Verified detached Ed25519 signature receipt and SHA-256 integrity locally.",
            risk_tier=1,
        ),
    }


# ---------------------------------------------------------------------------
# 4. Offline Translation Adapter (Host-only, fail-closed, never imports torch)
# ---------------------------------------------------------------------------

def translation_status() -> dict[str, Any]:
    """Check whether optional host-only argostranslate is installed without importing torch."""
    spec = importlib.util.find_spec("argostranslate")
    if spec is None:
        return {
            "available": False,
            "host_only": True,
            "reason": "argostranslate not installed (host-only optional; excluded from Debian 13 guest)",
            "offline_only": True,
            "torch_imported": "torch" in sys.modules,
        }
    return {
        "available": True,
        "host_only": True,
        "reason": "argostranslate installed locally (host-only optional)",
        "offline_only": True,
        "torch_imported": "torch" in sys.modules,
    }


def translate_offline(
    text: str,
    source_lang: str,
    target_lang: str,
) -> dict[str, Any]:
    """Translate text locally via host-only argostranslate, failing closed cleanly when absent."""
    if not isinstance(text, str):
        raise ValueError("text must be a string")
    if not isinstance(source_lang, str) or not re.fullmatch(r"[a-z]{2,8}", source_lang.strip().lower()):
        raise ValueError(f"invalid source_lang: {source_lang!r}")
    if not isinstance(target_lang, str) or not re.fullmatch(r"[a-z]{2,8}", target_lang.strip().lower()):
        raise ValueError(f"invalid target_lang: {target_lang!r}")

    status = translation_status()
    if not status["available"]:
        return {
            "ok": False,
            "available": False,
            "host_only": True,
            "reason": status["reason"],
            "translated_text": None,
            "source_lang": source_lang.strip().lower(),
            "target_lang": target_lang.strip().lower(),
            "offline_only": True,
        }

    # Only import argostranslate when explicitly confirmed installed
    import argostranslate.translate as argos_translate  # type: ignore[import-not-found]

    src_l = source_lang.strip().lower()
    tgt_l = target_lang.strip().lower()
    translated = str(argos_translate.translate(text, src_l, tgt_l))
    return {
        "ok": True,
        "available": True,
        "host_only": True,
        "source_lang": src_l,
        "target_lang": tgt_l,
        "translated_text": translated,
        "offline_only": True,
        "provenance": _make_provenance(
            "argostranslate",
            "Translated text offline via local host-only argostranslate package.",
        ),
    }


__all__ = [
    "BackendUnavailable",
    "BackendUnavailableError",
    "CHARTER_SECTION",
    "DATA_CLASS_MAX",
    "DENIED_KEY_FINGERPRINTS",
    "FORBIDDEN_AGPL_MODULES",
    "HANDSFREE_LEVEL",
    "OfficeStudioError",
    "ProtectedAssetError",
    "REGISTRY_ENTRY",
    "ReleaseKeyRefusedError",
    "UnsafeArchiveError",
    "create_docx",
    "create_simple_pdf",
    "find_qpdf_binary",
    "find_tesseract_binary",
    "inspect_pdf",
    "load_system_denied_key_fingerprints",
    "mail_merge_template",
    "markdown_to_docx",
    "merge_pdfs",
    "ocr_image_to_text_sidecar",
    "prepare_document_signing",
    "read_docx_text",
    "sign_document_local",
    "split_pdf_pages",
    "translate_offline",
    "translation_status",
    "validate_page_range",
    "verify_document_signature",
]
