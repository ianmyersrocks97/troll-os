"""Spec v4 §7.2 interactive 12-act onboarding, pack, and edition persistence (T06, AX13, T55).

Pure stdlib SQLite/JSON local store:
- SQLite WAL + synchronous=FULL + BEGIN IMMEDIATE write serialization.
- Theme-neutral canonical act IDs and slot IDs (packs are cosmetic display titles only).
- Charter M3 user-actor gate on every mutation and fail-closed Guest Mode refusal.
- T55 edition switching preserves 100% of completed acts and preferences (records_deleted == 0).
- Zero network calls, zero paid spend, zero third-party runtime dependencies.
"""
from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import time
import unicodedata
from pathlib import Path
from typing import Any

from . import UnsafePathError, _is_link, check_path_text
from .pack_and_slots import load_slots_and_packs, resolve_slot_title

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"

_SLOTS_CATALOG = load_slots_and_packs()
VALID_PACKS: tuple[str, ...] = tuple(_SLOTS_CATALOG["packs"])
VALID_EDITIONS = ("edition.butler", "edition.genie", "edition.pantheon")

DEFAULT_PACK = "plain"
DEFAULT_EDITION = "edition.butler"
DEFAULT_BUSY_TIMEOUT_MS = 30_000

MAX_PREFERENCE_KEYS = 32
MAX_PREFERENCE_KEY_LEN = 128
MAX_PREFERENCES_BYTES = 16 * 1024  # 16 KiB serialized JSON cap

_OPTIONAL_SLOTS_YAML = Path(__file__).resolve().parents[1] / "config" / "pantheon_slots.yaml"
_SLOT_ID_LINE_RE = re.compile(r"^\s*-\s*id\s*:\s*([A-Z]\d{2})\s*$")
_PLAIN_NAME_LINE_RE = re.compile(r"^\s*plain_name\s*:\s*(.+?)\s*$")


def _load_optional_slot_plain_names(yaml_path: Path | None = None) -> dict[str, str]:
    """Safely read plain slot names from pantheon_slots.yaml if present (stdlib only)."""
    target = _OPTIONAL_SLOTS_YAML if yaml_path is None else Path(yaml_path)
    try:
        if not target.is_file() or target.stat().st_size > 512 * 1024:
            return {}
        text = target.read_text(encoding="utf-8")
    except OSError:
        return {}

    names: dict[str, str] = {}
    current_id: str | None = None
    for line in text.splitlines():
        m_id = _SLOT_ID_LINE_RE.match(line)
        if m_id:
            current_id = m_id.group(1)
            continue
        if current_id is not None:
            m_plain = _PLAIN_NAME_LINE_RE.match(line)
            if m_plain:
                val = m_plain.group(1).strip().strip("'\"")
                if val:
                    names[current_id] = val
                current_id = None
    return names


_NON_SLOT_ACT_TITLES: dict[str, dict[str, str]] = {
    "first_quest": {
        "plain": "First task",
        "greek": "First Quest",
        "starship": "First Mission",
    },
    "nightfall": {
        "plain": "Nightfall",
        "greek": "Nightfall",
        "starship": "Night Watch",
    },
}

_ACT_SPECS: tuple[tuple[int, str, list[str], str], ...] = (
    (1, "intro", [], "Choose your look, voice, and edition before starting the guided tour."),
    (2, "slot:position:S01", ["slot:position:S01"], "Meet the lead position that takes requests and decides who does what."),
    (3, "slot:place:P11", ["slot:place:P11"], "See how pending permission prompts show who, what, and why before anything runs."),
    (4, "slot:position:S07+slot:place:P12", ["slot:position:S07", "slot:place:P12"], "Set memory, disk, and protected-app limits so local work stays within budget."),
    (5, "slot:place:P02", ["slot:place:P02"], "Track running, paused, waiting, and finished jobs on a timeline with instant Stop."),
    (6, "slot:place:P03", ["slot:place:P03"], "Ask side questions and receive sourced answers without stopping the main job."),
    (7, "slot:place:P05", ["slot:place:P05"], "Inspect stored facts, past jobs, and evidence, and choose what to keep, fix, or forget."),
    (8, "slot:place:P07", ["slot:place:P07"], "Review recently removed items and their retention window so discarded work can be restored."),
    (9, "slot:place:P13", ["slot:place:P13"], "Configure overnight background learning hours, review progress, and open past reports."),
    (10, "first_quest", [], "Complete one small local end-to-end job and inspect the checked result."),
    (11, "slot:place:P10", ["slot:place:P10"], "Audit every granted permission by holder, scope, and date, and narrow or revoke access."),
    (12, "nightfall", [], "Finish onboarding, confirm quiet hours, and preview how the morning report summarizes activity."),
)


def _resolve_act_pack_titles(
    act_id: str,
    slot_ids: list[str],
    catalog: dict[str, Any],
) -> dict[str, str]:
    packs: tuple[str, ...] = tuple(catalog["packs"])
    if slot_ids:
        titles: dict[str, str] = {}
        for pack in packs:
            parts: list[str] = []
            for sid in slot_ids:
                label = resolve_slot_title(sid, pack=pack, catalog=catalog)
                if not parts or parts[-1] != label:
                    parts.append(label)
            titles[pack] = " & ".join(parts)
        return titles

    if act_id == "intro":
        titles = {}
        for pack in packs:
            home_title = resolve_slot_title("slot:place:P01", pack=pack, catalog=catalog)
            if pack == "plain":
                titles[pack] = "Welcome"
            elif pack == "greek":
                titles[pack] = f"Arrival at {home_title}"
            elif pack == "starship":
                titles[pack] = f"Welcome Aboard {home_title}"
            else:
                titles[pack] = f"Welcome to {home_title}"
        return titles

    non_slot = _NON_SLOT_ACT_TITLES[act_id]
    plain_default = non_slot["plain"]
    return {pack: non_slot.get(pack, plain_default) for pack in packs}


def _build_twelve_acts(catalog: dict[str, Any] | None = None) -> tuple[dict[str, Any], ...]:
    cat = _SLOTS_CATALOG if catalog is None else catalog
    acts: list[dict[str, Any]] = []
    for index, act_id, slot_ids, summary in _ACT_SPECS:
        pack_titles = _resolve_act_pack_titles(act_id, slot_ids, cat)
        acts.append(
            {
                "index": index,
                "act_id": act_id,
                "slot_ids": list(slot_ids),
                "plain_title": pack_titles["plain"],
                "summary": summary,
                "pack_titles": pack_titles,
            }
        )
    return tuple(acts)


TWELVE_ACTS: tuple[dict[str, Any], ...] = _build_twelve_acts()
_ACT_ID_SET: frozenset[str] = frozenset(act["act_id"] for act in TWELVE_ACTS)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS onboarding_meta (
    id          INTEGER PRIMARY KEY CHECK (id = 1),
    pack        TEXT NOT NULL CHECK (length(pack) > 0),
    edition     TEXT NOT NULL CHECK (edition IN ('edition.butler', 'edition.genie', 'edition.pantheon')),
    updated_utc REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS onboarding_acts (
    act_id        TEXT PRIMARY KEY,
    completed_utc REAL NOT NULL,
    prefs_json    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS onboarding_preferences (
    key         TEXT PRIMARY KEY,
    value_json  TEXT NOT NULL,
    updated_utc REAL NOT NULL
);
"""


def _require_user(actor: str) -> None:
    """Charter M3: only the user actor may mutate onboarding state, pack, or edition."""
    if actor != "user":
        raise PermissionError("M3: user actor required")


def _validate_local_db_path(db_path: str | Path) -> Path:
    try:
        raw = os.fspath(db_path)
    except TypeError as exc:
        raise ValueError("db_path must be a local file path") from exc
    if not isinstance(raw, str) or not raw.strip() or "\x00" in raw:
        raise ValueError("db_path must be a non-empty local path without NUL bytes")
    checked = check_path_text(raw)
    path = Path(checked)
    for p in [path, *path.parents]:
        if p.exists() and _is_link(p):
            raise UnsafePathError(f"symlink/junction refused: {p}")
    if path.exists() and path.is_dir():
        raise ValueError(f"db_path points to a directory: {path}")
    parent = path.parent
    if str(parent):
        parent.mkdir(parents=True, exist_ok=True)
        for p in [parent, *parent.parents]:
            if p.exists() and _is_link(p):
                raise UnsafePathError(f"symlink/junction refused: {p}")
    if path.exists() and _is_link(path):
        raise UnsafePathError(f"symlink/junction refused: {path}")
    return path


def _has_control_chars(text: str) -> bool:
    return any(ord(ch) < 0x20 or ord(ch) == 0x7F or unicodedata.category(ch) == "Cc" for ch in text)


def _validate_preferences(preferences: dict[str, Any] | None) -> tuple[str, dict[str, str]]:
    if preferences is None:
        return "{}", {}
    if not isinstance(preferences, dict):
        raise ValueError("preferences must be a dict")
    if len(preferences) > MAX_PREFERENCE_KEYS:
        raise ValueError(f"preferences may contain at most {MAX_PREFERENCE_KEYS} keys")

    per_key_json: dict[str, str] = {}
    for k, v in preferences.items():
        if not isinstance(k, str) or not 0 < len(k) <= MAX_PREFERENCE_KEY_LEN:
            raise ValueError("preference keys must be non-empty strings up to 128 chars")
        if _has_control_chars(k):
            raise ValueError(f"preference key contains control characters: {k!r}")
        try:
            per_key_json[k] = json.dumps(v, sort_keys=True, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"preference {k!r} is not JSON-serializable: {exc}") from exc

    try:
        serialized = json.dumps(preferences, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"preferences are not JSON-serializable: {exc}") from exc

    if len(serialized.encode("utf-8")) > MAX_PREFERENCES_BYTES:
        raise ValueError(f"preferences exceed {MAX_PREFERENCES_BYTES} bytes serialized")
    return serialized, per_key_json


def _validate_timestamp(now_utc: float | None) -> float:
    if now_utc is None:
        return time.time()
    if isinstance(now_utc, bool) or not isinstance(now_utc, (int, float)):
        raise ValueError("now_utc must be a finite non-negative number")
    ts = float(now_utc)
    if not math.isfinite(ts) or ts < 0.0:
        raise ValueError("now_utc must be a finite non-negative number")
    return ts


class OnboardingStore:
    """Persistent SQLite store for Spec v4 §7.2 12-act onboarding, pack, and edition."""

    def __init__(self, db_path: str | Path, *, busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS) -> None:
        if isinstance(busy_timeout_ms, bool) or not isinstance(busy_timeout_ms, int) or busy_timeout_ms < 0:
            raise ValueError("busy_timeout_ms must be a non-negative integer")
        self.db_path = _validate_local_db_path(db_path)
        self.busy_timeout_ms = busy_timeout_ms
        self._init_schema()

    def close(self) -> None:
        """No-op hook for API compatibility; connections are scoped per transaction."""

    def __enter__(self) -> "OnboardingStore":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        self.close()
        return False

    @staticmethod
    def _require_user(actor: str) -> None:
        _require_user(actor)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=self.busy_timeout_ms / 1000.0,
            isolation_level=None,
        )
        conn.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
        conn.execute("PRAGMA synchronous=FULL")
        return conn

    def _init_schema(self) -> None:
        conn = self._connect()
        try:
            if str(conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]).lower() != "wal":
                raise RuntimeError(f"WAL unavailable on {self.db_path}")
            conn.executescript(_SCHEMA)
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    "INSERT OR IGNORE INTO onboarding_meta (id, pack, edition, updated_utc) "
                    "VALUES (1, ?, ?, ?)",
                    (DEFAULT_PACK, DEFAULT_EDITION, time.time()),
                )
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

    def _tx(self):
        store = self

        class _Tx:
            def __enter__(self_inner) -> sqlite3.Connection:
                self_inner.conn = store._connect()
                try:
                    self_inner.conn.execute("BEGIN IMMEDIATE")
                except BaseException:
                    self_inner.conn.close()
                    raise
                return self_inner.conn

            def __exit__(self_inner, exc_type: Any, exc: Any, tb: Any) -> bool:
                try:
                    if exc_type is None:
                        self_inner.conn.execute("COMMIT")
                    else:
                        self_inner.conn.execute("ROLLBACK")
                finally:
                    self_inner.conn.close()
                return False

        return _Tx()

    def _render_acts_from_conn(self, conn: sqlite3.Connection, pack: str) -> list[dict[str, Any]]:
        rows = conn.execute(
            "SELECT act_id, completed_utc FROM onboarding_acts"
        ).fetchall()
        completed_map: dict[str, float] = {str(r[0]): float(r[1]) for r in rows}
        rendered: list[dict[str, Any]] = []
        for act in TWELVE_ACTS:
            aid = act["act_id"]
            ts = completed_map.get(aid)
            rendered.append(
                {
                    "index": act["index"],
                    "act_id": aid,
                    "slot_ids": list(act["slot_ids"]),
                    "plain_title": act["plain_title"],
                    "display_title": act["pack_titles"][pack],
                    "summary": act["summary"],
                    "pack": pack,
                    "pack_titles": dict(act["pack_titles"]),
                    "completed": ts is not None,
                    "completed_utc": ts,
                }
            )
        return rendered

    def _status_from_conn(self, conn: sqlite3.Connection) -> dict[str, Any]:
        meta = conn.execute(
            "SELECT pack, edition FROM onboarding_meta WHERE id = 1"
        ).fetchone()
        if meta is None:
            raise RuntimeError("onboarding_meta row missing")
        pack, edition = str(meta[0]), str(meta[1])
        acts = self._render_acts_from_conn(conn, pack)
        completed_act_ids = [a["act_id"] for a in acts if a["completed"]]
        next_act_id = next((a["act_id"] for a in acts if not a["completed"]), None)
        pref_rows = conn.execute(
            "SELECT key, value_json FROM onboarding_preferences ORDER BY key"
        ).fetchall()
        preferences = {str(k): json.loads(v) for k, v in pref_rows}
        return {
            "pack": pack,
            "edition": edition,
            "completed_count": len(completed_act_ids),
            "total_acts": len(TWELVE_ACTS),
            "completed_act_ids": completed_act_ids,
            "next_act_id": next_act_id,
            "preferences": preferences,
            "acts": acts,
        }

    def list_acts(self, *, pack: str | None = None) -> list[dict[str, Any]]:
        """Render the 12 acts in canonical order 1..12 for the selected or stored pack."""
        if pack is not None and (not isinstance(pack, str) or pack not in VALID_PACKS):
            raise ValueError(f"invalid pack: {pack!r} (expected one of {VALID_PACKS})")
        conn = self._connect()
        try:
            conn.execute("BEGIN")
            try:
                if pack is None:
                    row = conn.execute(
                        "SELECT pack FROM onboarding_meta WHERE id = 1"
                    ).fetchone()
                    resolved_pack = str(row[0]) if row is not None else DEFAULT_PACK
                else:
                    resolved_pack = pack
                acts = self._render_acts_from_conn(conn, resolved_pack)
                conn.execute("COMMIT")
                return acts
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

    def status(self) -> dict[str, Any]:
        """Return full onboarding progress, active pack/edition, preferences, and rendered acts."""
        conn = self._connect()
        try:
            conn.execute("BEGIN")
            try:
                out = self._status_from_conn(conn)
                conn.execute("COMMIT")
                return out
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

    def complete_act(
        self,
        act_id: str,
        *,
        preferences: dict[str, Any] | None = None,
        actor: str = "user",
        guest_active: bool = False,
        now_utc: float | None = None,
    ) -> dict[str, Any]:
        """Record completion of a canonical act and atomically merge user preferences."""
        self._require_user(actor)
        if guest_active:
            raise PermissionError("guest_mode_onboarding_refused")
        if not isinstance(act_id, str) or act_id not in _ACT_ID_SET:
            raise ValueError(f"unknown act_id: {act_id!r}")
        ts = _validate_timestamp(now_utc)
        prefs_blob, per_key_json = _validate_preferences(preferences)

        with self._tx() as conn:
            conn.execute(
                "INSERT INTO onboarding_acts (act_id, completed_utc, prefs_json) "
                "VALUES (?, ?, ?) "
                "ON CONFLICT(act_id) DO UPDATE SET "
                "completed_utc = excluded.completed_utc, prefs_json = excluded.prefs_json",
                (act_id, ts, prefs_blob),
            )
            for k, v_json in per_key_json.items():
                conn.execute(
                    "INSERT INTO onboarding_preferences (key, value_json, updated_utc) "
                    "VALUES (?, ?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET "
                    "value_json = excluded.value_json, updated_utc = excluded.updated_utc",
                    (k, v_json, ts),
                )
            snap = self._status_from_conn(conn)
        snap["completed_act"] = act_id
        return snap

    def set_pack(self, pack: str, *, actor: str = "user") -> dict[str, Any]:
        """Switch cosmetic theme pack (zero changes to completed acts or preferences)."""
        self._require_user(actor)
        if not isinstance(pack, str) or pack not in VALID_PACKS:
            raise ValueError(f"invalid pack: {pack!r} (expected one of {VALID_PACKS})")
        with self._tx() as conn:
            conn.execute(
                "UPDATE onboarding_meta SET pack = ?, updated_utc = ? WHERE id = 1",
                (pack, time.time()),
            )
            return self._status_from_conn(conn)

    def set_edition(self, edition: str, *, actor: str = "user") -> dict[str, Any]:
        """T55: switch edition without deleting any completed acts or preferences."""
        self._require_user(actor)
        if not isinstance(edition, str) or edition not in VALID_EDITIONS:
            raise ValueError(f"invalid edition: {edition!r} (expected one of {VALID_EDITIONS})")
        with self._tx() as conn:
            conn.execute(
                "UPDATE onboarding_meta SET edition = ?, updated_utc = ? WHERE id = 1",
                (edition, time.time()),
            )
            snap = self._status_from_conn(conn)
        return {**snap, "records_deleted": 0}

    def reset_progress(self, *, actor: str = "user") -> dict[str, Any]:
        """Clear completed acts only; preserve preferences, pack, and edition."""
        self._require_user(actor)
        with self._tx() as conn:
            conn.execute("DELETE FROM onboarding_acts")
            return self._status_from_conn(conn)


__all__ = [
    "HANDSFREE_LEVEL",
    "DATA_CLASS_MAX",
    "VALID_PACKS",
    "VALID_EDITIONS",
    "TWELVE_ACTS",
    "OnboardingStore",
]
