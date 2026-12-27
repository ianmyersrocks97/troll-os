"""CPU-only dictation tests. No device, model cache, service or external connection required."""
from __future__ import annotations

import base64
import hashlib
import io
import os
from pathlib import Path
import sys
import tarfile
import threading
import time
import wave

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scaffold.voice import local_speech as speech


def wav(rate=22050, channels=1, width=2, seconds=1):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as stream:
        stream.setparams((channels, width, rate, 0, "NONE", ""))
        stream.writeframes(bytes(rate * channels * width * seconds))
    return buf.getvalue()


def test_stop_interrupts_readiness_and_drops_finished_draft(monkeypatch):
    from scaffold.capabilities import execution

    stopped = threading.Event()

    def slow_probe():
        stopped.set()
        return speech._WIN, None

    monkeypatch.setattr(speech, "_probe", slow_probe)
    with pytest.raises(InterruptedError):
        speech.readiness(cancelled=stopped.is_set)
    stopped.clear()
    monkeypatch.setattr(speech, "_probe", lambda: (speech._WIN, None))
    monkeypatch.setattr(speech, "_dictate", lambda *_: stopped.set() or "withheld")
    with pytest.raises(InterruptedError):
        speech.transcribe_bytes(wav(), cancelled=stopped.is_set)
    token = execution._CURRENT_STOP.set(stopped.is_set)
    try:
        with pytest.raises(InterruptedError):
            speech.readiness()
        with pytest.raises(InterruptedError):
            speech.transcribe_bytes(wav(), cancelled=lambda: False)
    finally:
        execution._CURRENT_STOP.reset(token)
    monkeypatch.setattr(speech, "_dictate", lambda *_: "fresh")
    assert speech.transcribe_bytes(wav())["text"] == "fresh"


def test_recognizer_stdin_stall_stop_reaps_child_and_descendant(tmp_path):
    # An unresponsive test process never drains its input. Write only PIDs
    # once the grandchild is alive. No recording, network or device involved.
    ready = tmp_path / "running.pids"
    descendant = ("import os, sys, time; from pathlib import Path; p=Path(sys.argv[1]); "
                  "p.with_suffix('.pending').write_text(f'{sys.argv[2]} {os.getpid()}'); "
                  "p.with_suffix('.pending').replace(p); time.sleep(180)")
    parent = ("import os, subprocess, sys, time; "
              "subprocess.Popen([sys.executable, '-IBS', '-c', sys.argv[1], sys.argv[2], str(os.getpid())]); "
              "time.sleep(180)")
    pids = []
    interrupted_at = []

    def request_stop():
        if ready.is_file():
            ids = ready.read_text().split()
            if len(ids) == 2:
                pids.extend(map(int, ids))
                interrupted_at.append(time.monotonic())
                return True
        return False

    with pytest.raises(InterruptedError):
        speech._run([sys.executable, "-IBS", "-c", parent, descendant, str(ready)],
                    bytes(2 << 20), timeout=120, cancelled=request_stop)
    assert len(set(pids)) == 2 and time.monotonic() - interrupted_at[0] < 5
    assert list(tmp_path.iterdir()) == [ready]
    for pid in pids:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel.OpenProcess.restype = wintypes.HANDLE
            kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            handle = kernel.OpenProcess(0x100000, False, pid)  # SYNCHRONIZE only.
            if handle:
                try:
                    # Windows can report zero active job processes just before
                    # the corresponding process objects become signalled.
                    assert kernel.WaitForSingleObject(handle, 2000) == 0, (pid, pids)
                finally:
                    kernel.CloseHandle(handle)
            else:
                assert ctypes.get_last_error() == 87  # Process has already gone.
        elif sys.platform == "linux":
            try:
                assert Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] == "Z"
            except FileNotFoundError:
                pass
    echo = [sys.executable, "-IBS", "-c", "import sys;sys.stdout.buffer.write(sys.stdin.buffer.read())"]
    assert speech._run(echo, b"back in use", timeout=60) == b"back in use"


def test_normalize_in_memory_and_no_remote_fallback(monkeypatch):
    calls = []
    monkeypatch.setattr(speech, "_probe", lambda: (speech._WIN, None))

    def decode(engine, pcm):
        calls.append((engine, len(pcm)))
        return "  hello  local  studio  "

    monkeypatch.setattr(speech, "_dictate", decode)
    result = speech.transcribe_bytes(wav(channels=2))
    assert calls == [(speech._WIN, 32000)]
    assert result["text"] == "hello local studio" and result["duration_s"] == 1
    assert result["offline"] is True and result["persisted_audio"] is False
    monkeypatch.setattr(speech, "_probe", lambda: (None, "No system language pack"))
    assert not speech.readiness()["ready"]
    with pytest.raises(speech.SpeechUnavailable, match="language pack"):
        speech.transcribe_bytes(wav())
    assert len(calls) == 1


@pytest.mark.parametrize("bad", [b"", b"abc", b"RIFF", wav(width=1), wav(rate=2000), wav(channels=3),
                                  wav(seconds=31), wav()[:-13]],
                         ids=["empty", "odd", "header", "width", "rate", "channels", "long", "truncated"])
def test_reject_invalid_or_oversize_recording(monkeypatch, bad):
    monkeypatch.setattr(speech, "_probe", lambda: pytest.fail("invalid recording reached the recognizer"))
    with pytest.raises(ValueError):
        speech.transcribe_bytes(bad)


def test_no_automatic_second_request_while_busy():
    assert speech._BUSY.acquire(blocking=False)
    try:
        with pytest.raises(speech.SpeechUnavailable, match="busy"):
            speech.transcribe_bytes(wav())
    finally:
        speech._BUSY.release()


def test_empty_transcript_cannot_become_a_request(monkeypatch):
    monkeypatch.setattr(speech, "_probe", lambda: (speech._WIN, None))
    monkeypatch.setattr(speech, "_dictate", lambda *_: " ")
    with pytest.raises(ValueError, match="clear request"):
        speech.transcribe_bytes(wav())


def test_debian_probe_needs_installed_data_before_filter(monkeypatch, tmp_path):
    monkeypatch.setattr(speech, "_MODEL", tmp_path)
    monkeypatch.setattr(speech, "_run", lambda *_: pytest.fail("no language pack"))
    assert not speech._linux_installed()


def test_debian_model_must_match_every_byte_of_signed_system_archive(monkeypatch, tmp_path):
    archive = tmp_path / "pack.deb"
    model = tmp_path / "model"
    model.mkdir()
    archive.write_bytes(b"synthetic archive fixture")
    installed = model / "example"
    installed.write_bytes(b"fixture")
    tar = io.BytesIO()
    with tarfile.open(fileobj=tar, mode="w") as files:
        row = tarfile.TarInfo("./usr/share/pocketsphinx/model/en-us/example")
        row.size = len(installed.read_bytes())
        files.addfile(row, io.BytesIO(installed.read_bytes()))

    def unpack(args, data, timeout):
        assert data == archive.read_bytes() and args == ["/usr/bin/dpkg-deb", "--fsys-tarfile", "-"]
        return tar.getvalue()

    monkeypatch.setattr(speech, "_run", unpack)
    monkeypatch.setattr(speech, "_MODEL", model)
    monkeypatch.setattr(speech, "_ARCHIVE", archive)
    monkeypatch.setattr(speech, "_SIZE", archive.stat().st_size)
    assert not speech._verified_files((("example", 1),))
    monkeypatch.setattr(speech, "_SHA", hashlib.sha256(archive.read_bytes()).hexdigest())
    assert speech._verified_files((("example", 2),))
    assert not speech._verified_files((("example", 3), ("extra", 4)))
    installed.write_bytes(b"changed")
    assert not speech._verified_files((("example", 5),))
    speech._verified_files.cache_clear()


def test_debian_filter_keeps_input_out_of_arguments(monkeypatch):
    data = b"never put this in the command line"

    def local(args, pcm, timeout):
        assert args[0] == "/usr/bin/ffmpeg" and "pipe:0" in args
        assert data not in str(args).encode() and pcm.startswith(data)
        assert timeout <= 40 and "http" not in str(args)
        return b"frame:1\nlavfi.asr.text=draw a rose\nframe:2\nlavfi.asr.text=with blue petals\n"

    monkeypatch.setattr(speech, "_run", local)
    assert speech._dictate(speech._LINUX, data) == "draw a rose with blue petals"


def test_draft_is_private_does_not_dispatch_and_checks_mic_guest_stop(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from scaffold.coordinator.server import create_app
    from scaffold.voice.barge_in import VoiceSessionController

    seen = []
    monkeypatch.setattr(speech, "_probe", lambda: (speech._WIN, None))
    monkeypatch.setattr(speech, "_windows_draft", lambda _: seen.append("called") or ("stop", False))
    monkeypatch.setattr(VoiceSessionController, "process_audio_wav",
                        lambda *a, **k: pytest.fail("draft reached the command path"))
    html = tmp_path / "desk.html"
    html.write_text("<title>local</title>", encoding="utf-8")
    app = create_app(tmp_path / "state", token="speech-test-user", hive_token="speech-test-worker",
                     html_path=html, use_dbos=False)
    endpoint = "/api/voice/utterance"
    body = {"mode": "draft", "audio_b64": base64.b64encode(wav()).decode()}
    with TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-HG-Token": "speech-test-user"}) as client:
        status = client.get("/api/health").json()
        assert status["voice_ready"] and status["speech_input"]["ready"]
        assert status["speech_input"]["shortcut_generation"] == status["speech_input"]["generation"]
        worker = client.get("/api/health", headers={"X-HG-Token": "speech-test-worker"}).json()
        assert "shortcut_generation" not in worker["speech_input"]
        body["generation"] = status["speech_input"]["generation"]
        assert client.post(endpoint, json=body, headers={"X-HG-Token": "speech-test-worker"}).status_code == 403
        assert client.post(endpoint, json={**body, "approval": True}).status_code == 400
        assert client.post(endpoint, json={**body, "sample_rate": True}).status_code == 400
        assert client.post(endpoint, json={**body, "generation": "stale"}).status_code == 409
        result = client.post(endpoint, json=body)
        assert result.status_code == 200 and result.json()["text"] == "stop"
        assert "no-store" in result.headers["cache-control"]
        assert client.get("/api/health").json()["voice_ready"] is True
        assert client.post("/api/voice/mic", json={"enabled": False}).status_code == 200
        assert "shortcut_generation" not in client.get("/api/health").json()["speech_input"]
        assert client.post(endpoint, json=body).status_code == 403
        assert not client.get("/api/health").json()["voice_ready"]
        assert client.post("/api/voice/mic", json={"enabled": True}).status_code == 200
        assert client.post("/api/profiles/guest/enter", json={}).status_code == 200
        assert "shortcut_generation" not in client.get("/api/health").json()["speech_input"]
        assert client.post(endpoint, json=body).status_code == 403
        assert client.post("/api/profiles/guest/exit", json={}).status_code == 200
        assert client.post(endpoint, json=body).status_code == 409
        assert client.post("/api/stop", json={}).status_code == 200
        assert "shortcut_generation" not in client.get("/api/health").json()["speech_input"]
        assert client.post(endpoint, json=body).status_code == 423
        assert seen == ["called"] and not list(tmp_path.rglob("*.wav"))


def test_command_and_arena_use_only_admitted_local_recognizer(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from scaffold.coordinator.server import create_app
    from scaffold.voice import stt
    from scaffold.voice.wakeword import EnergySpectralVAD

    def reject_legacy(*_, **__):
        pytest.fail("An unadmitted speech decoder was selected")

    monkeypatch.setattr(stt.FasterWhisperSTT, "_load", reject_legacy)
    monkeypatch.setattr(stt, "FasterWhisperSTT", reject_legacy)
    monkeypatch.setattr(EnergySpectralVAD, "contains_speech", lambda *_: True)
    monkeypatch.setattr(EnergySpectralVAD, "segments", lambda *_: [(0, 16000)])
    monkeypatch.setattr(speech, "_probe", lambda: (None, "No admitted recognizer"))
    html = tmp_path / "desk.html"
    html.write_text("<title>local</title>", encoding="utf-8")
    app = create_app(tmp_path / "state", token="speech-test-user", hive_token="speech-test-worker",
                     html_path=html, use_dbos=False)
    audio = {"audio_b64": base64.b64encode(wav(rate=16000)).decode(), "sample_rate": 16000}
    chant = {**audio, "vocabulary": ["petals", "blue"]}
    calls = []
    with TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-HG-Token": "speech-test-user"}) as client:
        health = client.get("/api/health").json()
        assert not health["voice_ready"] and "generation" not in health["speech_input"]
        assert health["speech_input"]["shortcut_generation"]
        assert client.post("/api/voice/utterance", json=audio).status_code == 503
        assert client.post("/api/arena/chant", json=chant).status_code == 503
        monkeypatch.setattr(speech, "_probe", lambda: (speech._LINUX, None))
        monkeypatch.setattr(speech, "_dictate", lambda engine, _: calls.append(engine) or "stop")
        assert client.post("/api/voice/utterance", json={**audio, "mode": "command"}).status_code == 503
        assert client.post("/api/voice/utterance", json=audio).status_code == 503
        assert not calls
        draft = client.post("/api/voice/utterance", json={**audio, "mode": "draft"})
        assert draft.status_code == 200 and draft.json()["text"] == "stop"
        assert "command" not in draft.json() and "no-store" in draft.headers["cache-control"]
        assert calls == [speech._LINUX]
        calls.clear()
        monkeypatch.setattr(speech, "_probe", lambda: (speech._WIN, None))
        monkeypatch.setattr(speech, "_dictate", lambda engine, _: calls.append(engine) or "blue petals")
        assert client.post("/api/arena/chant", json=chant).json()["words"] == ["blue", "petals"]
        monkeypatch.setattr(speech, "_dictate", lambda engine, _: calls.append(engine) or "stop")
        result = client.post("/api/voice/utterance", json={**audio, "mode": "command"})
        assert result.status_code == 200 and result.json()["command"] == "stop"
        assert "no-store" in result.headers["cache-control"]
        assert result.json()["stt"]["engine"] == speech._WIN and result.json()["persisted_audio"] is False
        assert calls == [speech._WIN, speech._WIN] and not list(tmp_path.rglob("*.wav"))
