"""HIVE-717: the rows, columns, header and joined cells of one table in a picture.

The boxes come from the model the owner kept in the Model Scout, run by the Scout's own
sealed offline process. This file turns boxes into a grid or refuses. Words come only from
the installed local reader; a cell it is not sure about stays empty and is listed.
"""
from __future__ import annotations

import csv
from html import escape
from html.parser import HTMLParser
from io import BytesIO, StringIO
import math
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import numpy as np

from .core import Blocked, Tool
from .execution import cancelled, stopped
from .media_base import digest, read_json, source, target, write_json

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
NEED = "HIVE-717"
FORMATS = (".png", ".jpg", ".jpeg")
SAME = .5            # two boxes sharing more than half of the smaller one are two readings of one thing
SURE = 60            # the local reader's own confidence, 0 to 100
INK = 60             # grey steps away from the background
HTML, BOXES = "table.html", "table-boxes.json"
_NO_TABLE = "I could not find one clear table in this picture, so nothing was made. "


def _picture(root, name):
    """Upright, flat RGB pixels. Anything that is not a still PNG or JPG is refused."""
    from PIL import Image
    from .media_images import load
    path = source(root, name, FORMATS, 16 << 20)
    try:
        with Image.open(path, formats=("PNG", "JPEG")):
            pass
        image = load(root, name)
    except (OSError, SyntaxError, Image.DecompressionBombError):
        raise ValueError("This is not a readable PNG or JPG picture.") from None
    flat = Image.new("RGB", image.size, "white")
    flat.paste(image, mask=image.getchannel("A"))
    return flat


# ---- boxes to grid
def _parts(said, width, height):
    """The model's answer is a stranger's data: keep only finite boxes that lie in the picture."""
    parts = []
    for item in said:
        box = [float(v) for v in item["box"]]
        if len(box) != 4 or not all(map(math.isfinite, (*box, item["score"]))):
            raise Blocked(_NO_TABLE + "The model gave boxes that are not numbers.")
        box = [min(max(v, 0.0), float(top)) for v, top in zip(box, (width, height, width, height))]
        if box[2] - box[0] >= 1 and box[3] - box[1] >= 1:
            parts.append((str(item["label"]).casefold(), float(item["score"]), box))
    return sorted(parts, key=lambda p: -p[1])


def _shared(a, b, c, d):
    """How much of the shorter of two stretches lies in the other."""
    return (min(b, d) - max(a, c)) / min(b - a, d - c)


def _lines(parts, kind, axis):
    """Rows or columns in page order, surest first when two boxes describe the same one."""
    kept = []
    for label, _, box in parts:
        if label == kind and all(_shared(box[axis], box[axis + 2], *k) <= SAME for k in kept):
            kept.append((box[axis], box[axis + 2]))
    return sorted(kept)


def _edges(lines):
    inner = [(a[1] + b[0]) / 2 for a, b in zip(lines, lines[1:])]
    return [round(v, 1) for v in (lines[0][0], *inner, lines[-1][1])]


def _covered(edges, low, high):
    return [i for i, (a, b) in enumerate(zip(edges, edges[1:])) if min(b, high) - max(a, low) >= SAME * (b - a)]


def build(said, width, height):
    """The grid the model describes, or a plain refusal. No row, column or join is added here."""
    parts = _parts(said, width, height)
    tables = []
    for label, _, box in parts:
        if label == "table" and not any(min(_shared(box[i], box[i + 2], t[i], t[i + 2]) for i in (0, 1)) > SAME for t in tables):
            tables.append(box)
    if len(tables) != 1:
        raise Blocked(_NO_TABLE + ("The model sees more than one. Cut the picture down to one table." if tables else
                                   "The model does not see a table."))
    rows, columns = _lines(parts, "table row", 1), _lines(parts, "table column", 0)
    if len(rows) < 2 or len(columns) < 2:
        raise Blocked(_NO_TABLE + f"The model sees rows: {len(rows)}, columns: {len(columns)}. A table needs two of each.")
    ys, xs = _edges(rows), _edges(columns)
    if any(b - a < 1 for edges in (ys, xs) for a, b in zip(edges, edges[1:])):
        raise Blocked(_NO_TABLE + "The rows or columns lie on top of each other.")
    for label, _, box in parts:   # every row must cross every column, or there is no grid
        axis, edges = (0, xs) if label == "table row" else (1, ys) if label == "table column" else (0, None)
        if edges and not all(box[axis] <= (a + b) / 2 <= box[axis + 2] for a, b in zip(edges, edges[1:])):
            raise Blocked(_NO_TABLE + "The rows and columns do not cross each other everywhere.")
    header, joined, taken, dropped = 0, {}, set(), 0
    for label, _, box in parts:
        across, down = _covered(xs, box[0], box[2]), _covered(ys, box[1], box[3])
        if label == "table column header" and down and down[0] == 0:
            header = max(header, len(down))
        if label == "table projected row header":
            across = list(range(len(columns)))
        if label not in ("table spanning cell", "table projected row header") or len(across) * len(down) < 2:
            continue
        slots = {(r, c) for r in down for c in across}
        if slots & taken:
            dropped += 1
            continue
        taken |= slots
        joined[down[0], across[0]] = len(down), len(across)
    cells = []
    for r in range(len(rows)):
        for c in range(len(columns)):
            if (r, c) in taken and (r, c) not in joined:
                continue
            tall, wide = joined.get((r, c), (1, 1))
            cells.append({"row": r, "column": c, "rows": tall, "columns": wide, "header": r < header,
                          "box": [xs[c], ys[r], xs[c + wide], ys[r + tall]], "text": None})
    gap = float(np.median(np.diff(ys))) / 2
    notes = [f"There is a wide gap below row {i + 1}. A row may be missing there."
             for i, (a, b) in enumerate(zip(rows, rows[1:])) if b[0] - a[1] > gap]
    if joined:
        notes.append(f"Joined cells: {len(joined)}. The model can join the wrong cells, so check these against the picture.")
    if dropped:
        notes.append(f"{dropped} joined cells were left out because they lie over a surer one.")
    return {"rows": len(rows), "columns": len(columns), "header_rows": header, "row_edges": ys, "column_edges": xs,
            "cells": cells, "notes": notes}


# ---- words, only from the installed reader
def _runs(mask, axis):
    """For each marked pixel, how long the unbroken marked stretch through it is."""
    lying = mask if axis else mask.T
    padded = np.pad(lying, ((0, 0), (1, 1))).ravel()
    turns = np.flatnonzero(np.diff(padded.astype(np.int8)))
    long = turns[1::2] - turns[::2]
    out = np.zeros(padded.size, np.int32)
    out[padded] = np.repeat(long, long)
    out = out.reshape(lying.shape[0], -1)[:, 1:-1]
    return out if axis else out.T


def _without_rules(image, row_height):
    """The picture with thin, long ruled lines painted over, and where ink is left."""
    grey = np.asarray(image.convert("L"), np.int16).copy()
    paper = int(np.median(grey))
    ink = np.abs(grey - paper) > INK
    rules = np.zeros_like(ink)
    for axis in (0, 1):
        long = _runs(ink, axis) > 1.5 * row_height
        rules |= long & (_runs(long, 1 - axis) <= max(4, .15 * row_height))
    near = rules.copy()   # one pixel around, for the soft edge of a drawn line
    near[1:] |= rules[:-1]
    near[:-1] |= rules[1:]
    near[:, 1:] |= rules[:, :-1]
    near[:, :-1] |= rules[:, 1:]
    grey[near] = paper
    return grey.astype(np.uint8), ink & ~near


def fill(grid, image, root):
    """Put words in cells. None means "something is there that I could not read"; "" means the cell is blank."""
    from PIL import Image
    from .local_ocr import recognize
    height = float(np.median(np.diff(grid["row_edges"])))
    grey, ink = _without_rules(image, height)
    for cell in grid["cells"]:
        x0, y0, x1, y1 = (round(v) for v in cell["box"])
        cell["text"] = None if ink[y0:y1, x0:x1].sum() > 2 else ""
    scale = min(4, max(1, round(100 / height)), int(math.sqrt(40e6 / grey.size)) or 1)
    clean, stream = Image.fromarray(grey), BytesIO()
    clean.resize((clean.width * scale, clean.height * scale), Image.Resampling.LANCZOS).save(stream, "PNG")
    try:
        said = recognize(root, stream.getvalue(), boxes=True)
    except Blocked as why:
        return f"Cells are empty because the words could not be read. {why}"
    words, unsure = {}, set()
    for line in csv.DictReader(StringIO(said), delimiter="\t", quoting=csv.QUOTE_NONE):
        word = re.sub(r"[\x00-\x1f\x7f]", "", line["text"] or "").strip()
        if line["level"] != "5" or not word:
            continue
        x, y, w, h = (int(line[k]) / scale for k in ("left", "top", "width", "height"))
        touched = [i for i, c in enumerate(grid["cells"])
                   if (min(x + w, c["box"][2]) - max(x, c["box"][0])) > .25 * w
                   and (min(y + h, c["box"][3]) - max(y, c["box"][1])) > .25 * h]
        if len(touched) == 1 and float(line["conf"]) >= SURE:
            words.setdefault(touched[0], []).append(word)
        else:
            unsure.update(touched)
    for i, found in words.items():
        if i not in unsure and grid["cells"][i]["text"] is None:
            grid["cells"][i]["text"] = " ".join(found)[:2000]
    lost = sum(c["text"] is None for c in grid["cells"])
    return ("Words were read on this device. Check them against the picture." +
            (f" {lost} cells have something in them that I could not read, so they are empty." if lost else ""))


def _page(out):
    lines = ["<!doctype html>", '<html lang="en"><meta charset="utf-8"><title>Table</title>',
             "<style>table{border-collapse:collapse}td,th{border:1px solid #888;padding:.3em .6em;text-align:left}"
             ".unread{background:#fff3cd}</style>", "<table>"]
    for r in range(out["rows"]):
        row = "<tr>"
        for c in (c for c in out["cells"] if c["row"] == r):
            tag = "th" if c["header"] else "td"
            joined = "".join(f' {k}="{c[n]}"' for k, n in (("rowspan", "rows"), ("colspan", "columns")) if c[n] > 1)
            row += f"<{tag}{joined}{' class=unread' if c['text'] is None else ''}>{escape(c['text'] or '')}</{tag}>"
        lines.append(row + "</tr>")
    return "\n".join([*lines, "</table>", *(f"<p>{escape(n)}</p>" for n in (out["text"], *out["notes"])), "</html>", ""])


def rebuild(data, root):
    from scaffold.scout import connected
    if not isinstance(data.get("image"), str):
        raise ValueError("Choose one picture of a table.")
    image = _picture(root, data["image"])
    with TemporaryDirectory(dir=root, prefix="table-", suffix="-") as scratch:
        picture = Path(scratch).resolve() / "picture.png"
        image.save(picture)
        said, model = connected.ask(NEED, {"image": str(picture)}, scratch, cancelled)
    out = build(said, *image.size)
    stopped(cancelled)
    out["text"] = fill(out, image, root)
    out.update(picture=list(image.size), source_sha256=digest(source(root, data["image"])),
               model={k: model[k] for k in ("repo", "revision")})
    write_json(target(root, BOXES), out)
    with target(root, HTML).open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(_page(out))
    return {"files": [HTML, BOXES]}


# ---- the check: read both files again and lay the table out the way a browser does
class _Laid(HTMLParser):
    def __init__(self):
        super().__init__()
        self.row, self.slots, self.cells, self.open = -1, {}, [], None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row += 1
        elif tag in ("td", "th"):
            attrs, column = dict(attrs), 0
            while (self.row, column) in self.slots:
                column += 1
            tall, wide = int(attrs.get("rowspan", 1)), int(attrs.get("colspan", 1))
            for r in range(self.row, self.row + tall):
                for c in range(column, column + wide):
                    self.slots[r, c] = self.slots.get((r, c), 0) + 1
            self.open = [self.row, column, tall, wide, tag == "th", ""]
            self.cells.append(self.open)

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self.open = None

    def handle_data(self, data):
        if self.open:
            self.open[5] += data


def check(data, result, root):
    try:
        out, laid = read_json(root / BOXES), _Laid()
        laid.feed((root / HTML).read_text(encoding="utf-8"))
        boxes = np.array([c["box"] for c in out["cells"]], float)
        frame = [out["column_edges"][0], out["row_edges"][0], out["column_edges"][-1], out["row_edges"][-1]]
        width, height = _picture(root, data["image"]).size
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return False
    low, high = np.maximum(boxes[:, None, :2], boxes[None, :, :2]), np.minimum(boxes[:, None, 2:], boxes[None, :, 2:])
    crossing = np.triu(((high - low) > 1e-6).all(-1), 1)
    area = np.prod(boxes[:, 2:] - boxes[:, :2], axis=1).sum()
    whole = (frame[2] - frame[0]) * (frame[3] - frame[1])
    full = {(r, c): 1 for r in range(out["rows"]) for c in range(out["columns"])}
    return bool(
        set(result["files"]) == {HTML, BOXES} and out["rows"] >= 2 and out["columns"] >= 2
        and laid.slots == full                                       # every place filled exactly once
        and laid.cells == [[c["row"], c["column"], c["rows"], c["columns"], c["header"], c["text"] or ""] for c in out["cells"]]
        and np.isfinite(boxes).all() and (boxes[:, :2] < boxes[:, 2:]).all()
        and (boxes[:, :2] >= 0).all() and (boxes[:, 2:] <= [width, height]).all()
        and not crossing.any() and math.isclose(area, whole, rel_tol=1e-6)
        and out["source_sha256"] == digest(source(root, data["image"])))


def example(root):
    """The Scout's own drawn table with a joined header."""
    from scaffold.scout.checks import cases_for
    cases_for("structure", root, root)
    return {"image": "spanning.png"}


TOOLS = (
    Tool(717, rebuild, example, check, scope="bounded",
         limits="One table per picture, PNG or JPG. Needs the model you kept in the Model Scout. It can misplace joined cells. "
         "English words only, and unsure cells stay empty.",
         aliases=("turn a table picture into a table",)),
)
