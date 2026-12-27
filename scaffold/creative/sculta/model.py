"""Typed Sculta-Pipe parts. The only service here is a short-lived offline CLI process."""
from __future__ import annotations

import math
import os
import re
import subprocess
import time
from pathlib import Path

from scaffold.creative.design import ActionError, COLORS
from .admission import resolve

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
# All lengths in mm. Only parameters consumed by a shape are legal for that shape.
DEFAULTS = {
    "bracket": dict(width=60, depth=70, height=80, wall=5, hole=5),
    "plate": dict(width=100, depth=60, height=6, radius=4, holes=4, hole=6),
    "box": dict(width=80, depth=60, height=40, radius=0),
    "tray": dict(width=100, depth=80, height=35, radius=8, wall=3),
    "cylinder": dict(diameter=60, height=80),
    "sphere": dict(diameter=60),
    "tube": dict(diameter=60, height=80, wall=3),
    "mug": dict(diameter=80, height=90, wall=3),
    "ring": dict(diameter=40, wall=5),
    "gear": dict(teeth=16, module=2, height=5, bore=8),
    "vase": dict(diameter=80, height=145, wall=3),
    "bowl": dict(diameter=140, height=60, wall=3),
    "planter": dict(diameter=120, height=100, wall=4),
}
WORDS = {
    "bracket": r"(?:shelf |angle |l[- ])?bracket",
    "plate": r"(?:mounting |flange |base )?plate|flange",
    "gear": r"(?:spur )?gear|cog(?:wheel)?",
    "tray": r"tray|open[- ](?:top )?box|enclosure|container",
    "box": r"box|block|cube|cuboid",
    "mug": r"(?:coffee )?mug|teacup|cup",
    "vase": r"vase", "bowl": r"bowl", "planter": r"flower ?pot|planter",
    "cylinder": r"cylinder|disk|disc", "sphere": r"sphere|ball|orb",
    "tube": r"pipe|tube", "ring": r"ring|torus|donut",
}
# "in red" and "in diameter" are prepositions. Bare "in" is a unit only
# at a size boundary. "inch"/"inches" are unambiguous everywhere.
_INCH = r"in\b(?=\s*(?:$|[,.;]|x|×|by\b|with\b|and\b|wide\b|tall\b|high\b|deep\b|long\b|thick\b))"
_UNITS = rf"(?:millimet(?:er|re)s?|centimet(?:er|re)s?|mm|cm|inches\b|inch\b|{_INCH}|m\b)"
_NUM = r"\d{1,5}(?:\.\d{1,4})?"
_VALUE = rf"({_NUM})\s*({_UNITS})?"
# After a dimension keyword, "in" before the next named size denotes inches.
_NAMED_VALUE = rf"({_NUM})\s*({_UNITS}|in\b(?=\s+(?:width|height|depth|length|thickness|diameter|radius|bore|walls?|holes?)\b))?"
_KEYWORDS = {
    "width": r"wide|width|long|length", "height": r"high|tall|height|thick|thickness",
    "depth": r"deep|depth", "diameter": r"(?:in )?diameter|across", "radius": r"(?:corner |bevel )?radius|bevel",
    "wall": r"walls?(?: thickness)?", "hole": r"hole diameter|mounting holes?|holes?",
    "module": r"module", "bore": r"(?:center |centre )?bore(?: diameter)?",
}


def _mm(value, unit):
    factor = 1 if not unit or unit in ("mm",) or unit.startswith("mill") else (
        10 if unit == "cm" or unit.startswith("cent") else 1000 if unit == "m" else 25.4)
    return round(float(value) * factor, 4)


def clean(params):
    shape = params.get("shape")
    if type(shape) is not str or shape not in DEFAULTS:
        raise ActionError("Choose a supported Sculta part, for example a mug, vase or mounting plate.")
    if set(params) != {"shape", "color", "format", *DEFAULTS[shape]}:
        raise ActionError("Only the approved dimensions and material color can be changed.")
    color = params["color"]
    if not isinstance(color, str) or not re.fullmatch("#[0-9a-fA-F]{6}", color):
        raise ActionError("Choose a six-digit material color.")
    if params["format"] not in ("glb", "png"):
        raise ActionError("Choose a 3D GLB or a rendered PNG.")
    p = dict(shape=shape, color=color.upper(), format=params["format"])
    for field in DEFAULTS[shape]:
        number = params[field]
        if type(number) not in (float, int) or not 0 <= number <= 3000 or not math.isfinite(number):
            raise ActionError("Use positive dimensions up to 3000 mm.")
        if field in ("teeth", "holes"):
            if type(number) is not int or (field == "holes" and number not in (0, 1, 2, 4)) or (
                    field == "teeth" and not 8 <= number <= 96):
                raise ActionError("Use 8–96 teeth or 0, 1, 2 or 4 holes.")
        elif number < .25 and not (number == 0 and field in ("bore", "radius")):
            raise ActionError("The minimum dimension is 0.25 mm.")
        p[field] = round(number, 4)
    if "width" in p:
        narrow = min(p["width"], p["depth"])
        if p.get("radius", 0) >= narrow * .48:
            raise ActionError("The corner radius must be less than 48% of the short side.")
        if (p.get("holes", 0) or shape == "bracket") and p["hole"] > min(narrow, p["height"] if shape == "bracket" else narrow) * .25:
            raise ActionError("Choose a hole diameter up to one quarter of the short side.")
    else:
        narrow = p.get("diameter", 0)
    wall_limit = {"vase": .17, "bowl": .20}.get(shape, .24)
    if "wall" in p and p["wall"] >= min(narrow * wall_limit, p.get("height", narrow) * .4):
        raise ActionError("Reduce the wall thickness to leave an open, hollow shape.")
    if shape == "gear" and (p["bore"] >= (p["teeth"] - 3) * p["module"] or p["module"] > 24):
        raise ActionError("Use a smaller bore or a module of 0.25–24 mm.")
    if shape == "mug" and not .55 <= p["height"] / p["diameter"] <= 2.5:
        raise ActionError("Use a mug height between 55% and 250% of its diameter.")
    return p


def interpret(text, prior=None):
    """Parse familiar size phrases into fixed data. Prompt strings never reach Sculta."""
    found = next((s for s, regex in WORDS.items() if re.search(rf"\b(?:{regex})\b", text)), None)
    explicit = re.search(r"\b(?:sculta|forma[- ]pipe|3[ -]?d|glb|mes[h]|model|cad|solid|sculpt)\b", text)
    if not prior and (not found or not explicit and not re.search(
            r"\b(?:make|create|design|generate|build|print|draw|render)\b", text)):
        if not prior and re.search(r"\b(?:sculta|forma[- ]pipe)\b", text):
            raise ActionError("Which part should I model? Try a mug, gear, box, tray, vase, plate, tube, ring or sphere.")
        return None
    if not prior and re.search(r"\b(?:role|game|website|animation|document|song|play|video|spreadsheet)\b", text):
        return None
    if re.search(r"\b(?:import|load|file|script|exec|python|blender|blend|fbx|http|javascript|shell command)\b|[/\\;{}]|-\d", text):
        raise ActionError("Describe a local part using positive lengths, a color and a shape.")
    shape = found or prior["shape"]
    # A solid has no wall setting. Use the existing open box and show
    # that choice on the plan. Do not silently discard the dimensions.
    if shape == "box" and re.search(r"\bwalls?\b", text):
        if re.search(r"\b(?:closed|lidded|sealed|solid)\b", text):
            raise ActionError("For wall thickness, choose an open box or tray.")
        shape = "tray"
    p = {"shape": shape, "format": "glb", "color": "#5084A5", **DEFAULTS[shape]}
    if prior and prior["shape"] == shape:
        p.update(prior)
    elif prior and prior["shape"] == "box" and shape == "tray":
        p.update({k: v for k, v in prior.items() if k != "shape" and k in p})
    if re.search(r"\b(?:2[ -]?d|png|preview|picture|illustration|draw|drawing|render)\b", text):
        p["format"] = "png"
    elif explicit:
        p["format"] = "glb"
    for match in re.finditer(r"#[a-f\d]{6}\b|\b(?:" + "|".join(COLORS) + r")\b", text):
        p["color"] = COLORS.get(match[0], match[0])
    if re.search(r"\b(?:steel|silver|aluminum|aluminium)\b", text) and not any(c in text for c in COLORS):
        p["color"] = "#A8B6C8"
    dim = re.search(rf"(?<![\d.]){_VALUE}\s*(?:x|×|by)\s*{_VALUE}(?:\s*(?:x|×|by)\s*{_VALUE})?", text)
    if dim:
        common = dim[6] or dim[4] or dim[2]
        fields = ("width", "depth", "height") if "width" in p else ("diameter", "height")
        if (dim[5] and len(fields) < 3) or not all(k in p for k in fields[:2]):
            raise ActionError("Use width by depth by height for boxes and diameter by height for circular parts.")
        for i, key in enumerate(fields):
            if dim[2*i+1]:
                p[key] = _mm(dim[2*i+1], dim[2*i+2] or common)
        text = text[:dim.start()] + " " + text[dim.end():]
    # Read labelled sizes left to right, consuming each token once. This
    # distinguishes "80 wide 60 deep" from "width 80 depth 60".
    sizes = []
    for key, keyword in _KEYWORDS.items():
        if key not in p:
            continue
        if key == "diameter":
            keyword += r"|wide|width"
        for pattern in (rf"\b(?:{keyword})\b\s*(?:of|to|=|:|is)?\s*{_NAMED_VALUE}(?![\d.])",
                        rf"(?<![\d.]){_VALUE}\s*(?:in\s+)?(?:{keyword})\b"):
            for match in re.finditer(pattern, text):
                if key == "hole" and not match[2] and "diameter" not in match[0]:
                    continue
                sizes.append((match.start(), -match.end(), key, _mm(match[1], match[2])))
    consumed = 0
    unbound = list(text)
    for start, neg_end, key, value in sorted(sizes):
        if start < consumed:
            continue
        consumed = -neg_end
        if key != "hole":
            unbound[start:consumed] = " " * (consumed-start)
        p[key] = value
        if "cube" in text and key in ("width", "height", "depth"):
            p.update(dict.fromkeys(("width", "depth", "height"), value))
    if not dim:
        size = re.search(rf"\b({_NUM})\s*({_UNITS})\s+(?:\w+\s+)?(?:{WORDS[shape]})\b", text)
        if size and "diameter" in p:
            p["diameter"] = _mm(size[1], size[2])
        elif size and "cube" in text:
            p.update(dict.fromkeys(("width", "depth", "height"), _mm(size[1], size[2])))
        elif not prior and "cube" in text and len({p["width"], p["depth"], p["height"]}) > 1:
            p.update(width=60, depth=60, height=60)
    text = "".join(unbound)
    if "holes" in p:
        count = re.search(r"\b(\d+|no|one|two|three|four|five|six|eight)\s+(?:(?:\d+(?:\.\d+)?\s*mm|mounting|bolt)\s+)*holes?\b", text)
        if count is None:
            count = re.search(r"\bholes(?: to|=|:)?\s+(\d+|no|one|two|three|four|five|six|eight)\b(?!\s*(?:mm|cm|in\b|inch|m\b|\.))", text)
        if count:
            w = count[1]
            p["holes"] = int(w) if w.isdigit() else {"no": 0, "one": 1, "two": 2, "four": 4}.get(w, -1)
    if "teeth" in p:
        count = re.search(r"\b(\d+)[ -]*(?:teeth|tooth)\b|\bteeth(?: to)?\s+(\d+)", text)
        if count:
            p["teeth"] = int(count[1] or count[2])
    if prior and clean(p) == prior and not re.search(r"\b(?:same|again|repeat)\b", text):
        raise ActionError("Tell me which dimension, color or output format to change.")
    return clean(p)


def describe(p):
    sizes = [f"{k} {p[k]:g}" + ("" if k in ("holes", "teeth") else " mm")
             for k in DEFAULTS[p["shape"]] if k != "hole" or p.get("holes", 4)]
    return "Sculta · " + p["shape"] + " · " + ", ".join(sizes) + " · " + p["color"] + " · " + p["format"].upper()


def _program(p):
    """Compile closed data to native Sculta primitives, in millimetres and Z up."""
    s = p["shape"]
    w, d, h, t = (p.get(k, 0) for k in ("width", "depth", "height", "wall"))
    r = p.get("diameter", 0) / 2
    if s == "bracket":
        x, hole = .28*w, p["hole"]/2
        part = (f"extrude2d([(0,0),({d},0),({d},{t}),({t},{t}),({t},{h}),(0,{h})],{-w/2},{w/2})"
                f" | rot(90,0,0) | rot(0,0,90)"
                f" | cut(cyl({hole},{t+2},axis=y),at=[({-x},{t/2},{h*.73}),({x},{t/2},{h*.73})])"
                f" | cut(cyl({hole},{t+2}),at=[({-x},{d*.73},{t/2}),({x},{d*.73},{t/2})])")
    elif s in ("plate", "box", "tray"):
        part = f"box({w},{d},{h})"
        if p["radius"]:
            part += f" | bevel(vertical,{p['radius']},segs=6)"
        if s == "tray":
            part += f" | shell({t})"
        elif s == "plate" and p["holes"]:
            hole = p["hole"] / 2
            x, y = round(.31*w, 5), round(.31*d, 5)
            centers = {1: [(0,0,0)], 2: [(-x,0,0), (x,0,0)],
                       4: [(i*x,j*y,0) for i in (-1,1) for j in (-1,1)]}
            part += f" | cut(cyl({hole},{h+2}),at={centers[p['holes']]})"
    elif s == "sphere":
        part = f"sphere({r},segs=64,rings=32)"
    elif s == "tube":
        part = f"pipe({r},{r-t},{h})"
    elif s == "ring":
        part = f"torus({r-t/2},{t/2},segs=64,rings=24)"
    elif s in ("mug", "cylinder"):
        part = f"cyl({r},{h},segs=64)"
        if s == "mug":
            grip = min(.135*r, .075*h)
            part += (f" | shell({t}) | add(arc_tube(center=({r-grip*.4},0,0),"
                     f"rx={r*.8},rz={h*.33},start=-90,end=90,r={grip}))")
    elif s == "gear":
        part = f"gear({p['teeth']},m={p['module']},h={h},bore={p['bore']/2})"
    else:
        silhouette = {
            "vase": [(.58,0),(.63,.045),(.64,.1),(.87,.26),(.98,.39),(1,.5),
                     (.94,.59),(.72,.7),(.49,.8),(.39,.89),(.4,.96),(.46,.98),(.46,1)],
            "bowl": [(.45,0),(.55,.05),(.74,.22),(.9,.5),(.97,.73),(1,1)],
            "planter": [(.73,0),(.74,.07),(.92,.85),(1,.86),(1,1)],
        }[s]
        outer = [(round(a*r,5), round(b*h,5)) for a,b in silhouette]
        inner = [(round(a-t,5),b) for a,b in reversed(outer) if b > t]
        points = [(0,0), *outer, *inner, (round(outer[0][0]-t,5),t), (0,t)]
        part = f"revolve({points},segs=72)"
    rgb = tuple(round((int(p["color"][i:i+2], 16)/255) ** 2.2, 6) for i in (1,3,5))
    coat = .78 if s in ("plate", "gear", "tube", "ring") else .08
    return f'units("mm")\npart = {part} | mat("finish",color={rgb},metallic={coat},roughness=0.29)\n'.encode("ascii")


def _check_mesh(path, p):
    import numpy as np
    import trimesh
    if not 128 <= path.stat().st_size <= 8_000_000:
        raise ActionError("The Sculta output is missing or too large.")
    mesh = trimesh.load(path, force="mesh", process=False)
    mesh.merge_vertices(merge_tex=True, merge_norm=True)
    if (not np.isfinite(mesh.vertices).all() or not mesh.is_watertight
            or not mesh.is_winding_consistent or mesh.volume <= 0):
        raise ActionError("Sculta returned an open or inverted mesh. Try different dimensions.")
    expected = {"plate": p.get("holes"), "bracket": 4, "gear": int(bool(p.get("bore"))), "tube": 1, "ring": 1, "mug": 1}
    if mesh.euler_number != 2 - 2 * expected.get(p["shape"], 0):
        raise ActionError("The openings in this shape do not match the design.")
    # Sculta emits Y-up GLB in metres even for a millimetre design.
    size = mesh.extents[[0, 2, 1]] * 1000
    for i, key in enumerate(("width", "depth", "height")):
        if key in p and not math.isclose(size[i], p[key], abs_tol=.01):
            raise ActionError("The model’s dimensions changed during export.")
    if "diameter" in p and not math.isclose(size[1], p["diameter"], abs_tol=.04):
        raise ActionError("The model’s diameter changed during export.")


def available():
    try:
        resolve()
        return True
    except (ValueError, OSError):
        return False


def create(params, out: Path, stop=lambda: False) -> Path:
    p = clean(params)
    if stop():
        raise ActionError("Modelling stopped.")
    try:
        binary = resolve()
    except (ValueError, OSError):
        raise ActionError("The verified Sculta CLI is unavailable on this device.") from None
    mesh, png = (out / (p["shape"] + suffix) for suffix in (".glb", ".png"))
    if mesh.exists() or png.exists():
        raise ActionError("Start with an empty output folder.")
    args = [str(binary), "eval", "--strict", "--out", mesh.name]
    if p["format"] == "png":
        args += ["--render", png.name]
    # Empty child environment, fixed basenames and generated numeric input only.
    # No bridge formats, JSON imports, external scripts, arbitrary expressions or MCP.
    timeout = time.monotonic() + 15
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    env = {"SystemRoot": os.environ["SystemRoot"]} if os.name == "nt" else {}
    with subprocess.Popen(args, cwd=out, env=env, creationflags=flags, stdin=subprocess.PIPE,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as child:
        try:
            child.stdin.write(_program(p))
            child.stdin.close()
            while child.poll() is None:
                if stop() or time.monotonic() >= timeout:
                    raise ActionError("Sculta stopped before finishing the part.")
                try:
                    child.wait(timeout=.06)
                except subprocess.TimeoutExpired:
                    pass
            if child.returncode != 0 or not mesh.is_file():
                raise ActionError("Sculta could not make that solid in strict mode. Check the dimensions.")
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
    if stop():
        raise ActionError("Modelling stopped.")
    _check_mesh(mesh, p)
    if p["format"] == "png":
        from PIL import Image
        with Image.open(png) as image:
            if image.format != "PNG" or min(image.size) < 64:
                raise ActionError("Sculta could not render the preview.")
            image.verify()
        return png
    return mesh
