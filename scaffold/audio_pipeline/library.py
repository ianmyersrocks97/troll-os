"""Generalized local audio library inspection, path confinement, and bounded playback queue.

Charter enforcement:
- 1A (Finite containers): PlaybackQueue enforces a hard cap (max_items=100) and
  terminates at an explicit END_OF_QUEUE marker rather than wrapping infinitely.
- 3A (On-device state): Raw audio is class P0; all inspection runs locally on disk.
- 3B (Graceful degradation): 100% offline; zero network calls; clean fallback from
  external ffprobe subprocess to soundfile and stdlib wave.
- 5A (Inspectable triggers): Every inspection emits a structured provenance record
  with a plain-language reason and measured signals.
- M1 (One door): Never plays audio directly, speaks, or mutates host state; returns
  structured data suitable for Proposal delivery through the membrane.
- D13 (GPL boundary): External ffmpeg/ffprobe binaries run only as separate,
  time-limited processes without a shell.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import time
from typing import Any
import wave

import numpy as np

HANDSFREE_LEVEL = "H2"
DATA_CLASS_MAX = "P0"

SUPPORTED_AUDIO_EXTS = frozenset({
    ".wav",
    ".flac",
    ".mp3",
    ".ogg",
    ".m4a",
    ".aac",
    ".opus",
})
EXPORT_AUDIO_EXTS = frozenset({".wav", ".flac", ".mp3", ".ogg"})

MAX_AUDIO_BYTES = 500 * 1024 * 1024  # 500 MiB safety limit
MAX_QUEUE_ITEMS = 100
DEFAULT_SUBPROCESS_TIMEOUT = 60
END_OF_QUEUE_MARKER = "END_OF_QUEUE"

_WINGET_FFMPEG_BIN = (
    Path.home()
    / "AppData"
    / "Local"
    / "Microsoft"
    / "WinGet"
    / "Packages"
    / "Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"
    / "ffmpeg-9.0-full_build"
    / "bin"
)

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "audio_pipeline.library",
    "charter_subsections": ["1A", "3A", "3B", "5A", "M1"],
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "timely",
    "risk_tier": 0,
    "tools": {
        "ffprobe": {
            "version": "9.0",
            "license": "GPL-3.0-or-later",
            "mode": "external-subprocess-only",
        },
        "soundfile": {
            "license": "BSD-3-Clause",
            "mode": "in-process",
        },
        "librosa": {
            "license": "ISC",
            "mode": "in-process",
        },
    },
}


class UnsafeAudioPathError(ValueError):
    """Raised when an audio path violates workspace confinement, traversal, or format checks."""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def check_cancelled(cancelled):
    if cancelled is not None and cancelled():
        raise InterruptedError("Local audio was stopped.")


def sha256_file(path: str | os.PathLike[str], *, cancelled=None) -> str:
    """Stream-compute SHA-256 hex digest of a local file without modifying it."""
    hasher = hashlib.sha256()
    with Path(path).open("rb") as fh:
        while True:
            check_cancelled(cancelled)
            chunk = fh.read(65536)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def private_audio_path(candidate: Path, *, captions: bool = False) -> Path:
    """Reserve room for Win32 decoders and sidecars before creating any new output.

    Only use this for generated names. A user-selected output path must never
    be silently changed. A compact name retains the original suffix and stays
    in the same already-selected directory.
    """
    if os.name != "nt":
        return candidate
    suffix = ".captions.json" if captions else candidate.suffix

    def fits(path):
        return len(str(path.with_suffix(suffix)).encode("utf-16-le")) < 520

    if fits(candidate):
        return candidate
    digest = hashlib.sha256(candidate.name.encode("utf-8")).hexdigest()
    for size in (24, 16, 12):
        compact = candidate.with_name(digest[:size] + candidate.suffix)
        if fits(compact):
            return compact
    raise ValueError("Choose a shorter private audio workspace path.")


def same_resolved_path(a: Path, b: Path) -> bool:
    """Case-aware path equality check safe across Windows and POSIX."""
    return os.path.normcase(str(a.resolve(strict=False))) == os.path.normcase(
        str(b.resolve(strict=False))
    )


def find_ffmpeg_binary(name: str = "ffmpeg") -> str | None:
    """Locate external ffmpeg/ffprobe executable on PATH or known WinGet install root."""
    if name not in {"ffmpeg", "ffprobe"}:
        raise ValueError(f"unsupported binary name: {name}")
    found = shutil.which(name)
    if found:
        return str(Path(found).resolve(strict=False))
    exe_name = f"{name}.exe" if os.name == "nt" else name
    candidate = _WINGET_FFMPEG_BIN / exe_name
    if candidate.is_file():
        return str(candidate.resolve(strict=False))
    return None


def run_external_media_tool(
    cmd: list[str],
    *,
    timeout: int = DEFAULT_SUBPROCESS_TIMEOUT,
    cancelled=None,
) -> subprocess.CompletedProcess[bytes]:
    """Execute an external media binary strictly under D13 GPL process isolation.

    Always runs with shell=False, check=False, and a bounded timeout.
    """
    if not isinstance(cmd, list) or not cmd or not all(isinstance(arg, str) for arg in cmd):
        raise ValueError("cmd must be a non-empty list of strings")
    if timeout <= 0 or timeout > 300:
        raise ValueError("timeout must be between 1 and 300 seconds")
    if cancelled is not None:
        from scaffold.capabilities.process_lease import launch

        check_cancelled(cancelled)
        until = time.monotonic() + timeout
        with launch(cmd, None, None, max_mib=2048, max_processes=8, stdout=subprocess.PIPE) as process:
            while True:
                check_cancelled(cancelled)
                if time.monotonic() >= until:
                    raise RuntimeError("The local audio operation timed out.")
                try:
                    raw, _ = process.communicate(timeout=.1)
                except subprocess.TimeoutExpired:
                    continue
                check_cancelled(cancelled)
                return subprocess.CompletedProcess(cmd, process.returncode, raw, b"")
    return subprocess.run(
        cmd,
        shell=False,
        check=False,
        capture_output=True,
        timeout=timeout,
    )


def _resolve_workspace_root(workspace_root: str | os.PathLike[str]) -> Path:
    if workspace_root is None:
        raise UnsafeAudioPathError("workspace_root is required")
    root_str = os.fspath(workspace_root)
    if not isinstance(root_str, str) or not root_str.strip():
        raise UnsafeAudioPathError("workspace_root is empty")
    if "\x00" in root_str:
        raise UnsafeAudioPathError("NUL byte in workspace_root")
    try:
        root = Path(root_str).resolve(strict=True)
    except OSError as exc:
        raise UnsafeAudioPathError(f"workspace_root does not exist: {root_str}") from exc
    if not root.is_dir():
        raise UnsafeAudioPathError(f"workspace_root is not a directory: {root}")
    return root


def _check_ancestors_within_root(candidate: Path, root: Path, raw_str: str) -> None:
    """Reject any symlink or junction along the candidate path escaping workspace_root."""
    # Walk from candidate up until reaching root (or filesystem root)
    probe = candidate
    checked = 0
    while checked < 128:
        checked += 1
        try:
            if probe.exists() or probe.is_symlink():
                probe_resolved = probe.resolve(strict=False)
                if not probe_resolved.is_relative_to(root):
                    raise PermissionError(
                        f"symlink or path component escapes workspace_root ({root}): {raw_str}"
                    )
        except OSError as exc:
            raise UnsafeAudioPathError(f"cannot inspect path component: {raw_str}") from exc
        if same_resolved_path(probe, root):
            break
        parent = probe.parent
        if parent == probe:
            break
        probe = parent


def validate_workspace_dir(
    path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    create: bool = False,
) -> Path:
    """Validate that a directory path is strictly confined within workspace_root."""
    if path is None:
        raise UnsafeAudioPathError("directory path is required")
    raw_str = os.fspath(path)
    if not isinstance(raw_str, str) or not raw_str.strip():
        raise UnsafeAudioPathError("empty directory path")
    if "\x00" in raw_str:
        raise UnsafeAudioPathError("NUL byte in directory path")

    raw_path = Path(raw_str)
    if ".." in raw_path.parts:
        raise UnsafeAudioPathError(f"path traversal component rejected: {raw_str}")

    root = _resolve_workspace_root(workspace_root)
    candidate = raw_path if raw_path.is_absolute() else (root / raw_path)

    _check_ancestors_within_root(candidate, root, raw_str)

    if candidate.exists():
        resolved = candidate.resolve(strict=True)
        if not resolved.is_relative_to(root):
            raise PermissionError(f"directory escapes workspace_root ({root}): {raw_str}")
        if not resolved.is_dir():
            raise UnsafeAudioPathError(f"path is not a directory: {resolved}")
        return resolved

    # Resolve deepest existing parent to guard against symlinked parents
    resolved = candidate.resolve(strict=False)
    if not resolved.is_relative_to(root):
        raise PermissionError(f"directory escapes workspace_root ({root}): {raw_str}")

    if create:
        resolved.mkdir(parents=True, exist_ok=True)
        resolved = resolved.resolve(strict=True)
        if not resolved.is_relative_to(root):
            raise PermissionError(f"created directory escapes workspace_root ({root}): {raw_str}")
    return resolved


def validate_audio_path(
    path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    must_exist: bool = True,
    allowed_exts: frozenset[str] = SUPPORTED_AUDIO_EXTS,
    max_bytes: int = MAX_AUDIO_BYTES,
) -> Path:
    """Validate and resolve a user-supplied audio path strictly within workspace_root.

    Rejects:
    - None, empty strings, or NUL bytes
    - Explicit '..' path traversal components
    - Symlinks, junctions, or external paths escaping workspace_root
    - Extensions outside the allowed audio allowlist (.wav/.flac/.mp3/.ogg/.m4a/.aac/.opus)
    - When must_exist=True: missing files, non-regular files, unreadable files, oversized files
    """
    if path is None:
        raise UnsafeAudioPathError("audio path is required")
    raw_str = os.fspath(path)
    if not isinstance(raw_str, str) or not raw_str.strip():
        raise UnsafeAudioPathError("empty audio path")
    if "\x00" in raw_str:
        raise UnsafeAudioPathError("NUL byte in audio path")

    raw_path = Path(raw_str)
    if ".." in raw_path.parts:
        raise UnsafeAudioPathError(f"path traversal component rejected: {raw_str}")

    root = _resolve_workspace_root(workspace_root)
    candidate = raw_path if raw_path.is_absolute() else (root / raw_path)

    _check_ancestors_within_root(candidate, root, raw_str)

    if must_exist:
        try:
            resolved = candidate.resolve(strict=True)
        except OSError as exc:
            raise UnsafeAudioPathError(f"unreadable or missing audio path: {raw_str}") from exc
        if not resolved.is_relative_to(root):
            raise PermissionError(
                f"audio path escapes workspace_root ({root}): {raw_str}"
            )
    else:
        resolved = candidate.resolve(strict=False)
        if not resolved.is_relative_to(root):
            raise PermissionError(
                f"audio output path escapes workspace_root ({root}): {raw_str}"
            )
        if candidate.is_symlink() and not resolved.is_relative_to(root):
            raise PermissionError(f"symlink escapes workspace_root: {raw_str}")

    ext = resolved.suffix.lower()
    if ext not in allowed_exts:
        raise UnsafeAudioPathError(
            f"unsupported audio extension '{ext or '(none)'}'; allowed: {sorted(allowed_exts)}"
        )

    if must_exist:
        try:
            st = resolved.stat()
        except OSError as exc:
            raise UnsafeAudioPathError(f"cannot stat audio path: {resolved}") from exc
        if not stat.S_ISREG(st.st_mode):
            raise UnsafeAudioPathError(f"not a regular file: {resolved}")
        if st.st_size > max_bytes:
            raise UnsafeAudioPathError(
                f"audio file exceeds size limit ({st.st_size} > {max_bytes} bytes): {resolved}"
            )
        if not os.access(resolved, os.R_OK):
            raise PermissionError(f"audio file is not readable: {resolved}")
        try:
            with resolved.open("rb") as fh:
                fh.read(1)
        except OSError as exc:
            raise PermissionError(f"audio file cannot be opened for reading: {resolved}") from exc

    return resolved


def load_audio_samples(
    resolved_path: Path,
    *,
    mono: bool = False,
    target_sr: int | None = None,
    cancelled=None,
) -> tuple[np.ndarray, int]:
    """Load local audio into float64 numpy array via soundfile, falling back to external ffmpeg.

    Returns:
      - If mono=True: 1D float64 ndarray of shape (n_samples,) and sample_rate.
      - If mono=False: 2D float64 ndarray of shape (n_samples, n_channels) and sample_rate.
    """
    import soundfile as sf

    data: np.ndarray
    sr: int
    check_cancelled(cancelled)
    try:
        data, sr = sf.read(str(resolved_path), dtype="float64", always_2d=True)
    except InterruptedError:
        raise
    except Exception:
        check_cancelled(cancelled)
        # Fallback: decode to temporary PCM WAV via external ffmpeg subprocess (D13)
        ffmpeg_exe = find_ffmpeg_binary("ffmpeg")
        if not ffmpeg_exe:
            raise RuntimeError(
                f"soundfile could not read {resolved_path.name} and external ffmpeg is unavailable"
            )
        with tempfile.TemporaryDirectory(prefix="hx-audio-decode-") as tmp_dir:
            tmp_wav = Path(tmp_dir) / "decoded.wav"
            proc = run_external_media_tool(
                [
                    ffmpeg_exe,
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-i",
                    str(resolved_path),
                    "-c:a",
                    "pcm_s16le",
                    str(tmp_wav),
                ],
                timeout=DEFAULT_SUBPROCESS_TIMEOUT,
                cancelled=cancelled,
            )
            if proc.returncode != 0 or not tmp_wav.is_file():
                err = proc.stderr.decode("utf-8", errors="replace").strip()
                raise RuntimeError(
                    f"external ffmpeg failed to decode {resolved_path.name} ({proc.returncode}): {err}"
                )
            data, sr = sf.read(str(tmp_wav), dtype="float64", always_2d=True)

    check_cancelled(cancelled)
    if mono:
        arr = np.mean(data, axis=1, dtype=np.float64) if data.shape[1] > 1 else data[:, 0].copy()
        if target_sr is not None and target_sr > 0 and sr != target_sr and arr.size > 0:
            import librosa

            arr = librosa.resample(arr, orig_sr=sr, target_sr=target_sr).astype(np.float64)
            sr = int(target_sr)
        return arr, int(sr)

    if target_sr is not None and target_sr > 0 and sr != target_sr and data.shape[0] > 0:
        from scipy.signal import resample

        new_len = max(1, int(round(data.shape[0] * (target_sr / sr))))
        data = resample(data, new_len, axis=0).astype(np.float64)
        sr = int(target_sr)
    return data, int(sr)


def _probe_with_ffprobe(resolved: Path) -> dict[str, Any] | None:
    """Run external ffprobe subprocess to inspect stream and container metadata."""
    ffprobe_exe = find_ffmpeg_binary("ffprobe")
    if not ffprobe_exe:
        return None
    proc = run_external_media_tool(
        [
            ffprobe_exe,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(resolved),
        ],
        timeout=DEFAULT_SUBPROCESS_TIMEOUT,
    )
    if proc.returncode != 0:
        return None
    try:
        payload = json.loads(proc.stdout.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return None

    streams = payload.get("streams") or []
    audio_stream = next(
        (s for s in streams if s.get("codec_type") == "audio"),
        None,
    )
    fmt_info = payload.get("format") or {}
    if not audio_stream and not fmt_info:
        return None

    duration_raw = (audio_stream or {}).get("duration") or fmt_info.get("duration")
    sr_raw = (audio_stream or {}).get("sample_rate")
    ch_raw = (audio_stream or {}).get("channels")
    fmt_name = fmt_info.get("format_name") or resolved.suffix.lstrip(".").lower()

    duration_s = float(duration_raw) if duration_raw is not None else None
    sample_rate = int(sr_raw) if sr_raw is not None else None
    channels = int(ch_raw) if ch_raw is not None else None
    return {
        "duration_s": duration_s,
        "sample_rate": sample_rate,
        "channels": channels,
        "format": str(fmt_name).split(",")[0].lower(),
        "codec": (audio_stream or {}).get("codec_name"),
    }


def _probe_with_soundfile(resolved: Path) -> dict[str, Any] | None:
    try:
        import soundfile as sf

        info = sf.info(str(resolved))
        return {
            "duration_s": float(info.duration),
            "sample_rate": int(info.samplerate),
            "channels": int(info.channels),
            "format": str(info.format).lower(),
            "subtype": str(info.subtype),
        }
    except Exception:
        return None


def _probe_with_wave(resolved: Path) -> dict[str, Any] | None:
    if resolved.suffix.lower() != ".wav":
        return None
    try:
        with wave.open(str(resolved), "rb") as wf:
            sr = wf.getframerate()
            frames = wf.getnframes()
            channels = wf.getnchannels()
            duration_s = float(frames / sr) if sr > 0 else 0.0
            return {
                "duration_s": duration_s,
                "sample_rate": int(sr),
                "channels": int(channels),
                "format": "wav",
            }
    except Exception:
        return None


def _estimate_tempo_bpm(resolved: Path) -> float:
    import librosa

    try:
        y, sr = load_audio_samples(resolved, mono=True)
    except Exception:
        return 0.0
    if y.size == 0 or float(np.max(np.abs(y))) < 1e-8:
        return 0.0
    try:
        tempo, _beats = librosa.beat.beat_track(y=y.astype(np.float32), sr=sr)
        tempo_arr = np.asarray(tempo, dtype=np.float64).reshape(-1)
        bpm = float(tempo_arr[0]) if tempo_arr.size > 0 else 0.0
        if not math.isfinite(bpm) or bpm < 0.0:
            return 0.0
        return round(bpm, 2)
    except Exception:
        return 0.0


def inspect_track(
    path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
) -> dict[str, Any]:
    """Inspect an arbitrary local audio file confined inside workspace_root.

    Reads duration_s, sample_rate, channels, format, and sha256 via soundfile +
    external ffprobe subprocess (falling back cleanly to soundfile/wave), plus
    estimated tempo_bpm via librosa.beat.beat_track.
    """
    resolved = validate_audio_path(path, workspace_root, must_exist=True)
    file_sha = sha256_file(resolved)
    size_bytes = resolved.stat().st_size

    ffprobe_meta = _probe_with_ffprobe(resolved)
    sf_meta = _probe_with_soundfile(resolved)
    wave_meta = None if (ffprobe_meta or sf_meta) else _probe_with_wave(resolved)

    sources: list[str] = []
    if ffprobe_meta:
        sources.append("ffprobe")
    if sf_meta:
        sources.append("soundfile")
    if wave_meta:
        sources.append("wave")
    if not sources:
        raise RuntimeError(f"unable to inspect audio metadata for {resolved.name}")

    primary = sf_meta or ffprobe_meta or wave_meta
    assert primary is not None

    duration_s = (
        ffprobe_meta["duration_s"]
        if ffprobe_meta and ffprobe_meta.get("duration_s") is not None
        else primary["duration_s"]
    )
    sample_rate = (
        sf_meta["sample_rate"]
        if sf_meta and sf_meta.get("sample_rate")
        else (
            ffprobe_meta["sample_rate"]
            if ffprobe_meta and ffprobe_meta.get("sample_rate")
            else primary["sample_rate"]
        )
    )
    channels = (
        sf_meta["channels"]
        if sf_meta and sf_meta.get("channels")
        else (
            ffprobe_meta["channels"]
            if ffprobe_meta and ffprobe_meta.get("channels")
            else primary["channels"]
        )
    )
    fmt = (
        ffprobe_meta["format"]
        if ffprobe_meta and ffprobe_meta.get("format")
        else primary.get("format") or resolved.suffix.lstrip(".").lower()
    )

    tempo_bpm = _estimate_tempo_bpm(resolved)
    inspector = "+".join(sources)

    return {
        "path": str(resolved),
        "file_name": resolved.name,
        "duration_s": round(float(duration_s), 6),
        "sample_rate": int(sample_rate),
        "channels": int(channels),
        "format": str(fmt).lower(),
        "sha256": file_sha,
        "tempo_bpm": tempo_bpm,
        "size_bytes": int(size_bytes),
        "inspector": inspector,
        "data_class": DATA_CLASS_MAX,
        "handsfree_level": HANDSFREE_LEVEL,
        "provenance": {
            "rule_id": "audio_pipeline.library.inspect_track",
            "why_plain": (
                f"Inspected local audio track {resolved.name} via {inspector} "
                f"with librosa tempo estimation."
            ),
            "signals": [
                {"name": "sha256", "value": file_sha},
                {"name": "inspector", "value": inspector},
                {"name": "duration_s", "value": round(float(duration_s), 4)},
                {"name": "tempo_bpm", "value": tempo_bpm},
            ],
            "ts": utc_now_iso(),
        },
    }


class PlaybackQueue:
    """Finite bounded audio playback queue (Charter 1A: max_items=100, end_of_queue marker).

    Never loops through the queue infinitely; advancing past the last item enters
    the explicit end_of_queue state.
    """

    def __init__(
        self,
        *,
        max_items: int = MAX_QUEUE_ITEMS,
        workspace_root: str | os.PathLike[str] | None = None,
    ) -> None:
        if not isinstance(max_items, int) or max_items < 1 or max_items > MAX_QUEUE_ITEMS:
            raise ValueError(
                f"max_items must be an integer between 1 and {MAX_QUEUE_ITEMS} (Charter 1A)"
            )
        self.max_items = max_items
        self.workspace_root = (
            _resolve_workspace_root(workspace_root) if workspace_root is not None else None
        )
        self._items: list[dict[str, Any]] = []
        self._current_index: int | None = None
        self._end_of_queue: bool = True
        self._loop: dict[str, float] | None = None
        self._speed: float = 1.0

    @property
    def end_of_queue(self) -> bool:
        return self._end_of_queue

    @property
    def current_index(self) -> int | None:
        return self._current_index

    @property
    def speed(self) -> float:
        return self._speed

    @property
    def loop(self) -> dict[str, float] | None:
        return dict(self._loop) if self._loop is not None else None

    def __len__(self) -> int:
        return len(self._items)

    def current(self) -> dict[str, Any] | None:
        if self._end_of_queue or self._current_index is None:
            return None
        if 0 <= self._current_index < len(self._items):
            return dict(self._items[self._current_index])
        return None

    def add(
        self,
        track: str | os.PathLike[str] | dict[str, Any],
        *,
        workspace_root: str | os.PathLike[str] | None = None,
    ) -> dict[str, Any]:
        """Append a validated audio track to the finite queue."""
        if len(self._items) >= self.max_items:
            raise ValueError(
                f"PlaybackQueue reached finite limit of {self.max_items} items (Charter 1A)"
            )

        ws = workspace_root if workspace_root is not None else self.workspace_root

        if isinstance(track, dict):
            raw_path = track.get("path")
            if raw_path is None:
                raise ValueError("track dict must contain 'path'")
            if ws is not None:
                resolved = validate_audio_path(raw_path, ws, must_exist=True)
                entry = dict(track)
                entry["path"] = str(resolved)
                entry.setdefault("file_name", resolved.name)
            else:
                path_str = str(raw_path)
                if ".." in Path(path_str).parts or "\x00" in path_str:
                    raise UnsafeAudioPathError(f"unsafe track path: {path_str}")
                if Path(path_str).suffix.lower() not in SUPPORTED_AUDIO_EXTS:
                    raise UnsafeAudioPathError(f"unsupported audio extension: {path_str}")
                entry = dict(track)
        else:
            if ws is not None:
                resolved = validate_audio_path(track, ws, must_exist=True)
                entry = {
                    "path": str(resolved),
                    "file_name": resolved.name,
                }
            else:
                path_str = os.fspath(track)
                if not isinstance(path_str, str) or not path_str.strip() or "\x00" in path_str:
                    raise UnsafeAudioPathError("invalid track path")
                p = Path(path_str)
                if ".." in p.parts:
                    raise UnsafeAudioPathError(f"path traversal rejected: {path_str}")
                if p.suffix.lower() not in SUPPORTED_AUDIO_EXTS:
                    raise UnsafeAudioPathError(f"unsupported audio extension: {path_str}")
                entry = {
                    "path": str(p),
                    "file_name": p.name,
                }

        self._items.append(entry)
        if self._current_index is None and len(self._items) == 1:
            self._current_index = 0
            self._end_of_queue = False
        return dict(entry)

    def remove(self, index: int) -> dict[str, Any]:
        """Remove an item by 0-based index while keeping cursor state consistent."""
        if not isinstance(index, int) or index < 0 or index >= len(self._items):
            raise IndexError(f"queue index out of range: {index}")
        removed = self._items.pop(index)
        if not self._items:
            self._current_index = None
            self._end_of_queue = True
        elif self._current_index is not None:
            if index < self._current_index:
                self._current_index -= 1
            elif index == self._current_index:
                if self._current_index >= len(self._items):
                    self._current_index = None
                    self._end_of_queue = True
        return dict(removed)

    def next(self) -> dict[str, Any] | None:
        """Advance to the next item, stopping at the finite END_OF_QUEUE marker."""
        if not self._items or self._end_of_queue or self._current_index is None:
            self._current_index = None
            self._end_of_queue = True
            return None
        if self._current_index + 1 < len(self._items):
            self._current_index += 1
            return dict(self._items[self._current_index])
        self._current_index = None
        self._end_of_queue = True
        return None

    def prev(self) -> dict[str, Any] | None:
        """Move to the previous item without wrapping past index 0."""
        if not self._items:
            self._current_index = None
            self._end_of_queue = True
            return None
        if self._end_of_queue or self._current_index is None:
            self._current_index = len(self._items) - 1
            self._end_of_queue = False
            return dict(self._items[self._current_index])
        if self._current_index > 0:
            self._current_index -= 1
        return dict(self._items[self._current_index])

    def set_loop(self, start_s: float | None, end_s: float | None) -> dict[str, float] | None:
        """Configure a bounded A-B loop region (or clear with None, None)."""
        if start_s is None and end_s is None:
            self._loop = None
            return None
        if start_s is None or end_s is None:
            raise ValueError("both start_s and end_s must be provided, or both None to clear")
        try:
            start_f = float(start_s)
            end_f = float(end_s)
        except (TypeError, ValueError) as exc:
            raise ValueError("loop bounds must be numeric") from exc
        if not (math.isfinite(start_f) and math.isfinite(end_f)):
            raise ValueError("loop bounds must be finite numbers")
        if start_f < 0.0:
            raise ValueError("loop start_s must be >= 0")
        if end_f <= start_f:
            raise ValueError("loop end_s must be strictly greater than start_s")
        self._loop = {"start_s": start_f, "end_s": end_f}
        return dict(self._loop)

    def set_speed(self, rate: float) -> float:
        """Set playback speed rate within bounded [0.5, 2.0]."""
        try:
            rate_f = float(rate)
        except (TypeError, ValueError) as exc:
            raise ValueError("speed rate must be numeric") from exc
        if not math.isfinite(rate_f) or rate_f < 0.5 or rate_f > 2.0:
            raise ValueError("speed rate must be within [0.5, 2.0]")
        self._speed = rate_f
        return self._speed

    def to_dict(self) -> dict[str, Any]:
        return {
            "items": [dict(item) for item in self._items],
            "count": len(self._items),
            "max_items": self.max_items,
            "current_index": self._current_index,
            "current_item": self.current(),
            "end_of_queue": self._end_of_queue,
            "end_of_queue_marker": END_OF_QUEUE_MARKER,
            "finite_container": True,
            "loop": dict(self._loop) if self._loop is not None else None,
            "speed": self._speed,
            "data_class": DATA_CLASS_MAX,
            "handsfree_level": HANDSFREE_LEVEL,
        }
