"""Game Forge project schema, X51 calm-design checks, and strict path confinement.

Charter metadata:
- CHARTER_SECTION = "HIVE-361..400"
- HANDSFREE_LEVEL = "H0"
- DATA_CLASS_MAX = "P1"
- REGISTRY_ENTRY = "scaffold.game_forge"
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import secrets
import stat
from typing import Any
import unicodedata

from scaffold.v4_governance.retention import is_protected

VALID_GENRES: tuple[str, ...] = ("platformer", "topdown", "puzzle", "arcade")
VALID_EXPORTERS: tuple[str, ...] = ("html", "godot", "unity")
MAX_GRID_W = 64
MAX_GRID_H = 64
MAX_ENTITIES = 256
MAX_LEVELS = 16
MIN_GRID = 4
MIN_PAR_TICKS = 10
MAX_PAR_TICKS = 5000
MAX_TITLE_LEN = 80
MAX_LEVEL_ID_LEN = 64
MAX_NOTES_LEN = 500

CHARTER_SECTION = "HIVE-361..400"
HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"
REGISTRY_ENTRY = "scaffold.game_forge"

X51_BLOCKLIST: tuple[str, ...] = (
    "lootbox",
    "loot box",
    "gacha",
    "streak",
    "fomo",
    "limited time",
    "pay to win",
    "battle pass",
    "countdown timer",
    "energy refill",
    "daily login reward",
)

DEFAULT_PALETTE: dict[str, str] = {
    "bg": "#f4f1ea",
    "surface": "#e8e2d5",
    "grid": "#d7cfc0",
    "player": "#2d6a6a",
    "goal": "#4a7c59",
    "wall": "#495057",
    "hazard": "#b55239",
    "collectible": "#c59b27",
    "text": "#222629",
    "accent": "#3b6e8c",
}

DEFAULT_CONTROLS: dict[str, str] = {
    "up": "ArrowUp",
    "down": "ArrowDown",
    "left": "ArrowLeft",
    "right": "ArrowRight",
    "action": "Space",
    "pause": "p",
    "reset": "r",
}

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_KEY_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_SAFE_CONTROL_RE = re.compile(
    r"^(?:Arrow(?:Up|Down|Left|Right)|Space|Enter|Escape|Shift|Tab|Key[A-Z]|Digit[0-9]|[A-Za-z0-9])$"
)
_DRIVE_ROOT_SEG_RE = re.compile(r"^[A-Za-z]:$")
_SHORT_NAME_83_RE = re.compile(r"~\d+")
_SEP_RUN_RE = re.compile(r"[\s_\-./:,;|+*~`'\"\\]+")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_TOKEN_INNER_SEP_RE = re.compile(r"[\-_.]+")

_CONFUSABLES_MAP: dict[int, str] = str.maketrans({
    # Cyrillic lowercase & uppercase look-alikes
    "\u0430": "a", "\u0410": "a",
    "\u0432": "b", "\u0412": "b",
    "\u0435": "e", "\u0415": "e",
    "\u043a": "k", "\u041a": "k",
    "\u043c": "m", "\u041c": "m",
    "\u043d": "h", "\u041d": "h",
    "\u043e": "o", "\u041e": "o",
    "\u0440": "p", "\u0420": "p",
    "\u0441": "c", "\u0421": "c",
    "\u0442": "t", "\u0422": "t",
    "\u0443": "y", "\u0423": "y",
    "\u0445": "x", "\u0425": "x",
    "\u0455": "s", "\u0405": "s",
    "\u0456": "i", "\u0406": "i",
    "\u0458": "j", "\u0408": "j",
    "\u04cf": "l", "\u04c0": "l",
    # Greek lowercase & uppercase look-alikes
    "\u03b1": "a", "\u0391": "a",
    "\u03b2": "b", "\u0392": "b",
    "\u03b5": "e", "\u0395": "e",
    "\u0397": "h",
    "\u03b9": "i", "\u0399": "i",
    "\u03ba": "k", "\u039a": "k",
    "\u039c": "m",
    "\u03bd": "v", "\u039d": "n",
    "\u03bf": "o", "\u039f": "o",
    "\u03c1": "p", "\u03a1": "p",
    "\u03c4": "t", "\u03a4": "t",
    "\u03c5": "u", "\u03a5": "y",
    "\u03c7": "x", "\u03a7": "x",
    # Latin extended, small-cap, and Armenian look-alikes
    "\u0251": "a",
    "\u026a": "i",
    "\u1d18": "p",
    "\u0585": "o", "\u0555": "o",
})

_RESERVED_WIN_NAMES: frozenset[str] = frozenset({
    "CON",
    "PRN",
    "AUX",
    "NUL",
    "CONIN$",
    "CONOUT$",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
    "COM\u00b9",
    "COM\u00b2",
    "COM\u00b3",
    "LPT\u00b9",
    "LPT\u00b2",
    "LPT\u00b3",
})

_X51_NORMALIZED: tuple[tuple[str, str, str], ...] = tuple(
    (
        term,
        _SEP_RUN_RE.sub(" ", term.lower()).strip(),
        _NON_ALNUM_RE.sub("", term.lower()),
    )
    for term in X51_BLOCKLIST
)

_X51_PATTERNS: tuple[tuple[str, re.Pattern[str], re.Pattern[str] | None], ...] = tuple(
    (
        raw_term,
        re.compile(rf"(?<![a-z0-9]){re.escape(term_spaced)}(?![a-z0-9])"),
        (
            re.compile(rf"(?<![a-z0-9]){re.escape(term_compact)}(?![a-z0-9])")
            if term_compact
            else None
        ),
    )
    for raw_term, term_spaced, term_compact in _X51_NORMALIZED
)


class GameForgeError(ValueError):
    """Raised when a game project schema or exporter input is invalid."""


class ProtectedGamePathError(PermissionError):
    """Raised when a raw or resolved path targets a protected owner asset or root."""


class UnsafeGamePathError(ValueError):
    """Raised when a path escapes confinement or uses unsafe filesystem features."""


class CalmDesignError(ValueError):
    """Raised when game text triggers the X51 dark-pattern blocklist."""


# ---------------------------------------------------------------------------
# Text normalization & X51 calm-design validation
# ---------------------------------------------------------------------------

def _has_control_or_nul(raw: str) -> bool:
    return any(
        ord(ch) < 32 or ord(ch) == 127 or unicodedata.category(ch) == "Cc"
        for ch in raw
    )


def _has_bidi_or_zero_width(raw: str) -> bool:
    for ch in raw:
        cp = ord(ch)
        if (
            0x200B <= cp <= 0x200F
            or 0x202A <= cp <= 0x202E
            or 0x2060 <= cp <= 0x2069
            or cp == 0xFEFF
        ):
            return True
    return False


def _collapse_single_char_runs(spaced: str) -> str:
    out: list[str] = []
    run: list[str] = []
    for tok in spaced.split():
        if len(tok) == 1:
            run.append(tok)
        else:
            if run:
                out.append("".join(run))
                run = []
            out.append(tok)
    if run:
        out.append("".join(run))
    return " ".join(out)


def _normalize_for_calm_check(text: str) -> tuple[str, list[str], str]:
    decomposed = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", text))
    cleaned_chars: list[str] = []
    for ch in decomposed:
        cp = ord(ch)
        cat = unicodedata.category(ch)
        if (
            cat == "Cf"
            or cat.startswith("M")
            or 0x200B <= cp <= 0x200F
            or 0x202A <= cp <= 0x202E
            or 0x2060 <= cp <= 0x206F
            or cp in (0x00AD, 0xFEFF)
        ):
            continue
        cleaned_chars.append(ch)
    folded = "".join(cleaned_chars).translate(_CONFUSABLES_MAP).casefold()
    spaced = _SEP_RUN_RE.sub(" ", folded).strip()
    tokens = [_TOKEN_INNER_SEP_RE.sub("", tok) for tok in folded.split()]
    collapsed = _collapse_single_char_runs(spaced)
    return spaced, tokens, collapsed


def _check_calm_text(text: str, *, field_name: str) -> None:
    spaced, tokens, collapsed = _normalize_for_calm_check(text)
    for raw_term, pat_spaced, pat_compact in _X51_PATTERNS:
        if pat_spaced.search(spaced):
            raise CalmDesignError(
                f"X51 dark-pattern term {raw_term!r} rejected in {field_name}"
            )
        if pat_compact is not None and any(pat_compact.search(tok) for tok in tokens):
            raise CalmDesignError(
                f"X51 dark-pattern term {raw_term!r} rejected in {field_name}"
            )
        if pat_spaced.search(collapsed) or (
            pat_compact is not None and pat_compact.search(collapsed)
        ):
            raise CalmDesignError(
                f"X51 dark-pattern term {raw_term!r} rejected in {field_name}"
            )


def _require_text(
    value: Any,
    *,
    field_name: str,
    max_len: int,
    allow_empty: bool = False,
    check_calm: bool = False,
) -> str:
    if not isinstance(value, str):
        raise GameForgeError(f"{field_name} must be a string")
    if check_calm:
        _check_calm_text(value, field_name=field_name)
    if _has_control_or_nul(value):
        raise GameForgeError(f"{field_name} must not contain control characters")
    if _has_bidi_or_zero_width(value):
        raise GameForgeError(f"{field_name} must not contain BiDi or zero-width characters")
    stripped = value.strip()
    if not allow_empty and not stripped:
        raise GameForgeError(f"{field_name} must not be empty")
    if len(stripped) > max_len:
        raise GameForgeError(f"{field_name} exceeds maximum length {max_len}")
    return stripped


def _require_int(value: Any, *, field_name: str, lo: int, hi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise GameForgeError(f"{field_name} must be an integer (not bool)")
    if value < lo or value > hi:
        raise GameForgeError(f"{field_name} must be between {lo} and {hi}, got {value}")
    return value


def _validate_coord(
    value: Any,
    *,
    field_name: str,
    grid_w: int,
    grid_h: int,
) -> tuple[int, int]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise GameForgeError(f"{field_name} must be a [x, y] pair")
    x = _require_int(value[0], field_name=f"{field_name}[0]", lo=0, hi=grid_w - 1)
    y = _require_int(value[1], field_name=f"{field_name}[1]", lo=0, hi=grid_h - 1)
    return (x, y)


def _validate_coord_list(
    raw_list: Any,
    *,
    field_name: str,
    grid_w: int,
    grid_h: int,
) -> list[tuple[int, int]]:
    if raw_list is None:
        return []
    if not isinstance(raw_list, list):
        raise GameForgeError(f"{field_name} must be a list of [x, y] pairs")
    if len(raw_list) > MAX_ENTITIES:
        raise GameForgeError(f"{field_name} exceeds maximum entity count {MAX_ENTITIES}")
    out: list[tuple[int, int]] = []
    for idx, item in enumerate(raw_list):
        out.append(
            _validate_coord(
                item,
                field_name=f"{field_name}[{idx}]",
                grid_w=grid_w,
                grid_h=grid_h,
            )
        )
    return out


# ---------------------------------------------------------------------------
# Project validation & built-in calm sample projects
# ---------------------------------------------------------------------------

def validate_game_project(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize a deterministic game project dictionary."""
    if not isinstance(raw, dict):
        raise GameForgeError("project must be a dictionary")

    title = _require_text(
        raw.get("title"),
        field_name="title",
        max_len=MAX_TITLE_LEN,
        check_calm=True,
    )

    genre = raw.get("genre")
    if not isinstance(genre, str) or genre not in VALID_GENRES:
        raise GameForgeError(f"genre must be one of {VALID_GENRES!r}, got {genre!r}")

    grid_w = _require_int(raw.get("grid_w"), field_name="grid_w", lo=MIN_GRID, hi=MAX_GRID_W)
    grid_h = _require_int(raw.get("grid_h"), field_name="grid_h", lo=MIN_GRID, hi=MAX_GRID_H)

    description = ""
    if "description" in raw and raw["description"] is not None:
        description = _require_text(
            raw["description"],
            field_name="description",
            max_len=MAX_NOTES_LEN,
            allow_empty=True,
            check_calm=True,
        )

    notes = ""
    if "notes" in raw and raw["notes"] is not None:
        notes = _require_text(
            raw["notes"],
            field_name="notes",
            max_len=MAX_NOTES_LEN,
            allow_empty=True,
            check_calm=True,
        )

    raw_levels = raw.get("levels")
    if not isinstance(raw_levels, list) or not (1 <= len(raw_levels) <= MAX_LEVELS):
        raise GameForgeError(f"levels must be a list of length 1..{MAX_LEVELS}")

    levels: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for idx, lvl in enumerate(raw_levels):
        prefix = f"levels[{idx}]"
        if not isinstance(lvl, dict):
            raise GameForgeError(f"{prefix} must be a dictionary")

        lvl_id = _require_text(
            lvl.get("id"),
            field_name=f"{prefix}.id",
            max_len=MAX_LEVEL_ID_LEN,
        )
        if lvl_id in seen_ids:
            raise GameForgeError(f"duplicate level id: {lvl_id!r}")
        seen_ids.add(lvl_id)

        lvl_name = _require_text(
            lvl.get("name"),
            field_name=f"{prefix}.name",
            max_len=MAX_TITLE_LEN,
            check_calm=True,
        )

        spawn = _validate_coord(
            lvl.get("spawn"),
            field_name=f"{prefix}.spawn",
            grid_w=grid_w,
            grid_h=grid_h,
        )
        goal = _validate_coord(
            lvl.get("goal"),
            field_name=f"{prefix}.goal",
            grid_w=grid_w,
            grid_h=grid_h,
        )
        walls = _validate_coord_list(
            lvl.get("walls"),
            field_name=f"{prefix}.walls",
            grid_w=grid_w,
            grid_h=grid_h,
        )
        hazards = _validate_coord_list(
            lvl.get("hazards"),
            field_name=f"{prefix}.hazards",
            grid_w=grid_w,
            grid_h=grid_h,
        )
        collectibles = _validate_coord_list(
            lvl.get("collectibles"),
            field_name=f"{prefix}.collectibles",
            grid_w=grid_w,
            grid_h=grid_h,
        )

        total_entities = 2 + len(walls) + len(hazards) + len(collectibles)
        if total_entities > MAX_ENTITIES:
            raise GameForgeError(
                f"{prefix} has {total_entities} entities, exceeding MAX_ENTITIES={MAX_ENTITIES}"
            )

        wall_set = set(walls)
        hazard_set = set(hazards)
        if spawn in hazard_set:
            raise GameForgeError(f"{prefix}: spawn {list(spawn)} overlaps hazard")
        if spawn in wall_set:
            raise GameForgeError(f"{prefix}: spawn {list(spawn)} overlaps wall")
        if goal in wall_set:
            raise GameForgeError(f"{prefix}: goal {list(goal)} overlaps wall")
        if goal in hazard_set:
            raise GameForgeError(f"{prefix}: goal {list(goal)} overlaps hazard")

        par_ticks = _require_int(
            lvl.get("par_ticks"),
            field_name=f"{prefix}.par_ticks",
            lo=MIN_PAR_TICKS,
            hi=MAX_PAR_TICKS,
        )

        lvl_entry: dict[str, Any] = {
            "id": lvl_id,
            "name": lvl_name,
            "spawn": [spawn[0], spawn[1]],
            "goal": [goal[0], goal[1]],
            "walls": [[x, y] for x, y in dict.fromkeys(walls)],
            "hazards": [[x, y] for x, y in dict.fromkeys(hazards)],
            "collectibles": [
                [x, y]
                for x, y in dict.fromkeys(collectibles)
                if (x, y) not in wall_set and (x, y) not in hazard_set
            ],
            "par_ticks": par_ticks,
        }
        if "description" in lvl and lvl["description"] is not None:
            lvl_entry["description"] = _require_text(
                lvl["description"],
                field_name=f"{prefix}.description",
                max_len=MAX_NOTES_LEN,
                allow_empty=True,
                check_calm=True,
            )
        if "notes" in lvl and lvl["notes"] is not None:
            lvl_entry["notes"] = _require_text(
                lvl["notes"],
                field_name=f"{prefix}.notes",
                max_len=MAX_NOTES_LEN,
                allow_empty=True,
                check_calm=True,
            )
        levels.append(lvl_entry)

    palette = dict(DEFAULT_PALETTE)
    raw_palette = raw.get("palette")
    if raw_palette is not None:
        if not isinstance(raw_palette, dict):
            raise GameForgeError("palette must be a dictionary")
        for key, color in raw_palette.items():
            if not isinstance(key, str) or not _KEY_NAME_RE.fullmatch(key):
                raise GameForgeError(f"invalid palette key: {key!r}")
            if not isinstance(color, str) or not _HEX_COLOR_RE.fullmatch(color):
                raise GameForgeError(f"palette[{key!r}] must be #RRGGBB hex, got {color!r}")
            palette[key] = color.lower()

    controls = dict(DEFAULT_CONTROLS)
    raw_controls = raw.get("controls")
    if raw_controls is not None:
        if not isinstance(raw_controls, dict):
            raise GameForgeError("controls must be a dictionary")
        for action, key_binding in raw_controls.items():
            if not isinstance(action, str) or not _KEY_NAME_RE.fullmatch(action):
                raise GameForgeError(f"invalid control action name: {action!r}")
            if not isinstance(key_binding, str) or not _SAFE_CONTROL_RE.fullmatch(key_binding):
                raise GameForgeError(
                    f"controls[{action!r}] must be alphanumeric or Arrow*, got {key_binding!r}"
                )
            controls[action] = key_binding

    normalized: dict[str, Any] = {
        "schema_version": 1,
        "title": title,
        "genre": genre,
        "grid_w": grid_w,
        "grid_h": grid_h,
        "levels": levels,
        "palette": palette,
        "controls": controls,
    }
    if description:
        normalized["description"] = description
    if notes:
        normalized["notes"] = notes
    return normalized


def default_sample_project(genre: str = "platformer") -> dict[str, Any]:
    """Return a guaranteed winnable, validated calm sample project for the given genre."""
    if not isinstance(genre, str) or genre not in VALID_GENRES:
        raise GameForgeError(f"genre must be one of {VALID_GENRES!r}, got {genre!r}")

    if genre == "platformer":
        floor_walls = [[x, 9] for x in range(16)]
        raw: dict[str, Any] = {
            "title": "Meadow Hop",
            "genre": "platformer",
            "grid_w": 16,
            "grid_h": 10,
            "description": "A calm stroll across sunlit stepping stones.",
            "levels": [
                {
                    "id": "meadow-1",
                    "name": "Morning Clearing",
                    "spawn": [1, 8],
                    "goal": [14, 8],
                    "walls": [*floor_walls, [5, 8], [6, 7], [10, 8]],
                    "hazards": [[8, 8]],
                    "collectibles": [[4, 7], [6, 6], [12, 7]],
                    "par_ticks": 40,
                },
                {
                    "id": "meadow-2",
                    "name": "Clover Ridge",
                    "spawn": [1, 8],
                    "goal": [14, 6],
                    "walls": [
                        *floor_walls,
                        [4, 8],
                        [5, 8],
                        [8, 7],
                        [9, 7],
                        [12, 7],
                        [13, 7],
                        [14, 7],
                    ],
                    "hazards": [[6, 8], [10, 8]],
                    "collectibles": [[4, 7], [8, 6], [13, 6]],
                    "par_ticks": 55,
                },
            ],
        }
    elif genre == "topdown":
        border = (
            [[x, 0] for x in range(12)]
            + [[x, 11] for x in range(12)]
            + [[0, y] for y in range(1, 11)]
            + [[11, y] for y in range(1, 11)]
        )
        raw = {
            "title": "Lantern Garden",
            "genre": "topdown",
            "grid_w": 12,
            "grid_h": 12,
            "description": "Explore quiet courtyard paths and light the archway.",
            "levels": [
                {
                    "id": "garden-1",
                    "name": "Courtyard Walk",
                    "spawn": [2, 2],
                    "goal": [9, 9],
                    "walls": [*border, [4, 2], [4, 3], [4, 4], [7, 7], [7, 8]],
                    "hazards": [[6, 3], [3, 8]],
                    "collectibles": [[2, 5], [6, 6], [9, 4]],
                    "par_ticks": 35,
                },
                {
                    "id": "garden-2",
                    "name": "Pond Bridge",
                    "spawn": [1, 5],
                    "goal": [10, 5],
                    "walls": [*border, [5, 1], [5, 2], [5, 3], [5, 8], [5, 9], [5, 10]],
                    "hazards": [[3, 2], [8, 9]],
                    "collectibles": [[3, 5], [6, 5], [8, 4]],
                    "par_ticks": 40,
                },
            ],
        }
    elif genre == "puzzle":
        raw = {
            "title": "Pebble Path",
            "genre": "puzzle",
            "grid_w": 10,
            "grid_h": 10,
            "description": "Step thoughtfully through stone alcoves.",
            "levels": [
                {
                    "id": "pebble-1",
                    "name": "First Turn",
                    "spawn": [1, 1],
                    "goal": [8, 8],
                    "walls": [[3, 0], [3, 1], [3, 2], [3, 3], [6, 6], [6, 7], [6, 8], [6, 9]],
                    "hazards": [[1, 6], [8, 2]],
                    "collectibles": [[1, 4], [5, 5], [8, 5]],
                    "par_ticks": 30,
                },
                {
                    "id": "pebble-2",
                    "name": "Spiral Alcove",
                    "spawn": [1, 8],
                    "goal": [8, 1],
                    "walls": [[2, 2], [3, 2], [4, 2], [5, 5], [6, 5], [7, 5]],
                    "hazards": [[4, 7], [2, 4]],
                    "collectibles": [[1, 2], [4, 4], [8, 3]],
                    "par_ticks": 45,
                },
            ],
        }
    else:  # arcade
        raw = {
            "title": "Harbor Drift",
            "genre": "arcade",
            "grid_w": 14,
            "grid_h": 10,
            "description": "Guide the skiff between harbor buoys at your own pace.",
            "levels": [
                {
                    "id": "harbor-1",
                    "name": "Calm Channel",
                    "spawn": [1, 5],
                    "goal": [12, 4],
                    "walls": [[4, 2], [4, 7], [8, 3], [8, 6]],
                    "hazards": [[6, 1], [6, 8], [10, 7]],
                    "collectibles": [[3, 5], [6, 4], [10, 4]],
                    "par_ticks": 30,
                },
                {
                    "id": "harbor-2",
                    "name": "Lighthouse Cove",
                    "spawn": [1, 8],
                    "goal": [12, 1],
                    "walls": [[3, 4], [4, 4], [7, 2], [7, 6], [10, 5]],
                    "hazards": [[5, 8], [9, 1], [9, 7]],
                    "collectibles": [[2, 6], [6, 4], [11, 3]],
                    "par_ticks": 45,
                },
            ],
        }

    return validate_game_project(raw)


# ---------------------------------------------------------------------------
# Strict workspace confinement & atomic write
# ---------------------------------------------------------------------------

def _has_unc_or_device_prefix(raw: str) -> bool:
    norm = raw.replace("\\", "/")
    upper = norm.upper()
    return (
        upper.startswith(("//?/", "//./", "/??/"))
        or upper in ("//?", "//.", "/??")
        or norm.startswith("//")
        or "GLOBALROOT" in upper
    )


def _path_is_link(p: Path) -> bool:
    reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    try:
        if p.is_symlink() or os.path.islink(p):
            return True
    except OSError:
        return True
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    if stat.S_ISLNK(st.st_mode):
        return True
    return bool(getattr(st, "st_file_attributes", 0) & reparse_attr)


def _reject_links_between(candidate: Path, stop_at: Path | None = None) -> None:
    stop_norm = os.path.normcase(str(stop_at)) if stop_at is not None else None
    for q in (candidate, *candidate.parents):
        if _path_is_link(q):
            raise UnsafeGamePathError(f"symlink/junction refused: {q}")
        if stop_norm is not None and os.path.normcase(str(q)) == stop_norm:
            break


def _extract_checked_segments(raw: str, root: Path) -> list[str]:
    raw_norm = raw.replace("\\", "/")
    root_norm = str(root).replace("\\", "/").rstrip("/")
    raw_cmp = os.path.normcase(raw_norm)
    root_cmp = os.path.normcase(root_norm)
    if raw_cmp == root_cmp:
        return []
    if raw_cmp.startswith(root_cmp + "/"):
        tail = raw_norm[len(root_norm) + 1 :]
        return [s for s in tail.split("/") if s != ""]
    return [s for s in raw_norm.split("/") if s != ""]


def _validate_filename_segments(segments: list[str], *, raw_for_err: str) -> None:
    for idx, seg in enumerate(segments):
        if not seg or seg == ".":
            continue
        if idx == 0 and _DRIVE_ROOT_SEG_RE.fullmatch(seg):
            continue
        if _has_bidi_or_zero_width(seg):
            raise UnsafeGamePathError(f"BiDi or zero-width character rejected: {seg!r}")
        if seg == ".." or seg.strip(" ") == "..":
            raise UnsafeGamePathError(f"path traversal rejected: {raw_for_err!r}")
        if seg.endswith(".") or seg.endswith(" "):
            raise UnsafeGamePathError(f"trailing dot or space rejected: {seg!r}")
        base_raw = seg.split(".", 1)[0].rstrip(" ").upper()
        base_nfkc = unicodedata.normalize("NFKC", base_raw).rstrip(" ").upper()
        if base_raw in _RESERVED_WIN_NAMES or base_nfkc in _RESERVED_WIN_NAMES:
            raise UnsafeGamePathError(f"Windows reserved device name rejected: {seg!r}")
        if _SHORT_NAME_83_RE.search(seg):
            raise UnsafeGamePathError(f"8.3 short-name pattern rejected: {seg!r}")


def _assert_not_hardlink_file(path: Path) -> None:
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return
    except OSError as exc:
        raise UnsafeGamePathError(f"unable to lstat path {path}: {exc}") from exc
    if stat.S_ISLNK(st.st_mode) or _path_is_link(path):
        raise UnsafeGamePathError(f"symlink/junction refused: {path}")
    if stat.S_ISREG(st.st_mode) and st.st_nlink > 1:
        raise UnsafeGamePathError(f"hardlinked file refused (st_nlink={st.st_nlink}): {path}")


def _validate_root(workspace_root: str | os.PathLike[str]) -> Path:
    if workspace_root is None:
        raise UnsafeGamePathError("workspace_root is required")
    raw_root_str = os.fspath(workspace_root)
    if (
        not isinstance(raw_root_str, str)
        or not raw_root_str.strip()
        or _has_control_or_nul(raw_root_str)
        or _has_bidi_or_zero_width(raw_root_str)
    ):
        raise UnsafeGamePathError("invalid workspace_root")
    if _has_unc_or_device_prefix(raw_root_str):
        raise UnsafeGamePathError(f"UNC/device workspace_root refused: {raw_root_str!r}")
    if is_protected(raw_root_str):
        raise ProtectedGamePathError(f"protected workspace_root refused: {raw_root_str!r}")
    raw_root_path = Path(raw_root_str)
    if _path_is_link(raw_root_path):
        raise UnsafeGamePathError(f"symlink/junction workspace_root refused: {raw_root_path}")
    try:
        root = raw_root_path.resolve(strict=True)
    except OSError as exc:
        raise UnsafeGamePathError(f"workspace_root does not exist: {raw_root_str!r}") from exc
    if not root.is_dir():
        raise UnsafeGamePathError(f"workspace_root is not a directory: {root}")
    if is_protected(str(root)):
        raise ProtectedGamePathError(f"protected workspace_root refused: {root}")
    return root


def confine_game_path(
    path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    must_exist: bool = False,
    allow_dir: bool = False,
) -> Path:
    """Confine a path strictly inside workspace_root with Windows/POSIX safety checks."""
    root = _validate_root(workspace_root)

    if path is None:
        raise UnsafeGamePathError("path is required")
    raw = os.fspath(path)
    if not isinstance(raw, str) or not raw.strip():
        raise UnsafeGamePathError("empty path rejected")
    if _has_control_or_nul(raw):
        raise UnsafeGamePathError(f"control or NUL character rejected in path: {raw!r}")
    if _has_bidi_or_zero_width(raw):
        raise UnsafeGamePathError(f"BiDi or zero-width character rejected in path: {raw!r}")
    if _has_unc_or_device_prefix(raw):
        raise UnsafeGamePathError(f"UNC/device path refused: {raw!r}")
    if is_protected(raw):
        raise ProtectedGamePathError(f"protected asset path refused: {raw!r}")

    has_drive_prefix = (
        len(raw) >= 3
        and raw[0].isascii()
        and raw[0].isalpha()
        and raw[1] == ":"
        and raw[2] in ("\\", "/")
    )
    colon_tail = raw[2:] if has_drive_prefix else raw
    if ":" in colon_tail:
        raise UnsafeGamePathError(f"alternate data stream or colon path rejected: {raw!r}")

    raw_segments = _extract_checked_segments(raw, root)
    _validate_filename_segments(raw_segments, raw_for_err=raw)

    raw_path = Path(raw)
    candidate = raw_path if raw_path.is_absolute() else (root / raw_path)
    if raw_path.is_absolute():
        _reject_links_between(candidate)
    else:
        _reject_links_between(candidate, stop_at=root)

    try:
        resolved = candidate.resolve(strict=must_exist)
    except FileNotFoundError as exc:
        raise UnsafeGamePathError(f"path does not exist: {raw!r}") from exc
    except OSError as exc:
        raise UnsafeGamePathError(f"unable to resolve path {raw!r}: {exc}") from exc

    if not resolved.is_relative_to(root):
        raise UnsafeGamePathError(f"path escapes workspace_root: {raw!r}")

    rel_posix = resolved.relative_to(root).as_posix()
    if is_protected(str(resolved)) or is_protected(rel_posix):
        raise ProtectedGamePathError(f"protected asset path refused: {resolved}")

    if rel_posix != ".":
        _validate_filename_segments(
            list(resolved.relative_to(root).parts),
            raw_for_err=str(resolved),
        )
    elif not allow_dir:
        raise UnsafeGamePathError(f"directory path not allowed: {resolved}")

    if _path_is_link(resolved):
        raise UnsafeGamePathError(f"symlink/junction resolved path refused: {resolved}")

    if must_exist and not resolved.exists():
        raise UnsafeGamePathError(f"path does not exist: {resolved}")

    _assert_not_hardlink_file(resolved)
    if resolved.exists() and not allow_dir and resolved.is_dir():
        raise UnsafeGamePathError(f"destination is a directory, not a file: {resolved}")

    return resolved


def write_text_atomic_confined(
    dst: Path,
    text: str,
    *,
    workspace_root: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Atomically write UTF-8 text to a confined non-link, non-hardlink, non-protected path."""
    if not isinstance(text, str):
        raise GameForgeError("text content must be a string")

    target = Path(dst)
    if workspace_root is not None:
        target = confine_game_path(target, workspace_root, must_exist=False, allow_dir=False)
    else:
        raw = str(target)
        if not raw.strip() or _has_control_or_nul(raw) or _has_bidi_or_zero_width(raw):
            raise UnsafeGamePathError(f"invalid destination path: {raw!r}")
        if _has_unc_or_device_prefix(raw):
            raise UnsafeGamePathError(f"UNC/device path refused: {raw!r}")
        if is_protected(raw):
            raise ProtectedGamePathError(f"protected asset path refused: {raw!r}")
        _reject_links_between(target)
        _assert_not_hardlink_file(target)
        if target.exists() and target.is_dir():
            raise UnsafeGamePathError(f"destination is a directory, not a file: {target}")

    data = text.encode("utf-8")
    digest = hashlib.sha256(data).hexdigest()

    parent = target.parent
    parent.mkdir(parents=True, exist_ok=True)
    _reject_links_between(parent, stop_at=Path(workspace_root).resolve() if workspace_root else None)

    flags = (
        os.O_CREAT
        | os.O_EXCL
        | os.O_WRONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_BINARY", 0)
    )
    tmp_path = parent / f".{target.name}.{secrets.token_hex(8)}.tmp"
    fd: int | None = None
    try:
        fd = os.open(str(tmp_path), flags, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fd = None
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())

        if is_protected(str(target)):
            raise ProtectedGamePathError(f"protected asset path refused: {target}")
        _assert_not_hardlink_file(target)
        if target.exists() and target.is_dir():
            raise UnsafeGamePathError(f"destination is a directory, not a file: {target}")

        os.replace(str(tmp_path), str(target))
    except BaseException:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    return {
        "path": str(target),
        "bytes": len(data),
        "sha256": digest,
    }
