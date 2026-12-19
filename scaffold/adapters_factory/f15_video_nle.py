"""Focus 15 Wave 1 — Lane 2: Interactive Video NLE & External Connectors.

Charter & Boundary Notes:
- Declares HANDSFREE_LEVEL = "H1", CHARTER_SECTION = "Focus15-VideoNLE",
  DATA_CLASS_MAX = "P1", REGISTRY_ENTRY = "f15.video_nle".
- Reuses read-only confinement, digest, inspection, and connector helpers from
  scaffold.adapters_factory.media_3d (never modifies media_3d.py).
- Reuses scaffold.v4_governance.retention.is_protected for owner-asset guards.
- FFmpeg/FFprobe run strictly as external subprocesses with shell=False and list argv
  (GPL-3.0 boundary; never imported in-process).
- OpenStudio (MIT, 7db0cf2) and Showtime (MIT, 1c13d77) are external MIT adapters.
- OpenMontage is a strong-copyleft external host-only tool (win32 only); plans are
  strictly refused on Linux / Debian 13 guest platforms and never bundled in the OS image.
- Live broadcasting / external publishing (HIVE-341-360) is strictly BLOCKED: needs grant.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
from typing import Any
import unicodedata

from scaffold.adapters_factory.media_3d import (
    OPENMONTAGE_ROOT,
    SHOWTIME_ROOT,
    SUPPORTED_VIDEO_EXTS,
    OpenMontageConnector,
    ShowtimeConnector,
    UnsafeMediaPathError,
    confine_path,
    find_ffmpeg_binary,
    validate_workspace_root,
)
from scaffold.v4_governance.retention import is_protected

HANDSFREE_LEVEL = "H1"
CHARTER_SECTION = "Focus15-VideoNLE"
DATA_CLASS_MAX = "P1"
REGISTRY_ENTRY = "f15.video_nle"

EDL_SCHEMA = "hexgenie.nle.edl.v1"
OPENSTUDIO_ROOT = Path(r"D:\External Tools\openstudio")
OPENSTUDIO_COMMIT = "7db0cf2"
FFMPEG_RENDER_TIMEOUT_SEC = 120
FFMPEG_PROBE_TIMEOUT_SEC = 30
SAFE_DEMUXER_WHITELIST = "mov,mp4,matroska,webm,avi"
SAFE_PROTOCOL_WHITELIST = "file"
_SAFE_DEMUXER_TOKENS: frozenset[str] = frozenset(
    tok.strip().lower() for tok in SAFE_DEMUXER_WHITELIST.split(",") if tok.strip()
)
MAX_EDL_CLIPS = 64
MAX_TRANSITION_SEC = 5.0
MIN_SPEED = 0.25
MAX_SPEED = 4.0
MIN_FPS = 1.0
MAX_FPS = 120.0
MIN_DIM = 64
MAX_DIM = 3840
PROXY_MAX_WIDTH = 640
PROXY_MAX_HEIGHT = 360
SUPPORTED_CAPTION_EXTS: frozenset[str] = frozenset({".srt", ".vtt"})
SUPPORTED_TRANSITIONS: frozenset[str] = frozenset({"none", "crossfade"})
COLOR_GRADE_LIMITS: dict[str, tuple[float, float, float]] = {
    "brightness": (-1.0, 1.0, 0.0),
    "contrast": (0.0, 3.0, 1.0),
    "saturation": (0.0, 3.0, 1.0),
    "gamma": (0.2, 3.0, 1.0),
}
BROADCAST_BLOCKED_REASON = (
    "BLOCKED: needs grant: live broadcast / external publishing (HIVE-341-360) "
    "forbidden by AGENTS.md"
)
_CLIP_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_DRIVE_ROOT_SEG_RE = re.compile(r"^[A-Za-z]:$")
_SHORT_NAME_83_RE = re.compile(r"~\d+")
_RESERVED_WIN_NAMES: frozenset[str] = frozenset({
    "CON",
    "PRN",
    "AUX",
    "NUL",
    "CONIN$",
    "CONOUT$",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
    "COM\u00b9",
    "COM\u00b2",
    "COM\u00b3",
    "LPT\u00b9",
    "LPT\u00b2",
    "LPT\u00b3",
})
_FILTER_FORBIDDEN_CHARS: frozenset[str] = frozenset(
    {";", "'", '"', "\n", "\r", "\x00", "`", "|", "&", "$", "<", ">", "{", "}", ",", "[", "]"}
)


class VideoNleError(ValueError):
    """Raised on invalid EDL schema, unsafe filter path, link refusal, or render error."""


class BroadcastBlockedError(PermissionError):
    """Raised whenever any live broadcast or external publishing action is attempted."""


class GuestCopyleftRefusedError(PermissionError):
    """Raised when a strong-copyleft host-only tool plan is requested outside win32."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _same_path(a: Path, b: Path) -> bool:
    if os.path.normcase(str(a.resolve(strict=False))) == os.path.normcase(
        str(b.resolve(strict=False))
    ):
        return True
    if a.exists() and b.exists():
        try:
            return os.path.samefile(a, b)
        except OSError:
            return False
    return False


def _has_control_chars(text: str) -> bool:
    return any(
        ord(ch) < 32 or ord(ch) == 127 or unicodedata.category(ch) == "Cc"
        for ch in text
    )


def _has_bidi_or_zero_width(text: str) -> bool:
    for ch in text:
        cp = ord(ch)
        if (
            0x200B <= cp <= 0x200F
            or 0x202A <= cp <= 0x202E
            or 0x2066 <= cp <= 0x2069
            or cp == 0xFEFF
        ):
            return True
    return False


def _has_unc_or_device_prefix(raw: str) -> bool:
    norm = raw.replace("\\", "/")
    upper = norm.upper()
    return (
        upper.startswith(("//?/", "//./", "/??/"))
        or upper in ("//?", "//.", "/??")
        or norm.startswith("//")
        or "GLOBALROOT" in upper
    )


def _is_link_or_reparse(path: Path) -> bool:
    reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    try:
        if path.is_symlink() or os.path.islink(path):
            return True
        is_junc = getattr(path, "is_junction", None)
        if callable(is_junc) and is_junc():
            return True
    except OSError:
        return True
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    if stat.S_ISLNK(st.st_mode):
        return True
    return bool(getattr(st, "st_file_attributes", 0) & reparse_attr)


def _reject_links_between(
    candidate: Path,
    stop_at: Path | None = None,
    *,
    label: str = "path",
) -> None:
    stop_norm = os.path.normcase(str(stop_at)) if stop_at is not None else None
    for probe in (candidate, *candidate.parents):
        if _is_link_or_reparse(probe):
            raise VideoNleError(f"{label} symlink or junction refused: {probe}")
        if stop_norm is not None and os.path.normcase(str(probe)) == stop_norm:
            break


def _reject_links_within_root(raw_path: str, resolved_root: Path, *, label: str = "path") -> None:
    raw_obj = Path(raw_path)
    candidate = raw_obj if raw_obj.is_absolute() else (resolved_root / raw_obj)
    if raw_obj.is_absolute():
        _reject_links_between(candidate, stop_at=None, label=label)
    else:
        _reject_links_between(candidate, stop_at=resolved_root, label=label)


def _extract_checked_segments(raw: str, root: Path | None) -> list[str]:
    raw_norm = raw.replace("\\", "/")
    if root is not None:
        root_norm = str(root).replace("\\", "/").rstrip("/")
        raw_cmp = os.path.normcase(raw_norm)
        root_cmp = os.path.normcase(root_norm)
        if raw_cmp == root_cmp:
            return []
        if raw_cmp.startswith(root_cmp + "/"):
            tail = raw_norm[len(root_norm) + 1 :]
            return [s for s in tail.split("/") if s != ""]
    return [s for s in raw_norm.split("/") if s != ""]


def _validate_filename_segments(
    segments: list[str],
    *,
    raw_for_err: str,
    label: str = "path",
) -> None:
    for idx, seg in enumerate(segments):
        if not seg or seg == ".":
            continue
        if idx == 0 and _DRIVE_ROOT_SEG_RE.fullmatch(seg):
            continue
        if _has_bidi_or_zero_width(seg):
            raise VideoNleError(f"{label} BiDi or zero-width character rejected: {seg!r}")
        if seg == ".." or seg.strip(" ") == "..":
            raise VideoNleError(f"{label} path traversal rejected: {raw_for_err!r}")
        if seg.endswith(".") or seg.endswith(" "):
            raise VideoNleError(f"{label} trailing dot or space rejected: {seg!r}")
        base_raw = seg.split(".", 1)[0].rstrip(" ").upper()
        base_nfkc = unicodedata.normalize("NFKC", base_raw).rstrip(" ").upper()
        if base_raw in _RESERVED_WIN_NAMES or base_nfkc in _RESERVED_WIN_NAMES:
            raise VideoNleError(f"{label} Windows reserved device name rejected: {seg!r}")
        if _SHORT_NAME_83_RE.search(seg):
            raise VideoNleError(f"{label} 8.3 short-name pattern rejected: {seg!r}")


def _validate_raw_path_syntax(
    raw_str: str,
    *,
    root: Path | None = None,
    label: str = "path",
) -> None:
    if not isinstance(raw_str, str) or not raw_str.strip():
        raise VideoNleError(f"{label} must be a non-empty string")
    if _has_control_chars(raw_str):
        raise VideoNleError(f"{label} contains forbidden control or NUL characters")
    if _has_bidi_or_zero_width(raw_str):
        raise VideoNleError(f"{label} contains forbidden BiDi or zero-width characters")
    if _has_unc_or_device_prefix(raw_str):
        raise VideoNleError(f"{label} UNC or device path refused: {raw_str!r}")
    _assert_not_protected(raw_str)

    has_drive_prefix = (
        len(raw_str) >= 3
        and raw_str[0].isascii()
        and raw_str[0].isalpha()
        and raw_str[1] == ":"
        and raw_str[2] in ("\\", "/")
    )
    colon_tail = raw_str[2:] if has_drive_prefix else raw_str
    if ":" in colon_tail:
        raise VideoNleError(f"{label} alternate data stream or colon path rejected: {raw_str!r}")

    segments = _extract_checked_segments(raw_str, root)
    _validate_filename_segments(segments, raw_for_err=raw_str, label=label)


def _reject_hardlink(path: Path, *, label: str = "path") -> None:
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return
    except OSError as exc:
        raise VideoNleError(f"{label} unable to lstat path {path}: {exc}") from exc
    if stat.S_ISLNK(st.st_mode) or _is_link_or_reparse(path):
        raise VideoNleError(f"{label} symlink or junction refused: {path}")
    if stat.S_ISREG(st.st_mode) and st.st_nlink > 1:
        raise VideoNleError(f"{label} hardlink refused (st_nlink={st.st_nlink}): {path}")


def _safe_sha256_file(path: str | os.PathLike[str], *, label: str = "path") -> str:
    """Compute SHA-256 while refusing symlinks, reparse points, hardlinks, and TOCTOU swaps."""
    p = Path(path)
    try:
        pre_st = os.lstat(p)
    except OSError as exc:
        raise VideoNleError(f"{label} unable to lstat file {p}: {exc}") from exc
    if stat.S_ISLNK(pre_st.st_mode) or _is_link_or_reparse(p) or not stat.S_ISREG(pre_st.st_mode):
        raise VideoNleError(f"{label} expected regular non-symlink file: {p}")
    if pre_st.st_nlink > 1:
        raise VideoNleError(f"{label} hardlink refused (st_nlink={pre_st.st_nlink}): {p}")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(str(p), flags)
    try:
        fst = os.fstat(fd)
        if not stat.S_ISREG(fst.st_mode):
            raise VideoNleError(f"{label} TOCTOU violation: fd is not a regular file: {p}")
        if fst.st_nlink > 1:
            raise VideoNleError(
                f"{label} hardlink refused during read (st_nlink={fst.st_nlink}): {p}"
            )
        if pre_st.st_ino and fst.st_ino and (pre_st.st_ino != fst.st_ino or pre_st.st_dev != fst.st_dev):
            raise VideoNleError(f"{label} TOCTOU swap detected on {p}")
        h = hashlib.sha256()
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            h.update(chunk)
        return h.hexdigest()
    finally:
        os.close(fd)


def _assert_not_protected(*texts: str) -> None:
    if is_protected(*texts):
        raise PermissionError("protected owner asset refused")


def _validate_workspace_root_hardened(workspace_root: str | os.PathLike[str]) -> Path:
    if workspace_root is None:
        raise UnsafeMediaPathError("workspace_root is required")
    raw_root_str = os.fspath(workspace_root)
    if (
        not isinstance(raw_root_str, str)
        or not raw_root_str.strip()
        or _has_control_chars(raw_root_str)
        or _has_bidi_or_zero_width(raw_root_str)
    ):
        raise VideoNleError("invalid workspace_root")
    if _has_unc_or_device_prefix(raw_root_str):
        raise VideoNleError(f"UNC/device workspace_root refused: {raw_root_str!r}")
    raw_root_path = Path(raw_root_str)
    if _is_link_or_reparse(raw_root_path):
        raise VideoNleError(f"symlink or junction workspace_root refused: {raw_root_path}")
    root = validate_workspace_root(workspace_root)
    _assert_not_protected(raw_root_str, str(root))
    return root


def _confine_media_path(
    raw_path: Any,
    workspace_root: str | os.PathLike[str],
    *,
    must_exist: bool,
    allow_dir: bool = False,
    for_write: bool = False,
    allowed_exts: frozenset[str] | None = None,
    label: str = "path",
) -> Path:
    root = _validate_workspace_root_hardened(workspace_root)

    if not isinstance(raw_path, (str, os.PathLike)):
        raise VideoNleError(f"{label} must be a path string")
    raw_str = os.fspath(raw_path)
    _validate_raw_path_syntax(raw_str, root=root, label=label)
    _reject_links_within_root(raw_str, root, label=label)

    resolved = confine_path(raw_str, root, must_exist=must_exist, allow_dir=allow_dir)
    rel = resolved.relative_to(root)
    rel_posix = rel.as_posix()
    _assert_not_protected(str(resolved), rel_posix)
    if rel_posix != ".":
        _validate_filename_segments(list(rel.parts), raw_for_err=str(resolved), label=label)
    if _is_link_or_reparse(resolved):
        raise VideoNleError(f"{label} symlink or junction refused: {resolved}")
    # Enforce hardlink refusal on ALL reads, clips, captions, and writes.
    _reject_hardlink(resolved, label=label)
    if for_write and resolved.exists() and not allow_dir and not resolved.is_file():
        raise VideoNleError(f"{label} destination is not a regular file: {resolved}")
    if allowed_exts is not None and resolved.suffix.lower() not in allowed_exts:
        raise VideoNleError(
            f"unsupported {label} extension {resolved.suffix!r}; allowed: {sorted(allowed_exts)}"
        )
    return resolved


def _require_finite_float(val: Any, name: str, lo: float, hi: float) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise VideoNleError(f"{name} must be a number in [{lo}, {hi}]")
    num = float(val)
    if not math.isfinite(num) or num < lo or num > hi:
        raise VideoNleError(f"{name} must be a finite number in [{lo}, {hi}], got {val!r}")
    return num


def _require_int(val: Any, name: str, lo: int, hi: int) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise VideoNleError(f"{name} must be an integer in [{lo}, {hi}]")
    if val < lo or val > hi:
        raise VideoNleError(f"{name} must be an integer in [{lo}, {hi}], got {val!r}")
    return val


def _canonical_sha256(obj: dict[str, Any]) -> str:
    payload = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _validate_filter_path_chars(raw_path: str, *, label: str = "captions_srt_path") -> None:
    if _has_control_chars(raw_path):
        raise VideoNleError(f"{label} contains forbidden control characters")
    bad = [ch for ch in raw_path if ch in _FILTER_FORBIDDEN_CHARS]
    if bad:
        raise VideoNleError(
            f"{label} contains forbidden FFmpeg filter characters: {sorted(set(bad))}"
        )


def _escape_ffmpeg_filter_path(path: Path, workspace_root: Path | None = None) -> str:
    """Strictly validate and escape a subtitle path for FFmpeg's subtitles filter."""
    raw = str(path)
    _validate_filter_path_chars(raw, label="captions_srt_path")
    if workspace_root is not None:
        resolved = _confine_media_path(
            raw,
            workspace_root,
            must_exist=False,
            allow_dir=False,
            for_write=False,
            allowed_exts=SUPPORTED_CAPTION_EXTS,
            label="captions_srt_path",
        )
    else:
        _validate_raw_path_syntax(raw, root=None, label="captions_srt_path")
        _reject_links_between(path, stop_at=None, label="captions_srt_path")
        resolved = path.resolve(strict=False)
        _assert_not_protected(str(resolved))
        _reject_links_between(resolved, stop_at=None, label="captions_srt_path")
        _reject_hardlink(path, label="captions_srt_path")
        _reject_hardlink(resolved, label="captions_srt_path")
        if resolved.suffix.lower() not in SUPPORTED_CAPTION_EXTS:
            raise VideoNleError(
                f"unsupported caption extension {resolved.suffix!r}; allowed: {sorted(SUPPORTED_CAPTION_EXTS)}"
            )
    _validate_filter_path_chars(str(resolved), label="captions_srt_path")
    posix = str(resolved).replace("\\", "/")
    # FFmpeg filter_complex uses two-level escaping for option values:
    # level 1 consumes "\\" -> "\\", level 2 sees "\\:" -> literal ":" (Windows drive).
    return posix.replace(":", "\\\\:")


class OpenStudioConnector:
    """MIT (7db0cf2) external local studio project-planning adapter (broadcast disabled)."""

    LICENSE = "MIT"
    PINNED_COMMIT = OPENSTUDIO_COMMIT
    MODE = "external-adapter"

    def __init__(self, repo_path: str | os.PathLike[str] = OPENSTUDIO_ROOT):
        self.repo_path = Path(repo_path)

    def inspect_installation(self) -> dict[str, Any]:
        present = self.repo_path.is_dir()
        return {
            "tool": "openstudio",
            "repo_path": str(self.repo_path),
            "present": present,
            "pinned_commit": self.PINNED_COMMIT,
            "license": self.LICENSE,
            "mode": self.MODE,
            "broadcast_status": "BLOCKED: needs grant",
            "notes": "Offline studio project planning only; live broadcasting is disabled.",
        }

    def build_project_plan(
        self,
        title: str,
        clip_paths: list[str | os.PathLike[str]],
        workspace_root: str | os.PathLike[str],
    ) -> dict[str, Any]:
        if not isinstance(title, str) or not title.strip():
            raise VideoNleError("project title must be a non-empty string")
        clean_title = title.strip()
        if _has_control_chars(clean_title):
            raise VideoNleError("project title contains control characters")
        if not isinstance(clip_paths, list) or not (1 <= len(clip_paths) <= MAX_EDL_CLIPS):
            raise VideoNleError(f"clip_paths must be a list of 1..{MAX_EDL_CLIPS} paths")

        entries: list[dict[str, Any]] = []
        for idx, clip_path in enumerate(clip_paths):
            confined = _confine_media_path(
                clip_path,
                workspace_root,
                must_exist=True,
                allowed_exts=SUPPORTED_VIDEO_EXTS,
                label=f"clip_paths[{idx}]",
            )
            entries.append(
                {
                    "index": idx,
                    "path": str(confined),
                    "sha256": _safe_sha256_file(confined, label=f"clip_paths[{idx}]"),
                }
            )

        plan_core = {
            "tool": "openstudio",
            "pinned_commit": self.PINNED_COMMIT,
            "license": self.LICENSE,
            "title": clean_title,
            "clips": entries,
        }
        return {
            **plan_core,
            "mode": self.MODE,
            "offline": True,
            "broadcast_enabled": False,
            "broadcast_status": "BLOCKED: needs grant",
            "plan_sha256": _canonical_sha256(plan_core),
        }


def build_openmontage_host_plan(
    brief_path: str | os.PathLike[str],
    output_dir: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    platform_name: str | None = None,
    repo_path: str | os.PathLike[str] = OPENMONTAGE_ROOT,
) -> dict[str, Any]:
    """Build a host-only external OpenMontage subprocess plan; refused off win32."""
    effective_platform = (
        sys.platform if platform_name is None else str(platform_name)
    ).strip().lower()
    if effective_platform != "win32":
        raise GuestCopyleftRefusedError(
            f"OpenMontage (strong-copyleft external tool) is host-only (win32) and "
            f"refused on platform {effective_platform!r}"
        )

    brief = _confine_media_path(brief_path, workspace_root, must_exist=True, label="brief_path")
    out_dir = _confine_media_path(
        output_dir, workspace_root, must_exist=False, allow_dir=True, for_write=True, label="output_dir"
    )
    connector = OpenMontageConnector(repo_path=repo_path)
    raw_plan = connector.build_subprocess_plan(brief, out_dir, workspace_root)
    return {
        "tool": raw_plan["tool"],
        "license": "external-strong-copyleft",
        "isolation": "external-host-only-subprocess-never-bundled",
        "mode": "external-host-only-never-in-os-image",
        "platform": effective_platform,
        "host_only": True,
        "never_in_os_image": True,
        "shell": False,
        "cwd": raw_plan["cwd"],
        "brief_path": raw_plan["brief_path"],
        "output_dir": raw_plan["output_dir"],
        "argv": list(raw_plan["argv"]),
        "requires_approval_before_exec": True,
    }


def validate_edl(
    edl: dict[str, Any],
    workspace_root: str | os.PathLike[str],
    *,
    check_files_exist: bool = True,
) -> dict[str, Any]:
    """Validate and canonicalize a non-destructive multi-track hexgenie.nle.edl.v1 EDL."""
    if not isinstance(edl, dict):
        raise VideoNleError("edl must be a dict")
    if edl.get("schema") != EDL_SCHEMA:
        raise VideoNleError(f"edl.schema must be {EDL_SCHEMA!r}, got {edl.get('schema')!r}")

    raw_clips = edl.get("clips")
    if not isinstance(raw_clips, list) or not (1 <= len(raw_clips) <= MAX_EDL_CLIPS):
        raise VideoNleError(f"edl.clips must be a list of 1..{MAX_EDL_CLIPS} clips")

    root = _validate_workspace_root_hardened(workspace_root)

    seen_ids: set[str] = set()
    normalized_clips: list[dict[str, Any]] = []
    src_paths: list[Path] = []
    for idx, item in enumerate(raw_clips):
        if not isinstance(item, dict):
            raise VideoNleError(f"clips[{idx}] must be a dict")
        raw_id = item.get("id")
        if not isinstance(raw_id, str) or not _CLIP_ID_RE.fullmatch(raw_id.strip()):
            raise VideoNleError(f"clips[{idx}].id must match [A-Za-z0-9._-]{{1,64}}")
        clip_id = raw_id.strip()
        if clip_id in seen_ids:
            raise VideoNleError(f"duplicate clip id: {clip_id!r}")
        seen_ids.add(clip_id)

        src = _confine_media_path(
            item.get("src_path"),
            root,
            must_exist=check_files_exist,
            allowed_exts=SUPPORTED_VIDEO_EXTS,
            label=f"clips[{idx}].src_path",
        )
        src_paths.append(src)

        in_sec = _require_finite_float(item.get("in_sec"), f"clips[{idx}].in_sec", 0.0, 86400.0)
        out_sec = _require_finite_float(item.get("out_sec"), f"clips[{idx}].out_sec", 0.0, 86400.0)
        if out_sec <= in_sec:
            raise VideoNleError(
                f"clips[{idx}].out_sec ({out_sec}) must be > in_sec ({in_sec})"
            )

        speed = _require_finite_float(
            item.get("speed", 1.0), f"clips[{idx}].speed", MIN_SPEED, MAX_SPEED
        )
        track = _require_int(item.get("track", 0), f"clips[{idx}].track", 0, 7)

        raw_trans = item.get("transition_out")
        if raw_trans is None:
            trans = {"kind": "none", "duration_sec": 0.0}
        else:
            if not isinstance(raw_trans, dict):
                raise VideoNleError(f"clips[{idx}].transition_out must be a dict")
            kind = raw_trans.get("kind", "none")
            if not isinstance(kind, str) or kind not in SUPPORTED_TRANSITIONS:
                raise VideoNleError(
                    f"clips[{idx}].transition_out.kind must be one of {sorted(SUPPORTED_TRANSITIONS)}"
                )
            dur = _require_finite_float(
                raw_trans.get("duration_sec", 0.0),
                f"clips[{idx}].transition_out.duration_sec",
                0.0,
                MAX_TRANSITION_SEC,
            )
            if kind == "none":
                dur = 0.0
            elif dur <= 0.0:
                raise VideoNleError(
                    f"clips[{idx}].transition_out.duration_sec must be > 0 for crossfade"
                )
            trans = {"kind": kind, "duration_sec": round(dur, 6)}

        eff_dur = (out_sec - in_sec) / speed
        normalized_clips.append(
            {
                "id": clip_id,
                "src_path": str(src),
                "in_sec": round(in_sec, 6),
                "out_sec": round(out_sec, 6),
                "speed": round(speed, 6),
                "track": track,
                "transition_out": trans,
                "effective_duration_sec": round(eff_dur, 6),
            }
        )

    # Ensure crossfade durations fit strictly inside the adjacent clips.
    est_duration = normalized_clips[0]["effective_duration_sec"]
    for idx in range(len(normalized_clips) - 1):
        prev_c = normalized_clips[idx]
        next_c = normalized_clips[idx + 1]
        tr = prev_c["transition_out"]
        if tr["kind"] == "crossfade":
            max_allowed = min(prev_c["effective_duration_sec"], next_c["effective_duration_sec"], est_duration)
            if tr["duration_sec"] >= max_allowed:
                raise VideoNleError(
                    f"clips[{idx}].transition_out.duration_sec ({tr['duration_sec']}) "
                    f"must be strictly less than overlapping clip duration ({max_allowed:.3f})"
                )
            est_duration = est_duration + next_c["effective_duration_sec"] - tr["duration_sec"]
        else:
            est_duration = est_duration + next_c["effective_duration_sec"]

    color_grade: dict[str, float] | None = None
    raw_grade = edl.get("color_grade")
    if raw_grade is not None:
        if not isinstance(raw_grade, dict):
            raise VideoNleError("edl.color_grade must be a dict")
        unknown = sorted(set(raw_grade.keys()) - set(COLOR_GRADE_LIMITS.keys()))
        if unknown:
            raise VideoNleError(f"edl.color_grade has unknown keys: {unknown}")
        color_grade = {}
        for key, (lo, hi, default) in COLOR_GRADE_LIMITS.items():
            val = _require_finite_float(raw_grade.get(key, default), f"color_grade.{key}", lo, hi)
            color_grade[key] = round(val, 6)

    captions_srt_path: str | None = None
    raw_caps = edl.get("captions_srt_path")
    if raw_caps is not None:
        if not isinstance(raw_caps, str) or not raw_caps.strip():
            raise VideoNleError("captions_srt_path must be a non-empty string")
        _validate_filter_path_chars(raw_caps, label="captions_srt_path")
        caps = _confine_media_path(
            raw_caps,
            root,
            must_exist=check_files_exist,
            allowed_exts=SUPPORTED_CAPTION_EXTS,
            label="captions_srt_path",
        )
        _escape_ffmpeg_filter_path(caps, workspace_root=root)
        captions_srt_path = str(caps)

    output_fps: float | None = None
    if edl.get("output_fps") is not None:
        output_fps = round(_require_finite_float(edl["output_fps"], "output_fps", MIN_FPS, MAX_FPS), 4)

    output_size: list[int] | None = None
    if edl.get("output_size") is not None:
        raw_size = edl["output_size"]
        if not isinstance(raw_size, (list, tuple)) or len(raw_size) != 2:
            raise VideoNleError("output_size must be a 2-element [width, height] list")
        w = _require_int(raw_size[0], "output_size[0]", MIN_DIM, MAX_DIM)
        h = _require_int(raw_size[1], "output_size[1]", MIN_DIM, MAX_DIM)
        if w % 2 != 0 or h % 2 != 0:
            raise VideoNleError(f"output_size dimensions must be even integers, got [{w}, {h}]")
        output_size = [w, h]

    declared_output: str | None = None
    if edl.get("output_path") is not None:
        out_p = _confine_media_path(
            edl["output_path"],
            root,
            must_exist=False,
            for_write=True,
            allowed_exts=SUPPORTED_VIDEO_EXTS,
            label="output_path",
        )
        for src in src_paths:
            if _same_path(out_p, src):
                raise VideoNleError("output_path must not match any source clip src_path")
        declared_output = str(out_p)

    canonical_doc: dict[str, Any] = {
        "schema": EDL_SCHEMA,
        "clips": normalized_clips,
        "color_grade": color_grade,
        "captions_srt_path": captions_srt_path,
        "output_fps": output_fps,
        "output_size": output_size,
    }
    if declared_output is not None:
        canonical_doc["output_path"] = declared_output

    return {
        "ok": True,
        **canonical_doc,
        "clip_count": len(normalized_clips),
        "estimated_duration_sec": round(est_duration, 6),
        "workspace_root": str(root),
        "edl_sha256": _canonical_sha256(canonical_doc),
    }


def _atempo_chain(speed: float) -> list[str]:
    """Decompose speed in [0.25, 4.0] into chained FFmpeg atempo stages in [0.5, 2.0]."""
    if abs(speed - 1.0) < 1e-6:
        return []
    filters: list[str] = []
    remaining = float(speed)
    while remaining < 0.5 - 1e-9:
        filters.append("atempo=0.500000")
        remaining /= 0.5
    while remaining > 2.0 + 1e-9:
        filters.append("atempo=2.000000")
        remaining /= 2.0
    if abs(remaining - 1.0) > 1e-6:
        filters.append(f"atempo={remaining:.6f}")
    return filters


def _fit_even_size(width: int, height: int, max_w: int, max_h: int) -> tuple[int, int]:
    scale = min(1.0, max_w / max(1, width), max_h / max(1, height))
    tw = max(2, int(width * scale))
    th = max(2, int(height * scale))
    tw -= tw % 2
    th -= th % 2
    return max(2, tw), max(2, th)


def _resolve_target_size(validated_edl: dict[str, Any], *, proxy: bool) -> tuple[int, int] | None:
    size = validated_edl.get("output_size")
    if size is not None:
        w, h = int(size[0]), int(size[1])
        if proxy:
            return _fit_even_size(w, h, PROXY_MAX_WIDTH, PROXY_MAX_HEIGHT)
        return w, h
    if proxy:
        return PROXY_MAX_WIDTH, PROXY_MAX_HEIGHT
    return None


def _probe_video_safe(
    clip_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    timeout: int = FFMPEG_PROBE_TIMEOUT_SEC,
) -> dict[str, Any]:
    """Hardened local video probe via ffprobe (shell=False) with strict demuxer/protocol whitelists."""
    src = _confine_media_path(
        clip_path,
        workspace_root,
        must_exist=True,
        allow_dir=False,
        for_write=False,
        allowed_exts=SUPPORTED_VIDEO_EXTS,
        label="clip_path",
    )
    before_sha = _safe_sha256_file(src, label="clip_path")
    ffprobe_exe = find_ffmpeg_binary("ffprobe")
    argv = [
        str(ffprobe_exe),
        "-v",
        "error",
        "-protocol_whitelist",
        SAFE_PROTOCOL_WHITELIST,
        "-format_whitelist",
        SAFE_DEMUXER_WHITELIST,
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        "-i",
        str(src),
    ]
    try:
        proc = subprocess.run(
            argv,
            shell=False,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise VideoNleError(f"ffprobe timed out after {timeout}s on {src.name}") from exc
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "")[-800:]
        raise VideoNleError(
            f"ffprobe refused or failed on {src.name} (rc={proc.returncode}): {tail}"
        )
    try:
        raw = json.loads(proc.stdout or "")
    except json.JSONDecodeError as exc:
        raise VideoNleError(f"ffprobe returned invalid JSON for {src.name}: {exc}") from exc
    if not isinstance(raw, dict):
        raise VideoNleError(f"ffprobe returned unexpected payload for {src.name}")

    fmt = raw.get("format") or {}
    format_name = str(fmt.get("format_name", ""))
    detected_tokens = {
        tok.strip().lower() for tok in format_name.split(",") if tok.strip()
    }
    if not (_SAFE_DEMUXER_TOKENS & detected_tokens):
        raise VideoNleError(
            f"disallowed demuxer format {format_name!r} for {src.name}; "
            f"whitelist={SAFE_DEMUXER_WHITELIST!r}"
        )

    streams = raw.get("streams") or []
    v_stream = next((s for s in streams if isinstance(s, dict) and s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if isinstance(s, dict) and s.get("codec_type") == "audio"), None)
    if v_stream is None:
        raise VideoNleError(f"input clip has no video stream: {src.name}")

    fps_val = 0.0
    if v_stream.get("avg_frame_rate"):
        num, _, den = str(v_stream["avg_frame_rate"]).partition("/")
        try:
            den_f = float(den or 1.0)
            if den_f > 0.0:
                fps_val = float(num) / den_f
        except (ValueError, ZeroDivisionError):
            fps_val = 0.0
    if not math.isfinite(fps_val) or fps_val < 0.0:
        fps_val = 0.0

    raw_dur = fmt.get("duration")
    if raw_dur is None:
        raw_dur = v_stream.get("duration")
    try:
        duration_sec = float(raw_dur) if raw_dur is not None else 0.0
    except (TypeError, ValueError):
        duration_sec = 0.0
    if not math.isfinite(duration_sec) or duration_sec < 0.0:
        duration_sec = 0.0

    after_sha = _safe_sha256_file(src, label="clip_path")
    if after_sha != before_sha:
        raise RuntimeError(
            f"source immutability violated during _probe_video_safe for {src}: "
            f"{before_sha} != {after_sha}"
        )
    return {
        "path": str(src),
        "sha256": after_sha,
        "source_immutable": True,
        "file_size_bytes": src.stat().st_size,
        "duration_sec": duration_sec,
        "format_name": format_name,
        "width": int(v_stream["width"]) if "width" in v_stream else 0,
        "height": int(v_stream["height"]) if "height" in v_stream else 0,
        "fps": round(fps_val, 3),
        "video_codec": v_stream.get("codec_name"),
        "audio_codec": a_stream.get("codec_name") if a_stream else None,
        "has_audio": a_stream is not None,
    }


def build_ffmpeg_edl_argv(
    validated_edl: dict[str, Any],
    output_path: str | os.PathLike[str],
    *,
    ffmpeg_bin: str = "ffmpeg",
    proxy: bool = False,
    clip_has_audio: list[bool] | None = None,
) -> list[str]:
    """Pure deterministic FFmpeg argv builder (shell=False, no -y overwrite flag)."""
    if not isinstance(ffmpeg_bin, str) or not ffmpeg_bin.strip() or _has_control_chars(ffmpeg_bin):
        raise VideoNleError("invalid ffmpeg_bin")
    clips = validated_edl.get("clips")
    if not isinstance(clips, list) or not clips:
        raise VideoNleError("validated_edl.clips must be a non-empty list")

    ws_root_raw = validated_edl.get("workspace_root")
    ws_root = (
        _validate_workspace_root_hardened(ws_root_raw)
        if isinstance(ws_root_raw, str) and ws_root_raw
        else None
    )

    if ws_root is not None:
        out_p = _confine_media_path(
            output_path,
            ws_root,
            must_exist=False,
            for_write=True,
            allowed_exts=SUPPORTED_VIDEO_EXTS,
            label="output_path",
        )
    else:
        if not isinstance(output_path, (str, os.PathLike)):
            raise VideoNleError("output_path must be a path string")
        out_raw = os.fspath(output_path)
        _validate_raw_path_syntax(out_raw, root=None, label="output_path")
        out_p = Path(out_raw)
        _reject_links_between(out_p, stop_at=None, label="output_path")
        _reject_hardlink(out_p, label="output_path")
        if out_p.suffix.lower() not in SUPPORTED_VIDEO_EXTS:
            raise VideoNleError(f"unsupported output video extension: {out_p.suffix!r}")

    if clip_has_audio is None:
        has_audio_flags = [True] * len(clips)
    else:
        if len(clip_has_audio) != len(clips):
            raise VideoNleError("clip_has_audio length must match clip count")
        has_audio_flags = [bool(flag) for flag in clip_has_audio]
    include_audio = any(has_audio_flags)

    fps = float(validated_edl.get("output_fps") or 24.0)
    target_size = _resolve_target_size(validated_edl, proxy=proxy)

    argv: list[str] = [ffmpeg_bin, "-nostdin", "-hide_banner", "-n"]
    for idx, clip in enumerate(clips):
        raw_src = clip.get("src_path") if isinstance(clip, dict) else None
        if ws_root is not None:
            src_p = _confine_media_path(
                raw_src,
                ws_root,
                must_exist=False,
                for_write=False,
                allowed_exts=SUPPORTED_VIDEO_EXTS,
                label=f"clips[{idx}].src_path",
            )
        else:
            if not isinstance(raw_src, (str, os.PathLike)):
                raise VideoNleError(f"clips[{idx}].src_path must be a path string")
            src_raw = os.fspath(raw_src)
            _validate_raw_path_syntax(src_raw, root=None, label=f"clips[{idx}].src_path")
            src_p = Path(src_raw)
            _reject_links_between(src_p, stop_at=None, label=f"clips[{idx}].src_path")
            _reject_hardlink(src_p, label=f"clips[{idx}].src_path")
            if src_p.suffix.lower() not in SUPPORTED_VIDEO_EXTS:
                raise VideoNleError(
                    f"unsupported clips[{idx}].src_path extension: {src_p.suffix!r}"
                )
        argv.extend([
            "-protocol_whitelist",
            SAFE_PROTOCOL_WHITELIST,
            "-format_whitelist",
            SAFE_DEMUXER_WHITELIST,
            "-i",
            str(src_p),
        ])

    filter_parts: list[str] = []
    for idx, clip in enumerate(clips):
        in_s = float(clip["in_sec"])
        out_s = float(clip["out_sec"])
        speed = float(clip["speed"])
        eff_dur = (out_s - in_s) / speed

        v_chain = [
            f"trim=start={in_s:.6f}:end={out_s:.6f}",
            f"setpts=(PTS-STARTPTS)/{speed:.6f}",
            f"fps={fps:.4f}",
            "settb=AVTB",
        ]
        if target_size is not None:
            tw, th = target_size
            v_chain.append(
                f"scale={tw}:{th}:force_original_aspect_ratio=decrease,"
                f"pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2,setsar=1"
            )
        else:
            v_chain.append("setsar=1")
        v_chain.append("format=yuv420p")
        filter_parts.append(f"[{idx}:v]{','.join(v_chain)}[v{idx}]")

        if include_audio:
            if has_audio_flags[idx]:
                a_chain = [
                    f"atrim=start={in_s:.6f}:end={out_s:.6f}",
                    "asetpts=PTS-STARTPTS",
                    *_atempo_chain(speed),
                    "aresample=44100",
                    "aformat=sample_fmts=fltp:channel_layouts=stereo",
                ]
                filter_parts.append(f"[{idx}:a]{','.join(a_chain)}[a{idx}]")
            else:
                filter_parts.append(
                    f"anullsrc=r=44100:cl=stereo,atrim=0:{eff_dur:.6f},asetpts=PTS-STARTPTS[a{idx}]"
                )

    cur_v = "v0"
    cur_a = "a0"
    cur_dur = (float(clips[0]["out_sec"]) - float(clips[0]["in_sec"])) / float(clips[0]["speed"])

    for idx in range(1, len(clips)):
        next_dur = (float(clips[idx]["out_sec"]) - float(clips[idx]["in_sec"])) / float(clips[idx]["speed"])
        trans = clips[idx - 1].get("transition_out") or {"kind": "none", "duration_sec": 0.0}
        if trans.get("kind") == "crossfade" and float(trans.get("duration_sec", 0.0)) > 0.0:
            t_dur = float(trans["duration_sec"])
            if t_dur >= min(cur_dur, next_dur):
                raise VideoNleError(
                    f"crossfade duration ({t_dur}) must be < overlapping duration ({min(cur_dur, next_dur):.3f})"
                )
            offset = max(0.0, cur_dur - t_dur)
            next_v = f"xv{idx}"
            filter_parts.append(
                f"[{cur_v}][v{idx}]xfade=transition=fade:duration={t_dur:.6f}:offset={offset:.6f}[{next_v}]"
            )
            cur_v = next_v
            if include_audio:
                next_a = f"xa{idx}"
                filter_parts.append(
                    f"[{cur_a}][a{idx}]acrossfade=d={t_dur:.6f}:c1=tri:c2=tri[{next_a}]"
                )
                cur_a = next_a
            cur_dur = cur_dur + next_dur - t_dur
        else:
            next_v = f"xv{idx}"
            filter_parts.append(f"[{cur_v}][v{idx}]concat=n=2:v=1:a=0[{next_v}]")
            cur_v = next_v
            if include_audio:
                next_a = f"xa{idx}"
                filter_parts.append(f"[{cur_a}][a{idx}]concat=n=2:v=0:a=1[{next_a}]")
                cur_a = next_a
            cur_dur = cur_dur + next_dur

    grade = validated_edl.get("color_grade")
    if isinstance(grade, dict):
        b = float(grade.get("brightness", 0.0))
        c = float(grade.get("contrast", 1.0))
        s = float(grade.get("saturation", 1.0))
        g = float(grade.get("gamma", 1.0))
        filter_parts.append(
            f"[{cur_v}]eq=brightness={b:.4f}:contrast={c:.4f}:saturation={s:.4f}:gamma={g:.4f}[vg]"
        )
        cur_v = "vg"

    caps_raw = validated_edl.get("captions_srt_path")
    if caps_raw is not None:
        _validate_filter_path_chars(str(caps_raw), label="captions_srt_path")
        caps_path = Path(str(caps_raw))
        if caps_path.exists():
            if caps_path.stat().st_size > 5 * 1024 * 1024:
                raise VideoNleError("captions_srt_path exceeds 5 MiB limit")
            cap_text = caps_path.read_text(encoding="utf-8", errors="strict")
            cap_head = cap_text.lstrip("\ufeff \t\r\n")
            cap_lower = cap_text.lower()
            for banned_tok in ("ffconcat", "<mpd", "#extm3u", "http://", "https://", "rtsp://", "file:"):
                if banned_tok in cap_lower:
                    raise VideoNleError(f"captions_srt_path contains forbidden directive: {banned_tok!r}")
            ext_c = caps_path.suffix.lower()
            if ext_c == ".vtt" and not cap_head.startswith("WEBVTT"):
                raise VideoNleError("WebVTT caption file must begin with WEBVTT header")
            if ext_c == ".srt" and "-->" not in cap_text:
                raise VideoNleError("SRT caption file must contain a timestamp cue ('-->')")
        escaped_caps = _escape_ffmpeg_filter_path(caps_path, workspace_root=ws_root)
        filter_parts.append(f"[{cur_v}]subtitles=filename={escaped_caps}[vs]")
        cur_v = "vs"

    argv.extend(["-filter_complex", ";".join(filter_parts), "-map", f"[{cur_v}]"])
    if include_audio:
        argv.extend(["-map", f"[{cur_a}]"])

    ext = out_p.suffix.lower()
    if ext == ".webm":
        argv.extend(["-c:v", "libvpx-vp9", "-crf", "34" if proxy else "30", "-b:v", "0", "-pix_fmt", "yuv420p"])
        if include_audio:
            argv.extend(["-c:a", "libopus", "-b:a", "96k"])
    else:
        argv.extend([
            "-c:v", "libx264",
            "-preset", "ultrafast" if proxy else "veryfast",
            "-crf", "28" if proxy else "23",
            "-pix_fmt", "yuv420p",
        ])
        if include_audio:
            argv.extend(["-c:a", "aac", "-b:a", "96k" if proxy else "128k"])
        if ext in {".mp4", ".mov"}:
            argv.extend(["-movflags", "+faststart"])

    argv.append(str(out_p))
    return argv


def render_edl(
    edl: dict[str, Any],
    dst_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    overwrite: bool = False,
    proxy: bool = False,
) -> dict[str, Any]:
    """Validate and render an EDL via external FFmpeg (shell=False), preserving source SHA-256."""
    if not isinstance(overwrite, bool):
        raise VideoNleError("overwrite must be a boolean")
    if not isinstance(proxy, bool):
        raise VideoNleError("proxy must be a boolean")

    validated = validate_edl(edl, workspace_root, check_files_exist=True)
    root = Path(validated["workspace_root"])
    dst = _confine_media_path(
        dst_path,
        root,
        must_exist=False,
        for_write=True,
        allowed_exts=SUPPORTED_VIDEO_EXTS,
        label="dst_path",
    )

    clip_paths = [Path(clip["src_path"]) for clip in validated["clips"]]
    for src in clip_paths:
        if _same_path(dst, src):
            raise VideoNleError("dst_path must not overwrite any input clip")

    if dst.exists() and not overwrite:
        raise FileExistsError(f"output already exists and overwrite=False: {dst}")

    src_sha_before: dict[str, str] = {}
    clip_has_audio: list[bool] = []
    first_video_size: tuple[int, int] | None = None
    for src in clip_paths:
        key = str(src)
        if key not in src_sha_before:
            src_sha_before[key] = _safe_sha256_file(src, label="clip_path")
        meta = _probe_video_safe(src, root)
        clip_has_audio.append(bool(meta.get("has_audio")))
        if first_video_size is None and meta.get("width") and meta.get("height"):
            first_video_size = (int(meta["width"]), int(meta["height"]))

    caps_path_str = validated.get("captions_srt_path")
    if caps_path_str is not None:
        _confine_media_path(
            caps_path_str,
            root,
            must_exist=True,
            allow_dir=False,
            for_write=False,
            allowed_exts=SUPPORTED_CAPTION_EXTS,
            label="captions_srt_path",
        )

    # Ensure homogeneous concrete size if caller did not specify output_size.
    render_edl_spec = dict(validated)
    if render_edl_spec.get("output_size") is None and first_video_size is not None:
        fw, fh = first_video_size
        if proxy:
            tw, th = _fit_even_size(fw, fh, PROXY_MAX_WIDTH, PROXY_MAX_HEIGHT)
        else:
            tw, th = _fit_even_size(fw, fh, MAX_DIM, MAX_DIM)
        render_edl_spec["output_size"] = [max(2, tw), max(2, th)]

    ffmpeg_exe = find_ffmpeg_binary("ffmpeg")
    dst.parent.mkdir(parents=True, exist_ok=True)
    _reject_links_between(dst.parent, stop_at=root, label="dst_path")
    tmp_dst = dst.parent / f".{dst.stem}.tmp.{secrets.token_hex(8)}{dst.suffix}"
    argv = build_ffmpeg_edl_argv(
        render_edl_spec,
        tmp_dst,
        ffmpeg_bin=str(ffmpeg_exe),
        proxy=proxy,
        clip_has_audio=clip_has_audio,
    )

    try:
        try:
            proc = subprocess.run(
                argv,
                shell=False,
                capture_output=True,
                text=True,
                timeout=FFMPEG_RENDER_TIMEOUT_SEC,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise VideoNleError(
                f"FFmpeg render timed out after {FFMPEG_RENDER_TIMEOUT_SEC}s"
            ) from exc
        if proc.returncode != 0 or not tmp_dst.is_file():
            tail = (proc.stderr or proc.stdout or "")[-1200:]
            raise VideoNleError(f"FFmpeg render failed (rc={proc.returncode}): {tail}")

        for key, before in src_sha_before.items():
            after = _safe_sha256_file(key, label="clip_path")
            if after != before:
                raise RuntimeError(f"source immutability violated for {key}: {before} != {after}")

        # Re-check link/hardlink safety right before publishing output.
        _reject_links_within_root(str(dst), root, label="dst_path")
        if dst.exists():
            _reject_hardlink(dst, label="dst_path")
            if not overwrite:
                raise FileExistsError(f"output appeared while rendering and overwrite=False: {dst}")
        os.replace(tmp_dst, dst)
    finally:
        if tmp_dst.exists():
            try:
                tmp_dst.unlink()
            except OSError:
                pass

    return {
        "ok": True,
        "edl_sha256": validated["edl_sha256"],
        "output_path": str(dst),
        "output_sha256": _safe_sha256_file(dst, label="dst_path"),
        "bytes_out": dst.stat().st_size,
        "proxy": proxy,
        "sources_unchanged": True,
        "clip_count": validated["clip_count"],
        "ffmpeg_returncode": proc.returncode,
        "provenance": {
            "ts": _utc_now_iso(),
            "tool": "ffmpeg",
            "license": "GPL-3.0-or-later",
            "isolation": "external-subprocess-shell-false",
            "handsfree_level": HANDSFREE_LEVEL,
            "data_class_max": DATA_CLASS_MAX,
        },
    }


def render_proxy(
    src_path: str | os.PathLike[str],
    dst_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    max_width: int = PROXY_MAX_WIDTH,
    max_height: int = PROXY_MAX_HEIGHT,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Render a scaled proxy MP4/video from a single confined source without mutating it."""
    mw = _require_int(max_width, "max_width", MIN_DIM, MAX_DIM)
    mh = _require_int(max_height, "max_height", MIN_DIM, MAX_DIM)
    src = _confine_media_path(
        src_path,
        workspace_root,
        must_exist=True,
        allowed_exts=SUPPORTED_VIDEO_EXTS,
        label="src_path",
    )
    dst = _confine_media_path(
        dst_path,
        workspace_root,
        must_exist=False,
        for_write=True,
        allowed_exts=SUPPORTED_VIDEO_EXTS,
        label="dst_path",
    )
    if _same_path(dst, src):
        raise VideoNleError("dst_path must not overwrite src_path")
    if dst.exists() and not overwrite:
        raise FileExistsError(f"output already exists and overwrite=False: {dst}")
    meta = _probe_video_safe(src, workspace_root)
    duration = max(0.1, float(meta.get("duration_sec") or 1.0))
    src_w = int(meta.get("width") or mw)
    src_h = int(meta.get("height") or mh)
    tw, th = _fit_even_size(src_w, src_h, mw, mh)
    tw = max(MIN_DIM, tw)
    th = max(MIN_DIM, th)
    tw -= tw % 2
    th -= th % 2

    raw_fps = float(meta.get("fps") or 24.0)
    fps = min(MAX_FPS, max(MIN_FPS, raw_fps))

    proxy_edl = {
        "schema": EDL_SCHEMA,
        "clips": [
            {
                "id": "proxy-clip-0",
                "src_path": str(src),
                "in_sec": 0.0,
                "out_sec": round(duration, 6),
                "speed": 1.0,
                "track": 0,
                "transition_out": {"kind": "none", "duration_sec": 0.0},
            }
        ],
        "output_fps": round(fps, 4),
        "output_size": [tw, th],
    }
    res = render_edl(proxy_edl, dst_path, workspace_root, overwrite=overwrite, proxy=True)
    res["max_width"] = mw
    res["max_height"] = mh
    res["target_size"] = [tw, th]
    return res


def refuse_broadcast(action: str = "broadcast", target: str | None = None) -> dict[str, Any]:
    """Always refuse live broadcast / external publishing (HIVE-341-360)."""
    _ = (action, target)
    raise BroadcastBlockedError(BROADCAST_BLOCKED_REASON)


def video_nle_status(workspace_root: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """Report Focus 15 Video NLE capabilities, external MIT connectors, and gates."""
    try:
        ff_path = str(find_ffmpeg_binary("ffmpeg"))
        ff_available = True
    except FileNotFoundError:
        ff_path = None
        ff_available = False

    ws_str = str(Path(workspace_root).resolve(strict=False)) if workspace_root is not None else None
    is_win32 = sys.platform == "win32"
    return {
        "ok": True,
        "tool": "f15_video_nle",
        "charter_section": CHARTER_SECTION,
        "handsfree_level": HANDSFREE_LEVEL,
        "data_class_max": DATA_CLASS_MAX,
        "registry_entry": REGISTRY_ENTRY,
        "ffmpeg_available": ff_available,
        "ffmpeg_path": ff_path,
        "showtime": ShowtimeConnector().inspect_installation(),
        "openstudio": OpenStudioConnector().inspect_installation(),
        "openmontage_host_only": {
            "available_on_platform": is_win32,
            "platform": sys.platform,
            "repo_present": OPENMONTAGE_ROOT.is_dir() if is_win32 else False,
            "license": "external-strong-copyleft",
            "mode": "external-host-only-never-in-os-image",
        },
        "broadcast_status": "BLOCKED: needs grant",
        "workspace_root": ws_str,
    }


__all__ = [
    "BROADCAST_BLOCKED_REASON",
    "BroadcastBlockedError",
    "CHARTER_SECTION",
    "DATA_CLASS_MAX",
    "EDL_SCHEMA",
    "GuestCopyleftRefusedError",
    "HANDSFREE_LEVEL",
    "OPENSTUDIO_COMMIT",
    "OPENSTUDIO_ROOT",
    "OpenStudioConnector",
    "REGISTRY_ENTRY",
    "SAFE_DEMUXER_WHITELIST",
    "SAFE_PROTOCOL_WHITELIST",
    "VideoNleError",
    "build_ffmpeg_edl_argv",
    "build_openmontage_host_plan",
    "refuse_broadcast",
    "render_edl",
    "render_proxy",
    "validate_edl",
    "video_nle_status",
]
