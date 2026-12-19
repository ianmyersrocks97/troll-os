"""W10 Side-Task Isolation, Rank 24 Offline Local Mail/Thread Grouper, and Rank 16 Calm Milestones.

Spec v4 §7.1 (T02 / W10), Rank 24 (R2 offline-only, accounts OFF by default), and Rank 16 (M42 + X51 + B21):
- Strictly local, offline, zero network/SMTP/IMAP imports, zero paid spend, zero eval/exec.
- W10 Side-Task Runner: executes bounded read-only side queries (word_count, extract_dates,
  summarize_lines, check_checklist, calc_expr via safe AST math) while verifying a SHA-256
  snapshot digest of foreground_state before and after (foreground_untouched=True).
  Respects stop_latched=True (PermissionError) and guest_mode=True (in-memory only, zero SQLite I/O).
- Rank 24 Offline Mail/Thread Grouper: parses RFC-5322 .eml strings or normalized message dicts,
  groups threads by In-Reply-To / References / normalized Subject, deterministically extracts
  action items / follow-ups, and produces plain-text local draft replies with send_blocked=True.
- Rank 16 Calm Milestones & Skill Trees: zero streaks, zero XP, zero leaderboards, zero countdowns,
  zero FOMO, zero numeric notification badges. Every title, domain, note, and share label is
  validated through a2ui_covers.scan() plus NFKC/zero-width/homoglyph-stripped anti-FOMO checks.
  Enforces M3 (actor == "user") and fail-closed guest_mode=True refusal (zero writes).
"""
from __future__ import annotations

import ast
import datetime
import email.parser
import email.policy
import email.utils
import hashlib
import json
import math
import re
import secrets
import sqlite3
import time
import unicodedata
from pathlib import Path
from typing import Any, Callable

from . import UnsafePathError, _is_link, check_actor, check_path_text

try:
    from scaffold.v4_forge import a2ui_covers
except ImportError:  # pragma: no cover - fallback for direct script invocation
    from v4_forge import a2ui_covers  # type: ignore

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"

DEFAULT_DB_NAME = "stage6_sidetasks.sqlite"
DEFAULT_BUSY_TIMEOUT_MS = 30000

MAIL_OFFLINE_DEFAULT = True
ACCOUNTS_ENABLED = False
DRAFT_NOTE = "local draft only; no email accounts or sending enabled per R2"


def get_accounts_enabled(profile_settings: dict[str, Any] | None = None) -> bool:
    """Resolve per-profile accounts_enabled flag, defaulting to False (R2 offline-first)."""
    if isinstance(profile_settings, dict):
        raw = profile_settings.get("accounts_enabled")
        if isinstance(raw, bool):
            return raw
        prefs = profile_settings.get("prefs")
        if isinstance(prefs, dict):
            nested = prefs.get("accounts_enabled")
            if isinstance(nested, bool):
                return nested
    return bool(ACCOUNTS_ENABLED)

SIDE_TASK_KINDS = (
    "word_count",
    "extract_dates",
    "summarize_lines",
    "check_checklist",
    "calc_expr",
)
MILESTONE_DOMAINS = ("learning", "fitness", "craft", "chores", "music", "code")
MILESTONE_STATES = ("planned", "in_progress", "completed", "paused")

MAX_SIDE_INPUT_BYTES = 64 * 1024
MAX_EXPR_CHARS = 512
MAX_AST_NODES = 128
MAX_AST_DEPTH = 32
MAX_POW_EXPONENT = 1000
MAX_POW_BASE = 1_000_000_000
MAX_INT_BIT_LENGTH = 4096
MAX_ROUND_NDIGITS = 15
MAX_ROUND_ABS = 10**15

MAX_MAIL_MESSAGES = 200
MAX_MAIL_MESSAGE_BYTES = 64 * 1024

MAX_TITLE_CHARS = 120
MAX_NOTE_CHARS = 500
MAX_SHARED_WITH_CHARS = 80

_SCHEMA = """
CREATE TABLE IF NOT EXISTS side_tasks (
    task_id                  TEXT PRIMARY KEY,
    kind                     TEXT NOT NULL CHECK (kind IN (
        'word_count','extract_dates','summarize_lines','check_checklist','calc_expr'
    )),
    input_digest             TEXT NOT NULL,
    result_json              TEXT NOT NULL,
    foreground_digest_before TEXT NOT NULL,
    foreground_digest_after  TEXT NOT NULL,
    foreground_untouched     INTEGER NOT NULL CHECK (foreground_untouched IN (0, 1)),
    actor                    TEXT NOT NULL,
    created_at               REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS milestones (
    milestone_id TEXT PRIMARY KEY,
    domain       TEXT NOT NULL CHECK (domain IN (
        'learning','fitness','craft','chores','music','code'
    )),
    title        TEXT NOT NULL,
    note         TEXT NOT NULL,
    parent_id    TEXT REFERENCES milestones(milestone_id),
    state        TEXT NOT NULL CHECK (state IN ('planned','in_progress','completed','paused')),
    shared_with  TEXT,
    created_at   REAL NOT NULL,
    updated_at   REAL NOT NULL,
    completed_at REAL
);

CREATE INDEX IF NOT EXISTS idx_milestones_domain ON milestones(domain);
CREATE INDEX IF NOT EXISTS idx_side_tasks_created ON side_tasks(created_at);
"""

# ---- Path & Auth Helpers --------------------------------------------------------------------


def _reject_links(path: str | Path) -> Path:
    """Validate path text and refuse symlinks and Windows junctions/reparse points."""
    check_path_text(path)
    p = Path(path)
    for ancestor in (p, *p.parents):
        if ancestor.is_symlink() or (ancestor.exists() and _is_link(ancestor)):
            raise UnsafePathError(f"refusing symlink/junction path: {ancestor}")
    return p


def _validate_finite_ts(value: Any, name: str = "now_ts") -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    fval = float(value)
    if not math.isfinite(fval):
        raise ValueError(f"{name} must be finite")
    return fval


def _require_nonempty_str(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value.strip()


def _snapshot_digest(obj: Any) -> str:
    """Return a deterministic SHA-256 digest of a JSON-compatible snapshot without mutating it."""
    try:
        encoded = json.dumps(
            obj,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
            ensure_ascii=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValueError(f"foreground_state must be JSON-serializable: {exc}") from exc
    return hashlib.sha256(encoded).hexdigest()


# ---- X51 Calm / Anti-FOMO Text Validation ---------------------------------------------------

_ZERO_WIDTH_RE = re.compile(
    r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u00ad\u034f\u180e]"
)

# Common Cyrillic and Greek confusable letters folded to ASCII Latin for anti-FOMO checks.
_HOMOGLYPH_MAP = str.maketrans(
    {
        # Cyrillic lowercase & uppercase
        "\u0430": "a", "\u0410": "a",  # а / А
        "\u0432": "b", "\u0412": "b",  # в / В
        "\u0441": "c", "\u0421": "c",  # с / С
        "\u0435": "e", "\u0415": "e",  # е / Е
        "\u0451": "e", "\u0401": "e",  # ё / Ё
        "\u043d": "h", "\u041d": "h",  # н / Н
        "\u0456": "i", "\u0406": "i",  # і / І
        "\u0458": "j", "\u0408": "j",  # ј / Ј
        "\u043a": "k", "\u041a": "k",  # к / К
        "\u043c": "m", "\u041c": "m",  # м / М
        "\u043e": "o", "\u041e": "o",  # о / О
        "\u0440": "p", "\u0420": "p",  # р / Р
        "\u0455": "s", "\u0405": "s",  # ѕ / Ѕ
        "\u0442": "t", "\u0422": "t",  # т / Т
        "\u0443": "y", "\u0423": "y",  # у / У
        "\u0445": "x", "\u0425": "x",  # х / Х
        "\u04bb": "h", "\u04ba": "h",  # һ / Һ
        "\u04cf": "l", "\u04c0": "l",  # ӏ / Ӏ
        # Greek lowercase & uppercase
        "\u03b1": "a", "\u0391": "a",  # α / Α
        "\u03b2": "b", "\u0392": "b",  # β / Β
        "\u03b5": "e", "\u0395": "e",  # ε / Ε
        "\u03b6": "z", "\u0396": "z",  # ζ / Ζ
        "\u03b7": "n", "\u0397": "h",  # η / Η
        "\u03b9": "i", "\u0399": "i",  # ι / Ι
        "\u03ba": "k", "\u039a": "k",  # κ / Κ
        "\u03bc": "m", "\u039c": "m",  # μ / Μ
        "\u03bd": "v", "\u039d": "n",  # ν / Ν
        "\u03bf": "o", "\u039f": "o",  # ο / Ο
        "\u03c1": "p", "\u03a1": "p",  # ρ / Ρ
        "\u03c2": "s", "\u03c3": "s",  # ς / σ
        "\u03c4": "t", "\u03a4": "t",  # τ / Τ
        "\u03c5": "u", "\u03a5": "y",  # υ / Υ
        "\u03c7": "x", "\u03a7": "x",  # χ / Χ
        # Curly quotes / apostrophes
        "\u2018": "'", "\u2019": "'", "\u02bc": "'",
    }
)

_DELEET_MAP = str.maketrans(
    {
        "3": "e",
        "1": "i",
        "0": "o",
        "4": "a",
        "5": "s",
        "7": "t",
        "@": "a",
        "$": "s",
    }
)

_SPACED_LETTERS_RE = re.compile(
    r"(?<![a-z])([a-z](?:[\s._\-*/|']+[a-z])+)(?![a-z])"
)

_CALM_FORBIDDEN_RE = re.compile(
    r"(?:"
    r"\bstreak(?:s|ing)?\b|"
    r"\bbadges?\b|"
    r"(?<![a-z])(?:\d+\s*)?x[\s._-]*p(?![a-z])|"
    r"\bleader[\s._-]*boards?\b|"
    r"\blevel(?:s|ed|ing)?[\s._-]*up\b|"
    r"\bearn(?:s|ed|ing)?[\s._-]*points?\b|"
    r"\bpoints?[\s._-]*earned\b|"
    r"\btroph(?:y|ies)\b|"
    r"\bachievements?\b|"
    r"\bsham(?:e|ed|es|ing|eful)\b|"
    r"\blaz(?:y|ier|iest|iness)\b|"
    r"\byou[\s._-]*failed\b|"
    r"\bfall(?:s|ing|en)?[\s._-]*behind\b|"
    r"\bonly[\s._-]+\d+[\s._-]+left\b|"
    r"\bhurry(?:[\s._-]*up)?\b|"
    r"\blimited[\s._-]*times?\b|"
    r"\bdon'?t[\s._-]*miss\b|"
    r"\bdo[\s._-]+not[\s._-]+miss\b|"
    r"\bexpir(?:e|es|ing)[\s._-]*soon\b|"
    r"\bfomo\b|"
    r"\bcountdowns?\b|"
    r"\blast[\s._-]*chances?\b|"
    r"\bact[\s._-]*now\b|"
    r"\bguilt(?:y|ier|iest)?\b|"
    r"\bpenalt(?:y|ies)\b|"
    r"\bpunish(?:ed|es|ing|ment|ments)?\b|"
    r"\bmissed[\s._-]*your\b|"
    r"\bunread[\s._-]*(?:counts?|badges?|notifications?)\b|"
    r"\bnotification[\s._-]*(?:badges?|counts?)\b"
    r")",
    re.IGNORECASE,
)

# Secondary check for separator-obfuscated single forbidden words like "s-t-r-e-a-k" or "f.o.m.o".
_CALM_COLLAPSED_WORDS = (
    "streak",
    "streaking",
    "badge",
    "leaderboard",
    "levelup",
    "earnpoints",
    "pointsearned",
    "trophy",
    "achievement",
    "shame",
    "lazy",
    "youfailed",
    "fallingbehind",
    "hurry",
    "hurryup",
    "limitedtime",
    "dontmiss",
    "expiresoon",
    "expiringsoon",
    "fomo",
    "countdown",
    "actnow",
    "guilt",
    "penalty",
    "punish",
    "missedyour",
)


def _fold_for_calm_check(text: str) -> str:
    nfkc = unicodedata.normalize("NFKC", text)
    no_zw = _ZERO_WIDTH_RE.sub("", nfkc)
    # Strip combining marks and invisible format characters (Cf).
    decomposed = unicodedata.normalize("NFD", no_zw)
    stripped = "".join(
        ch for ch in decomposed if unicodedata.category(ch) not in ("Mn", "Cf")
    )
    folded = stripped.translate(_HOMOGLYPH_MAP).lower()
    return folded


def _collapse_spaced_letters(text: str) -> str:
    """Collapse runs of single letters separated by spaces/punctuation (e.g. 's t r e a k' -> 'streak')."""
    return _SPACED_LETTERS_RE.sub(lambda m: re.sub(r"[^a-z]+", "", m.group(1)), text)


def validate_calm_text(
    text: Any,
    *,
    field_name: str = "text",
    allow_empty: bool = False,
    max_len: int = MAX_NOTE_CHARS,
) -> str:
    """Validate text against X51 anti-FOMO, anti-gamification, and a2ui_covers.scan rules."""
    if not isinstance(text, str):
        raise ValueError(f"{field_name} must be a string")
    cleaned = text.strip()
    if not allow_empty and not cleaned:
        raise ValueError(f"{field_name} must not be empty")
    if len(cleaned) > max_len:
        raise ValueError(f"{field_name} exceeds maximum length of {max_len} characters")
    if not cleaned:
        return ""

    # 1. Run shared A2UI cover scanner (catches markup, scripts, links, timers, streaks, badges).
    try:
        a2ui_covers.scan({field_name: cleaned})
    except ValueError as exc:
        raise ValueError(f"{field_name} rejected by X51/A2UI calm scan: {exc}") from exc

    # 2. NFKC + zero-width/Cf + combining-mark + homoglyph-folded, de-leeted, and spaced-letter collapsed checks.
    folded = _fold_for_calm_check(cleaned)
    deleeted = folded.translate(_DELEET_MAP)
    variants = (
        folded,
        deleeted,
        _collapse_spaced_letters(folded),
        _collapse_spaced_letters(deleeted),
    )
    for variant in variants:
        m = _CALM_FORBIDDEN_RE.search(variant)
        if m:
            raise ValueError(
                f"{field_name} violates X51 calm policy (disallowed engagement/FOMO term: {m.group(0)!r})"
            )

    # 3. Check collapsed single-letter runs (handles e.g. "earn a b a d g e" -> run "abadge")
    # and per-token collapsed separators (e.g. "s-t-r-e-a-k", "f.o.m.o", "b_a_d_g_e", "5-t-r-3-4-k").
    for variant in (folded, deleeted):
        for run_match in _SPACED_LETTERS_RE.finditer(variant):
            run_collapsed = re.sub(r"[^a-z]+", "", run_match.group(1))
            if "xp" in run_collapsed:
                raise ValueError(
                    f"{field_name} violates X51 calm policy (obfuscated forbidden term: 'xp')"
                )
            for banned in _CALM_COLLAPSED_WORDS:
                if banned in run_collapsed:
                    raise ValueError(
                        f"{field_name} violates X51 calm policy (obfuscated forbidden term: {banned!r})"
                    )

        tokens = re.findall(r"[a-z0-9._'-]+", variant)
        for tok in tokens:
            collapsed = re.sub(r"[._'-]+", "", tok)
            for banned in _CALM_COLLAPSED_WORDS:
                if collapsed == banned or collapsed == banned + "s":
                    raise ValueError(
                        f"{field_name} violates X51 calm policy (obfuscated forbidden term: {banned!r})"
                    )

    return cleaned


# ---- W10 Safe AST Math & Read-Only Side Queries ---------------------------------------------

_SAFE_MATH_CONSTS: dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
}

def _safe_round(*args: int | float) -> int | float:
    """Bounded round(x[, ndigits]) preventing CPU DoS from huge ndigits or huge inputs."""
    if len(args) not in (1, 2):
        raise ValueError("round() expects 1 or 2 arguments")
    x = _check_finite_number(args[0])
    if abs(x) > MAX_ROUND_ABS:
        raise ValueError(f"round() value exceeds safe bound ({MAX_ROUND_ABS})")
    if len(args) == 1:
        return round(x)
    ndigits = args[1]
    if isinstance(ndigits, bool) or not isinstance(ndigits, int):
        raise ValueError("round() ndigits must be an integer")
    if not (-MAX_ROUND_NDIGITS <= ndigits <= MAX_ROUND_NDIGITS):
        raise ValueError(
            f"round() ndigits must be within [-{MAX_ROUND_NDIGITS}, {MAX_ROUND_NDIGITS}]"
        )
    return round(x, ndigits)


def _safe_abs(*args: int | float) -> int | float:
    if len(args) != 1:
        raise ValueError("abs() expects 1 argument")
    return abs(args[0])


def _safe_sqrt(*args: int | float) -> float:
    if len(args) != 1:
        raise ValueError("sqrt() expects 1 argument")
    x = _check_finite_number(args[0])
    if x < 0:
        raise ValueError("sqrt() domain error")
    return math.sqrt(x)


_SAFE_MATH_FUNCS: dict[str, Callable[..., int | float]] = {
    "abs": _safe_abs,
    "round": _safe_round,
    "min": min,
    "max": max,
    "sqrt": _safe_sqrt,
}


def _check_finite_number(val: int | float) -> int | float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError("expression must evaluate to a real number")
    if isinstance(val, int) and val.bit_length() > MAX_INT_BIT_LENGTH:
        raise ValueError("integer result exceeds safe precision limit")
    if isinstance(val, float) and not math.isfinite(val):
        raise ValueError("expression result is not finite")
    return val


def _eval_ast_node(node: ast.AST, depth: int = 0) -> int | float:
    if depth > MAX_AST_DEPTH:
        raise ValueError("expression nesting exceeds safe depth limit")

    if isinstance(node, ast.Expression):
        return _eval_ast_node(node.body, depth + 1)

    if isinstance(node, ast.Constant):
        val = node.value
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise ValueError(f"unsupported constant in expression: {type(val).__name__}")
        return _check_finite_number(val)

    if isinstance(node, ast.Name):
        if node.id in _SAFE_MATH_CONSTS:
            return _SAFE_MATH_CONSTS[node.id]
        raise ValueError(f"disallowed identifier in expression: {node.id!r}")

    if isinstance(node, ast.UnaryOp):
        operand = _eval_ast_node(node.operand, depth + 1)
        if isinstance(node.op, ast.UAdd):
            return _check_finite_number(+operand)
        if isinstance(node.op, ast.USub):
            return _check_finite_number(-operand)
        raise ValueError(f"disallowed unary operator: {type(node.op).__name__}")

    if isinstance(node, ast.BinOp):
        left = _eval_ast_node(node.left, depth + 1)
        right = _eval_ast_node(node.right, depth + 1)
        op = node.op
        if isinstance(op, ast.Add):
            return _check_finite_number(left + right)
        if isinstance(op, ast.Sub):
            return _check_finite_number(left - right)
        if isinstance(op, ast.Mult):
            res = left * right
            return _check_finite_number(res)
        if isinstance(op, ast.Div):
            if right == 0:
                raise ValueError("division by zero")
            return _check_finite_number(left / right)
        if isinstance(op, ast.FloorDiv):
            if right == 0:
                raise ValueError("division by zero")
            return _check_finite_number(left // right)
        if isinstance(op, ast.Mod):
            if right == 0:
                raise ValueError("modulo by zero")
            return _check_finite_number(left % right)
        if isinstance(op, ast.Pow):
            if abs(right) > MAX_POW_EXPONENT or abs(left) > MAX_POW_BASE:
                raise ValueError("exponentiation exceeds safe bounds")
            if left == 0 and right < 0:
                raise ValueError("division by zero")
            if left < 0 and isinstance(right, float) and not right.is_integer():
                raise ValueError("complex results are not supported")
            if abs(left) > 1 and right > 0:
                est_bits = float(right) * math.log2(float(abs(left)))
                if est_bits > MAX_INT_BIT_LENGTH:
                    raise ValueError("exponentiation result exceeds safe precision limit")
            try:
                res = left ** right
            except (OverflowError, ValueError, ZeroDivisionError) as exc:
                raise ValueError(f"exponentiation failed: {exc}") from exc
            return _check_finite_number(res)
        raise ValueError(f"disallowed binary operator: {type(op).__name__}")

    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _SAFE_MATH_FUNCS:
            raise ValueError("disallowed function call in expression")
        if node.keywords:
            raise ValueError("keyword arguments are not allowed in expressions")
        if not (1 <= len(node.args) <= 8):
            raise ValueError("invalid argument count in expression call")
        fn = _SAFE_MATH_FUNCS[node.func.id]
        args = [_eval_ast_node(arg, depth + 1) for arg in node.args]
        try:
            res = fn(*args)
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError(f"math function error: {exc}") from exc
        return _check_finite_number(res)

    raise ValueError(f"disallowed AST syntax in expression: {type(node).__name__}")


def safe_calc_expr(expr: str) -> int | float:
    """Evaluate a bounded arithmetic expression using pure AST walking (zero eval/exec)."""
    if not isinstance(expr, str) or not expr.strip():
        raise ValueError("expression must be a non-empty string")
    cleaned = expr.strip()
    if len(cleaned) > MAX_EXPR_CHARS:
        raise ValueError(f"expression exceeds maximum length ({MAX_EXPR_CHARS} chars)")
    try:
        tree = ast.parse(cleaned, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"invalid arithmetic syntax: {exc.msg}") from exc
    node_count = sum(1 for _ in ast.walk(tree))
    if node_count > MAX_AST_NODES:
        raise ValueError(f"expression too complex ({node_count} > {MAX_AST_NODES} AST nodes)")
    return _eval_ast_node(tree)


_DATE_PATTERNS = re.compile(
    r"(?:"
    r"\b\d{4}-\d{2}-\d{2}\b|"
    r"\b(?:0?[1-9]|1[0-2])/(?:0?[1-9]|[12]\d|3[01])/\d{4}\b|"
    r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|"
    r"Dec(?:ember)?)\s+\d{1,2},?\s+\d{4}\b|"
    r"\b\d{1,2}\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|"
    r"Dec(?:ember)?)\s+\d{4}\b"
    r")",
    re.IGNORECASE,
)

_CHECKLIST_LINE_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s*\[([ xX])\]\s*(.+?)\s*$")


def _extract_bounded_text(payload: Any, *, keys: tuple[str, ...] = ("text",)) -> str:
    if isinstance(payload, str):
        text = payload
    elif isinstance(payload, dict):
        text = None
        for k in keys:
            if k in payload:
                text = payload[k]
                break
        if not isinstance(text, str):
            raise ValueError(f"side task payload must contain string field {keys[0]!r}")
    else:
        raise ValueError("side task payload must be a string or dict")
    if len(text.encode("utf-8")) > MAX_SIDE_INPUT_BYTES:
        raise ValueError(f"side task input exceeds {MAX_SIDE_INPUT_BYTES} bytes")
    return text


def _execute_side_query(kind: str, payload: Any) -> dict[str, Any]:
    if kind == "word_count":
        text = _extract_bounded_text(payload)
        lines = text.splitlines()
        words = re.findall(r"\S+", text)
        non_empty = [ln for ln in lines if ln.strip()]
        return {
            "words": len(words),
            "lines": len(lines),
            "non_empty_lines": len(non_empty),
            "chars": len(text),
        }

    if kind == "extract_dates":
        text = _extract_bounded_text(payload)
        seen: set[str] = set()
        dates: list[str] = []
        for match in _DATE_PATTERNS.finditer(text):
            token = match.group(0).strip()
            if token not in seen:
                seen.add(token)
                dates.append(token)
        return {"dates": dates, "count": len(dates)}

    if kind == "summarize_lines":
        max_lines = 5
        if isinstance(payload, dict) and "max_lines" in payload:
            raw_ml = payload["max_lines"]
            if isinstance(raw_ml, bool) or not isinstance(raw_ml, int) or not (1 <= raw_ml <= 20):
                raise ValueError("max_lines must be an integer between 1 and 20")
            max_lines = raw_ml
        text = _extract_bounded_text(payload)
        all_lines = text.splitlines()
        non_empty = [ln.strip()[:200] for ln in all_lines if ln.strip()]
        summary = non_empty[:max_lines]
        return {
            "summary_lines": summary,
            "total_lines": len(all_lines),
            "non_empty_lines": len(non_empty),
            "truncated": len(non_empty) > max_lines,
        }

    if kind == "check_checklist":
        completed_items: list[str] = []
        pending_items: list[str] = []
        if isinstance(payload, dict) and "items" in payload:
            items = payload["items"]
            if not isinstance(items, list) or len(items) > 200:
                raise ValueError("checklist 'items' must be a list of at most 200 entries")
            for idx, item in enumerate(items):
                if not isinstance(item, dict) or not isinstance(item.get("text"), str) or not isinstance(item.get("done"), bool):
                    raise ValueError(f"invalid checklist item at index {idx}")
                label = item["text"].strip()
                if not label:
                    raise ValueError(f"empty checklist item text at index {idx}")
                if item["done"]:
                    completed_items.append(label)
                else:
                    pending_items.append(label)
        else:
            text = _extract_bounded_text(payload)
            for line in text.splitlines():
                m = _CHECKLIST_LINE_RE.match(line)
                if m:
                    mark, label = m.group(1), m.group(2).strip()
                    if mark.lower() == "x":
                        completed_items.append(label)
                    else:
                        pending_items.append(label)
        total = len(completed_items) + len(pending_items)
        return {
            "total": total,
            "completed": len(completed_items),
            "pending": len(pending_items),
            "completed_items": completed_items,
            "pending_items": pending_items,
            "all_done": total > 0 and len(pending_items) == 0,
        }

    if kind == "calc_expr":
        expr = _extract_bounded_text(payload, keys=("expr", "expression", "text"))
        val = safe_calc_expr(expr)
        return {"expression": expr.strip(), "value": val}

    raise ValueError(f"unsupported side task kind: {kind!r}; expected one of {SIDE_TASK_KINDS}")


# ---- Rank 24 Offline Local Mail / Message Thread Grouper & Follow-Up Drafts -----------------

_SUBJECT_PREFIX_RE = re.compile(r"^(?:\s*(?:re|fwd|fw|aw|sv)\s*:\s*)+", re.IGNORECASE)
_MSG_ID_TOKEN_RE = re.compile(r"<[^<>\s]+>")

_ACTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("todo", re.compile(r"\btodo\b", re.IGNORECASE)),
    ("action", re.compile(r"\baction\s*:", re.IGNORECASE)),
    ("please_send", re.compile(r"\bplease\s+send\b", re.IGNORECASE)),
    ("deadline_date", re.compile(r"\bby\s+\d{4}-\d{2}-\d{2}\b", re.IGNORECASE)),
)


def _normalize_subject(subject: str) -> tuple[str, str]:
    """Return (display_subject_without_re_fwd, normalized_lowercase_key)."""
    cleaned = re.sub(r"\s+", " ", subject).strip()
    stripped = _SUBJECT_PREFIX_RE.sub("", cleaned).strip()
    display = stripped if stripped else cleaned
    return display, display.lower()


def _normalize_msg_id(raw: str | None) -> str:
    if not raw:
        return ""
    s = raw.strip()
    m = _MSG_ID_TOKEN_RE.search(s)
    if m:
        return m.group(0).lower()
    return s.lower()


def _extract_msg_ids(raw: str | list[str] | None) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, list):
        out: list[str] = []
        for item in raw:
            if not isinstance(item, str):
                raise ValueError("references list must contain only strings")
            out.extend(_extract_msg_ids(item))
        return out
    if not isinstance(raw, str):
        raise ValueError("references must be a string or list of strings")
    found = [m.group(0).lower() for m in _MSG_ID_TOKEN_RE.finditer(raw)]
    if found:
        return found
    return [tok.strip().lower() for tok in raw.split() if tok.strip()]


def _extract_eml_body(msg: email.message.EmailMessage) -> str:
    if msg.is_multipart():
        parts: list[str] = []
        for part in msg.walk():
            if part.is_multipart():
                continue
            ctype = part.get_content_type()
            disp = str(part.get("Content-Disposition") or "").lower()
            if "attachment" in disp:
                continue
            if ctype == "text/plain":
                try:
                    content = part.get_content()
                except Exception:
                    raw_payload = part.get_payload(decode=True) or b""
                    content = raw_payload.decode("utf-8", errors="replace")
                if isinstance(content, str) and content.strip():
                    parts.append(content.strip())
        return "\n".join(parts)
    try:
        content = msg.get_content()
    except Exception:
        raw_payload = msg.get_payload(decode=True) or b""
        content = raw_payload.decode("utf-8", errors="replace")
    return content if isinstance(content, str) else ""


def _parse_sort_ts(date_str: str) -> float | None:
    if not date_str:
        return None
    try:
        dt = email.utils.parsedate_to_datetime(date_str)
        if dt is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            ts = float(dt.timestamp())
            if math.isfinite(ts):
                return ts
    except (IndexError, ValueError, TypeError, OSError, OverflowError, AttributeError):
        pass
    # Fallback ISO-8601 date / datetime prefix
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?)?", date_str.strip())
    if m:
        try:
            year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
            hour = int(m.group(4) or 0)
            minute = int(m.group(5) or 0)
            second = int(m.group(6) or 0)
            dt = datetime.datetime(
                year, month, day, hour, minute, second, tzinfo=datetime.timezone.utc
            )
            ts = float(dt.timestamp())
            if math.isfinite(ts):
                return ts
        except (IndexError, ValueError, TypeError, OSError, OverflowError, AttributeError):
            return None
    return None


def _normalize_offline_message(item: Any, index: int) -> dict[str, Any]:
    if isinstance(item, str):
        raw_bytes = item.encode("utf-8")
        if len(raw_bytes) > MAX_MAIL_MESSAGE_BYTES:
            raise ValueError(
                f"message[{index}] exceeds maximum size of {MAX_MAIL_MESSAGE_BYTES} bytes"
            )
        if not item.strip():
            raise ValueError(f"message[{index}] is empty")
        try:
            parser = email.parser.Parser(policy=email.policy.default)
            parsed = parser.parsestr(item)
            has_header = any(
                parsed.get(h)
                for h in ("Message-ID", "Subject", "From", "Date", "In-Reply-To", "References")
            )
            body = _extract_eml_body(parsed)
            msg_id = _normalize_msg_id(str(parsed.get("Message-ID") or ""))
            in_reply_to = _normalize_msg_id(str(parsed.get("In-Reply-To") or ""))
            refs = _extract_msg_ids(str(parsed.get("References") or ""))
            subject = str(parsed.get("Subject") or "").strip()
            sender = str(parsed.get("From") or "").strip()
            date_str = str(parsed.get("Date") or "").strip()
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"malformed email message: {type(exc).__name__}") from exc
        if not has_header and not body.strip():
            raise ValueError(f"message[{index}] could not be parsed as RFC-5322 email")
    elif isinstance(item, dict):
        try:
            serialized = json.dumps(item, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise ValueError(f"message[{index}] is not valid JSON data: {exc}") from exc
        if len(serialized) > MAX_MAIL_MESSAGE_BYTES:
            raise ValueError(
                f"message[{index}] exceeds maximum size of {MAX_MAIL_MESSAGE_BYTES} bytes"
            )
        for field in ("message_id", "in_reply_to", "subject", "sender", "date", "body"):
            val = item.get(field)
            if val is not None and not isinstance(val, str):
                raise ValueError(f"message[{index}].{field} must be a string")
        try:
            msg_id = _normalize_msg_id(item.get("message_id") or "")
            in_reply_to = _normalize_msg_id(item.get("in_reply_to") or "")
            refs = _extract_msg_ids(item.get("references"))
            subject = (item.get("subject") or "").strip()
            sender = (item.get("sender") or "").strip()
            date_str = (item.get("date") or "").strip()
            body = item.get("body") or ""
        except (IndexError, ValueError, TypeError, OSError, OverflowError) as exc:
            raise ValueError(f"message[{index}] has malformed message fields: {exc}") from exc
        if not any((msg_id, subject, sender, body.strip())):
            raise ValueError(f"message[{index}] must contain at least one non-empty field")
    else:
        raise ValueError(
            f"message[{index}] must be an RFC-5322 string or message dict (got {type(item).__name__})"
        )

    if not msg_id:
        digest = hashlib.sha256(
            f"{sender}|{subject}|{date_str}|{body}".encode("utf-8")
        ).hexdigest()[:12]
        msg_id = f"<local-{digest}@offline.local>"

    display_subj, norm_subj = _normalize_subject(subject)
    all_refs: list[str] = []
    for rid in ([in_reply_to] if in_reply_to else []) + refs:
        if rid and rid not in all_refs and rid != msg_id:
            all_refs.append(rid)

    return {
        "index": index,
        "message_id": msg_id,
        "in_reply_to": in_reply_to or None,
        "references": all_refs,
        "subject": subject,
        "display_subject": display_subj,
        "normalized_subject": norm_subj,
        "sender": sender,
        "date": date_str,
        "sort_ts": _parse_sort_ts(date_str),
        "body": body,
    }


def _extract_action_items(messages: list[dict[str, Any]]) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    seen: set[str] = set()
    for msg in messages:
        for raw_line in msg["body"].splitlines():
            line = raw_line.strip()
            if not line or line.startswith(">"):
                continue
            reasons: list[str] = []
            for label, rx in _ACTION_PATTERNS:
                if rx.search(line):
                    reasons.append(label)
            if line.endswith("?") and len(re.findall(r"[A-Za-z0-9]", line)) >= 2:
                reasons.append("question")
            if reasons:
                key = line.lower()
                if key not in seen:
                    seen.add(key)
                    items.append(
                        {
                            "source_message_id": msg["message_id"],
                            "sender": msg["sender"],
                            "text": line[:300],
                            "reasons": reasons,
                        }
                    )
    return items


def _build_local_draft(
    thread_id: str,
    display_subject: str,
    messages: list[dict[str, Any]],
    action_items: list[dict[str, Any]],
    *,
    profile_settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    latest = messages[-1]
    recipient = latest["sender"] or "(local recipient)"
    subj = f"Re: {display_subject}" if display_subject else "Re: (no subject)"

    lines = [
        f"Hi {recipient}," if latest["sender"] else "Hi,",
        "",
    ]
    if action_items:
        lines.append("Following up on the items from this thread:")
        for item in action_items:
            lines.append(f"- {item['text']}")
        lines.append("")
        lines.append("Please let me know if anything else is needed.")
    else:
        lines.append("Thanks for the update on this thread. I have noted the details.")
    lines.append("")
    lines.append("[Draft prepared offline — review and copy manually; sending is disabled per R2]")

    return {
        "thread_id": thread_id,
        "to": recipient,
        "subject": subj,
        "body": "\n".join(lines),
        "action_items": [item["text"] for item in action_items],
        "send_blocked": True,
        "accounts_enabled": get_accounts_enabled(profile_settings),
        "mail_offline_default": MAIL_OFFLINE_DEFAULT,
        "note": DRAFT_NOTE,
    }


def group_offline_messages(
    messages: list[dict[str, Any]] | list[str],
    *,
    profile_settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Group offline .eml/dict messages into threads, extract action items, and draft local replies."""
    if not isinstance(messages, list):
        raise ValueError("messages must be a list of RFC-5322 strings or message dicts")
    if len(messages) > MAX_MAIL_MESSAGES:
        raise ValueError(
            f"message batch size {len(messages)} exceeds MAX_MAIL_MESSAGES ({MAX_MAIL_MESSAGES})"
        )

    normalized = [_normalize_offline_message(item, idx) for idx, item in enumerate(messages)]
    n = len(normalized)

    # Disjoint-set union across message IDs, In-Reply-To/References, and normalized subjects.
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    by_msg_id: dict[str, int] = {}
    by_ref_id: dict[str, int] = {}
    by_subject: dict[str, int] = {}

    for i, msg in enumerate(normalized):
        mid = msg["message_id"]
        if mid in by_msg_id:
            union(i, by_msg_id[mid])
        else:
            by_msg_id[mid] = i
        if mid in by_ref_id:
            union(i, by_ref_id[mid])

        for ref in msg["references"]:
            if ref in by_msg_id:
                union(i, by_msg_id[ref])
            if ref in by_ref_id:
                union(i, by_ref_id[ref])
            else:
                by_ref_id[ref] = i

        subj_key = msg["normalized_subject"]
        if subj_key:
            if subj_key in by_subject:
                union(i, by_subject[subj_key])
            else:
                by_subject[subj_key] = i

    groups: dict[int, list[dict[str, Any]]] = {}
    for i, msg in enumerate(normalized):
        root = find(i)
        groups.setdefault(root, []).append(msg)

    threads: list[dict[str, Any]] = []
    drafts: list[dict[str, Any]] = []
    for root in sorted(groups.keys()):
        members = groups[root]
        members.sort(
            key=lambda m: (
                0 if m["sort_ts"] is not None else 1,
                m["sort_ts"] if m["sort_ts"] is not None else 0.0,
                m["message_id"],
                m["index"],
            )
        )
        display_subj = next((m["display_subject"] for m in members if m["display_subject"]), "")
        canonical_member_keys = sorted(
            f"{m['message_id']}|{m['normalized_subject']}|{m['sender']}|{m['date']}"
            for m in members
        )
        canonical_subjects = sorted(
            {m["normalized_subject"] for m in members if m["normalized_subject"]}
        )
        seed = "\n".join(canonical_member_keys) + "\n||" + "|".join(canonical_subjects)
        thread_id = "thr_" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]
        participants = sorted({m["sender"] for m in members if m["sender"]})
        action_items = _extract_action_items(members)
        draft = _build_local_draft(
            thread_id,
            display_subj,
            members,
            action_items,
            profile_settings=profile_settings,
        )
        drafts.append(draft)

        public_messages = [
            {
                "message_id": m["message_id"],
                "in_reply_to": m["in_reply_to"],
                "references": list(m["references"]),
                "subject": m["subject"],
                "sender": m["sender"],
                "date": m["date"],
                "body": m["body"],
            }
            for m in members
        ]
        threads.append(
            {
                "thread_id": thread_id,
                "subject": display_subj,
                "participants": participants,
                "message_count": len(public_messages),
                "messages": public_messages,
                "action_items": action_items,
                "draft_reply": draft,
            }
        )

    return {
        "ok": True,
        "mail_offline_default": MAIL_OFFLINE_DEFAULT,
        "accounts_enabled": get_accounts_enabled(profile_settings),
        "send_blocked": True,
        "message_count": n,
        "thread_count": len(threads),
        "threads": threads,
        "drafts": drafts,
        "note": DRAFT_NOTE,
    }


# ---- Persistent SQLite WAL Store (W10 Side-Tasks + Rank 16 Calm Milestones) -----------------


class SideTaskAndDraftStore:
    """Local SQLite WAL store for W10 side-task audits, Rank 24 offline drafts, and Rank 16 calm milestones."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
        clock: Callable[[], float] = time.time,
    ):
        raw = _reject_links(db_path)
        if raw.exists() and raw.is_dir():
            raw = _reject_links(raw / DEFAULT_DB_NAME)
        elif raw.suffix == "":
            # Treat extensionless non-existing path as a state directory (matching stage6 conventions).
            raw.mkdir(parents=True, exist_ok=True)
            raw = _reject_links(raw / DEFAULT_DB_NAME)
        else:
            raw.parent.mkdir(parents=True, exist_ok=True)
            _reject_links(raw)

        for suffix in ("-wal", "-shm"):
            sidecar = Path(f"{raw}{suffix}")
            if sidecar.exists() or sidecar.is_symlink():
                _reject_links(sidecar)

        self.path = raw
        self.busy_timeout_ms = int(busy_timeout_ms)
        self._clock = clock

        conn = self._conn()
        try:
            mode = conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]
            if str(mode).lower() != "wal":
                raise RuntimeError(f"WAL mode unavailable on {self.path} (got {mode!r})")
            conn.executescript(_SCHEMA)
        finally:
            conn.close()

    def _now(self, now_ts: float | None = None) -> float:
        return float(self._clock()) if now_ts is None else _validate_finite_ts(now_ts, "now_ts")

    def _conn(self) -> sqlite3.Connection:
        _reject_links(self.path)
        for suffix in ("-wal", "-shm"):
            sidecar = Path(f"{self.path}{suffix}")
            if sidecar.exists() or sidecar.is_symlink():
                _reject_links(sidecar)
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

    # ---- W10 Isolated Side-Task Runner ------------------------------------------------------

    def run_side_task(
        self,
        kind: str,
        payload: Any,
        *,
        foreground_state: Any = None,
        stop_latched: bool = False,
        guest_mode: bool = False,
        actor: str = "user",
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        """Run a bounded read-only side query without mutating foreground_state.

        - stop_latched=True raises PermissionError.
        - guest_mode=True runs strictly in memory with zero SQLite reads or writes.
        - Non-guest runs persist an audit row in SQLite WAL (BEGIN IMMEDIATE).
        """
        if stop_latched:
            raise PermissionError("side task refused: stop_latched is True")
        if not isinstance(kind, str) or kind not in SIDE_TASK_KINDS:
            raise ValueError(f"unsupported side task kind: {kind!r}; expected one of {SIDE_TASK_KINDS}")
        actor_clean = _require_nonempty_str(actor, "actor")

        fg_before = _snapshot_digest(foreground_state)
        result = _execute_side_query(kind, payload)
        fg_after = _snapshot_digest(foreground_state)
        if fg_before != fg_after:  # pragma: no cover - defensive invariant
            raise RuntimeError("foreground_state changed during isolated side task")

        now = self._now(now_ts)
        task_id = f"st_{secrets.token_hex(8)}"
        input_digest = _snapshot_digest({"kind": kind, "payload": payload})
        result_json = json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

        persisted = False
        if not guest_mode:
            conn = self._conn()
            try:
                conn.execute("BEGIN IMMEDIATE")
                try:
                    conn.execute(
                        "INSERT INTO side_tasks("
                        "task_id, kind, input_digest, result_json, "
                        "foreground_digest_before, foreground_digest_after, "
                        "foreground_untouched, actor, created_at"
                        ") VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)",
                        (
                            task_id,
                            kind,
                            input_digest,
                            result_json,
                            fg_before,
                            fg_after,
                            actor_clean,
                            now,
                        ),
                    )
                    conn.execute("COMMIT")
                    persisted = True
                except BaseException:
                    conn.execute("ROLLBACK")
                    raise
            finally:
                conn.close()

        return {
            "ok": True,
            "task_id": task_id,
            "kind": kind,
            "result": result,
            "foreground_untouched": True,
            "foreground_digest_before": fg_before,
            "foreground_digest_after": fg_after,
            "guest_mode": bool(guest_mode),
            "persisted": persisted,
            "created_at": now,
        }

    # ---- Rank 24 Convenience Wrapper --------------------------------------------------------

    @staticmethod
    def group_offline_messages(messages: list[dict[str, Any]] | list[str]) -> dict[str, Any]:
        """Strictly offline, account-free thread grouping and local reply drafting (R2)."""
        return group_offline_messages(messages)

    # ---- Rank 16 Calm Shared Personal Milestones & Skill Trees ------------------------------

    def add_milestone(
        self,
        domain: str,
        title: str,
        note: str = "",
        *,
        parent_id: str | None = None,
        state: str = "planned",
        shared_with: str | None = None,
        actor: str = "user",
        guest_mode: bool = False,
        stop_latched: bool = False,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        """Record a calm voluntary personal milestone or skill-tree node (M3 + X51 + B21)."""
        if stop_latched:
            raise PermissionError("milestone update refused: stop_latched is True")
        if guest_mode:
            raise PermissionError("guest_mode_forbidden: zero writes allowed in guest mode")
        check_actor(actor)

        domain_clean = validate_calm_text(domain, field_name="domain", max_len=32).lower()
        if domain_clean not in MILESTONE_DOMAINS:
            raise ValueError(
                f"invalid milestone domain {domain!r}; expected one of {MILESTONE_DOMAINS}"
            )
        title_clean = validate_calm_text(title, field_name="title", max_len=MAX_TITLE_CHARS)
        note_clean = validate_calm_text(
            note, field_name="note", allow_empty=True, max_len=MAX_NOTE_CHARS
        )
        if state not in MILESTONE_STATES:
            raise ValueError(f"invalid milestone state {state!r}; expected one of {MILESTONE_STATES}")
        shared_clean: str | None = None
        if shared_with is not None:
            shared_clean = validate_calm_text(
                shared_with, field_name="shared_with", max_len=MAX_SHARED_WITH_CHARS
            )

        pid_clean = _require_nonempty_str(parent_id, "parent_id") if parent_id is not None else None
        now = self._now(now_ts)
        completed_at = now if state == "completed" else None
        milestone_id = f"ms_{secrets.token_hex(8)}"

        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                if pid_clean is not None:
                    prow = conn.execute(
                        "SELECT milestone_id, domain FROM milestones WHERE milestone_id = ?",
                        (pid_clean,),
                    ).fetchone()
                    if prow is None:
                        raise ValueError(f"unknown parent_id: {pid_clean!r}")
                    if str(prow["domain"]) != domain_clean:
                        raise ValueError(
                            f"parent milestone {pid_clean!r} belongs to domain {prow['domain']!r}, not {domain_clean!r}"
                        )
                conn.execute(
                    "INSERT INTO milestones("
                    "milestone_id, domain, title, note, parent_id, state, shared_with, "
                    "created_at, updated_at, completed_at"
                    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        milestone_id,
                        domain_clean,
                        title_clean,
                        note_clean,
                        pid_clean,
                        state,
                        shared_clean,
                        now,
                        now,
                        completed_at,
                    ),
                )
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

        return {
            "ok": True,
            "milestone_id": milestone_id,
            "domain": domain_clean,
            "title": title_clean,
            "note": note_clean,
            "parent_id": pid_clean,
            "state": state,
            "shared_with": shared_clean,
            "created_at": now,
            "updated_at": now,
            "completed_at": completed_at,
        }

    def update_milestone(
        self,
        milestone_id: str,
        *,
        title: str | None = None,
        note: str | None = None,
        state: str | None = None,
        shared_with: str | None = None,
        actor: str = "user",
        guest_mode: bool = False,
        stop_latched: bool = False,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        """Update an existing calm milestone (M3 user-only, guest_mode refused, X51 scanned)."""
        if stop_latched:
            raise PermissionError("milestone update refused: stop_latched is True")
        if guest_mode:
            raise PermissionError("guest_mode_forbidden: zero writes allowed in guest mode")
        check_actor(actor)

        mid = _require_nonempty_str(milestone_id, "milestone_id")
        new_title = (
            validate_calm_text(title, field_name="title", max_len=MAX_TITLE_CHARS)
            if title is not None
            else None
        )
        new_note = (
            validate_calm_text(note, field_name="note", allow_empty=True, max_len=MAX_NOTE_CHARS)
            if note is not None
            else None
        )
        if state is not None and state not in MILESTONE_STATES:
            raise ValueError(f"invalid milestone state {state!r}; expected one of {MILESTONE_STATES}")
        new_shared = (
            validate_calm_text(shared_with, field_name="shared_with", max_len=MAX_SHARED_WITH_CHARS)
            if shared_with is not None
            else None
        )
        now = self._now(now_ts)

        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT * FROM milestones WHERE milestone_id = ?",
                    (mid,),
                ).fetchone()
                if row is None:
                    raise ValueError(f"unknown milestone_id: {mid!r}")

                eff_title = new_title if new_title is not None else str(row["title"])
                eff_note = new_note if new_note is not None else str(row["note"])
                eff_state = state if state is not None else str(row["state"])
                eff_shared = new_shared if shared_with is not None else row["shared_with"]
                if eff_state == "completed":
                    eff_completed_at = row["completed_at"] if row["completed_at"] is not None else now
                else:
                    eff_completed_at = None

                conn.execute(
                    "UPDATE milestones "
                    "SET title = ?, note = ?, state = ?, shared_with = ?, "
                    "updated_at = ?, completed_at = ? "
                    "WHERE milestone_id = ?",
                    (eff_title, eff_note, eff_state, eff_shared, now, eff_completed_at, mid),
                )
                conn.execute("COMMIT")
                out = {
                    "ok": True,
                    "milestone_id": mid,
                    "domain": str(row["domain"]),
                    "title": eff_title,
                    "note": eff_note,
                    "parent_id": row["parent_id"],
                    "state": eff_state,
                    "shared_with": eff_shared,
                    "created_at": float(row["created_at"]),
                    "updated_at": now,
                    "completed_at": eff_completed_at,
                }
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

        return out

    def list_milestones(self, domain: str | None = None) -> list[dict[str, Any]]:
        if domain is not None:
            domain_clean = domain.strip().lower()
            if domain_clean not in MILESTONE_DOMAINS:
                raise ValueError(f"invalid milestone domain {domain!r}")
        else:
            domain_clean = None

        conn = self._conn()
        try:
            if domain_clean is not None:
                rows = conn.execute(
                    "SELECT milestone_id, domain, title, note, parent_id, state, shared_with, "
                    "created_at, updated_at, completed_at "
                    "FROM milestones WHERE domain = ? ORDER BY created_at ASC, milestone_id ASC",
                    (domain_clean,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT milestone_id, domain, title, note, parent_id, state, shared_with, "
                    "created_at, updated_at, completed_at "
                    "FROM milestones ORDER BY created_at ASC, milestone_id ASC"
                ).fetchall()
        finally:
            conn.close()
        return [dict(r) for r in rows]

    def get_skill_tree(self, domain: str | None = None) -> dict[str, Any]:
        """Return calm hierarchical skill-tree progress grouped by domain (zero streaks/XP/badges)."""
        rows = self.list_milestones(domain=domain)
        by_domain: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            by_domain.setdefault(r["domain"], []).append(r)

        trees: dict[str, Any] = {}
        for dom in sorted(by_domain.keys()):
            dom_rows = by_domain[dom]
            nodes = {r["milestone_id"]: {**r, "children": []} for r in dom_rows}
            roots: list[dict[str, Any]] = []
            for r in dom_rows:
                node = nodes[r["milestone_id"]]
                pid = r["parent_id"]
                if pid and pid in nodes:
                    nodes[pid]["children"].append(node)
                else:
                    roots.append(node)
            completed = sum(1 for r in dom_rows if r["state"] == "completed")
            trees[dom] = {
                "domain": dom,
                "total_count": len(dom_rows),
                "completed_count": completed,
                "roots": roots,
            }

        return {
            "ok": True,
            "domains": trees,
            "total_milestones": len(rows),
        }

    def status(self, *, profile_settings: dict[str, Any] | None = None) -> dict[str, Any]:
        """Return read-only status snapshot of side tasks, calm milestones, and offline mail defaults."""
        conn = self._conn()
        try:
            st_rows = conn.execute(
                "SELECT task_id, kind, input_digest, result_json, "
                "foreground_digest_before, foreground_digest_after, "
                "foreground_untouched, actor, created_at "
                "FROM side_tasks ORDER BY created_at ASC, task_id ASC"
            ).fetchall()
            ms_rows = conn.execute(
                "SELECT milestone_id, domain, title, note, parent_id, state, shared_with, "
                "created_at, updated_at, completed_at "
                "FROM milestones ORDER BY created_at ASC, milestone_id ASC"
            ).fetchall()
        finally:
            conn.close()

        side_tasks = [
            {
                "task_id": str(r["task_id"]),
                "kind": str(r["kind"]),
                "input_digest": str(r["input_digest"]),
                "result": json.loads(str(r["result_json"])),
                "foreground_digest_before": str(r["foreground_digest_before"]),
                "foreground_digest_after": str(r["foreground_digest_after"]),
                "foreground_untouched": bool(r["foreground_untouched"]),
                "actor": str(r["actor"]),
                "created_at": float(r["created_at"]),
            }
            for r in st_rows
        ]
        milestones = [dict(r) for r in ms_rows]

        return {
            "ok": True,
            "side_tasks": side_tasks,
            "milestones": milestones,
            "mail_offline_default": MAIL_OFFLINE_DEFAULT,
            "accounts_enabled": get_accounts_enabled(profile_settings),
        }


__all__ = [
    "ACCOUNTS_ENABLED",
    "DATA_CLASS_MAX",
    "DEFAULT_BUSY_TIMEOUT_MS",
    "DEFAULT_DB_NAME",
    "DRAFT_NOTE",
    "HANDSFREE_LEVEL",
    "MAIL_OFFLINE_DEFAULT",
    "MAX_MAIL_MESSAGES",
    "MAX_MAIL_MESSAGE_BYTES",
    "MAX_SIDE_INPUT_BYTES",
    "MILESTONE_DOMAINS",
    "MILESTONE_STATES",
    "SIDE_TASK_KINDS",
    "SideTaskAndDraftStore",
    "get_accounts_enabled",
    "group_offline_messages",
    "safe_calc_expr",
    "validate_calm_text",
]
