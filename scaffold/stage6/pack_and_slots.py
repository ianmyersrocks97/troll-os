"""Spec v4 W07a / W12: Dynamic YAML pack loader, World Mapper, and cosmetic-only Slot Editor.

Covers TS-AC1/2/7/8/9, T06, T51, T55, X51:
- Loads all 21 positions, 14 places, 9 domains, editions, and all theme_packs dynamically
  from ``scaffold/config/pantheon_slots.yaml`` using a strict duplicate-key-refusing SafeLoader.
- Theme packs and user custom labels are cosmetic display names ONLY: they can never alter
  ``lock``, ``required``, ``advanced``, ``key``, ``region``, ``permission``, ``level``, or ``recipe``.
- Builds region-grouped menus honoring edition tiers while guaranteeing all 7 required controls
  (``stop``, ``permissions``, ``activity``, ``memory``, ``data_export``, ``limits``, ``why_result``)
  remain reachable at ``edition.butler`` (T55).
- Persists user cosmetic slot labels in SQLite WAL (``stage6_slot_labels.sqlite``,
  ``synchronous=FULL``, ``BEGIN IMMEDIATE``), enforcing M3 user-only actor, fail-closed Guest Mode
  refusal, T51 scoped slot IDs, and X51 anti-FOMO/anti-streak/anti-badge/anti-push checks.
"""
from __future__ import annotations

import copy
import os
import re
import sqlite3
import time
import unicodedata
from pathlib import Path
from typing import Any

import yaml

from . import UnsafePathError, _is_link, check_path_text, confine

try:
    from scaffold.v4_forge.a2ui_covers import CoverError as _A2UICoverError
    from scaffold.v4_forge.a2ui_covers import scan as _a2ui_scan
except Exception:  # pragma: no cover - degraded runtime without cryptography/pydantic
    _A2UICoverError = ValueError  # type: ignore[assignment]
    _a2ui_scan = None

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"

CATALOG_SCHEMA = "hexgenie.pantheon.slots.v1"
DEFAULT_SLOTS_YAML = Path(__file__).resolve().parents[1] / "config" / "pantheon_slots.yaml"
DEFAULT_DB_FILENAME = "stage6_slot_labels.sqlite"
DEFAULT_PACK = "plain"
DEFAULT_EDITION = "edition.butler"
DEFAULT_BUSY_TIMEOUT_MS = 30_000
MAX_LABEL_LEN = 64

VALID_LOCKS = ("locked", "split", "open")
VALID_REGIONS = ("above", "center", "below", "edge")
VALID_LEVELS = ("simple", "guided", "full")
REQUIRED_SEVEN_CONTROLS = (
    "stop",
    "permissions",
    "activity",
    "memory",
    "data_export",
    "limits",
    "why_result",
)

# Spec v4 §4.5: canonical place hosting each of the 7 required controls (invariant across editions).
CONTROL_PLACES: dict[str, str] = {
    "stop": "slot:place:P02",
    "permissions": "slot:place:P10",
    "activity": "slot:place:P02",
    "memory": "slot:place:P05",
    "data_export": "slot:place:P06",
    "limits": "slot:place:P12",
    "why_result": "slot:place:P06",
}

CONTROL_LABELS: dict[str, str] = {
    "stop": "Stop",
    "permissions": "Permissions",
    "activity": "Activity",
    "memory": "Memory",
    "data_export": "Data export",
    "limits": "Limits",
    "why_result": "Why this result",
}

# Places added at guided (edition.genie) and full (edition.pantheon) tiers beyond butler.
_GUIDED_EXTRA_PLACES = frozenset({"slot:place:P09", "slot:place:P11"})

# Structural slot attributes that cosmetic packs and slot label edits may NEVER modify.
STRUCTURAL_FIELDS = frozenset({
    "id",
    "key",
    "lock",
    "required",
    "advanced",
    "region",
    "permission",
    "permissions",
    "level",
    "max_level",
    "recipe",
    "starts_as",
    "job",
})

# Canonical W12 World Mapper topology (theme-neutral slot IDs only):
# Every one of the 21 positions maps to its home place, and every one of the 9 domains maps to its place.
_PLACE_POSITIONS: dict[str, tuple[str, ...]] = {
    "slot:place:P01": ("slot:position:S01", "slot:position:S12"),
    "slot:place:P02": ("slot:position:S02", "slot:position:S13", "slot:position:S19"),
    "slot:place:P03": ("slot:position:S03",),
    "slot:place:P04": ("slot:position:S10", "slot:position:S16", "slot:position:S17"),
    "slot:place:P05": ("slot:position:S04",),
    "slot:place:P06": ("slot:position:S05",),
    "slot:place:P07": ("slot:position:S06",),
    "slot:place:P08": (),
    "slot:place:P09": ("slot:position:S20",),
    "slot:place:P10": ("slot:position:S08", "slot:position:S14"),
    "slot:place:P11": ("slot:position:S18",),
    "slot:place:P12": ("slot:position:S07", "slot:position:S09"),
    "slot:place:P13": ("slot:position:S11",),
    "slot:place:P14": ("slot:position:S15", "slot:position:S21"),
}

_PLACE_DOMAINS: dict[str, tuple[str, ...]] = {
    "slot:place:P01": ("slot:domain:D09",),
    "slot:place:P02": ("slot:domain:D07",),
    "slot:place:P03": ("slot:domain:D03", "slot:domain:D04"),
    "slot:place:P04": (
        "slot:domain:D01",
        "slot:domain:D02",
        "slot:domain:D05",
        "slot:domain:D06",
        "slot:domain:D08",
    ),
}

_SLOT_ID_PATTERNS: dict[str, tuple[re.Pattern[str], tuple[int, int]]] = {
    "position": (re.compile(r"^slot:position:S(\d{2})$"), (1, 21)),
    "place": (re.compile(r"^slot:place:P(\d{2})$"), (1, 14)),
    "domain": (re.compile(r"^slot:domain:D(\d{2})$"), (1, 9)),
}
_PACK_NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")
_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u00ad\u034f\u180e]")

# Mirrors scaffold.v4_forge.a2ui_covers executable & X51 engagement patterns plus explicit FOMO/badge/push words.
_EXECUTABLE_TEXT_RE = re.compile(
    r"(?i)(<\s*/?\s*[a-z!]|(?<![a-z0-9])(javascript|vbscript|data|blob|file):|[a-z][a-z0-9+.-]*://|//\s*[a-z0-9]|"
    r"\bon[a-z]+\s*=|\beval\s*\(|\bfunction\s*\(|=>|\$\{|\{\{|\bimport\s*\(|\brequire\s*\(|\bfetch\s*\()"
)
_X51_ENGAGEMENT_TEXT_RE = re.compile(
    r"(?i)(?:"
    r"\bfomo\b|"
    r"\blast[\s-]*chances?\b|"
    r"\blimited[\s-]*times?\b|"
    r"\bact[\s-]*now\b|"
    r"\bdon'?t\s+miss\s+out\b|"
    r"\bexpir(?:e|es|ed|ing|y)\b|"
    r"\bcountdowns?\b|"
    r"\b\d+[\s-]*days?[\s-]*streaks?\b|"
    r"\b(?:daily|weekly|keep\s+your|maintain\s+your)\s+streaks?\b|"
    r"\bstreaks?\b|"
    r"\bunread[\s-]*(?:counts?|badges?|messages?|notifications?)\b|"
    r"\bnotification[\s-]*(?:badges?|counts?)\b|"
    r"\bpush[\s-]*(?:notifications?|alerts?|reminders?|notices?)?\b|"
    r"\bbadges?\b|"
    r"\bdeadlines?\b|"
    r"\btimers?\b"
    r")"
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS slot_labels (
    slot_id     TEXT PRIMARY KEY,
    label       TEXT NOT NULL,
    updated_utc REAL NOT NULL
);
"""


# ------------------------------------------------------------------ strict YAML loader
class _StrictSafeLoader(yaml.SafeLoader):
    """yaml.SafeLoader subclass that refuses duplicate mapping keys."""


def _construct_strict_mapping(loader: yaml.SafeLoader, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
    seen: set[Any] = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in seen:
            raise ValueError(f"duplicate YAML key {key!r} at line {key_node.start_mark.line + 1}")
        seen.add(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=deep)


_StrictSafeLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_strict_mapping,
)


# ------------------------------------------------------------------ path & text helpers
def _reject_links(path: Path) -> None:
    """Refuse symlinks and Windows junctions along path or any existing parent."""
    for p in (path, *path.parents):
        if p.exists() and _is_link(p):
            raise UnsafePathError(f"symlink/junction refused: {p}")


def _has_control_chars(text: str) -> bool:
    return any(ord(ch) < 0x20 or ord(ch) == 0x7F or unicodedata.category(ch) == "Cc" for ch in text)


def _normalize_text(text: str) -> str:
    return _ZERO_WIDTH_RE.sub("", unicodedata.normalize("NFKC", text))


def check_x51_label(label: str) -> str:
    """Validate a cosmetic display label against length, control-char, and X51 anti-FOMO rules."""
    if not isinstance(label, str):
        raise ValueError("label must be a string")
    if _has_control_chars(label):
        raise ValueError("label must not contain control characters")
    if len(label) > MAX_LABEL_LEN:
        raise ValueError(f"label exceeds {MAX_LABEL_LEN} characters")
    cleaned = label.strip()
    if not cleaned:
        raise ValueError("label must be non-empty")
    normalized = _normalize_text(cleaned)
    if not normalized.strip():
        raise ValueError("label must contain visible characters")

    # Delegate to scaffold.v4_forge.a2ui_covers.scan when available.
    if _a2ui_scan is not None:
        try:
            _a2ui_scan({"label": cleaned})
        except _A2UICoverError as exc:
            raise ValueError(f"X51 label refused: {exc}") from None

    # Always enforce full X51 anti-FOMO / anti-streak / anti-badge / anti-push & anti-executable checks.
    if _EXECUTABLE_TEXT_RE.search(normalized):
        raise ValueError("X51 label refused: contains executable code, markup, or URL syntax")
    if _X51_ENGAGEMENT_TEXT_RE.search(normalized):
        raise ValueError("X51 label refused: FOMO, streak, badge, timer, or push wording is not allowed")
    return cleaned


def _validate_slot_id_syntax(slot_id: Any, *, expected_kind: str | None = None) -> str:
    if not isinstance(slot_id, str) or not slot_id:
        raise ValueError("slot_id must be a non-empty scoped ID (T51)")
    if _has_control_chars(slot_id) or any(ch.isspace() for ch in slot_id):
        raise ValueError(f"slot_id {slot_id!r} contains whitespace or control characters")
    if ":" not in slot_id:
        raise ValueError(f"bare short slot_id {slot_id!r} refused: use scoped form e.g. 'slot:position:S01' (T51)")
    kinds = (expected_kind,) if expected_kind is not None else ("position", "place", "domain")
    for kind in kinds:
        rx, (lo, hi) = _SLOT_ID_PATTERNS[kind]
        m = rx.fullmatch(slot_id)
        if m and lo <= int(m.group(1)) <= hi:
            return slot_id
    raise ValueError(f"invalid scoped slot_id {slot_id!r} (T51)")


def validate_slot_id(slot_id: Any, catalog: dict[str, Any] | None = None) -> str:
    """Validate that slot_id is a T51-qualified slot ID present in the loaded catalog."""
    checked = _validate_slot_id_syntax(slot_id)
    cat = load_slots_and_packs() if catalog is None else catalog
    if checked not in cat["slots_by_id"]:
        raise ValueError(f"unknown slot_id {checked!r} not in pantheon_slots.yaml")
    return checked


# ------------------------------------------------------------------ W07a YAML pack loader
def load_slots_and_packs(yaml_path: str | Path | None = None) -> dict[str, Any]:
    """Dynamically parse pantheon_slots.yaml with strict duplicate-key refusal.

    Extracts all 21 positions, 14 places, 9 domains, editions, seven_controls,
    seat_aliases, and all theme_packs (including any future pack added to YAML).
    """
    if yaml_path is None:
        target = DEFAULT_SLOTS_YAML
    else:
        checked = check_path_text(yaml_path)
        target = Path(checked)
        _reject_links(target)

    if not target.is_file():
        raise FileNotFoundError(f"pantheon slots catalog not found: {target}")
    raw_text = target.read_text(encoding="utf-8")
    try:
        doc = yaml.load(raw_text, Loader=_StrictSafeLoader)
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid YAML in {target.name}: {exc}") from exc

    if not isinstance(doc, dict):
        raise ValueError("pantheon slots catalog must be a YAML mapping")
    if doc.get("schema") != CATALOG_SCHEMA:
        raise ValueError(f"unexpected catalog schema: {doc.get('schema')!r}")

    positions_raw = doc.get("positions")
    places_raw = doc.get("places")
    domains_raw = doc.get("domains")
    if not isinstance(positions_raw, list) or len(positions_raw) != 21:
        raise ValueError("positions must list exactly 21 entries (slot:position:S01..S21)")
    if not isinstance(places_raw, list) or len(places_raw) != 14:
        raise ValueError("places must list exactly 14 entries (slot:place:P01..P14)")
    if not isinstance(domains_raw, list) or len(domains_raw) != 9:
        raise ValueError("domains must list exactly 9 entries (slot:domain:D01..D09)")

    slots_by_id: dict[str, dict[str, Any]] = {}
    seen_keys: set[str] = set()

    positions: list[dict[str, Any]] = []
    for row in positions_raw:
        if not isinstance(row, dict):
            raise ValueError("position entry must be a mapping")
        sid = _validate_slot_id_syntax(row.get("id"), expected_kind="position")
        if sid in slots_by_id:
            raise ValueError(f"duplicate position id {sid!r}")
        key = row.get("key")
        if not isinstance(key, str) or not key or key in seen_keys:
            raise ValueError(f"invalid or duplicate position key {key!r}")
        if row.get("lock") not in VALID_LOCKS:
            raise ValueError(f"position {sid} has invalid lock {row.get('lock')!r}")
        if not isinstance(row.get("advanced"), bool):
            raise ValueError(f"position {sid} advanced must be bool")
        plain = row.get("plain_name")
        if not isinstance(plain, str) or not plain.strip():
            raise ValueError(f"position {sid} plain_name must be non-empty")
        seen_keys.add(key)
        entry = {
            "id": sid,
            "kind": "position",
            "key": key,
            "plain_name": plain,
            "job": str(row.get("job", "")),
            "lock": row["lock"],
            "starts_as": str(row.get("starts_as", "")),
            "advanced": row["advanced"],
        }
        positions.append(entry)
        slots_by_id[sid] = dict(entry)

    places: list[dict[str, Any]] = []
    for row in places_raw:
        if not isinstance(row, dict):
            raise ValueError("place entry must be a mapping")
        sid = _validate_slot_id_syntax(row.get("id"), expected_kind="place")
        if sid in slots_by_id:
            raise ValueError(f"duplicate place id {sid!r}")
        key = row.get("key")
        if not isinstance(key, str) or not key or key in seen_keys:
            raise ValueError(f"invalid or duplicate place key {key!r}")
        if not isinstance(row.get("required"), bool):
            raise ValueError(f"place {sid} required must be bool")
        region = row.get("region")
        if region not in VALID_REGIONS:
            raise ValueError(f"place {sid} has invalid region {region!r}")
        plain = row.get("plain_name")
        if not isinstance(plain, str) or not plain.strip():
            raise ValueError(f"place {sid} plain_name must be non-empty")
        seen_keys.add(key)
        entry = {
            "id": sid,
            "kind": "place",
            "key": key,
            "plain_name": plain,
            "required": row["required"],
            "region": region,
        }
        places.append(entry)
        slots_by_id[sid] = dict(entry)

    domains: list[dict[str, Any]] = []
    for row in domains_raw:
        if not isinstance(row, dict):
            raise ValueError("domain entry must be a mapping")
        sid = _validate_slot_id_syntax(row.get("id"), expected_kind="domain")
        if sid in slots_by_id:
            raise ValueError(f"duplicate domain id {sid!r}")
        key = row.get("key")
        if not isinstance(key, str) or not key or key in seen_keys:
            raise ValueError(f"invalid or duplicate domain key {key!r}")
        plain = row.get("plain_name")
        if not isinstance(plain, str) or not plain.strip():
            raise ValueError(f"domain {sid} plain_name must be non-empty")
        seen_keys.add(key)
        entry = {
            "id": sid,
            "kind": "domain",
            "key": key,
            "plain_name": plain,
        }
        domains.append(entry)
        slots_by_id[sid] = dict(entry)

    editions_raw = doc.get("editions")
    if not isinstance(editions_raw, list) or not editions_raw:
        raise ValueError("editions must be a non-empty list")
    editions: list[dict[str, str]] = []
    editions_by_id: dict[str, str] = {}
    for ed in editions_raw:
        if not isinstance(ed, dict) or "id" not in ed or "max_level" not in ed:
            raise ValueError(f"malformed edition entry: {ed!r}")
        eid = ed["id"]
        lvl = ed["max_level"]
        if not isinstance(eid, str) or not eid.startswith("edition."):
            raise ValueError(f"invalid edition id: {eid!r}")
        if lvl not in VALID_LEVELS:
            raise ValueError(f"edition {eid!r} has invalid max_level {lvl!r}")
        editions.append({"id": eid, "max_level": lvl})
        editions_by_id[eid] = lvl

    seven_controls_raw = doc.get("seven_controls")
    if tuple(seven_controls_raw or ()) != REQUIRED_SEVEN_CONTROLS:
        raise ValueError(f"seven_controls must equal {list(REQUIRED_SEVEN_CONTROLS)}")

    packs_raw = doc.get("theme_packs")
    if not isinstance(packs_raw, dict) or DEFAULT_PACK not in packs_raw:
        raise ValueError("theme_packs must be a mapping containing the 'plain' fallback")

    theme_packs: dict[str, dict[str, str]] = {}
    for pack_name, mapping in packs_raw.items():
        if not isinstance(pack_name, str) or not _PACK_NAME_RE.fullmatch(pack_name):
            raise ValueError(f"invalid theme pack name: {pack_name!r}")
        if mapping is None or mapping == {}:
            theme_packs[pack_name] = {}
            continue
        if not isinstance(mapping, dict):
            raise ValueError(f"theme pack {pack_name!r} must map slot IDs to display names")
        clean_pack: dict[str, str] = {}
        for sid, display in mapping.items():
            if sid in STRUCTURAL_FIELDS:
                raise ValueError(
                    f"theme pack {pack_name!r} may not override structural field {sid!r}"
                )
            if sid not in slots_by_id:
                raise ValueError(
                    f"theme pack {pack_name!r} key {sid!r} is not a known scoped slot ID (T51)"
                )
            clean_pack[sid] = check_x51_label(display)
        theme_packs[pack_name] = clean_pack

    # Order pack names with 'plain' first, preserving YAML declaration order for the rest.
    ordered_packs = (DEFAULT_PACK, *[p for p in theme_packs if p != DEFAULT_PACK])

    seat_aliases_raw = doc.get("seat_aliases") or {}
    seat_aliases: dict[str, str] = {}
    if isinstance(seat_aliases_raw, dict):
        for alias, target_slot in seat_aliases_raw.items():
            if target_slot not in slots_by_id:
                raise ValueError(f"seat_alias {alias!r} points to unknown slot {target_slot!r}")
            seat_aliases[str(alias)] = str(target_slot)

    return {
        "schema": doc["schema"],
        "spec": str(doc.get("spec", "")),
        "slots_version": str(doc.get("slots_version", "")),
        "positions": positions,
        "places": places,
        "domains": domains,
        "slots_by_id": slots_by_id,
        "editions": editions,
        "editions_by_id": editions_by_id,
        "seven_controls": tuple(REQUIRED_SEVEN_CONTROLS),
        "seat_aliases": seat_aliases,
        "theme_packs": theme_packs,
        "packs": ordered_packs,
    }


def resolve_slot_title(
    slot_id: str,
    pack: str = DEFAULT_PACK,
    custom_labels: dict[str, str] | None = None,
    catalog: dict[str, Any] | None = None,
) -> str:
    """Resolve cosmetic display title: user custom label -> YAML theme pack -> plain_name.

    Never mutates structural fields (lock, required, advanced, permission, level, recipe).
    """
    cat = load_slots_and_packs() if catalog is None else catalog
    sid = validate_slot_id(slot_id, cat)
    if not isinstance(pack, str) or pack not in cat["theme_packs"]:
        raise ValueError(f"unknown pack {pack!r} (available: {cat['packs']})")

    if custom_labels is not None:
        if not isinstance(custom_labels, dict):
            raise ValueError("custom_labels must be a dict mapping slot_id to label")
        custom = custom_labels.get(sid)
        if isinstance(custom, str) and custom.strip():
            return custom.strip()

    pack_map = cat["theme_packs"][pack]
    if sid in pack_map and pack_map[sid].strip():
        return pack_map[sid]

    return cat["slots_by_id"][sid]["plain_name"]


# ------------------------------------------------------------------ Menu & World Mapper
def build_menus_from_slots(
    pack: str = DEFAULT_PACK,
    edition: str = DEFAULT_EDITION,
    custom_labels: dict[str, str] | None = None,
    catalog: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build region-grouped navigation menus from pantheon_slots.yaml respecting edition level.

    Guarantees all 7 required controls (stop, permissions, activity, memory, data_export,
    limits, why_result) and their host places remain reachable even at edition.butler (T55).
    """
    cat = load_slots_and_packs() if catalog is None else catalog
    if not isinstance(pack, str) or pack not in cat["theme_packs"]:
        raise ValueError(f"unknown pack {pack!r} (available: {cat['packs']})")
    if not isinstance(edition, str) or edition not in cat["editions_by_id"]:
        raise ValueError(f"unknown edition {edition!r} (available: {tuple(cat['editions_by_id'])})")

    max_level = cat["editions_by_id"][edition]
    control_host_places = frozenset(CONTROL_PLACES.values())

    # Reverse index: place_id -> list of controls hosted at that place
    controls_by_place: dict[str, list[str]] = {}
    for ctrl in REQUIRED_SEVEN_CONTROLS:
        controls_by_place.setdefault(CONTROL_PLACES[ctrl], []).append(ctrl)

    regions: dict[str, list[dict[str, Any]]] = {r: [] for r in VALID_REGIONS}
    visible_place_ids: set[str] = set()
    for place in cat["places"]:
        pid = place["id"]
        is_visible = (
            max_level == "full"
            or place["required"]
            or pid in control_host_places
            or (max_level == "guided" and pid in _GUIDED_EXTRA_PLACES)
        )
        if not is_visible:
            continue
        visible_place_ids.add(pid)
        regions[place["region"]].append(
            {
                "slot_id": pid,
                "key": place["key"],
                "region": place["region"],
                "required": place["required"],
                "plain_name": place["plain_name"],
                "title": resolve_slot_title(pid, pack=pack, custom_labels=custom_labels, catalog=cat),
                "controls": list(controls_by_place.get(pid, ())),
            }
        )

    controls_map: dict[str, dict[str, Any]] = {}
    for ctrl in REQUIRED_SEVEN_CONTROLS:
        host_place = CONTROL_PLACES[ctrl]
        controls_map[ctrl] = {
            "control": ctrl,
            "label": CONTROL_LABELS[ctrl],
            "place_id": host_place,
            "place_title": resolve_slot_title(host_place, pack=pack, custom_labels=custom_labels, catalog=cat),
            "reachable": host_place in visible_place_ids,
        }

    positions = [
        {
            "slot_id": pos["id"],
            "key": pos["key"],
            "plain_name": pos["plain_name"],
            "title": resolve_slot_title(pos["id"], pack=pack, custom_labels=custom_labels, catalog=cat),
            "lock": pos["lock"],
            "advanced": pos["advanced"],
            "job": pos["job"],
        }
        for pos in cat["positions"]
        if max_level == "full" or not pos["advanced"]
    ]

    domains = [
        {
            "slot_id": dom["id"],
            "key": dom["key"],
            "plain_name": dom["plain_name"],
            "title": resolve_slot_title(dom["id"], pack=pack, custom_labels=custom_labels, catalog=cat),
        }
        for dom in cat["domains"]
    ]

    return {
        "pack": pack,
        "edition": edition,
        "max_level": max_level,
        "regions": regions,
        "controls": controls_map,
        "seven_controls": list(REQUIRED_SEVEN_CONTROLS),
        "positions": positions,
        "domains": domains,
    }


def build_world_map(
    pack: str = DEFAULT_PACK,
    custom_labels: dict[str, str] | None = None,
    catalog: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """W12 Pantheon World Mapper: map regions -> places -> positions -> domains cleanly."""
    cat = load_slots_and_packs() if catalog is None else catalog
    if not isinstance(pack, str) or pack not in cat["theme_packs"]:
        raise ValueError(f"unknown pack {pack!r} (available: {cat['packs']})")

    pos_index = {p["id"]: p for p in cat["positions"]}
    dom_index = {d["id"]: d for d in cat["domains"]}

    regions_out: dict[str, dict[str, Any]] = {
        r: {"region": r, "places": []} for r in VALID_REGIONS
    }
    domain_place_lookup: dict[str, str] = {}

    for place in cat["places"]:
        pid = place["id"]
        bound_positions = []
        for pos_id in _PLACE_POSITIONS.get(pid, ()):
            pos = pos_index[pos_id]
            bound_positions.append(
                {
                    "slot_id": pos_id,
                    "key": pos["key"],
                    "plain_name": pos["plain_name"],
                    "title": resolve_slot_title(pos_id, pack=pack, custom_labels=custom_labels, catalog=cat),
                    "job": pos["job"],
                    "lock": pos["lock"],
                    "advanced": pos["advanced"],
                }
            )

        bound_domains = []
        for dom_id in _PLACE_DOMAINS.get(pid, ()):
            dom = dom_index[dom_id]
            domain_place_lookup[dom_id] = pid
            bound_domains.append(
                {
                    "slot_id": dom_id,
                    "key": dom["key"],
                    "plain_name": dom["plain_name"],
                    "title": resolve_slot_title(dom_id, pack=pack, custom_labels=custom_labels, catalog=cat),
                }
            )

        regions_out[place["region"]]["places"].append(
            {
                "slot_id": pid,
                "key": place["key"],
                "plain_name": place["plain_name"],
                "title": resolve_slot_title(pid, pack=pack, custom_labels=custom_labels, catalog=cat),
                "required": place["required"],
                "region": place["region"],
                "positions": bound_positions,
                "domains": bound_domains,
            }
        )

    all_domains = [
        {
            "slot_id": dom["id"],
            "key": dom["key"],
            "plain_name": dom["plain_name"],
            "title": resolve_slot_title(dom["id"], pack=pack, custom_labels=custom_labels, catalog=cat),
            "place_id": domain_place_lookup.get(dom["id"], "slot:place:P04"),
        }
        for dom in cat["domains"]
    ]

    return {
        "pack": pack,
        "slots_version": cat["slots_version"],
        "counts": {
            "regions": len(VALID_REGIONS),
            "places": len(cat["places"]),
            "positions": len(cat["positions"]),
            "domains": len(cat["domains"]),
        },
        "regions": regions_out,
        "domains": all_domains,
    }


# ------------------------------------------------------------------ Cosmetic-Only Slot Editor
def _resolve_store_db_path(state_dir_or_db_path: str | Path) -> Path:
    try:
        raw = os.fspath(state_dir_or_db_path)
    except TypeError as exc:
        raise ValueError("store path must be a local file or directory path") from exc
    if not isinstance(raw, str) or not raw.strip() or "\x00" in raw:
        raise ValueError("store path must be a non-empty local path without NUL bytes")
    checked = check_path_text(raw)
    path = Path(checked)
    _reject_links(path)
    if path.suffix.lower() in (".sqlite", ".sqlite3", ".db"):
        if path.exists() and path.is_dir():
            raise ValueError(f"db_path points to a directory: {path}")
        parent = path.parent
        if str(parent):
            parent.mkdir(parents=True, exist_ok=True)
            _reject_links(parent)
        _reject_links(path)
        return path
    return confine(path, DEFAULT_DB_FILENAME)


def _require_user(actor: str) -> None:
    if actor != "user":
        raise PermissionError("M3: user actor required")


class SlotLabelStore:
    """Cosmetic-only slot label store in SQLite WAL (stage6_slot_labels.sqlite).

    Enforces Charter M3 (actor == 'user'), fail-closed Guest Mode refusal, T51 scoped slot IDs,
    X51 anti-FOMO/anti-streak/anti-badge/anti-push label rules, and structural field immutability.
    """

    def __init__(
        self,
        state_dir_or_db_path: str | Path,
        *,
        yaml_path: str | Path | None = None,
        busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
    ) -> None:
        if isinstance(busy_timeout_ms, bool) or not isinstance(busy_timeout_ms, int) or busy_timeout_ms < 0:
            raise ValueError("busy_timeout_ms must be a non-negative integer")
        self.db_path = _resolve_store_db_path(state_dir_or_db_path)
        self.busy_timeout_ms = busy_timeout_ms
        self._catalog = load_slots_and_packs(yaml_path)
        self._init_schema()

    def close(self) -> None:
        """No-op hook for API compatibility; connections are scoped per transaction."""

    def __enter__(self) -> "SlotLabelStore":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        self.close()
        return False

    @property
    def catalog(self) -> dict[str, Any]:
        return copy.deepcopy(self._catalog)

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
            mode = str(conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]).lower()
            if mode != "wal":
                raise RuntimeError(f"WAL unavailable on {self.db_path}")
            conn.executescript(_SCHEMA)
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

    def _read_labels_from_conn(self, conn: sqlite3.Connection) -> dict[str, str]:
        rows = conn.execute("SELECT slot_id, label FROM slot_labels ORDER BY slot_id").fetchall()
        return {str(r[0]): str(r[1]) for r in rows}

    def get_labels(self) -> dict[str, str]:
        """Return all stored user cosmetic slot labels keyed by canonical slot ID."""
        conn = self._connect()
        try:
            conn.execute("BEGIN")
            try:
                labels = self._read_labels_from_conn(conn)
                conn.execute("COMMIT")
                return labels
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

    def set_label(
        self,
        slot_id: str,
        label: str,
        *,
        actor: str = "user",
        guest_mode: bool = False,
        **extra: Any,
    ) -> dict[str, Any]:
        """Set a user cosmetic display label for a canonical slot ID.

        Refuses structural overrides (lock, key, region, required, permission, recipe, etc.),
        non-user actors (M3), Guest Mode (zero writes), bare short IDs (T51), and X51 violations.
        """
        if extra:
            bad = sorted(extra)
            raise ValueError(
                f"cosmetic-only editor refuses structural or extra fields: {', '.join(bad)}"
            )
        _require_user(actor)
        if guest_mode:
            raise PermissionError("guest_mode_slot_edit_refused")
        sid = validate_slot_id(slot_id, self._catalog)
        clean_label = check_x51_label(label)

        with self._tx() as conn:
            conn.execute(
                "INSERT INTO slot_labels (slot_id, label, updated_utc) VALUES (?, ?, ?) "
                "ON CONFLICT(slot_id) DO UPDATE SET "
                "label = excluded.label, updated_utc = excluded.updated_utc",
                (sid, clean_label, time.time()),
            )
            labels = self._read_labels_from_conn(conn)
        return {
            "ok": True,
            "slot_id": sid,
            "label": clean_label,
            "labels": labels,
        }

    def apply_patch(
        self,
        slot_id: str,
        patch: dict[str, Any],
        *,
        actor: str = "user",
        guest_mode: bool = False,
    ) -> dict[str, Any]:
        """Apply a cosmetic patch dict containing ONLY {'label': str}; refuse structural keys."""
        if not isinstance(patch, dict) or "label" not in patch:
            raise ValueError("patch must be a dict containing only 'label'")
        disallowed = sorted(k for k in patch if k != "label")
        if disallowed:
            raise ValueError(
                f"cosmetic-only editor refuses structural or extra fields: {', '.join(disallowed)}"
            )
        return self.set_label(slot_id, patch["label"], actor=actor, guest_mode=guest_mode)

    def reset_label(
        self,
        slot_id: str,
        *,
        actor: str = "user",
        guest_mode: bool = False,
    ) -> dict[str, Any]:
        """Remove a user cosmetic slot label so the slot falls back to pack / plain name."""
        _require_user(actor)
        if guest_mode:
            raise PermissionError("guest_mode_slot_edit_refused")
        sid = validate_slot_id(slot_id, self._catalog)
        with self._tx() as conn:
            cur = conn.execute("DELETE FROM slot_labels WHERE slot_id = ?", (sid,))
            removed = cur.rowcount > 0
            labels = self._read_labels_from_conn(conn)
        return {
            "ok": True,
            "slot_id": sid,
            "removed": removed,
            "labels": labels,
        }


__all__ = [
    "HANDSFREE_LEVEL",
    "DATA_CLASS_MAX",
    "DEFAULT_SLOTS_YAML",
    "DEFAULT_DB_FILENAME",
    "DEFAULT_PACK",
    "DEFAULT_EDITION",
    "MAX_LABEL_LEN",
    "VALID_LOCKS",
    "VALID_REGIONS",
    "VALID_LEVELS",
    "REQUIRED_SEVEN_CONTROLS",
    "CONTROL_PLACES",
    "CONTROL_LABELS",
    "STRUCTURAL_FIELDS",
    "check_x51_label",
    "validate_slot_id",
    "load_slots_and_packs",
    "resolve_slot_title",
    "build_menus_from_slots",
    "build_world_map",
    "SlotLabelStore",
]
