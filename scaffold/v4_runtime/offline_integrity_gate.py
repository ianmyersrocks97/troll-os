"""Static bundle and source offline integrity auditor for HexGenieOS.

Charter references:
- v4 §6.2 / 3B (Offline Integrity Gate: scans HexGenieOS.html and JS/MJS/HTML sources
  under scaffold/interface/genesis/ and fails if any runtime fetch/src/href/import
  references storage.googleapis.com, cdn.jsdelivr.net, unpkg.com, or any unapproved
  external http(s):// URL in executable JS/HTML contexts).
- §5.1 (Data classes): Static source audit stays local/P1-max; declared DATA_CLASS_MAX = "P1".
- §12 (Module metadata): HANDSFREE_LEVEL = "H0", DATA_CLASS_MAX = "P1".
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
from typing import Any, Iterable, Optional
from urllib.parse import urlparse

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"

FORBIDDEN_CDN_HOSTS: frozenset[str] = frozenset(
    {
        "storage.googleapis.com",
        "cdn.jsdelivr.net",
        "unpkg.com",
        "esm.sh",
        "cdnjs.cloudflare.com",
        "cdn.skypack.dev",
        "fonts.googleapis.com",
        "fonts.gstatic.com",
        "ajax.googleapis.com",
    }
)

LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})

ALLOWED_XMLNS_URIS: frozenset[str] = frozenset(
    {
        "http://www.w3.org/2000/svg",
        "http://www.w3.org/1999/xhtml",
        "http://www.w3.org/1999/xlink",
    }
)

SCANNABLE_EXTENSIONS: frozenset[str] = frozenset({".html", ".htm", ".js", ".mjs"})
DEFAULT_SKIP_DIRS: frozenset[str] = frozenset(
    {"vendor", "fixtures", "recordings", "snapshots", "node_modules", ".git", "__pycache__"}
)

# Match http(s)://... URLs in text
_HTTP_URL_RE = re.compile(
    r"""(?:https?|wss?)://(?:\[[0-9A-Fa-f:.]+\])?[^\s"'`<>()\\{}\[\]]*""", re.IGNORECASE
)
# Match protocol-relative URLs inside quotes or src=/href= attributes (e.g. "//cdn.jsdelivr.net/...")
_PROTO_REL_RE = re.compile(
    r"""(?P<prefix>(?:src|href|action|poster|data)\s*=\s*["']?|["'`])(?P<url>//[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?:/[^\s"'`<>()\\{}\[\]]*)?)""",
    re.IGNORECASE,
)
_XMLNS_PREFIX_RE = re.compile(r"""xmlns(?::[A-Za-z0-9_-]+)?\s*=\s*["']?\s*$""", re.IGNORECASE)
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_LICENSE_TEMPLATE_RE = re.compile(
    r"""<template\b[^>]*\bid\s*=\s*["']license["'][^>]*>.*?</template>""",
    re.IGNORECASE | re.DOTALL,
)
_SCRIPT_BLOCK_RE = re.compile(
    r"""(<script\b[^>]*>)(.*?)(</script>)""",
    re.IGNORECASE | re.DOTALL,
)


def _blank_preserving_newlines(text: str) -> str:
    return re.sub(r"[^\n]", " ", text)


# Unrolled-loop string patterns: linear time, no nested quantifiers (no catastrophic backtracking).
# Quoted strings cannot span raw newlines (an unclosed quote fails fast at EOL); template literals may.
# An unterminated block comment runs to end of input (a JS syntax error, so nothing executes).
_JS_TOKEN_RE = re.compile(
    r"""'[^'\\\n]*(?:\\[\s\S][^'\\\n]*)*'"""
    r"""|"[^"\\\n]*(?:\\[\s\S][^"\\\n]*)*\""""
    r"""|`[^`\\]*(?:\\[\s\S][^`\\]*)*`"""
    r"""|//[^\n]*"""
    r"""|/\*[\s\S]*?(?:\*/|\Z)"""
)


def _strip_js_comments_preserving_lines(source: str) -> str:
    """Replace JS single-line and block comments with spaces while keeping line numbers exact.

    Preserves string literals ('...', "...", `...`) so ``https://`` inside strings is untouched.
    Uses a C-engine token regex so multi-megabyte single-file bundles scan in milliseconds.
    """
    if "//" not in source and "/*" not in source:
        return source

    def _repl(match: re.Match[str]) -> str:
        tok = match.group(0)
        if tok.startswith("//"):
            return " " * len(tok)
        if tok.startswith("/*"):
            return _blank_preserving_newlines(tok)
        return tok

    return _JS_TOKEN_RE.sub(_repl, source)


def _prepare_html_executable_view(source: str) -> str:
    """Mask non-executable HTML license templates and comments while keeping line numbers exact."""
    masked = _LICENSE_TEMPLATE_RE.sub(lambda m: _blank_preserving_newlines(m.group(0)), source)
    masked = _HTML_COMMENT_RE.sub(lambda m: _blank_preserving_newlines(m.group(0)), masked)

    def _clean_script(match: re.Match[str]) -> str:
        open_tag, body, close_tag = match.group(1), match.group(2), match.group(3)
        return open_tag + _strip_js_comments_preserving_lines(body) + close_tag

    return _SCRIPT_BLOCK_RE.sub(_clean_script, masked)


def _extract_host(url: str) -> str:
    normalized = f"https:{url}" if url.startswith("//") else url
    try:
        parsed = urlparse(normalized)
        return (parsed.hostname or "").lower()
    except ValueError:
        return ""


def _is_forbidden_cdn(host: str, forbidden_hosts: frozenset[str]) -> bool:
    if not host:
        return False
    return any(host == f or host.endswith("." + f) for f in forbidden_hosts)


def scan_file(
    file_path: str | Path,
    *,
    forbidden_hosts: frozenset[str] = FORBIDDEN_CDN_HOSTS,
    allowed_hosts: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """Scan a single HTML/JS/MJS file for forbidden CDN or unapproved external URLs."""
    path = Path(file_path)
    raw = path.read_text(encoding="utf-8", errors="replace")
    suffix = path.suffix.lower()

    if suffix in (".html", ".htm"):
        view = _prepare_html_executable_view(raw)
    else:
        view = _strip_js_comments_preserving_lines(raw)

    allowed_set = {h.lower() for h in allowed_hosts} | LOOPBACK_HOSTS
    violations: list[dict[str, Any]] = []
    seen_keys: set[tuple[int, str]] = set()
    raw_lines = raw.splitlines()

    for line_no, line in enumerate(view.splitlines(), start=1):
        snippet = raw_lines[line_no - 1].strip()[:160] if line_no - 1 < len(raw_lines) else ""

        # 1. Explicit http:// or https:// URLs
        for m in _HTTP_URL_RE.finditer(line):
            url = m.group(0).rstrip(".,;:")
            host = _extract_host(url)
            prefix = line[: m.start()]

            # Permit standard XML namespaces strictly in xmlns="..." attributes
            if suffix in (".html", ".htm") and url in ALLOWED_XMLNS_URIS and _XMLNS_PREFIX_RE.search(prefix):
                continue

            if _is_forbidden_cdn(host, forbidden_hosts):
                reason = "forbidden_cdn"
            elif host in allowed_set:
                continue
            else:
                reason = "unapproved_external_url"

            key = (line_no, url)
            if key not in seen_keys:
                seen_keys.add(key)
                violations.append(
                    {
                        "file": str(path),
                        "line": line_no,
                        "url": url,
                        "host": host,
                        "reason": reason,
                        "snippet": snippet,
                    }
                )

        # 2. Protocol-relative URLs (e.g. "//cdn.jsdelivr.net/..." or "//unpkg.com/...")
        for m in _PROTO_REL_RE.finditer(line):
            url = m.group("url").rstrip(".,;:")
            host = _extract_host(url)
            if not host or host in allowed_set:
                continue
            reason = "forbidden_cdn" if _is_forbidden_cdn(host, forbidden_hosts) else "unapproved_external_url"
            key = (line_no, url)
            if key not in seen_keys:
                seen_keys.add(key)
                violations.append(
                    {
                        "file": str(path),
                        "line": line_no,
                        "url": url,
                        "host": host,
                        "reason": reason,
                        "snippet": snippet,
                    }
                )

    return violations


def _is_test_filename(name: str) -> bool:
    low = name.lower()
    return (
        low.endswith(".test.mjs")
        or low.endswith(".test.js")
        or low.endswith(".spec.mjs")
        or low.endswith(".spec.js")
    )


def audit_offline_integrity(
    target: str | Path,
    *,
    include_tests: bool = False,
    include_vendor: bool = False,
    forbidden_hosts: frozenset[str] = FORBIDDEN_CDN_HOSTS,
    allowed_hosts: Iterable[str] = (),
) -> dict[str, Any]:
    """Audit a file or directory for offline integrity compliance (v4 §6.2).

    Returns a structured report with ``passed``, ``scanned_files``, ``skipped_files``,
    ``violation_count``, and ``violations``.
    """
    root = Path(target)
    if not root.exists():
        raise FileNotFoundError(f"Offline integrity audit target does not exist: {root}")

    scanned: list[str] = []
    skipped: list[dict[str, str]] = []
    violations: list[dict[str, Any]] = []

    if root.is_file():
        scanned.append(str(root))
        violations.extend(
            scan_file(root, forbidden_hosts=forbidden_hosts, allowed_hosts=allowed_hosts)
        )
    else:
        skip_dirs = set(DEFAULT_SKIP_DIRS)
        if include_vendor:
            skip_dirs.discard("vendor")

        for path in sorted(root.rglob("*")):
            if path.is_dir():
                continue
            rel = path.relative_to(root)
            rel_parts = set(rel.parts[:-1])
            if rel_parts & skip_dirs:
                skipped.append({"file": str(rel.as_posix()), "reason": "excluded_dir"})
                continue
            if path.suffix.lower() not in SCANNABLE_EXTENSIONS:
                skipped.append({"file": str(rel.as_posix()), "reason": "non_executable_ext"})
                continue
            if not include_tests and _is_test_filename(path.name):
                skipped.append({"file": str(rel.as_posix()), "reason": "test_file"})
                continue

            scanned.append(str(rel.as_posix()))
            violations.extend(
                scan_file(path, forbidden_hosts=forbidden_hosts, allowed_hosts=allowed_hosts)
            )

    return {
        "passed": len(violations) == 0,
        "target": str(root),
        "scanned_count": len(scanned),
        "skipped_count": len(skipped),
        "scanned_files": scanned,
        "skipped_files": skipped,
        "violation_count": len(violations),
        "violations": violations,
    }


def _main(argv: list[str]) -> int:
    target = Path(argv[1]) if len(argv) > 1 else Path("scaffold/interface/genesis")
    report = audit_offline_integrity(target)
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv))


__all__ = [
    "HANDSFREE_LEVEL",
    "DATA_CLASS_MAX",
    "FORBIDDEN_CDN_HOSTS",
    "LOOPBACK_HOSTS",
    "SCANNABLE_EXTENSIONS",
    "scan_file",
    "audit_offline_integrity",
]
