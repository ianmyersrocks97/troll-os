"""Plain requests for the abilities that need a library (641-645, 691-700, 703, 710).

Whole-sentence matches only. Attached files supply data; their contents never choose a tool.
"""
from __future__ import annotations

from pathlib import PurePath
import re

from scaffold.creative.design import ActionError

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_PICTURE = (".png", ".jpg", ".jpeg", ".webp")
_FONT = (".ttf", ".otf")
_JSON = (".json",)
_NUM = r"(\d{1,7}(?:\.\d{1,6})?)"
_QUOTED = r"[\"“]([^\"“”]{1,500})[\"”]"
_MINE = r"(?:owned|licensed|public[- ]domain)"

# Editable examples for the tool picker, merged into coordinator/tool_requests.py.
REQUESTS = {f"HIVE-{n}": row for n, row in {
    641: ("Estimate the lens profile from these 9 by 6 board views", ("view-1.png", "view-2.png", "view-3.png")),
    642: ("Preview the wide angle correction of frame.png with this lens profile", ("frame.png", "profile.json")),
    643: ("Find the desk camera pose from these markers", ("markers.json",)),
    644: ("Align the stereo camera mount from these paired views", ("rig.json", "left-1.png", "right-1.png")),
    645: ("Check the overlay alignment drift from these markers", ("drift.json",)),
    691: ("Which characters in palette.txt are missing from font.ttf?", ("palette.txt", "font.ttf")),
    692: ("Audit the monospace widths of this font with a 600 unit cell", ("font.ttf",)),
    693: ("Compare the identities of these fonts", ("old.ttf", "new.ttf")),
    694: ("Make a fixed weight 650 device font from this licensed variable font", ("variable.ttf",)),
    695: ("Make a companion font pack from this licensed font for the characters \"0123456789:\"", ("font.ttf",)),
    696: ("Divide the room between these anchors", ("anchors.json",)),
    697: ("Place the room label inside this outline", ("room.json",)),
    698: ("Diagnose the broken boundaries in these wall segments", ("walls.json",)),
    699: ("Simplify these map regions with shared borders at tolerance 0.5", ("regions.json",)),
    700: ("Preview a repair of this menu outline", ("outline.json",)),
    703: ("Shortlist the resting orientations of this mesh", ("prop.obj",)),
    710: ("Locate the quantization error between float.onnx and quantized.onnx", ("float.onnx", "quantized.onnx")),
}.items()}


def _need(condition, message):
    if not condition:
        raise ActionError(message)


def _one(names, suffixes, what):
    found = [n for n in names if PurePath(n).suffix.lower() in suffixes]
    _need(len(found) == 1, f"Attach one {what}.")
    return found[0]


def _only(names, suffixes, what):
    _need(len(names) == 1, f"Attach one {what}.")
    return _one(names, suffixes, what)


def _number(text):
    value = float(text)
    return int(value) if value.is_integer() else value


def parse(words, names):
    s = re.sub(r"^(?:(?:can|could|would|will) you )?(?:please )?", "", " ".join(words.split()).rstrip("?!."),
               flags=re.I)

    def match(pattern):
        return re.fullmatch(pattern, s, re.I)

    named = {name.casefold(): name for name in names}
    if m := match(r"estimate (?:the )?lens profile from these(?: (\d{1,2}) by (\d{1,2}))? (?:calibration )?board views"):
        _need(m[1], "Say the board's inner corners, for example: these 9 by 6 board views.")
        _need(names and all(PurePath(n).suffix.lower() in _PICTURE for n in names), "Attach the board pictures.")
        return 641, {"images": list(names), "board": {"columns": int(m[1]), "rows": int(m[2])}}
    if m := match(r"preview (?:the )?wide[- ]angle correction of (.{1,200}?) with (?:this|the) lens profile"):
        image = named.get(m[1].casefold())
        _need(image and len(names) == 2, "Attach the named frame and one lens profile JSON.")
        return 642, {"image": image, "profile": _one(names, _JSON, "lens profile JSON")}
    for number, pattern, what in (
            (643, r"find (?:the )?desk(?:[- ]relative)? camera pose from (?:these|the) markers", "markers"),
            (645, r"check (?:the )?(?:ar |overlay )?alignment drift from (?:these|the) markers", "drift"),
            (696, r"divide (?:the|this) room between (?:these|the) anchors", "anchors"),
            (697, r"place (?:the|a) room label inside (?:this|the) (?:room )?outline", "room outline"),
            (698, r"(?:diagnose|find) (?:the )?broken boundaries in (?:these|the) wall segments", "wall segments"),
            (700, r"preview a repair of (?:this|the) (?:menu |selection )?outline", "outline")):
        if match(pattern):
            return number, {"source": _only(names, _JSON, f"{what} JSON file")}
    if m := match(rf"simplify (?:these|the) map regions (?:with|keeping) shared borders(?: at tolerance {_NUM})?"):
        return 699, {"source": _only(names, _JSON, "regions JSON file"),
                     **({"tolerance": _number(m[1])} if m[1] else {})}
    if match(r"align (?:the )?stereo (?:camera )?(?:mount|cameras) from (?:these|the) paired views"):
        return 644, {"source": _one(names, _JSON, "rig JSON file naming the pairs")}

    if m := match(r"which characters in (.{1,200}?) are missing from (.{1,200}?)"):
        wanted, font = named.get(m[1].casefold()), named.get(m[2].casefold())
        _need(wanted and font and len(names) == 2, "Attach the named character list and font.")
        return 691, {"font": font, "inventory": wanted}
    if m := match(rf"(?:check|find) (?:which of )?{_QUOTED} (?:are |is )?missing (?:from|in) (?:this|the) font"):
        return 691, {"font": _only(names, _FONT, "font file"), "characters": m[1]}
    if m := match(rf"audit (?:the )?monospace widths of (?:this|the) font(?: with a {_NUM}[- ]unit cell)?"):
        return 692, {"font": _only(names, _FONT, "font file"),
                     **({"cell_width": _number(m[1])} if m[1] else {})}
    if match(r"compare (?:the )?identit(?:y|ies) of (?:these|the) fonts"):
        _need(names and all(PurePath(n).suffix.lower() in _FONT for n in names), "Attach the font files.")
        return 693, {"fonts": list(names)}
    if m := match(rf"make a fixed[- ]weight {_NUM} device font from (?:this|the|my) ({_MINE})? ?variable font"):
        return 694, {"font": _only(names, _FONT, "variable font file"), "axes": {"wght": _number(m[1])},
                     **({"rights": m[2].lower().replace(" ", "-")} if m[2] else {})}
    if m := match(rf"make a companion font pack from (?:this|the|my) ({_MINE})? ?font for "
                  rf"(?:(?:the )?characters {_QUOTED}|(?:these|the) characters)"):
        data = {"font": _one(names, _FONT, "font file")}
        if m[2]:
            data["characters"] = m[2]
        else:
            data["inventory"] = _one(names, (".txt",), "character list as a text file")
        if m[1]:
            data["rights"] = m[1].lower().replace(" ", "-")
        return 695, data

    if match(r"(?:shortlist|list) (?:the )?resting (?:orientations|poses) of (?:this|the) mesh"):
        return 703, {"mesh": _only(names, (".obj", ".stl"), "mesh file (.obj or .stl)")}
    if m := match(r"(?:locate|find) (?:the )?quantization error between (.{1,200}?) and (.{1,200}?)"):
        first, second = named.get(m[1].casefold()), named.get(m[2].casefold())
        _need(first and second and len(names) == 2, "Attach the float and the quantized model and name both.")
        return 710, {"float_model": first, "quantized_model": second}
    return None
