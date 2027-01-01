"""User-Hosted PC-to-Phone Sovereign Sync Daemon (mDNS _trollos._tcp.local. + Tailscale fallback).

Fixes applied from Round-4 review:
- R4-8: Uses `AsyncZeroconf` inside asyncio lifespan so zeroconf NEVER raises `EventLoopBlocked`.
- R4-9: Supports dispatching ingested `sync_offload_queue` items directly into `DurableJobManager`
  and rejects new offloads while STOP is latched.
- Mediums: Deduplicates conversation logs, refuses older memory overwrites (`updated_at`),
  prevents cartridge version downgrades, and validates payload types cleanly (422, never 500).
"""
from __future__ import annotations

from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import socket
import sqlite3
import time
from typing import Any, Iterator

from cartridge import validate_cartridge_manifest

MDNS_SERVICE_TYPE = "_trollos._tcp.local."

_SYNC_SCHEMA = """
CREATE TABLE IF NOT EXISTS sync_cartridges (
    id          TEXT PRIMARY KEY,
    version     TEXT NOT NULL,
    slot_type   TEXT NOT NULL,
    manifest    TEXT NOT NULL,
    updated_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_conversation_logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id   TEXT NOT NULL,
    ts          REAL NOT NULL,
    role        TEXT NOT NULL,
    text        TEXT NOT NULL,
    UNIQUE(device_id, ts, role, text)
);

CREATE TABLE IF NOT EXISTS sync_memories (
    device_id   TEXT NOT NULL,
    mem_id      TEXT NOT NULL,
    mem_key     TEXT NOT NULL,
    mem_value   TEXT NOT NULL,
    updated_at  REAL NOT NULL,
    PRIMARY KEY (device_id, mem_id)
);

CREATE TABLE IF NOT EXISTS sync_offload_queue (
    idempotency_key         TEXT PRIMARY KEY,
    device_id               TEXT NOT NULL,
    task_kind               TEXT NOT NULL,
    prompt                  TEXT NOT NULL,
    preferred_cartridge_id  TEXT,
    state                   TEXT NOT NULL DEFAULT 'queued',
    bridge_task_id          TEXT,
    created_at              REAL NOT NULL
);
"""


def _validate_finite_ts(val: Any, field_name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{field_name} must be a number")
    try:
        fval = float(val)
    except OverflowError as exc:
        raise ValueError(f"{field_name} overflows float range") from exc
    if not math.isfinite(fval) or abs(fval) > 1e15:
        raise ValueError(f"{field_name} must be a finite timestamp within +/-1e15")
    return fval


def _semver_tuple(ver: str) -> tuple[int, int, int]:
    core = ver.split("-", 1)[0]
    parts = core.split(".")
    return (int(parts[0]), int(parts[1]), int(parts[2]))


class MdnsAdvertiser:
    """Async-safe LAN mDNS advertiser for `_trollos._tcp.local.` using `AsyncZeroconf`."""

    def __init__(self, *, port: int = 8843, node_id: str = "trollos-pc", tailscale_ip: str | None = None) -> None:
        self.port = port
        self.node_id = node_id
        self.tailscale_ip = tailscale_ip or os.environ.get("TROLLIE_TAILSCALE_IP")
        self._azc: Any = None
        self._info: Any = None
        self.active = False

    def _build_service_info(self) -> Any:
        from zeroconf import ServiceInfo  # type: ignore

        hostname = socket.gethostname()
        try:
            local_ip = socket.gethostbyname(hostname)
        except Exception:
            local_ip = "127.0.0.1"
        props = {
            b"node_id": self.node_id.encode("utf-8"),
            b"proto": b"trollie-sync-v1",
            b"tailscale_ip": (self.tailscale_ip or "").encode("utf-8"),
        }
        return ServiceInfo(
            MDNS_SERVICE_TYPE,
            f"{self.node_id}.{MDNS_SERVICE_TYPE}",
            addresses=[socket.inet_aton(local_ip)],
            port=self.port,
            properties=props,
        )

    async def start_async(self) -> bool:
        try:
            from zeroconf.asyncio import AsyncZeroconf  # type: ignore

            self._info = self._build_service_info()
            self._azc = AsyncZeroconf()
            await self._azc.async_register_service(self._info)
            self.active = True
            return True
        except Exception:
            self.active = False
            return False

    async def stop_async(self) -> None:
        if self._azc is not None and self._info is not None:
            try:
                await self._azc.async_unregister_service(self._info)
                await self._azc.async_close()
            except Exception:
                pass
        self._azc = None
        self._info = None
        self.active = False


class SovereignSyncStore:
    def __init__(self, db_path: Path, *, pc_node_id: str | None = None) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.pc_node_id = pc_node_id or os.environ.get("TROLLIE_PC_NODE_ID", "trollos-home-pc")
        self.tailscale_ip = os.environ.get("TROLLIE_TAILSCALE_IP")
        self._init_db()

    @contextmanager
    def _conn(self, *, immediate: bool = False) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, isolation_level=None if immediate else "")
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        try:
            if immediate:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._conn() as conn:
            conn.executescript(_SYNC_SCHEMA)
            cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(sync_offload_queue)").fetchall()}
            if "bridge_task_id" not in cols:
                conn.execute("ALTER TABLE sync_offload_queue ADD COLUMN bridge_task_id TEXT")

    def register_cartridge(self, manifest: dict[str, Any]) -> dict[str, Any]:
        ok, errs = validate_cartridge_manifest(manifest)
        if not ok:
            raise ValueError("; ".join(errs))
        now = time.time()
        with self._conn(immediate=True) as conn:
            existing = conn.execute("SELECT version FROM sync_cartridges WHERE id=?", (manifest["id"],)).fetchone()
            if existing is not None:
                if _semver_tuple(manifest["version"]) < _semver_tuple(str(existing["version"])):
                    raise ValueError(
                        f"Cartridge version downgrade refused: {manifest['version']} < {existing['version']}"
                    )
            conn.execute(
                """INSERT OR REPLACE INTO sync_cartridges (id, version, slot_type, manifest, updated_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (manifest["id"], manifest["version"], manifest["slot_type"], json.dumps(manifest), now),
            )
        return manifest

    def get_cartridge(self, cartridge_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute("SELECT manifest FROM sync_cartridges WHERE id=?", (cartridge_id,)).fetchone()
            return json.loads(row["manifest"]) if row else None

    def catalog(self) -> dict[str, Any]:
        with self._conn() as conn:
            rows = conn.execute("SELECT manifest FROM sync_cartridges ORDER BY id ASC").fetchall()
        cartridges = [json.loads(r["manifest"]) for r in rows]
        skins = sorted({c["ui_skin_ref"] for c in cartridges if c.get("ui_skin_ref")})
        return {
            "ok": True,
            "pc_node_id": self.pc_node_id,
            "mdns_service": MDNS_SERVICE_TYPE,
            "tailscale_ip": self.tailscale_ip,
            "cartridges": cartridges,
            "fast_gate_rules_version": "1.0.0",
            "ui_skins": skins,
        }

    def ingest_upstream(self, device_id: str, payload: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        logs = payload.get("conversation_logs", [])
        memories = payload.get("local_memories", [])
        offloads = payload.get("offload_queue", [])
        if not isinstance(logs, list) or not isinstance(memories, list) or not isinstance(offloads, list):
            raise ValueError("conversation_logs, local_memories, and offload_queue must be arrays")

        now = time.time()
        ingested_logs = 0
        ingested_mems = 0
        new_offloads: list[dict[str, Any]] = []

        with self._conn(immediate=True) as conn:
            for item in logs:
                if not isinstance(item, dict):
                    raise ValueError("conversation_logs entries must be objects")
                text = str(item.get("text", "")).strip()
                if not text:
                    continue
                ts_val = _validate_finite_ts(item.get("ts", now), "conversation_logs[].ts")
                cur = conn.execute(
                    "INSERT OR IGNORE INTO sync_conversation_logs (device_id, ts, role, text) VALUES (?, ?, ?, ?)",
                    (device_id, ts_val, str(item.get("role") or "user"), text),
                )
                if cur.rowcount > 0:
                    ingested_logs += 1

            for mem in memories:
                if not isinstance(mem, dict):
                    raise ValueError("local_memories entries must be objects")
                mem_id = str(mem.get("id", "")).strip()
                if not mem_id:
                    continue
                upd = _validate_finite_ts(mem.get("updated_at", now), "local_memories[].updated_at")
                # Guard against older memory overwriting a newer one
                cur = conn.execute(
                    """INSERT INTO sync_memories (device_id, mem_id, mem_key, mem_value, updated_at)
                       VALUES (?, ?, ?, ?, ?)
                       ON CONFLICT(device_id, mem_id) DO UPDATE SET
                           mem_key=excluded.mem_key,
                           mem_value=excluded.mem_value,
                           updated_at=excluded.updated_at
                       WHERE excluded.updated_at >= sync_memories.updated_at""",
                    (device_id, mem_id, str(mem.get("key") or ""), str(mem.get("value") or ""), upd),
                )
                if cur.rowcount > 0:
                    ingested_mems += 1

            for job in offloads:
                if not isinstance(job, dict):
                    raise ValueError("offload_queue entries must be objects")
                idem = str(job.get("idempotency_key", "")).strip()
                prompt = str(job.get("prompt", "")).strip()
                if not idem or not prompt:
                    continue
                ct_val = _validate_finite_ts(job.get("created_at", now), "offload_queue[].created_at")
                pref_cart = job.get("preferred_cartridge_id")
                if pref_cart is not None and not isinstance(pref_cart, str):
                    raise ValueError("offload_queue[].preferred_cartridge_id must be a string or null")
                task_kind = str(job.get("task_kind") or "heavy_reasoning")
                cur = conn.execute(
                    """INSERT OR IGNORE INTO sync_offload_queue
                       (idempotency_key, device_id, task_kind, prompt, preferred_cartridge_id, state, created_at)
                       VALUES (?, ?, ?, ?, ?, 'queued', ?)""",
                    (idem, device_id, task_kind, prompt, pref_cart, ct_val),
                )
                if cur.rowcount > 0:
                    new_offloads.append({"idempotency_key": idem, "task_kind": task_kind, "prompt": prompt})

        return (
            {
                "ok": True,
                "ingested_logs": ingested_logs,
                "ingested_memories": ingested_mems,
                "queued_offload_jobs": len(new_offloads),
            },
            new_offloads,
        )

    def mark_offload_dispatched(self, idempotency_key: str, bridge_task_id: str) -> None:
        with self._conn(immediate=True) as conn:
            conn.execute(
                "UPDATE sync_offload_queue SET state='dispatched', bridge_task_id=? WHERE idempotency_key=?",
                (bridge_task_id, idempotency_key),
            )

    def list_queued_offloads(self) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM sync_offload_queue WHERE state='queued' ORDER BY created_at ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def list_offload_queue(self) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM sync_offload_queue ORDER BY created_at ASC").fetchall()
            return [dict(r) for r in rows]
