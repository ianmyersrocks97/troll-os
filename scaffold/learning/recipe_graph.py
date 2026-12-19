"""U04 / W06b / T08 / T42 Recipe Component-Graph & Automatic Requalification Engine.

Spec v4 §3.2, §5.1, §5.5, DEC-08:
- Immutable component-graph DAG model (`ComponentNode`, `RecipeGraph`) with Kahn's
  topological acyclicity enforcement and insertion-order-invariant canonical
  `qualification_fingerprint` + `run_fingerprint`.
- DEC-08 locked-position guard: `model_seat` and `adapter` nodes cannot bind to
  `lock == "locked"` positions (`LockedPositionViolation`).
- Durable SQLite WAL (`v4_recipe_graph.sqlite`, `synchronous=FULL`, `BEGIN IMMEDIATE`,
  `busy_timeout=30000`, `_reject_links`) registry (`RecipeGraphRegistry`) with automatic
  invalidation on upstream component digest or policy/hardware regime changes,
  fail-closed execution gate (`assert_executable` -> `StaleRecipeError`), full
  requalification lineage, and structural recipe diffing (`diff_recipes`).
- Pure standard library, local-only state (P0), zero network calls.
"""
from __future__ import annotations

import hashlib
import heapq
import json
import os
import re
import sqlite3
import stat
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any, Iterable, Iterator, Mapping, Sequence

try:
    from scaffold.v4_governance.sqlite_ledger import (
        assert_local_sqlite_path as _external_assert_local_sqlite_path,
    )
except ImportError:  # pragma: no cover - stdlib fallback for standalone use
    _external_assert_local_sqlite_path = None

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

DEFAULT_DB_FILENAME = "v4_recipe_graph.sqlite"
DEFAULT_BUSY_TIMEOUT_MS = 30_000

VALID_NODE_KINDS: tuple[str, ...] = (
    "operator",
    "skill",
    "model_seat",
    "adapter",
    "verifier",
    "config",
)
VALID_LOCKS: tuple[str, ...] = ("locked", "split", "open")
VALID_RECIPE_STATES: tuple[str, ...] = (
    "UNKNOWN",
    "SMOKE_PASSED",
    "QUALIFIED_SCOPED",
    "NEEDS_REQUALIFICATION",
    "REVOKED",
)
LOCKED_PROHIBITED_KINDS: frozenset[str] = frozenset({"model_seat", "adapter"})

_NODE_ID_RE = re.compile(r"^[A-Za-z0-9._:-]+$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

_CONTAINER_PATH_RE = re.compile(
    r"^(?:"
    r"\\\\\?\\unc\\"
    r"|//\?/unc/"
    r"|\\\\wsl(?:\$|\.localhost)?(?:\\|$)"
    r"|//wsl(?:\$|\.localhost)?(?:/|$)"
    r"|\\\\[^?.\s\\][^\\]*\\[^\\]+"
    r"|//[^?.\s/][^/]*/[^/]+"
    r"|/mnt(?:/|$)"
    r"|\\mnt(?:\\|$)"
    r"|/host_mnt(?:/|$)"
    r"|/run/desktop(?:/|$)"
    r"|/var/lib/docker(?:/|$)"
    r"|/Volumes/\."
    r")",
    re.IGNORECASE,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS recipes (
    recipe_id                          TEXT PRIMARY KEY,
    template_id                        TEXT NOT NULL,
    policy_epoch                       TEXT NOT NULL,
    hardware_regime                    TEXT NOT NULL,
    graph_json                         TEXT NOT NULL,
    qualification_fingerprint          TEXT NOT NULL,
    qualified_fingerprint              TEXT,
    previous_qualification_fingerprint TEXT,
    state                              TEXT NOT NULL CHECK (
        state IN ('UNKNOWN','SMOKE_PASSED','QUALIFIED_SCOPED','NEEDS_REQUALIFICATION','REVOKED')
    ),
    verifier_id                        TEXT,
    receipt_sha256                     TEXT,
    scope                              TEXT,
    invalidation_reasons_json          TEXT NOT NULL DEFAULT '[]',
    lineage_json                       TEXT NOT NULL DEFAULT '[]',
    registered_utc                     REAL NOT NULL,
    qualified_utc                      REAL,
    updated_utc                        REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS recipe_components (
    recipe_id     TEXT NOT NULL REFERENCES recipes(recipe_id) ON DELETE CASCADE,
    node_id       TEXT NOT NULL,
    kind          TEXT NOT NULL,
    version       TEXT NOT NULL,
    digest_sha256 TEXT NOT NULL,
    seat_id       TEXT,
    lock          TEXT NOT NULL,
    PRIMARY KEY (recipe_id, node_id)
);
CREATE INDEX IF NOT EXISTS idx_recipe_components_node_id
    ON recipe_components(node_id);
CREATE TABLE IF NOT EXISTS component_registry (
    node_id               TEXT PRIMARY KEY,
    current_digest_sha256 TEXT NOT NULL,
    current_version       TEXT,
    updated_utc           REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS regime_state (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_utc REAL NOT NULL
);
"""


class RecipeGraphError(Exception):
    """Base error for recipe component-graph and requalification failures."""


class LockedPositionViolation(RecipeGraphError, PermissionError):
    """DEC-08: a model_seat or adapter node attempted to bind to a locked position."""


class CyclicGraphError(RecipeGraphError, ValueError):
    """A recipe component graph contains a self-loop or directed cycle."""


class StaleRecipeError(RecipeGraphError, RuntimeError):
    """Fail-closed execution refusal for unqualified, stale, mismatched, or revoked recipes."""

    def __init__(
        self,
        message: str,
        *,
        recipe_id: str | None = None,
        state: str | None = None,
        invalidation_reasons: Sequence[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.recipe_id = recipe_id
        self.state = state
        self.invalidation_reasons = list(invalidation_reasons or [])


class RecipeNotFoundError(RecipeGraphError, LookupError):
    """Requested recipe_id is not registered."""


def _canon_json(obj: Any) -> str:
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )


def _sha256_canon(obj: Any) -> str:
    return hashlib.sha256(_canon_json(obj).encode("utf-8")).hexdigest()


def _freeze_json_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({k: _freeze_json_value(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_json_value(item) for item in value)
    return value


def _thaw_json_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {k: _thaw_json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_thaw_json_value(item) for item in value]
    return value


def _assert_local_sqlite_path_fallback(path: str | Path) -> Path:
    raw = str(path)
    if _CONTAINER_PATH_RE.match(raw):
        raise RuntimeError(f"refusing container-mounted or network-mounted sqlite path: {path}")
    try:
        resolved_str = str(Path(raw).resolve(strict=False))
    except OSError:
        resolved_str = os.path.abspath(raw)
    if _CONTAINER_PATH_RE.match(resolved_str) or resolved_str.replace("\\", "/").lower().startswith("/mnt/"):
        raise RuntimeError(f"refusing container-mounted or network-mounted sqlite path: {path}")
    return Path(path)


def assert_local_sqlite_path(path: str | Path) -> Path:
    """Fail closed if a SQLite path is UNC, /mnt/, container-mounted, or on a remote drive."""
    if _external_assert_local_sqlite_path is not None:
        return _external_assert_local_sqlite_path(path)
    return _assert_local_sqlite_path_fallback(path)


def _require_non_empty_str(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _require_node_id(value: Any, name: str = "node_id") -> str:
    if not isinstance(value, str) or not _NODE_ID_RE.fullmatch(value):
        raise ValueError(f"{name} must be a non-empty alphanumeric/._:- string, got {value!r}")
    return value


def _require_hex64(value: Any, name: str) -> str:
    if not isinstance(value, str) or not _HEX64_RE.fullmatch(value):
        raise ValueError(f"{name} must be a 64-character lowercase hex SHA-256 string")
    return value


def _reject_links(path: Path) -> None:
    """Fail closed on symlinks or Windows junctions/reparse points and directories."""
    reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    for p in (path, *path.parents):
        st = None
        try:
            st = os.lstat(p)
        except OSError:
            st = None
        is_reparse = bool(
            st is not None
            and (
                stat.S_ISLNK(st.st_mode)
                or (getattr(st, "st_file_attributes", 0) & reparse_attr)
            )
        )
        if is_reparse or os.path.islink(p):
            raise PermissionError(f"symlink/junction refused: {p}")
    for suffix in ("-wal", "-shm"):
        sidecar = Path(f"{path}{suffix}")
        st = None
        try:
            st = os.lstat(sidecar)
        except OSError:
            st = None
        is_reparse = bool(
            st is not None
            and (
                stat.S_ISLNK(st.st_mode)
                or (getattr(st, "st_file_attributes", 0) & reparse_attr)
            )
        )
        if is_reparse or os.path.islink(sidecar):
            raise PermissionError(f"symlink/junction refused: {sidecar}")
    if path.exists() and path.is_dir():
        raise ValueError(f"db_path points to a directory: {path}")


@dataclass(frozen=True)
class ComponentNode:
    """Single immutable node in a recipe component graph."""

    node_id: str
    kind: str
    version: str
    digest_sha256: str
    seat_id: str | None = None
    lock: str = "open"
    metadata: Mapping[str, Any] | None = field(default=None)

    def __post_init__(self) -> None:
        _require_node_id(self.node_id, "node_id")
        if not isinstance(self.kind, str) or self.kind not in VALID_NODE_KINDS:
            raise ValueError(f"kind must be one of {VALID_NODE_KINDS}, got {self.kind!r}")
        _require_non_empty_str(self.version, "version")
        _require_hex64(self.digest_sha256, "digest_sha256")
        if self.seat_id is not None:
            _require_non_empty_str(self.seat_id, "seat_id")
        if not isinstance(self.lock, str) or self.lock not in VALID_LOCKS:
            raise ValueError(f"lock must be one of {VALID_LOCKS}, got {self.lock!r}")
        if self.lock == "locked" and self.kind in LOCKED_PROHIBITED_KINDS:
            raise LockedPositionViolation(
                f"DEC-08 violation: {self.kind!r} node {self.node_id!r} cannot bind to a 'locked' position"
            )
        if self.metadata is None:
            normalized_meta: dict[str, Any] = {}
        elif isinstance(self.metadata, Mapping):
            # Validate JSON-serializability and make a deeply isolated immutable copy
            normalized_meta = json.loads(_canon_json(_thaw_json_value(self.metadata)))
        else:
            raise ValueError("metadata must be a mapping or None")
        object.__setattr__(self, "metadata", _freeze_json_value(normalized_meta))

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "kind": self.kind,
            "version": self.version,
            "digest_sha256": self.digest_sha256,
            "seat_id": self.seat_id,
            "lock": self.lock,
            "metadata": _thaw_json_value(self.metadata) if self.metadata is not None else {},
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ComponentNode:
        if not isinstance(data, Mapping):
            raise ValueError("component node payload must be a mapping")
        return cls(
            node_id=data.get("node_id"),  # type: ignore[arg-type]
            kind=data.get("kind"),  # type: ignore[arg-type]
            version=data.get("version"),  # type: ignore[arg-type]
            digest_sha256=data.get("digest_sha256"),  # type: ignore[arg-type]
            seat_id=data.get("seat_id"),
            lock=data.get("lock", "open"),  # type: ignore[arg-type]
            metadata=data.get("metadata"),
        )


def _kahn_topological_sort(
    node_ids: Sequence[str],
    edges: Sequence[tuple[str, str]],
    recipe_id: str,
) -> tuple[str, ...]:
    """Deterministic Kahn's topological sort; raises CyclicGraphError on any cycle."""
    in_degree: dict[str, int] = {nid: 0 for nid in node_ids}
    adjacency: dict[str, list[str]] = {nid: [] for nid in node_ids}
    for src, dst in edges:
        adjacency[src].append(dst)
        in_degree[dst] += 1
    for nid in adjacency:
        adjacency[nid].sort()

    ready: list[str] = [nid for nid, deg in in_degree.items() if deg == 0]
    heapq.heapify(ready)
    order: list[str] = []

    while ready:
        current = heapq.heappop(ready)
        order.append(current)
        for nxt in adjacency[current]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                heapq.heappush(ready, nxt)

    if len(order) != len(node_ids):
        remaining = sorted(set(node_ids) - set(order))
        raise CyclicGraphError(
            f"recipe graph {recipe_id!r} contains a cycle involving nodes: {remaining}"
        )
    return tuple(order)


class RecipeGraph:
    """Validated acyclic recipe component graph with canonical qualification & run fingerprints."""

    def __init__(
        self,
        recipe_id: str,
        template_id: str,
        nodes: Iterable[ComponentNode],
        edges: Iterable[tuple[str, str]],
        policy_epoch: str = "v4",
        hardware_regime: str = "rtx5070ti-16gb",
    ) -> None:
        self.recipe_id = _require_non_empty_str(recipe_id, "recipe_id")
        self.template_id = _require_non_empty_str(template_id, "template_id")
        self.policy_epoch = _require_non_empty_str(policy_epoch, "policy_epoch")
        self.hardware_regime = _require_non_empty_str(hardware_regime, "hardware_regime")

        if isinstance(nodes, (str, bytes, Mapping)):
            raise ValueError("nodes must be a non-empty iterable of ComponentNode")
        node_list = list(nodes)
        if not node_list:
            raise ValueError("nodes must be non-empty")

        node_map: dict[str, ComponentNode] = {}
        for node in node_list:
            if not isinstance(node, ComponentNode):
                raise ValueError(f"expected ComponentNode, got {type(node).__name__}")
            if node.node_id in node_map:
                raise ValueError(f"duplicate node_id in recipe graph: {node.node_id!r}")
            node_map[node.node_id] = node

        if isinstance(edges, (str, bytes, Mapping)):
            raise ValueError("edges must be an iterable of (src, dst) pairs")
        edge_set: set[tuple[str, str]] = set()
        for edge in edges:
            if (
                isinstance(edge, (str, bytes, Mapping))
                or not isinstance(edge, Sequence)
                or len(edge) != 2
            ):
                raise ValueError(f"edge must be a (src, dst) 2-tuple, got {edge!r}")
            src, dst = edge[0], edge[1]
            if not isinstance(src, str) or not isinstance(dst, str):
                raise ValueError(f"edge endpoints must be strings, got {edge!r}")
            if src not in node_map:
                raise ValueError(f"edge source {src!r} does not exist in nodes")
            if dst not in node_map:
                raise ValueError(f"edge destination {dst!r} does not exist in nodes")
            if src == dst:
                raise CyclicGraphError(f"self-loop detected on node {src!r}")
            edge_set.add((src, dst))

        sorted_nodes = tuple(node_map[nid] for nid in sorted(node_map))
        sorted_edges = tuple(sorted(edge_set))

        self._node_map: dict[str, ComponentNode] = node_map
        self.nodes: tuple[ComponentNode, ...] = sorted_nodes
        self.edges: tuple[tuple[str, str], ...] = sorted_edges
        self.topological_order: tuple[str, ...] = _kahn_topological_sort(
            [n.node_id for n in sorted_nodes],
            sorted_edges,
            self.recipe_id,
        )
        self.qualification_fingerprint: str = self._compute_qualification_fingerprint()

    def _compute_qualification_fingerprint(self) -> str:
        payload = {
            "schema": "hexgenie.recipe_graph.v1",
            "template_id": self.template_id,
            "policy_epoch": self.policy_epoch,
            "hardware_regime": self.hardware_regime,
            "nodes": [n.to_dict() for n in self.nodes],
            "edges": [[src, dst] for src, dst in self.edges],
        }
        return _sha256_canon(payload)

    def get_node(self, node_id: str) -> ComponentNode:
        try:
            return self._node_map[node_id]
        except KeyError as exc:
            raise KeyError(f"unknown node_id: {node_id!r}") from exc

    def run_fingerprint(self, input_digest_sha256: str, mode: str = "duty") -> str:
        """Compute deterministic 64-hex SHA-256 binding qualification_fingerprint, input digest, and mode."""
        _require_hex64(input_digest_sha256, "input_digest_sha256")
        _require_non_empty_str(mode, "mode")
        payload = {
            "schema": "hexgenie.recipe_run.v1",
            "qualification_fingerprint": self.qualification_fingerprint,
            "input_digest_sha256": input_digest_sha256,
            "mode": mode,
        }
        return _sha256_canon(payload)

    def to_dict(self) -> dict[str, Any]:
        return {
            "recipe_id": self.recipe_id,
            "template_id": self.template_id,
            "policy_epoch": self.policy_epoch,
            "hardware_regime": self.hardware_regime,
            "nodes": [n.to_dict() for n in self.nodes],
            "edges": [[src, dst] for src, dst in self.edges],
            "topological_order": list(self.topological_order),
            "qualification_fingerprint": self.qualification_fingerprint,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RecipeGraph:
        if not isinstance(data, Mapping):
            raise ValueError("recipe graph payload must be a mapping")
        raw_nodes = data.get("nodes")
        raw_edges = data.get("edges")
        if not isinstance(raw_nodes, Sequence) or isinstance(raw_nodes, (str, bytes)):
            raise ValueError("recipe graph 'nodes' must be a sequence")
        if not isinstance(raw_edges, Sequence) or isinstance(raw_edges, (str, bytes)):
            raise ValueError("recipe graph 'edges' must be a sequence")
        nodes = [ComponentNode.from_dict(item) for item in raw_nodes]
        edges: list[tuple[str, str]] = []
        for e in raw_edges:
            if (
                isinstance(e, (str, bytes, Mapping))
                or not isinstance(e, Sequence)
                or len(e) != 2
            ):
                raise ValueError(f"edge must be a 2-element sequence (src, dst), got {e!r}")
            edges.append((e[0], e[1]))
        return cls(
            recipe_id=data.get("recipe_id"),  # type: ignore[arg-type]
            template_id=data.get("template_id"),  # type: ignore[arg-type]
            nodes=nodes,
            edges=edges,
            policy_epoch=data.get("policy_epoch", "v4"),  # type: ignore[arg-type]
            hardware_regime=data.get("hardware_regime", "rtx5070ti-16gb"),  # type: ignore[arg-type]
        )


def diff_recipes(old_graph: RecipeGraph, new_graph: RecipeGraph) -> dict[str, Any]:
    """Compare two RecipeGraphs structurally and report node, edge, and fingerprint diffs."""
    if not isinstance(old_graph, RecipeGraph) or not isinstance(new_graph, RecipeGraph):
        raise ValueError("diff_recipes requires two RecipeGraph instances")

    old_nodes = {n.node_id: n for n in old_graph.nodes}
    new_nodes = {n.node_id: n for n in new_graph.nodes}

    old_ids = set(old_nodes)
    new_ids = set(new_nodes)

    added_nodes = sorted(new_ids - old_ids)
    removed_nodes = sorted(old_ids - new_ids)

    changed_nodes: list[dict[str, Any]] = []
    for nid in sorted(old_ids & new_ids):
        o = old_nodes[nid]
        n = new_nodes[nid]
        if o.to_dict() != n.to_dict():
            changed_nodes.append(
                {
                    "node_id": nid,
                    "old_digest": o.digest_sha256,
                    "new_digest": n.digest_sha256,
                    "old_version": o.version,
                    "new_version": n.version,
                    "old_kind": o.kind,
                    "new_kind": n.kind,
                    "old_seat_id": o.seat_id,
                    "new_seat_id": n.seat_id,
                    "old_lock": o.lock,
                    "new_lock": n.lock,
                }
            )

    old_edges = set(old_graph.edges)
    new_edges = set(new_graph.edges)
    added_edges = sorted(new_edges - old_edges)
    removed_edges = sorted(old_edges - new_edges)

    return {
        "added_nodes": added_nodes,
        "removed_nodes": removed_nodes,
        "changed_nodes": changed_nodes,
        "added_edges": added_edges,
        "removed_edges": removed_edges,
        "fingerprint_changed": old_graph.qualification_fingerprint != new_graph.qualification_fingerprint,
        "old_fingerprint": old_graph.qualification_fingerprint,
        "new_fingerprint": new_graph.qualification_fingerprint,
        "policy_epoch_changed": old_graph.policy_epoch != new_graph.policy_epoch,
        "hardware_regime_changed": old_graph.hardware_regime != new_graph.hardware_regime,
    }


def _row_to_record(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "recipe_id": row["recipe_id"],
        "template_id": row["template_id"],
        "policy_epoch": row["policy_epoch"],
        "hardware_regime": row["hardware_regime"],
        "qualification_fingerprint": row["qualification_fingerprint"],
        "qualified_fingerprint": row["qualified_fingerprint"],
        "previous_qualification_fingerprint": row["previous_qualification_fingerprint"],
        "state": row["state"],
        "verifier_id": row["verifier_id"],
        "receipt_sha256": row["receipt_sha256"],
        "scope": row["scope"],
        "invalidation_reasons": json.loads(row["invalidation_reasons_json"]),
        "lineage": json.loads(row["lineage_json"]),
        "registered_utc": row["registered_utc"],
        "qualified_utc": row["qualified_utc"],
        "updated_utc": row["updated_utc"],
        "graph": json.loads(row["graph_json"]),
    }


class RecipeGraphRegistry:
    """Durable SQLite WAL registry for recipe graphs and automatic requalification."""

    diff_recipes = staticmethod(diff_recipes)

    def __init__(
        self,
        db_path: str | Path = DEFAULT_DB_FILENAME,
        *,
        busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
    ) -> None:
        raw = str(db_path).strip()
        if not raw or raw == ":memory:" or raw.lower().startswith("file:"):
            raise ValueError(f"db_path must be a local filesystem path, got {db_path!r}")
        if isinstance(busy_timeout_ms, bool) or not isinstance(busy_timeout_ms, int) or busy_timeout_ms <= 0:
            raise ValueError("busy_timeout_ms must be a positive integer")

        assert_local_sqlite_path(db_path)
        self.path = Path(db_path)
        _reject_links(self.path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        _reject_links(self.path)
        self.busy_timeout_ms = busy_timeout_ms

        conn = self._connect()
        try:
            mode = str(conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]).lower()
            if mode != "wal":
                raise RuntimeError(f"WAL unavailable on {self.path} (got {mode!r})")
            conn.execute("BEGIN IMMEDIATE")
            try:
                for stmt in _SCHEMA.strip().split(";"):
                    stmt = stmt.strip()
                    if stmt:
                        conn.execute(stmt)
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        _reject_links(self.path)
        conn = sqlite3.connect(
            str(self.path),
            timeout=self.busy_timeout_ms / 1000.0,
            isolation_level=None,
        )
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")
        finally:
            conn.close()

    @staticmethod
    def _replace_components(conn: sqlite3.Connection, graph: RecipeGraph) -> None:
        conn.execute("DELETE FROM recipe_components WHERE recipe_id = ?", (graph.recipe_id,))
        conn.executemany(
            """
            INSERT INTO recipe_components(
                recipe_id, node_id, kind, version, digest_sha256, seat_id, lock
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    graph.recipe_id,
                    n.node_id,
                    n.kind,
                    n.version,
                    n.digest_sha256,
                    n.seat_id,
                    n.lock,
                )
                for n in graph.nodes
            ],
        )

    @staticmethod
    def _check_graph_against_current_state(
        conn: sqlite3.Connection,
        graph: RecipeGraph,
        *,
        now_utc: float | None = None,
    ) -> list[dict[str, Any]]:
        """Check graph component digests against component_registry and regime against regime_state."""
        ts = time.time() if now_utc is None else float(now_utc)
        reasons: list[dict[str, Any]] = []

        node_ids = [n.node_id for n in graph.nodes]
        if node_ids:
            placeholders = ",".join("?" for _ in node_ids)
            comp_rows = conn.execute(
                f"""
                SELECT node_id, current_digest_sha256, current_version, updated_utc
                FROM component_registry
                WHERE node_id IN ({placeholders})
                """,
                node_ids,
            ).fetchall()
            comp_map = {r["node_id"]: r for r in comp_rows}
            for node in graph.nodes:
                reg_row = comp_map.get(node.node_id)
                if reg_row is not None and reg_row["current_digest_sha256"] != node.digest_sha256:
                    entry: dict[str, Any] = {
                        "node_id": node.node_id,
                        "old_digest": node.digest_sha256,
                        "new_digest": reg_row["current_digest_sha256"],
                        "reason": "component_digest_superseded",
                        "ts_utc": ts,
                    }
                    if reg_row["current_version"] is not None:
                        entry["old_version"] = node.version
                        entry["new_version"] = reg_row["current_version"]
                    reasons.append(entry)

        regime_rows = conn.execute(
            """
            SELECT key, value, updated_utc
            FROM regime_state
            WHERE key IN ('policy_epoch', 'hardware_regime')
            """
        ).fetchall()
        regime_map = {r["key"]: r["value"] for r in regime_rows}
        active_policy = regime_map.get("policy_epoch")
        if active_policy is not None and graph.policy_epoch != active_policy:
            reasons.append(
                {
                    "reason": "policy_epoch_mismatch",
                    "old_policy_epoch": graph.policy_epoch,
                    "new_policy_epoch": active_policy,
                    "ts_utc": ts,
                }
            )
        active_hw = regime_map.get("hardware_regime")
        if active_hw is not None and graph.hardware_regime != active_hw:
            reasons.append(
                {
                    "reason": "hardware_regime_mismatch",
                    "old_hardware_regime": graph.hardware_regime,
                    "new_hardware_regime": active_hw,
                    "ts_utc": ts,
                }
            )

        return reasons

    def register_recipe(
        self,
        graph: RecipeGraph,
        initial_state: str = "UNKNOWN",
        *,
        now_utc: float | None = None,
    ) -> dict[str, Any]:
        """Register or replace a recipe graph in durable storage (fail-closed: never pre-qualified)."""
        if not isinstance(graph, RecipeGraph):
            raise ValueError("graph must be a RecipeGraph instance")
        if not isinstance(initial_state, str) or initial_state not in VALID_RECIPE_STATES:
            raise ValueError(f"initial_state must be one of {VALID_RECIPE_STATES}, got {initial_state!r}")
        if initial_state == "QUALIFIED_SCOPED":
            raise ValueError(
                "initial_state cannot be 'QUALIFIED_SCOPED'; qualification requires mark_qualified() with a verifier receipt"
            )

        now = time.time() if now_utc is None else float(now_utc)
        graph_json = _canon_json(graph.to_dict())

        with self._tx() as conn:
            existing = conn.execute(
                "SELECT state, invalidation_reasons_json FROM recipes WHERE recipe_id = ?",
                (graph.recipe_id,),
            ).fetchone()
            if existing is not None and existing["state"] == "REVOKED":
                raise StaleRecipeError(
                    f"cannot overwrite REVOKED recipe {graph.recipe_id!r} via register_recipe; "
                    f"use requalify() with an updated graph",
                    recipe_id=graph.recipe_id,
                    state="REVOKED",
                    invalidation_reasons=json.loads(existing["invalidation_reasons_json"]),
                )

            stale_reasons = self._check_graph_against_current_state(conn, graph, now_utc=now)
            if stale_reasons:
                effective_state = "REVOKED" if initial_state == "REVOKED" else "NEEDS_REQUALIFICATION"
                reasons_json = _canon_json(stale_reasons)
            else:
                effective_state = initial_state
                reasons_json = "[]"

            conn.execute(
                """
                INSERT INTO recipes(
                    recipe_id, template_id, policy_epoch, hardware_regime,
                    graph_json, qualification_fingerprint, qualified_fingerprint,
                    previous_qualification_fingerprint, state,
                    verifier_id, receipt_sha256, scope,
                    invalidation_reasons_json, lineage_json,
                    registered_utc, qualified_utc, updated_utc
                ) VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, ?, NULL, NULL, NULL, ?, '[]', ?, NULL, ?)
                ON CONFLICT(recipe_id) DO UPDATE SET
                    template_id = excluded.template_id,
                    policy_epoch = excluded.policy_epoch,
                    hardware_regime = excluded.hardware_regime,
                    graph_json = excluded.graph_json,
                    qualification_fingerprint = excluded.qualification_fingerprint,
                    qualified_fingerprint = NULL,
                    state = excluded.state,
                    verifier_id = NULL,
                    receipt_sha256 = NULL,
                    scope = NULL,
                    invalidation_reasons_json = excluded.invalidation_reasons_json,
                    qualified_utc = NULL,
                    updated_utc = excluded.updated_utc
                """,
                (
                    graph.recipe_id,
                    graph.template_id,
                    graph.policy_epoch,
                    graph.hardware_regime,
                    graph_json,
                    graph.qualification_fingerprint,
                    effective_state,
                    reasons_json,
                    now,
                    now,
                ),
            )
            self._replace_components(conn, graph)
            row = conn.execute(
                "SELECT * FROM recipes WHERE recipe_id = ?",
                (graph.recipe_id,),
            ).fetchone()

        rec = _row_to_record(row)
        rec["ok"] = True
        return rec

    def mark_qualified(
        self,
        recipe_id: str,
        verifier_id: str,
        receipt_sha256: str,
        scope: str,
        *,
        now_utc: float | None = None,
    ) -> dict[str, Any]:
        """Transition a registered recipe to QUALIFIED_SCOPED with a verifier receipt."""
        _require_non_empty_str(recipe_id, "recipe_id")
        _require_non_empty_str(verifier_id, "verifier_id")
        _require_hex64(receipt_sha256, "receipt_sha256")
        _require_non_empty_str(scope, "scope")
        now = time.time() if now_utc is None else float(now_utc)

        with self._tx() as conn:
            row = conn.execute(
                "SELECT * FROM recipes WHERE recipe_id = ?",
                (recipe_id,),
            ).fetchone()
            if row is None:
                raise RecipeNotFoundError(f"recipe not found: {recipe_id!r}")

            state = row["state"]
            existing_reasons = json.loads(row["invalidation_reasons_json"])
            if state in ("REVOKED", "NEEDS_REQUALIFICATION"):
                raise StaleRecipeError(
                    f"recipe {recipe_id!r} is {state}; use requalify() with an updated graph",
                    recipe_id=recipe_id,
                    state=state,
                    invalidation_reasons=existing_reasons,
                )

            try:
                graph = RecipeGraph.from_dict(json.loads(row["graph_json"]))
            except Exception as exc:
                raise StaleRecipeError(
                    f"recipe {recipe_id!r} stored graph failed integrity validation: {exc}",
                    recipe_id=recipe_id,
                    state=state,
                    invalidation_reasons=existing_reasons,
                ) from exc

            fp = row["qualification_fingerprint"]
            if graph.qualification_fingerprint != fp:
                raise StaleRecipeError(
                    f"recipe {recipe_id!r} stored graph fingerprint mismatch "
                    f"(recomputed={graph.qualification_fingerprint!r}, stored={fp!r})",
                    recipe_id=recipe_id,
                    state=state,
                    invalidation_reasons=existing_reasons,
                )

            stale_reasons = self._check_graph_against_current_state(conn, graph, now_utc=now)
            if stale_reasons:
                raise StaleRecipeError(
                    f"recipe {recipe_id!r} references superseded components or regime; "
                    f"use requalify() with an updated graph",
                    recipe_id=recipe_id,
                    state=state,
                    invalidation_reasons=stale_reasons,
                )

            prev_fp = row["qualified_fingerprint"] or row["previous_qualification_fingerprint"]
            lineage = json.loads(row["lineage_json"])
            lineage.append(
                {
                    "event": "qualified",
                    "qualification_fingerprint": fp,
                    "previous_qualification_fingerprint": prev_fp,
                    "verifier_id": verifier_id,
                    "receipt_sha256": receipt_sha256,
                    "scope": scope,
                    "ts_utc": now,
                }
            )
            conn.execute(
                """
                UPDATE recipes
                SET state = 'QUALIFIED_SCOPED',
                    qualified_fingerprint = ?,
                    verifier_id = ?,
                    receipt_sha256 = ?,
                    scope = ?,
                    invalidation_reasons_json = '[]',
                    lineage_json = ?,
                    qualified_utc = ?,
                    updated_utc = ?
                WHERE recipe_id = ?
                """,
                (
                    fp,
                    verifier_id,
                    receipt_sha256,
                    scope,
                    _canon_json(lineage),
                    now,
                    now,
                    recipe_id,
                ),
            )
            updated = conn.execute(
                "SELECT * FROM recipes WHERE recipe_id = ?",
                (recipe_id,),
            ).fetchone()

        rec = _row_to_record(updated)
        rec["ok"] = True
        return rec

    def revoke_recipe(
        self,
        recipe_id: str,
        reason: str = "revoked",
        *,
        now_utc: float | None = None,
    ) -> dict[str, Any]:
        """Revoke a recipe so execution is refused fail-closed."""
        _require_non_empty_str(recipe_id, "recipe_id")
        _require_non_empty_str(reason, "reason")
        now = time.time() if now_utc is None else float(now_utc)

        with self._tx() as conn:
            row = conn.execute(
                "SELECT * FROM recipes WHERE recipe_id = ?",
                (recipe_id,),
            ).fetchone()
            if row is None:
                raise RecipeNotFoundError(f"recipe not found: {recipe_id!r}")
            reasons = json.loads(row["invalidation_reasons_json"])
            reasons.append({"reason": reason, "ts_utc": now})
            lineage = json.loads(row["lineage_json"])
            lineage.append(
                {
                    "event": "revoked",
                    "previous_state": row["state"],
                    "qualification_fingerprint": row["qualification_fingerprint"],
                    "reason": reason,
                    "ts_utc": now,
                }
            )
            conn.execute(
                """
                UPDATE recipes
                SET state = 'REVOKED',
                    invalidation_reasons_json = ?,
                    lineage_json = ?,
                    updated_utc = ?
                WHERE recipe_id = ?
                """,
                (_canon_json(reasons), _canon_json(lineage), now, recipe_id),
            )
            updated = conn.execute(
                "SELECT * FROM recipes WHERE recipe_id = ?",
                (recipe_id,),
            ).fetchone()

        rec = _row_to_record(updated)
        rec["ok"] = True
        return rec

    def record_component_update(
        self,
        node_id: str,
        new_digest_sha256: str,
        new_version: str | None = None,
        reason: str = "component_digest_changed",
        *,
        now_utc: float | None = None,
    ) -> dict[str, Any]:
        """Persist current component digest and invalidate all non-revoked recipes with a differing digest."""
        _require_node_id(node_id, "node_id")
        _require_hex64(new_digest_sha256, "new_digest_sha256")
        if new_version is not None:
            _require_non_empty_str(new_version, "new_version")
        _require_non_empty_str(reason, "reason")
        now = time.time() if now_utc is None else float(now_utc)

        invalidated: list[str] = []
        with self._tx() as conn:
            conn.execute(
                """
                INSERT INTO component_registry(
                    node_id, current_digest_sha256, current_version, updated_utc
                ) VALUES (?, ?, ?, ?)
                ON CONFLICT(node_id) DO UPDATE SET
                    current_digest_sha256 = excluded.current_digest_sha256,
                    current_version = CASE
                        WHEN excluded.current_version IS NOT NULL THEN excluded.current_version
                        WHEN component_registry.current_digest_sha256 = excluded.current_digest_sha256
                            THEN component_registry.current_version
                        ELSE NULL
                    END,
                    updated_utc = excluded.updated_utc
                """,
                (node_id, new_digest_sha256, new_version, now),
            )
            rows = conn.execute(
                """
                SELECT r.recipe_id, r.state, r.invalidation_reasons_json,
                       c.digest_sha256 AS old_digest, c.version AS old_version
                FROM recipe_components AS c
                JOIN recipes AS r ON r.recipe_id = c.recipe_id
                WHERE c.node_id = ?
                ORDER BY r.recipe_id
                """,
                (node_id,),
            ).fetchall()

            for row in rows:
                if row["state"] == "REVOKED":
                    continue
                if row["old_digest"] == new_digest_sha256:
                    continue
                reasons = json.loads(row["invalidation_reasons_json"])
                entry: dict[str, Any] = {
                    "node_id": node_id,
                    "old_digest": row["old_digest"],
                    "new_digest": new_digest_sha256,
                    "reason": reason,
                    "ts_utc": now,
                }
                if new_version is not None:
                    entry["old_version"] = row["old_version"]
                    entry["new_version"] = new_version
                reasons.append(entry)
                conn.execute(
                    """
                    UPDATE recipes
                    SET state = 'NEEDS_REQUALIFICATION',
                        invalidation_reasons_json = ?,
                        updated_utc = ?
                    WHERE recipe_id = ?
                    """,
                    (_canon_json(reasons), now, row["recipe_id"]),
                )
                invalidated.append(row["recipe_id"])

        return {"ok": True, "invalidated": invalidated, "count": len(invalidated)}

    def record_regime_change(
        self,
        new_policy_epoch: str | None = None,
        new_hardware_regime: str | None = None,
        reason: str = "regime_changed",
        *,
        now_utc: float | None = None,
    ) -> dict[str, Any]:
        """Persist active regime and invalidate every non-revoked recipe whose epoch or hardware differs."""
        if new_policy_epoch is None and new_hardware_regime is None:
            raise ValueError("at least one of new_policy_epoch or new_hardware_regime must be provided")
        if new_policy_epoch is not None:
            _require_non_empty_str(new_policy_epoch, "new_policy_epoch")
        if new_hardware_regime is not None:
            _require_non_empty_str(new_hardware_regime, "new_hardware_regime")
        _require_non_empty_str(reason, "reason")
        now = time.time() if now_utc is None else float(now_utc)

        invalidated: list[str] = []
        with self._tx() as conn:
            if new_policy_epoch is not None:
                conn.execute(
                    """
                    INSERT INTO regime_state(key, value, updated_utc)
                    VALUES ('policy_epoch', ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                        value = excluded.value,
                        updated_utc = excluded.updated_utc
                    """,
                    (new_policy_epoch, now),
                )
            if new_hardware_regime is not None:
                conn.execute(
                    """
                    INSERT INTO regime_state(key, value, updated_utc)
                    VALUES ('hardware_regime', ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                        value = excluded.value,
                        updated_utc = excluded.updated_utc
                    """,
                    (new_hardware_regime, now),
                )

            rows = conn.execute(
                """
                SELECT recipe_id, state, policy_epoch, hardware_regime, invalidation_reasons_json
                FROM recipes
                WHERE state != 'REVOKED'
                ORDER BY recipe_id
                """
            ).fetchall()

            for row in rows:
                policy_mismatch = (
                    new_policy_epoch is not None and row["policy_epoch"] != new_policy_epoch
                )
                hardware_mismatch = (
                    new_hardware_regime is not None
                    and row["hardware_regime"] != new_hardware_regime
                )
                if not (policy_mismatch or hardware_mismatch):
                    continue
                reasons = json.loads(row["invalidation_reasons_json"])
                entry: dict[str, Any] = {
                    "reason": reason,
                    "ts_utc": now,
                }
                if policy_mismatch:
                    entry["old_policy_epoch"] = row["policy_epoch"]
                    entry["new_policy_epoch"] = new_policy_epoch
                if hardware_mismatch:
                    entry["old_hardware_regime"] = row["hardware_regime"]
                    entry["new_hardware_regime"] = new_hardware_regime
                reasons.append(entry)
                conn.execute(
                    """
                    UPDATE recipes
                    SET state = 'NEEDS_REQUALIFICATION',
                        invalidation_reasons_json = ?,
                        updated_utc = ?
                    WHERE recipe_id = ?
                    """,
                    (_canon_json(reasons), now, row["recipe_id"]),
                )
                invalidated.append(row["recipe_id"])

        return {"ok": True, "invalidated": invalidated, "count": len(invalidated)}

    def assert_executable(self, recipe_id: str) -> dict[str, Any]:
        """Fail-closed execution guard: raises StaleRecipeError unless recipe is validly qualified."""
        _require_non_empty_str(recipe_id, "recipe_id")
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM recipes WHERE recipe_id = ?",
                (recipe_id,),
            ).fetchone()

            if row is None:
                raise RecipeNotFoundError(f"recipe not found: {recipe_id!r}")

            state = row["state"]
            reasons = json.loads(row["invalidation_reasons_json"])
            if state != "QUALIFIED_SCOPED":
                raise StaleRecipeError(
                    f"recipe {recipe_id!r} is not executable (state={state})",
                    recipe_id=recipe_id,
                    state=state,
                    invalidation_reasons=reasons,
                )

            stored_fp = row["qualification_fingerprint"]
            qualified_fp = row["qualified_fingerprint"]
            if not qualified_fp or qualified_fp != stored_fp:
                raise StaleRecipeError(
                    f"recipe {recipe_id!r} qualified_fingerprint mismatch "
                    f"(qualified={qualified_fp!r}, current={stored_fp!r})",
                    recipe_id=recipe_id,
                    state=state,
                    invalidation_reasons=reasons,
                )

            try:
                graph = RecipeGraph.from_dict(json.loads(row["graph_json"]))
            except Exception as exc:
                raise StaleRecipeError(
                    f"recipe {recipe_id!r} stored graph failed integrity validation: {exc}",
                    recipe_id=recipe_id,
                    state=state,
                    invalidation_reasons=reasons,
                ) from exc

            if graph.qualification_fingerprint != stored_fp:
                raise StaleRecipeError(
                    f"recipe {recipe_id!r} stored graph fingerprint mismatch "
                    f"(recomputed={graph.qualification_fingerprint!r}, stored={stored_fp!r})",
                    recipe_id=recipe_id,
                    state=state,
                    invalidation_reasons=reasons,
                )

            stale_reasons = self._check_graph_against_current_state(conn, graph)
            if stale_reasons:
                raise StaleRecipeError(
                    f"recipe {recipe_id!r} is stale against current component_registry or regime_state",
                    recipe_id=recipe_id,
                    state=state,
                    invalidation_reasons=stale_reasons,
                )
        finally:
            conn.close()

        return {
            "ok": True,
            "executable": True,
            "recipe_id": row["recipe_id"],
            "state": state,
            "qualification_fingerprint": stored_fp,
            "qualified_fingerprint": qualified_fp,
            "verifier_id": row["verifier_id"],
            "receipt_sha256": row["receipt_sha256"],
            "scope": row["scope"],
        }

    def requalify(
        self,
        recipe_id: str,
        updated_graph: RecipeGraph,
        verifier_id: str,
        receipt_sha256: str,
        scope: str,
        *,
        now_utc: float | None = None,
    ) -> dict[str, Any]:
        """Re-register updated_graph and transition back to QUALIFIED_SCOPED with lineage."""
        _require_non_empty_str(recipe_id, "recipe_id")
        if not isinstance(updated_graph, RecipeGraph):
            raise ValueError("updated_graph must be a RecipeGraph instance")
        if updated_graph.recipe_id != recipe_id:
            raise ValueError(
                f"updated_graph.recipe_id ({updated_graph.recipe_id!r}) must match recipe_id ({recipe_id!r})"
            )
        _require_non_empty_str(verifier_id, "verifier_id")
        _require_hex64(receipt_sha256, "receipt_sha256")
        _require_non_empty_str(scope, "scope")
        now = time.time() if now_utc is None else float(now_utc)

        graph_json = _canon_json(updated_graph.to_dict())
        new_fp = updated_graph.qualification_fingerprint

        with self._tx() as conn:
            row = conn.execute(
                "SELECT * FROM recipes WHERE recipe_id = ?",
                (recipe_id,),
            ).fetchone()
            if row is None:
                raise RecipeNotFoundError(f"recipe not found: {recipe_id!r}")

            old_state = row["state"]
            prev_fp = row["qualification_fingerprint"]
            existing_reasons = json.loads(row["invalidation_reasons_json"])

            if old_state in ("REVOKED", "NEEDS_REQUALIFICATION") and new_fp == prev_fp:
                raise StaleRecipeError(
                    f"cannot requalify {old_state} recipe {recipe_id!r} with an unchanged graph fingerprint",
                    recipe_id=recipe_id,
                    state=old_state,
                    invalidation_reasons=existing_reasons,
                )

            stale_reasons = self._check_graph_against_current_state(conn, updated_graph, now_utc=now)
            if stale_reasons:
                raise StaleRecipeError(
                    f"updated_graph for recipe {recipe_id!r} references superseded components or regime",
                    recipe_id=recipe_id,
                    state=old_state,
                    invalidation_reasons=stale_reasons,
                )

            event_name = "requalified_from_revoked" if old_state == "REVOKED" else "requalified"
            lineage = json.loads(row["lineage_json"])
            lineage.append(
                {
                    "event": event_name,
                    "previous_state": old_state,
                    "qualification_fingerprint": new_fp,
                    "previous_qualification_fingerprint": prev_fp,
                    "verifier_id": verifier_id,
                    "receipt_sha256": receipt_sha256,
                    "scope": scope,
                    "ts_utc": now,
                }
            )
            conn.execute(
                """
                UPDATE recipes
                SET template_id = ?,
                    policy_epoch = ?,
                    hardware_regime = ?,
                    graph_json = ?,
                    qualification_fingerprint = ?,
                    qualified_fingerprint = ?,
                    previous_qualification_fingerprint = ?,
                    state = 'QUALIFIED_SCOPED',
                    verifier_id = ?,
                    receipt_sha256 = ?,
                    scope = ?,
                    invalidation_reasons_json = '[]',
                    lineage_json = ?,
                    qualified_utc = ?,
                    updated_utc = ?
                WHERE recipe_id = ?
                """,
                (
                    updated_graph.template_id,
                    updated_graph.policy_epoch,
                    updated_graph.hardware_regime,
                    graph_json,
                    new_fp,
                    new_fp,
                    prev_fp,
                    verifier_id,
                    receipt_sha256,
                    scope,
                    _canon_json(lineage),
                    now,
                    now,
                    recipe_id,
                ),
            )
            self._replace_components(conn, updated_graph)
            updated = conn.execute(
                "SELECT * FROM recipes WHERE recipe_id = ?",
                (recipe_id,),
            ).fetchone()

        rec = _row_to_record(updated)
        rec["ok"] = True
        return rec

    def get_recipe(self, recipe_id: str) -> dict[str, Any]:
        """Fetch the durable registry record for recipe_id."""
        _require_non_empty_str(recipe_id, "recipe_id")
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM recipes WHERE recipe_id = ?",
                (recipe_id,),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            raise RecipeNotFoundError(f"recipe not found: {recipe_id!r}")
        rec = _row_to_record(row)
        rec["ok"] = True
        return rec

    def get_graph(self, recipe_id: str) -> RecipeGraph:
        """Deserialize and return the stored RecipeGraph for recipe_id."""
        rec = self.get_recipe(recipe_id)
        return RecipeGraph.from_dict(rec["graph"])

    def list_recipes(self) -> dict[str, Any]:
        """Return all registered recipes ordered by recipe_id plus stale_count."""
        conn = self._connect()
        try:
            rows = conn.execute("SELECT * FROM recipes ORDER BY recipe_id").fetchall()
            recipes = [_row_to_record(row) for row in rows]
            stale_count = 0
            for r in recipes:
                if r["state"] == "NEEDS_REQUALIFICATION":
                    stale_count += 1
                elif r["state"] == "QUALIFIED_SCOPED":
                    if r["qualified_fingerprint"] != r["qualification_fingerprint"]:
                        stale_count += 1
                    else:
                        try:
                            g = RecipeGraph.from_dict(r["graph"])
                            if g.qualification_fingerprint != r["qualification_fingerprint"] or (
                                self._check_graph_against_current_state(conn, g)
                            ):
                                stale_count += 1
                        except Exception:
                            stale_count += 1
        finally:
            conn.close()

        return {"ok": True, "recipes": recipes, "stale_count": stale_count}


__all__ = [
    "HANDSFREE_LEVEL",
    "DATA_CLASS_MAX",
    "DEFAULT_DB_FILENAME",
    "DEFAULT_BUSY_TIMEOUT_MS",
    "VALID_NODE_KINDS",
    "VALID_LOCKS",
    "VALID_RECIPE_STATES",
    "LOCKED_PROHIBITED_KINDS",
    "RecipeGraphError",
    "LockedPositionViolation",
    "CyclicGraphError",
    "StaleRecipeError",
    "RecipeNotFoundError",
    "ComponentNode",
    "RecipeGraph",
    "RecipeGraphRegistry",
    "assert_local_sqlite_path",
    "diff_recipes",
]
