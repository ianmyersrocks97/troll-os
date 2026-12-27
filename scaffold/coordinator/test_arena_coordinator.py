"""Arcane Arena coordinator: the /arena page gate, the closed command set, GPU reading, chant and the MCP app."""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import socket
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from scaffold.coordinator import routes_arena
from scaffold.coordinator.server import create_app
from scaffold.v4_forge.apps_forge import AppForge
from scaffold.v4_forge.tools_registry import ToolRegistry

REPO = Path(__file__).resolve().parents[2]
USER = {"X-HG-Token": "arena-user-token"}
HIVE = {"X-HG-Token": "arena-hive-token"}
TOOL_IDS = [f"pantheon_{t.split('.')[1]}" for t in routes_arena.TOOLS]
SHELL_CSP = ("<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; connect-src blob: data:\">")
ENV = ("HIVE_COORDINATOR_URL", "HIVE_COORDINATOR_TOKEN", "HIVE_COORDINATOR_READY_FILE")


def _app(tmp_path):
    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>main</title>", "utf-8")
    return create_app(tmp_path / "state", token=USER["X-HG-Token"], hive_token=HIVE["X-HG-Token"],
                      boot_token="arena-boot", html_path=html, use_dbos=False)


@pytest.fixture
def client(tmp_path):
    app = _app(tmp_path)
    events: list[dict] = []
    app.state.hub.listeners.append(events.append)
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        c.events = events
        yield c


def _command(c, tool, args, headers=USER):
    return c.post("/api/arena/command", json={"tool": tool, "args": args}, headers=headers)


def _arena_events(c):
    return [e for e in c.events if e.get("type") == "arena"]


def _stop(c):
    assert c.post("/api/stop", headers=USER).status_code == 200


def _guest(c):
    assert c.post("/api/profiles/guest/enter", headers=USER).status_code == 200


# ---- GET /arena ---------------------------------------------------------------------------------
def test_page_missing_then_served_with_live_csp(client, tmp_path):
    r = client.get("/arena", headers=USER)
    assert r.status_code == 404 and r.json()["detail"] == "Arena.local.html not built"
    (tmp_path / "Arena.local.html").write_text(f"<head>{SHELL_CSP}\n<title>Arena</title></head>", "utf-8")
    r = client.get("/arena", headers=USER)
    csp = r.headers["content-security-policy"]
    assert r.status_code == 200 and "connect-src 'self' blob: data:;" in csp
    assert "script-src 'unsafe-inline' 'wasm-unsafe-eval' blob:; worker-src blob:;" in csp
    assert r.text.count("Content-Security-Policy") == 1 and csp in r.text
    assert 'name="hg-coordinator"' in r.text and "arena-user-token" in r.text
    assert r.headers["cache-control"] == "no-store, private" and r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "no-referrer"
    main = client.get("/", headers=USER)
    assert "wasm-unsafe-eval" not in main.headers["content-security-policy"]


def test_page_same_gate_as_root(client, tmp_path):
    (tmp_path / "Arena.local.html").write_text("<title>Arena</title>", "utf-8")
    assert client.get("/arena").status_code == 401
    assert client.get("/arena", headers=HIVE).status_code == 401
    assert client.get("/arena", headers={**USER, "Origin": "http://evil.example"}).status_code == 403
    assert client.get("/arena", headers={**USER, "Accept": "application/json"}).status_code == 406
    assert client.get("/arena?boot=wrong").status_code == 401
    r = client.get("/arena?boot=arena-boot", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/arena"
    assert client.get("/arena").status_code == 200  # the cookie from the launch token
    assert client.get("/arena?boot=arena-boot").status_code == 401  # single use


def test_world_page_has_the_same_gate_and_reaches_only_the_telemetry_service(client):
    assert client.get("/world").status_code == 401
    assert client.get("/world", headers=HIVE).status_code == 401
    assert client.get("/world", headers={**USER, "Origin": "http://evil.example"}).status_code == 403
    r = client.get("/world", headers=USER)
    assert r.status_code in (200, 404)  # 404 until client/build.mjs has run
    if r.status_code == 200:
        csp = r.headers["content-security-policy"]
        assert "connect-src 'self' ws://127.0.0.1:8765 ws://127.0.0.1:8766 blob: data:;" in csp
        assert r.text.count('http-equiv="Content-Security-Policy"') == 1 and 'name="hg-coordinator"' in r.text


# ---- POST /api/arena/command --------------------------------------------------------------------
GOOD = [
    ("pantheon.set_scene_state", {"state": "gearing_up", "god": "sun_wukong"}),
    ("pantheon.play_victory_present", {"label": "x" * 80}),
    ("pantheon.queue_world_build", {"item": "cottage", "count": 5, "overnight": True}),
    ("pantheon.genie_morph", {"form": "orb"}),
    ("pantheon.cast_spell", {"spell": "fire.nova", "at": [0, -200, 1.5]}),
    ("pantheon.reset_arena", {}),
]
BAD = [
    ("pantheon.launch", {}), ("reset_arena", {}), (None, {}), (["x"], {}),
    ("pantheon.reset_arena", []), ("pantheon.reset_arena", {"x": 1}),
    ("pantheon.set_scene_state", {}), ("pantheon.set_scene_state", {"state": "party"}),
    ("pantheon.set_scene_state", {"state": "transition", "god": "thor"}),
    ("pantheon.set_scene_state", {"state": "transition", "god": None}),
    ("pantheon.set_scene_state", {"state": "transition", "run": "rm"}),
    ("pantheon.play_victory_present", {"label": "x" * 81}), ("pantheon.play_victory_present", {"label": 3}),
    ("pantheon.play_victory_present", {"label": "a\nb"}),
    ("pantheon.queue_world_build", {"item": "castle"}),
    ("pantheon.queue_world_build", {"item": "well", "count": 0}),
    ("pantheon.queue_world_build", {"item": "well", "count": 6}),
    ("pantheon.queue_world_build", {"item": "well", "count": True}),
    ("pantheon.queue_world_build", {"item": "well", "count": 1.0}),
    ("pantheon.queue_world_build", {"item": "well", "overnight": "yes"}),
    ("pantheon.genie_morph", {"form": "dragon"}),
    ("pantheon.cast_spell", {"spell": "fire"}), ("pantheon.cast_spell", {"spell": "Fire.nova"}),
    ("pantheon.cast_spell", {"spell": "fire.nova\n"}),
    ("pantheon.cast_spell", {"spell": "a.b", "at": [0, 0]}),
    ("pantheon.cast_spell", {"spell": "a.b", "at": [0, 0, 201]}),
    ("pantheon.cast_spell", {"spell": "a.b", "at": [0, 0, True]}),
    ("pantheon.cast_spell", {"spell": "a.b", "at": [0, 0, "1"]}),
    ("pantheon.cast_spell", {"spell": "a.b", "at": [0, 0, 10 ** 400]}),
]


@pytest.mark.parametrize("tool,args", GOOD)
def test_command_publishes(client, tool, args):
    assert _command(client, tool, args).status_code == 200
    assert _arena_events(client) == [{"type": "arena", "tool": tool, "args": args}]


@pytest.mark.parametrize("tool,args", BAD)
def test_command_refuses(client, tool, args):
    assert _command(client, tool, args).status_code == 400
    assert not _arena_events(client)


def test_command_malformed_and_unauthorised(client):
    for raw in (b"", b"[]", b"{", b'{"tool":"pantheon.reset_arena"}',
                b'{"tool":"pantheon.reset_arena","args":{},"extra":1}',
                b'{"tool":"pantheon.cast_spell","args":{"spell":"a.b","at":[NaN,0,0]}}',
                b'{"tool":"pantheon.cast_spell","args":{"spell":"a.b","at":[Infinity,0,0]}}'):
        assert client.post("/api/arena/command", content=raw, headers=USER).status_code == 400, raw
    assert client.post("/api/arena/command", content=b" " * 5000, headers=USER).status_code == 413
    body = {"tool": "pantheon.reset_arena", "args": {}}
    assert client.post("/api/arena/command", json=body).status_code == 401
    assert client.post("/api/arena/command", json=body, headers={"X-HG-Token": "nope"}).status_code == 401
    assert client.post("/api/arena/command", json=body,
                       headers={**USER, "Origin": "http://evil.example"}).status_code == 403
    assert not _arena_events(client)
    assert _command(client, "pantheon.reset_arena", {}, HIVE).status_code == 200  # picture only


def test_command_refused_for_guest_and_stop(client):
    _guest(client)
    assert _command(client, "pantheon.reset_arena", {}).status_code == 403
    assert client.post("/api/profiles/guest/exit", headers=USER).status_code == 200
    _stop(client)
    assert _command(client, "pantheon.reset_arena", {}).status_code == 423
    assert not _arena_events(client)


def test_gods_match_the_boards():
    text = (REPO / "scaffold/interface/genesis/spatial/boards.mjs").read_text("utf-8")
    ids = re.findall(r"^  \['([a-z_]+)',", text, re.M)
    assert len(ids) == 24 and set(ids) == routes_arena.GODS


# ---- GET /api/arena/gpu -------------------------------------------------------------------------
def test_gpu_known_unknown_unauthorised(client, monkeypatch):
    monkeypatch.setattr(routes_arena, "_GPU_EVERY_S", 0)
    from scaffold.gateway import vram_swap

    monkeypatch.setattr(vram_swap, "sample_vram_mib",
                        lambda: {"used_mib": 1000, "total_mib": 16000, "free_mib": 15000})
    assert client.get("/api/arena/gpu", headers=USER).json() == {
        "ok": True, "used_mib": 1000, "free_mib": 15000, "total_mib": 16000, "reason": None}

    def broken():
        raise FileNotFoundError("nvidia-smi")

    monkeypatch.setattr(vram_swap, "sample_vram_mib", broken)
    r = client.get("/api/arena/gpu", headers=USER).json()
    assert r["ok"] is False and r["used_mib"] is r["free_mib"] is r["total_mib"] is None and r["reason"]
    assert client.get("/api/arena/gpu").status_code == 401


# ---- POST /api/arena/chant ----------------------------------------------------------------------
@pytest.fixture
def stt(monkeypatch):
    """Stand in for the local recognizer and VAD while exercising the route."""
    from scaffold.voice import local_speech as module, wakeword

    said = {"text": "", "calls": 0, "speech": True}

    class Fake:
        def transcribe_bytes(self, pcm, rate, *, cancelled):
            assert not cancelled()
            said["calls"] += 1
            return {"text": said["text"]}

    monkeypatch.setattr(module, "_probe", lambda: (module._WIN, None))
    monkeypatch.setattr(module, "transcribe_bytes", Fake().transcribe_bytes)
    monkeypatch.setattr(wakeword.EnergySpectralVAD, "contains_speech", lambda self, pcm: said["speech"])
    return said


def _chant(c, *, headers=USER, **change):
    pcm = np.zeros(1600, dtype=np.int16).tobytes()
    body = {"audio_b64": base64.b64encode(pcm).decode(), "sample_rate": 16000,
            "vocabulary": ["ignis", "nova", "aqua", "don't"], **change}
    return c.post("/api/arena/chant", json=body, headers=headers)


def test_chant_returns_only_vocabulary_words_in_order(client, stt):
    stt["text"] = "My secret: Nova, then ignis and NOVA."
    r = _chant(client)
    assert r.status_code == 200 and set(r.json()) == {"ok", "words", "ms"}
    assert r.json()["words"] == ["nova", "ignis", "nova"] and "secret" not in r.text
    assert not _arena_events(client) and not [e for e in client.events if e.get("type") == "voice"]


def test_chant_never_runs_voice_commands(client, stt):
    stt["text"] = "go quiet"
    assert _chant(client, vocabulary=["quiet"]).json()["words"] == ["quiet"]
    assert client.get("/api/voice/status", headers=USER).json()["quiet_mode"] is False


def test_chant_silence_is_not_transcribed(client, stt):
    stt.update(text="nova", speech=False)
    assert _chant(client).json()["words"] == [] and stt["calls"] == 0


@pytest.mark.parametrize("text", ["stop", "nova stop", "stop the fire now", "ignis stop nova ignis aqua"])
def test_chant_stop_still_stops(client, stt, text):
    stt["text"] = text
    r = _chant(client).json()
    assert r["stop"] is True and r["words"] == []
    assert any(e.get("type") == "voice" and e["payload"].get("command") == "stop" for e in client.events)


@pytest.mark.parametrize("enter,code", [(_guest, 403), (_stop, 423)])
def test_chant_disabled_sessions_do_not_decode_and_dedicated_stop_works(client, stt, enter, code):
    enter(client)
    for text in ("ignis nova", "stop"):
        stt["text"] = text
        r = _chant(client)
        assert r.status_code == code and "words" not in r.json()
        assert "no-store" in r.headers["cache-control"] and stt["calls"] == 0
    _stop(client)
    assert any(event.get("type") == "stop" for event in client.events)


def test_chant_debian_is_draft_only_and_refused_before_audio_handling(client, stt, monkeypatch):
    from scaffold.voice import local_speech

    monkeypatch.setattr(local_speech, "_probe", lambda: (local_speech._LINUX, None))
    monkeypatch.setattr(local_speech, "_pcm", lambda *_: pytest.fail("should not decode this audio"))
    r = _chant(client)
    assert r.status_code == 503 and "no-store" in r.headers["cache-control"] and stt["calls"] == 0


def test_chant_health_generation_binds_before_post_even_after_guest_exit(client, stt):
    from scaffold.voice import local_speech

    initial = client.get("/api/health", headers=USER).json()["speech_input"]
    assert initial["engine"] == local_speech._WIN
    stt["text"] = "nova"
    valid = _chant(client, generation=initial["generation"])
    assert valid.json()["words"] == ["nova"] and "no-store" in valid.headers["cache-control"]
    _guest(client)
    assert client.post("/api/profiles/guest/exit", headers=USER).status_code == 200
    for stale in (initial["generation"], None, 0):
        assert _chant(client, generation=stale).status_code == 409
    assert stt["calls"] == 1


def test_chant_mic_off(client, stt):
    assert client.post("/api/voice/mic", json={"enabled": False}, headers=USER).status_code == 200
    stt["text"] = "nova"
    assert _chant(client).status_code == 409 and stt["calls"] == 0


def test_chant_unauthorised(client, stt):
    for headers, status in [({}, 401), (HIVE, 403)]:
        r = _chant(client, headers=headers)
        assert r.status_code == status and "no-store" in r.headers["cache-control"]
    assert stt["calls"] == 0


@pytest.mark.parametrize("change,status", [
    ({"vocabulary": []}, 400), ({"vocabulary": ["a"]}, 400), ({"vocabulary": ["Nova"]}, 400),
    ({"vocabulary": ["no va"]}, 400), ({"vocabulary": ["nova"] * 81}, 400), ({"vocabulary": "nova"}, 400),
    ({"vocabulary": [1]}, 400), ({"sample_rate": 0}, 400), ({"sample_rate": "16000"}, 400),
    ({"sample_rate": 96000}, 400), ({"audio_b64": ""}, 400), ({"audio_b64": "!!!"}, 400),
    ({"audio_b64": 5}, 400), ({"extra": 1}, 400),
    ({"audio_b64": base64.b64encode(b"RIFF" + b"junk" * 40).decode()}, 400),
    ({"audio_b64": base64.b64encode(bytes(320_002)).decode()}, 413),  # just over 10 s at 16 kHz
    ({"audio_b64": base64.b64encode(bytes(1024 * 1024 + 2)).decode(), "sample_rate": 48000}, 413),
    ({"audio_b64": "A" * 1_600_000}, 413),
])
def test_chant_malformed(client, stt, change, status):
    assert _chant(client, **change).status_code == status
    assert stt["calls"] == 0


def test_chant_without_a_local_model(client, stt, monkeypatch):
    from scaffold.voice import local_speech as module

    def missing(pcm, rate, *, cancelled):
        raise OSError("model cache is missing")

    monkeypatch.setattr(module, "transcribe_bytes", missing)
    r = _chant(client)
    assert r.status_code == 503 and r.json()["detail"] == "local speech model unavailable (OSError)"


# ---- the pantheon_arena app ---------------------------------------------------------------------
@pytest.fixture
def no_env(monkeypatch):
    for name in ENV:
        monkeypatch.delenv(name, raising=False)


def _arena_app():
    return AppForge(ToolRegistry()).activate("pantheon_arena")


def test_app_has_exactly_the_six_tools(no_env):
    assert sorted(asyncio.run(_arena_app().list_tools())) == sorted(TOOL_IDS)


def test_app_without_a_coordinator_says_so(no_env, monkeypatch, tmp_path):
    srv = _arena_app()
    r = asyncio.run(srv.call("pantheon_reset_arena", {}))
    assert r["ok"] is False and "no coordinator" in r["why"]
    monkeypatch.setenv("HIVE_COORDINATOR_READY_FILE", str(tmp_path / "absent.json"))
    assert "no coordinator" in asyncio.run(srv.call("pantheon_reset_arena", {}))["why"]
    monkeypatch.setenv("HIVE_COORDINATOR_TOKEN", "t")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setenv("HIVE_COORDINATOR_URL", f"http://127.0.0.1:{port}")
    assert "no coordinator" in asyncio.run(srv.call("pantheon_reset_arena", {}))["why"]
    monkeypatch.setenv("HIVE_COORDINATOR_URL", "http://192.168.1.2:8765")
    assert "not sent" in asyncio.run(srv.call("pantheon_reset_arena", {}))["why"]


def test_mcp_client_reaches_the_running_coordinator(no_env, tmp_path):
    """A real stdio MCP client, the app's server process and a coordinator listening on loopback."""
    import uvicorn
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    app = _app(tmp_path)
    events: list[dict] = []
    app.state.hub.listeners.append(events.append)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 30
        while not server.started:
            assert time.monotonic() < deadline and thread.is_alive(), "coordinator did not start"
            time.sleep(0.05)
        ready = tmp_path / "ready.json"
        ready.write_text(json.dumps({"baseUrl": f"http://127.0.0.1:{sock.getsockname()[1]}",
                                     "token": USER["X-HG-Token"]}), "utf-8")
        env = {**os.environ, "HIVE_COORDINATOR_READY_FILE": str(ready)}

        async def drive():
            params = StdioServerParameters(command=sys.executable, args=["-B", "-m", "scaffold.v4_forge.arena_tools"],
                                           cwd=str(REPO), env=env)
            async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
                await session.initialize()
                names = [t.name for t in (await session.list_tools()).tools]
                good = await session.call_tool("pantheon_genie_morph", {"args": {"form": "anvil"}})
                bad = await session.call_tool("pantheon_genie_morph", {"args": {"form": "dragon"}})
                return names, good.content[0].text, bad.content[0].text

        names, good, bad = asyncio.run(asyncio.wait_for(drive(), 900))  # a hang guard: cold imports take minutes on a loaded PC
    finally:
        server.should_exit = True
        thread.join(15)
    assert sorted(names) == sorted(TOOL_IDS)
    assert json.loads(good)["ok"] is True and "not an allowed value" in json.loads(bad)["why"]
    assert [e for e in events if e.get("type") == "arena"] == [
        {"type": "arena", "tool": "pantheon.genie_morph", "args": {"form": "anvil"}}]


def test_chant_refuses_a_small_file_that_claims_to_be_long(client, stt):
    import struct

    def riff(rate, frames):
        head = b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate, 1, 8) + b"data" + struct.pack("<I", frames)
        return b"RIFF" + struct.pack("<I", len(head) + frames) + head + b"\x80" * frames

    def send(data):
        return client.post("/api/arena/chant", headers=USER, json={"audio_b64": base64.b64encode(data).decode(),
                                                     "sample_rate": 16000, "vocabulary": ["nova"]})
    assert send(riff(1, 4000)).status_code == 400
    assert send(riff(8000, 81_000)).status_code == 413
    assert stt["calls"] == 0


def test_arena_tools_never_carry_the_token_through_a_redirect(monkeypatch):
    import http.server
    import threading

    from scaffold.v4_forge import arena_tools

    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.send_response(302)
            self.send_header("Location", "/elsewhere")
            self.end_headers()

        def do_GET(self):
            seen.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *_):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        monkeypatch.delenv("HIVE_COORDINATOR_READY_FILE", raising=False)
        monkeypatch.setenv("HIVE_COORDINATOR_URL", f"http://127.0.0.1:{server.server_port}")
        monkeypatch.setenv("HIVE_COORDINATOR_TOKEN", "t")
        with pytest.raises(arena_tools.ConfigError):
            arena_tools._send("reset_arena", {})
        assert seen == []
        monkeypatch.setenv("HIVE_COORDINATOR_URL", f"http://user@127.0.0.1:{server.server_port}")
        with pytest.raises(arena_tools.ConfigError, match="loopback"):
            arena_tools._send("reset_arena", {})
    finally:
        server.shutdown()
