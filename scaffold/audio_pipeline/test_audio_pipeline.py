"""Tests for generalized local audio library, reversible edit lists, hum-to-note, and narration.

Every capability is verified on >= 2 distinct dynamically generated unseen audio inputs
(zero hardcoded fixture files). Covers Charter 1A, 3A, 3B, 5A, M1, HANDSFREE_LEVEL='H2',
and D13 GPL external-process isolation.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess

import librosa
import numpy as np
import pytest
import soundfile as sf

import scaffold.audio_pipeline as audio_pkg
from scaffold.audio_pipeline import (
    DATA_CLASS_MAX,
    END_OF_QUEUE_MARKER,
    HANDSFREE_LEVEL,
    MAX_QUEUE_ITEMS,
    REGISTRY_ENTRIES,
    PlaybackQueue,
    ReversibleEditList,
    UnsafeAudioPathError,
    analyze_hum,
    inspect_track,
    process_narration,
    sha256_file,
    validate_audio_path,
)

SRT_TS_RE = re.compile(r"^\d{2}:\d{2}:\d{2},\d{3} --> \d{2}:\d{2}:\d{2},\d{3}$")
VTT_TS_RE = re.compile(r"^\d{2}:\d{2}:\d{2}\.\d{3} --> \d{2}:\d{2}:\d{2}\.\d{3}$")


def _generate_beat_audio(
    path: Path,
    *,
    bpm: float,
    duration_s: float,
    sr: int = 22050,
    channels: int = 1,
    carrier_hz: float = 220.0,
) -> Path:
    """Generate a synthetic rhythmic audio file with clear beat pulses."""
    n = int(round(duration_s * sr))
    t = np.arange(n, dtype=np.float64) / float(sr)
    sig = 0.08 * np.sin(2.0 * np.pi * carrier_hz * t)

    beat_interval_s = 60.0 / bpm
    pulse_len = int(round(0.06 * sr))
    pulse_t = np.arange(pulse_len, dtype=np.float64) / float(sr)
    pulse = 0.75 * np.exp(-pulse_t * 45.0) * np.sin(2.0 * np.pi * (carrier_hz * 2.0) * pulse_t)

    cursor_s = 0.05
    while cursor_s < duration_s - 0.07:
        idx = int(round(cursor_s * sr))
        end = min(n, idx + pulse_len)
        sig[idx:end] += pulse[: end - idx]
        cursor_s += beat_interval_s

    sig = np.clip(sig, -0.95, 0.95)
    if channels == 2:
        stereo = np.stack([sig, sig * 0.9], axis=1)
        sf.write(str(path), stereo, sr, subtype="PCM_16")
    else:
        sf.write(str(path), sig, sr, subtype="PCM_16")
    return path


def _generate_melody_wav(
    path: Path,
    note_names: list[str],
    *,
    note_dur_s: float = 0.45,
    gap_s: float = 0.06,
    sr: int = 22050,
    harmonic_weight: float = 0.25,
) -> Path:
    """Generate a clean monophonic hum-like melody WAV from note names."""
    parts: list[np.ndarray] = []
    gap = np.zeros(int(round(gap_s * sr)), dtype=np.float64)
    parts.append(gap)

    for name in note_names:
        freq = float(librosa.note_to_hz(name))
        n = int(round(note_dur_s * sr))
        t = np.arange(n, dtype=np.float64) / float(sr)
        wave = (
            0.70 * np.sin(2.0 * np.pi * freq * t)
            + harmonic_weight * np.sin(2.0 * np.pi * 2.0 * freq * t)
            + (harmonic_weight * 0.4) * np.sin(2.0 * np.pi * 3.0 * freq * t)
        )
        fade = int(round(0.02 * sr))
        env = np.ones(n, dtype=np.float64)
        env[:fade] = np.linspace(0.0, 1.0, fade)
        env[-fade:] = np.linspace(1.0, 0.0, fade)
        parts.append(wave * env)
        parts.append(gap)

    audio = np.concatenate(parts)
    peak = float(np.max(np.abs(audio)))
    if peak > 0:
        audio = (audio / peak) * 0.8
    sf.write(str(path), audio, sr, subtype="PCM_16")
    return path


def _generate_sapi5_narration_wav(
    path: Path,
    text: str,
    *,
    voice_hint: str | None = None,
    noise_level: float = 0.004,
    gain_scale: float = 1.0,
) -> Path:
    """Synthesize a real spoken English narration WAV via Windows SAPI5 (offline)."""
    raw_wav = path.with_suffix(".sapi_tmp.wav")
    safe_text = text.replace("'", "''")
    safe_out = str(raw_wav).replace("'", "''")
    voice_block = ""
    if voice_hint:
        safe_hint = voice_hint.replace("'", "''")
        voice_block = (
            f"$v = $s.GetInstalledVoices() | Where-Object {{ $_.VoiceInfo.Name -like '*{safe_hint}*' }} "
            "| Select-Object -First 1; "
            "if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }; "
        )
    ps_script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"{voice_block}"
        "$s.Rate = 0; "
        f"$s.SetOutputToWaveFile('{safe_out}'); "
        f"$s.Speak('{safe_text}'); "
        "$s.Dispose();"
    )
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
        shell=False,
        check=False,
        capture_output=True,
        timeout=30,
    )
    assert proc.returncode == 0, f"SAPI5 synthesis failed: {proc.stderr.decode('utf-8', 'replace')}"
    assert raw_wav.is_file()

    # Optionally mix slight deterministic noise / level scaling to exercise clean + loudnorm
    data, sr = sf.read(str(raw_wav), dtype="float64")
    rng = np.random.default_rng(abs(hash(text)) % (2**32))
    noisy = data * gain_scale + rng.normal(0.0, noise_level, size=data.shape)
    sf.write(str(path), np.clip(noisy, -0.98, 0.98), sr, subtype="PCM_16")
    raw_wav.unlink(missing_ok=True)
    return path


# ---------------------------------------------------------------------------
# 1. Library inspection, path confinement, and finite PlaybackQueue
# ---------------------------------------------------------------------------


def test_library_inspect_two_distinct_tracks(tmp_path: Path) -> None:
    ws = tmp_path / "workspace"
    ws.mkdir()

    track_a = _generate_beat_audio(
        ws / "pulse_120_mono.wav", bpm=120.0, duration_s=3.0, sr=22050, channels=1, carrier_hz=220.0
    )
    track_b = _generate_beat_audio(
        ws / "pulse_90_stereo.flac", bpm=90.0, duration_s=4.0, sr=44100, channels=2, carrier_hz=330.0
    )

    info_a = inspect_track(track_a, ws)
    info_b = inspect_track(track_b, ws)

    assert info_a["sha256"] == sha256_file(track_a)
    assert info_b["sha256"] == sha256_file(track_b)
    assert info_a["sha256"] != info_b["sha256"]

    assert abs(info_a["duration_s"] - 3.0) < 0.05
    assert info_a["sample_rate"] == 22050
    assert info_a["channels"] == 1
    assert info_a["format"] == "wav"
    assert info_a["tempo_bpm"] > 0.0
    assert info_a["handsfree_level"] == "H2"
    assert info_a["data_class"] == "P0"
    assert info_a["provenance"]["rule_id"] == "audio_pipeline.library.inspect_track"

    assert abs(info_b["duration_s"] - 4.0) < 0.05
    assert info_b["sample_rate"] == 44100
    assert info_b["channels"] == 2
    assert info_b["format"] == "flac"
    assert info_b["tempo_bpm"] > 0.0


def test_path_traversal_symlink_and_extension_refusal(tmp_path: Path) -> None:
    ws = tmp_path / "confined"
    ws.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()

    outside_wav = _generate_beat_audio(outside / "secret.wav", bpm=100.0, duration_s=1.0)
    bad_ext = ws / "script.txt"
    bad_ext.write_text("not audio", encoding="utf-8")

    # Reject explicit '..' traversal
    with pytest.raises((ValueError, PermissionError)):
        validate_audio_path("../outside/secret.wav", ws)

    # Reject external absolute path outside workspace_root
    with pytest.raises((ValueError, PermissionError)):
        validate_audio_path(outside_wav, ws)

    # Reject unsupported file extension
    with pytest.raises(UnsafeAudioPathError):
        validate_audio_path(bad_ext, ws)

    # Reject NUL byte
    with pytest.raises(UnsafeAudioPathError):
        validate_audio_path("track.wav\x00.txt", ws)

    # Reject symlink OR NTFS directory junction escaping workspace_root
    escape_dir = ws / "escape_link"
    created_link = False
    try:
        escape_dir.symlink_to(outside, target_is_directory=True)
        created_link = True
    except OSError:
        if os.name == "nt":
            proc = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(escape_dir), str(outside)],
                shell=False,
                check=False,
                capture_output=True,
                timeout=15,
            )
            created_link = proc.returncode == 0

    assert created_link, "Failed to create symlink or NTFS junction for escape test"
    with pytest.raises((ValueError, PermissionError)):
        validate_audio_path(escape_dir / "secret.wav", ws)


def test_finite_playback_queue_bounds_loop_and_speed(tmp_path: Path) -> None:
    ws = tmp_path / "queue_ws"
    ws.mkdir()

    t1 = _generate_beat_audio(ws / "track1.wav", bpm=110.0, duration_s=1.0)
    t2 = _generate_beat_audio(ws / "track2.wav", bpm=125.0, duration_s=1.0)
    t3 = _generate_beat_audio(ws / "track3.wav", bpm=140.0, duration_s=1.0)

    # Reject unbounded or invalid max_items (Charter 1A hard cap = 100)
    with pytest.raises(ValueError):
        PlaybackQueue(max_items=MAX_QUEUE_ITEMS + 1)
    with pytest.raises(ValueError):
        PlaybackQueue(max_items=0)

    q = PlaybackQueue(max_items=2, workspace_root=ws)
    assert q.end_of_queue is True

    q.add(t1)
    q.add(t2)
    assert len(q) == 2
    assert q.end_of_queue is False
    assert q.current()["file_name"] == "track1.wav"

    # Reject exceeding finite max_items
    with pytest.raises(ValueError):
        q.add(t3)

    # Navigate forward to explicit END_OF_QUEUE (never wraps infinitely)
    nxt = q.next()
    assert nxt is not None and nxt["file_name"] == "track2.wav"
    after_last = q.next()
    assert after_last is None
    assert q.end_of_queue is True

    # Navigate backward cleanly
    back = q.prev()
    assert back is not None and back["file_name"] == "track2.wav"
    first = q.prev()
    assert first is not None and first["file_name"] == "track1.wav"
    still_first = q.prev()
    assert still_first is not None and still_first["file_name"] == "track1.wav"

    # Remove item
    removed = q.remove(0)
    assert removed["file_name"] == "track1.wav"
    assert len(q) == 1

    # Loop bounds validation
    loop_cfg = q.set_loop(0.25, 0.85)
    assert loop_cfg == {"start_s": 0.25, "end_s": 0.85}
    with pytest.raises(ValueError):
        q.set_loop(-0.1, 0.5)
    with pytest.raises(ValueError):
        q.set_loop(0.8, 0.8)
    assert q.set_loop(None, None) is None

    # Speed bounds [0.5, 2.0]
    assert q.set_speed(0.5) == 0.5
    assert q.set_speed(1.5) == 1.5
    assert q.set_speed(2.0) == 2.0
    with pytest.raises(ValueError):
        q.set_speed(0.49)
    with pytest.raises(ValueError):
        q.set_speed(2.01)

    state = q.to_dict()
    assert state["finite_container"] is True
    assert state["max_items"] == 2
    assert state["end_of_queue_marker"] == END_OF_QUEUE_MARKER
    assert state["speed"] == 2.0

    # Verify default cap of 100 items rejects 101st item
    q100 = PlaybackQueue(workspace_root=ws)
    for _ in range(100):
        q100.add(t1)
    assert len(q100) == 100
    with pytest.raises(ValueError):
        q100.add(t2)


# ---------------------------------------------------------------------------
# 2. ReversibleEditList: trim, gain, fade, loop, speed, mix, undo/redo, WAV/MP3/FLAC
# ---------------------------------------------------------------------------


def test_reversible_edit_list_two_sources_wav_mp3_flac_and_immutability(tmp_path: Path) -> None:
    ws = tmp_path / "edit_ws"
    ws.mkdir()

    src_a = _generate_beat_audio(ws / "lead_a.wav", bpm=120.0, duration_s=2.0, sr=22050, channels=1, carrier_hz=261.63)
    src_b = _generate_beat_audio(ws / "pad_b.wav", bpm=96.0, duration_s=2.4, sr=44100, channels=2, carrier_hz=329.63)
    mix_bed = _generate_beat_audio(ws / "bed.wav", bpm=120.0, duration_s=1.0, sr=22050, channels=1, carrier_hz=392.0)

    src_a_sha_before = sha256_file(src_a)
    src_b_sha_before = sha256_file(src_b)
    mix_bed_sha_before = sha256_file(mix_bed)

    # Input 1: trim + gain + fade + mix + undo + redo + WAV and MP3 render
    edits_a = ReversibleEditList(src_a, ws)
    edits_a.add_op({"op": "trim", "start_s": 0.2, "end_s": 1.2})
    edits_a.add_op({"op": "gain_db", "db": -3.0})
    edits_a.add_op({"op": "fade", "in_s": 0.05, "out_s": 0.05})
    edits_a.add_op({"op": "mix", "other_path": str(mix_bed), "mix_db": -6.0})
    edits_a.add_op({"op": "gain_db", "db": 2.0})

    undone = edits_a.undo()
    assert undone == {"op": "gain_db", "db": 2.0}
    assert len(edits_a.preview_ops()) == 4

    redone = edits_a.redo()
    assert redone == {"op": "gain_db", "db": 2.0}
    assert len(edits_a.preview_ops()) == 5

    # Undo the temporary +2 dB op and verify JSON serialization round-trip
    edits_a.undo()
    restored_a = ReversibleEditList.from_json(edits_a.to_json(), workspace_root=ws)
    assert restored_a.preview_ops() == edits_a.preview_ops()

    # Self-overwrite MUST be refused (for both source_path and mix input)
    with pytest.raises(ValueError):
        restored_a.render(src_a, ws)
    with pytest.raises(ValueError):
        restored_a.render(mix_bed, ws)

    # Render WAV
    out_wav = ws / "exports" / "lead_a_edited.wav"
    res_wav = restored_a.render(out_wav, ws)
    assert Path(res_wav["output_path"]).is_file()
    assert res_wav["reversible"] is True
    assert res_wav["sha256"] == sha256_file(out_wav)
    assert res_wav["source_sha256"] == src_a_sha_before
    assert abs(res_wav["duration_s"] - 1.0) < 0.02
    assert len(res_wav["ops_applied"]) == 4
    assert res_wav["provenance"]["rule_id"] == "audio_pipeline.edit_list.render"

    # Render MP3 via external FFmpeg 9.0
    out_mp3 = ws / "exports" / "lead_a_edited.mp3"
    res_mp3 = restored_a.render(out_mp3, ws)
    assert Path(res_mp3["output_path"]).is_file()
    assert res_mp3["format"] == "mp3"
    assert res_mp3["encoder"] == "ffmpeg-external-subprocess"
    mp3_info = inspect_track(out_mp3, ws)
    assert mp3_info["duration_s"] > 0.8

    # Input 2: trim + loop + speed + FLAC render
    edits_b = ReversibleEditList(src_b, ws)
    edits_b.add_op({"op": "trim", "start_s": 0.0, "end_s": 0.8})
    edits_b.add_op({"op": "loop", "count": 2})  # -> 1.6s
    edits_b.add_op({"op": "speed", "rate": 2.0})  # -> 0.8s
    edits_b.add_op({"op": "fade", "in_s": 0.04, "out_s": 0.04})

    out_flac = ws / "exports" / "pad_b_edited.flac"
    res_flac = edits_b.render(out_flac, ws)
    assert Path(res_flac["output_path"]).is_file()
    assert res_flac["format"] == "flac"
    assert abs(res_flac["duration_s"] - 0.8) < 0.03
    assert res_flac["source_sha256"] == src_b_sha_before

    # Verify ALL original files remain byte-for-byte unchanged
    assert sha256_file(src_a) == src_a_sha_before
    assert sha256_file(src_b) == src_b_sha_before
    assert sha256_file(mix_bed) == mix_bed_sha_before


# ---------------------------------------------------------------------------
# 3. Hum-to-Note: real librosa.pyin on 2 distinct melodies + loop WAV synth
# ---------------------------------------------------------------------------


def test_hum_to_note_two_distinct_melodies_and_synth_loop(tmp_path: Path) -> None:
    ws = tmp_path / "hum_ws"
    ws.mkdir()

    melody_1 = _generate_melody_wav(
        ws / "hum_c_major.wav", ["C4", "E4", "G4"], note_dur_s=0.45, gap_s=0.06, harmonic_weight=0.25
    )
    melody_2 = _generate_melody_wav(
        ws / "hum_d_major.wav", ["D4", "F#4", "A4"], note_dur_s=0.48, gap_s=0.07, harmonic_weight=0.35
    )

    sha_1_before = sha256_file(melody_1)
    sha_2_before = sha256_file(melody_2)

    synth_1 = ws / "loops" / "c_major_loop.wav"
    synth_2 = ws / "loops" / "d_major_loop.wav"

    res_1 = analyze_hum(melody_1, ws, synth_loop_path=synth_1)
    res_2 = analyze_hum(melody_2, ws, synth_loop_path=synth_2)

    names_1 = [n["note_name"] for n in res_1["notes"]]
    names_2 = [n["note_name"] for n in res_2["notes"]]

    assert names_1 == ["C4", "E4", "G4"], f"Unexpected notes for melody 1: {res_1['notes']}"
    assert names_2 == ["D4", "F#4", "A4"], f"Unexpected notes for melody 2: {res_2['notes']}"

    for res, synth_path in ((res_1, synth_1), (res_2, synth_2)):
        assert res["estimated_bpm"] > 0.0
        assert res["synth_loop_path"] == str(synth_path.resolve())
        assert synth_path.is_file()
        assert res["synth_sha256"] == sha256_file(synth_path)
        assert res["provenance"]["rule_id"] == "audio_pipeline.hum_to_note.analyze_hum"
        for note in res["notes"]:
            assert note["start_s"] >= 0.0
            assert note["duration_s"] > 0.2
            assert isinstance(note["midi"], int)
            assert note["hz_median"] > 100.0
            assert note["estimated_bpm"] > 0.0

        # Verify synthesized loop WAV is playable and non-silent
        synth_data, synth_sr = sf.read(str(synth_path), dtype="float64")
        assert synth_sr >= 22050
        assert synth_data.size > 0
        assert float(np.max(np.abs(synth_data))) > 0.1

    # Self-overwrite refusal
    with pytest.raises(ValueError):
        analyze_hum(melody_1, ws, synth_loop_path=melody_1)

    # Originals untouched
    assert sha256_file(melody_1) == sha_1_before
    assert sha256_file(melody_2) == sha_2_before


# ---------------------------------------------------------------------------
# 4. Narration Pipeline: FFmpeg clean+loudnorm + installed offline SRT/VTT/JSON
# ---------------------------------------------------------------------------


def test_narration_pipeline_two_sapi5_spoken_tracks_offline_captions(tmp_path: Path) -> None:
    ws = tmp_path / "narration_ws"
    ws.mkdir()

    wav_1 = _generate_sapi5_narration_wav(
        ws / "narration_alpha.wav",
        "Welcome to the local workshop. Audio cleaning and captioning run completely offline.",
        voice_hint="David",
        noise_level=0.004,
        gain_scale=0.6,
    )
    wav_2 = _generate_sapi5_narration_wav(
        ws / "narration_beta.wav",
        "Second narration recording ready. Every original audio file stays untouched on disk.",
        voice_hint="Zira",
        noise_level=0.003,
        gain_scale=0.35,
    )

    sha_1_before = sha256_file(wav_1)
    sha_2_before = sha256_file(wav_2)

    out_dir_1 = ws / "out_alpha"
    out_dir_2 = ws / "out_beta"

    res_1 = process_narration(
        wav_1, ws, out_dir=out_dir_1, clean=True, level=True, caption=True, export_format="wav"
    )
    res_2 = process_narration(
        wav_2, ws, out_dir=out_dir_2, clean=True, level=True, caption=True, export_format="flac"
    )

    # Validate both results
    for res, expected_sha, expected_keywords in (
        (res_1, sha_1_before, ("workshop", "offline")),
        (res_2, sha_2_before, ("narration", "original")),
    ):
        assert res["source_sha256"] == expected_sha
        out_audio = Path(res["output_audio_path"])
        srt_file = Path(res["srt_path"])
        vtt_file = Path(res["vtt_path"])
        json_file = Path(res["captions_json_path"])

        assert out_audio.is_file()
        assert res["output_sha256"] == sha256_file(out_audio)
        assert res["output_sha256"] != expected_sha
        assert res["filters_applied"] == [
            "highpass=f=80",
            "afftdn=nf=-25",
            "loudnorm=I=-16:TP=-1.5:LRA=11",
        ]
        assert srt_file.is_file()
        assert vtt_file.is_file()
        assert json_file.is_file()
        assert len(res["segments"]) >= 1
        assert res["provenance"]["rule_id"] == "audio_pipeline.narration.process_narration"

        # Validate SRT format and timestamps
        srt_text = srt_file.read_text(encoding="utf-8")
        srt_lines = [ln.strip() for ln in srt_text.splitlines() if ln.strip()]
        assert srt_lines[0] == "1"
        srt_ts_lines = [ln for ln in srt_lines if "-->" in ln]
        assert len(srt_ts_lines) == len(res["segments"])
        for ts_line in srt_ts_lines:
            assert SRT_TS_RE.match(ts_line), f"Invalid SRT timestamp: {ts_line}"

        # Validate WebVTT format and timestamps
        vtt_text = vtt_file.read_text(encoding="utf-8")
        assert vtt_text.startswith("WEBVTT\n")
        vtt_ts_lines = [ln.strip() for ln in vtt_text.splitlines() if "-->" in ln]
        assert len(vtt_ts_lines) == len(res["segments"])
        for ts_line in vtt_ts_lines:
            assert VTT_TS_RE.match(ts_line), f"Invalid VTT timestamp: {ts_line}"

        # Validate JSON captions artifact
        cap_json = json.loads(json_file.read_text(encoding="utf-8"))
        assert cap_json["offline"] is True
        assert cap_json["model"] == "windows-speech-en-us"
        assert cap_json["compute_type"] == "system-managed"
        assert cap_json["timing"] == "audio-window"
        assert cap_json["recognizer_persisted_audio"] is False
        assert {"name": "offline_stt_model", "value": "windows-speech-en-us"} in cap_json["provenance"]["signals"]
        assert cap_json["device"] == "cpu"
        assert cap_json["transcript"] == res["transcript"]

        # Verify real spoken words were recognized offline
        lower_transcript = res["transcript"].lower()
        assert any(kw in lower_transcript for kw in expected_keywords), (
            f"Expected one of {expected_keywords} in transcript: {res['transcript']!r}"
        )

    # Reject out_dir escaping workspace_root
    with pytest.raises((ValueError, PermissionError)):
        process_narration(wav_1, ws, out_dir=tmp_path / "escaped_out", caption=False)

    # Confirm source WAVs byte-for-byte unchanged
    assert sha256_file(wav_1) == sha_1_before
    assert sha256_file(wav_2) == sha_2_before


# ---------------------------------------------------------------------------
# 5. Charter annotations & D13 shell=False audit
# ---------------------------------------------------------------------------


def test_charter_annotations_and_d13_shell_false() -> None:
    assert HANDSFREE_LEVEL == "H2"
    assert DATA_CLASS_MAX == "P0"
    assert len(REGISTRY_ENTRIES) == 4
    for entry in REGISTRY_ENTRIES:
        assert entry["handsfree_level"] == "H2"
        assert entry["data_class_max"] == "P0"
        assert entry["emits_provenance"] is True
        for sub in ("1A", "3A", "3B", "5A", "M1"):
            assert sub in entry["charter_subsections"]

    pkg_dir = Path(audio_pkg.__file__).resolve().parent
    for mod_name in ("__init__.py", "library.py", "edit_list.py", "hum_to_note.py", "narration.py"):
        src = (pkg_dir / mod_name).read_text(encoding="utf-8")
        assert "shell=True" not in src, f"D13 violation: shell=True found in {mod_name}"
        for sub in ("1A", "3A", "3B", "5A", "M1"):
            assert sub in src, f"Missing Charter subsection {sub} annotation in {mod_name}"
