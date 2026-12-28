"""HIVE-691..695: checks and small builds on supplied font files, with fontTools.

Fonts are untrusted data. The input is never changed, licence and name records
are kept, and a font whose embedding flags forbid subsetting is refused.
"""
from __future__ import annotations

import io
import struct
import unicodedata

from .core import Blocked, Tool
from .libraries import guarded
from .media_base import checkpoint, rights
from .planning import given
from .productivity_base import digest, entries, integer, load, report, require, source, write

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
FONTS = (".ttf", ".otf")
MAX_CHARACTERS = 5000
# name table ids: family, subfamily, unique id, full name, version, PostScript name
NAMES = {"family": (16, 1), "subfamily": (17, 2), "full_name": (4,), "version": (5,),
         "postscript_name": (6,), "unique_id": (3,)}


def _font(root, name):
    from fontTools.ttLib import TTFont
    raw = source(root, name, FONTS).read_bytes()
    checkpoint()
    try:
        font = TTFont(io.BytesIO(raw), recalcTimestamp=False)
        require(0 < font["maxp"].numGlyphs <= 65535 and "cmap" in font and "hmtx" in font)
    except Exception:  # noqa: BLE001
        raise ValueError(f"{name} is not a complete single TrueType or OpenType font.") from None
    return font, raw


def _cmap(font, name):
    found = font.getBestCmap()
    require(found, f"{name} has no Unicode character map.")
    return found


def _code(code):
    return f"U+{code:04X}"


def _wanted(d, root, field="characters"):
    """Characters typed in, listed in a text file, or both."""
    text = d.get(field, "")
    require(isinstance(text, str), "Give the characters as text.")
    if d.get("inventory"):
        try:
            text += source(root, d["inventory"], (".txt",), 64_000).read_bytes().decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError("Save the character list as UTF-8 text.") from None
    codes = sorted({ord(c) for c in text if c not in "\r\n\t"})
    require(codes, "No characters were given. Type them or attach a UTF-8 text file.")
    require(len(codes) <= MAX_CHARACTERS, f"Give at most {MAX_CHARACTERS} different characters.")
    return codes


def _named(code):
    return {"code": _code(code), "character": chr(code), "name": unicodedata.name(chr(code), "unnamed")}


def _records(font):
    table = font["name"] if "name" in font else None
    return {(r.platformID, r.platEncID, r.langID, r.nameID): r.toBytes() for r in table.names} if table else {}


def _fs_type(font, name):
    if "OS/2" not in font:
        raise Blocked(f"{name} does not state its embedding permission, so it is not copied or changed.")
    return font["OS/2"].fsType


def _editable(font, name, subsetting):
    flags = _fs_type(font, name)
    if flags & 0x0002 and not flags & 0x000C:
        raise Blocked(f"{name} is marked restricted licence: its owner does not allow copies or changes.")
    if flags & 0x0200:
        raise Blocked(f"{name} allows bitmap embedding only, so its outlines are not copied.")
    if subsetting and flags & 0x0100:
        raise Blocked(f"{name} forbids subsetting, so no smaller font was made.")
    return flags


def _save(root, font, stem):
    stream = io.BytesIO()
    font.save(stream)
    return write(root, stem + (".otf" if "CFF " in font else ".ttf"), stream.getvalue())


def _kept_names(before, after):
    """Licence and naming records (ids 0-25) must survive; others are listed if they go."""
    gone = sorted({key[3] for key, value in before.items() if after.get(key) != value})
    if any(number < 26 for number in gone):
        raise Blocked("This change would drop or alter licence or name records, so nothing was saved.")
    return gone


# 691 -----------------------------------------------------------------------
@guarded(691, "font or character list")
def _missing_run(data, root):
    d = given(root, data)
    wanted = _wanted(d, root)
    font, _ = _font(root, d.get("font"))
    have = _cmap(font, d["font"])
    missing = [_named(c) for c in wanted if c not in have]
    return {"files": [report(root, "missing-characters", {
        "checked": len(wanted), "present": len(wanted) - len(missing), "missing": missing,
        "fallback_needed": bool(missing),
        "note": "A mapped character can still have an empty or wrong-looking glyph."})]}


# 692 -----------------------------------------------------------------------
@guarded(692, "font or character list")
def _width_run(data, root):
    d = given(root, data)
    require("cell_width" in d, "Give the cell width in font units. It is not guessed.")
    cell = integer(d["cell_width"], 1, 32_000)
    font, _ = _font(root, d.get("font"))
    have, advances = _cmap(font, d["font"]), font["hmtx"].metrics
    codes = _wanted(d, root) if d.get("characters") or d.get("inventory") else sorted(have)
    breaking, exempt = [], []
    for code in codes:
        if code not in have:
            continue
        advance = advances[have[code]][0]
        if unicodedata.category(chr(code)) in ("Mn", "Me"):
            exempt.append(_code(code))
        elif advance != cell:
            kind = "double width" if advance == 2 * cell else "no width" if not advance else \
                "wider" if advance > cell else "narrower"
            breaking.append({**_named(code), "advance": advance, "cells": advance / cell, "kind": kind})
    return {"files": [report(root, "monospace-audit", {
        "cell_width": cell, "units_per_em": font["head"].unitsPerEm,
        "audited": sum(c in have for c in codes), "not_in_font": [_code(c) for c in codes if c not in have],
        "breaking": breaking, "exempt_combining": exempt,
        "note": "Advance widths only. Check text shaping and drawing overhang separately."})]}


# 693 -----------------------------------------------------------------------
@guarded(693, "font naming records")
def _identity_run(data, root):
    d = given(root, data)
    names = entries(d.get("fonts"), 16)
    rows = []
    for name in names:
        font, _ = _font(root, name)
        require("name" in font, f"{name} has no naming records.")
        records = sorted(font["name"].names, key=lambda r: (r.platformID != 3, r.langID not in (0, 0x409)))
        row = {"file": name, "sha256": digest(source(root, name)), "disagreeing_name_ids": []}
        for label, ids in NAMES.items():
            row[label] = next((r.toUnicode() for i in ids for r in records if r.nameID == i), None)
            for number in ids:
                if len({r.toUnicode() for r in records if r.nameID == number and r.langID in (0, 0x409)}) > 1:
                    row["disagreeing_name_ids"].append(number)
        rows.append(row)
    conflicts = []
    for label, key in (("full name", lambda r: r["full_name"]),
                       ("family and style", lambda r: f"{r['family']} {r['subfamily']}")):
        for shown in sorted({key(r) or "" for r in rows}):
            same = [r for r in rows if (key(r) or "") == shown]
            files = [r["file"] for r in same]
            if len({r["sha256"] for r in same}) > 1 and not any(c["files"] == files for c in conflicts):
                conflicts.append({"shared": label, "name": shown, "files": files,
                                  "versions": [r["version"] for r in same],
                                  "told_apart_by_version": len({r["version"] for r in same}) == len(same)})
    return {"files": [report(root, "font-identity", {
        "fonts": rows, "conflicts": conflicts,
        "note": "Compares the supplied files only; fonts installed on this machine are not scanned."})]}


# 694 -----------------------------------------------------------------------
@guarded(694, "variable font or axis values")
def _static_run(data, root):
    from fontTools.varLib import instancer
    d = given(root, data)
    rights(d)
    font, _ = _font(root, d.get("font"))
    require("fvar" in font and "glyf" in font,
            "Choose a variable font with TrueType outlines (fvar and glyf tables).")
    _editable(font, d["font"], False)
    axes = {a.axisTag: (a.minValue, a.defaultValue, a.maxValue) for a in font["fvar"].axes}
    chosen = d.get("axes")
    listed = ", ".join(f"{tag} {low:g} to {high:g}" for tag, (low, _, high) in axes.items())
    require(type(chosen) is dict and set(chosen) == set(axes), f"Give a value for every axis: {listed}.")
    for tag, value in chosen.items():
        require(type(value) in (int, float) and axes[tag][0] <= value <= axes[tag][2], f"Stay within: {listed}.")
    before = _records(font)
    checkpoint()
    fixed = instancer.instantiateVariableFont(font, dict(chosen), inplace=False, updateFontNames=False)
    removed = _kept_names(before, _records(fixed))
    name = _save(root, fixed, "static-font")
    have, advances = _cmap(fixed, d["font"]), fixed["hmtx"].metrics
    keys = [ord(c) for c in "0123456789AMWail.:- " if ord(c) in have] or sorted(have)[:20]
    return {"files": [name, report(root, "instance", {
        "file": name, "axes": chosen, "key_widths": [{"code": _code(c), "advance": advances[have[c]][0]} for c in keys],
        "removed_name_ids": removed,
        "note": "Family and style names are unchanged. The font's own licence still governs use."})]}


# 695 -----------------------------------------------------------------------
@guarded(695, "font or character inventory")
def _pack_run(data, root):
    from fontTools import subset
    d = given(root, data)
    rights(d)
    wanted = _wanted(d, root)
    font, raw = _font(root, d.get("font"))
    flags = _editable(font, d["font"], True)
    have = _cmap(font, d["font"])
    kept = [c for c in wanted if c in have]
    require(kept, "The font has none of those characters.")
    before, tables = _records(font), set(font.keys())
    options = subset.Options()
    options.name_IDs, options.name_languages, options.name_legacy = ["*"], ["*"], True
    options.layout_features, options.notdef_outline, options.recalc_timestamp = ["*"], True, False
    cutter = subset.Subsetter(options)
    cutter.populate(unicodes=kept)
    checkpoint()
    cutter.subset(font)
    removed = _kept_names(before, _records(font))
    name = _save(root, font, "companion-font")
    size = source(root, name).stat().st_size
    return {"files": [name, report(root, "manifest", {
        "file": name, "retained": [_named(c) for c in kept], "missing": [_named(c) for c in wanted if c not in have],
        "original_bytes": len(raw), "subset_bytes": size, "saved_bytes": len(raw) - size,
        "embedding_flags": flags, "removed_name_ids": removed,
        "removed_tables": sorted(tables - set(font.keys()) - {"GlyphOrder"}),
        "note": "Check the font's licence allows this copy on the device."})]}


# --- independent checks: our own reader of the font file, not fontTools ------
def _tables(raw):
    count = struct.unpack_from(">H", raw, 4)[0]
    out = {}
    for index in range(count):
        tag, _, offset, length = struct.unpack_from(">4sIII", raw, 12 + 16 * index)
        out[tag.decode("latin-1")] = raw[offset:offset + length]
    return out


def _own_cmap(tables):
    table = tables["cmap"]
    offsets = {struct.unpack_from(">HH", table, 4 + 8 * i): struct.unpack_from(">I", table, 8 + 8 * i)[0]
               for i in range(struct.unpack_from(">H", table, 2)[0])}
    start = next(offsets[k] for k in ((3, 10), (0, 6), (0, 4), (3, 1), (0, 3), (0, 2), (0, 1), (0, 0))
                 if k in offsets)
    kind = struct.unpack_from(">H", table, start)[0]
    found = {}
    if kind == 12:
        for group in range(struct.unpack_from(">I", table, start + 12)[0]):
            low, high, glyph = struct.unpack_from(">III", table, start + 16 + 12 * group)
            found.update((c, glyph + c - low) for c in range(low, high + 1))
    elif kind == 4:
        segments = struct.unpack_from(">H", table, start + 6)[0] // 2
        ends, starts = start + 14, start + 16 + 2 * segments
        deltas, ranges = starts + 2 * segments, starts + 4 * segments
        for i in range(segments):
            low, high = (struct.unpack_from(">H", table, at + 2 * i)[0] for at in (starts, ends))
            delta, reach = (struct.unpack_from(">H", table, at + 2 * i)[0] for at in (deltas, ranges))
            for code in range(low, min(high, 0xFFFE) + 1):
                if not reach:
                    glyph = (code + delta) & 0xFFFF
                else:
                    glyph = struct.unpack_from(">H", table, ranges + 2 * i + reach + 2 * (code - low))[0]
                    glyph = (glyph + delta) & 0xFFFF if glyph else 0
                found[code] = glyph
    else:
        raise ValueError("Unchecked character map format.")
    return {c: g for c, g in found.items() if g}


def _own_advances(tables):
    metrics = struct.unpack_from(">H", tables["hhea"], 34)[0]
    glyphs = struct.unpack_from(">H", tables["maxp"], 4)[0]
    widths = [struct.unpack_from(">H", tables["hmtx"], 4 * i)[0] for i in range(metrics)]
    return widths + [widths[-1]] * (glyphs - metrics)


def _own_names(tables):
    table = tables["name"]
    count, strings = struct.unpack_from(">HH", table, 2)
    out = {}
    for index in range(count):
        platform, encoding, language, number, length, offset = struct.unpack_from(">6H", table, 6 + 12 * index)
        out[platform, encoding, language, number] = table[strings + offset:strings + offset + length]
    return out


def _read(root, name):
    return _tables(source(root, name).read_bytes())


def _missing_check(data, result, root):
    d, out = given(root, data), load(root, "missing-characters.json")
    wanted, have = _wanted(d, root), _own_cmap(_read(root, d["font"]))
    return ([m["code"] for m in out["missing"]] == [_code(c) for c in wanted if c not in have]
            and out["checked"] == len(wanted) and out["present"] == len(wanted) - len(out["missing"])
            and out["fallback_needed"] == bool(out["missing"]))


def _width_check(data, result, root):
    d, out = given(root, data), load(root, "monospace-audit.json")
    tables = _read(root, d["font"])
    have, widths = _own_cmap(tables), _own_advances(tables)
    codes = _wanted(d, root) if d.get("characters") or d.get("inventory") else sorted(have)
    wrong = {_code(c): widths[have[c]] for c in codes
             if c in have and widths[have[c]] != d["cell_width"]
             and unicodedata.category(chr(c)) not in ("Mn", "Me")}
    return {b["code"]: b["advance"] for b in out["breaking"]} == wrong


def _identity_check(data, result, root):
    d, out = given(root, data), load(root, "font-identity.json")
    if [r["file"] for r in out["fonts"]] != d["fonts"]:
        return False
    for row in out["fonts"]:
        records = _own_names(_read(root, row["file"]))
        texts = {(k[3], v.decode("mac-roman" if k[0] == 1 else "utf-16-be", "replace")) for k, v in records.items()}
        for label, ids in NAMES.items():
            if row[label] is not None and not any((i, row[label]) in texts for i in ids):
                return False
        if row["sha256"] != digest(source(root, row["file"])):
            return False
    by_name = {}
    for row in out["fonts"]:
        by_name.setdefault(row["full_name"] or "", set()).add(row["sha256"])
    named = {c["name"] for c in out["conflicts"] if c["shared"] == "full name"}
    return named == {name for name, digests in by_name.items() if len(digests) > 1}


def _static_check(data, result, root):
    """No variation tables left, names untouched, and widths equal to the source at those coordinates."""
    d, out = given(root, data), load(root, "instance.json")
    before, after = _read(root, d["font"]), _read(root, out["file"])
    if {"fvar", "gvar", "avar", "HVAR"} & set(after):
        return False
    old, new = _own_names(before), _own_names(after)
    if any(new.get(k) != v for k, v in old.items() if k[3] < 26):
        return False
    original, _ = _font(root, d["font"])
    moving = original.getGlyphSet(location=dict(d["axes"]))
    have, widths = _own_cmap(after), _own_advances(after)
    source_map = original.getBestCmap()
    return bool(out["axes"] == d["axes"] and out["key_widths"]) and all(
        widths[have[int(k["code"][2:], 16)]] == k["advance"]
        and abs(moving[source_map[int(k["code"][2:], 16)]].width - k["advance"]) <= 1 for k in out["key_widths"])


def _pack_check(data, result, root):
    d, out = given(root, data), load(root, "manifest.json")
    wanted = _wanted(d, root)
    before, after = _read(root, d["font"]), _read(root, out["file"])
    old, new = _own_cmap(before), _own_cmap(after)
    kept = [c for c in wanted if c in old]
    if sorted(new) != kept or [r["code"] for r in out["retained"]] != [_code(c) for c in kept]:
        return False
    widths, cut = _own_advances(before), _own_advances(after)
    names, small = _own_names(before), _own_names(after)
    return (all(cut[new[c]] == widths[old[c]] for c in kept)
            and all(small.get(k) == v for k, v in names.items() if k[3] < 26)
            and [m["code"] for m in out["missing"]] == [_code(c) for c in wanted if c not in old]
            and out["subset_bytes"] == source(root, out["file"]).stat().st_size
            and out["saved_bytes"] == source(root, d["font"]).stat().st_size - out["subset_bytes"])


# --- examples: a tiny font of rectangles --------------------------------------
def sample_font(characters="0123456789AB .:-", widths=None, variable=False, fs_type=0, version="1.000",
                family="Hive Sample"):
    """Font bytes. Every advance is 600 units; a variable one grows to 800 at weight 900."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib.tables.TupleVariation import TupleVariation

    def box():
        pen = TTGlyphPen(None)
        pen.moveTo((50, 0))
        for corner in ((50, 700), (450, 700), (450, 0)):
            pen.lineTo(corner)
        pen.closePath()
        return pen.glyph()

    glyphs = {ord(c): f"uni{ord(c):04X}" for c in characters}
    order = [".notdef", *glyphs.values()]
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap(glyphs)
    builder.setupGlyf({name: box() for name in order})
    chosen = {f"uni{ord(c):04X}": w for c, w in (widths or {}).items()}
    builder.setupHorizontalMetrics({name: (chosen.get(name, 600), 50) for name in order})
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": family, "styleName": "Regular", "fullName": f"{family} Regular",
                            "psName": family.replace(" ", "") + "-Regular", "version": f"Version {version}",
                            "copyright": "Made for tests", "licenseDescription": "Free to test with"})
    builder.setupOS2(fsType=fs_type, sTypoAscender=800, sTypoDescender=-200)
    builder.setupPost()
    if variable:
        builder.setupFvar([("wght", 100, 400, 900, "Weight")], [])
        # four outline corners, then the left, right, top and bottom phantom points
        moves = [(0, 0), (0, 0), (200, 0), (200, 0), (0, 0), (200, 0), (0, 0), (0, 0)]
        builder.setupGvar({name: [TupleVariation({"wght": (0, 1, 1)}, moves)] for name in order})
    builder.font.recalcTimestamp = False
    stream = io.BytesIO()
    builder.font.save(stream)
    return stream.getvalue()


def _sample(root, name="font.ttf", **options):
    return write(root, name, sample_font(**options))


def _missing_example(root):
    return {"font": _sample(root), "characters": "A1\u253c"}


def _width_example(root):
    return {"font": _sample(root, characters="AB\u4e00\u0301", widths={"\u4e00": 1200, "\u0301": 0}),
            "cell_width": 600}


def _identity_example(root):
    return {"fonts": [_sample(root, "old.ttf"), _sample(root, "new.ttf", version="2.000")]}


def _static_example(root):
    return {"font": _sample(root, variable=True), "axes": {"wght": 650}, "rights": "owned"}


def _pack_example(root):
    return {"font": _sample(root), "characters": "0123456789:", "rights": "owned"}


_BOUND = "One TrueType or OpenType file per font, up to 8 MiB; no collections or web fonts. "

TOOLS = [
    Tool(691, _missing_run, _missing_example, _missing_check, scope="bounded",
         limits=_BOUND + "Reads the character map only, not what the glyphs look like."),
    Tool(692, _width_run, _width_example, _width_check, scope="bounded",
         limits=_BOUND + "Compares advance widths with the cell you give. Shaping is not tested."),
    Tool(693, _identity_run, _identity_example, _identity_check, scope="bounded",
         limits=_BOUND + "Compares the files supplied, up to 16; it does not scan installed fonts."),
    Tool(694, _static_run, _static_example, _static_check, scope="bounded",
         limits=_BOUND + "Variable fonts with TrueType outlines; every axis is pinned."),
    Tool(695, _pack_run, _pack_example, _pack_check, scope="bounded",
         limits=_BOUND + "Refuses fonts whose embedding flags forbid it; the licence text itself is yours to read."),
]
