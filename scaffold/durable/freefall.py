"""Freefall a2. Only discovery and stop on stdio, only synthetic actions in replay.

No admission signatures, launcher, capture or OS input here. A disposable guest
supervisor owns isolation, process lifetime and independent input release.
"""
import asyncio
from dataclasses import asdict, dataclass
import json
import secrets
import sqlite3
from time import monotonic

CAPS = ("observe", "guide", "preview", "act", "verify", "stop", "resume")


def admitted(store):
    """Resolve all seven through HIVE's signed registry. Missing admission raises."""
    from hive.capability_registry import resolve_discovered
    return {op: resolve_discovered(store, "freefall_" + op) for op in CAPS}


class Discovery:
    """One already isolated stdio connection. Never reuse after an uncertain call."""
    def __init__(self, reader, writer, abort, deadline=5):
        if not 0 < deadline <= 5:
            raise ValueError("deadline")
        self.reader, self.writer, self.abort = reader, writer, abort
        self.deadline = deadline
        self.state = "new"
        self.seq = 0
        self.lock = asyncio.Lock()

    async def _request(self, method, params, notification=False):
        self.seq += 1
        msg = dict(jsonrpc="2.0", method=method, params=params)
        if not notification:
            msg["id"] = self.seq
        self.writer.write(json.dumps(msg).encode() + b"\n")
        await self.writer.drain()
        if notification:
            return
        while True:
            raw = await self.reader.readline()
            if not raw or len(raw) > 65536:
                raise ValueError("invalid MCP frame")
            reply = json.loads(raw)
            if not isinstance(reply, dict) or reply.get("jsonrpc") != "2.0":
                raise ValueError("MCP version")
            if "id" not in reply and reply.get("method") == "notifications/progress":
                await asyncio.sleep(0)
                continue
            if (type(reply.get("id")) is not int or reply["id"] != self.seq
                    or "error" in reply or not isinstance(reply.get("result"), dict)
                    or reply["result"].get("isError")):
                raise ValueError("MCP response")
            return reply["result"]

    async def run(self, operation):
        if operation not in ("discover", "stop"):
            raise PermissionError("HIVE: discovery and stop only")
        if self.lock.locked() or self.state == "unknown":
            raise RuntimeError("session unavailable")
        async with self.lock:
            try:
                async with asyncio.timeout(self.deadline):
                    if operation == "stop":
                        if self.state != "ready":
                            raise RuntimeError("not ready")
                        await self._request("tools/call", dict(name="freefall_stop", arguments={}))
                        self.state = "stopped"
                        return
                    if self.state != "new":
                        raise RuntimeError("already initialized")
                    version = "2025-06-18"
                    hello = await self._request("initialize", dict(protocolVersion=version,
                        capabilities={}, clientInfo=dict(name="hive", version="a2")))
                    if hello.get("protocolVersion") != version or not isinstance(
                            hello.get("capabilities", {}).get("tools"), dict):
                        raise ValueError("MCP negotiation")
                    await self._request("notifications/initialized", {}, True)
                    listing = await self._request("tools/list", {})
                    if listing.get("nextCursor"):
                        raise ValueError("incomplete list")
                    tools = {}
                    for item in listing["tools"]:
                        name, schema = item["name"], item["inputSchema"]
                        if (not isinstance(name, str) or not name or name in tools
                                or schema.get("type") != "object"
                                or not isinstance(schema.get("properties", {}), dict)):
                            raise ValueError("tool schema")
                        tools[name] = schema
                    if not {"freefall_observe", "freefall_act", "freefall_stop"} <= tools.keys():
                        raise ValueError("missing tools")
                    if tools["freefall_stop"].get("required"):
                        raise ValueError("stop cannot require parameters")
                    self.state = "ready"
                    return tools
            except BaseException:
                self.state = "unknown"
                self.abort()
                raise


@dataclass(frozen=True)
class Frame:
    process: str
    window: str
    revision: int
    focused: bool = True
    interrupted: bool = False


@dataclass(frozen=True)
class Step:
    job: str
    epoch: str
    frame: Frame
    effect: str
    evidence: str
    intent: str = "toggle"
    expected: str = "checked"
    effect_class: str = "reversible"
    mode: str = "dry-run"


class Replay:
    """Single-driver CPU fixture using HIVE's autocommit kv connection.

    Only bounded, synchronous synthetic callbacks are supported. The five-second
    cooperative deadline rejects late returns but cannot preempt a callback.
    Never bind this fixture to input, I/O, models, or a live Freefall session.
    Actual MCP requests use Discovery and its transport abort deadline.
    """
    def __init__(self, store, read_fixture, release, stop):
        self.db = store.db
        self.observe = read_fixture
        self.release, self.stop_peer = release, stop
        self.resume()

    def resume(self):
        self.mode, self.epoch = "Guide", secrets.token_hex(16)

    def stop(self):
        self.resume()
        try:
            self.release()
        finally:
            self.stop_peer()

    def guide(self):
        f, value = self.observe()
        if ((f.process, f.window) != ("GenieFixture", "disposable")
                or not f.focused or f.interrupted or value != "unchecked"):
            self.stop()
            raise PermissionError("HIVE: target")
        return f

    def preview(self, step):
        if (step.mode != "dry-run" or step.intent != "toggle" or step.expected != "checked"
                or step.effect_class != "reversible"):
            raise PermissionError("HIVE: fixture policy")
        if step.epoch != self.epoch or self.guide() != step.frame:
            self.stop()
            raise PermissionError("HIVE: obsolete step")
        return ("toggle",)

    def _record(self, step, state, native=None):
        key = "freefall/a2/" + step.effect
        body = json.dumps(dict(step=asdict(step), state=state, native_task=native), sort_keys=True)
        if state == "planned":
            try:
                self.db.execute("INSERT INTO kv VALUES (?,?)", (key, body))
            except sqlite3.IntegrityError:
                raise PermissionError("HIVE: effect already reserved") from None
        else:
            updated = self.db.execute("UPDATE kv SET value=? WHERE key=?", (body, key))
            if updated.rowcount != 1:
                raise RuntimeError("missing durable effect")

    def act(self, step, simulate):
        self.preview(step)
        if self.db.isolation_level is not None or self.db.in_transaction:
            raise RuntimeError("durable reservation needs autocommit")
        self._record(step, "planned")
        self.preview(step)
        deadline = monotonic() + 5
        self._record(step, "dispatched")
        try:
            if monotonic() >= deadline:
                raise TimeoutError("fixture deadline")
            native = simulate("toggle")
            if monotonic() >= deadline:
                raise TimeoutError("late fixture result")
        except BaseException:
            # Stop first. A failing write leaves a dispatched reservation that
            # still requires observation and cannot be sent a second time.
            self.stop()
            self._record(step, "unknown")
            raise
        try:
            self._record(step, "unknown", native)
        except BaseException:
            self.stop()
            raise
        if step.epoch != self.epoch:
            return False
        return self._verify(step, deadline)

    def verify(self, step):
        return self._verify(step, monotonic() + 5)

    def _verify(self, step, deadline):
        try:
            ok = self._check_result(step, deadline)
        except BaseException:
            self.stop()
            raise
        if not ok:
            self.stop()
        return ok

    def _check_result(self, step, deadline):
        row = self.db.execute("SELECT value FROM kv WHERE key=?", ("freefall/a2/" + step.effect,)).fetchone()
        data = json.loads(row[0]) if row else {}
        if data.get("step") != asdict(step) or data["state"] not in ("dispatched", "unknown"):
            raise PermissionError("HIVE: no matching uncertain effect")
        f, result = self.observe()
        if monotonic() >= deadline:
            raise TimeoutError("late fixture observation")
        ok = (f.process == step.frame.process and f.window == step.frame.window
              and f.focused and not f.interrupted and f.revision > step.frame.revision
              and result == step.expected)
        self._record(step, "verified" if ok else "unknown", data["native_task"])
        return ok
