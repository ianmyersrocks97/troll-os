"""Personal progress: what somebody played or worked through, how it went, and what that opened.

Owner ruling, 24 Dec 2026 (replaces "zero unlocks" of X51): unlocks come because progress was made, at the person's own
pace. XP and run times are for that person only. There are no tokens, nothing can be bought, and nothing is ever taken away.

- A run says how many pieces were tried and how many were right. XP is the right pieces times the level played.
- The next level of a skill opens after GOOD_RUNS good runs at the highest open one. Weak runs cost nothing.
- Anybody can rule out what they are not good at or do not like. Work never depends on a game: the plain view is always offered.
- Only counts, times and ids are kept, never what the work says.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
import time
import unicodedata
from contextlib import contextmanager, nullcontext
from datetime import date
from pathlib import Path
from typing import Any, Callable

GOOD_RUNS = 5
GOOD_SHARE = 0.8
MAX_LEVEL = 5
MAX_PIECES = 10_000
MAX_SECONDS = 24 * 3600
PIECE_KINDS = ("lantern", "bench", "arch", "tile", "tree_branch", "monument", "shelf", "stone")
PLAIN = {"id": "plain", "name": "No game, just the work"}
_ID = re.compile(r"[A-Za-z0-9._:-]{1,96}")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
MAX_LABEL_LEN = 120
_CATALOG = json.loads(Path(__file__).with_name("games.json").read_text("utf-8"))
NEEDS: dict[str, list[str]] = _CATALOG["needs"]
GAMES: dict[str, dict[str, Any]] = {g["id"]: g for g in _CATALOG["games"]}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(
  profile TEXT NOT NULL, run_id TEXT NOT NULL, game TEXT NOT NULL, skill TEXT NOT NULL, level INTEGER NOT NULL,
  tried INTEGER NOT NULL, correct INTEGER NOT NULL, seconds REAL, xp INTEGER NOT NULL, at REAL NOT NULL,
  PRIMARY KEY(profile, game, run_id));
CREATE TABLE IF NOT EXISTS levels(profile TEXT NOT NULL, skill TEXT NOT NULL, level INTEGER NOT NULL, PRIMARY KEY(profile, skill));
CREATE TABLE IF NOT EXISTS avoid(profile TEXT NOT NULL, need TEXT NOT NULL, PRIMARY KEY(profile, need));
CREATE TABLE IF NOT EXISTS world_pieces(
  profile TEXT NOT NULL, artifact_id TEXT NOT NULL, piece_kind TEXT NOT NULL,
  work_kind TEXT NOT NULL, created_at REAL NOT NULL,
  PRIMARY KEY(profile, artifact_id));
CREATE TABLE IF NOT EXISTS focus_sessions(
  profile TEXT NOT NULL, session_id TEXT NOT NULL, session_date TEXT NOT NULL,
  elapsed_seconds REAL NOT NULL, label TEXT NOT NULL DEFAULT '', recorded_at REAL NOT NULL,
  PRIMARY KEY(profile, session_id));
"""


def _id(value: Any, name: str) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError(f"{name} must be 1-96 safe characters")
    return value


def _int(value: Any, name: str, lo: int, hi: int) -> int:
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError(f"{name} must be a whole number from {lo} to {hi}")
    return value


def need_of(words: Any) -> str:
    """'Hand-eye coordination' -> 'hand_eye'. Unknown words are an error, so nobody believes something was ruled out that was not."""
    said = " ".join(words.lower().split()) if isinstance(words, str) else ""
    for need, other in NEEDS.items():
        if said in (need, need.replace("_", " "), *other):
            return need
    raise ValueError("choose from: " + ", ".join(NEEDS))


class PlayStore:
    def __init__(self, path: str | Path, *, clock: Callable[[], float] = time.time):
        self.path, self._clock = Path(path), clock
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._tx(nullcontext()) as c:
            for statement in _SCHEMA.split(";"):
                c.execute(statement)

    @contextmanager
    def _tx(self, guard, *, write: bool = True):
        """One transaction. `guard` refuses a request whose person has changed meanwhile. It is a server-wide lock, so it is
        held only for the commit of a write. A read lets go of the database first: a commit waits for readers, so a reader
        waiting for `guard` with the database open would block the very commit that holds it."""
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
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

    @staticmethod
    def _open(c: sqlite3.Connection, profile: str, skill: str) -> int:
        row = c.execute("SELECT level FROM levels WHERE profile=? AND skill=?", (profile, skill)).fetchone()
        return row["level"] if row else 1

    def record(self, profile: str, *, run_id: Any, game: Any, level: Any, tried: Any, correct: Any, seconds: Any = None,
               guard=nullcontext()) -> dict[str, Any]:
        """Save a finished run. The same run_id again changes nothing, so a page may safely resend."""
        _id(run_id, "run_id")
        if not isinstance(game, str) or game not in GAMES:
            raise ValueError("unknown game")
        _int(level, "level", 1, MAX_LEVEL)
        _int(tried, "tried", 1, MAX_PIECES)
        _int(correct, "correct", 0, tried)
        if seconds is not None and (type(seconds) not in (int, float) or not 0 < seconds <= MAX_SECONDS):
            raise ValueError("seconds must be more than 0 and at most a day, or left out")
        skill = GAMES[game]["skill"]
        with self._tx(guard) as c:
            was = self._open(c, profile, skill)
            old = c.execute("SELECT xp FROM runs WHERE profile=? AND game=? AND run_id=?", (profile, game, run_id)).fetchone()
            if old:
                return {"saved": False, "skill": skill, "xp": old["xp"], "level": was, "opened": None}
            if level > was:
                raise ValueError(f"level {level} of {skill} is not open yet")
            xp = correct * level
            c.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (profile, run_id, game, skill, level, tried, correct, seconds, xp, self._clock()))
            good = c.execute("SELECT COUNT(*) FROM runs WHERE profile=? AND skill=? AND level=? AND correct>=tried*?",
                             (profile, skill, was, GOOD_SHARE)).fetchone()[0]
            now = was + 1 if good >= GOOD_RUNS and was < MAX_LEVEL else was
            if now > was:
                c.execute("INSERT INTO levels VALUES(?,?,?) ON CONFLICT(profile,skill) DO UPDATE SET level=excluded.level",
                          (profile, skill, now))
        return {"saved": True, "skill": skill, "xp": xp, "level": now, "opened": now if now > was else None}

    def record_finished_work(
        self,
        profile: str,
        *,
        artifact_id: Any,
        piece_kind: Any,
        work_kind: Any = "work",
        guard=nullcontext(),
    ) -> dict[str, Any]:
        """Grant one permanent world piece per finished artifact_id.

        X51 compliant: idempotent by artifact_id, no multiplier, no interruption flag,
        no balance/currency, and nothing ever decreases. Leaving, returning, or cancelling
        work costs nothing.
        """
        aid = _id(artifact_id, "artifact_id")
        if not isinstance(piece_kind, str) or piece_kind not in PIECE_KINDS:
            raise ValueError("piece_kind must be one of: " + ", ".join(PIECE_KINDS))
        wk = _id(work_kind, "work_kind")
        with self._tx(guard) as c:
            old = c.execute(
                "SELECT artifact_id, piece_kind, work_kind, created_at FROM world_pieces WHERE profile=? AND artifact_id=?",
                (profile, aid),
            ).fetchone()
            if old:
                count = c.execute("SELECT COUNT(*) FROM world_pieces WHERE profile=?", (profile,)).fetchone()[0]
                return {"created": False, "piece": dict(old), "total_pieces": count}
            now = self._clock()
            c.execute(
                "INSERT INTO world_pieces VALUES(?,?,?,?,?)",
                (profile, aid, piece_kind, wk, now),
            )
            count = c.execute("SELECT COUNT(*) FROM world_pieces WHERE profile=?", (profile,)).fetchone()[0]
        return {
            "created": True,
            "piece": {"artifact_id": aid, "piece_kind": piece_kind, "work_kind": wk, "created_at": now},
            "total_pieces": count,
        }

    def record_focus_session(
        self,
        profile: str,
        *,
        session_id: Any,
        session_date: Any,
        elapsed_seconds: Any,
        label: Any = "",
        guard=nullcontext(),
    ) -> dict[str, Any]:
        """Save one plain dated focus-session elapsed entry (idempotent by session_id).

        Records only date, elapsed seconds, optional label, and timestamp.
        """
        sid = _id(session_id, "session_id")
        if not isinstance(session_date, str):
            raise ValueError("session_date must be YYYY-MM-DD")
        sdate = session_date.strip()
        if not _ISO_DATE.fullmatch(sdate):
            raise ValueError("session_date must be YYYY-MM-DD")
        try:
            parsed_date = date.fromisoformat(sdate)
        except ValueError as exc:
            raise ValueError(f"session_date is not a valid calendar date: {sdate}") from exc
        if not 2000 <= parsed_date.year <= 2100:
            raise ValueError("session_date year must be between 2000 and 2100")
        if type(elapsed_seconds) not in (int, float):
            raise ValueError("elapsed_seconds must be a finite number in (0, 86400]")
        try:
            dur = float(elapsed_seconds)
        except OverflowError:
            raise ValueError("elapsed_seconds must be a finite number in (0, 86400]") from None
        if not (math.isfinite(dur) and 0.0 < dur <= MAX_SECONDS):
            raise ValueError("elapsed_seconds must be a finite number in (0, 86400]")
        if label is None:
            cleaned = ""
        elif not isinstance(label, str):
            raise ValueError("label must be a string")
        else:
            try:
                label.encode("utf-8")
            except UnicodeEncodeError as exc:
                raise ValueError("label contains invalid UTF-8") from exc
            if _CTRL_RE.search(label) or any(
                unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Zl", "Zp") or ch == "\u034f"
                for ch in label
            ):
                raise ValueError("label contains forbidden control or format characters")
            cleaned = label.strip()
            if len(cleaned) > MAX_LABEL_LEN:
                raise ValueError(f"label exceeds {MAX_LABEL_LEN} characters")
        with self._tx(guard) as c:
            old = c.execute(
                "SELECT session_id, session_date, elapsed_seconds, label, recorded_at "
                "FROM focus_sessions WHERE profile=? AND session_id=?",
                (profile, sid),
            ).fetchone()
            if old:
                count = c.execute("SELECT COUNT(*) FROM focus_sessions WHERE profile=?", (profile,)).fetchone()[0]
                return {"saved": False, "session": dict(old), "total_sessions": count}
            now = self._clock()
            c.execute(
                "INSERT INTO focus_sessions VALUES(?,?,?,?,?,?)",
                (profile, sid, sdate, dur, cleaned, now),
            )
            count = c.execute("SELECT COUNT(*) FROM focus_sessions WHERE profile=?", (profile,)).fetchone()[0]
        return {
            "saved": True,
            "session": {
                "session_id": sid,
                "session_date": sdate,
                "elapsed_seconds": dur,
                "label": cleaned,
                "recorded_at": now,
            },
            "total_sessions": count,
        }

    def set_avoid(self, profile: str, words: Any, *, guard=nullcontext()) -> list[str]:
        if not isinstance(words, list) or len(words) > 32:
            raise ValueError("avoid must be a list")
        needs = sorted({need_of(w) for w in words})
        with self._tx(guard) as c:
            c.execute("DELETE FROM avoid WHERE profile=?", (profile,))
            c.executemany("INSERT INTO avoid VALUES(?,?)", [(profile, n) for n in needs])
        return needs

    def progress(self, profile: str, *, guard=nullcontext()) -> dict[str, Any]:
        """Everything about one person, for that person. Times are only ever compared with their own at the same game and level."""
        with self._tx(guard, write=False) as c:
            avoid = [r["need"] for r in c.execute("SELECT need FROM avoid WHERE profile=? ORDER BY need", (profile,))]
            skills = [{**dict(r), "level": self._open(c, profile, r["skill"])} for r in c.execute(
                "SELECT skill, SUM(xp) AS xp, COUNT(*) AS runs, SUM(seconds) AS seconds FROM runs WHERE profile=? GROUP BY skill ORDER BY skill",
                (profile,))]
            best = [{**dict(r), "name": GAMES[r["game"]]["name"] if r["game"] in GAMES else r["game"]} for r in c.execute(
                "SELECT game, level, MIN(seconds/tried) AS seconds_per_piece FROM runs WHERE profile=? AND seconds IS NOT NULL "
                "AND correct>=tried*? GROUP BY game, level ORDER BY game, level", (profile, GOOD_SHARE))]
            games = self._games(c, profile)
            world_pieces = [dict(r) for r in c.execute(
                "SELECT artifact_id, piece_kind, work_kind, created_at FROM world_pieces "
                "WHERE profile=? ORDER BY created_at ASC, artifact_id ASC",
                (profile,),
            )]
            focus_sessions = [dict(r) for r in c.execute(
                "SELECT session_id, session_date, elapsed_seconds, label, recorded_at FROM focus_sessions "
                "WHERE profile=? ORDER BY session_date DESC, recorded_at DESC, session_id ASC",
                (profile,),
            )]
        return {"avoid": avoid, "xp": sum(s["xp"] for s in skills), "skills": skills, "best": best, "games": games, "world_pieces": world_pieces, "focus_sessions": focus_sessions}

    def _games(self, c: sqlite3.Connection, profile: str, work: str | None = None) -> list[dict[str, Any]]:
        avoid = {r["need"] for r in c.execute("SELECT need FROM avoid WHERE profile=?", (profile,))}
        return [{"id": g["id"], "name": g["name"], "skill": g["skill"], "needs": list(g["needs"]), "at": g["at"],
                 "level": self._open(c, profile, g["skill"])}
                for g in GAMES.values() if not avoid & set(g["needs"]) and (work is None or work in g["work"])]

    def choose(self, profile: str, *, work: str | None = None, guard=nullcontext()) -> list[dict[str, Any]]:
        """Games that fit this person, each with the level to start at. With `work`, only games that can carry that kind of work,
        and the plain view last, so there is always a way to get it done."""
        with self._tx(guard, write=False) as c:
            out = self._games(c, profile, work)
        return out if work is None else [*out, dict(PLAIN)]

    def forget(self, profile: str, *, guard=nullcontext()) -> None:
        """The person's own history, gone when they ask for it."""
        with self._tx(guard) as c:
            for table in ("runs", "levels", "avoid", "world_pieces", "focus_sessions"):
                c.execute(f"DELETE FROM {table} WHERE profile=?", (profile,))
