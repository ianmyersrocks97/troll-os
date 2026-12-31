import asyncio
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import telemetry_daemon as t  # noqa: E402

G = t.GIB
BLOCKS = [t.CELLS - 5, 0, 5, t.KINDS - 1]


def state(rev, **more):
    return {"version": 1, "rev": rev, "blocks": BLOCKS, **more}


@pytest.mark.parametrize("used,mode,tier", [
    (0, "NORMAL", 0), (59.99, "NORMAL", 0), (60, "NORMAL", 1), (74.99, "NORMAL", 1),
    (75, "PRESSURE", 2), (79.99, "PRESSURE", 2), (80, "PRESSURE", 3), (85, "PRESSURE", 3),
    (85.01, "CRITICAL", 4), (100, "CRITICAL", 4)])
def test_governor_thresholds(used, mode, tier):
    assert (t.governor(used, 100), t.escalation(used, 100)) == (mode, tier)


@pytest.mark.parametrize("used,total", [(1, 0), (1, -1), (-1, 100), (float("nan"), 100), (1, float("nan")), (1, float("inf"))])
def test_governor_does_not_guess(used, total):
    assert t.governor(used, total) is None and t.escalation(used, total) == 0


def test_message_shape():
    m = t.payload({"used": 8 * G, "total": 16 * G, "load": 40, "temp": 62.5}, 33 * G, 40, 91.2, 3)
    assert m["gpu"] == {"vram_used_gb": 8.0, "vram_total_gb": 16.0, "load_pct": 40, "temp_c": 62.5,
                        "arcane_heat": .5, "escalation_tier": 0, "vram_governor_mode": "NORMAL"}
    assert m["ram"] == {"active_bot_slots": 3, "max_bot_slots": 16}
    assert m["cpu"] == {"worker_speed_mult": .7}
    assert m["storage"] == {"vault_crates_filled": 18, "vault_crates_total": 20}


def test_unreadable_card_is_unknown_not_zero():
    gpu = t.payload(None, 3 * G, 100, 0, 9)["gpu"]
    assert gpu.pop("escalation_tier") == 0 and set(gpu.values()) == {None}
    m = t.payload(None, .5 * G, 100, 0, 9)
    assert m["ram"] == {"active_bot_slots": 1, "max_bot_slots": 1} and m["cpu"]["worker_speed_mult"] == .25


def test_room_keeps_revisions_and_rescues_a_broken_file(tmp_path):
    room = t.Room(tmp_path / "deep" / "boxworld_state.json")
    assert room.load() is None
    assert room.save(state(0, name="Höhle")) == {"ok": True, "rev": 1}
    assert room.load()["name"] == "Höhle"
    assert room.save(state(0))["error"] == "conflict"          # an old tab
    assert room.save(state(1, name="b"))["rev"] == 2
    assert json.loads(room.path.with_suffix(".previous.json").read_text("utf-8"))["rev"] == 1
    for bad in (None, [], {}, {**state(2), "version": 2}, {**state(2), "version": True}, state(True), state(-1),
                {"version": 1, "rev": 2}, state(2, blocks=[t.CELLS, t.KINDS]), state(2, blocks=[t.CELLS - 1, 0]),
                state(2, blocks=[t.CELLS]), state(2, blocks=[t.CELLS + 1, 0, -1, 0]), state(2, blocks=[True, 0, t.CELLS - 1, 0])):
        assert not room.save(bad)["ok"]
    kept = []
    for text in ("{oops", json.dumps(state(7, blocks="gone")), "{oops again"):        # each one is kept, also in the same second
        room.path.write_text(text, "utf-8")
        assert room.load() is None and room.load() is None
        kept.append(room.broken)
        assert (room.path.parent / room.broken).read_text("utf-8") == text
    assert len(set(kept)) == 3
    assert room.save(state(0))["ok"] and room.broken is None
    room.path.write_text("{oops", "utf-8")
    assert room.load() is None and room.broken
    room.path.write_text(json.dumps(state(4)), "utf-8")                  # he put a good copy back himself
    assert room.load()["rev"] == 4 and room.broken is None


def test_a_save_that_fails_leaves_the_room_in_place(tmp_path, monkeypatch):
    room = t.Room(tmp_path / "boxworld_state.json")
    room.save(state(0))
    real = t.os.replace

    def refuse(a, b):
        assert room.path.exists()
        if Path(b) == room.path:
            raise PermissionError("held by another program")
        real(a, b)

    monkeypatch.setattr(t.os, "replace", refuse)
    with pytest.raises(PermissionError):
        room.save(state(1))
    assert room.load()["rev"] == 1


def test_page_and_service_mean_the_same_room():
    text = (Path(t.__file__).resolve().parents[1] / "client/src/world/room.js").read_text("utf-8")
    w, h, d = map(int, re.search(r"W = (\d+), H = (\d+), D = (\d+)", text).groups())
    table = re.search(r"BLOCKS = Object\.freeze\(\[null,(.*?)\]\)", text, re.S)[1]
    assert (w * h * d, table.count("{id:") + 1) == (t.CELLS, t.KINDS)


def test_socket_end_to_end(tmp_path):
    from websockets.asyncio.client import connect
    from websockets.asyncio.server import serve as open_socket
    from websockets.exceptions import InvalidStatus

    page = tmp_path / "page.html"
    page.write_text("<title>tree</title>", "utf-8")

    async def run():
        d = t.Daemon(t.Room(tmp_path / "boxworld_state.json"), page)
        d.card.read = lambda: {"used": 90, "total": 100, "load": 1, "temp": None}
        async with open_socket(d.handle, t.HOST, 0, process_request=d.http) as server:
            port = server.sockets[0].getsockname()[1]
            beat = asyncio.create_task(d.beat())
            url, mine = f"ws://127.0.0.1:{port}", f"http://127.0.0.1:{port}"
            tok = d.session_token
            tok_url = f"{url}/?token={tok}"
            for origin in (None, "null", "https://example.com", "http://127.0.0.1.example.com:80", "http://127.0.0.1"):
                with pytest.raises(InvalidStatus):
                    async with connect(tok_url, origin=origin):
                        pass
            # Missing, empty, wrong, duplicate, and conflicting query/header tokens all refused (403).
            for bad_url, extra_hdrs in (
                (url, None),
                (f"{url}/?token=", None),
                (f"{url}/?token=wrong-token-value-1234", None),
                (f"{url}/?token={tok}&token=wrong-token-value", None),
                (f"{url}/?token={tok}", {t.SESSION_TOKEN_HEADER: "wrong-token-value"}),
            ):
                with pytest.raises(InvalidStatus):
                    async with connect(bad_url, origin=mine, additional_headers=extra_hdrs):
                        pass

            # Header-only token works.
            async with connect(url, origin=mine, additional_headers={t.SESSION_TOKEN_HEADER: tok}) as ws_hdr:
                await ws_hdr.send('{"type":"world_load"}')
                assert json.loads(await asyncio.wait_for(ws_hdr.recv(), 5))["type"] in ("telemetry", "world")

            async with connect(tok_url, origin=mine) as ws:
                async def hear(kind):
                    while (m := json.loads(await asyncio.wait_for(ws.recv(), 5)))["type"] != kind:
                        pass
                    return m

                await ws.send('{"type":"bots","active":1}')
                await hear("telemetry")
                m = await hear("telemetry")
                assert m["gpu"]["vram_governor_mode"] == "CRITICAL" and m["ram"]["active_bot_slots"] == 1
                await ws.send("nonsense")
                await hear("error")
                await ws.send('[1]')
                await hear("error")
                await ws.send(json.dumps({"type": "world_save", "state": state(0)}))
                assert (await hear("world_saved"))["rev"] == 1
                await ws.send('{"type":"world_load"}')
                assert (await hear("world"))["state"]["rev"] == 1
            await asyncio.sleep(.05)
            assert not d.clients

            async def get(head):
                r, w = await asyncio.open_connection("127.0.0.1", port)
                w.write(head.encode())
                text = (await r.read()).decode()
                w.close()
                return text

            resp = await get("GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
            assert "<title>tree</title>" in resp
            assert "Cache-Control: no-store, private" in resp
            m_meta = re.search(r'<meta name="hg-telemetry" content="([^"]+)">', resp)
            assert m_meta is not None
            import html as _html
            assert json.loads(_html.unescape(m_meta.group(1))) == {"token": tok}
            body_bytes = resp.split("\r\n\r\n", 1)[1].encode("utf-8")
            assert f"Content-Length: {len(body_bytes)}" in resp
            assert " 403 " in await get("GET / HTTP/1.1\r\nHost: evil.example\r\n\r\n")
            assert " 404 " in await get("GET /../x HTTP/1.1\r\nHost: localhost\r\n\r\n")
            assert " 400 " in await get("GET //[ HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
            assert " 400 " in await get(
                f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nUpgrade: websocket\r\n\r\n"
            )
            # Raw 0xff in token query fails closed with 403 (no 500 traceback).
            r_raw, w_raw = await asyncio.open_connection("127.0.0.1", port)
            port_b = str(port).encode("ascii")
            w_raw.write(
                b"GET /?token=\xff\xff HTTP/1.1\r\n"
                b"Host: 127.0.0.1:" + port_b + b"\r\n"
                b"Origin: http://127.0.0.1:" + port_b + b"\r\n"
                b"Connection: Upgrade\r\nUpgrade: websocket\r\nSec-WebSocket-Version: 13\r\n"
                b"Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n\r\n"
            )
            raw_reply = (await r_raw.read()).decode("latin1")
            w_raw.close()
            assert " 403 " in raw_reply

            # /session-token is strictly same-origin, zero CORS, no-store.
            st_ok = await get(f"GET /session-token HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nOrigin: http://127.0.0.1:{port}\r\nSec-Fetch-Site: same-origin\r\n\r\n")
            assert " 200 " in st_ok and "Access-Control-Allow-Origin" not in st_ok
            assert json.loads(st_ok.split("\r\n\r\n", 1)[1])["token"] == tok
            st_xorg = await get(f"GET /session-token HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nOrigin: http://evil.example\r\n\r\n")
            assert " 403 " in st_xorg
            st_sfs = await get(f"GET /session-token HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nSec-Fetch-Site: cross-site\r\n\r\n")
            assert " 403 " in st_sfs
            beat.cancel()

    asyncio.run(run())


def test_session_token_validation_junction_and_descriptor_ownership(tmp_path, monkeypatch):
    for bad_tok in ("short", "a" * 20 + "\n", "a" * 20 + "\ud800", "é" * 20):
        with pytest.raises(ValueError):
            t.Daemon(t.Room(tmp_path / "boxworld_state.json"), session_token=bad_tok)

    state_file = tmp_path / "boxworld_state.json"
    tok = "valid_session_token_value_123456"
    desc = t.write_session_descriptor(state_file, port=8766, token=tok)
    assert desc.is_file()
    assert t.read_session_descriptor(state_file) == {"port": 8766, "token": tok}

    # Junction/reparse points refused on both write and read.
    real_is_link = t._is_link_or_reparse
    monkeypatch.setattr(t, "_is_link_or_reparse", lambda p: Path(p) == desc or real_is_link(p))
    assert t.read_session_descriptor(state_file) is None
    with pytest.raises(ValueError, match="junction|symlink"):
        t.write_session_descriptor(state_file, port=8766, token=tok)
    monkeypatch.setattr(t, "_is_link_or_reparse", real_is_link)

    desc.unlink()
    assert t.read_session_descriptor(state_file) is None

    # Deeply nested JSON inside telemetry_session.json returns None (no RecursionError).
    desc.write_text("[" * 2500 + "]" * 2500, "utf-8")
    assert t.read_session_descriptor(state_file) is None
    desc.unlink()

    # I1: Daemon A exiting must not unlink Daemon B's descriptor.
    async def run_two():
        d_a = t.Daemon(t.Room(state_file), session_token="token_daemon_a_1234567890")
        d_b = t.Daemon(t.Room(state_file), session_token="token_daemon_b_1234567890")
        task_a = asyncio.create_task(t.serve(d_a, 0))
        await asyncio.sleep(0.15)
        t.write_session_descriptor(state_file, port=9101, token=d_b.session_token)
        task_a.cancel()
        try:
            await task_a
        except asyncio.CancelledError:
            pass
        assert t.read_session_descriptor(state_file) == {"port": 9101, "token": d_b.session_token}

    asyncio.run(run_two())


def test_governor_hysteresis_and_escalation_parity(tmp_path):
    # Oscillation around 75%: rises at 75%, holds PRESSURE until strictly below 70%.
    seq_75 = [
        (74.0, "NORMAL", {0, 1}),
        (75.0, "PRESSURE", {2, 3}),
        (74.0, "PRESSURE", {2, 3}),
        (71.0, "PRESSURE", {2, 3}),
        (70.0, "PRESSURE", {2, 3}),
        (69.9, "NORMAL", {0, 1}),
    ]
    prev = None
    for pct, want_mode, want_tiers in seq_75:
        mode = t.governor(pct, 100, prev_mode=prev)
        tier = t.escalation(pct, 100, prev_mode=prev)
        assert mode == want_mode, (pct, prev, mode)
        assert tier in want_tiers, (pct, prev, mode, tier)
        prev = mode

    # Oscillation around 85%: rises above 85%, holds CRITICAL until <= 80%, then PRESSURE, then NORMAL < 70%.
    seq_85 = [
        (85.0, "PRESSURE", {2, 3}),
        (85.5, "CRITICAL", {4}),
        (84.0, "CRITICAL", {4}),
        (81.0, "CRITICAL", {4}),
        (80.1, "CRITICAL", {4}),
        (80.0, "PRESSURE", {2, 3}),
        (72.0, "PRESSURE", {2, 3}),
        (69.9, "NORMAL", {0, 1}),
    ]
    prev = None
    for pct, want_mode, want_tiers in seq_85:
        mode = t.governor(pct, 100, prev_mode=prev)
        tier = t.escalation(pct, 100, prev_mode=prev)
        assert mode == want_mode, (pct, prev, mode)
        assert tier in want_tiers, (pct, prev, mode, tier)
        prev = mode

    # Daemon.sample holds state across readings and resets cleanly when card becomes unreadable.
    d = t.Daemon(t.Room(tmp_path / "boxworld_state.json"))
    readings = [
        {"used": 86, "total": 100, "load": 50, "temp": 70},
        {"used": 82, "total": 100, "load": 40, "temp": 68},
        None,
        {"used": 82, "total": 100, "load": 40, "temp": 68},
    ]
    it = iter(readings)
    d.card.read = lambda: next(it)

    m1 = d.sample()["gpu"]
    assert (m1["vram_governor_mode"], m1["escalation_tier"]) == ("CRITICAL", 4)
    m2 = d.sample()["gpu"]
    assert (m2["vram_governor_mode"], m2["escalation_tier"]) == ("CRITICAL", 4)
    m3 = d.sample()["gpu"]
    assert (m3["vram_governor_mode"], m3["escalation_tier"]) == (None, 0)
    m4 = d.sample()["gpu"]
    assert (m4["vram_governor_mode"], m4["escalation_tier"]) == ("PRESSURE", 3)


def test_nvidia_power_state_watchdog_only_alerts_during_active_load():
    # Normal RTX 5070 Ti idle (P8 ~21 W, low load): never alerts.
    idle = t.payload({"used": 5 * G, "total": 16 * G, "load": 4, "temp": 44, "pstate": 8, "power_w": 21.0}, 32 * G, 10, 50, 0)["gpu"]
    assert idle["pstate"] == 8 and idle["power_w"] == 21.0 and idle["power_throttled"] is False
    assert "power_throttle_note" not in idle

    # Normal active inference (P0/P2, high power): never alerts.
    active_ok = t.payload({"used": 10 * G, "total": 16 * G, "load": 92, "temp": 66, "pstate": 0, "power_w": 185.0}, 32 * G, 25, 50, 1)["gpu"]
    assert active_ok["power_throttled"] is False

    # Stuck P5/P7 low-power state (~14 W) during active inference (>=35% load): alerts clearly.
    stuck = t.payload({"used": 10 * G, "total": 16 * G, "load": 78, "temp": 48, "pstate": 7, "power_w": 14.2}, 32 * G, 20, 50, 1)["gpu"]
    assert stuck["power_throttled"] is True
    assert "P7" in stuck["power_throttle_note"] and "14.2 W" in stuck["power_throttle_note"]
