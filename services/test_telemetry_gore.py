import asyncio
import json
import sys
from pathlib import Path

import pytest
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import InvalidStatus

sys.path.insert(0, str(Path(__file__).resolve().parent))
import telemetry_daemon as t  # noqa: E402


def event(source="haunt_ar", **changes):
    return {"event": "gore_trigger", "type": "slice", "position": [1.5, 2, 3],
            "normal": [0, 1, 0], "force": 4, "source": source, **changes}


async def receive(ws):
    return json.loads(await asyncio.wait_for(ws.recv(), 2))


async def send(ws, value):
    await ws.send(json.dumps(value))


async def quiet(ws):
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(ws.recv(), .05)


async def subscribe(ws, source):
    await send(ws, {"type": "gore_subscribe", "source": source})
    assert await receive(ws) == {"type": "gore_subscription", "source": source, "active": True}


async def barrier(ws):
    await send(ws, {"type": "world_load"})
    packet = await receive(ws)
    assert packet["type"] == "world" and packet["ok"]
    return packet["state"]


def test_signed_opt_in_gore_is_ephemeral_and_isolated(tmp_path):
    async def run():
        room = t.Room(tmp_path / "boxworld_state.json")
        d = t.Daemon(room, session_token="test-session-token-for-opt-in")
        async with serve(d.handle, t.HOST, 0, process_request=d.http, max_size=t.MAX_STATE) as server:
            port = server.sockets[0].getsockname()[1]
            url = f"ws://{t.HOST}:{port}"
            options = {"origin": f"http://{t.HOST}:{port}"}
            with pytest.raises(InvalidStatus):
                async with connect(url, **options):
                    pass
            native = connect(url, additional_headers={t.SESSION_TOKEN_HEADER: d.session_token}, **options)
            tab = f"{url}/?token={d.session_token}"
            async with native as sender, connect(tab, **options) as receiver, connect(tab, **options) as untouched:
                await subscribe(receiver, "troll_os")
                await send(sender, event())                     # Not subscribed yet.
                assert await barrier(sender) is None
                await quiet(receiver)
                await subscribe(sender, "haunt_ar")
                for value in [event(source="troll_os"), event(type="other"), event(target="extra"),
                              event(position=[1, 2]), event(position=[1, "2", 3]), event(normal=[0, 0, 0]),
                              event(normal=[1, True, 0]), event(position=[float("inf"), 0, 0]),
                              event(force=True), event(force=-1), event(force=1024.01), event(force=float("nan"))]:
                    await send(sender, value)
                wire = json.dumps(event())
                for raw in (wire.encode(), " " * t.MAX_GORE_BYTES + wire, wire[:-1] + ', "source":"haunt_ar"}'):
                    await sender.send(raw)
                assert await barrier(sender) is None
                await quiet(receiver)

                await send(sender, event(force=1024))
                assert await receive(receiver) == event(force=1024)
                assert await barrier(sender) is None              # No sender echo.
                await quiet(untouched)
                assert list(tmp_path.iterdir()) == []             # No event files or saved room.

                await send(receiver, event(source="troll_os", type="tear", force=0))
                assert await receive(sender) == event(source="troll_os", type="tear", force=0)
                saved = {"version": 1, "rev": 0, "blocks": [t.CELLS, 0]}
                await send(receiver, {"type": "world_save", "state": saved})
                assert await receive(receiver) == {"type": "world_saved", "ok": True, "rev": 1}
                assert (await barrier(receiver))["rev"] == 1
                contents = room.path.read_bytes()
                await send(receiver, {"type": "gore_unsubscribe"})
                assert await receive(receiver) == {"type": "gore_subscription", "active": False}
                await send(sender, event())
                await barrier(sender)
                await quiet(receiver)
                assert room.path.read_bytes() == contents
        assert not d._gore_sources and not d._gore_recent

    asyncio.run(run())


def test_gore_burst_is_bounded_per_connection(tmp_path):
    async def run():
        d = t.Daemon(t.Room(tmp_path / "room.json"))
        async with serve(d.handle, t.HOST, 0, process_request=d.http) as server:
            port = server.sockets[0].getsockname()[1]
            url = f"ws://{t.HOST}:{port}/?token={d.session_token}"
            options = {"origin": f"http://{t.HOST}:{port}"}
            async with connect(url, **options) as sender, connect(url, **options) as receiver, connect(url, **options) as other:
                await subscribe(sender, "haunt_ar")
                await subscribe(other, "haunt_ar")
                await subscribe(receiver, "troll_os")
                for n in range(t.GORE_PER_SECOND + 1):
                    await send(sender, event(force=n))
                await barrier(sender)
                assert [(await receive(receiver))["force"] for _ in range(t.GORE_PER_SECOND)] == list(range(t.GORE_PER_SECOND))
                await send(sender, {"type": "gore_unsubscribe"})
                await receive(sender)
                await subscribe(sender, "haunt_ar")
                await send(sender, event(force=90))              # Resubscription cannot refill the allowance.
                await barrier(sender)
                await send(other, event(force=99))               # Other connections keep their allowance.
                assert (await receive(receiver))["force"] == 99

    asyncio.run(run())
