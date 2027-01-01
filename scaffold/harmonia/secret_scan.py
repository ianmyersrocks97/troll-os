"""Zero-network, pure-Python offline secret scanner for Troll OS / HIVE (Phase 1 #6).

Native in-process offline scanner (copyleft-free) that NEVER performs online provider
verification calls (preserving Charter P0 zero-egress invariants). Matched values are
ALWAYS redacted before returning findings, and truncated directory scans report `ok=False`.
"""
from __future__ import annotations

import math
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

DEFAULT_IGNORE_DIRS = frozenset({
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".venv",
    "venv",
    "dist",
    "build",
    "runtime",
    "coverage",
})

_BINARY_EXTS = frozenset({
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico", ".bmp", ".svgz",
    ".mp3", ".wav", ".ogg", ".flac", ".mp4", ".webm", ".mkv", ".mov",
    ".zip", ".tar", ".gz", ".zst", ".xz", ".bz2", ".7z", ".rar",
    ".pdf", ".woff", ".woff2", ".ttf", ".otf", ".eot",
    ".exe", ".dll", ".so", ".dylib", ".pyd", ".pyc", ".pyo",
    ".gguf", ".safetensors", ".bin", ".pt", ".pth", ".onnx", ".sqlite", ".sqlite3", ".db",
})

_PLACEHOLDER_MARKERS = (
    "example",
    "placeholder",
    "changeme",
    "your_",
    "your-",
    "dummy",
    "fake",
    "sample",
    "test_key",
    "test-key",
    "redacted",
    "xxxx",
    "00000000",
    "11111111",
    "<",
    "${",
)

_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("PEM_PRIVATE_KEY", "critical", re.compile(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----")),
    ("AWS_ACCESS_KEY_ID", "high", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GITHUB_PAT", "high", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b")),
    ("GITHUB_FINE_GRAINED_PAT", "high", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{40,}\b")),
    ("ANTHROPIC_API_KEY", "high", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{24,}\b")),
    ("OPENAI_API_KEY", "high", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{28,}\b")),
    ("GOOGLE_API_KEY", "high", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("HUGGINGFACE_TOKEN", "high", re.compile(r"\bhf_[A-Za-z0-9]{20,}\b")),
    ("NVIDIA_API_KEY", "high", re.compile(r"\bnvapi-[A-Za-z0-9_-]{20,}\b")),
    ("SLACK_TOKEN", "high", re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{16,}\b")),
    ("JWT_TOKEN", "medium", re.compile(r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
)

# Linear-time regex (no leading unbounded prefix -> zero quadratic backtracking on huge JSON lines!)
_ASSIGNMENT_RE = re.compile(
    r"""(?i)(?:api[_-]?key|secret[_-]?access[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|private[_-]?key|client[_-]?secret|password|passwd|webhook[_-]?secret|bearer[_-]?token)["']?\s*[:=]\s*(?:["']([^"'\s]{16,256})["']|([^\s"',;]{16,256}))"""
)

_MAX_FILE_BYTES = 2 << 20
DEFAULT_MAX_SCANNED_LINES = 200_000


@dataclass(frozen=True)
class SecretFinding:
    rule_id: str
    severity: str
    source: str
    line: int
    redacted_match: str
    entropy: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def shannon_entropy(text: str) -> float:
    """Compute Shannon entropy in bits per character."""
    if not text:
        return 0.0
    counts: dict[str, int] = {}
    for ch in text:
        counts[ch] = counts.get(ch, 0) + 1
    n = float(len(text))
    return -sum((c / n) * math.log2(c / n) for c in counts.values())


def redact_secret(value: str) -> str:
    """Redact a matched secret so raw credentials never appear in logs, reports, or UI."""
    clean = value.strip()
    if len(clean) <= 10 or "PRIVATE KEY" in clean:
        return "<redacted>"
    return f"{clean[:4]}...{clean[-2:]}(len={len(clean)})"


def _looks_like_placeholder(value: str) -> bool:
    low = value.lower()
    if any(m in low for m in _PLACEHOLDER_MARKERS):
        return True
    if len(set(value)) <= 3:
        return True
    return False


def scan_text_bounded(
    text: str,
    *,
    source: str = "<text>",
    entropy_threshold: float = 3.5,
    honor_ignore_markers: bool = True,
    max_lines: int | None = DEFAULT_MAX_SCANNED_LINES,
) -> tuple[list[SecretFinding], bool]:
    """Scan a UTF-8 text buffer line-by-line in O(n) time, skipping blank lines and capping scanned non-empty lines.

    Returns `(findings, truncated)` so callers handling large untrusted payloads (e.g. 25 MiB LAN Drop)
    know honestly if scanning hit `max_lines`.
    """
    findings: list[SecretFinding] = []
    scanned_nonempty = 0
    truncated = False
    for lineno, line in enumerate(text.splitlines(), start=1):
        if not line or line.isspace():
            continue
        if max_lines is not None and scanned_nonempty >= max_lines:
            truncated = True
            break
        scanned_nonempty += 1
        if honor_ignore_markers and ("secret-scan: ignore" in line or "noqa: secret" in line):
            continue
        covered = bytearray(len(line))
        for rule_id, severity, rx in _PATTERNS:
            for m in rx.finditer(line):
                val = m.group(0)
                if rule_id != "PEM_PRIVATE_KEY" and _looks_like_placeholder(val):
                    continue
                s, e = m.span()
                covered[s:e] = b"\x01" * (e - s)
                findings.append(
                    SecretFinding(
                        rule_id=rule_id,
                        severity=severity,
                        source=source,
                        line=lineno,
                        redacted_match=redact_secret(val),
                        entropy=round(shannon_entropy(val), 2),
                    )
                )
        for m in _ASSIGNMENT_RE.finditer(line):
            grp = 1 if m.group(1) is not None else 2
            val = m.group(grp)
            if not val or _looks_like_placeholder(val):
                continue
            start, end = m.span(grp)
            if covered.find(1, start, end) != -1:
                continue
            ent = shannon_entropy(val)
            if ent >= entropy_threshold:
                covered[start:end] = b"\x01" * (end - start)
                findings.append(
                    SecretFinding(
                        rule_id="HIGH_ENTROPY_SECRET",
                        severity="medium",
                        source=source,
                        line=lineno,
                        redacted_match=redact_secret(val),
                        entropy=round(ent, 2),
                    )
                )
    return findings, truncated


def scan_text(
    text: str,
    *,
    source: str = "<text>",
    entropy_threshold: float = 3.5,
    honor_ignore_markers: bool = True,
    max_lines: int | None = None,
) -> list[SecretFinding]:
    """Scan a UTF-8 text buffer line-by-line in O(n) time (unbounded by default so callers never miss secrets silently)."""
    findings, _ = scan_text_bounded(
        text,
        source=source,
        entropy_threshold=entropy_threshold,
        honor_ignore_markers=honor_ignore_markers,
        max_lines=max_lines,
    )
    return findings


def scan_file_bounded(
    path: Path,
    *,
    max_bytes: int = _MAX_FILE_BYTES,
    entropy_threshold: float = 3.5,
    max_lines: int | None = DEFAULT_MAX_SCANNED_LINES,
) -> tuple[list[SecretFinding], bool]:
    """Scan a single text file on disk, returning `(findings, truncated)`."""
    if not path.is_file() or path.is_symlink():
        return [], False
    if path.suffix.lower() in _BINARY_EXTS:
        return [], False
    try:
        st = path.stat()
        if st.st_size <= 0 or st.st_size > max_bytes:
            return [], False
        raw = path.read_bytes()
    except OSError:
        return [], False
    if b"\x00" in raw[:8192]:
        return [], False
    text = raw.decode("utf-8", errors="replace")
    return scan_text_bounded(text, source=str(path), entropy_threshold=entropy_threshold, max_lines=max_lines)


def scan_file(
    path: Path,
    *,
    max_bytes: int = _MAX_FILE_BYTES,
    entropy_threshold: float = 3.5,
    max_lines: int | None = DEFAULT_MAX_SCANNED_LINES,
) -> list[SecretFinding]:
    """Scan a single text file on disk. Binary files and oversized files are skipped safely."""
    findings, _ = scan_file_bounded(
        path,
        max_bytes=max_bytes,
        entropy_threshold=entropy_threshold,
        max_lines=max_lines,
    )
    return findings


def scan_directory(
    root: Path,
    *,
    ignore_dirs: frozenset[str] = DEFAULT_IGNORE_DIRS,
    max_files: int = 5000,
    entropy_threshold: float = 3.5,
    max_lines_per_file: int | None = DEFAULT_MAX_SCANNED_LINES,
) -> dict[str, Any]:
    """Recursively scan a directory tree offline; reports ok=False if truncated or any finding exists."""
    root = Path(root)
    scanned = 0
    findings: list[dict[str, Any]] = []
    truncated = False
    truncated_files = 0

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in ignore_dirs)
        for fname in sorted(filenames):
            fpath = Path(dirpath) / fname
            if fpath.suffix.lower() in _BINARY_EXTS:
                continue
            if scanned >= max_files:
                truncated = True
                break
            scanned += 1
            file_hits, file_truncated = scan_file_bounded(
                fpath,
                entropy_threshold=entropy_threshold,
                max_lines=max_lines_per_file,
            )
            if file_truncated:
                truncated = True
                truncated_files += 1
            for hit in file_hits:
                rel = os.path.relpath(hit.source, root).replace("\\", "/")
                row = hit.to_dict()
                row["source"] = rel
                findings.append(row)
        if truncated and scanned >= max_files:
            break

    return {
        "ok": len(findings) == 0 and not truncated,
        "root": str(root),
        "scanned_files": scanned,
        "truncated": truncated,
        "truncated_files": truncated_files,
        "finding_count": len(findings),
        "findings": findings,
    }
