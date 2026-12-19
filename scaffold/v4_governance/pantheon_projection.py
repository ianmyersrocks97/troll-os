"""Focus 10 Lane 1: Pantheon slot registry bridge, T51/T55 parity and the T54 projection exporter.

Charter §12 module header. Stdlib + yaml only; no network. Spec v4 §§2-4 (IDs, slots, packs),
§4.5 (editions, seven controls) and §10.3/§10.4 (``hive/CURRENT_PROJECTION.json``).
"""
from __future__ import annotations

import argparse
import copy
import datetime as _dt
import hashlib
import json
import re
import sys
from pathlib import Path

import yaml

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P2"

PROJECTION_SCHEMA = "hive-public-projection-v1"
CATALOG_SCHEMA = "hexgenie.pantheon.slots.v1"
SPEC_ID = "HIVE_Pantheon_Unified_Spec_v4_2026-12-08"
VALID_MARKERS = ("OBS", "VER", "MEM", "INF", "HYP", "SIM", "DRM", "DIS", "UNK", "REF")
VALID_READINESS = ("UNKNOWN", "NOT_DISCOVERED", "DISCOVERED", "AVAILABLE", "SMOKE_PASSED",
                   "TRIAL_READY", "QUALIFIED_SCOPED", "INCONCLUSIVE", "BLOCKED", "REJECTED",
                   "REVOKED")
VALID_EDITIONS = ("edition.butler", "edition.genie", "edition.pantheon")
REQUIRED_SEVEN_CONTROLS = ("stop", "permissions", "activity", "memory", "data_export", "limits",
                           "why_result")
VALID_LOCKS = ("locked", "split", "open")
VALID_LEVELS = ("simple", "guided", "full")
GAP_DISPOSITIONS = ("implemented_verified", "partial", "planned", "blocked", "unknown")
TOPOLOGY_CLASSES = ("RULES", "SOLO", "PANEL", "CHORUS", "RELAY", "NESTED")
DEFAULT_SLOTS_YAML = Path(__file__).resolve().parents[1] / "config" / "pantheon_slots.yaml"

# Spec v4 §4.5: where each control lives. Same map under every edition (T55).
CONTROL_PLACES = {
    "stop": "slot:place:P02", "permissions": "slot:place:P10", "activity": "slot:place:P02",
    "memory": "slot:place:P05", "data_export": "slot:place:P06", "limits": "slot:place:P12",
    "why_result": "slot:place:P06",
}
# Status rows the projection carries beyond the catalog (§10.3; N01-N06 per §10.6).
MILESTONES = tuple(f"hive:ms:MS{i}" for i in range(1, 5))
GAPS = tuple(f"hive:gap:N{i:02d}" for i in range(1, 7))
PROFILES = ("profile.cpu", "profile.gpu_large")
DEVICE_ROLES = tuple(f"hive:rtx:RT-X{i:02d}" for i in range(1, 8))

# (namespace, short-ID regex, (lo, hi) range or None). Order matters only for readability.
_NAMESPACES = (
    ("slot:position", r"S(\d{2})", (1, 21)),
    ("slot:place", r"P(\d{2})", (1, 14)),
    ("slot:domain", r"D(\d{2})", (1, 9)),
    ("hive:cap", r"C(\d{2})", (1, 26)),
    ("hive:sys", r"SYS(\d{2})", (1, 11)),
    ("hive:rcp", r"RCP(\d{2})", (1, 10)),
    ("hive:ms", r"MS(\d)", (1, 4)),
    ("hive:test", r"T(\d{2})", (1, 55)),
    ("hive:lane", r"L(\d{1,2})", (0, 11)),
    ("hive:risk", r"R(\d)", (0, 3)),
    ("hive:rel", r"REL(\d)", (1, 7)),
    ("hive:case", r"AX(\d{2})", (1, 15)),
    ("hive:eq", r"E(\d{1,2})", (1, 13)),
    ("hive:gap", r"(?:G|CGX|N|Y)(\d{2})", None),
    ("hive:rtx", r"RT-X0([1-7])", None),
    ("hive:marker", "(?:" + "|".join(VALID_MARKERS) + ")", None),
    ("hive:family", r"[a-z][a-z0-9_]*@v\d+", None),
    ("hive:work", r"W(?:0\d|1[0-5])[abc]?(?:-A)?", None),
    ("seat", r"S(\d{2})", (1, 21)),
    ("note", r"[A-Za-z0-9][A-Za-z0-9._-]*", None),
    ("inv:cap", r"[A-F]\d{2}", None),
    ("inv:principle", r"P\d{2}", None),
    ("inv:objective", r"\d{2}", None),
    ("inv:ext", r"X1[245]", None),
)
_DOTTED = (("edition", r"(?:butler|genie|pantheon)"), ("device.role", r"[a-z][a-z0-9_]*"),
           ("profile", r"[a-z][a-z0-9_]*"))
_CTRL_OR_SPACE = re.compile(r"[\s\x00-\x1f\x7f]")

# Private material the public projection must never carry (§10.4 rule 2).
_PRIVATE_PATTERNS = (
    (re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]"), "windows drive path"),
    (re.compile(r"\\"), "backslash path"),
    (re.compile(r"/home/|/Users/|/root/|~/"), "home directory path"),
    (re.compile(r"(?i)holdout|held[-_ ]out[-_ ](?:label|case|result)"), "holdout content"),
    (re.compile(r"(?i)evaluator[-_ ]?store|eval[-_]store|/evaluator/"), "evaluator store"),
    (re.compile(r"(?i)\b(?:api[-_]?key|secret|password|passwd|credential)s?\b"), "secret"),
    (re.compile(r"\b[Bb]earer\s+[A-Za-z0-9._~+/-]{8,}"), "bearer token"),
    (re.compile(r"(?i)private[-_ ]key|BEGIN [A-Z ]*KEY"), "key material"),
    (re.compile(r"\b(?:sk-[A-Za-z0-9_-]{8,}|ghp_[A-Za-z0-9]{8,}|AKIA[0-9A-Z]{12,}|nvapi-[A-Za-z0-9_-]{8,})"),
     "token"),
)
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")

# Pack names that are ordinary words or phrases; flagging them would bury real leaks in noise.
# ponytail: hand list; swap for per-pack `lint: false` flags if packs grow past three.
_AMBIGUOUS_PACK_NAMES = frozenset({
    "Atlas", "Echo", "Helios", "The Loom", "The Forge", "The Gates", "The Pillars", "The Oracle",
    "Captain", "Scout", "Navigator", "Inspector", "Archivist", "Quartermaster", "Airlock",
    "Cargo Hold", "Damage Control", "Reactor Core", "Mission Board", "The Bridge",
})
_SKIP_DIRS = frozenset({".git", "node_modules", "__pycache__", "vendor", "third_party", ".venv",
                        "venv", "site-packages", "dist", "build", ".pytest_cache", ".mypy_cache"})
_TEXT_SUFFIXES = frozenset({".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".json", ".yaml", ".yml",
                            ".md", ".txt", ".html", ".css", ".toml", ".ini", ".cfg", ".sh", ".ps1"})


# -- strict YAML ---------------------------------------------------------------------------------
class _StrictLoader(yaml.SafeLoader):
    """SafeLoader that refuses duplicate mapping keys instead of silently keeping the last one."""


def _construct_mapping(loader, node, deep=False):
    seen = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in seen:
            raise ValueError(f"duplicate YAML key {key!r} at line {key_node.start_mark.line + 1}")
        seen.add(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=deep)


_StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)


# -- T51: scoped IDs -----------------------------------------------------------------------------
def validate_scoped_id(ref: str) -> dict:
    """Accept a namespaced ID (``slot:position:S01``, ``edition.butler``); refuse bare short IDs."""
    if not isinstance(ref, str) or not ref:
        raise ValueError("scoped id must be a non-empty string")
    if _CTRL_OR_SPACE.search(ref):
        raise ValueError(f"scoped id {ref!r} contains whitespace or control characters")
    for ns, pattern in _DOTTED:
        if ref.startswith(ns + "."):
            if re.fullmatch(pattern, ref[len(ns) + 1:]):
                return {"ok": True, "namespace": ns, "id": ref}
            raise ValueError(f"malformed {ns} id {ref!r}")
    ns, sep, short = ref.rpartition(":")
    if not sep or not ns:
        raise ValueError(f"bare short id {ref!r} refused: use the qualified form (T51)")
    for name, pattern, bounds in _NAMESPACES:
        if ns != name:
            continue
        m = re.fullmatch(pattern, short)
        if not m:
            raise ValueError(f"id {ref!r} does not match namespace {ns}")
        if bounds and m.groups() and not bounds[0] <= int(m.group(1)) <= bounds[1]:
            raise ValueError(f"id {ref!r} outside {ns} range {bounds[0]}-{bounds[1]}")
        return {"ok": True, "namespace": ns, "id": ref}
    raise ValueError(f"unknown namespace {ns!r} in {ref!r}")


def _scoped_ns(ref: str) -> str:
    return validate_scoped_id(ref)["namespace"]


# -- catalog -------------------------------------------------------------------------------------
_KIND_NS = {"positions": "slot:position", "places": "slot:place", "domains": "slot:domain",
            "capabilities": "hive:cap", "system_areas": "hive:sys", "recipe_templates": "hive:rcp"}
_KIND_COUNT = {"positions": 21, "places": 14, "domains": 9, "capabilities": 26, "system_areas": 11,
               "recipe_templates": 10}
_KIND_FIELDS = {
    "positions": {"id", "key", "plain_name", "job", "lock", "starts_as", "advanced"},
    "places": {"id", "key", "plain_name", "required", "region"},
    "domains": {"id", "key", "plain_name"},
    "capabilities": {"id", "name"},
    "system_areas": {"id", "name"},
    "recipe_templates": {"id", "name", "topology_class"},
}


def load_slots_catalog(path: str | Path | None = None) -> dict:
    """Strictly load and validate the slot catalog. Raises ``ValueError`` on any violation."""
    p = Path(path) if path is not None else DEFAULT_SLOTS_YAML
    try:
        doc = yaml.load(p.read_text(encoding="utf-8"), Loader=_StrictLoader)
    except yaml.YAMLError as exc:
        raise ValueError(f"slot catalog is not valid YAML: {exc}") from exc
    if not isinstance(doc, dict):
        raise ValueError("slot catalog must be a mapping")
    if doc.get("schema") != CATALOG_SCHEMA:
        raise ValueError(f"slot catalog schema must be {CATALOG_SCHEMA!r}")
    if doc.get("spec") != SPEC_ID:
        raise ValueError(f"slot catalog spec must be {SPEC_ID!r}")
    if not isinstance(doc.get("slots_version"), str) or not doc["slots_version"]:
        raise ValueError("slots_version must be a non-empty string")

    seen_ids: dict[str, str] = {}
    seen_keys: dict[str, str] = {}
    for kind, ns in _KIND_NS.items():
        rows = doc.get(kind)
        if not isinstance(rows, list) or len(rows) != _KIND_COUNT[kind]:
            raise ValueError(f"{kind} must list exactly {_KIND_COUNT[kind]} entries")
        for row in rows:
            if not isinstance(row, dict) or set(row) != _KIND_FIELDS[kind]:
                raise ValueError(f"{kind} row {row!r} must have exactly {sorted(_KIND_FIELDS[kind])}")
            rid = row["id"]
            if _scoped_ns(rid) != ns:  # catches S/D/P/X planted under the wrong kind
                raise ValueError(f"{kind} id {rid!r} is not in namespace {ns}")
            if rid in seen_ids:
                raise ValueError(f"duplicate id {rid!r} ({seen_ids[rid]} and {kind})")
            seen_ids[rid] = kind
            if "key" in row:
                if not isinstance(row["key"], str) or not re.fullmatch(r"[A-Z][A-Z0-9_]*", row["key"]):
                    raise ValueError(f"{rid} key {row['key']!r} must be UPPER_CASE")
                if row["key"] in seen_keys:
                    raise ValueError(f"duplicate key {row['key']!r} ({seen_keys[row['key']]} and {rid})")
                seen_keys[row["key"]] = rid
            for f in ("plain_name", "name", "job", "starts_as"):
                if f in row and (not isinstance(row[f], str) or not row[f].strip()):
                    raise ValueError(f"{rid} {f} must be a non-empty string")
            if kind == "positions":
                if row["lock"] not in VALID_LOCKS:
                    raise ValueError(f"{rid} lock {row['lock']!r} not in {VALID_LOCKS}")
                if not isinstance(row["advanced"], bool):
                    raise ValueError(f"{rid} advanced must be a bool")
            if kind == "places" and not isinstance(row["required"], bool):
                raise ValueError(f"{rid} required must be a bool")
            if kind == "recipe_templates" and row["topology_class"] not in TOPOLOGY_CLASSES:
                raise ValueError(f"{rid} topology_class {row['topology_class']!r} invalid")

    editions = doc.get("editions")
    if not isinstance(editions, list) or tuple(e.get("id") for e in editions) != VALID_EDITIONS:
        raise ValueError(f"editions must be exactly {VALID_EDITIONS}")
    for e in editions:
        if set(e) != {"id", "max_level"} or e["max_level"] not in VALID_LEVELS:
            raise ValueError(f"edition {e!r} needs max_level in {VALID_LEVELS}")
    for field, want in (("seven_controls", REQUIRED_SEVEN_CONTROLS), ("markers", VALID_MARKERS),
                        ("readiness", VALID_READINESS)):
        if tuple(doc.get(field) or ()) != want:
            raise ValueError(f"{field} must equal {list(want)}")

    aliases = doc.get("seat_aliases")
    if not isinstance(aliases, dict) or not aliases:
        raise ValueError("seat_aliases must be a non-empty mapping")
    reverse: dict[str, str] = {}
    for alias, target in aliases.items():
        validate_scoped_id(alias)
        if target not in seen_ids:
            raise ValueError(f"alias {alias!r} points to unknown slot {target!r}")
        if target in reverse:
            raise ValueError(f"aliases {reverse[target]!r} and {alias!r} both map to {target!r}")
        reverse[target] = alias
    for alias, target in aliases.items():  # T51 round-trip
        if reverse[target] != alias:
            raise ValueError(f"alias {alias!r} does not round-trip")

    packs = doc.get("theme_packs")
    if not isinstance(packs, dict) or "plain" not in packs:
        raise ValueError("theme_packs must include the plain fallback")
    slot_ids = {i for i, k in seen_ids.items() if k in ("positions", "places", "domains")}
    for name, entries in packs.items():
        if entries in (None, {}):
            continue
        if not isinstance(entries, dict):
            raise ValueError(f"theme pack {name!r} must be a mapping of slot id to display name")
        for sid, display in entries.items():
            if sid not in slot_ids:  # also refuses lock/level/permission/recipe fields
                raise ValueError(f"theme pack {name!r} field {sid!r} is not a slot id")
            if not isinstance(display, str) or not display.strip():
                raise ValueError(f"theme pack {name!r} {sid} must be a display name string")
    doc["_aliases_reverse"] = reverse
    return doc


def pack_names(catalog: dict, *, lintable_only: bool = False) -> set[str]:
    names = {n for entries in catalog["theme_packs"].values() if entries for n in entries.values()}
    return names - _AMBIGUOUS_PACK_NAMES if lintable_only else names


def resolve_alias(catalog: dict, ref: str) -> str:
    """Map a stored seat ID to its slot ID; a scoped slot ID passes through."""
    validate_scoped_id(ref)
    return catalog["seat_aliases"].get(ref, ref)


# -- T51: pack-string lint -----------------------------------------------------------------------
def _name_regex(names) -> re.Pattern | None:
    if not names:
        return None
    alts = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return re.compile(rf"(?<![A-Za-z0-9_])(?:{alts})(?![A-Za-z0-9_])")


def _is_test_path(p: Path) -> bool:
    return (p.name.startswith("test_") or p.name.endswith("_test.py") or p.name == "conftest.py"
            or any(part in ("tests", "test", "__tests__", "fixtures") for part in p.parts))


def lint_pack_strings(roots, *, allowed_pack_paths=(), slots_path: str | Path | None = None) -> dict:
    """Find theme-pack display names in text files outside pack files, tests and the renderer."""
    catalog = load_slots_catalog(slots_path)
    rx = _name_regex(pack_names(catalog, lintable_only=True))
    allowed = {Path(a).resolve() for a in allowed_pack_paths}
    allowed.add(Path(slots_path or DEFAULT_SLOTS_YAML).resolve())
    if isinstance(roots, (str, Path)):
        roots = [roots]
    violations, scanned = [], 0
    for root in roots:
        root = Path(root)
        files = [root] if root.is_file() else sorted(root.rglob("*"))
        for f in files:
            if not f.is_file() or f.suffix.lower() not in _TEXT_SUFFIXES:
                continue
            rel_parts = f.relative_to(root).parts if f != root else ()
            if any(part in _SKIP_DIRS for part in rel_parts) or _is_test_path(f):
                continue
            rf = f.resolve()
            if any(rf == a or a in rf.parents for a in allowed):
                continue
            try:
                text = f.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue  # binary or unreadable
            scanned += 1
            for lineno, line in enumerate(text.splitlines(), 1):
                for m in rx.finditer(line) if rx else ():
                    violations.append({"path": f.as_posix(), "line": lineno, "name": m.group(0)})
    return {"ok": not violations, "violations": violations, "files_scanned": scanned}


# -- T55: edition parity -------------------------------------------------------------------------
def _canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def project_edition_contract(edition: str, *, task_input: dict, recipe_id: str,
                             slots_path: str | Path | None = None) -> dict:
    """Scoped contract for one task under one edition flag. The hash never depends on the edition."""
    if edition not in VALID_EDITIONS:
        raise ValueError(f"edition {edition!r} not in {VALID_EDITIONS}")
    if not isinstance(task_input, dict):
        raise ValueError("task_input must be a dict")
    if not isinstance(recipe_id, str) or not recipe_id or _CTRL_OR_SPACE.search(recipe_id):
        raise ValueError("recipe_id must be a non-empty token")
    catalog = load_slots_catalog(slots_path)
    max_level = next(e["max_level"] for e in catalog["editions"] if e["id"] == edition)
    normalized = json.loads(_canonical(task_input))  # deep copy; refuses non-JSON values
    contract_sha = hashlib.sha256(
        _canonical({"task_input": normalized, "recipe_id": recipe_id}).encode("utf-8")).hexdigest()
    return {
        "edition": edition,
        "max_level": max_level,
        "task_input": normalized,
        "recipe_id": recipe_id,
        "controls": {c: {"reachable": True, "place": CONTROL_PLACES[c]}
                     for c in REQUIRED_SEVEN_CONTROLS},
        "records_deleted": 0,
        "contract_sha256": contract_sha,
    }


# -- T54: projection -----------------------------------------------------------------------------
def _scan_private(obj, where: str = "$") -> list[str]:
    hits = []
    if isinstance(obj, str):
        for rx, label in _PRIVATE_PATTERNS:
            if rx.search(obj):
                hits.append(f"{where}: {label} in {obj[:60]!r}")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            hits += _scan_private(k, f"{where}.<key>") + _scan_private(v, f"{where}.{k}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            hits += _scan_private(v, f"{where}[{i}]")
    return hits


def _unknown_row(rid: str, field: str, value: str, **extra) -> dict:
    return {"id": rid, field: value, "scope": None, "as_of": None, **extra, "evidence": []}


def _cap_row(rid: str) -> dict:
    return _unknown_row(rid, "readiness", "UNKNOWN", verifier="NONE", tested=0, held_out=0)


_SECTION_FIELD = {"capabilities": "readiness", "system_areas": "readiness",
                  "recipe_templates": "readiness", "milestones": "state", "gaps": "disposition",
                  "device_roles": "state"}
_UNKNOWN_VALUES = ("UNKNOWN", "unknown")


def _row_errors(row: dict, field: str, where: str, evidence_index: dict | None) -> list[str]:
    errs = []
    allowed = GAP_DISPOSITIONS if field == "disposition" else VALID_READINESS
    value = row.get(field)
    if value not in allowed:
        return [f"{where}: {field} {value!r} not in {allowed}"]
    ev = row.get("evidence")
    if not isinstance(ev, list):
        return [f"{where}: evidence must be a list"]
    if value in _UNKNOWN_VALUES:
        return errs
    if not ev:
        errs.append(f"{where}: {value} needs at least one evidence entry")
    if not isinstance(row.get("scope"), str) or not row["scope"].strip():
        errs.append(f"{where}: {value} needs a scope")
    if not isinstance(row.get("as_of"), str) or not _DATE.match(row["as_of"]):
        errs.append(f"{where}: {value} needs an as_of date YYYY-MM-DD")
    for i, e in enumerate(ev):
        if not isinstance(e, dict) or set(e) != {"note_id", "manifest", "sha256"}:
            errs.append(f"{where}.evidence[{i}]: must be {{note_id, manifest, sha256}}")
            continue
        if not isinstance(e["note_id"], str) or not e["note_id"]:
            errs.append(f"{where}.evidence[{i}]: empty note_id")
        if not isinstance(e["manifest"], str) or not e["manifest"].strip():
            errs.append(f"{where}.evidence[{i}]: manifest must be a non-empty string")
            continue
        if not isinstance(e["sha256"], str) or not _SHA256.match(e["sha256"]):
            errs.append(f"{where}.evidence[{i}]: sha256 must be 64 lowercase hex")
        if evidence_index is not None and evidence_index.get(e["manifest"]) != e["sha256"]:
            errs.append(f"{where}.evidence[{i}]: {e['manifest']!r} does not resolve in the evidence index")
    return errs


def _apply(row: dict, override: dict, field: str, where: str, evidence_index: dict | None) -> None:
    if not isinstance(override, dict):
        raise ValueError(f"{where}: override must be a dict")
    allowed = set(row) - {"id"}
    extra = set(override) - allowed
    if extra:
        raise ValueError(f"{where}: unknown override fields {sorted(extra)}")
    row.update(copy.deepcopy(override))
    if row[field] not in _UNKNOWN_VALUES and evidence_index is None:
        raise ValueError(f"{where}: {row[field]} needs an evidence_index to resolve its evidence")
    errs = _row_errors(row, field, where, evidence_index)
    if errs:
        raise ValueError("; ".join(errs))


def build_current_projection(*, as_of: str | None = None, source_head: str | None = None,
                             status_overrides: dict | None = None,
                             evidence_index: dict | None = None,
                             slots_path: str | Path | None = None) -> dict:
    """Build ``CURRENT_PROJECTION.json``: registry from the catalog, every status UNKNOWN unless an
    override carries resolving evidence. Failures in overrides are kept, never dropped."""
    catalog = load_slots_catalog(slots_path)
    overrides = copy.deepcopy(status_overrides or {})
    if not isinstance(overrides, dict):
        raise ValueError("status_overrides must be a dict keyed by scoped id")
    leaks = _scan_private(overrides)
    if evidence_index is not None:
        leaks += _scan_private(evidence_index, "$evidence_index")
    if leaks:
        raise ValueError("refused private content: " + "; ".join(leaks))
    if as_of is None:
        as_of = _dt.date.today().isoformat()
    if not _DATE.match(as_of):
        raise ValueError(f"as_of {as_of!r} must be YYYY-MM-DD")
    if source_head is not None and not re.fullmatch(r"[0-9a-f]{7,64}", source_head):
        raise ValueError("source_head must be a lowercase hex commit id")

    status = {
        "capabilities": [_cap_row(r["id"]) for r in catalog["capabilities"]],
        "system_areas": [_cap_row(r["id"]) for r in catalog["system_areas"]],
        "recipe_templates": [_cap_row(r["id"]) for r in catalog["recipe_templates"]],
        "milestones": [_unknown_row(i, "state", "UNKNOWN") for i in MILESTONES],
        "gaps": [_unknown_row(i, "disposition", "unknown") for i in GAPS],
        "profiles": [{"id": p, "edition_panels": [_unknown_row(e, "state", "UNKNOWN")
                                                  for e in VALID_EDITIONS]} for p in PROFILES],
        "device_roles": [_unknown_row(i, "state", "UNKNOWN") for i in DEVICE_ROLES],
    }
    for e in (p for prof in status["profiles"] for p in prof["edition_panels"]):
        e["edition"] = e.pop("id")

    index = {row["id"]: (section, row) for section, rows in status.items() if section != "profiles"
             for row in rows}
    profiles = {p["id"]: p for p in status["profiles"]}
    for rid, ov in overrides.items():
        validate_scoped_id(rid)
        if rid in index:
            section, row = index[rid]
            _apply(row, ov, _SECTION_FIELD[section], rid, evidence_index)
        elif rid in profiles:
            panels = (ov or {}).get("edition_panels") if isinstance(ov, dict) else None
            if not isinstance(panels, dict) or set(ov) != {"edition_panels"}:
                raise ValueError(f"{rid}: override must be {{'edition_panels': {{edition: {{...}}}}}}")
            by_ed = {p["edition"]: p for p in profiles[rid]["edition_panels"]}
            for ed, pov in panels.items():
                if ed not in by_ed:
                    raise ValueError(f"{rid}: unknown edition {ed!r}")
                _apply(by_ed[ed], pov, "state", f"{rid}/{ed}", evidence_index)
        else:
            raise ValueError(f"override for unknown row {rid!r}")

    registry = {
        "slots_version": catalog["slots_version"],
        "positions": [{k: r[k] for k in ("id", "key", "plain_name", "job", "advanced", "lock")}
                      for r in catalog["positions"]],
        "places": [{k: r[k] for k in ("id", "key", "plain_name", "required")}
                   for r in catalog["places"]],
        "domains": [{k: r[k] for k in ("id", "key", "plain_name")} for r in catalog["domains"]],
        "capabilities": [dict(r) for r in catalog["capabilities"]],
        "system_areas": [dict(r) for r in catalog["system_areas"]],
        "recipe_templates": [dict(r) for r in catalog["recipe_templates"]],
        "editions": [dict(e) for e in catalog["editions"]],
    }
    doc = {
        "schema": PROJECTION_SCHEMA,
        "as_of": as_of,
        "generated_by": "seed" if source_head is None else "v4_governance.pantheon_projection",
        "source_head": source_head,
        "spec": SPEC_ID,
        "inventory_ref": None,
        "handsfree_level": HANDSFREE_LEVEL,
        "data_class_max": DATA_CLASS_MAX,
        "enums": {"markers": list(VALID_MARKERS), "readiness": list(VALID_READINESS)},
        "registry": registry,
        "status": status,
    }
    result = validate_projection(doc, evidence_index=evidence_index, slots_path=slots_path)
    if not result["ok"]:
        raise ValueError("projection failed validation: " + "; ".join(result["errors"]))
    return doc


def validate_projection(doc: dict, *, evidence_index: dict | None = None,
                        slots_path: str | Path | None = None) -> dict:
    """Check a projection document against §10.3/§10.4. Returns ``{"ok", "errors"}``."""
    errors: list[str] = []
    if not isinstance(doc, dict):
        return {"ok": False, "errors": ["projection must be a JSON object"]}
    if doc.get("schema") != PROJECTION_SCHEMA:
        errors.append(f"schema must be {PROJECTION_SCHEMA!r}")
    if doc.get("spec") != SPEC_ID:
        errors.append(f"spec must be {SPEC_ID!r}")
    if not isinstance(doc.get("as_of"), str) or not _DATE.match(doc["as_of"]):
        errors.append("as_of must be YYYY-MM-DD")
    if doc.get("inventory_ref") is not None:
        errors.append("inventory_ref must be null")
    enums = doc.get("enums")
    if not isinstance(enums, dict):
        errors.append("enums must be a JSON object")
    else:
        markers = enums.get("markers")
        readiness = enums.get("readiness")
        if not isinstance(markers, list) or tuple(markers) != VALID_MARKERS:
            errors.append("enums.markers must equal the registry marker list")
        if not isinstance(readiness, list) or tuple(readiness) != VALID_READINESS:
            errors.append("enums.readiness must equal the registry readiness list")
    errors += _scan_private(doc)

    catalog = load_slots_catalog(slots_path)
    registry = doc.get("registry")
    if not isinstance(registry, dict):
        errors.append("registry missing")
        registry = {}
    rx = _name_regex(pack_names(catalog))
    for hit in _strings(registry):
        m = rx.search(hit) if rx else None
        if m:
            errors.append(f"registry carries pack string {m.group(0)!r}")
    for kind in _KIND_NS:
        raw_rows = registry.get(kind)
        want = [r["id"] for r in catalog[kind]]
        got = [r.get("id") for r in raw_rows if isinstance(r, dict)] if isinstance(raw_rows, list) else []
        if got != want:
            errors.append(f"registry.{kind} ids differ from the slot catalog")

    status = doc.get("status")
    if not isinstance(status, dict):
        return {"ok": False, "errors": errors + ["status missing"]}
    for hit in _strings(status):
        m = rx.search(hit) if rx else None
        if m:
            errors.append(f"status carries pack string {m.group(0)!r}")
    for section in ("capabilities", "system_areas", "recipe_templates"):
        raw_rows = status.get(section)
        want = [r["id"] for r in catalog[section]]
        got = [r.get("id") for r in raw_rows if isinstance(r, dict)] if isinstance(raw_rows, list) else []
        if got != want:  # §10.4 rule 6: nothing removed to look better
            errors.append(f"status.{section} must keep every catalog row in order")
    for section, field in _SECTION_FIELD.items():
        rows = status.get(section)
        if not isinstance(rows, list):
            errors.append(f"status.{section} must be a list")
            continue
        for row in rows:
            if not isinstance(row, dict):
                errors.append(f"status.{section}: row must be an object")
                continue
            errors += _row_errors(row, field, f"status.{section}.{row.get('id')}", evidence_index)
    raw_profiles = status.get("profiles")
    if raw_profiles is not None and not isinstance(raw_profiles, list):
        errors.append("status.profiles must be a list")
        raw_profiles = []
    for prof in raw_profiles or []:
        if not isinstance(prof, dict):
            errors.append("status.profiles: profile must be an object")
            continue
        raw_panels = prof.get("edition_panels")
        if raw_panels is not None and not isinstance(raw_panels, list):
            errors.append(f"status.profiles.{prof.get('id')}: edition_panels must be a list")
            continue
        for panel in raw_panels or []:
            if not isinstance(panel, dict):
                errors.append(f"status.profiles.{prof.get('id')}: edition panel must be an object")
                continue
            if panel.get("edition") not in VALID_EDITIONS:
                errors.append(f"status.profiles.{prof.get('id')}: bad edition {panel.get('edition')!r}")
            errors += _row_errors(panel, "state",
                                  f"status.profiles.{prof.get('id')}/{panel.get('edition')}",
                                  evidence_index)
    return {"ok": not errors, "errors": errors}


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _strings(k)
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


# -- CLI -----------------------------------------------------------------------------------------
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="pantheon_projection", description=__doc__.splitlines()[0])
    ap.add_argument("--out", help="write CURRENT_PROJECTION.json here (default: stdout)")
    ap.add_argument("--source-head", help="runtime commit the projection was generated from")
    ap.add_argument("--as-of", help="projection date YYYY-MM-DD (default: today)")
    ap.add_argument("--validate", metavar="PATH", help="validate an existing projection file")
    ap.add_argument("--lint-packs", nargs="+", metavar="PATH", help="lint roots for pack strings")
    ap.add_argument("--slots", help="slot catalog path (default: scaffold/config/pantheon_slots.yaml)")
    args = ap.parse_args(argv)
    try:
        if args.validate:
            doc = json.loads(Path(args.validate).read_text(encoding="utf-8"))
            result = validate_projection(doc, slots_path=args.slots)
            print(json.dumps(result, indent=2))
            return 0 if result["ok"] else 1
        if args.lint_packs:
            result = lint_pack_strings(args.lint_packs, slots_path=args.slots)
            print(json.dumps(result, indent=2))
            return 0 if result["ok"] else 1
        doc = build_current_projection(as_of=args.as_of, source_head=args.source_head,
                                       slots_path=args.slots)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {args.out}")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
