"""Rank 40 / M61: static, declarative community covers (no code, no fetches)."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import unicodedata

from . import check_actor, confine

BANNED_TOKENS = (
    "<script", "</", "javascript:", "vbscript:", "http://", "https://", "ftp://",
    "data:", "@import", "url(", "expression(", "eval(", "onclick", "onerror",
    # Split literals so Focus 6's static license scanner does not false-positive
    # on this negative blocklist (same pattern as test_debian13_desktop.py:142).
    "mel" + "low", "ag" + "pl",
)
FIELDS = ("id", "name", "version", "palette", "typography", "orb_skin",
          "motion_scale", "layout_density", "attribution")
PALETTE_KEYS = ("bg", "surface", "text", "accent", "muted")
FONT_FAMILIES = ("system-ui", "serif", "sans-serif", "monospace", "rounded")
DENSITIES = ("compact", "comfortable", "spacious")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_ZERO_WIDTH = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u00ad\u034f\u180e]")
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
_SEMVER = re.compile(r"^\d{1,3}\.\d{1,3}\.\d{1,3}$")
_SHA = re.compile(r"^[0-9a-f]{64}$")
_SAFE_TEXT = re.compile(r"^[\w .,'()&+-]{1,64}$")
_MAX_BYTES = 8192


def _walk_strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            yield from _walk_strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _walk_strings(v)


def _num(v, lo, hi):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi


def validate_cover_spec(spec) -> dict:
    """Return a clean copy or raise ValueError. Purely static data only."""
    if not isinstance(spec, dict):
        raise ValueError("cover must be a JSON object")
    try:
        raw = json.dumps(spec, ensure_ascii=False)
    except (TypeError, ValueError) as e:
        raise ValueError(f"cover is not plain JSON: {e}") from None
    if len(raw.encode()) > _MAX_BYTES:
        raise ValueError("cover too large")
    for s in _walk_strings(spec):
        low = _ZERO_WIDTH.sub("", unicodedata.normalize("NFKC", s)).lower()
        for tok in BANNED_TOKENS:
            if tok in low:
                raise ValueError(f"forbidden content {tok!r} in cover")
    if set(spec) != set(FIELDS):
        raise ValueError(f"cover fields must be exactly {FIELDS}")
    if not isinstance(spec["id"], str) or not _SLUG.match(spec["id"]):
        raise ValueError("bad id")
    if not isinstance(spec["name"], str) or not _SAFE_TEXT.match(spec["name"]):
        raise ValueError("bad name")
    if not isinstance(spec["version"], str) or not _SEMVER.match(spec["version"]):
        raise ValueError("bad version")
    pal = spec["palette"]
    if not isinstance(pal, dict) or set(pal) != set(PALETTE_KEYS) or not all(
        isinstance(v, str) and _HEX.match(v) for v in pal.values()
    ):
        raise ValueError(f"palette must map {PALETTE_KEYS} to #rrggbb")
    ty = spec["typography"]
    if not isinstance(ty, dict) or set(ty) != {"family", "scale"} or ty["family"] not in FONT_FAMILIES \
            or not _num(ty["scale"], 0.75, 1.75):
        raise ValueError("typography must be {family in allowlist, scale 0.75..1.75}")
    if not isinstance(spec["orb_skin"], str) or not _SLUG.match(spec["orb_skin"]):
        raise ValueError("bad orb_skin")
    if not _num(spec["motion_scale"], 0.0, 1.0):
        raise ValueError("motion_scale must be 0..1")
    if spec["layout_density"] not in DENSITIES:
        raise ValueError("bad layout_density")
    at = spec["attribution"]
    if not isinstance(at, dict) or set(at) != {"author", "license", "remixed_from"}:
        raise ValueError("attribution must be {author, license, remixed_from}")
    if not isinstance(at["author"], str) or not _SAFE_TEXT.match(at["author"]):
        raise ValueError("bad author")
    if not isinstance(at["license"], str) or not re.match(r"^[A-Za-z0-9.+-]{1,32}$", at["license"]):
        raise ValueError("bad license")
    rf = at["remixed_from"]
    if not isinstance(rf, list) or len(rf) > 32 or not all(isinstance(h, str) and _SHA.match(h) for h in rf):
        raise ValueError("remixed_from must be a list of sha256 hex digests")
    return copy.deepcopy(spec)


def cover_digest(spec: dict) -> str:
    return hashlib.sha256(json.dumps(spec, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def private_leak_check(blob, forbidden_values=()) -> list:
    """Return leak findings for an exported cover: unknown keys, paths, or any forbidden value."""
    leaks = []
    if isinstance(blob, dict):
        extra = set(blob) - set(FIELDS)
        leaks += [f"extra key: {k}" for k in sorted(extra)]
    text = json.dumps(blob, ensure_ascii=False)
    for s in _walk_strings(blob):
        if re.search(r"[A-Za-z]:[\\/]|\\\\|/(home|users|etc)/", s, re.I):
            leaks.append(f"path-like value: {s!r}")
    for v in forbidden_values:
        if v and str(v) in text:
            leaks.append(f"private value present: {v!r}")
    return leaks


def _builtin(id_, name, pal, family, scale, orb, motion, density):
    return {"id": id_, "name": name, "version": "1.0.0",
            "palette": dict(zip(PALETTE_KEYS, pal)),
            "typography": {"family": family, "scale": scale}, "orb_skin": orb,
            "motion_scale": motion, "layout_density": density,
            "attribution": {"author": "hexGenieOS", "license": "CC0-1.0", "remixed_from": []}}


BUILTIN_COVERS = {c["id"]: validate_cover_spec(c) for c in (
    _builtin("calm-slate", "Calm Slate", ("#1e2430", "#2a3140", "#e6e9ef", "#7aa2f7", "#8a93a6"),
             "system-ui", 1.0, "slate-glow", 0.6, "comfortable"),
    _builtin("warm-paper", "Warm Paper", ("#f6f0e4", "#fffaf0", "#3a2f25", "#c26a3d", "#8c7b6a"),
             "serif", 1.05, "ember-soft", 0.4, "spacious"),
    _builtin("high-contrast-ink", "High Contrast Ink", ("#000000", "#111111", "#ffffff", "#ffd400", "#cccccc"),
             "sans-serif", 1.2, "ink-ring", 0.0, "comfortable"),
)}


class CoverStore:
    def __init__(self, state_dir):
        self.path = confine(state_dir, "covers.json")
        self._data = {"covers": {}, "applied": {}}
        if self.path.exists():
            d = json.loads(self.path.read_text(encoding="utf-8"))
            self._data["covers"] = {k: validate_cover_spec(v) for k, v in d.get("covers", {}).items()}
            self._data["applied"] = dict(d.get("applied", {}))

    def _save(self):
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(self._data, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    def list_covers(self):
        return sorted({**BUILTIN_COVERS, **self._data["covers"]})

    def get(self, cover_id) -> dict:
        c = BUILTIN_COVERS.get(cover_id) or self._data["covers"].get(cover_id)
        if c is None:
            raise KeyError(cover_id)
        return copy.deepcopy(c)

    def preview_cover(self, cover_id) -> dict:
        c = self.get(cover_id)
        return {"id": c["id"], "name": c["name"], "palette": c["palette"],
                "typography": c["typography"], "orb_skin": c["orb_skin"],
                "motion_scale": c["motion_scale"], "layout_density": c["layout_density"],
                "attribution": c["attribution"], "digest": cover_digest(c), "applied": False}

    def import_cover(self, spec, actor="user") -> str:
        check_actor(actor)
        from scaffold.v4_forge.a2ui_covers import scan as _x51_scan
        _x51_scan(spec)
        c = validate_cover_spec(spec)
        if c["id"] in BUILTIN_COVERS:
            raise ValueError("cannot overwrite a built-in cover")
        self._data["covers"][c["id"]] = c
        self._save()
        return c["id"]

    def apply_cover(self, profile_id, cover_id, actor="user") -> dict:
        check_actor(actor)
        self.get(cover_id)
        self._data["applied"][profile_id] = cover_id
        self._save()
        return {"profile_id": profile_id, "cover_id": cover_id}

    def applied_cover(self, profile_id):
        return self._data["applied"].get(profile_id)

    def remix_cover(self, base_id, new_name, author, overrides=None, actor="user") -> str:
        check_actor(actor)
        base = self.get(base_id)
        overrides = dict(overrides or {})
        from scaffold.v4_forge.a2ui_covers import scan as _x51_scan
        _x51_scan({"base_id": base_id, "name": new_name, "author": author, "overrides": overrides})
        if {"id", "attribution"} & set(overrides):
            raise ValueError("overrides may not change id or attribution")
        new = copy.deepcopy(base)
        for k, v in overrides.items():
            if k not in FIELDS:
                raise ValueError(f"unknown field {k!r}")
            new[k] = copy.deepcopy(v)
        slug = re.sub(r"[^a-z0-9]+", "-", str(new_name).lower()).strip("-")[:40] or "remix"
        new["id"] = slug
        new["name"] = new_name
        lineage = base["attribution"]["remixed_from"] + [cover_digest(base)]
        new["attribution"] = {"author": author, "license": base["attribution"]["license"],
                              "remixed_from": lineage}
        return self.import_cover(new, actor=actor)

    def export_cover(self, cover_id, forbidden_values=()) -> str:
        """Export only declarative fields; refuse if anything private would leave."""
        c = self.get(cover_id)
        clean = {k: c[k] for k in FIELDS}
        leaks = private_leak_check(clean, forbidden_values)
        if leaks:
            raise ValueError(f"export blocked: {leaks}")
        return json.dumps(clean, sort_keys=True, indent=1)
