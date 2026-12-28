"""Plain requests for room scans, visual masks and prop meshes (646-655, 701-705).

Whole-sentence matches only. Attached files supply data; their contents never choose a tool.
"""
from __future__ import annotations

from pathlib import PurePath
import re

from scaffold.creative.design import ActionError

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_NUM = r"(-?\d{1,7}(?:\.\d{1,6})?)"
_AT = rf"\(?\s*{_NUM}\s*,\s*{_NUM}(?:\s*,\s*{_NUM})?\s*\)?"
_UNIT = r"(millimetres|millimeters|mm|centimetres|centimeters|cm|metres|meters|m|inches|in)"
_IN = rf"(?: in {_UNIT})?"
_SCAN, _MESH, _IMAGE = (".xyz", ".ply", ".obj"), (".obj", ".stl"), (".png", ".jpg", ".jpeg", ".webp")

# Editable examples for the tool picker, merged into coordinator/tool_requests.py.
REQUESTS = {f"HIVE-{n}": row for n, row in {
    646: ("Make coarse and fine previews of this room scan", ("room.ply",)),
    647: ("Find the main flat surface in this scan", ("room.ply",)),
    648: ("Separate the props in this scan", ("props.ply",)),
    649: ("Measure the rotated size of this prop scan", ("prop.ply",)),
    650: ("Which points can a camera at 0,0,0 see in this scan?", ("room.ply",)),
    651: ("Find the detached islands in this silhouette", ("silhouette.png",)),
    652: ("Check icon.png for missing cutouts against reference.png", ("icon.png", "reference.png")),
    653: ("Trace the menu hit boundaries in this mask", ("lobes.png",)),
    654: ("Measure the glow falloff from 0,24 to 63,24 in this image", ("aura.png",)),
    655: ("Score the orb deformation across these masks", ("orb1.png", "orb2.png")),
    701: ("List the separate bodies in this mesh", ("prop.obj",)),
    702: ("Find the balance point of this mesh", ("prop.obj",)),
    704: ("Estimate the rotation resistance of this mesh in metres at 1000 kg/m3", ("prop.obj",)),
    705: ("Recommend a collision proxy for this mesh", ("prop.obj",)),
}.items()}


def _one(names, suffixes, what):
    if len(names) != 1 or PurePath(names[0]).suffix.lower() not in suffixes:
        raise ActionError(f"Attach one {what}.")
    return names[0]


def _number(text):
    value = float(text)
    return int(value) if value.is_integer() else value


def _units(word):
    if not word:
        return {}
    word = word.lower()
    return {"units": "mm" if word.startswith(("mm", "milli")) else "cm" if word.startswith(("cm", "centi"))
            else "in" if word.startswith("in") else "m"}


def parse(words, names):
    s = re.sub(r"^(?:(?:can|could|would|will) you )?(?:please )?", "", " ".join(words.split()).rstrip("?!."),
               flags=re.I)

    def match(pattern):
        return re.fullmatch(pattern, s, re.I)

    for number, pattern in (
            (646, rf"(?:make|build) (?:coarse and fine|progressive) previews of (?:this|the) (?:room )?scan{_IN}"),
            (647, rf"find the (?:main|dominant|largest) (?:flat )?(?:surface|plane) in (?:this|the) "
                  rf"(?:room )?scan{_IN}"),
            (648, rf"(?:separate|group) the props in (?:this|the) scan{_IN}"),
            (649, rf"measure the (?:rotated |oriented )?(?:size|dimensions) of (?:this|the) prop scan{_IN}")):
        if m := match(pattern):
            return number, {"scan": _one(names, _SCAN, "scan file (.ply, .xyz or .obj)"), **_units(m[1])}
    if m := match(rf"which points can (?:the|a) camera at {_AT} see in (?:this|the) (?:room )?scan{_IN}"):
        if m[3] is None:
            raise ActionError("Give the camera position as three numbers: x, y, z.")
        return 650, {"scan": _one(names, _SCAN, "scan file (.ply, .xyz or .obj)"),
                     "camera": [_number(m[i]) for i in (1, 2, 3)], **_units(m[4])}

    picture = "mask image (PNG, JPEG or WEBP)"
    if match(r"find (?:the )?(?:detached|separate) (?:islands|pieces) in (?:this|the) (?:silhouette|mask|glyph)"):
        return 651, {"image": _one(names, _IMAGE, picture)}
    if m := match(r"(?:check|compare) (.{1,200}?) (?:for missing cutouts against|cutouts with) (.{1,200}?)"):
        found = {name.casefold(): name for name in names}
        wanted = [m[1].casefold(), m[2].casefold()]
        if len(names) != 2 or set(wanted) != set(found) or wanted[0] == wanted[1]:
            raise ActionError("Attach the two mask images and name both of them in the request.")
        return 652, {"image": found[wanted[0]], "reference": found[wanted[1]]}
    if match(r"trace the (?:menu )?hit (?:boundaries|polygons) (?:in|of|for) (?:this|the) (?:menu )?mask"):
        return 653, {"image": _one(names, _IMAGE, picture)}
    if m := match(rf"measure the glow falloff from {_AT} to {_AT} in (?:this|the) (?:image|render)"):
        if m[3] is not None or m[6] is not None:
            raise ActionError("Each end of the line is two pixel numbers: x, y.")
        return 654, {"image": _one(names, _IMAGE, "image (PNG, JPEG or WEBP)"),
                     "line": [[_number(m[1]), _number(m[2])], [_number(m[4]), _number(m[5])]]}
    if match(r"score the orb deformation (?:across|over|in) these (?:masks|frames)"):
        if len(names) < 2 or any(PurePath(n).suffix.lower() not in _IMAGE for n in names):
            raise ActionError("Attach two or more mask images, in frame order.")
        return 655, {"frames": list(names)}

    for number, pattern in (
            (701, rf"(?:list|count) the (?:separate|detached) (?:bodies|parts) in (?:this|the) mesh{_IN}"),
            (702, rf"find the (?:balance point|center of mass|centre of mass) of (?:this|the) mesh{_IN}"),
            (705, rf"recommend a collision (?:proxy|shape) for (?:this|the) mesh{_IN}")):
        if m := match(pattern):
            return number, {"mesh": _one(names, _MESH, "mesh file (.obj or .stl)"), **_units(m[1])}
    if m := match(rf"estimate the rotation resistance of (?:this|the) mesh{_IN}"
                  rf"(?: at {_NUM} kg(?: per |/)(?:m3|m\^3|cubic met(?:re|er)))?"):
        return 704, {"mesh": _one(names, _MESH, "mesh file (.obj or .stl)"), **_units(m[1]),
                     **({"density": _number(m[2])} if m[2] else {})}
    return None
