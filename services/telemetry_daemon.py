"""Telemetry for the World Tree: ws://127.0.0.1:8765, one JSON message a second.

    python services/telemetry_daemon.py            then open http://127.0.0.1:8765/

It reads the graphics card (nvidia-ml-py), memory, processor and disk (psutil). It starts, stops and unloads nothing:
the page decides what to draw less of. It also keeps the player's room in `boxworld_state.json`, because a page cannot
write files, and serves the page, so that the only origins let in are pages of this computer.
"""
from __future__ import annotations

import argparse
import asyncio
import http
import json
import logging
import math
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Callable

HOST, PORT = "127.0.0.1", 8765
GIB = 1024 ** 3
EVERY_S = 1.0
CRATES = 20                 # the vault shows how full the disk is, in twenty crates
GIB_PER_BOT = 2.0           # free memory one worker may count on
MOST_BOTS = 16
MAX_STATE = 2 * 1024 * 1024
CELLS, KINDS = 64 * 20 * 64, 12     # the room of client/src/world/room.js; a test keeps the two equal
PAGE = Path(__file__).resolve().parents[1] / "client" / "WorldTree.local.html"
_LOCAL = re.compile(r"http://(127\.0\.0\.1|localhost):\d{1,5}")
_HOSTS = re.compile(r"(127\.0\.0\.1|localhost)(:\d{1,5})?")
log = logging.getLogger("telemetry")


PRESSURE_RISE_PCT = 75.0
PRESSURE_FALL_PCT = 70.0
CRITICAL_RISE_PCT = 85.0
CRITICAL_FALL_PCT = 80.0


def governor(used: float, total: float, *, prev_mode: str | None = None) -> str | None:
    """NORMAL below 75 %, PRESSURE 75–85 %, CRITICAL above 85 %, with 5 % hysteresis when prev_mode is held."""
    if not math.isfinite(total) or total <= 0 or not math.isfinite(used) or used < 0:
        return None
    pct = used * 100 / total
    if prev_mode == "CRITICAL":
        if pct > CRITICAL_FALL_PCT:
            return "CRITICAL"
        return "NORMAL" if pct < PRESSURE_FALL_PCT else "PRESSURE"
    if prev_mode == "PRESSURE":
        if pct > CRITICAL_RISE_PCT:
            return "CRITICAL"
        return "NORMAL" if pct < PRESSURE_FALL_PCT else "PRESSURE"
    if prev_mode == "NORMAL":
        if pct > CRITICAL_RISE_PCT:
            return "CRITICAL"
        return "PRESSURE" if pct >= PRESSURE_RISE_PCT else "NORMAL"
    return "NORMAL" if pct < PRESSURE_RISE_PCT else "PRESSURE" if pct <= CRITICAL_RISE_PCT else "CRITICAL"


def escalation(used: float, total: float, *, prev_mode: str | None = None) -> int:
    """0 calm, 1 filling, 2 and 3 under pressure, 4 the boss. Follows the held governor mode, so they never disagree."""
    mode = governor(used, total, prev_mode=prev_mode)
    if mode is None:
        return 0
    pct = used * 100 / total
    return {"NORMAL": int(pct >= 60), "PRESSURE": 2 + int(pct >= 80), "CRITICAL": 4}[mode]


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def payload(
    gpu: dict | None,
    ram_free: float,
    cpu_pct: float,
    disk_pct: float,
    active_bots: int,
    *,
    prev_mode: str | None = None,
) -> dict[str, Any]:
    """Plain numbers in, the message out. An unreadable card is null, never zero."""
    card: dict[str, Any] = dict.fromkeys(
        ("vram_used_gb", "vram_total_gb", "load_pct", "temp_c", "arcane_heat", "vram_governor_mode"))
    card["escalation_tier"] = 0
    if gpu:
        used, total, temp = gpu["used"], gpu["total"], gpu["temp"]
        mode = governor(used, total, prev_mode=prev_mode)
        card.update(
            vram_used_gb=round(used / GIB, 2), vram_total_gb=round(total / GIB, 2), load_pct=gpu["load"], temp_c=temp,
            arcane_heat=None if temp is None else round(clamp((temp - 40) / 45, 0, 1), 3),   # 40 °C cold, 85 °C white hot
            escalation_tier=escalation(used, total, prev_mode=prev_mode), vram_governor_mode=mode)
    most = int(clamp(ram_free // (GIB_PER_BOT * GIB), 1, MOST_BOTS))
    return {
        "type": "telemetry",
        "gpu": card,
        "ram": {"active_bot_slots": min(active_bots, most), "max_bot_slots": most},
        "cpu": {"worker_speed_mult": round(clamp(1 - .75 * cpu_pct / 100, .25, 1), 2)},
        "storage": {"vault_crates_filled": round(clamp(disk_pct, 0, 100) / 100 * CRATES), "vault_crates_total": CRATES},
    }


class Card:
    """The first NVIDIA card. Opened late and reopened after a driver restart; None while it cannot be read."""

    def __init__(self) -> None:
        self._nv: Any = None

    def read(self) -> dict | None:
        try:
            if self._nv is None:
                import pynvml as nv          # this module name belongs to the nvidia-ml-py package

                nv.nvmlInit()
                self._nv = nv
            nv = self._nv
            card = nv.nvmlDeviceGetHandleByIndex(0)
            memory = nv.nvmlDeviceGetMemoryInfo(card)   # with the driver's own reserve, about 0.3 GB above nvidia-smi
        except Exception as exc:  # noqa: BLE001 - no card, no driver or a driver restart all mean "unknown"
            if self._nv is not None or not getattr(self, "_told", False):
                log.warning("graphics card not readable: %s", exc)
            self._told, self._nv = True, None
            return None

        def optional(ask: Callable[[], int]) -> int | None:
            try:
                return ask()
            except nv.NVMLError:
                return None

        return {
            "used": memory.used, "total": memory.total,
            "load": optional(lambda: nv.nvmlDeviceGetUtilizationRates(card).gpu),
            "temp": optional(lambda: nv.nvmlDeviceGetTemperature(card, nv.NVML_TEMPERATURE_GPU)),
        }


def default_state() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share") / "HexGenieOS" / "boxworld_state.json"


class Room:
    """boxworld_state.json. A save names the revision it was made from, so an old tab cannot undo a newer one."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.broken: str | None = None      # the damaged file that was put aside, until a new room is saved

    def load(self) -> dict | None:
        try:
            state = json.loads(self.path.read_text("utf-8"))
        except FileNotFoundError:
            return None
        except ValueError:
            state = None
        if not self.valid(state):
            # Kept for a rescue, never written over.
            stamp, n = time.strftime("%Y%m%d-%H%M%S"), 0
            while (aside := self.path.with_name(f"{self.path.stem}.broken-{stamp}-{n}.json")).exists():
                n += 1
            os.replace(self.path, aside)
            self.broken = aside.name
            return None
        self.broken = None
        return state

    @staticmethod
    def valid(state: Any) -> bool:
        if not (isinstance(state, dict) and type(state.get("version")) is int and state["version"] == 1
                and type(state.get("rev")) is int and state["rev"] >= 0):
            return False
        runs = state.get("blocks")          # [count, kind, count, kind, ...]
        if not isinstance(runs, list) or len(runs) % 2 or any(type(v) is not int for v in runs):
            return False
        return all(n > 0 for n in runs[::2]) and sum(runs[::2]) == CELLS and all(0 <= k < KINDS for k in runs[1::2])

    def save(self, state: Any) -> dict:
        if not self.valid(state):
            return {"ok": False, "error": "not a room of version 1"}
        have = self.load()
        if have and have["rev"] != state["rev"]:
            return {"ok": False, "error": "conflict", "rev": have["rev"]}
        fresh = {**state, "rev": state["rev"] + 1}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        part = self.path.with_suffix(".part")
        with part.open("w", encoding="utf-8") as f:
            f.write(json.dumps(fresh, ensure_ascii=False, allow_nan=False))
            f.flush()
            os.fsync(f.fileno())
        if have:                            # a copy: the room itself is never away from its place
            before = self.path.with_suffix(".previous.part")
            shutil.copyfile(self.path, before)
            os.replace(before, self.path.with_suffix(".previous.json"))
        os.replace(part, self.path)
        self.broken = None
        return {"ok": True, "rev": fresh["rev"]}


class Daemon:
    def __init__(self, room: Room, page: Path = PAGE, disk: str | None = None) -> None:
        self.room, self.page, self.disk = room, page, disk or str(Path(__file__).resolve().anchor or "/")
        self.card, self.clients, self.saving = Card(), {}, asyncio.Lock()   # clients: connection -> its working bots
        self._gov_mode: str | None = None

    def sample(self) -> dict[str, Any]:
        import psutil

        msg = payload(
            self.card.read(),
            psutil.virtual_memory().available,
            psutil.cpu_percent(),
            psutil.disk_usage(self.disk).percent,
            sum(self.clients.values()),
            prev_mode=self._gov_mode,
        )
        self._gov_mode = msg["gpu"]["vram_governor_mode"]
        return msg

    async def beat(self) -> None:
        from websockets.asyncio.server import broadcast

        loop = asyncio.get_running_loop()
        due = loop.time()
        while True:
            if self.clients:
                try:
                    message = json.dumps(await asyncio.to_thread(self.sample), allow_nan=False)
                    broadcast(set(self.clients), message)
                except Exception:  # noqa: BLE001 - one bad reading must not end the service
                    log.exception("reading failed")
            due = max(due + EVERY_S, loop.time())      # after a long pause: no burst of missed beats
            await asyncio.sleep(due - loop.time())

    async def answer(self, connection: Any, raw: Any) -> dict | None:
        try:
            message = json.loads(raw)
            kind = message["type"]
        except (ValueError, KeyError, TypeError):
            return {"type": "error", "error": "not a message"}
        if kind == "bots":
            active = message.get("active")
            if type(active) is int and 0 <= active <= 64:
                self.clients[connection] = active
            return None
        if kind in ("world_load", "world_save"):
            async with self.saving:
                try:
                    if kind == "world_load":
                        state = await asyncio.to_thread(self.room.load)
                        return {"type": "world", "ok": True, "state": state, "broken": self.room.broken}
                    return {"type": "world_saved", **await asyncio.to_thread(self.room.save, message.get("state"))}
                except (OSError, ValueError) as exc:
                    log.warning("room: %s", exc)
                    return {"type": "world_saved" if kind == "world_save" else "world", "ok": False, "error": "the disk refused"}
        return {"type": "error", "error": "unknown message"}

    async def handle(self, connection: Any) -> None:
        self.clients[connection] = 0
        try:
            async for raw in connection:
                reply = await self.answer(connection, raw)
                if reply is not None:
                    await connection.send(json.dumps(reply))
        finally:
            self.clients.pop(connection, None)

    async def http(self, connection: Any, request: Any) -> Any:
        """Before a socket is opened: only pages of this computer, by origin and by host name."""
        from websockets.datastructures import Headers
        from websockets.http11 import Response

        def plain(status: http.HTTPStatus, text: str) -> Any:
            return connection.respond(status, text + "\n")

        hosts, origins = request.headers.get_all("Host"), request.headers.get_all("Origin")
        if len(hosts) != 1 or not _HOSTS.fullmatch(hosts[0]):
            return plain(http.HTTPStatus.FORBIDDEN, "Not this computer")
        if request.headers.get("Upgrade", "").lower() == "websocket":
            if len(origins) != 1 or not _LOCAL.fullmatch(origins[0]):
                return plain(http.HTTPStatus.FORBIDDEN, "Only pages served from this computer")
            return None
        if request.path.split("?")[0] != "/":
            return plain(http.HTTPStatus.NOT_FOUND, "Nothing here")
        try:
            body = await asyncio.to_thread(self.page.read_bytes)
        except OSError:
            return plain(http.HTTPStatus.NOT_FOUND, "WorldTree.local.html is not built: node client/build.mjs")
        return Response(200, "OK", Headers({
            "Content-Type": "text/html; charset=utf-8", "Content-Length": str(len(body)), "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
            "Connection": "close"}), body)


async def serve(daemon: Daemon, port: int = PORT) -> None:
    from websockets.asyncio.server import serve as open_socket

    async with open_socket(daemon.handle, HOST, port, process_request=daemon.http, max_size=MAX_STATE,
                           ping_interval=20, ping_timeout=20):
        log.info("World Tree: http://%s:%d/   room: %s", HOST, port, daemon.room.path)
        await daemon.beat()


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ask.add_argument("--port", type=int, help=f"default {PORT}; {PORT + 1} when the Coordinator already has that one")
    ask.add_argument("--state", type=Path, default=default_state(), help="where boxworld_state.json is kept")
    ask.add_argument("--disk", help="which disk the vault shows (default: the one this file is on)")
    args = ask.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for port in [args.port] if args.port else [PORT, PORT + 1]:
        try:
            return asyncio.run(serve(Daemon(Room(args.state), disk=args.disk), port))
        except KeyboardInterrupt:
            return
        except OSError as exc:
            log.warning("Port %d is not free: %s", port, exc)
    raise SystemExit(1)


if __name__ == "__main__":
    main()
