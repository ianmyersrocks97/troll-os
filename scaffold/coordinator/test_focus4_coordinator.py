"""Wave 2 / Focus 4 + H2-H5 + HV4-05 live FastAPI Coordinator integration tests.

Exercises:
1. Live /api/health (H3), /api/voice/{status,command,utterance,speak,barge-in,mic,quiet}.
2. Real offline system STT on SAPI5 WAV with P0 zero-raw-audio-saved check,
   <150 ms barge-in preserving active_selection, and Charter §3.4 echo guard.
3. Live /api/harmonia/{rotation,state/evaluate,digest,wind-down,intent/readback} with
   22-step ActivityWatch replay, 10 batched DORMANT proposals -> 1 finite digest,
   and encrypted opaque `.md.enc` wind-down snapshot.
4. Live /api/audio/{upload,edl,hum,narration} with real FFmpeg 9.0, librosa.pyin,
   offline system SRT/VTT captions, source SHA-256 immutability, path-escape
   403 rejection, and Charter M3 HIVE-token 403 refusals.
"""
from __future__ import annotations

import base64
import hashlib
import io
import math
import sys
import wave
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scaffold import hive_root  # noqa: E402

if str(hive_root.HIVE_SRC) not in sys.path:
    sys.path.insert(0, str(hive_root.HIVE_SRC))

from hive import encrypted_sqlite as ES  # noqa: E402
from scaffold.coordinator.server import create_app  # noqa: E402
from scaffold.harmonia import schema  # noqa: E402
from scaffold.voice.tts import LocalOfflineTTS  # noqa: E402


@pytest.fixture(autouse=True)
def fast_kdf(monkeypatch):
    monkeypatch.setattr(schema, "KDF_ITERATIONS", 1000)
    monkeypatch.setattr(ES.create_vault, "__kwdefaults__", {"iterations": 1000})


def _hdrs(token: str) -> dict[str, str]:
    return {"X-HG-Token": token, "Origin": "http://127.0.0.1:8765"}


def _melody_wav(notes_hz: list[float], dur_each: float = 0.4, sr: int = 22050) -> bytes:
    gap = np.zeros(int(sr * 0.04), dtype=np.float64)
    chunks: list[np.ndarray] = []
    for freq in notes_hz:
        t = np.arange(int(sr * dur_each), dtype=np.float64) / sr
        tone = 0.7 * np.sin(2.0 * math.pi * freq * t) + 0.2 * np.sin(2.0 * math.pi * 2.0 * freq * t)
        fade = min(int(sr * 0.015), len(tone) // 4)
        tone[:fade] *= np.linspace(0.0, 1.0, fade)
        tone[-fade:] *= np.linspace(1.0, 0.0, fade)
        chunks.extend([tone, gap])
    pcm = (np.clip(np.concatenate(chunks), -1.0, 1.0) * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def _make_app(tmp_path: Path):
    state_dir = tmp_path / "focus4-state"
    html = tmp_path / "HexGenieOS.html"
    html.write_text("<!doctype html><html><head><title>Test</title></head><body>OK</body></html>", encoding="utf-8")
    return state_dir, create_app(
        state_dir,
        token="u-tok",
        hive_token="h-tok",
        html_path=html,
        allowed_origins={"http://127.0.0.1:8765"},
        use_dbos=False,
        passphrase="focus4-vault-pass",
    )


def test_focus4_health_voice_commands_stt_echo_and_barge_in(tmp_path):
    state_dir, app = _make_app(tmp_path)
    user_hdrs = _hdrs("u-tok")
    tts = LocalOfflineTTS()

    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        h = client.get("/api/health", headers=user_hdrs)
        assert h.status_code == 200
        hd = h.json()
        assert hd["handsfree_level"] == "H3"
        assert hd["voice_ready"] is True and hd["audio_ready"] is True

        st = client.get("/api/voice/status", headers=user_hdrs)
        assert st.status_code == 200
        assert st.json()["rotation"] == "ACTIVE"
        assert st.json()["hive_background_allowed"] is True

        sel = {"page": "photo", "label": "Photo tool"}
        c1 = client.post(
            "/api/voice/command",
            headers=user_hdrs,
            json={"text": "set intent Focus 4 polish done when tests pass", "active_selection": sel},
        )
        assert c1.status_code == 200
        assert c1.json()["command"] == "intent_set"
        assert c1.json()["model_calls"] == 0

        rb = client.get("/api/harmonia/intent/readback", headers=user_hdrs)
        assert rb.status_code == 200
        assert rb.json()["active"] is True
        assert "Focus 4 polish" in rb.json()["intent"]

        c2 = client.post("/api/voice/command", headers=user_hdrs, json={"text": "what was I doing"})
        assert c2.status_code == 200
        assert c2.json()["command"] == "intent_readback"
        assert c2.json()["model_calls"] == 0
        assert "Focus 4 polish" in (c2.json().get("spoken_summary") or "")

        # Quiet mode toggle + speak skip
        q_on = client.post("/api/voice/quiet", headers=user_hdrs, json={"enabled": True})
        assert q_on.status_code == 200 and q_on.json()["quiet_mode"] is True
        sk = client.post("/api/voice/speak", headers=user_hdrs, json={"text": "Should stay silent."})
        assert sk.status_code == 200 and sk.json()["spoken_audio"] is False

        q_off = client.post("/api/voice/quiet", headers=user_hdrs, json={"enabled": False})
        assert q_off.status_code == 200 and q_off.json()["quiet_mode"] is False

        # Manual mode -> OVERRIDE, auto mode -> ACTIVE
        mm = client.post("/api/voice/command", headers=user_hdrs, json={"text": "manual mode"})
        assert mm.status_code == 200 and mm.json()["rotation"] == "OVERRIDE"
        am = client.post("/api/voice/command", headers=user_hdrs, json={"text": "auto mode"})
        assert am.status_code == 200 and am.json()["rotation"] == "ACTIVE"

        # Real offline system STT via SAPI5 WAV (zero P0 audio saved under state_dir)
        stop_wav = tts.synthesize("Stop")
        utt = client.post(
            "/api/voice/utterance",
            headers=user_hdrs,
            json={"audio_b64": base64.b64encode(stop_wav).decode("ascii")},
        )
        assert utt.status_code == 200
        ud = utt.json()
        assert ud["persisted_audio"] is False
        assert "stop" in (ud.get("stt", {}).get("text") or "").lower()
        assert ud["command"] == "stop" and ud["model_calls"] == 0
        assert list(state_dir.rglob("*.wav")) == []

        assert client.post("/api/system/clear-stop", headers=user_hdrs).status_code == 200

        # Echo guard: speak a sentence, echo it back -> ignored as self_echo
        sp = client.post(
            "/api/voice/speak",
            headers=user_hdrs,
            json={
                "text": "Confirm sending the archived export report now. Extra sentence two. Extra sentence three.",
                "max_sentences": 2,
                "keep_speaking": True,
            },
        )
        assert sp.status_code == 200
        spd = sp.json()
        assert spd["spoken_audio"] is True and spd["truncated"] is True and spd["persisted_audio"] is False

        echo = client.post(
            "/api/voice/command",
            headers=user_hdrs,
            json={"text": "Confirm sending the archived export report now.", "from_voice": True},
        )
        assert echo.status_code == 200
        assert echo.json()["route"] == "ignored" and echo.json()["ignored"] == "self_echo"

        # Barge-in cuts active speech < 150 ms and preserves active_selection
        bi = client.post("/api/voice/barge-in", headers=user_hdrs)
        assert bi.status_code == 200
        bid = bi.json()
        assert bid["stopped"] is True and bid["model_calls"] == 0
        assert bid["cancel_latency_ms"] < 150.0
        assert bid["active_selection"] == sel
        assert client.post("/api/system/clear-stop", headers=user_hdrs).status_code == 200


def test_focus4_rotation_replay_digest_and_encrypted_wind_down(tmp_path):
    state_dir, app = _make_app(tmp_path)
    user_hdrs = _hdrs("u-tok")
    hive_hdrs = _hdrs("h-tok")

    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        rep = client.post("/api/harmonia/state/evaluate", headers=user_hdrs, json={"replay_day": True})
        assert rep.status_code == 200
        rd = rep.json()
        assert len(rd["offers"]) == 1
        assert "ACTIVE" in rd["rotations_seen"] and "DORMANT" in rd["rotations_seen"]

        # Switch to DORMANT (away), send 10 batch proposals from HIVE -> 0 delivered, all batched
        st = client.post("/api/harmonia/state", headers=user_hdrs, json={"mode": "away"})
        assert st.status_code == 200
        rot = client.get("/api/harmonia/rotation", headers=user_hdrs).json()
        assert rot["rotation"] == "DORMANT" and rot["hive_background_allowed"] is True

        for i in range(10):
            pr = client.post(
                "/api/harmonia/proposals",
                headers=hive_hdrs,
                json={
                    "id": f"prop_dormant_{i}",
                    "source": "hive",
                    "kind": "nudge",
                    "interruption_class": "batch",
                    "risk_tier": 0,
                    "data_class": "P2",
                    "payload": {"say": f"Overnight build check {i} finished."},
                    "provenance": {"rule_id": "hive.overnight", "why_plain": "Overnight job completed.", "signals": []},
                    "overrides": ["later", "why"],
                },
            )
            assert pr.status_code == 200
            assert pr.json()["decision"] == "batched"

        dig = client.get("/api/harmonia/digest", headers=user_hdrs)
        assert dig.status_code == 200
        dd = dig.json()
        assert dd["end_of_digest"] is True
        assert dd["count"] >= 10

        # Pin an intent and trigger wind-down -> encrypted .md.enc snapshot with zero plaintext on disk
        client.post("/api/harmonia/intent", headers=user_hdrs, json={"intent": "Verify Focus 4", "done_when": "Committed"})
        secret_note = "SECRET_NEXT_STEP_FOCUS5_TOKEN"
        wd = client.post(
            "/api/harmonia/wind-down",
            headers=user_hdrs,
            json={"active_tasks": ["Finish audio studio"], "modified_files": ["server.py"], "next_step": secret_note},
        )
        assert wd.status_code == 200
        wdd = wd.json()
        assert wdd["ok"] is True and wdd["encrypted"] is True and wdd["rotation"] == "CONSOLIDATING"
        snap_path = Path(wdd["snapshot_path"])
        assert snap_path.suffix == ".enc" and snap_path.is_file()
        assert secret_note.encode("utf-8") not in snap_path.read_bytes()


def test_focus4_audio_studio_edl_hum_narration_and_m3_isolation(tmp_path):
    state_dir, app = _make_app(tmp_path)
    user_hdrs = _hdrs("u-tok")
    hive_hdrs = _hdrs("h-tok")
    tts = LocalOfflineTTS()

    melody_wav = _melody_wav([261.63, 329.63, 392.00], dur_each=0.4)  # C4 - E4 - G4
    speech_wav = tts.synthesize("The quick brown fox jumps over the lazy dog.")

    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        # M3 isolation: HIVE cannot call user voice, wind-down, digest, or audio endpoints
        for method, path, payload in (
            ("GET", "/api/voice/status", None),
            ("POST", "/api/voice/command", {"text": "stop"}),
            ("POST", "/api/voice/utterance", {"audio_b64": base64.b64encode(melody_wav).decode("ascii")}),
            ("POST", "/api/voice/speak", {"text": "hi"}),
            ("POST", "/api/voice/barge-in", {}),
            ("POST", "/api/voice/mic", {"enabled": False}),
            ("POST", "/api/voice/quiet", {"enabled": True}),
            ("POST", "/api/harmonia/state/evaluate", {"replay_day": True}),
            ("GET", "/api/harmonia/digest", None),
            ("POST", "/api/harmonia/wind-down", {}),
            ("GET", "/api/harmonia/intent/readback", None),
            ("POST", "/api/audio/upload", {"name": "x.wav", "data_b64": base64.b64encode(melody_wav).decode("ascii")}),
            ("POST", "/api/audio/edl", {"op": "undo"}),
            ("POST", "/api/audio/hum", {}),
            ("POST", "/api/audio/narration", {}),
        ):
            r = client.request(method, path, headers=hive_hdrs, json=payload)
            assert r.status_code == 403, f"expected M3 403 for {method} {path}, got {r.status_code}"

        # Upload melody WAV -> track inspect & queue
        up1 = client.post(
            "/api/audio/upload",
            headers=user_hdrs,
            json={"name": "melody.wav", "data_b64": base64.b64encode(melody_wav).decode("ascii")},
        )
        assert up1.status_code == 200
        u1 = up1.json()
        src_melody_path = Path(u1["path"])
        src_melody_sha = hashlib.sha256(src_melody_path.read_bytes()).hexdigest()
        assert u1["track"]["duration_s"] > 1.0
        assert len(u1["queue"]["items"]) == 1

        # Reversible EDL: trim -> undo -> trim+gain -> render WAV & MP3
        t1 = client.post("/api/audio/edl", headers=user_hdrs, json={"op": "trim", "start": 0.0, "end": 0.9})
        assert t1.status_code == 200 and len(t1.json()["ops"]) == 1
        un = client.post("/api/audio/edl", headers=user_hdrs, json={"op": "undo"})
        assert un.status_code == 200 and len(un.json()["ops"]) == 0
        t2 = client.post("/api/audio/edl", headers=user_hdrs, json={"op": "trim", "start": 0.0, "end": 0.85, "gain": 0.9})
        assert t2.status_code == 200 and len(t2.json()["ops"]) == 2  # trim + gain_db

        rw = client.post("/api/audio/edl", headers=user_hdrs, json={"action": "render", "format": "wav"})
        assert rw.status_code == 200
        rwd = rw.json()
        assert Path(rwd["render"]["output_path"]).is_file()
        wav_result = client.get(rwd["output_url"], headers=user_hdrs)
        assert wav_result.content == Path(rwd["render"]["output_path"]).read_bytes()
        assert wav_result.headers["content-type"] == "audio/wav"
        assert rwd["render"]["source_sha256"] == src_melody_sha
        assert hashlib.sha256(src_melody_path.read_bytes()).hexdigest() == src_melody_sha

        rm = client.post("/api/audio/edl", headers=user_hdrs, json={"action": "render", "format": "mp3"})
        assert rm.status_code == 200
        assert Path(rm.json()["render"]["output_path"]).suffix == ".mp3"
        mp3_result = client.get(rm.json()["output_url"], headers=user_hdrs)
        assert mp3_result.content == Path(rm.json()["render"]["output_path"]).read_bytes()
        assert mp3_result.headers["content-type"] == "audio/mpeg"
        assert hashlib.sha256(src_melody_path.read_bytes()).hexdigest() == src_melody_sha

        # Hum-to-note via librosa.pyin
        hum = client.post("/api/audio/hum", headers=user_hdrs, json={"path": str(src_melody_path), "synth_loop": True})
        assert hum.status_code == 200, hum.text
        hd = hum.json()
        names = [n["note_name"] for n in hd["notes"]]
        assert {"C4", "E4", "G4"}.issubset(set(names))
        assert Path(hd["synth_loop_path"]).is_file()

        # Path traversal refusal (403)
        esc = client.post("/api/audio/hum", headers=user_hdrs, json={"path": "../harmonia.sqlite"})
        assert esc.status_code == 403

        # Upload narration -> FFmpeg clean/loudnorm + offline SRT/VTT captions
        up2 = client.post(
            "/api/audio/upload",
            headers=user_hdrs,
            json={"name": "fox_narration.wav", "data_b64": base64.b64encode(speech_wav).decode("ascii")},
        )
        assert up2.status_code == 200
        src_speech_path = Path(up2.json()["path"])
        src_speech_sha = hashlib.sha256(src_speech_path.read_bytes()).hexdigest()

        nar = client.post("/api/audio/narration", headers=user_hdrs, json={"path": str(src_speech_path)})
        assert nar.status_code == 200
        nd = nar.json()
        assert nd["cleaned"] is True and nd["level"] == "EBU R128"
        assert "fox" in (nd["transcript"] or "").lower()
        assert "-->" in nd["srt"] and "WEBVTT" in nd["vtt"]
        assert Path(nd["output_audio_path"]).is_file()
        assert client.get(nd["output_url"], headers=user_hdrs).content == Path(nd["output_audio_path"]).read_bytes()
        assert hashlib.sha256(src_speech_path.read_bytes()).hexdigest() == src_speech_sha

        # Render confinement & non-overwrite hardening (Rev 3 Medium finding):
        # 1) Refuses overwriting another uploaded file or traversing out of renders/
        r_over_up = client.post(
            "/api/audio/edl",
            headers=user_hdrs,
            json={"action": "render", "format": "wav", "output_path": str(src_speech_path)},
        )
        assert r_over_up.status_code == 403
        assert hashlib.sha256(src_speech_path.read_bytes()).hexdigest() == src_speech_sha

        r_trav = client.post(
            "/api/audio/edl",
            headers=user_hdrs,
            json={"action": "render", "format": "wav", "output_path": "../uploads/evil.wav"},
        )
        assert r_trav.status_code == 403

        # 2) Render to new name inside renders/ succeeds, repeat refuses overwrite (409), mismatch refuses (400)
        r_new = client.post(
            "/api/audio/edl",
            headers=user_hdrs,
            json={"action": "render", "format": "wav", "output_path": "explicit_render.wav"},
        )
        assert r_new.status_code == 200
        assert Path(r_new.json()["render"]["output_path"]).parent.name == "renders"

        r_dup = client.post(
            "/api/audio/edl",
            headers=user_hdrs,
            json={"action": "render", "format": "wav", "output_path": "explicit_render.wav"},
        )
        assert r_dup.status_code == 409

        r_mis = client.post(
            "/api/audio/edl",
            headers=user_hdrs,
            json={"action": "render", "format": "mp3", "output_path": "mismatch.wav"},
        )
        assert r_mis.status_code == 400

        # 3) Corrupt upload cleans up orphaned file cleanly
        bad_up = client.post(
            "/api/audio/upload",
            headers=user_hdrs,
            json={"name": "corrupt.wav", "data_b64": base64.b64encode(b"not-a-wav").decode("ascii")},
        )
        assert bad_up.status_code == 400
        uploads_dir = src_melody_path.parent
        assert uploads_dir.name == "uploads" and uploads_dir.is_dir()
        assert list(uploads_dir.glob("*-corrupt.wav")) == []

        # 4) Unsupported output extension (400) & 64-entry EDL eviction cap
        r_opus = client.post(
            "/api/audio/edl",
            headers=user_hdrs,
            json={"action": "render", "output_path": "unsupported.opus"},
        )
        assert r_opus.status_code == 400
        assert "unsupported audio export format" in str(r_opus.json().get("detail", "")).lower()

        c0 = client.post(
            "/api/audio/edl",
            headers=user_hdrs,
            json={
                "action": "create",
                "edl_id": "cap_0",
                "source_path": str(src_melody_path),
                "ops": [{"op": "trim", "start": 0.0, "end": 0.5}],
            },
        )
        assert c0.status_code == 200 and len(c0.json()["ops"]) == 1
        for idx in range(1, 65):
            ci_body: dict[str, object] = {
                "action": "create",
                "edl_id": f"cap_{idx}",
                "source_path": str(src_melody_path),
            }
            if idx == 64:
                ci_body["ops"] = [{"op": "trim", "start": 0.0, "end": 0.5}]
            ci = client.post("/api/audio/edl", headers=user_hdrs, json=ci_body)
            assert ci.status_code == 200
        u64 = client.post("/api/audio/edl", headers=user_hdrs, json={"edl_id": "cap_64", "action": "undo"})
        assert u64.status_code == 200 and u64.json()["undone"] is not None
        u0 = client.post("/api/audio/edl", headers=user_hdrs, json={"edl_id": "cap_0", "action": "undo"})
        assert u0.status_code == 200 and u0.json()["undone"] is None and u0.json()["ops"] == []

        # 5) Malformed JSON returns 400 on all 12 Focus 4 POST routes; empty & non-object JSON return 400 on required-body routes
        bad_hdrs = {**user_hdrs, "Content-Type": "application/json"}
        all_post_routes = (
            "/api/voice/command",
            "/api/voice/utterance",
            "/api/voice/speak",
            "/api/voice/barge-in",
            "/api/voice/mic",
            "/api/voice/quiet",
            "/api/harmonia/state/evaluate",
            "/api/harmonia/wind-down",
            "/api/audio/upload",
            "/api/audio/edl",
            "/api/audio/hum",
            "/api/audio/narration",
        )
        for ep in all_post_routes:
            br = client.post(ep, headers=bad_hdrs, content=b"{bad")
            assert br.status_code == 400, f"expected 400 for malformed JSON on {ep}, got {br.status_code}"

        required_body_routes = (
            "/api/voice/command",
            "/api/voice/utterance",
            "/api/voice/speak",
            "/api/voice/mic",
            "/api/voice/quiet",
            "/api/audio/upload",
            "/api/audio/edl",
        )
        for ep in required_body_routes:
            er = client.post(ep, headers=bad_hdrs, content=b"")
            assert er.status_code == 400, f"expected 400 for empty body on {ep}, got {er.status_code}"
            ar = client.post(ep, headers=bad_hdrs, content=b"[]")
            assert ar.status_code == 400, f"expected 400 for array JSON on {ep}, got {ar.status_code}"
