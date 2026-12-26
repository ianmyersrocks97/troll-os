"""Local P0 contacts and private workout log in SQLite WAL.

Wave 4 (W4-7):
- HANDSFREE_LEVEL = "H0"
- DATA_CLASS_MAX = "P0" (strictly local per-profile; never leaves this device)
- NETWORK_ALLOWED = False (zero network imports)
- HISTORICAL_SCORES_UNTOUCHED = True (NEVER reads/writes D:\\Repos\\coach-app or historical scores)
"""
from __future__ import annotations

import re
import sqlite3
import time
from contextlib import contextmanager, nullcontext
from datetime import date
from pathlib import Path
from typing import Any, Callable

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"
NETWORK_ALLOWED = False
HISTORICAL_SCORES_UNTOUCHED = True

_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,96}$")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CTRL_STRICT_RE = re.compile(r"[\x00-\x1f\x7f]")
_CTRL_NOTES_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS contacts (
    profile        TEXT NOT NULL,
    contact_id     TEXT NOT NULL,
    display_name   TEXT NOT NULL,
    email          TEXT NOT NULL DEFAULT '',
    phone          TEXT NOT NULL DEFAULT '',
    org            TEXT NOT NULL DEFAULT '',
    notes          TEXT NOT NULL DEFAULT '',
    follow_up_date TEXT,
    created_at     REAL NOT NULL,
    updated_at     REAL NOT NULL,
    PRIMARY KEY (profile, contact_id)
);

CREATE TABLE IF NOT EXISTS workout_logs (
    profile     TEXT NOT NULL,
    entry_id    TEXT NOT NULL,
    logged_date TEXT NOT NULL,
    movement    TEXT NOT NULL,
    reps        INTEGER NOT NULL DEFAULT 0 CHECK (reps >= 0),
    sets        INTEGER NOT NULL DEFAULT 0 CHECK (sets >= 0),
    duration_s  REAL,
    notes       TEXT NOT NULL DEFAULT '',
    created_at  REAL NOT NULL,
    PRIMARY KEY (profile, entry_id)
);
"""


def _check_safe_sqlite_path(path: Path) -> None:
    from scaffold.v4_governance.sqlite_ledger import assert_local_sqlite_path
    from scaffold.v4_governance.trust_ladder import _is_link

    for ancestor in (path, *path.parents):
        if ancestor.is_symlink() or (ancestor.exists() and _is_link(ancestor)):
            raise ValueError(f"refusing symlink or junction path: {ancestor}")
    assert_local_sqlite_path(path)
    for suffix in ("-wal", "-shm"):
        side = Path(f"{path}{suffix}")
        if side.is_symlink() or (side.exists() and _is_link(side)):
            raise ValueError(f"refusing symlink or junction sidecar: {side}")


def _clean_id(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _ID_RE.fullmatch(value):
        raise ValueError(f"{field} must be 1-96 safe ASCII characters")
    return value


def _clean_text(value: Any, field: str, *, max_len: int = 160, allow_empty: bool = False, multiline: bool = False) -> str:
    if value is None and allow_empty:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError(f"{field} contains invalid UTF-8") from exc
    rx = _CTRL_NOTES_RE if multiline else _CTRL_STRICT_RE
    if rx.search(value):
        raise ValueError(f"{field} contains forbidden control characters")
    cleaned = value.strip()
    if not allow_empty and not cleaned:
        raise ValueError(f"{field} must not be empty")
    if len(cleaned) > max_len:
        raise ValueError(f"{field} exceeds {max_len} characters")
    return cleaned


def _clean_date(value: Any, field: str, *, allow_none: bool = False) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        if allow_none:
            return None
        raise ValueError(f"{field} is required (YYYY-MM-DD)")
    if not isinstance(value, str) or not _ISO_DATE_RE.fullmatch(value.strip()):
        raise ValueError(f"{field} must be YYYY-MM-DD")
    cleaned = value.strip()
    try:
        date.fromisoformat(cleaned)
    except ValueError as exc:
        raise ValueError(f"{field} is not a valid calendar date: {cleaned}") from exc
    return cleaned


def _clean_nonneg_int(value: Any, field: str, *, max_val: int = 100_000) -> int:
    if type(value) is not int or not 0 <= value <= max_val:
        raise ValueError(f"{field} must be an integer in [0, {max_val}]")
    return value


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class LocalPersonalOpsStore:
    """Strictly local P0 SQLite WAL store for contacts and private workout entries."""

    def __init__(self, path: str | Path, *, clock: Callable[[], float] = time.time):
        raw_path = Path(path)
        _check_safe_sqlite_path(raw_path)
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        _check_safe_sqlite_path(raw_path)
        self.path = raw_path
        self._clock = clock
        init_conn = sqlite3.connect(str(self.path), timeout=10, isolation_level=None)
        try:
            mode = init_conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]
            if str(mode).lower() != "wal":
                raise RuntimeError(f"WAL mode unavailable on {self.path} (got {mode!r})")
            init_conn.executescript(_SCHEMA)
        finally:
            init_conn.close()

    @contextmanager
    def _tx(self, guard, *, write: bool = True):
        """PlayStore lock discipline: readers release DB before taking server-wide profile guard."""
        _check_safe_sqlite_path(self.path)
        conn = sqlite3.connect(str(self.path), timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.create_function(
            "uni_fold",
            1,
            lambda s: s.casefold() if isinstance(s, str) else "",
        )
        try:
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield conn
                if not write:
                    conn.execute("COMMIT")
                with guard:
                    if write:
                        conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

    # ---- Contacts (P0 local CRM) -----------------------------------------------------------
    def upsert_contact(
        self,
        profile: str,
        *,
        contact_id: Any,
        display_name: Any,
        email: Any = "",
        phone: Any = "",
        org: Any = "",
        notes: Any = "",
        follow_up_date: Any = None,
        guard=nullcontext(),
    ) -> dict[str, Any]:
        cid = _clean_id(contact_id, "contact_id")
        name = _clean_text(display_name, "display_name", max_len=120)
        em = _clean_text(email, "email", max_len=160, allow_empty=True)
        ph = _clean_text(phone, "phone", max_len=40, allow_empty=True)
        og = _clean_text(org, "org", max_len=120, allow_empty=True)
        nt = _clean_text(notes, "notes", max_len=1000, allow_empty=True, multiline=True)
        fud = _clean_date(follow_up_date, "follow_up_date", allow_none=True)
        now = self._clock()
        with self._tx(guard) as conn:
            conn.execute(
                "INSERT INTO contacts ("
                "profile, contact_id, display_name, email, phone, org, notes, follow_up_date, created_at, updated_at"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(profile, contact_id) DO UPDATE SET "
                "display_name=excluded.display_name, email=excluded.email, phone=excluded.phone, "
                "org=excluded.org, notes=excluded.notes, follow_up_date=excluded.follow_up_date, "
                "updated_at=excluded.updated_at",
                (profile, cid, name, em, ph, og, nt, fud, now, now),
            )
            row = conn.execute(
                "SELECT contact_id, display_name, email, phone, org, notes, follow_up_date, created_at, updated_at "
                "FROM contacts WHERE profile=? AND contact_id=?",
                (profile, cid),
            ).fetchone()
        return {"data_class": DATA_CLASS_MAX, "contact": dict(row)}

    def list_contacts(
        self,
        profile: str,
        *,
        q: str | None = None,
        due_before: str | None = None,
        limit: int = 200,
        guard=nullcontext(),
    ) -> list[dict[str, Any]]:
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("limit must be an integer in [1, 1000]")
        clauses = ["profile=?"]
        params: list[Any] = [profile]
        if q is not None and q.strip():
            folded = _escape_like(_clean_text(q, "q", max_len=80).casefold())
            term = f"%{folded}%"
            clauses.append(
                "(uni_fold(display_name) LIKE ? ESCAPE '\\' "
                "OR uni_fold(email) LIKE ? ESCAPE '\\' "
                "OR uni_fold(org) LIKE ? ESCAPE '\\')"
            )
            params.extend([term, term, term])
        if due_before is not None and due_before.strip():
            clauses.append("follow_up_date IS NOT NULL AND follow_up_date <= ?")
            params.append(_clean_date(due_before, "due_before"))
        params.append(limit)
        sql = (
            "SELECT contact_id, display_name, email, phone, org, notes, follow_up_date, created_at, updated_at "
            f"FROM contacts WHERE {' AND '.join(clauses)} ORDER BY display_name ASC, contact_id ASC LIMIT ?"
        )
        with self._tx(guard, write=False) as conn:
            return [dict(r) for r in conn.execute(sql, params)]

    def delete_contact(self, profile: str, contact_id: Any, *, guard=nullcontext()) -> bool:
        cid = _clean_id(contact_id, "contact_id")
        with self._tx(guard) as conn:
            cur = conn.execute("DELETE FROM contacts WHERE profile=? AND contact_id=?", (profile, cid))
            return cur.rowcount == 1

    def count_contacts_due_before(self, profile: str, due_before: str, *, guard=nullcontext()) -> int:
        cutoff = _clean_date(due_before, "due_before")
        with self._tx(guard, write=False) as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM contacts WHERE profile=? AND follow_up_date IS NOT NULL AND follow_up_date <= ?",
                (profile, cutoff),
            ).fetchone()
            return int(row[0])

    # ---- Private Workout Log (P0 local; historical scores untouched) -----------------------
    def log_workout(
        self,
        profile: str,
        *,
        entry_id: Any,
        logged_date: Any,
        movement: Any,
        reps: Any = 0,
        sets: Any = 0,
        duration_s: Any = None,
        notes: Any = "",
        guard=nullcontext(),
    ) -> dict[str, Any]:
        eid = _clean_id(entry_id, "entry_id")
        ldate = _clean_date(logged_date, "logged_date")
        mov = _clean_text(movement, "movement", max_len=80)
        reps_i = _clean_nonneg_int(reps, "reps")
        sets_i = _clean_nonneg_int(sets, "sets", max_val=1000)
        dur: float | None = None
        if duration_s is not None:
            if isinstance(duration_s, bool) or not isinstance(duration_s, (int, float)):
                raise ValueError("duration_s must be a positive number or null")
            dur = float(duration_s)
            if not (dur == dur and 0.0 < dur <= 86_400.0):
                raise ValueError("duration_s must be finite in (0, 86400]")
        nt = _clean_text(notes, "notes", max_len=500, allow_empty=True, multiline=True)
        now = self._clock()
        with self._tx(guard) as conn:
            existing = conn.execute(
                "SELECT entry_id, logged_date, movement, reps, sets, duration_s, notes, created_at "
                "FROM workout_logs WHERE profile=? AND entry_id=?",
                (profile, eid),
            ).fetchone()
            if existing is not None:
                return {"data_class": DATA_CLASS_MAX, "saved": False, "entry": dict(existing)}
            conn.execute(
                "INSERT INTO workout_logs ("
                "profile, entry_id, logged_date, movement, reps, sets, duration_s, notes, created_at"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (profile, eid, ldate, mov, reps_i, sets_i, dur, nt, now),
            )
        return {
            "data_class": DATA_CLASS_MAX,
            "saved": True,
            "entry": {
                "entry_id": eid,
                "logged_date": ldate,
                "movement": mov,
                "reps": reps_i,
                "sets": sets_i,
                "duration_s": dur,
                "notes": nt,
                "created_at": now,
            },
        }

    def list_workouts(self, profile: str, *, limit: int = 200, guard=nullcontext()) -> list[dict[str, Any]]:
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("limit must be an integer in [1, 1000]")
        with self._tx(guard, write=False) as conn:
            return [
                dict(r)
                for r in conn.execute(
                    "SELECT entry_id, logged_date, movement, reps, sets, duration_s, notes, created_at "
                    "FROM workout_logs WHERE profile=? ORDER BY logged_date DESC, entry_id ASC LIMIT ?",
                    (profile, limit),
                )
            ]

    def delete_workout(self, profile: str, entry_id: Any, *, guard=nullcontext()) -> bool:
        eid = _clean_id(entry_id, "entry_id")
        with self._tx(guard) as conn:
            cur = conn.execute("DELETE FROM workout_logs WHERE profile=? AND entry_id=?", (profile, eid))
            return cur.rowcount == 1

    def summary_counts(self, profile: str, *, guard=nullcontext()) -> dict[str, int]:
        with self._tx(guard, write=False) as conn:
            contacts_n = int(conn.execute("SELECT COUNT(*) FROM contacts WHERE profile=?", (profile,)).fetchone()[0])
            workouts_n = int(conn.execute("SELECT COUNT(*) FROM workout_logs WHERE profile=?", (profile,)).fetchone()[0])
        return {"contacts": contacts_n, "workouts": workouts_n}

    def export_profile(self, profile: str, *, guard=nullcontext()) -> dict[str, Any]:
        with self._tx(guard, write=False) as conn:
            contacts = [
                dict(r)
                for r in conn.execute(
                    "SELECT contact_id, display_name, email, phone, org, notes, follow_up_date, created_at, updated_at "
                    "FROM contacts WHERE profile=? ORDER BY display_name ASC, contact_id ASC",
                    (profile,),
                )
            ]
            workouts = [
                dict(r)
                for r in conn.execute(
                    "SELECT entry_id, logged_date, movement, reps, sets, duration_s, notes, created_at "
                    "FROM workout_logs WHERE profile=? ORDER BY logged_date DESC, entry_id ASC",
                    (profile,),
                )
            ]
        return {
            "data_class": DATA_CLASS_MAX,
            "historical_scores_untouched": HISTORICAL_SCORES_UNTOUCHED,
            "contacts": contacts,
            "workouts": workouts,
        }

    def forget_profile(self, profile: str, *, guard=nullcontext()) -> None:
        with self._tx(guard) as conn:
            for table in ("contacts", "workout_logs"):
                conn.execute(f"DELETE FROM {table} WHERE profile=?", (profile,))
