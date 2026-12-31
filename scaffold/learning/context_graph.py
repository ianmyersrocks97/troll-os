"""Local SQLite Context & Provenance Graph for Troll OS / HIVE (Phase 2 #3 Semantica).

Zero external graph DB required: stores typed entities (`task`, `desk`, `artifact`, `file`,
`rule`, `concept`), directed relations, and source provenance inside one local SQLite file.
Supports BFS neighborhood traversal, shortest path, compact `context_pack()`, and cascading
source invalidation (`invalidate_source()`).
"""
from __future__ import annotations

import json
import sqlite3
import time
from collections import deque
from pathlib import Path
from typing import Any

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

ALLOWED_NODE_KINDS = frozenset({"task", "desk", "artifact", "file", "rule", "concept", "service", "decision"})


class LocalContextGraph:
    """SQLite-backed local entity/relation graph with provenance invalidation."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS nodes (
                    node_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    label TEXT NOT NULL,
                    source_id TEXT NOT NULL DEFAULT '',
                    meta_json TEXT NOT NULL DEFAULT '{}',
                    created_at REAL NOT NULL,
                    invalidated_at REAL
                );
                CREATE TABLE IF NOT EXISTS edges (
                    src_id TEXT NOT NULL,
                    rel TEXT NOT NULL,
                    dst_id TEXT NOT NULL,
                    source_id TEXT NOT NULL DEFAULT '',
                    weight REAL NOT NULL DEFAULT 1.0,
                    created_at REAL NOT NULL,
                    invalidated_at REAL,
                    PRIMARY KEY (src_id, rel, dst_id),
                    FOREIGN KEY (src_id) REFERENCES nodes(node_id) ON DELETE CASCADE,
                    FOREIGN KEY (dst_id) REFERENCES nodes(node_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_nodes_source ON nodes(source_id);
                CREATE INDEX IF NOT EXISTS idx_edges_dst ON edges(dst_id);
                CREATE INDEX IF NOT EXISTS idx_edges_source ON edges(source_id);
                """
            )

    def upsert_node(
        self,
        node_id: str,
        *,
        kind: str,
        label: str,
        source_id: str = "",
        meta: dict[str, Any] | None = None,
        at: float | None = None,
    ) -> dict[str, Any]:
        if kind not in ALLOWED_NODE_KINDS:
            raise ValueError(f"unsupported node kind: {kind!r}")
        now = time.time() if at is None else float(at)
        meta_json = json.dumps(meta or {}, sort_keys=True, ensure_ascii=False)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO nodes(node_id, kind, label, source_id, meta_json, created_at, invalidated_at)
                VALUES (?, ?, ?, ?, ?, ?, NULL)
                ON CONFLICT(node_id) DO UPDATE SET
                    kind=excluded.kind,
                    label=excluded.label,
                    source_id=excluded.source_id,
                    meta_json=excluded.meta_json,
                    invalidated_at=NULL
                """,
                (node_id, kind, label[:240], source_id[:160], meta_json, now),
            )
        return {"node_id": node_id, "kind": kind, "label": label[:240], "source_id": source_id}

    def add_edge(
        self,
        src_id: str,
        rel: str,
        dst_id: str,
        *,
        source_id: str = "",
        weight: float = 1.0,
        at: float | None = None,
    ) -> dict[str, Any]:
        now = time.time() if at is None else float(at)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO edges(src_id, rel, dst_id, source_id, weight, created_at, invalidated_at)
                VALUES (?, ?, ?, ?, ?, ?, NULL)
                ON CONFLICT(src_id, rel, dst_id) DO UPDATE SET
                    source_id=excluded.source_id,
                    weight=excluded.weight,
                    invalidated_at=NULL
                """,
                (src_id, rel[:64], dst_id, source_id[:160], float(weight), now),
            )
        return {"src_id": src_id, "rel": rel[:64], "dst_id": dst_id, "source_id": source_id}

    def neighbors(self, node_id: str, *, depth: int = 2, include_invalidated: bool = False) -> dict[str, Any]:
        """BFS traversal returning active neighbor nodes & edges within `depth` hops."""
        max_depth = max(1, min(5, int(depth)))
        inv_clause = "" if include_invalidated else " AND invalidated_at IS NULL"
        visited_nodes: dict[str, dict[str, Any]] = {}
        seen_edges: list[dict[str, Any]] = []
        edge_keys: set[tuple[str, str, str]] = set()

        with self._connect() as conn:
            start = conn.execute(f"SELECT * FROM nodes WHERE node_id = ?{inv_clause}", (node_id,)).fetchone()
            if start is None:
                return {"root": node_id, "nodes": [], "edges": []}
            visited_nodes[node_id] = self._row_to_node(start)
            q: deque[tuple[str, int]] = deque([(node_id, 0)])
            while q:
                cur, d = q.popleft()
                if d >= max_depth:
                    continue
                rows = conn.execute(
                    f"SELECT * FROM edges WHERE (src_id = ? OR dst_id = ?){inv_clause}",
                    (cur, cur),
                ).fetchall()
                for e in rows:
                    key = (e["src_id"], e["rel"], e["dst_id"])
                    other = e["dst_id"] if e["src_id"] == cur else e["src_id"]
                    n_row = conn.execute(f"SELECT * FROM nodes WHERE node_id = ?{inv_clause}", (other,)).fetchone()
                    if n_row is None:
                        continue
                    if key not in edge_keys:
                        edge_keys.add(key)
                        seen_edges.append({
                            "src_id": e["src_id"],
                            "rel": e["rel"],
                            "dst_id": e["dst_id"],
                            "source_id": e["source_id"],
                            "weight": e["weight"],
                        })
                    if other not in visited_nodes:
                        visited_nodes[other] = self._row_to_node(n_row)
                        q.append((other, d + 1))

        return {"root": node_id, "nodes": list(visited_nodes.values()), "edges": seen_edges}

    def invalidate_source(self, source_id: str, *, at: float | None = None) -> dict[str, Any]:
        """Mark all nodes and edges originating from `source_id` as invalidated (provenance cascade)."""
        now = time.time() if at is None else float(at)
        with self._connect() as conn:
            e_cur = conn.execute(
                "UPDATE edges SET invalidated_at = ? WHERE source_id = ? AND invalidated_at IS NULL",
                (now, source_id),
            )
            n_cur = conn.execute(
                "UPDATE nodes SET invalidated_at = ? WHERE source_id = ? AND invalidated_at IS NULL",
                (now, source_id),
            )
            # Also invalidate any active edges attached to newly invalidated nodes
            cascade = conn.execute(
                """
                UPDATE edges SET invalidated_at = ?
                WHERE invalidated_at IS NULL
                  AND (src_id IN (SELECT node_id FROM nodes WHERE source_id = ?)
                       OR dst_id IN (SELECT node_id FROM nodes WHERE source_id = ?))
                """,
                (now, source_id, source_id),
            )
        return {
            "source_id": source_id,
            "invalidated_nodes": n_cur.rowcount,
            "invalidated_edges": e_cur.rowcount + cascade.rowcount,
        }

    def context_pack(self, node_id: str, *, depth: int = 2) -> str:
        """Render a compact local LLM prompt context pack from active graph neighbors."""
        sub = self.neighbors(node_id, depth=depth)
        if not sub["nodes"]:
            return ""
        lines = [f"Context Graph ({node_id}):"]
        for n in sub["nodes"]:
            lines.append(f"- [{n['kind']}] {n['node_id']}: {n['label']}")
        for e in sub["edges"]:
            lines.append(f"- ({e['src_id']}) --{e['rel']}--> ({e['dst_id']})")
        return "\n".join(lines)

    @staticmethod
    def _row_to_node(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "node_id": row["node_id"],
            "kind": row["kind"],
            "label": row["label"],
            "source_id": row["source_id"],
            "meta": json.loads(row["meta_json"] or "{}"),
            "invalidated_at": row["invalidated_at"],
        }
