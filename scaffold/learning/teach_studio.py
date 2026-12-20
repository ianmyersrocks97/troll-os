"""Focus 17 Teaching Studio: courses, bounded plot grammar, SRS cards, Anki text export, lesson text, exercises.

Charter metadata:
- CHARTER_SECTION = "HIVE-122, HIVE-140"
- HANDSFREE_LEVEL = "H3"
- DATA_CLASS_MAX = "P0"

$0, offline, no model, no network. The only file written is the SQLite store passed to TeachStore; export and
lesson packaging return text. Student code is never run (sandbox_status is a constant NOT_RUN). X51 calm: every
lesson is always open; no progress percentages, scores or rewards; every calm refusal carries one fixed detail.
"""
from __future__ import annotations

import ast
import copy
import html
import json
import math
import re
import secrets
import sqlite3
import unicodedata
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable, Iterable

from scaffold.game_forge import project_schema
from scaffold.game_forge.project_schema import CalmDesignError
from scaffold.learning.tutor_engine import KINDS

F17_CAPABILITIES = ("HIVE-122", "HIVE-140")
CALM = "Choose different wording for this lesson."

# ---------------------------------------------------------------------------------------------------------------
# A. Calm policy (I12)
# ---------------------------------------------------------------------------------------------------------------
TEACH_X51_TERMS: tuple[str, ...] = (
    "streak", "xp", "experience points", "bonus points", "reward", "prize", "badge", "unlock", "locked",
    "level up", "leaderboard", "trophy", "trophies", "achievement", "high score", "ranking", "overdue",
    "daily bonus", "daily reward", "countdown", "fomo", "limited time", "last chance", "hurry", "act now",
    "don't miss", "prerequisite", "prerequisites",
)


def _term_pattern(term: str) -> str:
    # The term goes through the same normaliser as the input, so "don't miss" -> "don t miss"; the parts may be
    # joined by any run of non-alphanumerics (or nothing), so "dont miss", "don t miss" and "dont-miss" all match.
    spaced, _, _ = project_schema._normalize_for_calm_check(term)
    body = r"[^a-z0-9]*".join(re.escape(p) for p in spaced.split())
    return rf"(?<![a-z0-9]){body}(?:s|es|ed|ing)?(?![a-z0-9])"


_TERM_PATTERNS = tuple(_term_pattern(t) for t in TEACH_X51_TERMS)
_CONTEXT_PATTERNS = (  # matched on `spaced`
    r"\b(earn|win|gain|collect|get)\s+(\d+\s+)?(points?|pts|stars?|coins?|gems?)\b",
    r"\b\d+\s*%\s*scored?\b",
    r"\bscore\s*(of\s*)?\d+\s*%",
    r"\b(your|high|top|final|total)\s+score\b",
)


def check_teach_text(text: str, field: str = "text") -> None:
    """Raise CalmDesignError(CALM) if `text` reads as a reward, rank, streak or urgency prompt. Never echoes."""
    spaced, tokens, collapsed = project_schema._normalize_for_calm_check(text)
    try:
        project_schema._check_calm_text(text, field_name=field)
    except CalmDesignError:
        raise CalmDesignError(CALM) from None  # the shared message names the matched term: never pass it on
    for pat in _TERM_PATTERNS:
        if re.search(pat, spaced) or re.search(pat, collapsed) or any(re.search(pat, tok) for tok in tokens):
            raise CalmDesignError(CALM)
    for pat in _CONTEXT_PATTERNS:
        if re.search(pat, spaced):
            raise CalmDesignError(CALM)


# ---------------------------------------------------------------------------------------------------------------
# B. Courses and exercises
# ---------------------------------------------------------------------------------------------------------------
MAX_COURSE_LESSONS = 32
MAX_STEPS_PER_LESSON = 24
MAX_TOTAL_STEPS = 256
MAX_PLOT_STEPS = 16
MAX_TEXT = 2000
STEP_KINDS = ("explain", "problem", "code", "plot", "card")
ID_RE = r"[a-z0-9][a-z0-9-]{0,63}"  # used with re.fullmatch
MAX_ABS_X = 1e6


class CourseError(ValueError):
    """A course is not valid. Messages are fixed and never echo input."""


_COURSE_KEYS = ("id", "title", "summary", "lessons")
_LESSON_KEYS = ("id", "title", "steps")
_STEP_KEYS: dict[str, tuple[str, ...]] = {
    "explain": ("id", "kind", "text"),
    "problem": ("id", "kind", "text", "problem_kind"),
    "code": ("id", "kind", "text", "exercise_id"),
    "plot": ("id", "kind", "text", "expr", "x_min", "x_max", "alt"),
    "card": ("id", "kind", "text", "front", "back"),
}

BUILTIN_EXERCISES: tuple[dict[str, str], ...] = (
    {"id": "sum-two", "title": "Add two numbers",
     "prompt": "Read two whole numbers, one per line, and print their sum.",
     "starter": "a = int(input())\nb = int(input())\n"},
    {"id": "reverse-words", "title": "Reverse the words",
     "prompt": "Read one line and print its words in reverse order.", "starter": "line = input()\n"},
    {"id": "fizzbuzz-n", "title": "Fizz buzz",
     "prompt": "Read n and print fizz buzz from 1 to n.", "starter": "n = int(input())\n"},
)
_EXERCISE_IDS = frozenset(e["id"] for e in BUILTIN_EXERCISES)


def _closed_keys(obj: Any, keys: tuple[str, ...], what: str) -> dict[str, Any]:
    if not isinstance(obj, dict):
        raise CourseError(f"each {what} must be an object")
    if set(obj) != set(keys):
        raise CourseError(f"each {what} needs exactly its listed fields")
    return obj


def _text(v: Any, field: str, max_len: int = MAX_TEXT) -> str:
    if type(v) is not str or not 1 <= len(v) <= max_len:
        raise CourseError(f"each text field must be 1 to {max_len} characters")
    if any(ch != "\n" and unicodedata.category(ch) == "Cc" for ch in v):
        raise CourseError("text fields may not contain control characters")
    check_teach_text(v, field)
    return v


def _course_id(v: Any) -> str:
    if type(v) is not str or not re.fullmatch(ID_RE, v):
        raise CourseError("ids must be 1 to 64 lowercase letters, digits or hyphens, starting with a letter or digit")
    check_teach_text(v, "id")
    return v


def _bound(v: Any) -> int | float:
    if type(v) not in (int, float) or not math.isfinite(v) or abs(v) > MAX_ABS_X:
        raise CourseError("plot bounds must be finite numbers no larger than 1000000")
    return v


def _step(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or raw.get("kind") not in STEP_KINDS:
        raise CourseError("each step needs a known kind")
    kind = raw["kind"]
    _closed_keys(raw, _STEP_KEYS[kind], "step")
    out: dict[str, Any] = {"id": _course_id(raw["id"]), "kind": kind, "text": _text(raw["text"], "step.text")}
    if kind == "problem":
        if not isinstance(raw["problem_kind"], str) or raw["problem_kind"] not in KINDS:
            raise CourseError("problem_kind must be one of the tutor kinds")
        out["problem_kind"] = raw["problem_kind"]
    elif kind == "code":
        if not isinstance(raw["exercise_id"], str) or raw["exercise_id"] not in _EXERCISE_IDS:
            raise CourseError("exercise_id must name a built-in exercise")
        out["exercise_id"] = raw["exercise_id"]
    elif kind == "plot":
        expr = _text(raw["expr"], "step.expr", 200)
        try:
            parse_plot_expr(expr)  # parsed only, never sampled during validation
        except ValueError as exc:
            raise CourseError(f"plot expr: {exc}") from None
        lo, hi = _bound(raw["x_min"]), _bound(raw["x_max"])
        if not lo < hi:
            raise CourseError("plot x_min must be less than x_max")
        out.update(expr=expr, x_min=lo, x_max=hi, alt=_text(raw["alt"], "step.alt"))
    elif kind == "card":
        out.update(front=_text(raw["front"], "step.front"), back=_text(raw["back"], "step.back"))
    return out


def validate_course(raw: Any) -> dict[str, Any]:
    """Return a clean copy of a valid course or raise CourseError / CalmDesignError. Never samples a plot."""
    c = _closed_keys(raw, _COURSE_KEYS, "course")
    lessons_raw = c["lessons"]
    if not isinstance(lessons_raw, list) or not 1 <= len(lessons_raw) <= MAX_COURSE_LESSONS:
        raise CourseError(f"a course needs 1 to {MAX_COURSE_LESSONS} lessons")
    course = {"id": _course_id(c["id"]), "title": _text(c["title"], "course.title"),
              "summary": _text(c["summary"], "course.summary"), "lessons": []}
    seen_lessons: set[str] = set()
    seen_steps: set[str] = set()
    total = plots = 0
    for lraw in lessons_raw:
        lr = _closed_keys(lraw, _LESSON_KEYS, "lesson")
        steps_raw = lr["steps"]
        if not isinstance(steps_raw, list) or not 1 <= len(steps_raw) <= MAX_STEPS_PER_LESSON:
            raise CourseError(f"a lesson needs 1 to {MAX_STEPS_PER_LESSON} steps")
        total += len(steps_raw)
        if total > MAX_TOTAL_STEPS:
            raise CourseError(f"a course may have at most {MAX_TOTAL_STEPS} steps")
        lesson = {"id": _course_id(lr["id"]), "title": _text(lr["title"], "lesson.title"), "steps": []}
        if lesson["id"] in seen_lessons:
            raise CourseError("lesson ids must be unique")
        seen_lessons.add(lesson["id"])
        for sraw in steps_raw:
            step = _step(sraw)
            if step["id"] in seen_steps:
                raise CourseError("step ids must be unique across the course")
            seen_steps.add(step["id"])
            if step["kind"] == "plot":
                plots += 1
                if plots > MAX_PLOT_STEPS:
                    raise CourseError(f"a course may have at most {MAX_PLOT_STEPS} plot steps")
            lesson["steps"].append(step)
        course["lessons"].append(lesson)
    return course


def list_courses() -> list[dict[str, Any]]:
    return [{"id": c["id"], "title": c["title"], "lesson_count": len(c["lessons"])} for c in BUILTIN_COURSES]


def get_course(course_id: Any) -> dict[str, Any]:
    for c in BUILTIN_COURSES:
        if c["id"] == course_id:
            return copy.deepcopy(c)
    raise KeyError("course not found")


def list_exercises() -> list[dict[str, str]]:
    return [dict(e) for e in BUILTIN_EXERCISES]


def sandbox_status() -> dict[str, Any]:
    return {"available": False,
            "reason": "student code execution is not built in Focus 17 (no verified OS isolation boundary)",
            "network": False, "execution": "NOT_RUN"}


# ---------------------------------------------------------------------------------------------------------------
# C. Plot: a bounded grammar, walked by hand (no sympy, nothing compiled)
# ---------------------------------------------------------------------------------------------------------------
MAX_EXPR_LEN = 200
MAX_PAREN_DEPTH = 12
MAX_NODES = 64
MAX_DEPTH = 12
MAX_POW = 8
MAX_CONST_DIGITS = 8
_EXPR_RE = r"[0-9a-z+\-*/^(). ]{1,200}"
_NAMES = {"x": None, "pi": math.pi, "e": math.e}
_FUNCS: dict[str, Callable[[float], float]] = {
    "sin": math.sin, "cos": math.cos, "tan": math.tan, "exp": math.exp, "ln": math.log,
    "log": math.log10, "sqrt": math.sqrt, "abs": abs,
}
_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)

E_CHARS = "use 1 to 200 characters: digits, lowercase letters, spaces and + - * / ^ ( ) ."
E_PARENS = "brackets may nest at most 12 deep"
E_SYNTAX = "write multiplication explicitly, for example 2*x"
E_POW = "powers need a whole-number exponent from -8 to 8 and no towers"
E_NUMBER = "numbers must be at most 1000000 with at most 8 digits"
E_NAME = "use x, pi, e and sin cos tan exp ln log sqrt abs with one argument each"
E_SIZE = "the expression is too long or too deeply nested"
E_FORM = "only + - * / ^, numbers, x, pi, e and the listed functions are allowed"


def _pow_exponent(node: ast.AST) -> int | None:
    sign = 1
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        sign = -1 if isinstance(node.op, ast.USub) else 1
        node = node.operand
    if isinstance(node, ast.Constant) and type(node.value) is int and abs(node.value) <= MAX_POW:
        return sign * node.value
    return None


def _check_node(node: ast.AST, src: str, depth: int, count: list[int]) -> None:
    count[0] += 1
    if depth > MAX_DEPTH or count[0] > MAX_NODES:
        raise ValueError(E_SIZE)
    if isinstance(node, ast.BinOp) and isinstance(node.op, _BINOPS):
        if isinstance(node.op, ast.Pow):
            if _pow_exponent(node.right) is None or (isinstance(node.left, ast.BinOp)
                                                       and isinstance(node.left.op, ast.Pow)):
                raise ValueError(E_POW)
        _check_node(node.left, src, depth + 1, count)
        _check_node(node.right, src, depth + 1, count)
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        _check_node(node.operand, src, depth + 1, count)
    elif isinstance(node, ast.Constant):
        v = node.value
        seg = ast.get_source_segment(src, node) or ""
        if (type(v) not in (int, float) or not math.isfinite(v) or abs(v) > MAX_ABS_X
                or sum(ch.isdigit() for ch in seg) > MAX_CONST_DIGITS):
            raise ValueError(E_NUMBER)
    elif isinstance(node, ast.Name):
        if node.id not in _NAMES:
            raise ValueError(E_NAME)
    elif isinstance(node, ast.Call):
        if (not isinstance(node.func, ast.Name) or node.func.id not in _FUNCS or len(node.args) != 1
                or node.keywords):
            raise ValueError(E_NAME)
        _check_node(node.args[0], src, depth + 1, count)
    else:
        raise ValueError(E_FORM)


def parse_plot_expr(text: Any) -> ast.Expression:
    """Parse (never run) a plot expression into a checked tree, or raise ValueError with a fixed message."""
    if type(text) is not str or not re.fullmatch(_EXPR_RE, text):
        raise ValueError(E_CHARS)
    depth = deepest = 0
    for ch in text:  # lexical nesting: Python folds ((x)) into one node, so the tree cannot see it
        if ch == "(":
            depth += 1
            deepest = max(deepest, depth)
        elif ch == ")":
            depth -= 1
    if deepest > MAX_PAREN_DEPTH:
        raise ValueError(E_PARENS)
    src = text.replace("^", "**")
    try:
        mod = ast.parse(src)
    except (SyntaxError, RecursionError, MemoryError, ValueError):
        raise ValueError(E_SYNTAX) from None
    if len(mod.body) != 1 or not isinstance(mod.body[0], ast.Expr):
        raise ValueError(E_SYNTAX)
    body = mod.body[0].value
    _check_node(body, src, 1, [0])
    return ast.Expression(body=body)


def _walk_value(tree: ast.Expression, x: float) -> float:
    def ev(n: ast.AST) -> float:
        if isinstance(n, ast.Constant):
            return float(n.value)
        if isinstance(n, ast.Name):
            return x if n.id == "x" else _NAMES[n.id]
        if isinstance(n, ast.UnaryOp):
            v = ev(n.operand)
            return -v if isinstance(n.op, ast.USub) else v
        if isinstance(n, ast.Call):
            return float(_FUNCS[n.func.id](ev(n.args[0])))
        a = ev(n.left)
        op = n.op
        if isinstance(op, ast.Pow):
            return a ** _pow_exponent(n.right)
        b = ev(n.right)
        return a + b if isinstance(op, ast.Add) else a - b if isinstance(op, ast.Sub) else \
            a * b if isinstance(op, ast.Mult) else a / b
    return ev(tree.body)


def _plot_bound(v: Any) -> int | float:
    if type(v) not in (int, float) or not math.isfinite(v) or abs(v) > MAX_ABS_X:
        raise ValueError("x_min and x_max must be finite numbers no larger than 1000000")
    return v


def plot_samples(expr: Any, x_min: Any = -10, x_max: Any = 10, n: Any = 201) -> dict[str, Any]:
    tree = parse_plot_expr(expr)
    lo, hi = _plot_bound(x_min), _plot_bound(x_max)
    if not lo < hi:
        raise ValueError("x_min must be less than x_max")
    if type(n) is not int or not 2 <= n <= 1001:
        raise ValueError("n must be a whole number from 2 to 1001")
    points: list[list[float | None]] = []
    finite: list[float] = []
    for i in range(n):
        x = hi if i == n - 1 else lo + (hi - lo) * i / (n - 1)
        try:
            y: float | None = _walk_value(tree, float(x))
        except (OverflowError, ZeroDivisionError, ValueError):
            y = None
        if y is not None and math.isfinite(y):
            y = round(y, 6) + 0.0
            finite.append(y)
        else:
            y = None
        points.append([round(float(x), 6) + 0.0, y])
    return {"ok": True, "expr": ast.unparse(tree), "x_min": lo, "x_max": hi, "n": n, "points": points,
            "y_min": min(finite) if finite else None, "y_max": max(finite) if finite else None,
            "finite_count": len(finite)}


# Built-in courses (validated at import, after the plot grammar exists)
BUILTIN_COURSES: tuple[dict[str, Any], ...] = tuple(validate_course(c) for c in (
    {"id": "lines-and-slopes", "title": "Lines and slopes", "summary": "Read a line from its equation.",
     "lessons": [{"id": "slope", "title": "Slope", "steps": [
         {"id": "what", "kind": "explain", "text": "A line rises by its slope for each step right."},
         {"id": "solve", "kind": "problem", "text": "Solve a linear equation.", "problem_kind": "linear"},
         {"id": "graph", "kind": "plot", "text": "See the line.", "expr": "2*x+1", "x_min": -5, "x_max": 5,
          "alt": "A straight line crossing y at 1 and rising 2 for each step right."},
         {"id": "card", "kind": "card", "text": "Remember this.", "front": "slope of 2*x+1", "back": "2"},
     ]}]},
    {"id": "python-first-steps", "title": "Python first steps", "summary": "Read input, print output.",
     "lessons": [{"id": "basics", "title": "Basics", "steps": [
         {"id": "intro", "kind": "explain", "text": "Programs read input and print output."},
         {"id": "sum-two", "kind": "code", "text": "Add two numbers.", "exercise_id": "sum-two"},
         {"id": "rev", "kind": "code", "text": "Reverse the words.", "exercise_id": "reverse-words"},
         {"id": "recall", "kind": "card", "text": "Remember this.", "front": "print(1+1)", "back": "2"},
     ]}]},
))


# ---------------------------------------------------------------------------------------------------------------
# D. SRS store (plan section 3.2)
# ---------------------------------------------------------------------------------------------------------------
MAX_INTERVAL_DAYS = 3650
MAX_DECK_CARDS = 5000
MAX_CARD_TEXT = 1000
MAX_TAGS = 8
MAX_EXPORT_BYTES = 2 * 1024 * 1024
START_EASE = 2.5
MIN_EASE = 1.3
DECK_RE = r"[a-z0-9][a-z0-9_-]{0,63}"
TAG_RE = r"[a-z0-9][a-z0-9_-]{0,31}"
E_DECK = "deck must be a short lowercase name: letters, digits, - or _"
_FORMULA_START = ("=", "+", "-", "@", "#", "|")


def _grade(grade: Any) -> int:
    if type(grade) is not int or not 0 <= grade <= 5:
        raise ValueError("grade must be a whole number from 0 to 5")
    return grade


def srs_schedule(state: dict[str, Any], grade: Any, today: date) -> dict[str, Any]:
    """SM-2. Interval capped at MAX_INTERVAL_DAYS; ease never below 1.3."""
    q = _grade(grade)
    ease = float(state.get("ease", START_EASE))
    interval = min(int(state.get("interval_days", 0)), MAX_INTERVAL_DAYS)
    reps = int(state.get("reps", 0))
    ease = max(MIN_EASE, round(ease + 0.1 - (5 - q) * (0.08 + (5 - q) * 0.02), 2))
    if q < 3:
        reps, interval = 0, 1
    else:
        interval = 1 if reps == 0 else 6 if reps == 1 else round(min(interval * ease, MAX_INTERVAL_DAYS))
        reps += 1
    return {"ease": ease, "interval_days": interval, "reps": reps,
            "due": (today + timedelta(days=interval)).isoformat()}


def deck_name(v: Any) -> str:
    if type(v) is not str or not re.fullmatch(DECK_RE, v):
        raise ValueError(E_DECK)
    check_teach_text(v, "deck")
    return v


def _card_text(v: Any, field: str) -> str:
    if type(v) is not str or not 1 <= len(v) <= MAX_CARD_TEXT:
        raise ValueError(f"card {field} must be 1 to {MAX_CARD_TEXT} characters")
    check_teach_text(v, field)
    return v


def _tags(tags: Any) -> list[str]:
    if not isinstance(tags, (list, tuple)) or len(tags) > MAX_TAGS:
        raise ValueError(f"tags must be a list of at most {MAX_TAGS} names")
    for t in tags:
        if type(t) is not str or not re.fullmatch(TAG_RE, t):
            raise ValueError("each tag must be a short lowercase name: letters, digits, - or _")
        check_teach_text(t, "tag")
    return list(tags)


def default_id() -> str:
    return "c-" + secrets.token_hex(4)


def _neutral(field: str) -> str:
    out = "".join(" " if unicodedata.category(ch) == "Cc" else ch for ch in field)
    return "'" + out if out.lstrip().startswith(_FORMULA_START) else out


_SCHEMA = ("CREATE TABLE IF NOT EXISTS f17_srs_card (profile_id TEXT NOT NULL, id TEXT NOT NULL, deck TEXT NOT NULL,"
           " front TEXT NOT NULL, back TEXT NOT NULL, tags_json TEXT NOT NULL, ease REAL NOT NULL,"
           " interval_days INTEGER NOT NULL, reps INTEGER NOT NULL, due TEXT NOT NULL,"
           " PRIMARY KEY (profile_id, id))")
_COLS = "id, deck, front, back, tags_json, ease, interval_days, reps, due"


def _card(row: tuple) -> dict[str, Any]:
    cid, deck, front, back, tags_json, ease, interval, reps, due = row
    return {"id": cid, "deck": deck, "front": front, "back": back, "tags": json.loads(tags_json),
            "ease": float(ease), "interval_days": int(interval), "reps": int(reps), "due": due}


class TeachStore:
    """One SQLite file, one connection per call, opened and closed in the calling worker thread."""

    def __init__(self, db_path: Path, *, today: Callable[[], date], new_id: Callable[[], str] = default_id,
                 timeout: float = 5.0) -> None:
        self.db_path = Path(db_path)
        self.today = today
        self.new_id = new_id
        self.timeout = timeout

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=self.timeout, isolation_level=None)
        try:
            conn.execute(_SCHEMA)
        except BaseException:
            conn.close()
            raise
        return conn

    def _write(self, gates: Any, gen: int, work: Callable[[sqlite3.Connection], Any]) -> Any:
        with closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                build = work(conn)
                with gates.bound_profile(gen):
                    conn.commit()
                    return build()
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def add_card(self, pid: str, gen: int, gates: Any, deck: Any, front: Any, back: Any,
                 tags: Iterable[str] = ()) -> dict[str, Any]:
        deck = deck_name(deck)
        front, back = _card_text(front, "front"), _card_text(back, "back")
        tag_list = _tags(tags)

        def work(conn: sqlite3.Connection) -> Callable[[], dict[str, Any]]:
            (n,) = conn.execute("SELECT COUNT(*) FROM f17_srs_card WHERE profile_id = ? AND deck = ?",
                                (pid, deck)).fetchone()
            if n >= MAX_DECK_CARDS:
                raise ValueError(f"a deck holds at most {MAX_DECK_CARDS} cards")
            row = (self.new_id(), deck, front, back, json.dumps(tag_list), START_EASE, 0, 0,
                   self.today().isoformat())
            conn.execute(f"INSERT INTO f17_srs_card (profile_id, {_COLS}) VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (pid, *row))
            return lambda: {"ok": True, "card": _card(row)}

        return self._write(gates, gen, work)

    def review(self, pid: str, gen: int, gates: Any, card_id: Any, grade: Any) -> dict[str, Any]:
        q = _grade(grade)
        if type(card_id) is not str:
            raise ValueError("card_id must be a string")

        def work(conn: sqlite3.Connection) -> Callable[[], dict[str, Any]]:
            row = conn.execute(f"SELECT {_COLS} FROM f17_srs_card WHERE profile_id = ? AND id = ?",
                               (pid, card_id)).fetchone()
            if row is None:  # unknown and foreign ids are the same 404
                raise KeyError("card not found")
            card = _card(row)
            card.update(srs_schedule(card, q, self.today()))
            conn.execute("UPDATE f17_srs_card SET ease = ?, interval_days = ?, reps = ?, due = ?"
                         " WHERE profile_id = ? AND id = ?",
                         (card["ease"], card["interval_days"], card["reps"], card["due"], pid, card_id))
            return lambda: {"ok": True, "card": card}

        return self._write(gates, gen, work)

    def due(self, pid: str, gen: int, gates: Any, deck: Any, limit: int = 50) -> list[dict[str, Any]]:
        deck = deck_name(deck)
        with closing(self._connect()) as conn:
            rows = conn.execute(f"SELECT {_COLS} FROM f17_srs_card WHERE profile_id = ? AND deck = ? AND due <= ?"
                                " ORDER BY due, id LIMIT ?",
                                (pid, deck, self.today().isoformat(), int(limit))).fetchall()
        with gates.bound_profile(gen):
            return [_card(r) for r in rows]

    def export_anki_text(self, pid: str, gen: int, gates: Any, deck: Any) -> dict[str, Any]:
        deck = deck_name(deck)
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT front, back, tags_json FROM f17_srs_card WHERE profile_id = ? AND deck = ?"
                                " ORDER BY id", (pid, deck)).fetchall()
        lines = ["#separator:tab", "#html:false", "#notetype:Basic", f"#deck:{deck}", "#tags column:3"]
        lines += [f"{_neutral(f)}\t{_neutral(b)}\t{' '.join(json.loads(t))}" for f, b, t in rows]
        text = "\n".join(lines) + "\n"
        size = len(text.encode("utf-8"))
        with gates.bound_profile(gen):
            if not rows:
                raise KeyError("no cards in this deck")
            if size > MAX_EXPORT_BYTES:
                raise ValueError("this deck is too large to export as one file")
            return {"ok": True, "deck": deck, "filename": f"{deck}.txt", "text": text, "rows": len(rows),
                    "bytes": size, "format": "anki_tsv"}


# ---------------------------------------------------------------------------------------------------------------
# E. Lesson text (returned, never written)
# ---------------------------------------------------------------------------------------------------------------
LESSON_CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:"
_SVG_W, _SVG_H, _SVG_PAD = 400, 200, 10


def _esc(s: str) -> str:
    return html.escape(s, quote=True)


def _svg(step: dict[str, Any]) -> str:
    data = plot_samples(step["expr"], step["x_min"], step["x_max"], 101)
    lo, hi = float(data["x_min"]), float(data["x_max"])
    ymin, ymax = data["y_min"], data["y_max"]
    if ymin is not None and ymin == ymax:
        ymin, ymax = ymin - 1, ymax + 1
    runs: list[list[str]] = [[]]
    for x, y in data["points"]:
        if y is None:
            runs.append([])
            continue
        px = _SVG_PAD + (x - lo) / (hi - lo) * (_SVG_W - 2 * _SVG_PAD)
        py = _SVG_H - _SVG_PAD - (y - ymin) / (ymax - ymin) * (_SVG_H - 2 * _SVG_PAD)
        runs[-1].append(f"{px:.2f},{py:.2f}")
    lines = "".join(f'<polyline fill="none" stroke="currentColor" stroke-width="2" points="{" ".join(r)}"/>'
                    for r in runs if len(r) > 1)
    return (f'<svg role="img" viewBox="0 0 {_SVG_W} {_SVG_H}" width="{_SVG_W}" height="{_SVG_H}">'
            f"<title>{_esc(step['alt'])}</title>{lines}</svg>")


def _package(course: dict[str, Any], lesson: dict[str, Any]) -> dict[str, Any]:
    exercises = {e["id"]: e for e in BUILTIN_EXERCISES}
    head = f"{course['title']}: {lesson['title']}"
    body: list[str] = [f"<h1>{_esc(lesson['title'])}</h1>", f"<p>{_esc(course['title'])}</p>"]
    txt: list[str] = [course["title"], lesson["title"], ""]
    for step in lesson["steps"]:
        body.append(f"<section><h2>{_esc(step['text'])}</h2>")
        txt.append(step["text"])
        kind = step["kind"]
        if kind == "problem":
            body.append(f"<p>Problem type: {_esc(step['problem_kind'])}</p>")
            txt.append(f"Problem type: {step['problem_kind']}")
        elif kind == "code":
            ex = exercises[step["exercise_id"]]
            body.append(f"<p>{_esc(ex['prompt'])}</p><pre><code>{_esc(ex['starter'])}</code></pre>")
            txt += [ex["prompt"], ex["starter"].rstrip("\n")]
        elif kind == "plot":
            body.append(_svg(step))
            txt.append(f"Graph of y = {step['expr']}: {step['alt']}")
        elif kind == "card":
            body.append(f"<dl><dt>{_esc(step['front'])}</dt><dd>{_esc(step['back'])}</dd></dl>")
            txt += [step["front"], step["back"]]
        body.append("</section>")
        txt.append("")
    page = ("<!doctype html>\n"
            '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            f'<meta http-equiv="Content-Security-Policy" content="{LESSON_CSP}">\n'  # constant text, no double quote
            f"<title>{_esc(head)}</title>\n"
            "<style>body{font-family:sans-serif;max-width:40em;margin:2em auto;line-height:1.5}</style>\n"
            "</head>\n<body>\n<main>\n" + "\n".join(body) + "\n</main>\n</body>\n</html>\n")
    text = "\n".join(txt).rstrip("\n") + "\n"
    plots = [s for s in lesson["steps"] if s["kind"] == "plot"]
    a11y = {"lang": "en",
            "headings_ok": page.count("<h1>") == 1 and page.count("<h2>") == len(lesson["steps"]),
            "images_without_alt": sum(1 for s in plots if not s.get("alt")),
            "has_text_alternative": bool(text.strip()) and page.count("<svg") == page.count("<title>") - 1}
    stem = f"{course['id']}-{lesson['id']}"
    return {"ok": True, "filename_html": f"{stem}.html", "filename_txt": f"{stem}.txt", "html": page, "txt": text,
            "bytes": len(page.encode("utf-8")) + len(text.encode("utf-8")), "csp": LESSON_CSP, "a11y": a11y}


def package_lesson(course_id: Any, lesson_id: Any) -> dict[str, Any]:
    course = get_course(course_id)
    for lesson in course["lessons"]:
        if lesson["id"] == lesson_id:
            return _package(course, lesson)
    raise KeyError("lesson not found")
