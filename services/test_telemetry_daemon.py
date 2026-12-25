import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import telemetry_daemon as t  # noqa: E402

G = t.GIB


@pytest.mark.parametrize("used,mode,tier", [
    (0, "NORMAL", 0), (59.99, "NORMAL", 0), (60, "NORMAL", 1), (74.99, "NORMAL", 1),
    (75, "PRESSURE", 2), (79.99, "PRESSURE", 2), (80, "PRESSURE", 3), (85, "PRESSURE", 3),
    (85.01, "CRITICAL", 4), (100, "CRITICAL", 4)])
def test_governor_thresholds(used, mode, tier):
    assert (t.governor(used, 100), t.escalation(used, 100)) == (mode, tier)


@pytest.mark.parametrize("used,total", [(1, 0), (1, -1), (-1, 100), (float("nan"), 100)])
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
    assert room.save({"version": 1, "rev": 0, "name": "Höhle"}) == {"ok": True, "rev": 1}
    assert room.load()["name"] == "Höhle"
    assert room.save({"version": 1, "rev": 0})["error"] == "conflict"          # an old tab
    assert room.save({"version": 1, "rev": 1, "name": "b"})["rev"] == 2
    assert json.loads(room.path.with_suffix(".previous.json").read_text("utf-8"))["rev"] == 1
    for bad in (None, [], {}, {"version": 2, "rev": 0}, {"version": 1, "rev": True}, {"version": 1, "rev": -1}):
        assert not room.save(bad)["ok"]
    room.path.write_text("{oops", "utf-8")
    assert room.load() is None and room.path.with_suffix(".broken.json").read_text("utf-8") == "{oops"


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
            for origin in (None, "null", "https://example.com", "http://127.0.0.1.example.com:80", "http://127.0.0.1"):
                with pytest.raises(InvalidStatus):
                    async with connect(url, origin=origin):
                        pass
            async with connect(url, origin=mine) as ws:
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
                await ws.send('{"type":"world_save","state":{"version":1,"rev":0}}')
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

            assert "<title>tree</title>" in await get("GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
            assert " 403 " in await get("GET / HTTP/1.1\r\nHost: evil.example\r\n\r\n")
            assert " 404 " in await get("GET /../x HTTP/1.1\r\nHost: localhost\r\n\r\n")
            beat.cancel()

    asyncio.run(run())
