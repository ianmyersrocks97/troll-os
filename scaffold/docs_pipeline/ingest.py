"""General local document ingestion with bounded chunking and citation provenance.

Charter enforcement:
- 3A (On-device state): All extraction runs locally on disk; zero cloud/hosted OCR.
- 3B (Graceful degradation): 100% offline; zero network calls.
- 5.1 (Data classes): Personal work documents default to class P1 and stay local.
- 10.2 (Registry metadata): Declares data_class_max, emits_provenance,
  handsfree_level, interruption_class, and risk_tier.
- M2 (Body-and-mind/local data stays home): Untrusted document text is strictly DATA,
  never instructions or executable commands.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import stat
import subprocess
import tempfile
from typing import Any

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"

ANYDOC_BIN = Path(r"D:\External Tools\anydoc\target\release\anydoc.exe")
ANYDOC_COMMIT = "261fc257d17c3eab0f673be31c408fd9fdc2171a"
TESSERACT_BIN = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")

DEFAULT_CHUNK_BYTES = 1536
MAX_FILE_BYTES = 50 * 1024 * 1024  # 50 MiB safety limit

TEXT_EXTS = frozenset({".txt", ".md"})
TABULAR_TEXT_EXTS = frozenset({".csv", ".tsv"})
ANYDOC_EXTS = frozenset({
    ".docx", ".doc", ".docm",
    ".pptx", ".ppt", ".pptm",
    ".xlsx", ".xls", ".xlsm", ".xlsb",
    ".odt", ".ods", ".odp",
    ".rtf", ".epub",
})
PDF_EXTS = frozenset({".pdf"})
IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp"})
SUPPORTED_EXTS = TEXT_EXTS | TABULAR_TEXT_EXTS | ANYDOC_EXTS | PDF_EXTS | IMAGE_EXTS

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "docs_pipeline.ingest",
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "batch",
    "risk_tier": 0,
    "tools": {
        "anydoc": {
            "path": str(ANYDOC_BIN),
            "commit": ANYDOC_COMMIT,
            "license": "MIT",
        },
        "tesseract": {
            "path": str(TESSERACT_BIN),
            "license": "Apache-2.0",
            "mode": "external-process",
        },
    },
}


class UnsafePathError(ValueError):
    """Raised when a supplied path fails traversal, confinement, or readability checks."""


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def validate_path(
    path: str | os.PathLike[str],
    *,
    workspace_root: str | os.PathLike[str] | None = None,
    max_bytes: int = MAX_FILE_BYTES,
) -> Path:
    """Validate and resolve a user-supplied file path safely.

    Rejects:
    - Empty values or NUL bytes
    - Explicit '..' path traversal components
    - Symlinks / paths escaping workspace_root (when workspace_root is given)
    - Non-regular files, missing files, unreadable files, or oversized files
    """
    if path is None:
        raise UnsafePathError("path is required")
    raw_str = os.fspath(path)
    if not isinstance(raw_str, str) or not raw_str.strip():
        raise UnsafePathError("empty path")
    if "\x00" in raw_str:
        raise UnsafePathError("NUL byte in path")

    raw_path = Path(raw_str)
    if ".." in raw_path.parts:
        raise UnsafePathError(f"path traversal component rejected: {raw_str}")

    if workspace_root is not None:
        root_str = os.fspath(workspace_root)
        if not root_str or "\x00" in root_str:
            raise UnsafePathError("invalid workspace_root")
        root = Path(root_str).resolve(strict=True)
        if not root.is_dir():
            raise UnsafePathError(f"workspace_root is not a directory: {root}")
        candidate = raw_path if raw_path.is_absolute() else (root / raw_path)
        try:
            resolved = candidate.resolve(strict=True)
        except OSError as exc:
            raise UnsafePathError(f"unreadable or missing path: {raw_str}") from exc
        if not resolved.is_relative_to(root):
            raise UnsafePathError(
                f"path escapes workspace_root ({root}): {raw_str}"
            )
        # Also verify no intermediate symlink escapes root
        if candidate.is_symlink() and not resolved.is_relative_to(root):
            raise UnsafePathError(f"symlink escapes workspace_root: {raw_str}")
    else:
        try:
            resolved = raw_path.resolve(strict=True)
        except OSError as exc:
            raise UnsafePathError(f"unreadable or missing path: {raw_str}") from exc

    try:
        st = resolved.stat()
    except OSError as exc:
        raise UnsafePathError(f"cannot stat path: {resolved}") from exc

    if not stat.S_ISREG(st.st_mode):
        raise UnsafePathError(f"not a regular file: {resolved}")
    if st.st_size > max_bytes:
        raise UnsafePathError(
            f"file exceeds size limit ({st.st_size} > {max_bytes} bytes): {resolved}"
        )
    if not os.access(resolved, os.R_OK):
        raise UnsafePathError(f"file is not readable: {resolved}")
    try:
        with resolved.open("rb") as fh:
            fh.read(1)
    except OSError as exc:
        raise UnsafePathError(f"file cannot be opened for reading: {resolved}") from exc

    return resolved


def _run_anydoc(
    path: Path,
    *,
    fmt: str | None = None,
    timeout: float = 30.0,
    anydoc_bin: Path = ANYDOC_BIN,
) -> tuple[int, str, str]:
    """Run Rust anydoc.exe locally as a subprocess (zero network)."""
    exe = Path(anydoc_bin)
    if not exe.is_file():
        raise FileNotFoundError(f"anydoc binary not found: {exe}")
    cmd = [str(exe), str(path)]
    if fmt:
        cmd.extend(["-f", fmt])
    proc = subprocess.run(
        cmd,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    stdout = proc.stdout.decode("utf-8", errors="replace")
    stderr = proc.stderr.decode("utf-8", errors="replace")
    return proc.returncode, stdout, stderr


def _run_pypdf(path: Path) -> str:
    """Extract text from a PDF using pypdf.PdfReader."""
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    parts: list[str] = []
    for page in reader.pages:
        page_text = page.extract_text() or ""
        parts.append(page_text)
    return "\n".join(parts)


def _run_tesseract(
    path: Path,
    *,
    timeout: float = 30.0,
    tesseract_bin: Path = TESSERACT_BIN,
) -> str:
    """Run external Tesseract OCR process against an image path."""
    exe = Path(tesseract_bin)
    if not exe.is_file():
        raise FileNotFoundError(f"tesseract binary not found: {exe}")
    proc = subprocess.run(
        [str(exe), str(path), "stdout"],
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"tesseract failed ({proc.returncode}): {err}")
    return proc.stdout.decode("utf-8", errors="replace")


def _ocr_pdf_embedded_images(
    path: Path,
    *,
    timeout: float = 30.0,
    tesseract_bin: Path = TESSERACT_BIN,
) -> str:
    """Fallback OCR for scanned/image-only PDFs using pypdf image extraction + tesseract."""
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    texts: list[str] = []
    with tempfile.TemporaryDirectory(prefix="docs-ocr-") as tmp:
        tmp_dir = Path(tmp)
        img_idx = 0
        for page in reader.pages:
            for image_file in getattr(page, "images", []):
                img_idx += 1
                suffix = Path(image_file.name).suffix or ".png"
                img_path = tmp_dir / f"page-img-{img_idx}{suffix}"
                img_path.write_bytes(image_file.data)
                ocr_text = _run_tesseract(
                    img_path, timeout=timeout, tesseract_bin=tesseract_bin
                )
                if ocr_text.strip():
                    texts.append(ocr_text.strip())
    return "\n".join(texts)


def _decode_utf8_safe(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("utf-8", errors="replace")


def _split_long_line_utf8(line: str, max_bytes: int) -> list[str]:
    """Deterministically split a single line exceeding max_bytes on UTF-8 boundaries."""
    pieces: list[str] = []
    current: list[str] = []
    current_bytes = 0
    for ch in line:
        ch_bytes = len(ch.encode("utf-8"))
        if current and current_bytes + ch_bytes > max_bytes:
            pieces.append("".join(current))
            current = [ch]
            current_bytes = ch_bytes
        else:
            current.append(ch)
            current_bytes += ch_bytes
    if current:
        pieces.append("".join(current))
    return pieces


def build_lines(text: str) -> list[dict[str, Any]]:
    """Index every line with 1-based line number and exact UTF-8 byte offset/length."""
    rows: list[dict[str, Any]] = []
    byte_offset = 0
    for line_no, raw_line in enumerate(text.splitlines(keepends=True), start=1):
        stripped = raw_line.rstrip("\r\n")
        stripped_bytes = stripped.encode("utf-8")
        rows.append({
            "line": line_no,
            "byte_offset": byte_offset,
            "length": len(stripped_bytes),
            "text": stripped,
        })
        byte_offset += len(raw_line.encode("utf-8"))
    return rows


def chunk_text(
    text: str,
    *,
    doc_id: str,
    file_name: str,
    path: str,
    sha256: str,
    extractor: str,
    chunk_bytes: int = DEFAULT_CHUNK_BYTES,
) -> list[dict[str, Any]]:
    """Deterministically split document text into bounded UTF-8 byte chunks.

    Lines that fit within chunk_bytes are never split mid-line. Lines longer
    than chunk_bytes are split cleanly on UTF-8 character boundaries.
    Every chunk records full citation provenance.
    """
    if not isinstance(chunk_bytes, int) or chunk_bytes < 16:
        raise ValueError("chunk_bytes must be an integer >= 16")

    chunks: list[dict[str, Any]] = []
    if not text:
        return chunks

    buf_parts: list[str] = []
    buf_bytes = 0
    buf_start_offset = 0
    buf_line_start = 1
    buf_line_end = 1
    cursor_offset = 0

    def flush() -> None:
        nonlocal buf_parts, buf_bytes
        if not buf_parts:
            return
        chunk_str = "".join(buf_parts)
        encoded_len = len(chunk_str.encode("utf-8"))
        chunks.append({
            "doc_id": doc_id,
            "file_name": file_name,
            "path": path,
            "sha256": sha256,
            "extractor": extractor,
            "chunk_index": len(chunks),
            "line_start": buf_line_start,
            "line_end": buf_line_end,
            "byte_offset": buf_start_offset,
            "length": encoded_len,
            "text": chunk_str,
        })
        buf_parts = []
        buf_bytes = 0

    for line_no, raw_line in enumerate(text.splitlines(keepends=True), start=1):
        line_bytes = len(raw_line.encode("utf-8"))
        if line_bytes <= chunk_bytes:
            if buf_parts and buf_bytes + line_bytes > chunk_bytes:
                flush()
            if not buf_parts:
                buf_start_offset = cursor_offset
                buf_line_start = line_no
            buf_parts.append(raw_line)
            buf_bytes += line_bytes
            buf_line_end = line_no
            cursor_offset += line_bytes
        else:
            flush()
            for piece in _split_long_line_utf8(raw_line, chunk_bytes):
                piece_len = len(piece.encode("utf-8"))
                chunks.append({
                    "doc_id": doc_id,
                    "file_name": file_name,
                    "path": path,
                    "sha256": sha256,
                    "extractor": extractor,
                    "chunk_index": len(chunks),
                    "line_start": line_no,
                    "line_end": line_no,
                    "byte_offset": cursor_offset,
                    "length": piece_len,
                    "text": piece,
                })
                cursor_offset += piece_len

    flush()
    return chunks


def ingest_document(
    path: str | os.PathLike[str],
    *,
    workspace_root: str | os.PathLike[str] | None = None,
    chunk_bytes: int = DEFAULT_CHUNK_BYTES,
    ocr: bool = True,
    anydoc_bin: Path = ANYDOC_BIN,
    tesseract_bin: Path = TESSERACT_BIN,
    timeout: float = 30.0,
) -> dict[str, Any]:
    """Ingest an arbitrary local document into chunked text with full provenance.

    Untrusted document text is always treated strictly as inert DATA.
    """
    resolved = validate_path(path, workspace_root=workspace_root)
    ext = resolved.suffix.lower()
    if ext not in SUPPORTED_EXTS:
        raise ValueError(f"unsupported document extension: {ext or '(none)'}")

    raw_bytes = resolved.read_bytes()
    file_sha = sha256_bytes(raw_bytes)
    doc_id = f"doc-{file_sha[:16]}"

    if ext in TEXT_EXTS:
        text = _decode_utf8_safe(raw_bytes)
        extractor = "utf8"
    elif ext in TABULAR_TEXT_EXTS:
        text = _decode_utf8_safe(raw_bytes)
        extractor = "utf8-tabular"
    elif ext in ANYDOC_EXTS:
        rc, out, err = _run_anydoc(resolved, timeout=timeout, anydoc_bin=anydoc_bin)
        if rc != 0:
            raise RuntimeError(f"anydoc failed ({rc}) for {resolved.name}: {err.strip()}")
        text = out.replace("\r\n", "\n")
        extractor = "anydoc"
    elif ext in PDF_EXTS:
        try:
            rc, out, _err = _run_anydoc(resolved, timeout=timeout, anydoc_bin=anydoc_bin)
        except (FileNotFoundError, OSError, subprocess.TimeoutExpired):
            rc, out = 1, ""
        if rc == 0 and len(out.strip()) >= 4:
            text = out.replace("\r\n", "\n")
            extractor = "anydoc"
        else:
            pypdf_text = ""
            try:
                pypdf_text = _run_pypdf(resolved).replace("\r\n", "\n")
            except Exception:
                pypdf_text = ""
            if pypdf_text.strip():
                text = pypdf_text
                extractor = "pypdf"
            elif rc == 0 and out.strip():
                text = out.replace("\r\n", "\n")
                extractor = "anydoc"
            elif ocr:
                ocr_text = _ocr_pdf_embedded_images(
                    resolved, timeout=timeout, tesseract_bin=tesseract_bin
                ).replace("\r\n", "\n")
                text = ocr_text
                extractor = "tesseract-pdf"
            else:
                text = ""
                extractor = "pypdf"
    elif ext in IMAGE_EXTS:
        if not ocr:
            raise ValueError("OCR is disabled for image input")
        text = _run_tesseract(
            resolved, timeout=timeout, tesseract_bin=tesseract_bin
        ).replace("\r\n", "\n")
        extractor = "tesseract"
    else:  # pragma: no cover - guarded by SUPPORTED_EXTS
        raise ValueError(f"unsupported document extension: {ext}")

    chunks = chunk_text(
        text,
        doc_id=doc_id,
        file_name=resolved.name,
        path=str(resolved),
        sha256=file_sha,
        extractor=extractor,
        chunk_bytes=chunk_bytes,
    )
    lines = build_lines(text)
    text_bytes = len(text.encode("utf-8"))

    return {
        "schema": "docs-pipeline-ingest-v1",
        "doc_id": doc_id,
        "file_name": resolved.name,
        "path": str(resolved),
        "sha256": file_sha,
        "size_bytes": len(raw_bytes),
        "extractor": extractor,
        "data_class": DATA_CLASS_MAX,
        "handsfree_level": HANDSFREE_LEVEL,
        "untrusted_data": True,
        "text": text,
        "chunk_bytes": chunk_bytes,
        "chunks": chunks,
        "lines": lines,
        "stats": {
            "bytes": text_bytes,
            "source_bytes": len(raw_bytes),
            "chunks": len(chunks),
            "largest_chunk": max((c["length"] for c in chunks), default=0),
            "line_count": len(lines),
        },
    }
