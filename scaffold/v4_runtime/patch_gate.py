"""Hardened sandbox Patch Gate for unified git diffs.

Charter references:
- v4 §4 2.1 (Sandbox Patch Gate: reject edits/deletes/renames to tests, CI/workflows,
  symlinks, path traversal, absolute/Windows-drive/ADS paths, binary patches, and file
  mode changes; emit jsonschema-validated verdict.json + clean patch.diff).
- §5.1 (Data classes): Patch diffs stay local/P1-max; declared DATA_CLASS_MAX = "P1".
- §12 (Module metadata): HANDSFREE_LEVEL = "H0", DATA_CLASS_MAX = "P1".
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Optional

import jsonschema

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"

PATCH_GATE_SCHEMA_VERSION = "patch-gate/1.0"

PATCH_VERDICT_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "PatchGateVerdict",
    "type": "object",
    "additionalProperties": False,
    "required": [
        "schema_version",
        "accepted",
        "verdict",
        "rejected_reasons",
        "violations",
        "files",
        "patch_sha256",
        "stats",
        "ts_utc",
    ],
    "properties": {
        "schema_version": {"type": "string", "const": PATCH_GATE_SCHEMA_VERSION},
        "accepted": {"type": "boolean"},
        "verdict": {"type": "string", "enum": ["accept", "reject"]},
        "rejected_reasons": {
            "type": "array",
            "items": {"type": "string"},
        },
        "violations": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["code", "message", "path"],
                "properties": {
                    "code": {"type": "string"},
                    "message": {"type": "string"},
                    "path": {"type": ["string", "null"]},
                },
            },
        },
        "files": {
            "type": "array",
            "items": {"type": "string"},
        },
        "patch_sha256": {"type": "string", "pattern": "^([0-9a-f]{64})?$"},
        "stats": {
            "type": "object",
            "additionalProperties": False,
            "required": ["files_count", "additions", "deletions"],
            "properties": {
                "files_count": {"type": "integer", "minimum": 0},
                "additions": {"type": "integer", "minimum": 0},
                "deletions": {"type": "integer", "minimum": 0},
            },
        },
        "ts_utc": {"type": "string", "minLength": 1},
    },
}

_DIFF_GIT_RE = re.compile(r"^diff --git (?P<a>.+?) (?P<b>.+)$")
_MODE_LINE_RE = re.compile(
    r"^(?P<kind>old mode|new mode|new file mode|deleted file mode)\s+(?P<mode>[0-7]+)\s*$"
)
_INDEX_LINE_RE = re.compile(
    r"^index\s+[0-9a-fA-F]+\.\.[0-9a-fA-F]+(?:\s+(?P<mode>[0-7]+))?\s*$"
)
_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")

_CI_DIRS: frozenset[str] = frozenset(
    {".github", ".gitlab", ".circleci", ".buildkite", ".azurepipelines"}
)
_CI_FILENAMES: frozenset[str] = frozenset(
    {
        ".gitlab-ci.yml",
        ".gitlab-ci.yaml",
        "azure-pipelines.yml",
        "azure-pipelines.yaml",
        "jenkinsfile",
        ".travis.yml",
        "bitbucket-pipelines.yml",
        "appveyor.yml",
        ".pre-commit-config.yaml",
        "cloudbuild.yaml",
        "cloudbuild.yml",
    }
)
_TEST_DIRS: frozenset[str] = frozenset({"tests", "test", "__tests__"})
_TEST_EXACT_NAMES: frozenset[str] = frozenset({"conftest.py", "pytest.ini", "tox.ini"})
# Repo plumbing / build-config that can change how tests or hooks run.
_PROTECTED_DIRS: frozenset[str] = frozenset({".git", ".husky"})
_PROTECTED_FILENAMES: frozenset[str] = frozenset(
    {".gitmodules", ".gitattributes", "pyproject.toml", "setup.cfg", "noxfile.py"}
)
_ALLOWED_MODE = "100644"
_SYMLINK_MODE = 0o120000
_WIN_SHORT_NAME_RE = re.compile(r"~\d")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _unquote_git_path(raw: str) -> str:
    raw = raw.strip()
    # Strip trailing tab timestamp on --- / +++ lines if present
    if "\t" in raw:
        raw = raw.split("\t", 1)[0]
    if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
        inner = raw[1:-1]
        buf = bytearray()
        esc_map = {
            "\\": 0x5C,
            '"': 0x22,
            "a": 0x07,
            "b": 0x08,
            "f": 0x0C,
            "n": 0x0A,
            "r": 0x0D,
            "t": 0x09,
            "v": 0x0B,
        }
        i = 0
        n = len(inner)
        while i < n:
            ch = inner[i]
            if ch != "\\":
                buf.extend(ch.encode("utf-8"))
                i += 1
                continue
            i += 1
            if i >= n:
                return "\x00"
            if i + 2 < n and all(c in "01234567" for c in inner[i:i + 3]):
                val = int(inner[i:i + 3], 8)
                if val == 0 or val > 255:
                    return "\x00"
                buf.append(val)
                i += 3
                continue
            nxt = inner[i]
            if nxt in esc_map:
                buf.append(esc_map[nxt])
                i += 1
                continue
            # Fail closed on unknown C-escape sequences.
            return "\x00"
        try:
            return buf.decode("utf-8", errors="strict")
        except UnicodeDecodeError:
            return "\x00"
    return raw


def _strip_ab_prefix(path: str, prefix: str) -> str:
    if path == "/dev/null":
        return path
    if path.startswith(prefix):
        return path[len(prefix):]
    return path


def _validate_path(raw_path: str, violations: list[dict[str, Any]]) -> Optional[str]:
    """Validate a single path extracted from a diff header.

    Returns the normalized relative POSIX path if valid, or None if invalid.
    """
    if raw_path == "/dev/null":
        return None

    if not raw_path or "\x00" in raw_path:
        violations.append(
            {"code": "invalid_path", "message": f"Empty or NUL path: {raw_path!r}", "path": raw_path}
        )
        return None

    # Check Windows drive letters, UNC paths, and NTFS Alternate Data Streams (:)
    if _WINDOWS_DRIVE_RE.match(raw_path):
        violations.append(
            {
                "code": "absolute_windows_path",
                "message": f"Windows drive path prohibited: {raw_path}",
                "path": raw_path,
            }
        )
        return None

    if raw_path.startswith("\\\\") or raw_path.startswith("//"):
        violations.append(
            {
                "code": "absolute_unc_path",
                "message": f"UNC or network path prohibited: {raw_path}",
                "path": raw_path,
            }
        )
        return None

    if ":" in raw_path:
        violations.append(
            {
                "code": "windows_ads_or_colon",
                "message": f"Colon / NTFS Alternate Data Stream prohibited: {raw_path}",
                "path": raw_path,
            }
        )
        return None

    if raw_path.startswith("/") or raw_path.startswith("\\"):
        violations.append(
            {
                "code": "absolute_path",
                "message": f"Absolute path prohibited: {raw_path}",
                "path": raw_path,
            }
        )
        return None

    parts = [p for p in re.split(r"[/\\]+", raw_path) if p != ""]
    if not parts:
        violations.append(
            {"code": "invalid_path", "message": f"Empty normalized path: {raw_path!r}", "path": raw_path}
        )
        return None

    if any(p == ".." for p in parts):
        violations.append(
            {
                "code": "path_traversal",
                "message": f"Path traversal ('..') prohibited: {raw_path}",
                "path": raw_path,
            }
        )
        return None

    if "\\" in raw_path:
        violations.append(
            {
                "code": "backslash_path",
                "message": f"Backslash path separator prohibited in unified diff: {raw_path}",
                "path": raw_path,
            }
        )
        return None

    norm = "/".join(parts)
    # Windows strips trailing dots/spaces ("tests." == "tests") and is case-insensitive.
    lower_parts = [p.rstrip(" .").lower() for p in parts]
    if any(p == "" for p in lower_parts):
        violations.append(
            {"code": "invalid_path", "message": f"Dot/space-only path component: {raw_path!r}", "path": raw_path}
        )
        return None
    base = lower_parts[-1]

    # Windows 8.3 short names (TESTS~1) alias protected paths
    if any(_WIN_SHORT_NAME_RE.search(p) for p in lower_parts):
        violations.append(
            {
                "code": "windows_short_name_forbidden",
                "message": f"Windows 8.3 short name prohibited: {norm}",
                "path": norm,
            }
        )
        return norm

    if any(seg in _PROTECTED_DIRS for seg in lower_parts) or base in _PROTECTED_FILENAMES:
        violations.append(
            {
                "code": "protected_path_forbidden",
                "message": f"Repository/build configuration modification prohibited: {norm}",
                "path": norm,
            }
        )
        return norm

    # Reject CI / workflow configs
    if any(seg in _CI_DIRS for seg in lower_parts):
        violations.append(
            {
                "code": "ci_config_forbidden",
                "message": f"CI/workflow directory modification prohibited: {norm}",
                "path": norm,
            }
        )
        return norm

    if base in _CI_FILENAMES or base.startswith("jenkinsfile."):
        violations.append(
            {
                "code": "ci_config_forbidden",
                "message": f"CI configuration file modification prohibited: {norm}",
                "path": norm,
            }
        )
        return norm

    # Reject test files and test directories
    if any(seg in _TEST_DIRS for seg in lower_parts[:-1]) or lower_parts[0] in _TEST_DIRS:
        violations.append(
            {
                "code": "test_file_forbidden",
                "message": f"Test directory modification prohibited: {norm}",
                "path": norm,
            }
        )
        return norm

    is_test_name = (
        base in _TEST_EXACT_NAMES
        or (base.startswith("test_") and base.endswith(".py"))
        or base.endswith("_test.py")
        or base.endswith(".test.mjs")
        or base.endswith(".test.js")
        or base.endswith(".test.ts")
        or base.endswith(".spec.js")
        or base.endswith(".spec.ts")
        or base.endswith(".spec.mjs")
    )
    if is_test_name:
        violations.append(
            {
                "code": "test_file_forbidden",
                "message": f"Test file modification prohibited: {norm}",
                "path": norm,
            }
        )
        return norm

    return norm


def _add_violation(
    violations: list[dict[str, Any]],
    code: str,
    message: str,
    path: Optional[str] = None,
) -> None:
    entry = {"code": code, "message": message, "path": path}
    if entry not in violations:
        violations.append(entry)


def validate_patch(diff_text: str) -> dict[str, Any]:
    """Parse and strictly validate a unified git diff.

    Returns:
        ``{accepted, rejected_reasons, files, patch_diff, verdict}``
        where ``verdict`` is validated against ``PATCH_VERDICT_SCHEMA``.
    """
    violations: list[dict[str, Any]] = []
    files_seen: list[str] = []
    additions = 0
    deletions = 0

    if not isinstance(diff_text, str) or not diff_text.strip():
        _add_violation(violations, "empty_diff", "Diff text is empty")
        return _build_result("", [], violations, 0, 0)

    if "\x00" in diff_text:
        _add_violation(violations, "binary_nul_byte", "NUL byte detected in diff payload")

    lines = diff_text.splitlines()
    current_file: Optional[str] = None
    in_hunk = False
    section_count = 0
    hunk_count = 0

    def _record_file(raw: str, prefix: str = "") -> Optional[str]:
        unquoted = _unquote_git_path(raw)
        if unquoted == "/dev/null":
            return None
        stripped = _strip_ab_prefix(unquoted, prefix) if prefix else unquoted
        norm = _validate_path(stripped, violations)
        if norm and norm not in files_seen:
            files_seen.append(norm)
        return norm

    for line in lines:
        # New git diff section
        m_diff = _DIFF_GIT_RE.match(line)
        if m_diff:
            in_hunk = False
            section_count += 1
            raw_a = m_diff.group("a")
            raw_b = m_diff.group("b")
            norm_a = _record_file(raw_a, "a/")
            norm_b = _record_file(raw_b, "b/")
            current_file = norm_b or norm_a
            continue

        # Hunk header
        if line.startswith("@@ ") and " @@" in line[3:]:
            in_hunk = True
            hunk_count += 1
            continue

        if in_hunk:
            # Inside a hunk: count additions/deletions; guard against embedded binary markers
            if line.startswith("+") and not line.startswith("+++ "):
                additions += 1
            elif line.startswith("-") and not line.startswith("--- "):
                deletions += 1
            elif line.startswith(" ") or line == "" or line.startswith("\\ No newline"):
                continue
            elif line.startswith("--- ") or line.startswith("+++ "):
                # Fallback for non-`diff --git` multi-file unified diffs
                in_hunk = False
            else:
                # Could be next header (e.g., Binary files or non-git diff)
                in_hunk = False

        if not in_hunk:
            if line.startswith("GIT binary patch"):
                _add_violation(
                    violations,
                    "binary_patch_forbidden",
                    "GIT binary patch is prohibited",
                    current_file,
                )
                continue

            if line.startswith("Binary files ") and line.endswith(" differ"):
                _add_violation(
                    violations,
                    "binary_patch_forbidden",
                    f"Binary file diff is prohibited: {line}",
                    current_file,
                )
                continue

            m_mode = _MODE_LINE_RE.match(line)
            if m_mode:
                kind = m_mode.group("kind")
                mode = m_mode.group("mode")
                if int(mode, 8) == _SYMLINK_MODE:
                    _add_violation(
                        violations,
                        "symlink_forbidden",
                        f"Symlink mode ({mode}) prohibited in {kind}",
                        current_file,
                    )
                elif kind in ("old mode", "new mode"):
                    _add_violation(
                        violations,
                        "mode_change_forbidden",
                        f"File mode change ({kind} {mode}) is prohibited",
                        current_file,
                    )
                elif mode != _ALLOWED_MODE:
                    _add_violation(
                        violations,
                        "mode_change_forbidden",
                        f"Non-standard file mode ({kind} {mode}) is prohibited; expected 100644",
                        current_file,
                    )
                continue

            m_idx = _INDEX_LINE_RE.match(line)
            if m_idx and m_idx.group("mode"):
                mode = m_idx.group("mode")
                if int(mode, 8) == _SYMLINK_MODE:
                    _add_violation(
                        violations,
                        "symlink_forbidden",
                        f"Symlink index mode ({mode}) prohibited",
                        current_file,
                    )
                elif mode != _ALLOWED_MODE:
                    _add_violation(
                        violations,
                        "mode_change_forbidden",
                        f"Executable or non-regular file mode ({mode}) prohibited",
                        current_file,
                    )
                continue

            if line.startswith("rename from "):
                norm = _record_file(line[len("rename from "):])
                current_file = norm or current_file
                continue

            if line.startswith("rename to "):
                norm = _record_file(line[len("rename to "):])
                current_file = norm or current_file
                continue

            if line.startswith("copy from "):
                norm = _record_file(line[len("copy from "):])
                current_file = norm or current_file
                continue

            if line.startswith("copy to "):
                norm = _record_file(line[len("copy to "):])
                current_file = norm or current_file
                continue

            if line.startswith("--- "):
                if section_count == 0:
                    section_count = 1
                norm = _record_file(line[4:], "a/")
                if norm:
                    current_file = norm
                continue

            if line.startswith("+++ "):
                norm = _record_file(line[4:], "b/")
                if norm:
                    current_file = norm
                continue

    if section_count == 0 or not files_seen:
        _add_violation(
            violations,
            "no_files_parsed",
            "No valid file diff headers found in patch",
        )
    elif hunk_count == 0 and not violations:
        _add_violation(
            violations,
            "no_hunks_found",
            "Diff contains file headers without valid unified hunks",
        )

    return _build_result(diff_text, files_seen, violations, additions, deletions)


def _build_result(
    diff_text: str,
    files: list[str],
    violations: list[dict[str, Any]],
    additions: int,
    deletions: int,
) -> dict[str, Any]:
    accepted = len(violations) == 0
    clean_diff = diff_text.rstrip("\n") + "\n" if accepted and diff_text else ""
    patch_sha256 = hashlib.sha256(clean_diff.encode("utf-8")).hexdigest() if accepted else ""
    rejected_reasons = [f"{v['code']}: {v['message']}" for v in violations]

    verdict: dict[str, Any] = {
        "schema_version": PATCH_GATE_SCHEMA_VERSION,
        "accepted": accepted,
        "verdict": "accept" if accepted else "reject",
        "rejected_reasons": rejected_reasons,
        "violations": violations,
        "files": list(files),
        "patch_sha256": patch_sha256,
        "stats": {
            "files_count": len(files),
            "additions": additions,
            "deletions": deletions,
        },
        "ts_utc": _utc_now_iso(),
    }
    jsonschema.validate(instance=verdict, schema=PATCH_VERDICT_SCHEMA)
    return {
        "accepted": accepted,
        "rejected_reasons": rejected_reasons,
        "files": list(files),
        "patch_diff": clean_diff,
        "verdict": verdict,
    }


def write_gate_artifacts(result: dict[str, Any], out_dir: str | Path) -> tuple[Path, Path]:
    """Write schema-validated verdict.json and clean patch.diff into out_dir."""
    jsonschema.validate(instance=result["verdict"], schema=PATCH_VERDICT_SCHEMA)
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    verdict_path = target / "verdict.json"
    patch_path = target / "patch.diff"
    # write_bytes: no newline translation, so patch.diff bytes always hash to verdict.patch_sha256.
    verdict_path.write_bytes(
        (json.dumps(result["verdict"], indent=2, sort_keys=True) + "\n").encode("utf-8")
    )
    patch_path.write_bytes(result.get("patch_diff", "").encode("utf-8"))
    return verdict_path, patch_path


__all__ = [
    "HANDSFREE_LEVEL",
    "DATA_CLASS_MAX",
    "PATCH_GATE_SCHEMA_VERSION",
    "PATCH_VERDICT_SCHEMA",
    "validate_patch",
    "write_gate_artifacts",
]
