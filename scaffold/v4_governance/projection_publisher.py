"""Focus 12 Lane 2 (W07c, T54): Sanitized website projection bundle builder, atomic stager, and verifier.

Charter §12 module header. Stdlib + pantheon_projection only; strictly offline (no network, no git push,
never writes to live mominc.online or outside the caller-supplied staging_dir).
Implements Spec v4 §10.1-§10.4 website publication contract.
"""
from __future__ import annotations

import argparse
import functools
import getpass
import hashlib
import json
import os
import re
import socket
import stat
import sys
import tempfile
import unicodedata
from pathlib import Path
from typing import Any

from . import pantheon_projection as pp

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P2"

PROJECTION_SCHEMA = pp.PROJECTION_SCHEMA
STATUS_SCHEMA_VERSION = 1
RELEASE_SCHEMA = "hive-public-release-v1"
PUBLICATION_SCHEMA = "hive-public-publication-v1"

PROJECTION_RELPATH = "hive/CURRENT_PROJECTION.json"
STATUS_RELPATH = "hive/CURRENT_STATUS.json"
RELEASE_RELPATH = "hive/CURRENT_RELEASE.json"
REQUIRED_EXPORT_PATHS = frozenset({PROJECTION_RELPATH, STATUS_RELPATH, RELEASE_RELPATH})

ALLOWED_GENERATED_BY = frozenset({"seed", "v4_governance.pantheon_projection"})
EXPECTED_PROJECTION_KEYS = frozenset({
    "schema",
    "as_of",
    "generated_by",
    "source_head",
    "spec",
    "inventory_ref",
    "handsfree_level",
    "data_class_max",
    "enums",
    "registry",
    "status",
})
EXPECTED_STATUS_KEYS = frozenset({
    "schema_version",
    "as_of",
    "release_id",
    "projection_path",
    "projection_sha256",
    "summary_counts",
})
EXPECTED_RELEASE_KEYS = frozenset({
    "schema",
    "release_id",
    "source_head",
    "level_a_status",
    "level_b_status",
    "as_of",
})
EXPECTED_PUBLICATION_KEYS = frozenset({
    "schema",
    "release_id",
    "as_of",
    "source_head",
    "handsfree_level",
    "data_class_max",
    "files",
    "bundle_sha256",
})

FAILURE_READINESS_VALUES = frozenset({"INCONCLUSIVE", "BLOCKED", "REJECTED", "REVOKED"})
FAILURE_GAP_DISPOSITIONS = frozenset({"blocked"})

_RELEASE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SOURCE_HEAD_RE = re.compile(r"^[0-9a-f]{7,64}$")
_EXTENDED_DRIVE_RE = re.compile(r"^//\?/([a-zA-Z]:(?:/.*|$))")
_DRIVE_ROOT_RE = re.compile(r"^[a-z]:/?$")
_SAFE_METADATA_RE = re.compile(r"^[A-Za-z0-9 ._(),+@#-]{1,160}$")
_SAFE_EVIDENCE_MANIFEST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,159}$")

# Protected roots and live website/workstation targets that staging MUST NEVER touch.
_PROTECTED_PATH_PATTERNS: tuple[str, ...] = (
    r"^(?:hkey_[a-z_]+|hkcu|hklm|hkcr|hku|hkcc|registry::)(?:[:\\/]|$)",
    r"^[a-z]:/(?:windows|program files|program files \(x86\)|programdata)(?:/|$)",
    r"^/(?:windows|program files|program files \(x86\)|programdata)(?:/|$)",
    r"(?:^|/)(?:program files|program files \(x86\)|programdata)(?:/|$)",
    r"^/(?:etc|usr|bin|sbin|var|boot|root|dev|proc|sys)(?:/|$)",
    r"(?:^|/)mbs[\s_-]?pages(?:/|$)",
    r"(?:^|/)mominc(?:[-_.][a-z0-9.-]*)?(?:/|$)",
    r"(?:^|/)mom inc\.?(?:/|$)",
    r"(?:^|/)mom-postiz(?:/|$)",
    r"(?:^|/)unified-v3(?:/|$)",
    r"(?:^|/)hive-ai(?:/|$)",
    r"(?:^|/)apps/alarm(?:/|$)",
    r"(?:^|/)owner-inputs-v2(?:/|$)",
    r"(?:^|/)workout_scores(?:/|$)",
    r"(?:^|/)\.git(?:/|$)",
    r"(?:^|/)(?:b2|b3|b4)(?:/|$)",
)
_PROTECTED_REGEXES = tuple(re.compile(pat, re.IGNORECASE) for pat in _PROTECTED_PATH_PATTERNS)

_PRIVATE_ZERO_WIDTH_CHARS = frozenset({
    "\u00ad",
    "\u034f",
    "\u061c",
    "\u115f",
    "\u1160",
    "\u180e",
    "\u2800",
    "\u3164",
    "\ufeff",
    "\uffa0",
    *(chr(cp) for cp in range(0x200B, 0x2010)),
    *(chr(cp) for cp in range(0x202A, 0x202F)),
    *(chr(cp) for cp in range(0x2060, 0x2070)),
    *(chr(cp) for cp in range(0xFE00, 0xFE10)),
})
_PRIVATE_STRIP_CATEGORIES = frozenset({"Cf", "Mn", "Cc"})
_PRIVATE_LOOKALIKE_TRANS = str.maketrans({
    "\u0337": "/",
    "\u0338": "/",
    "\u2044": "/",
    "\u2215": "/",
    "\u2571": "/",
    "\u27cb": "/",
    "\u29f8": "/",
    "\uff0f": "/",
    "\u2216": "\\",
    "\u2572": "\\",
    "\u29f5": "\\",
    "\u29f9": "\\",
    "\ufe68": "\\",
    "\uff3c": "\\",
    "\u02d0": ":",
    "\u0589": ":",
    "\u2236": ":",
    "\u2237": ":",
    "\ua789": ":",
    "\ufe13": ":",
    "\ufe55": ":",
    "\uff1a": ":",
})

# Spec v4 §10.4 rule 2 private-leak patterns scanned against both raw and normalized text.
_PRIVATE_TEXT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?<![A-Za-z])[A-Za-z]:[/\\]"), "windows drive path"),
    (
        re.compile(r"(?<![A-Za-z0-9._-])/(?:[a-zA-Z]|cygdrive/[a-zA-Z])/[^\s\"'<>]+"),
        "msys/cygwin drive path",
    ),
    (re.compile(r"(?<!:)//[A-Za-z0-9._-]+/[A-Za-z0-9._$-]+"), "unc network path"),
    (re.compile(r"\\\\[A-Za-z0-9._-]+\\[A-Za-z0-9._$-]+"), "unc network path"),
    (re.compile(r"(?i)(?<![A-Za-z0-9])file:/{1,3}[^\s\"']+"), "file uri"),
    (re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://\S*"), "network/file uri"),
    (
        re.compile(
            r"(?<![A-Za-z0-9._-])/(?:usr|proc|dev|run|media|Volumes|private|nix|snap|data"
            r"|workspace|mnt|opt|tmp|var|srv|home|root|etc|Users|bin|sbin|lib|boot|sys)/[^\s\"'<>]*"
        ),
        "unix absolute path",
    ),
    (re.compile(r"(?<![A-Za-z0-9._-])~/"), "home directory path"),
    (re.compile(r"%[A-Za-z_][A-Za-z0-9_]{2,}%"), "environment variable expansion"),
    (
        re.compile(
            r"\$(?:\{[A-Za-z_][A-Za-z0-9_]{2,}\}"
            r"|(?:HOME|USER|USERPROFILE|APPDATA|LOCALAPPDATA|TEMP|TMP|LOGNAME|HOSTNAME)\b)"
        ),
        "environment variable expansion",
    ),
    (re.compile(r"(?i)holdout|held[-_ ]out[-_ ](?:label|case|result|split|set|data|score|answer)"),
     "holdout content"),
    (re.compile(r"(?i)\bevaluator\b|evaluator[-_ ]?store|eval[-_]store|/evaluator/"),
     "evaluator store"),
    (
        re.compile(
            r"(?i)[\w-]*(?:token|secret|key|passw(?:or)?d|pwd|bearer|credential|auth)\s*[:=]\s*\S+"
        ),
        "secret token assignment",
    ),
    (re.compile(r"(?i)\bapi\s+key\s*[:=]\s*\S+"), "secret token assignment"),
    (re.compile(r"(?i)\b(?:api[-_]?key|secret|password|passwd|credential)s?\b"), "secret"),
    (re.compile(r"\b[Bb]earer\s+[A-Za-z0-9._~+/-]{8,}"), "bearer token"),
    (re.compile(r"(?i)private[-_ ]key|BEGIN [A-Z0-9 ]*KEY"), "private key material"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+"), "jwt token"),
    (re.compile(
        r"\b(?:sk-[A-Za-z0-9_-]{8,}|sk_(?:live|test)_[A-Za-z0-9]{6,}"
        r"|gh[pousr]_[A-Za-z0-9]{8,}|AKIA[0-9A-Z]{16}\b"
        r"|glpat-[A-Za-z0-9_-]{6,}|hf_[A-Za-z0-9]{6,}|AIza[A-Za-z0-9_-]{8,}"
        r"|nvapi-[A-Za-z0-9_-]{8,}|xox[abposr]-[A-Za-z0-9-]{8,})"
    ), "secret token"),
)
_BACKSLASH_RE = re.compile(r"\\")


class PublicationError(ValueError):
    """Base error for W07c sanitized publication operations."""


class PublicationSanitizationError(PublicationError):
    """Raised fail-closed when private paths, secrets, holdout/evaluator data, or leaks are detected."""


class PublicationContainmentError(PublicationError):
    """Raised fail-closed when staging_dir or paths violate containment, link, or protected-root policy."""


class PublicationValidationError(PublicationError):
    """Raised fail-closed when projection schema, evidence, or §10.4 export rules fail."""


# -- hashing and canonical JSON ------------------------------------------------------------------
def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _serialize_json(doc: dict[str, Any]) -> str:
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def _compute_bundle_sha256(file_entries: list[dict[str, Any]]) -> str:
    ordered = sorted(file_entries, key=lambda item: str(item.get("path", "")))
    payload = json.dumps(ordered, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return _sha256_bytes(payload)


def _manifest_relpath(release_id: str) -> str:
    return f"implementation/{release_id}-publication.json"


# -- containment & link rejection ----------------------------------------------------------------
def _has_control_or_nul(raw: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 or unicodedata.category(ch) == "Cc" for ch in raw)


def _has_unc_or_device_prefix(raw: str) -> bool:
    for variant in (raw, unicodedata.normalize("NFKC", raw)):
        s = variant.replace("\\", "/")
        if _EXTENDED_DRIVE_RE.match(s):
            continue
        if s.startswith(("//?/", "//./", "/??/", "//")) or s in ("//?", "//.", "/??"):
            return True
    return False


def _strip_extended_drive_prefix(raw: str) -> str:
    s = raw.replace("\\", "/")
    m = _EXTENDED_DRIVE_RE.match(s)
    return m.group(1) if m else raw


def _normalize_for_protected_check(cand: str) -> str:
    nfkc = unicodedata.normalize("NFKC", cand)
    s = _strip_extended_drive_prefix(nfkc).replace("\\", "/")
    while "//" in s:
        s = s.replace("//", "/")
    parts = [p.rstrip(". ") for p in s.split("/")]
    return "/".join(parts).lower()


def _has_traversal(raw: str) -> bool:
    if _has_control_or_nul(raw):
        return True
    parts = [p for p in re.split(r"[\\/]+", raw) if p != ""]
    return any(p == ".." or p.strip(" ") == ".." for p in parts)


def _is_reparse_or_symlink(path: Path) -> bool:
    reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    try:
        st = os.lstat(path)
    except OSError:
        st = None
    is_reparse = bool(
        st is not None
        and (stat.S_ISLNK(st.st_mode) or (getattr(st, "st_file_attributes", 0) & reparse_attr))
    )
    return is_reparse or os.path.islink(path)


def _reject_links(path: str | Path) -> Path:
    """Fail closed on symlinks and Windows junctions/reparse points on path and every ancestor."""
    p = Path(path)
    for ancestor in (p, *p.parents):
        if _is_reparse_or_symlink(ancestor):
            raise PublicationContainmentError(f"refusing symlink/junction path: {ancestor}")
    return p


def is_protected_path(path: str | Path) -> bool:
    """Return True if path touches UNC/device namespaces, OS roots, live site, or protected assets."""
    if path is None:
        return True
    raw_orig = str(path)
    if _has_control_or_nul(raw_orig):
        return True
    raw = raw_orig.strip()
    if not raw or _has_unc_or_device_prefix(raw):
        return True

    stripped_raw = _strip_extended_drive_prefix(raw)
    candidates: list[str] = [raw, stripped_raw]
    for probe in (raw, stripped_raw):
        try:
            candidates.append(os.path.abspath(probe))
        except (OSError, ValueError):
            return True
        try:
            resolved = Path(probe).resolve(strict=False)
            candidates.append(str(resolved))
            if resolved.parent == resolved:
                return True
        except (OSError, ValueError):
            return True

    for cand in candidates:
        if _has_control_or_nul(cand) or _has_unc_or_device_prefix(cand):
            return True
        norm = _normalize_for_protected_check(cand)
        if norm == "/" or _DRIVE_ROOT_RE.match(norm):
            return True
        for rx in _PROTECTED_REGEXES:
            if rx.search(norm):
                return True
    return False


def _has_git_ancestor(path: Path) -> Path | None:
    """Return the nearest ancestor (or path itself) containing a .git file or directory, if any."""
    for ancestor in (path, *path.parents):
        git_marker = ancestor / ".git"
        try:
            if git_marker.exists() or _is_reparse_or_symlink(git_marker):
                return ancestor
        except OSError:
            continue
    return None


def _validate_staging_dir(staging_dir: str | Path) -> Path:
    """Enforce strict containment on staging_dir: no links, traversal, UNC, git repos, or protected targets."""
    if not isinstance(staging_dir, (str, Path)):
        raise PublicationContainmentError("staging_dir must be a string or Path")
    raw_orig = str(staging_dir)
    if _has_control_or_nul(raw_orig):
        raise PublicationContainmentError(f"refusing NUL/control character in staging_dir: {raw_orig!r}")
    raw = raw_orig.strip()
    if not raw:
        raise PublicationContainmentError("staging_dir must not be empty")
    if _has_unc_or_device_prefix(raw):
        raise PublicationContainmentError(f"refusing UNC/device path for staging_dir: {raw!r}")
    if _has_traversal(raw):
        raise PublicationContainmentError(f"refusing path traversal in staging_dir: {raw!r}")
    if is_protected_path(raw):
        raise PublicationContainmentError(f"refusing protected path for staging_dir: {raw!r}")

    clean_raw = _strip_extended_drive_prefix(raw)
    if _has_traversal(clean_raw) or is_protected_path(clean_raw):
        raise PublicationContainmentError(f"refusing protected path for staging_dir: {raw!r}")

    p = _reject_links(Path(clean_raw))
    if p.exists() and not p.is_dir():
        raise PublicationContainmentError(f"staging_dir exists and is not a directory: {p}")
    resolved = p.resolve(strict=False)
    if _has_unc_or_device_prefix(str(resolved)) or is_protected_path(resolved):
        raise PublicationContainmentError(f"refusing protected resolved staging_dir: {resolved}")
    _reject_links(resolved)
    for check_path in (p, resolved):
        git_root = _has_git_ancestor(check_path)
        if git_root is not None:
            raise PublicationContainmentError(
                f"refusing to stage publication bundle inside a git repository/worktree: {git_root}"
            )
    return resolved


def _validate_release_id(release_id: Any) -> str:
    if not isinstance(release_id, str) or not release_id:
        raise PublicationContainmentError("release_id must be a non-empty string")
    if _has_control_or_nul(release_id) or ".." in release_id or "/" in release_id or "\\" in release_id:
        raise PublicationContainmentError(f"unsafe release_id {release_id!r}")
    if not _RELEASE_ID_RE.fullmatch(release_id):
        raise PublicationContainmentError(
            f"release_id {release_id!r} must match {_RELEASE_ID_RE.pattern}"
        )
    hits = scan_private_text(release_id, where="release_id")
    if hits:
        raise PublicationSanitizationError("private content in release_id: " + "; ".join(hits))
    return release_id


def _safe_child_path(root: Path, rel_path: str) -> Path:
    if not isinstance(rel_path, str) or not rel_path:
        raise PublicationContainmentError("relative path must be a non-empty string")
    if _has_control_or_nul(rel_path) or rel_path.startswith(("/", "\\")) or "\\" in rel_path:
        raise PublicationContainmentError(f"unsafe relative path {rel_path!r}")
    if re.match(r"^[A-Za-z]:", rel_path):
        raise PublicationContainmentError(f"drive-qualified relative path refused: {rel_path!r}")
    if ":" in rel_path:
        raise PublicationContainmentError(f"colon/ADS relative path refused: {rel_path!r}")
    parts = rel_path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise PublicationContainmentError(f"traversal/empty segment refused in {rel_path!r}")
    candidate = root.joinpath(*parts)
    _reject_links(candidate)
    resolved = candidate.resolve(strict=False)
    if not resolved.is_relative_to(root):
        raise PublicationContainmentError(f"path escapes staging_dir: {rel_path!r}")
    return resolved


# -- private-leak scanning (Spec v4 §10.4 rule 2) -----------------------------------------------
def _normalize_for_private_scan(text: str) -> str:
    """Normalize text for leak scanning: fold lookalikes, NFKC, strip Cf/Mn/Cc & invisible fillers."""
    # Fold lookalikes (including combining solidus overlays like \u0338) BEFORE stripping Mn/NFKC.
    folded = text.translate(_PRIVATE_LOOKALIKE_TRANS)
    nfkc = unicodedata.normalize("NFKC", folded)
    folded_post = nfkc.translate(_PRIVATE_LOOKALIKE_TRANS)
    return "".join(
        ch for ch in folded_post
        if ch not in _PRIVATE_ZERO_WIDTH_CHARS
        and unicodedata.category(ch) not in _PRIVATE_STRIP_CATEGORIES
    )


@functools.lru_cache(maxsize=16)
def _compile_local_private_patterns(
    word_entries: tuple[tuple[str, str], ...],
    path_entries: tuple[tuple[str, str], ...],
) -> tuple[tuple[re.Pattern[str], str], ...]:
    compiled: list[tuple[re.Pattern[str], str]] = []
    for label, lit in word_entries:
        compiled.append((
            re.compile(r"(?i)(?<![A-Za-z0-9])" + re.escape(lit) + r"(?![A-Za-z0-9])"),
            label,
        ))
    for label, lit in path_entries:
        compiled.append((re.compile(r"(?i)" + re.escape(lit)), label))
    return tuple(compiled)


def _local_private_literals() -> tuple[tuple[re.Pattern[str], str], ...]:
    """Dynamically collect local workstation username, hostname, and home-path patterns."""
    word_entries: list[tuple[str, str]] = []
    path_entries: list[tuple[str, str]] = []
    seen_words: set[tuple[str, str]] = set()
    seen_paths: set[tuple[str, str]] = set()

    def _add_word(raw_val: str | None, label: str) -> None:
        if not isinstance(raw_val, str):
            return
        lit = raw_val.strip().lower()
        if len(lit) < 3:
            return
        key = (label, lit)
        if key not in seen_words:
            seen_words.add(key)
            word_entries.append(key)

    def _add_path(raw_val: str | None, label: str) -> None:
        if not isinstance(raw_val, str):
            return
        cleaned = raw_val.strip()
        if len(cleaned) < 3:
            return
        for variant in (cleaned, cleaned.replace("\\", "/")):
            lit = variant.lower()
            key = (label, lit)
            if key not in seen_paths:
                seen_paths.add(key)
                path_entries.append(key)

    try:
        _add_word(getpass.getuser(), "local username")
    except Exception:
        pass
    for env_key in ("USERNAME", "USER"):
        _add_word(os.environ.get(env_key), "local username")

    try:
        host = socket.gethostname()
        _add_word(host, "local hostname")
        if isinstance(host, str) and "." in host:
            _add_word(host.split(".", 1)[0], "local hostname")
    except Exception:
        pass

    for env_key in ("USERPROFILE", "HOME"):
        _add_path(os.environ.get(env_key), "local home path")

    return _compile_local_private_patterns(tuple(word_entries), tuple(path_entries))


def _scan_text_with_patterns(
    text: str,
    *,
    where: str,
    local_patterns: tuple[tuple[re.Pattern[str], str], ...],
) -> list[str]:
    hits: list[str] = []
    norm = _normalize_for_private_scan(text)
    variants = (text,) if norm == text else (text, norm)
    for rx, label in (*_PRIVATE_TEXT_PATTERNS, *local_patterns):
        for candidate in variants:
            m = rx.search(candidate)
            if m:
                snippet = m.group(0)[:60]
                hits.append(f"{where}: {label} ({snippet!r})")
                break
    return hits


def scan_private_text(text: str, *, where: str = "$text") -> list[str]:
    """Scan raw and normalized text (such as serialized JSON) for private paths, identifiers, or secrets."""
    return _scan_text_with_patterns(text, where=where, local_patterns=_local_private_literals())


def _scan_data_with_patterns(
    obj: Any,
    *,
    where: str,
    local_patterns: tuple[tuple[re.Pattern[str], str], ...],
) -> list[str]:
    hits: list[str] = []
    if isinstance(obj, str):
        hits.extend(_scan_text_with_patterns(obj, where=where, local_patterns=local_patterns))
        norm = _normalize_for_private_scan(obj)
        if _BACKSLASH_RE.search(obj) or _BACKSLASH_RE.search(norm):
            hits.append(f"{where}: backslash path in {obj[:60]!r}")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            hits.extend(_scan_data_with_patterns(k, where=f"{where}.<key>", local_patterns=local_patterns))
            hits.extend(_scan_data_with_patterns(v, where=f"{where}.{k}", local_patterns=local_patterns))
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            hits.extend(_scan_data_with_patterns(item, where=f"{where}[{idx}]", local_patterns=local_patterns))
    return hits


def scan_private_data(obj: Any, *, where: str = "$") -> list[str]:
    """Recursively scan parsed JSON-like data for private paths, backslashes, identifiers, or secrets."""
    return _scan_data_with_patterns(obj, where=where, local_patterns=_local_private_literals())


# -- Spec v4 §10.4 export-rule validation & summary counts --------------------------------------
def _check_preserve_failures(
    projection: dict[str, Any],
    *,
    status_overrides: dict[str, Any] | None = None,
    slots_yaml: str | Path | None = None,
) -> list[str]:
    """Enforce §10.4 rule 6: all expected rows across all 7 status sections and all failure states stay intact."""
    errors: list[str] = []
    catalog = pp.load_slots_catalog(slots_yaml)
    status = projection.get("status")
    if not isinstance(status, dict):
        return ["status missing or not an object"]

    expected_lists = {
        "capabilities": [r["id"] for r in catalog["capabilities"]],
        "system_areas": [r["id"] for r in catalog["system_areas"]],
        "recipe_templates": [r["id"] for r in catalog["recipe_templates"]],
        "milestones": list(pp.MILESTONES),
        "gaps": list(pp.GAPS),
        "device_roles": list(pp.DEVICE_ROLES),
    }
    by_id: dict[str, tuple[str, dict[str, Any]]] = {}
    for section, want_ids in expected_lists.items():
        rows = status.get(section)
        if not isinstance(rows, list):
            errors.append(f"preserve_failures: status.{section} must be a list")
            continue
        got_ids = [r.get("id") for r in rows if isinstance(r, dict)]
        if got_ids != want_ids:
            missing = [rid for rid in want_ids if rid not in got_ids]
            errors.append(
                f"preserve_failures: status.{section} rows altered or stripped (missing={missing[:5]})"
            )
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get("id"), str):
                by_id[row["id"]] = (section, row)

    raw_profiles = status.get("profiles")
    if not isinstance(raw_profiles, list):
        errors.append("preserve_failures: status.profiles must be a list")
        profile_map: dict[str, dict[str, dict[str, Any]]] = {}
    else:
        got_profs = [p.get("id") for p in raw_profiles if isinstance(p, dict)]
        if got_profs != list(pp.PROFILES):
            errors.append(f"preserve_failures: status.profiles must be {list(pp.PROFILES)}, got {got_profs}")
        profile_map = {}
        for prof in raw_profiles:
            if not isinstance(prof, dict) or not isinstance(prof.get("id"), str):
                continue
            panels = prof.get("edition_panels")
            if not isinstance(panels, list):
                errors.append(f"preserve_failures: status.profiles.{prof['id']}.edition_panels must be a list")
                continue
            got_eds = [p.get("edition") for p in panels if isinstance(p, dict)]
            if got_eds != list(pp.VALID_EDITIONS):
                errors.append(
                    f"preserve_failures: status.profiles.{prof['id']} editions stripped/reordered ({got_eds})"
                )
            profile_map[prof["id"]] = {
                p["edition"]: p for p in panels if isinstance(p, dict) and isinstance(p.get("edition"), str)
            }

    if isinstance(status_overrides, dict):
        for rid, ov in status_overrides.items():
            if not isinstance(ov, dict):
                continue
            if rid in by_id:
                section, row = by_id[rid]
                field = pp._SECTION_FIELD[section]
                want_val = ov.get(field)
                failure_set = FAILURE_GAP_DISPOSITIONS if field == "disposition" else FAILURE_READINESS_VALUES
                if want_val in failure_set and row.get(field) != want_val:
                    errors.append(
                        f"preserve_failures: failure row {rid} ({want_val}) was not preserved "
                        f"(got {row.get(field)!r})"
                    )
            elif rid in profile_map and isinstance(ov.get("edition_panels"), dict):
                for ed, pov in ov["edition_panels"].items():
                    if not isinstance(pov, dict):
                        continue
                    want_val = pov.get("state")
                    if want_val in FAILURE_READINESS_VALUES:
                        actual = profile_map[rid].get(ed, {}).get("state")
                        if actual != want_val:
                            errors.append(
                                f"preserve_failures: failure panel {rid}/{ed} ({want_val}) was not preserved "
                                f"(got {actual!r})"
                            )
    return errors


def _check_unrun_and_evidence_rules(projection: dict[str, Any]) -> list[str]:
    """Enforce §10.4 rules 3 & 4 explicitly: unrun rows stay UNKNOWN; non-UNKNOWN carry valid evidence."""
    errors: list[str] = []
    status = projection.get("status")
    if not isinstance(status, dict):
        return ["status missing"]

    def _check_row(row: Any, field: str, where: str) -> None:
        if not isinstance(row, dict):
            errors.append(f"{where}: row must be an object")
            return
        val = row.get(field)
        if not isinstance(val, str):
            errors.append(f"{where}: {field} must be a string enum, not {type(val).__name__} ({val!r})")
            return
        ev = row.get("evidence")
        if not isinstance(ev, list):
            errors.append(f"{where}: evidence must be a list")
            return
        unknown_val = "unknown" if field == "disposition" else "UNKNOWN"
        if not ev:
            if val != unknown_val:
                errors.append(f"{where}: unrun row with empty evidence must stay {unknown_val!r}, got {val!r}")
            if row.get("scope") is not None:
                errors.append(f"{where}: unrun {unknown_val} row must have scope=null")
            if row.get("as_of") is not None:
                errors.append(f"{where}: unrun {unknown_val} row must have as_of=null")

    for section, field in pp._SECTION_FIELD.items():
        rows = status.get(section)
        if isinstance(rows, list):
            for row in rows:
                rid = row.get("id") if isinstance(row, dict) else "?"
                _check_row(row, field, f"status.{section}.{rid}")
    profiles = status.get("profiles")
    if isinstance(profiles, list):
        for prof in profiles:
            if not isinstance(prof, dict):
                continue
            panels = prof.get("edition_panels")
            if isinstance(panels, list):
                for panel in panels:
                    ed = panel.get("edition") if isinstance(panel, dict) else "?"
                    _check_row(panel, "state", f"status.profiles.{prof.get('id')}/{ed}")
    return errors


def _check_metadata_field_charset(val: Any, *, field_name: str, where: str) -> str | None:
    """Enforce strict printable ASCII allowlist (zero '/', '\\', ':', '=', control, or non-ASCII)."""
    if not isinstance(val, str):
        return f"rule 2 (metadata charset): {where}.{field_name} must be a string"
    if not val.strip():
        return f"rule 2 (metadata charset): {where}.{field_name} must not be empty"
    if any(not (0x20 <= ord(ch) <= 0x7E) for ch in val):
        return (
            f"rule 2 (metadata charset): {where}.{field_name} contains non-ASCII or control "
            f"characters ({val[:60]!r})"
        )
    if "/" in val or "\\" in val:
        return (
            f"rule 2 (metadata charset): {where}.{field_name} must not contain '/' or '\\\\' "
            f"({val[:60]!r})"
        )
    if not _SAFE_METADATA_RE.fullmatch(val):
        return (
            f"rule 2 (metadata charset): {where}.{field_name} contains disallowed characters "
            f"({val[:60]!r})"
        )
    return None


def _check_metadata_charset_rules(projection: dict[str, Any]) -> list[str]:
    """Enforce strict printable ASCII charset on free-text metadata fields (scope, note_id, verifier)."""
    errors: list[str] = []
    status = projection.get("status")
    if not isinstance(status, dict):
        return errors

    def _check_row(row: Any, where: str) -> None:
        if not isinstance(row, dict):
            return
        scope = row.get("scope")
        if scope is not None:
            err = _check_metadata_field_charset(scope, field_name="scope", where=where)
            if err:
                errors.append(err)
        if "verifier" in row and row.get("verifier") is not None:
            err = _check_metadata_field_charset(row["verifier"], field_name="verifier", where=where)
            if err:
                errors.append(err)
        ev = row.get("evidence")
        if isinstance(ev, list):
            for idx, entry in enumerate(ev):
                if not isinstance(entry, dict):
                    continue
                ev_where = f"{where}.evidence[{idx}]"
                if "note_id" in entry and entry.get("note_id") is not None:
                    err = _check_metadata_field_charset(
                        entry["note_id"], field_name="note_id", where=ev_where
                    )
                    if err:
                        errors.append(err)
                manifest = entry.get("manifest")
                if isinstance(manifest, str):
                    if (
                        any(not (0x20 <= ord(ch) <= 0x7E) for ch in manifest)
                        or "\\" in manifest
                        or ":" in manifest
                        or ".." in manifest
                        or "//" in manifest
                        or not _SAFE_EVIDENCE_MANIFEST_RE.fullmatch(manifest)
                    ):
                        errors.append(
                            f"rule 2 (metadata charset): {ev_where}.manifest contains disallowed "
                            f"characters ({manifest[:60]!r})"
                        )

    for section in pp._SECTION_FIELD:
        rows = status.get(section)
        if isinstance(rows, list):
            for row in rows:
                rid = row.get("id") if isinstance(row, dict) else "?"
                _check_row(row, f"status.{section}.{rid}")
    profiles = status.get("profiles")
    if isinstance(profiles, list):
        for prof in profiles:
            if not isinstance(prof, dict):
                continue
            panels = prof.get("edition_panels")
            if isinstance(panels, list):
                for panel in panels:
                    ed = panel.get("edition") if isinstance(panel, dict) else "?"
                    _check_row(panel, f"status.profiles.{prof.get('id')}/{ed}")
    return errors


def validate_projection_export_rules(
    projection: dict[str, Any],
    *,
    evidence_index: dict[str, str] | None = None,
    status_overrides: dict[str, Any] | None = None,
    slots_yaml: str | Path | None = None,
) -> dict[str, Any]:
    """Validate CURRENT_PROJECTION.json against pantheon_projection + all Spec v4 §10.4 export rules."""
    errors: list[str] = []
    if not isinstance(projection, dict):
        return {"ok": False, "errors": ["projection must be a JSON object"]}

    # Rule 1: query-only projection shape (refuse hand-edited or extra top-level keys)
    extra_keys = sorted(set(projection) - EXPECTED_PROJECTION_KEYS)
    missing_keys = sorted(EXPECTED_PROJECTION_KEYS - set(projection))
    if extra_keys:
        errors.append(f"rule 1: unknown/hand-edited top-level keys refused: {extra_keys}")
    if missing_keys:
        errors.append(f"rule 1: missing required top-level keys: {missing_keys}")
    if projection.get("generated_by") not in ALLOWED_GENERATED_BY:
        errors.append(f"rule 1: generated_by {projection.get('generated_by')!r} must be query-generated")
    if projection.get("handsfree_level") != HANDSFREE_LEVEL:
        errors.append(f"rule 1: handsfree_level must be {HANDSFREE_LEVEL!r}")
    if projection.get("data_class_max") != DATA_CLASS_MAX:
        errors.append(f"rule 1: data_class_max must be {DATA_CLASS_MAX!r}")

    # Core pantheon_projection validation (schema, spec, enums, private scan, zero pack names, evidence)
    pp_res = pp.validate_projection(projection, evidence_index=evidence_index, slots_path=slots_yaml)
    if not pp_res["ok"]:
        errors.extend(pp_res["errors"])

    # Rule 2: strict printable ASCII metadata charset + private-leak scan on data and serialized JSON
    errors.extend(_check_metadata_charset_rules(projection))
    errors.extend(scan_private_data(projection, where="$projection"))
    try:
        errors.extend(scan_private_text(_serialize_json(projection), where="$projection_json"))
    except (TypeError, ValueError) as exc:
        errors.append(f"projection is not JSON-serializable: {exc}")

    # Rules 3 & 4: unrun stay UNKNOWN; non-UNKNOWN carry valid evidence, scope, as_of
    errors.extend(_check_unrun_and_evidence_rules(projection))

    # Rule 6: failures/withdrawn/inconclusive rows never stripped
    errors.extend(
        _check_preserve_failures(projection, status_overrides=status_overrides, slots_yaml=slots_yaml)
    )

    return {"ok": not errors, "errors": errors}


def _compute_summary_counts(projection: dict[str, Any]) -> dict[str, Any]:
    """Compute deterministic summary counts across all 7 status sections of CURRENT_PROJECTION.json."""
    status = projection["status"]
    total_rows = 0
    unknown_rows = 0
    evidenced_rows = 0
    failure_rows = 0
    by_section: dict[str, dict[str, Any]] = {}

    def _tally(section_key: str, rows: list[dict[str, Any]], field: str) -> None:
        nonlocal total_rows, unknown_rows, evidenced_rows, failure_rows
        counts: dict[str, int] = {}
        unknown_val = "unknown" if field == "disposition" else "UNKNOWN"
        failure_set = FAILURE_GAP_DISPOSITIONS if field == "disposition" else FAILURE_READINESS_VALUES
        for row in rows:
            val = row[field]
            counts[val] = counts.get(val, 0) + 1
            total_rows += 1
            if val == unknown_val:
                unknown_rows += 1
            else:
                evidenced_rows += 1
            if val in failure_set:
                failure_rows += 1
        by_section[section_key] = {
            "total": len(rows),
            "by_value": {k: counts[k] for k in sorted(counts)},
        }

    for section, field in (
        ("capabilities", "readiness"),
        ("system_areas", "readiness"),
        ("recipe_templates", "readiness"),
        ("milestones", "state"),
        ("gaps", "disposition"),
        ("device_roles", "state"),
    ):
        _tally(section, status[section], field)

    panels = [panel for prof in status["profiles"] for panel in prof["edition_panels"]]
    _tally("profile_edition_panels", panels, "state")

    return {
        "total_rows": total_rows,
        "unknown_rows": unknown_rows,
        "evidenced_rows": evidenced_rows,
        "failure_rows": failure_rows,
        "by_section": by_section,
    }


# -- public API ----------------------------------------------------------------------------------
def build_publication_bundle(
    *,
    status_overrides: dict[str, Any] | None = None,
    evidence_index: dict[str, str] | None = None,
    source_head: str | None = None,
    release_id: str = "focus12-dev",
    as_of: str | None = None,
    slots_yaml: str | Path | None = None,
) -> dict[str, Any]:
    """Build the complete Spec v4 §10.2-§10.4 sanitized publication bundle in memory.

    Fail-closed on any private leak (``PublicationSanitizationError``), invalid release_id
    (``PublicationContainmentError``), or projection/export-rule violation
    (``PublicationValidationError``). Never touches network or filesystem.
    """
    rid = _validate_release_id(release_id)

    # Pre-scan all caller inputs for private leaks (Rule 2 -> PublicationSanitizationError).
    pre_hits: list[str] = []
    if status_overrides is not None:
        pre_hits.extend(scan_private_data(status_overrides, where="$status_overrides"))
    if evidence_index is not None:
        pre_hits.extend(scan_private_data(evidence_index, where="$evidence_index"))
    if source_head is not None:
        pre_hits.extend(scan_private_data(source_head, where="$source_head"))
    if as_of is not None:
        pre_hits.extend(scan_private_data(as_of, where="$as_of"))
    if pre_hits:
        raise PublicationSanitizationError("private content refused: " + "; ".join(pre_hits))

    try:
        projection = pp.build_current_projection(
            as_of=as_of,
            source_head=source_head,
            status_overrides=status_overrides,
            evidence_index=evidence_index,
            slots_path=slots_yaml,
        )
    except ValueError as exc:
        msg = str(exc)
        if "private" in msg.lower():
            raise PublicationSanitizationError(msg) from exc
        raise PublicationValidationError(msg) from exc

    # Verify via pantheon_projection.validate_projection + all 7 §10.4 rules.
    export_check = validate_projection_export_rules(
        projection,
        evidence_index=evidence_index,
        status_overrides=status_overrides,
        slots_yaml=slots_yaml,
    )
    if not export_check["ok"]:
        if any("rule 2" in err or "private" in err.lower() for err in export_check["errors"]):
            raise PublicationSanitizationError(
                "projection failed §10.4 sanitization rules: " + "; ".join(export_check["errors"])
            )
        raise PublicationValidationError(
            "projection failed §10.4 export rules: " + "; ".join(export_check["errors"])
        )

    resolved_as_of = projection["as_of"]
    projection_text = _serialize_json(projection)
    projection_bytes = projection_text.encode("utf-8")
    projection_sha256 = _sha256_bytes(projection_bytes)

    status_doc: dict[str, Any] = {
        "schema_version": STATUS_SCHEMA_VERSION,
        "as_of": resolved_as_of,
        "release_id": rid,
        "projection_path": PROJECTION_RELPATH,
        "projection_sha256": projection_sha256,
        "summary_counts": _compute_summary_counts(projection),
    }
    status_text = _serialize_json(status_doc)
    status_bytes = status_text.encode("utf-8")
    status_sha256 = _sha256_bytes(status_bytes)

    release_doc: dict[str, Any] = {
        "schema": RELEASE_SCHEMA,
        "release_id": rid,
        "source_head": source_head,
        "level_a_status": "verified_offline",
        "level_b_status": "deferred",
        "as_of": resolved_as_of,
    }
    release_text = _serialize_json(release_doc)
    release_bytes = release_text.encode("utf-8")
    release_sha256 = _sha256_bytes(release_bytes)

    exported_content: list[tuple[str, str, bytes, str]] = sorted(
        [
            (PROJECTION_RELPATH, projection_text, projection_bytes, projection_sha256),
            (STATUS_RELPATH, status_text, status_bytes, status_sha256),
            (RELEASE_RELPATH, release_text, release_bytes, release_sha256),
        ],
        key=lambda item: item[0],
    )
    file_entries = [
        {"path": rel, "bytes": len(raw), "sha256": digest}
        for rel, _text, raw, digest in exported_content
    ]
    bundle_sha256 = _compute_bundle_sha256(file_entries)

    publication_doc: dict[str, Any] = {
        "schema": PUBLICATION_SCHEMA,
        "release_id": rid,
        "as_of": resolved_as_of,
        "source_head": source_head,
        "handsfree_level": HANDSFREE_LEVEL,
        "data_class_max": DATA_CLASS_MAX,
        "files": file_entries,
        "bundle_sha256": bundle_sha256,
    }
    manifest_path = _manifest_relpath(rid)
    manifest_text = _serialize_json(publication_doc)
    manifest_bytes = manifest_text.encode("utf-8")
    manifest_sha256 = _sha256_bytes(manifest_bytes)

    all_serialized: dict[str, str] = {
        PROJECTION_RELPATH: projection_text,
        STATUS_RELPATH: status_text,
        RELEASE_RELPATH: release_text,
        manifest_path: manifest_text,
    }

    # Final full-bundle private-leak scan across EVERY exported JSON text (Rule 2).
    leak_hits: list[str] = []
    for rel, text in sorted(all_serialized.items()):
        leak_hits.extend(scan_private_text(text, where=rel))
    for label, doc in (
        (PROJECTION_RELPATH, projection),
        (STATUS_RELPATH, status_doc),
        (RELEASE_RELPATH, release_doc),
        (manifest_path, publication_doc),
    ):
        leak_hits.extend(scan_private_data(doc, where=label))
    if leak_hits:
        raise PublicationSanitizationError(
            "exported JSON failed private-leak scan: " + "; ".join(leak_hits)
        )

    digests = {
        PROJECTION_RELPATH: {"bytes": len(projection_bytes), "sha256": projection_sha256},
        STATUS_RELPATH: {"bytes": len(status_bytes), "sha256": status_sha256},
        RELEASE_RELPATH: {"bytes": len(release_bytes), "sha256": release_sha256},
        manifest_path: {"bytes": len(manifest_bytes), "sha256": manifest_sha256},
    }

    return {
        "release_id": rid,
        "as_of": resolved_as_of,
        "source_head": source_head,
        "handsfree_level": HANDSFREE_LEVEL,
        "data_class_max": DATA_CLASS_MAX,
        "projection": projection,
        "status": status_doc,
        "release": release_doc,
        "publication": publication_doc,
        "bundle_sha256": bundle_sha256,
        "manifest_path": manifest_path,
        "manifest_sha256": manifest_sha256,
        "files": all_serialized,
        "digests": digests,
    }


def _atomic_write_bytes(target: Path, data: bytes, *, root: Path) -> None:
    """Atomically write bytes to target inside root via temp file + os.replace, refusing links."""
    _reject_links(target)
    if target.exists() and target.is_dir():
        raise PublicationContainmentError(f"target file path is a directory: {target}")
    resolved = target.resolve(strict=False)
    if not resolved.is_relative_to(root):
        raise PublicationContainmentError(f"target escapes staging_dir: {target}")
    parent = target.parent
    _reject_links(parent)
    parent.mkdir(parents=True, exist_ok=True)
    _reject_links(parent)

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=str(parent),
            prefix=".tmp-pub-",
            suffix=".json",
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        _reject_links(target)
        os.replace(str(tmp_path), str(target))
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def stage_publication_bundle(staging_dir: str | Path, **kwargs: Any) -> dict[str, Any]:
    """Build and atomically stage the sanitized publication bundle strictly inside staging_dir.

    Refuses symlinks/junctions, traversal, and protected paths. Never contacts any network or
    pushes to git. Independently verifies every written file SHA-256 against the publication manifest.
    """
    staging_root = _validate_staging_dir(staging_dir)
    bundle = build_publication_bundle(**kwargs)

    # Create staging_root and subdirs with link rejection on every step.
    _reject_links(staging_root)
    staging_root.mkdir(parents=True, exist_ok=True)
    _reject_links(staging_root)
    for subdir in ("hive", "implementation"):
        sub = staging_root / subdir
        _reject_links(sub)
        sub.mkdir(parents=True, exist_ok=True)
        _reject_links(sub)

    written_targets: list[tuple[str, Path, str]] = []
    # Stage content files first, then the publication manifest atomically last.
    ordered_relpaths = [
        PROJECTION_RELPATH,
        STATUS_RELPATH,
        RELEASE_RELPATH,
        bundle["manifest_path"],
    ]
    for rel_path in ordered_relpaths:
        target = _safe_child_path(staging_root, rel_path)
        raw = bundle["files"][rel_path].encode("utf-8")
        _atomic_write_bytes(target, raw, root=staging_root)
        written_targets.append((rel_path, target, bundle["digests"][rel_path]["sha256"]))

    # Remove any superseded publication manifest from an earlier release_id in implementation/
    # (refusing symlinks/junctions) so the staged directory contains only the active 4-file bundle.
    impl_dir = staging_root / "implementation"
    _reject_links(impl_dir)
    active_manifest_name = Path(bundle["manifest_path"]).name
    for prior in sorted(impl_dir.iterdir()):
        if prior.name == active_manifest_name:
            continue
        if prior.name.endswith("-publication.json"):
            _reject_links(prior)
            if prior.is_file():
                prior.unlink()

    # Verify every written file on disk matches expected digest and passes independent verification.
    for rel_path, target, expected_sha in written_targets:
        _reject_links(target)
        actual_bytes = target.read_bytes()
        actual_sha = _sha256_bytes(actual_bytes)
        if actual_sha != expected_sha:
            raise PublicationValidationError(
                f"staged file digest mismatch for {rel_path}: expected {expected_sha}, got {actual_sha}"
            )

    verify_res = verify_staged_bundle(
        staging_root,
        bundle["release_id"],
        evidence_index=kwargs.get("evidence_index"),
        status_overrides=kwargs.get("status_overrides"),
        expected_bundle_sha256=bundle["bundle_sha256"],
        slots_yaml=kwargs.get("slots_yaml"),
    )
    if not verify_res["ok"]:
        raise PublicationValidationError(
            "post-stage verification failed: " + "; ".join(verify_res["errors"])
        )

    files_report = [
        {
            "path": rel_path,
            "bytes": bundle["digests"][rel_path]["bytes"],
            "sha256": bundle["digests"][rel_path]["sha256"],
        }
        for rel_path in sorted(bundle["files"])
    ]

    return {
        "ok": True,
        "staged_dir": str(staging_root),
        "release_id": bundle["release_id"],
        "manifest_path": bundle["manifest_path"],
        "manifest_sha256": bundle["manifest_sha256"],
        "bundle_sha256": bundle["bundle_sha256"],
        "files": files_report,
    }


def _walk_staged_files(staging_root: Path) -> tuple[set[str], list[str]]:
    """Recursively collect relative POSIX file paths under staging_root, refusing any symlink/junction."""
    found_files: set[str] = set()
    walk_errors: list[str] = []

    def _visit(current_dir: Path) -> None:
        if _is_reparse_or_symlink(current_dir):
            walk_errors.append(f"refusing symlink/junction directory inside staging_dir: {current_dir}")
            return
        try:
            entries = sorted(os.scandir(current_dir), key=lambda e: e.name)
        except OSError as exc:
            walk_errors.append(f"cannot scan directory {current_dir}: {exc}")
            return
        for entry in entries:
            if ":" in entry.name:
                walk_errors.append(f"refusing ADS/colon filename inside staging_dir: {entry.name!r}")
                continue
            child = Path(entry.path)
            if _is_reparse_or_symlink(child):
                rel_link = child.relative_to(staging_root).as_posix()
                walk_errors.append(f"refusing symlink/junction inside staging_dir: {rel_link}")
                continue
            try:
                st = os.lstat(child)
            except OSError as exc:
                walk_errors.append(f"cannot stat {child}: {exc}")
                continue
            if stat.S_ISDIR(st.st_mode):
                _visit(child)
            else:
                found_files.add(child.relative_to(staging_root).as_posix())

    _visit(staging_root)
    return found_files, walk_errors


def verify_staged_bundle(
    staging_dir: str | Path,
    release_id: str,
    *,
    evidence_index: dict[str, str] | None = None,
    status_overrides: dict[str, Any] | None = None,
    expected_bundle_sha256: str | None = None,
    slots_yaml: str | Path | None = None,
) -> dict[str, Any]:
    """Independently reload staged files from disk, verify digests, stray files, projection rules, and leak scans."""
    errors: list[str] = []
    verified_files = 0
    anchored = bool(expected_bundle_sha256 is not None)

    try:
        staging_root = _validate_staging_dir(staging_dir)
        rid = _validate_release_id(release_id)
    except PublicationError as exc:
        return {"ok": False, "errors": [str(exc)], "verified_files": 0, "anchored": anchored}

    if not staging_root.is_dir():
        return {
            "ok": False,
            "errors": [f"staging_dir does not exist or is not a directory: {staging_root}"],
            "verified_files": 0,
            "anchored": anchored,
        }

    manifest_rel = _manifest_relpath(rid)
    try:
        manifest_path = _safe_child_path(staging_root, manifest_rel)
    except PublicationContainmentError as exc:
        return {"ok": False, "errors": [str(exc)], "verified_files": 0, "anchored": anchored}

    if not manifest_path.is_file():
        return {
            "ok": False,
            "errors": [f"missing publication manifest: {manifest_rel}"],
            "verified_files": 0,
            "anchored": anchored,
        }

    if ":" in manifest_path.name:
        return {
            "ok": False,
            "errors": [f"{manifest_rel}: refusing ADS/colon filename"],
            "verified_files": 0,
            "anchored": anchored,
        }

    try:
        manifest_st = os.lstat(manifest_path)
    except OSError as exc:
        return {
            "ok": False,
            "errors": [f"cannot stat manifest {manifest_rel}: {exc}"],
            "verified_files": 0,
            "anchored": anchored,
        }
    if not stat.S_ISREG(manifest_st.st_mode):
        return {
            "ok": False,
            "errors": [f"{manifest_rel}: publication manifest is not a regular file"],
            "verified_files": 0,
            "anchored": anchored,
        }
    if manifest_st.st_nlink != 1:
        errors.append(
            f"{manifest_rel}: refusing hardlinked file (st_nlink={manifest_st.st_nlink})"
        )

    # Walk staging_root recursively (refusing links/junctions) and reject any stray unmanifested files.
    expected_disk_files = REQUIRED_EXPORT_PATHS | {manifest_rel}
    disk_files, walk_errors = _walk_staged_files(staging_root)
    errors.extend(walk_errors)
    stray_files = sorted(disk_files - expected_disk_files)
    if stray_files:
        errors.append(f"stray unmanifested files found in staging_dir: {stray_files}")

    if evidence_index is not None and not isinstance(evidence_index, dict):
        errors.append("evidence_index must be a dict mapping manifest path to sha256")
        evidence_index = None
    if status_overrides is not None and not isinstance(status_overrides, dict):
        errors.append("status_overrides must be a dict")
        status_overrides = None

    try:
        manifest_raw = manifest_path.read_bytes()
        manifest_text = manifest_raw.decode("utf-8")
        manifest_sha256 = _sha256_bytes(manifest_raw)
    except (OSError, UnicodeDecodeError) as exc:
        return {
            "ok": False,
            "errors": [f"cannot read manifest {manifest_rel}: {exc}"],
            "verified_files": 0,
            "anchored": anchored,
        }

    errors.extend(scan_private_text(manifest_text, where=manifest_rel))
    try:
        manifest = json.loads(manifest_text)
    except json.JSONDecodeError as exc:
        return {
            "ok": False,
            "errors": [f"invalid JSON in {manifest_rel}: {exc}"],
            "verified_files": 0,
            "anchored": anchored,
        }

    if not isinstance(manifest, dict):
        return {
            "ok": False,
            "errors": [f"{manifest_rel} must be a JSON object"],
            "verified_files": 0,
            "anchored": anchored,
        }

    errors.extend(scan_private_data(manifest, where=manifest_rel))

    extra_m_keys = sorted(set(manifest) - EXPECTED_PUBLICATION_KEYS)
    missing_m_keys = sorted(EXPECTED_PUBLICATION_KEYS - set(manifest))
    if extra_m_keys:
        errors.append(f"{manifest_rel}: unknown/hand-edited top-level keys: {extra_m_keys}")
    if missing_m_keys:
        errors.append(f"{manifest_rel}: missing required top-level keys: {missing_m_keys}")
    if manifest.get("schema") != PUBLICATION_SCHEMA:
        errors.append(f"{manifest_rel}: schema must be {PUBLICATION_SCHEMA!r}")
    if manifest.get("release_id") != rid:
        errors.append(f"{manifest_rel}: release_id mismatch ({manifest.get('release_id')!r} != {rid!r})")
    if manifest.get("handsfree_level") != HANDSFREE_LEVEL:
        errors.append(f"{manifest_rel}: handsfree_level must be {HANDSFREE_LEVEL!r}")
    if manifest.get("data_class_max") != DATA_CLASS_MAX:
        errors.append(f"{manifest_rel}: data_class_max must be {DATA_CLASS_MAX!r}")

    entries = manifest.get("files")
    if not isinstance(entries, list) or not entries:
        errors.append(f"{manifest_rel}: files must be a non-empty list")
        entries = []

    seen_paths: set[str] = set()
    parsed_docs: dict[str, dict[str, Any]] = {}
    actual_digests: dict[str, str] = {}

    for idx, entry in enumerate(entries):
        where = f"{manifest_rel}.files[{idx}]"
        if not isinstance(entry, dict) or set(entry) != {"path", "bytes", "sha256"}:
            errors.append(f"{where}: entry must have exact keys ['bytes', 'path', 'sha256']")
            continue
        rel = entry["path"]
        want_bytes = entry["bytes"]
        want_sha = entry["sha256"]
        if not isinstance(rel, str) or not rel:
            errors.append(f"{where}: path must be a non-empty string")
            continue
        if rel in seen_paths:
            errors.append(f"{where}: duplicate path {rel!r}")
            continue
        seen_paths.add(rel)
        if not isinstance(want_bytes, int) or isinstance(want_bytes, bool) or want_bytes < 0:
            errors.append(f"{where}: bytes must be a non-negative int")
            continue
        if not isinstance(want_sha, str) or not _SHA256_RE.fullmatch(want_sha):
            errors.append(f"{where}: sha256 must be 64 lowercase hex")
            continue

        try:
            file_path = _safe_child_path(staging_root, rel)
        except PublicationContainmentError as exc:
            errors.append(f"{where}: {exc}")
            continue

        if not file_path.is_file():
            errors.append(f"{where}: staged file missing: {rel}")
            continue
        if ":" in file_path.name:
            errors.append(f"{rel}: refusing ADS/colon filename")
            continue
        try:
            file_st = os.lstat(file_path)
        except OSError as exc:
            errors.append(f"{where}: cannot stat {rel}: {exc}")
            continue
        if not stat.S_ISREG(file_st.st_mode):
            errors.append(f"{where}: staged file is not a regular file: {rel}")
            continue
        if file_st.st_nlink != 1:
            errors.append(f"{rel}: refusing hardlinked file (st_nlink={file_st.st_nlink})")
            continue

        try:
            raw = file_path.read_bytes()
            text = raw.decode("utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"{where}: cannot read {rel}: {exc}")
            continue

        actual_sha = _sha256_bytes(raw)
        actual_digests[rel] = actual_sha
        file_ok = True
        if len(raw) != want_bytes:
            errors.append(f"{rel}: byte size mismatch (expected {want_bytes}, got {len(raw)})")
            file_ok = False
        if actual_sha != want_sha:
            errors.append(f"{rel}: sha256 mismatch (expected {want_sha}, got {actual_sha})")
            file_ok = False

        text_leaks = scan_private_text(text, where=rel)
        if text_leaks:
            errors.extend(text_leaks)
            file_ok = False

        try:
            doc = json.loads(text)
        except json.JSONDecodeError as exc:
            errors.append(f"{rel}: invalid JSON: {exc}")
            continue

        if not isinstance(doc, dict):
            errors.append(f"{rel}: JSON root must be an object")
            continue

        data_leaks = scan_private_data(doc, where=rel)
        if data_leaks:
            errors.extend(data_leaks)
            file_ok = False

        parsed_docs[rel] = doc
        if file_ok:
            verified_files += 1

    # Verify exact required exported file set (no missing required files, no stray manifest entries)
    if seen_paths != REQUIRED_EXPORT_PATHS:
        missing_req = sorted(REQUIRED_EXPORT_PATHS - seen_paths)
        extra_req = sorted(seen_paths - REQUIRED_EXPORT_PATHS)
        if missing_req:
            errors.append(f"{manifest_rel}: missing required exported files: {missing_req}")
        if extra_req:
            errors.append(f"{manifest_rel}: unexpected exported files listed: {extra_req}")

    # Verify bundle_sha256 (and optional caller-supplied digest anchor)
    computed_bundle_sha: str | None = None
    if entries and all(isinstance(e, dict) and set(e) == {"path", "bytes", "sha256"} for e in entries):
        computed_bundle_sha = _compute_bundle_sha256(entries)
        if manifest.get("bundle_sha256") != computed_bundle_sha:
            errors.append(
                f"{manifest_rel}: bundle_sha256 mismatch "
                f"(expected {computed_bundle_sha}, got {manifest.get('bundle_sha256')!r})"
            )
    else:
        errors.append(f"{manifest_rel}: cannot verify bundle_sha256 due to malformed files list")

    if expected_bundle_sha256 is not None:
        if not isinstance(expected_bundle_sha256, str) or not _SHA256_RE.fullmatch(expected_bundle_sha256):
            errors.append(
                f"expected_bundle_sha256 must be 64 lowercase hex, got {expected_bundle_sha256!r}"
            )
        elif computed_bundle_sha is None:
            errors.append(
                f"{manifest_rel}: cannot match expected_bundle_sha256 {expected_bundle_sha256} "
                "due to malformed files list"
            )
        elif computed_bundle_sha != expected_bundle_sha256:
            errors.append(
                f"{manifest_rel}: expected_bundle_sha256 mismatch "
                f"(expected {expected_bundle_sha256}, got {computed_bundle_sha})"
            )

    # Validate CURRENT_PROJECTION.json
    proj_doc = parsed_docs.get(PROJECTION_RELPATH)
    proj_valid = False
    if proj_doc is not None:
        proj_res = validate_projection_export_rules(
            proj_doc,
            evidence_index=evidence_index,
            status_overrides=status_overrides,
            slots_yaml=slots_yaml,
        )
        if proj_res["ok"]:
            proj_valid = True
        else:
            errors.extend(f"{PROJECTION_RELPATH}: {err}" for err in proj_res["errors"])

    # Validate CURRENT_STATUS.json
    status_doc = parsed_docs.get(STATUS_RELPATH)
    if status_doc is not None:
        extra_s = sorted(set(status_doc) - EXPECTED_STATUS_KEYS)
        missing_s = sorted(EXPECTED_STATUS_KEYS - set(status_doc))
        if extra_s:
            errors.append(f"{STATUS_RELPATH}: unknown/hand-edited top-level keys: {extra_s}")
        if missing_s:
            errors.append(f"{STATUS_RELPATH}: missing required top-level keys: {missing_s}")
        if status_doc.get("schema_version") != STATUS_SCHEMA_VERSION:
            errors.append(f"{STATUS_RELPATH}: schema_version must be {STATUS_SCHEMA_VERSION}")
        if status_doc.get("release_id") != rid:
            errors.append(f"{STATUS_RELPATH}: release_id mismatch")
        if status_doc.get("projection_path") != PROJECTION_RELPATH:
            errors.append(f"{STATUS_RELPATH}: projection_path must be {PROJECTION_RELPATH!r}")
        if (
            PROJECTION_RELPATH in actual_digests
            and status_doc.get("projection_sha256") != actual_digests[PROJECTION_RELPATH]
        ):
            errors.append(f"{STATUS_RELPATH}: projection_sha256 does not match staged CURRENT_PROJECTION.json")
        if proj_valid and proj_doc is not None:
            if status_doc.get("as_of") != proj_doc.get("as_of"):
                errors.append(f"{STATUS_RELPATH}: as_of mismatch with CURRENT_PROJECTION.json")
            expected_counts = _compute_summary_counts(proj_doc)
            if status_doc.get("summary_counts") != expected_counts:
                errors.append(f"{STATUS_RELPATH}: summary_counts does not match CURRENT_PROJECTION.json")

    # Validate CURRENT_RELEASE.json
    release_doc = parsed_docs.get(RELEASE_RELPATH)
    if release_doc is not None:
        extra_r = sorted(set(release_doc) - EXPECTED_RELEASE_KEYS)
        missing_r = sorted(EXPECTED_RELEASE_KEYS - set(release_doc))
        if extra_r:
            errors.append(f"{RELEASE_RELPATH}: unknown/hand-edited top-level keys: {extra_r}")
        if missing_r:
            errors.append(f"{RELEASE_RELPATH}: missing required top-level keys: {missing_r}")
        if release_doc.get("schema") != RELEASE_SCHEMA:
            errors.append(f"{RELEASE_RELPATH}: schema must be {RELEASE_SCHEMA!r}")
        if release_doc.get("release_id") != rid:
            errors.append(f"{RELEASE_RELPATH}: release_id mismatch")
        if not isinstance(release_doc.get("as_of"), str) or not _DATE_RE.fullmatch(release_doc["as_of"]):
            errors.append(f"{RELEASE_RELPATH}: as_of must be YYYY-MM-DD")
        sh = release_doc.get("source_head")
        if sh is not None and (not isinstance(sh, str) or not _SOURCE_HEAD_RE.fullmatch(sh)):
            errors.append(f"{RELEASE_RELPATH}: source_head must be null or lowercase hex commit id")
        for lvl_field in ("level_a_status", "level_b_status"):
            if not isinstance(release_doc.get(lvl_field), str) or not release_doc[lvl_field].strip():
                errors.append(f"{RELEASE_RELPATH}: {lvl_field} must be a non-empty string")
        if proj_doc is not None:
            if release_doc.get("as_of") != proj_doc.get("as_of"):
                errors.append(f"{RELEASE_RELPATH}: as_of mismatch with CURRENT_PROJECTION.json")
            if release_doc.get("source_head") != proj_doc.get("source_head"):
                errors.append(f"{RELEASE_RELPATH}: source_head mismatch with CURRENT_PROJECTION.json")

    # Cross-check manifest metadata against projection
    if proj_doc is not None:
        if manifest.get("as_of") != proj_doc.get("as_of"):
            errors.append(f"{manifest_rel}: as_of mismatch with CURRENT_PROJECTION.json")
        if manifest.get("source_head") != proj_doc.get("source_head"):
            errors.append(f"{manifest_rel}: source_head mismatch with CURRENT_PROJECTION.json")

    return {
        "ok": not errors,
        "errors": errors,
        "verified_files": verified_files,
        "manifest_sha256": manifest_sha256,
        "bundle_sha256": manifest.get("bundle_sha256"),
        "anchored": anchored,
    }


# -- offline CLI ---------------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scaffold.v4_governance.projection_publisher")
    sub = ap.add_subparsers(dest="cmd", required=True)

    st = sub.add_parser("stage", help="Build and atomically stage sanitized publication bundle")
    st.add_argument("--staging-dir", required=True)
    st.add_argument("--release-id", default="focus12-dev")
    st.add_argument("--source-head", default=None)
    st.add_argument("--as-of", default=None)
    st.add_argument("--slots", default=None)

    vf = sub.add_parser("verify", help="Verify an already-staged publication bundle on disk")
    vf.add_argument("--staging-dir", required=True)
    vf.add_argument("--release-id", required=True)
    vf.add_argument("--evidence-index", default=None, help="Path to JSON mapping manifest path to sha256")
    vf.add_argument(
        "--status-overrides",
        default=None,
        help="Path to JSON status_overrides object for failure-preservation verification",
    )
    vf.add_argument("--expected-bundle-sha256", default=None, help="Expected 64-hex bundle_sha256 anchor")
    vf.add_argument("--slots", default=None)

    args = ap.parse_args(argv)
    try:
        if args.cmd == "stage":
            res = stage_publication_bundle(
                args.staging_dir,
                release_id=args.release_id,
                source_head=args.source_head,
                as_of=args.as_of,
                slots_yaml=args.slots,
            )
            print(json.dumps(res, indent=2))
            return 0
        evidence_index: dict[str, str] | None = None
        if args.evidence_index is not None:
            try:
                raw_ev = json.loads(Path(args.evidence_index).read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise PublicationValidationError(
                    f"cannot load --evidence-index {args.evidence_index!r}: {exc}"
                ) from exc
            if not isinstance(raw_ev, dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in raw_ev.items()
            ):
                raise PublicationValidationError(
                    "--evidence-index JSON must be a mapping of manifest path to sha256"
                )
            evidence_index = raw_ev
        status_overrides: dict[str, Any] | None = None
        if args.status_overrides is not None:
            try:
                raw_ov = json.loads(Path(args.status_overrides).read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise PublicationValidationError(
                    f"cannot load --status-overrides {args.status_overrides!r}: {exc}"
                ) from exc
            if not isinstance(raw_ov, dict):
                raise PublicationValidationError(
                    "--status-overrides JSON must be a JSON object keyed by scoped id"
                )
            status_overrides = raw_ov
        res = verify_staged_bundle(
            args.staging_dir,
            args.release_id,
            evidence_index=evidence_index,
            status_overrides=status_overrides,
            expected_bundle_sha256=args.expected_bundle_sha256,
            slots_yaml=args.slots,
        )
        print(json.dumps(res, indent=2))
        return 0 if res["ok"] else 1
    except PublicationError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 2


__all__ = [
    "DATA_CLASS_MAX",
    "HANDSFREE_LEVEL",
    "PROJECTION_RELPATH",
    "PROJECTION_SCHEMA",
    "PUBLICATION_SCHEMA",
    "RELEASE_RELPATH",
    "RELEASE_SCHEMA",
    "STATUS_RELPATH",
    "STATUS_SCHEMA_VERSION",
    "PublicationContainmentError",
    "PublicationError",
    "PublicationSanitizationError",
    "PublicationValidationError",
    "build_publication_bundle",
    "is_protected_path",
    "main",
    "scan_private_data",
    "scan_private_text",
    "stage_publication_bundle",
    "validate_projection_export_rules",
    "verify_staged_bundle",
]

if __name__ == "__main__":
    raise SystemExit(main())
