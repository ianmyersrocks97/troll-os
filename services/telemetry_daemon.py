"""Telemetry for the World Tree: ws://127.0.0.1:8765, one JSON message a second.

    python services/telemetry_daemon.py            then open http://127.0.0.1:8765/

It reads the graphics card (nvidia-ml-py), memory, processor and disk (psutil). It starts, stops and unloads nothing:
the page decides what to draw less of. It also keeps the player's room in `boxworld_state.json`, because a page cannot
write files, and serves the page, so that the only origins let in are pages of this computer.
"""
from __future__ import annotations

import argparse
import asyncio
import hmac
import html as html_lib
import http
import json
import logging
import math
import os
import re
import secrets
import shutil
import time
import urllib.parse
from collections import deque
from pathlib import Path
from typing import Any, Callable

HOST, PORT = "127.0.0.1", 8765
GIB = 1024 ** 3
EVERY_S = 1.0
CRATES = 20                 # the vault shows how full the disk is, in twenty crates
GIB_PER_BOT = 2.0           # free memory one worker may count on
MOST_BOTS = 16
MAX_STATE = 2 * 1024 * 1024
MAX_GORE_BYTES = 4096
GORE_PER_SECOND = 8
CELLS, KINDS = 64 * 20 * 64, 12     # the room of client/src/world/room.js; a test keeps the two equal
PAGE = Path(__file__).resolve().parents[1] / "client" / "WorldTree.local.html"
_LOCAL = re.compile(r"http://(127\.0\.0\.1|localhost):\d{1,5}")
_HOSTS = re.compile(r"(127\.0\.0\.1|localhost)(:\d{1,5})?")
_CTRL_OR_WS_RE = re.compile(r"[\x00-\x1f\x7f\s]")
_SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9._~-]{16,256}$")
_META_HEAD_SCAN_BYTES = 4096
SESSION_TOKEN_HEADER = "X-HG-Telemetry-Token"
SESSION_FILE_NAME = "telemetry_session.json"
MIN_SESSION_TOKEN_LEN = 16
log = logging.getLogger("telemetry")

_GORE_FIELDS = {"event", "type", "position", "normal", "force", "source"}
_GORE_TYPES = ("slice", "gib", "splatter", "tear")
_GORE_SOURCES = ("haunt_ar", "troll_os")


def _gore_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("duplicate field")
    return value


def _finite_number(value: Any) -> bool:
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _gore_vector(value: Any) -> bool:
    return isinstance(value, list) and len(value) == 3 and all(map(_finite_number, value))


def _gore_event(message: dict[str, Any], source: str) -> bool:
    if message.keys() != _GORE_FIELDS:
        return False
    return (message["event"] == "gore_trigger" and message["type"] in _GORE_TYPES
            and message["source"] == source and _gore_vector(message["position"])
            and _gore_vector(message["normal"]) and any(message["normal"])
            and _finite_number(message["force"]) and 0 <= message["force"] <= 1024)


def _is_valid_token(value: Any) -> bool:
    return isinstance(value, str) and bool(_SAFE_TOKEN_RE.fullmatch(value))


def _inject_telemetry_meta(body: bytes, token: str, port: int | None = None) -> bytes:
    """Splice <meta name="hg-telemetry"> into the first 4 KB head slice without decoding the 72 MB bundle."""
    cfg: dict[str, Any] = {"token": token}
    if port is not None:
        cfg["port"] = int(port)
    escaped = html_lib.escape(json.dumps(cfg, separators=(",", ":")), quote=True)
    meta_bytes = f'<meta name="hg-telemetry" content="{escaped}">\n'.encode("utf-8")
    head = body[:_META_HEAD_SCAN_BYTES]
    head_lower = head.lower()
    idx = head_lower.find(b"</head>")
    if idx < 0:
        idx = head_lower.find(b"<title>")
    if idx < 0:
        return meta_bytes + body
    return body[:idx] + meta_bytes + body[idx:]


def _extract_ws_token(request: Any) -> str | None:
    """Extract a single matching strict ASCII session token from ?token= or X-HG-Telemetry-Token."""
    raw_path = str(getattr(request, "path", "") or "")
    try:
        split = urllib.parse.urlsplit(raw_path)
    except ValueError:
        return None
    qs = urllib.parse.parse_qs(split.query, keep_blank_values=True, strict_parsing=False)
    q_tok: str | None = None
    if "token" in qs:
        vals = qs["token"]
        if len(vals) != 1 or not _is_valid_token(vals[0]):
            return None
        q_tok = vals[0]

    h_tok: str | None = None
    hdrs = request.headers.get_all(SESSION_TOKEN_HEADER)
    if hdrs:
        if len(hdrs) != 1 or not _is_valid_token(hdrs[0]):
            return None
        h_tok = hdrs[0]

    if q_tok is not None and h_tok is not None:
        if not hmac.compare_digest(q_tok, h_tok):
            return None
        return q_tok
    return q_tok if q_tok is not None else h_tok


def _is_link_or_reparse(path: Path) -> bool:
    if path.is_symlink():
        return True
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return bool(getattr(st, "st_file_attributes", 0) & 0x0400)


def _assert_not_symlink(path: Path) -> None:
    for p in (path, *path.parents):
        if _is_link_or_reparse(p):
            raise ValueError(f"refusing symlink or junction path: {p}")


def write_session_descriptor(state_path: Path, *, port: int, token: str) -> Path:
    """Atomically write the loopback telemetry session descriptor beside boxworld_state.json."""
    if not _is_valid_token(token):
        raise ValueError("invalid session token")
    if isinstance(port, bool) or not isinstance(port, int) or not (1 <= port <= 65535):
        raise ValueError("invalid port")
    target = Path(state_path).parent / SESSION_FILE_NAME
    _assert_not_symlink(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".part")
    _assert_not_symlink(tmp)
    payload_bytes = json.dumps({"port": port, "token": token, "pid": os.getpid()}, separators=(",", ":")).encode("utf-8")
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(tmp, flags, 0o600)
    with os.fdopen(fd, "wb") as f:
        if os.name != "nt":
            os.fchmod(f.fileno(), 0o600)
        f.write(payload_bytes)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, target)
    return target


def read_session_descriptor(state_path: Path) -> dict[str, Any] | None:
    """Best-effort read of the local telemetry session descriptor (returns None if absent/invalid)."""
    target = Path(state_path).parent / SESSION_FILE_NAME
    try:
        _assert_not_symlink(target)
        if not target.is_file() or target.stat().st_size > 4096:
            return None
        data = json.loads(target.read_text("utf-8"))
        if not isinstance(data, dict):
            return None
        tok = data.get("token")
        port = data.get("port")
        if not _is_valid_token(tok):
            return None
        if isinstance(port, bool) or not isinstance(port, int) or not (1 <= port <= 65535):
            return None
        return {"port": port, "token": tok}
    except (OSError, ValueError, RecursionError):
        return None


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


def detect_power_throttle(gpu: dict | None) -> dict[str, Any]:
    """Detect NVIDIA P5/P7/P8 stuck low-power throttling ONLY during active GPU compute/inference.

    Normal idle (e.g. RTX 5070 Ti at P8 ~21 W with low GPU load) is never flagged.
    """
    if not gpu:
        return {"throttled": False, "pstate": None, "power_w": None, "note": ""}
    pstate = gpu.get("pstate")
    power_w = gpu.get("power_w")
    load = gpu.get("load")
    active = isinstance(load, (int, float)) and load >= 35
    stuck_pstate = isinstance(pstate, int) and 5 <= pstate <= 15
    low_power = isinstance(power_w, (int, float)) and power_w <= 25.0
    throttled = bool(active and stuck_pstate and low_power)
    note = (
        f"NVIDIA GPU appears power-throttled at P{pstate} ({power_w:.1f} W) during {load}% load; "
        "check persistence mode / driver power management."
        if throttled else ""
    )
    return {"throttled": throttled, "pstate": pstate, "power_w": power_w, "note": note}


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
        if "pstate" in gpu or "power_w" in gpu:
            pt = detect_power_throttle(gpu)
            card["pstate"] = pt["pstate"]
            card["power_w"] = pt["power_w"]
            card["power_throttled"] = pt["throttled"]
            if pt["note"]:
                card["power_throttle_note"] = pt["note"]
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

        power_mw = optional(lambda: nv.nvmlDeviceGetPowerUsage(card))
        return {
            "used": memory.used, "total": memory.total,
            "load": optional(lambda: nv.nvmlDeviceGetUtilizationRates(card).gpu),
            "temp": optional(lambda: nv.nvmlDeviceGetTemperature(card, nv.NVML_TEMPERATURE_GPU)),
            "pstate": optional(lambda: nv.nvmlDeviceGetPerformanceState(card)),
            "power_w": None if power_mw is None else round(power_mw / 1000.0, 1),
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
    def __init__(
        self,
        room: Room,
        page: Path = PAGE,
        disk: str | None = None,
        *,
        session_token: str | None = None,
    ) -> None:
        self.room, self.page, self.disk = room, page, disk or str(Path(__file__).resolve().anchor or "/")
        self.card, self.clients, self.saving = Card(), {}, asyncio.Lock()   # clients: connection -> its working bots
        self._gore_sources: dict[Any, str] = {}
        self._gore_recent: dict[Any, deque[float]] = {}
        self._gov_mode: str | None = None
        self.bound_port: int | None = None
        if session_token is None:
            self.session_token = secrets.token_urlsafe(24)
        else:
            if not _is_valid_token(session_token):
                raise ValueError(f"session_token must be ASCII [A-Za-z0-9._~-] of length >= {MIN_SESSION_TOKEN_LEN}")
            self.session_token = session_token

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

    def _relay_gore(self, connection: Any, raw: Any) -> dict | None:
        # Keep the small ephemeral channel separate from optional room data.
        if not isinstance(raw, str) or len(raw) > MAX_GORE_BYTES or len(raw.encode("utf-8")) > MAX_GORE_BYTES:
            return None
        try:
            message = json.loads(raw, object_pairs_hook=_gore_object)
        except (ValueError, RecursionError):
            return None
        kind = message.get("type")
        if kind == "gore_subscribe" and message.keys() == {"type", "source"}:
            source = message["source"]
            if source in _GORE_SOURCES:
                self._gore_sources[connection] = source
                return {"type": "gore_subscription", "active": True, "source": source}
        if kind == "gore_unsubscribe" and message.keys() == {"type"}:
            self._gore_sources.pop(connection, None)
            return {"type": "gore_subscription", "active": False}
        source = self._gore_sources.get(connection)
        if source is None or not _gore_event(message, source):
            return None

        now = time.monotonic()
        recent = self._gore_recent.setdefault(connection, deque())
        while recent and now - recent[0] >= 1:
            recent.popleft()
        if len(recent) >= GORE_PER_SECOND:
            return None
        recent.append(now)

        # These visuals are expendable. A slow subscriber must not block room
        # saves, reserve an unbounded send queue, or generate relay logs.
        from websockets.asyncio.server import broadcast

        targets = [peer for peer in self._gore_sources if peer is not connection
                   and peer.transport.get_write_buffer_size() < 64 * 1024]
        if targets:
            encoded = json.dumps(message, separators=(",", ":"), allow_nan=False)
            try:
                broadcast(targets, encoded, raise_exceptions=True)
            except ExceptionGroup:
                pass
        return None

    async def answer(self, connection: Any, raw: Any) -> dict | None:
        try:
            message = json.loads(raw)
            if isinstance(message, dict) and ("event" in message or message.get("type") in ("gore_subscribe", "gore_unsubscribe")):
                return self._relay_gore(connection, raw)
            kind = message["type"]
        except (ValueError, KeyError, TypeError, RecursionError):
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
            self._gore_sources.pop(connection, None)
            self._gore_recent.pop(connection, None)

    async def http(self, connection: Any, request: Any) -> Any:
        """Before a socket is opened: only pages of this computer, by origin and by host name."""
        from websockets.datastructures import Headers
        from websockets.http11 import Response

        def plain(status: http.HTTPStatus, text: str) -> Any:
            return connection.respond(status, text + "\n")

        hosts, origins = request.headers.get_all("Host"), request.headers.get_all("Origin")
        if len(hosts) != 1 or not _HOSTS.fullmatch(hosts[0]):
            return plain(http.HTTPStatus.FORBIDDEN, "Not this computer")
        upgrades = request.headers.get_all("Upgrade")
        if len(upgrades) > 1:
            return plain(http.HTTPStatus.BAD_REQUEST, "Duplicate Upgrade header")
        if len(upgrades) == 1 and upgrades[0].lower() == "websocket":
            if len(origins) != 1 or not _LOCAL.fullmatch(origins[0]):
                return plain(http.HTTPStatus.FORBIDDEN, "Only pages served from this computer")
            supplied = _extract_ws_token(request)
            if supplied is None or not hmac.compare_digest(supplied, self.session_token):
                return plain(http.HTTPStatus.FORBIDDEN, "Missing or invalid session token")
            return None
        try:
            clean_path = urllib.parse.urlsplit(str(request.path or "")).path
        except ValueError:
            return plain(http.HTTPStatus.BAD_REQUEST, "Malformed request path")
        if clean_path == "/session-token":
            if origins and (len(origins) != 1 or origins[0] != f"http://{hosts[0]}"):
                return plain(http.HTTPStatus.FORBIDDEN, "Same-origin only")
            sfs = request.headers.get_all("Sec-Fetch-Site")
            if sfs and (len(sfs) != 1 or sfs[0].lower() not in ("same-origin", "none")):
                return plain(http.HTTPStatus.FORBIDDEN, "Same-origin only")
            data: dict[str, Any] = {"token": self.session_token}
            if self.bound_port is not None:
                data["port"] = self.bound_port
            payload_bytes = json.dumps(data, separators=(",", ":")).encode("utf-8")
            return Response(200, "OK", Headers({
                "Content-Type": "application/json",
                "Content-Length": str(len(payload_bytes)),
                "Cache-Control": "no-store, private",
                "X-Content-Type-Options": "nosniff",
                "Vary": "Origin, Sec-Fetch-Site",
                "Connection": "close",
            }), payload_bytes)
        if clean_path != "/":
            return plain(http.HTTPStatus.NOT_FOUND, "Nothing here")
        try:
            raw_body = await asyncio.to_thread(self.page.read_bytes)
        except OSError:
            return plain(http.HTTPStatus.NOT_FOUND, "WorldTree.local.html is not built: node client/build.mjs")
        body = _inject_telemetry_meta(raw_body, self.session_token, port=self.bound_port)
        return Response(200, "OK", Headers({
            "Content-Type": "text/html; charset=utf-8", "Content-Length": str(len(body)), "Cache-Control": "no-store, private",
            "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
            "Connection": "close"}), body)


async def serve(daemon: Daemon, port: int = PORT) -> None:
    from websockets.asyncio.server import serve as open_socket

    async with open_socket(daemon.handle, HOST, port, process_request=daemon.http, max_size=MAX_STATE,
                           ping_interval=20, ping_timeout=20) as server:
        bound_port = int(server.sockets[0].getsockname()[1]) if server.sockets else port
        daemon.bound_port = bound_port
        desc_path: Path | None = None
        try:
            desc_path = write_session_descriptor(daemon.room.path, port=bound_port, token=daemon.session_token)
        except (OSError, ValueError) as exc:
            log.warning("telemetry session descriptor not written: %s", exc)
        try:
            log.info("World Tree: http://%s:%d/   room: %s", HOST, bound_port, daemon.room.path)
            await daemon.beat()
        finally:
            if desc_path is not None:
                try:
                    # Only remove the descriptor if this daemon still owns it (prevents deleting a newer instance's file).
                    current = read_session_descriptor(daemon.room.path)
                    if current is not None and hmac.compare_digest(current["token"], daemon.session_token):
                        desc_path.unlink(missing_ok=True)
                except OSError:
                    pass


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
