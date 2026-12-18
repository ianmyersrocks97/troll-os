"""Monophonic hum-to-note pitch extraction (librosa.pyin) and harmonic WAV loop synthesis.

Charter enforcement:
- 1A (Finite containers): Extracted note event lists and synthesized loop duration are
  strictly bounded.
- 3A (On-device state): P0 audio is analyzed strictly locally on CPU with zero egress.
- 3B (Graceful degradation): 100% offline; zero network calls.
- 5A (Inspectable triggers): Returns structured provenance naming the pitch detector,
  source SHA-256, and note count.
- M1 (One door): Never plays audio directly or overwrites originals; emits structured
  analysis and artifact receipts for membrane delivery.
"""
from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any

import librosa
import numpy as np
from scipy.ndimage import median_filter
import soundfile as sf

from scaffold.audio_pipeline.library import (
    DATA_CLASS_MAX,
    HANDSFREE_LEVEL,
    load_audio_samples,
    same_resolved_path,
    sha256_file,
    utc_now_iso,
    validate_audio_path,
)

ANALYSIS_SR = 22050
SYNTH_SR = 44100
HOP_LENGTH = 256
FRAME_LENGTH = 2048
MIN_NOTE_DURATION_S = 0.08
MAX_NOTES = 512
MAX_SYNTH_DURATION_S = 120.0

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "audio_pipeline.hum_to_note",
    "charter_subsections": ["1A", "3A", "3B", "5A", "M1"],
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "timely",
    "risk_tier": 1,
    "tools": {
        "librosa": {"version": "0.11.0", "license": "ISC", "mode": "in-process"},
        "scipy": {"license": "BSD-3-Clause", "mode": "in-process"},
        "soundfile": {"license": "BSD-3-Clause", "mode": "in-process"},
    },
}


def _estimate_melody_bpm(
    y: np.ndarray,
    sr: int,
    notes: list[dict[str, Any]],
) -> float:
    """Estimate tempo in BPM using librosa.beat.beat_track with IOI fallback for pure tones."""
    bpm = 0.0
    if y.size > 0 and float(np.max(np.abs(y))) >= 1e-8:
        try:
            tempo, _beats = librosa.beat.beat_track(y=y.astype(np.float32), sr=sr)
            tempo_arr = np.asarray(tempo, dtype=np.float64).reshape(-1)
            if tempo_arr.size > 0 and math.isfinite(float(tempo_arr[0])):
                bpm = float(tempo_arr[0])
        except Exception:
            bpm = 0.0

    if bpm <= 0.0 and len(notes) >= 2:
        starts = [float(n["start_s"]) for n in notes]
        iois = [b - a for a, b in zip(starts, starts[1:]) if (b - a) > 0.05]
        if iois:
            median_ioi = float(np.median(iois))
            if median_ioi > 0.0:
                bpm = max(40.0, min(240.0, 60.0 / median_ioi))

    if bpm <= 0.0 and notes:
        bpm = 120.0

    return round(float(bpm), 2)


def _segment_voiced_notes(
    f0: np.ndarray,
    voiced_flag: np.ndarray,
    sr: int,
    hop_length: int,
    total_duration_s: float,
) -> list[dict[str, Any]]:
    """Segment contiguous voiced f0 tracks into quantized note events."""
    n_frames = len(f0)
    if n_frames == 0:
        return []

    voiced = np.asarray(voiced_flag, dtype=bool) & np.isfinite(f0) & (f0 > 0.0)
    midi_frames = np.full(n_frames, -1, dtype=np.int32)
    voiced_indices = np.flatnonzero(voiced)
    if voiced_indices.size == 0:
        return []

    midi_float = librosa.hz_to_midi(f0[voiced_indices])
    midi_frames[voiced_indices] = np.rint(midi_float).astype(np.int32)

    # Bridge 1-frame unvoiced dropouts inside steady pitch regions
    for idx in range(1, n_frames - 1):
        if midi_frames[idx] < 0 and midi_frames[idx - 1] >= 0 and midi_frames[idx - 1] == midi_frames[idx + 1]:
            midi_frames[idx] = midi_frames[idx - 1]
            voiced[idx] = True

    # Smooth quantized MIDI pitch within contiguous voiced islands to remove single-frame glitches
    idx = 0
    while idx < n_frames:
        if midi_frames[idx] < 0:
            idx += 1
            continue
        end = idx
        while end < n_frames and midi_frames[end] >= 0:
            end += 1
        island_len = end - idx
        if island_len >= 5:
            midi_frames[idx:end] = median_filter(midi_frames[idx:end], size=5, mode="nearest")
        elif island_len >= 3:
            midi_frames[idx:end] = median_filter(midi_frames[idx:end], size=3, mode="nearest")
        idx = end

    # Group contiguous equal-MIDI frames into note candidates
    frame_dur = hop_length / float(sr)
    raw_segments: list[tuple[int, int, int]] = []
    idx = 0
    while idx < n_frames:
        note_midi = int(midi_frames[idx])
        if note_midi < 0:
            idx += 1
            continue
        end = idx
        while end < n_frames and int(midi_frames[end]) == note_midi:
            end += 1
        seg_dur = (end - idx) * frame_dur
        if seg_dur >= MIN_NOTE_DURATION_S:
            raw_segments.append((idx, end, note_midi))
        idx = end

    # Build structured note dicts bounded by MAX_NOTES (Charter 1A)
    notes: list[dict[str, Any]] = []
    for start_f, end_f, _quant_midi in raw_segments[:MAX_NOTES]:
        seg_f0 = f0[start_f:end_f]
        valid_f0 = seg_f0[np.isfinite(seg_f0) & (seg_f0 > 0.0)]
        if valid_f0.size == 0:
            continue
        hz_med = float(np.median(valid_f0))
        midi_val = int(round(float(librosa.hz_to_midi(hz_med))))
        note_name = str(librosa.midi_to_note(midi_val, unicode=False))
        start_s = float(start_f * frame_dur)
        end_s = min(total_duration_s, float(end_f * frame_dur))
        dur_s = max(frame_dur, end_s - start_s)

        # Merge if immediately adjacent to previous identical MIDI note (< 25 ms gap)
        if notes and notes[-1]["midi"] == midi_val:
            prev_end = notes[-1]["start_s"] + notes[-1]["duration_s"]
            if start_s - prev_end < 0.025:
                merged_dur = max(prev_end, end_s) - notes[-1]["start_s"]
                notes[-1]["duration_s"] = round(merged_dur, 4)
                notes[-1]["hz_median"] = round((notes[-1]["hz_median"] + hz_med) / 2.0, 3)
                continue

        notes.append({
            "start_s": round(start_s, 4),
            "duration_s": round(dur_s, 4),
            "midi": midi_val,
            "note_name": note_name,
            "hz_median": round(hz_med, 3),
        })

    return notes


def _synthesize_harmonic_loop(
    notes: list[dict[str, Any]],
    output_path: Path,
    *,
    sr: int = SYNTH_SR,
) -> Path:
    """Synthesize a clean, click-free multi-note harmonic loop WAV from note events."""
    if not notes:
        total_samples = int(0.5 * sr)
        buf = np.zeros(total_samples, dtype=np.float64)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(output_path), buf, sr, subtype="PCM_16")
        return output_path

    end_times = [float(n["start_s"]) + float(n["duration_s"]) for n in notes]
    total_dur = min(MAX_SYNTH_DURATION_S, max(0.25, max(end_times) + 0.05))
    total_samples = max(1, int(round(total_dur * sr)))
    buf = np.zeros(total_samples, dtype=np.float64)

    for note in notes:
        start_idx = max(0, int(round(float(note["start_s"]) * sr)))
        dur_samples = max(1, int(round(float(note["duration_s"]) * sr)))
        end_idx = min(total_samples, start_idx + dur_samples)
        actual_len = end_idx - start_idx
        if actual_len <= 0:
            continue

        freq = float(librosa.midi_to_hz(int(note["midi"])))
        t = np.arange(actual_len, dtype=np.float64) / float(sr)
        # Warm additive sine + 2nd/3rd harmonics
        tone = (
            1.00 * np.sin(2.0 * np.pi * freq * t)
            + 0.35 * np.sin(2.0 * np.pi * 2.0 * freq * t)
            + 0.15 * np.sin(2.0 * np.pi * 3.0 * freq * t)
        )
        # Smooth attack/release envelope (15 ms clamped to 25% of note)
        fade_len = min(int(round(0.015 * sr)), max(1, actual_len // 4))
        env = np.ones(actual_len, dtype=np.float64)
        if fade_len > 1:
            env[:fade_len] = np.linspace(0.0, 1.0, fade_len, dtype=np.float64)
            env[-fade_len:] = np.linspace(1.0, 0.0, fade_len, dtype=np.float64)
        buf[start_idx:end_idx] += tone * env

    peak = float(np.max(np.abs(buf)))
    if peak > 1e-8:
        buf = (buf / peak) * 0.85

    output_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(output_path), np.clip(buf, -1.0, 1.0), sr, subtype="PCM_16")
    return output_path


def analyze_hum(
    audio_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    synth_loop_path: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Analyze a monophonic hummed/sung recording and optionally synthesize a playable WAV loop.

    Loads mono audio locally via soundfile/librosa, extracts f0 using
    librosa.pyin(fmin=C2, fmax=C6), segments contiguous voiced note events,
    estimates BPM, and optionally writes a synthesized harmonic loop WAV inside
    workspace_root without ever modifying the original audio.
    """
    resolved = validate_audio_path(audio_path, workspace_root, must_exist=True)
    pre_source_sha = sha256_file(resolved)

    synth_resolved: Path | None = None
    if synth_loop_path is not None:
        synth_resolved = validate_audio_path(
            synth_loop_path,
            workspace_root,
            must_exist=False,
            allowed_exts=frozenset({".wav"}),
        )
        if same_resolved_path(synth_resolved, resolved):
            raise ValueError(
                f"refusing to overwrite source audio with synthesized loop: {resolved}"
            )

    y, sr = load_audio_samples(resolved, mono=True, target_sr=ANALYSIS_SR)
    duration_s = float(y.size / sr) if sr > 0 else 0.0

    fmin = float(librosa.note_to_hz("C2"))
    fmax = float(librosa.note_to_hz("C6"))

    if y.size == 0 or float(np.max(np.abs(y))) < 1e-8:
        notes: list[dict[str, Any]] = []
        estimated_bpm = 0.0
    else:
        f0, voiced_flag, _voiced_probs = librosa.pyin(
            y.astype(np.float32),
            fmin=fmin,
            fmax=fmax,
            sr=sr,
            frame_length=FRAME_LENGTH,
            hop_length=HOP_LENGTH,
        )
        notes = _segment_voiced_notes(
            f0=f0,
            voiced_flag=voiced_flag,
            sr=sr,
            hop_length=HOP_LENGTH,
            total_duration_s=duration_s,
        )
        estimated_bpm = _estimate_melody_bpm(y, sr, notes)
        for note in notes:
            note["estimated_bpm"] = estimated_bpm

    synth_sha: str | None = None
    if synth_resolved is not None:
        _synthesize_harmonic_loop(notes, synth_resolved, sr=SYNTH_SR)
        synth_sha = sha256_file(synth_resolved)

    post_source_sha = sha256_file(resolved)
    if post_source_sha != pre_source_sha:
        raise RuntimeError("integrity violation: source audio SHA-256 changed during hum analysis")

    return {
        "source_path": str(resolved),
        "source_sha256": post_source_sha,
        "duration_s": round(duration_s, 4),
        "sample_rate": int(sr),
        "estimated_bpm": estimated_bpm,
        "notes": notes,
        "note_count": len(notes),
        "synth_loop_path": str(synth_resolved) if synth_resolved is not None else None,
        "synth_sha256": synth_sha,
        "data_class": DATA_CLASS_MAX,
        "handsfree_level": HANDSFREE_LEVEL,
        "provenance": {
            "rule_id": "audio_pipeline.hum_to_note.analyze_hum",
            "why_plain": (
                f"Extracted {len(notes)} monophonic note event(s) from {resolved.name} "
                f"locally via librosa pyin."
            ),
            "signals": [
                {"name": "source_sha256", "value": post_source_sha},
                {"name": "note_count", "value": len(notes)},
                {"name": "estimated_bpm", "value": estimated_bpm},
                {"name": "synth_sha256", "value": synth_sha},
            ],
            "ts": utc_now_iso(),
        },
    }
