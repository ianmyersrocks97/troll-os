"""One selected picture. Each model comes only from the user's signed Model Scout history."""
from __future__ import annotations

import math
from pathlib import Path
from tempfile import TemporaryDirectory

from scaffold.scout import checks, connected
from .capture_policy import require_capture
from .execution import cancelled, stopped
from .productivity_base import entries, load, report, require, text, tools
from .table_reader import _parts, _picture

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
_SPECS = {
    666: ("compare styles in this picture", "Rank two to eight supplied styles. A close result stays undecided."),
    667: ("compare depth from left to right", "Compare left, middle and right along the center line. Relative depth only."),
    716: ("locate tables on a page", "Candidate table rectangles in pixels on one still PNG or JPG page."),
}
_KIND = {666: "style", 667: "depth", 716: "tables"}


def _input(n, data, root):
    require_capture(data)
    require(set(data) <= {"image", "capture_consent"} | ({"labels"} if n == 666 else set()))
    image = _picture(root, data["image"])
    case = {}
    if n == 666:
        labels = [text(s, 48) for s in entries(data["labels"], 8)]
        require(len({s.strip().casefold() for s in labels}) == len(labels) >= 2)
        case["labels"] = labels
    if n == 667:
        require(image.width >= 4, "Choose a picture at least four pixels across.")
        case["points"] = [[image.width * i // 4, image.height // 2] for i in (1, 2, 3)]
    return image, case


def _result(n, size, case, said):
    if n == 666:
        labels = case["labels"]
        require(len(entries(said, 8)) == len(labels) and all(type(x) in (int, float) and 0 <= x <= 1 for x in said))
        require(math.isclose(sum(said), 1.0, abs_tol=1e-6))
        return {"choice": checks._choice(said, labels), "scores": dict(sorted(zip(labels, said), key=lambda p: -p[1]))}
    if n == 667:
        require(len(entries(said, 3)) == 3 and all(type(x) in (int, float) and math.isfinite(x) for x in said))
        scores = dict(zip(("left", "middle", "right"), said))
        return {"scores": scores, "points": case["points"], "near_to_far":
                sorted(scores, key=scores.get, reverse=True) if len(set(said)) == 3 else None}
    tables = [{"box": box, "score": score, "label": label}
              for label, score, box in _parts(entries(said, 256, empty=True), *size)
              if label in ("table", "table rotated") and .7 <= score <= 1]
    return {"tables": tables}


def _run(n, data, root):
    image, case = _input(n, data, root)
    key = f"HIVE-{n}"
    with TemporaryDirectory(dir=root, prefix="image-") as scratch:
        pic = Path(scratch) / "picture.png"
        image.save(pic)
        said, model = connected.ask(key, {**case, "image": str(pic)}, scratch, cancelled)
    stopped(cancelled)
    require(model["need"] == key and model["check"] == _KIND[n])
    body = {"size": list(image.size), "model": {k: model[k] for k in ("repo", "revision")},
            **_result(n, image.size, case, said)}
    return {"files": [report(root, key.lower(), body)]}


def _check(n, data, result, root):
    image, case = _input(n, data, root)
    [file] = result["files"]
    body = load(root, file)
    said = body["tables"] if n == 716 else [body["scores"][k] for k in case.get("labels", ("left", "middle", "right"))]
    model = body["model"]
    return (file == f"hive-{n}.json" and text(model["repo"]) and text(model["revision"])
            and body == {"size": list(image.size), "model": model, **_result(n, image.size, case, said)})


def _example(n, root):
    from PIL import Image, ImageDraw
    if n == 716:
        page = checks.cases_for("tables", root, root)[0]
        return {"image": Path(page["image"]).name}
    image = Image.new("RGB", (400, 240), "white")
    pen = ImageDraw.Draw(image)
    for x, radius in ((300, 30), (200, 70), (100, 100)):
        pen.ellipse((x-radius, 120-radius, x+radius, 120+radius), fill="white", outline="black", width=4)
    image.save(root / "circles.png")
    return {"image": "circles.png", **({"labels": ["line art", "painting"]} if n == 666 else {})}


TOOLS = tools(_SPECS, _run, _example, _check)
