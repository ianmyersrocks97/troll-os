"""Non-destructive reversible audio edit list with JSON serialization and external FFmpeg render.

Charter enforcement:
- 1A (Finite containers): Operation stack and loop repetitions are strictly bounded.
- 3A (On-device state): All audio DSP and rendering stay on-device (P0 audio never leaves).
- 3B (Graceful degradation): 100% offline; zero network calls.
- 5A (Inspectable triggers): Every render emits a provenance record with source/output
  SHA-256 hashes and the exact ordered operation list applied.
- M1 (One door): Never plays audio directly or overwrites originals; emits structured
  render receipts suitable for membrane delivery.
- D13 (GPL boundary): External FFmpeg runs only as a separate process without a shell.
"""
from __future__ import annotations

import copy
import json
import math
import os
from pathlib import Path
import tempfile
from typing import Any

import numpy as np
import soundfile as sf

from scaffold.audio_pipeline.library import (
    DATA_CLASS_MAX,
    EXPORT_AUDIO_EXTS,
    HANDSFREE_LEVEL,
    MAX_AUDIO_BYTES,
    check_cancelled as _live,
    find_ffmpeg_binary,
    load_audio_samples,
    run_external_media_tool,
    same_resolved_path,
    sha256_file,
    utc_now_iso,
    validate_audio_path,
)

MAX_EDIT_OPS = 256
MAX_LOOP_COUNT = 64
SUPPORTED_OPS = frozenset({"trim", "gain_db", "fade", "loop", "speed", "mix"})

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "audio_pipeline.edit_list",
    "charter_subsections": ["1A", "3A", "3B", "5A", "M1"],
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "timely",
    "risk_tier": 1,
    "reversible": True,
    "tools": {
        "ffmpeg": {
            "version": "9.0",
            "license": "GPL-3.0-or-later",
            "mode": "external-subprocess-only",
        },
        "numpy": {"license": "BSD-3-Clause", "mode": "in-process"},
        "scipy": {"license": "BSD-3-Clause", "mode": "in-process"},
        "soundfile": {"license": "BSD-3-Clause", "mode": "in-process"},
    },
}


def _require_finite_float(value: Any, name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a finite number")
    try:
        out = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a finite number") from exc
    if not math.isfinite(out):
        raise ValueError(f"{name} must be finite")
    return out


def _validate_op(
    op: dict[str, Any],
    *,
    workspace_root: Path,
) -> dict[str, Any]:
    if not isinstance(op, dict):
        raise ValueError("edit op must be a dict")
    kind = op.get("op")
    if not isinstance(kind, str) or kind not in SUPPORTED_OPS:
        raise ValueError(f"unsupported op '{kind}'; supported: {sorted(SUPPORTED_OPS)}")

    if kind == "trim":
        start_s = _require_finite_float(op.get("start_s"), "start_s")
        end_s = _require_finite_float(op.get("end_s"), "end_s")
        if start_s < 0.0:
            raise ValueError("trim start_s must be >= 0")
        if end_s <= start_s:
            raise ValueError("trim end_s must be > start_s")
        return {"op": "trim", "start_s": start_s, "end_s": end_s}

    if kind == "gain_db":
        db = _require_finite_float(op.get("db"), "db")
        if db < -96.0 or db > 36.0:
            raise ValueError("gain_db db must be within [-96.0, 36.0]")
        return {"op": "gain_db", "db": db}

    if kind == "fade":
        in_s = _require_finite_float(op.get("in_s", 0.0), "in_s")
        out_s = _require_finite_float(op.get("out_s", 0.0), "out_s")
        if in_s < 0.0 or out_s < 0.0:
            raise ValueError("fade in_s and out_s must be >= 0")
        return {"op": "fade", "in_s": in_s, "out_s": out_s}

    if kind == "loop":
        count = op.get("count")
        if isinstance(count, bool) or not isinstance(count, int):
            raise ValueError("loop count must be an integer")
        if count < 1 or count > MAX_LOOP_COUNT:
            raise ValueError(f"loop count must be between 1 and {MAX_LOOP_COUNT}")
        return {"op": "loop", "count": count}

    if kind == "speed":
        rate = _require_finite_float(op.get("rate"), "rate")
        if rate < 0.25 or rate > 4.0:
            raise ValueError("speed rate must be within [0.25, 4.0]")
        return {"op": "speed", "rate": rate}

    if kind == "mix":
        other_raw = op.get("other_path")
        resolved_other = validate_audio_path(other_raw, workspace_root, must_exist=True)
        mix_db = _require_finite_float(op.get("mix_db", 0.0), "mix_db")
        if mix_db < -96.0 or mix_db > 24.0:
            raise ValueError("mix mix_db must be within [-96.0, 24.0]")
        return {"op": "mix", "other_path": str(resolved_other), "mix_db": mix_db}

    raise ValueError(f"unsupported op: {kind}")  # pragma: no cover


def _apply_op(
    audio: np.ndarray,
    sr: int,
    op: dict[str, Any],
    *,
    workspace_root: Path,
    cancelled=None,
) -> np.ndarray:
    """Apply a single validated non-destructive DSP operation to float64 2D audio."""
    kind = op["op"]
    n_samples, n_channels = audio.shape

    def check_size(frames, channels=n_channels):
        # A short, valid stack of loop or slow-down gestures otherwise grows
        # geometrically before the next cancellation poll can run.
        if frames * channels * np.dtype(np.float64).itemsize > MAX_AUDIO_BYTES:
            raise ValueError("The expanded audio would exceed the workspace limit. Shorten the edit.")

    if kind == "trim":
        start_idx = int(round(op["start_s"] * sr))
        end_idx = int(round(op["end_s"] * sr))
        start_idx = max(0, start_idx)
        end_idx = min(n_samples, end_idx)
        if start_idx >= end_idx:
            raise ValueError(
                f"trim [{op['start_s']}, {op['end_s']}] produced empty audio for duration {n_samples / sr:.4f}s"
            )
        return audio[start_idx:end_idx, :].copy()

    if kind == "gain_db":
        factor = 10.0 ** (op["db"] / 20.0)
        return (audio * factor).astype(np.float64)

    if kind == "fade":
        out = audio.copy()
        in_samples = min(n_samples, int(round(op["in_s"] * sr)))
        out_samples = min(n_samples, int(round(op["out_s"] * sr)))
        if in_samples > 0:
            ramp_in = np.linspace(0.0, 1.0, in_samples, dtype=np.float64)[:, np.newaxis]
            out[:in_samples, :] *= ramp_in
        if out_samples > 0:
            ramp_out = np.linspace(1.0, 0.0, out_samples, dtype=np.float64)[:, np.newaxis]
            out[n_samples - out_samples :, :] *= ramp_out
        return out

    if kind == "loop":
        check_size(n_samples * op["count"])
        return np.tile(audio, (op["count"], 1))

    if kind == "speed":
        new_len = max(1, int(round(n_samples / op["rate"])))
        check_size(new_len)
        if new_len == n_samples:
            return audio.copy()
        from scipy.signal import resample

        return resample(audio, new_len, axis=0).astype(np.float64)

    if kind == "mix":
        other_resolved = validate_audio_path(op["other_path"], workspace_root, must_exist=True)
        other, other_sr = load_audio_samples(other_resolved, mono=False, target_sr=sr, cancelled=cancelled)
        _live(cancelled)
        if other_sr != sr and other.shape[0] > 0:
            from scipy.signal import resample

            new_len = max(1, int(round(other.shape[0] * (sr / other_sr))))
            other = resample(other, new_len, axis=0).astype(np.float64)

        # Match channel counts cleanly
        target_channels = max(n_channels, other.shape[1])
        check_size(max(n_samples, other.shape[0]), target_channels)
        base = audio
        if base.shape[1] < target_channels:
            base = np.repeat(base, target_channels // base.shape[1], axis=1)
        if other.shape[1] < target_channels:
            other = np.repeat(other, target_channels // other.shape[1], axis=1)
        elif other.shape[1] > target_channels:
            other = other[:, :target_channels]

        other_scaled = other * (10.0 ** (op["mix_db"] / 20.0))
        max_len = max(base.shape[0], other_scaled.shape[0])
        mixed = np.zeros((max_len, target_channels), dtype=np.float64)
        mixed[: base.shape[0], :] += base
        mixed[: other_scaled.shape[0], :] += other_scaled
        return mixed

    raise ValueError(f"unsupported op: {kind}")  # pragma: no cover


def _encode_output_via_ffmpeg(
    audio: np.ndarray,
    sr: int,
    output_resolved: Path,
    *,
    cancelled=None,
) -> str:
    """Export rendered float64 2D audio via external FFmpeg 9.0 subprocess (WAV/FLAC/MP3/OGG)."""
    ext = output_resolved.suffix.lower()
    _live(cancelled)
    clipped = np.clip(audio, -1.0, 1.0)
    ffmpeg_exe = find_ffmpeg_binary("ffmpeg")

    if not ffmpeg_exe:
        if ext in {".wav", ".flac"}:
            subtype = "PCM_16" if ext == ".wav" else "PCM_16"
            sf.write(str(output_resolved), clipped, sr, subtype=subtype)
            _live(cancelled)
            return "soundfile"
        raise RuntimeError(
            f"external ffmpeg binary is required to export '{ext}' audio"
        )

    with tempfile.TemporaryDirectory(prefix="hx-edit-render-") as tmp_dir:
        tmp_wav = Path(tmp_dir) / "rendered.wav"
        _live(cancelled)
        sf.write(str(tmp_wav), clipped, sr, subtype="PCM_16")
        _live(cancelled)

        cmd = [
            ffmpeg_exe,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(tmp_wav),
        ]
        if ext == ".wav":
            cmd.extend(["-c:a", "pcm_s16le"])
        elif ext == ".flac":
            cmd.extend(["-c:a", "flac"])
        elif ext == ".mp3":
            cmd.extend(["-c:a", "libmp3lame", "-q:a", "2"])
        elif ext == ".ogg":
            cmd.extend(["-c:a", "libvorbis", "-q:a", "5"])
        else:
            raise ValueError(f"unsupported export extension: {ext}")
        cmd.append(str(output_resolved))

        proc = run_external_media_tool(cmd, cancelled=cancelled)
        if proc.returncode != 0 or not output_resolved.is_file():
            err = proc.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(
                f"external ffmpeg export failed ({proc.returncode}) for {output_resolved.name}: {err}"
            )
    return "ffmpeg-external-subprocess"


class ReversibleEditList:
    """Serializable, non-destructive audio edit list with undo/redo and safe rendering."""

    def __init__(
        self,
        source_path: str | os.PathLike[str],
        workspace_root: str | os.PathLike[str],
        *,
        ops: list[dict[str, Any]] | None = None,
        redo_stack: list[dict[str, Any]] | None = None,
    ) -> None:
        self.workspace_root = Path(workspace_root).resolve(strict=True)
        self.source_path = validate_audio_path(source_path, self.workspace_root, must_exist=True)
        self.source_sha256 = sha256_file(self.source_path)
        self._ops: list[dict[str, Any]] = []
        self._redo_stack: list[dict[str, Any]] = []
        self._undo_groups: list[int] = []
        self._redo_groups: list[int] = []

        if ops is not None:
            for op in ops:
                self.add_op(op)
        if redo_stack is not None:
            for op in redo_stack:
                if len(self._ops) + len(self._redo_stack) >= MAX_EDIT_OPS:
                    raise ValueError(f"redo stack exceeds maximum of {MAX_EDIT_OPS} ops")
                self._redo_stack.append(_validate_op(op, workspace_root=self.workspace_root))
                self._redo_groups.append(1)

    def add_op(self, op: dict[str, Any]) -> dict[str, Any]:
        """Validate and push a non-destructive operation, clearing the redo stack."""
        return self.add_group([op])[0]

    def add_group(self, ops: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Keep a single user gesture reversible even when it expands to several DSP operations."""
        if not ops or len(self._ops) + len(ops) > MAX_EDIT_OPS:
            raise ValueError(
                f"ReversibleEditList reached finite limit of {MAX_EDIT_OPS} operations (Charter 1A)"
            )
        validated = [_validate_op(op, workspace_root=self.workspace_root) for op in ops]
        self._ops.extend(validated)
        self._undo_groups.append(len(validated))
        self._redo_stack.clear()
        self._redo_groups.clear()
        return copy.deepcopy(validated)

    def undo(self) -> dict[str, Any] | None:
        """Pop the most recent operation onto the redo stack."""
        if not self._ops:
            return None
        count = self._undo_groups.pop()
        group = self._ops[-count:]
        del self._ops[-count:]
        self._redo_stack.extend(reversed(group))
        self._redo_groups.append(count)
        return copy.deepcopy(group[0] if count == 1 else {"op": "group", "ops": group})

    def redo(self) -> dict[str, Any] | None:
        """Re-apply the most recently undone operation."""
        if not self._redo_stack:
            return None
        count = self._redo_groups.pop()
        group = [self._redo_stack.pop() for _ in range(count)]
        self._ops.extend(group)
        self._undo_groups.append(count)
        return copy.deepcopy(group[0] if count == 1 else {"op": "group", "ops": group})

    def preview_ops(self) -> list[dict[str, Any]]:
        """Return a detached copy of active operations in application order."""
        return copy.deepcopy(self._ops)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": "audio-reversible-edit-list-v1",
            "source_path": str(self.source_path),
            "source_sha256": self.source_sha256,
            "workspace_root": str(self.workspace_root),
            "ops": copy.deepcopy(self._ops),
            "redo_stack": copy.deepcopy(self._redo_stack),
            "undo_groups": list(self._undo_groups),
            "redo_groups": list(self._redo_groups),
            "reversible": True,
            "data_class": DATA_CLASS_MAX,
            "handsfree_level": HANDSFREE_LEVEL,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2)

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        *,
        workspace_root: str | os.PathLike[str] | None = None,
    ) -> "ReversibleEditList":
        if not isinstance(data, dict):
            raise ValueError("edit list payload must be a dict")
        ws = workspace_root if workspace_root is not None else data.get("workspace_root")
        if ws is None:
            raise ValueError("workspace_root is required to deserialize ReversibleEditList")
        source_path = data.get("source_path")
        if source_path is None:
            raise ValueError("source_path is required to deserialize ReversibleEditList")
        result = cls(
            source_path=source_path,
            workspace_root=ws,
            ops=data.get("ops") or [],
            redo_stack=data.get("redo_stack") or [],
        )
        for field, widths in (("undo_groups", result._undo_groups), ("redo_groups", result._redo_groups)):
            if field in data:
                values = data[field]
                if (not isinstance(values, list) or len(values) > MAX_EDIT_OPS
                        or any(type(v) is not int or v < 1 for v in values) or sum(values) != len(widths)):
                    raise ValueError("Invalid audio edit group boundaries")
                widths[:] = values
        return result

    @classmethod
    def from_json(
        cls,
        raw: str,
        *,
        workspace_root: str | os.PathLike[str] | None = None,
    ) -> "ReversibleEditList":
        data = json.loads(raw)
        return cls.from_dict(data, workspace_root=workspace_root)

    def render(
        self,
        output_path: str | os.PathLike[str],
        workspace_root: str | os.PathLike[str],
        *,
        cancelled=None,
    ) -> dict[str, Any]:
        """Render the current non-destructive edit stack to a new audio file.

        Refuses overwriting source_path or any mix input path, and verifies that
        all input SHA-256 digests remain unchanged after rendering.
        """
        _live(cancelled)
        ws_root = Path(workspace_root).resolve(strict=True)
        source_resolved = validate_audio_path(self.source_path, ws_root, must_exist=True)
        output_resolved = validate_audio_path(
            output_path,
            ws_root,
            must_exist=False,
            allowed_exts=EXPORT_AUDIO_EXTS,
        )

        # Refuse overwriting the original source file
        if same_resolved_path(output_resolved, source_resolved):
            raise ValueError(
                f"refusing to overwrite original source audio file: {source_resolved}"
            )

        # Validate all mix inputs and refuse overwriting any of them
        mix_inputs: list[tuple[Path, str]] = []
        for op in self._ops:
            _live(cancelled)
            if op["op"] == "mix":
                mix_resolved = validate_audio_path(op["other_path"], ws_root, must_exist=True)
                if same_resolved_path(output_resolved, mix_resolved):
                    raise ValueError(
                        f"refusing to overwrite mix input audio file: {mix_resolved}"
                    )
                mix_inputs.append((mix_resolved, sha256_file(mix_resolved, cancelled=cancelled)))

        pre_source_sha = sha256_file(source_resolved, cancelled=cancelled)
        _live(cancelled)
        audio, sr = load_audio_samples(source_resolved, mono=False, cancelled=cancelled)

        for op in self._ops:
            _live(cancelled)
            audio = _apply_op(audio, sr, op, workspace_root=ws_root, cancelled=cancelled)

        _live(cancelled)
        output_resolved.parent.mkdir(parents=True, exist_ok=True)
        encoder = _encode_output_via_ffmpeg(audio, sr, output_resolved, cancelled=cancelled)
        _live(cancelled)

        # Post-render integrity verification: originals MUST be untouched
        post_source_sha = sha256_file(source_resolved, cancelled=cancelled)
        if post_source_sha != pre_source_sha:
            raise RuntimeError("integrity violation: source audio SHA-256 changed during render")
        for mix_resolved, pre_mix_sha in mix_inputs:
            _live(cancelled)
            if sha256_file(mix_resolved, cancelled=cancelled) != pre_mix_sha:
                raise RuntimeError(
                    f"integrity violation: mix input SHA-256 changed during render: {mix_resolved}"
                )

        output_sha = sha256_file(output_resolved, cancelled=cancelled)
        _live(cancelled)
        duration_s = float(audio.shape[0] / sr) if sr > 0 else 0.0
        ops_snapshot = self.preview_ops()

        return {
            "output_path": str(output_resolved),
            "sha256": output_sha,
            "source_path": str(source_resolved),
            "source_sha256": post_source_sha,
            "duration_s": round(duration_s, 6),
            "sample_rate": int(sr),
            "channels": int(audio.shape[1]),
            "format": output_resolved.suffix.lstrip(".").lower(),
            "ops_applied": ops_snapshot,
            "reversible": True,
            "encoder": encoder,
            "data_class": DATA_CLASS_MAX,
            "handsfree_level": HANDSFREE_LEVEL,
            "provenance": {
                "rule_id": "audio_pipeline.edit_list.render",
                "why_plain": (
                    f"Rendered {len(ops_snapshot)} reversible edit(s) from "
                    f"{source_resolved.name} to {output_resolved.name} with original preserved."
                ),
                "signals": [
                    {"name": "source_sha256", "value": post_source_sha},
                    {"name": "output_sha256", "value": output_sha},
                    {"name": "ops_count", "value": len(ops_snapshot)},
                    {"name": "encoder", "value": encoder},
                ],
                "ts": utc_now_iso(),
            },
        }
