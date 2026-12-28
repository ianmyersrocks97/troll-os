"""HIVE-717 with the real kept model: drawn tables with known answers. Evidence, not a gate.

    python tools/check_table_reader.py <copy of a Scout state> <its seed file> <new evidence folder>

Work on a copy of the Scout state. Every miss is written down; nothing here changes a threshold.
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import tempfile
import time

from PIL import Image, ImageDraw, ImageFont

from scaffold.capabilities.core import Blocked
from scaffold.capabilities.execution import execute
from scaffold.capabilities.operations import get_tool, unavailable
from scaffold.learning.recursive_loop import Signer
from scaffold.scout import checks, connected, scout

HANDSFREE_LEVEL = "H1"
ROOT = Path(__file__).resolve().parents[1]
W, H = 170, 44


def draw(path, texts, joins=(), *, lines=True, header=1):
    """texts: {(row, column): words}. joins: (row, column, rows, columns). Returns the known answer."""
    rows, columns = (1 + max(k[i] for k in texts) for i in (0, 1))
    page = Image.new("RGB", (columns * W + 40, rows * H + 40), "white")
    pen, font = ImageDraw.Draw(page), ImageFont.load_default(20)
    start = {(r, c): (h, w) for r, c, h, w in joins}
    hidden = {(r + i, c + j) for r, c, h, w in joins for i in range(h) for j in range(w)} - set(start)
    for (r, c), words in texts.items():
        if (r, c) in hidden:
            continue
        h, w = start.get((r, c), (1, 1))
        x, y = 20 + c * W, 20 + r * H
        if lines:
            pen.rectangle((x, y, x + w * W, y + h * H), outline="black", width=2)
        if words:
            pen.text((x + 12, y + h * H / 2 - 12), words, fill="black", font=font)
    if not lines:
        pen.line((20, 20 + header * H, 20 + columns * W, 20 + header * H), fill="black", width=2)
    page.save(path, quality=92) if path.suffix == ".jpg" else page.save(path)
    return {"rows": rows, "columns": columns, "header_rows": header, "joins": sorted(map(list, joins)),
            "text": {f"{r},{c}": v for (r, c), v in texts.items() if (r, c) not in hidden}}


def cases(folder):
    made = []
    for case in checks.cases_for("structure", folder, folder):
        want = case["expect"]
        text = {f"{r},{c}": "" if (r, c) == (2, 1) else f"Head {c + 1}" if r == 0 else str((r * 37 + c * 91) % 500)
                for r in range(want["rows"]) for c in range(want["columns"])}
        joins = [[0, 1, 1, want["columns"] - 1]] if want["spanning"] else []
        if joins:
            text = {k: v for k, v in text.items() if k not in {f"0,{c}" for c in range(2, want["columns"])}} | {"0,1": "Sales by year"}
        made.append(("scout-" + case["id"], Path(case["image"]).name,
                     {"rows": want["rows"], "columns": want["columns"], "header_rows": 1, "joins": joins, "text": text}))
    fruit = ["Apples", "Pears", "Plums", "Cherries", "Figs", "Grapes", "Lemons", "Limes", "Melons", "Mangoes", "Olives",
             "Oranges", "Peaches", "Quinces"]

    def body(first, n, columns):
        return {(first + r, c): fruit[r] if c == 0 else str(100 + 37 * r + 211 * c) for r in range(n) for c in range(columns)}
    no_lines = {(0, 0): "Fruit", (0, 1): "Spring", (0, 2): "Summer", (0, 3): "Autumn", **body(1, 5, 4)}
    no_lines[3, 2] = ""
    made.append(("no-grid-lines", "no-lines.png", draw(folder / "no-lines.png", no_lines, lines=False)))
    merged = {(0, 0): "Fruit", (0, 1): "First half", (0, 2): "", (0, 3): "Second half", (0, 4): "",
              (1, 0): "", (1, 1): "Spring", (1, 2): "Summer", (1, 3): "Autumn", (1, 4): "Winter", **body(2, 5, 5)}
    joins = [(0, 0, 2, 1), (0, 1, 1, 2), (0, 3, 1, 2)]
    made.append(("merged-header", "merged.png", draw(folder / "merged.png", merged, joins, header=2)))
    tall = {(0, 0): "Fruit", (0, 1): "Boxes", (0, 2): "Price", **body(1, 14, 3)}
    made.append(("fifteen-rows", "tall-list.jpg", draw(folder / "tall-list.jpg", tall)))
    side = {(0, 0): "Fruit", (0, 1): "Boxes", (0, 2): "Note", **body(1, 6, 3), (2, 2): "Sold out", (3, 2): ""}
    made.append(("joined-in-body", "side.png", draw(folder / "side.png", side, [(2, 2, 2, 1)])))
    checks._page(folder / "chart.png", chart=(200, 400))
    made.append(("not-a-table-chart", "chart.png", None))
    shutil.copyfile(ROOT / "scaffold/interface/genesis/spatial/orchard-scan.jpg", folder / "photo.jpg")
    made.append(("not-a-table-photo", "photo.jpg", None))
    return made


def compare(want, out):
    got = {"rows": out["rows"], "columns": out["columns"], "header_rows": out["header_rows"],
           "joins": sorted([c["row"], c["column"], c["rows"], c["columns"]] for c in out["cells"] if c["rows"] * c["columns"] > 1)}
    misses = [f"{k}: drawn {want[k]}, got {got[k]}" for k in got if got[k] != want[k]]
    read = {f"{c['row']},{c['column']}": c["text"] for c in out["cells"]}
    words = {"cells": len(want["text"]), "right": 0, "left_empty": [], "wrong": []}
    for place, text in want["text"].items():
        said = read.get(place)
        if (said or "") == text and not (text == "" and said is None):
            words["right"] += 1
        elif not said:
            words["left_empty"].append(place)
        else:
            words["wrong"].append({"cell": place, "drawn": text, "read": said})
    return misses, words


def main(state, seed, evidence):
    evidence = Path(evidence)
    evidence.mkdir(parents=True)
    signer = Signer(seed=Path(seed).read_bytes())
    desk = scout.Scout(state, lambda: signer)
    connected.serve(desk)
    tool = get_tool("HIVE-717")
    if why := unavailable(tool):
        sys.exit(why)
    model = desk.in_use("HIVE-717")
    rows = []
    with tempfile.TemporaryDirectory(prefix="tables-", suffix="-") as tmp:
        drawn = Path(tmp) / "drawn"
        drawn.mkdir()
        for name, file, want in cases(drawn):
            job = Path(tmp) / name
            job.mkdir()
            shutil.copyfile(drawn / file, job / file)
            shutil.copyfile(drawn / file, evidence / f"{name}{Path(file).suffix}")
            began, row = time.perf_counter(), {"case": name}
            try:
                execute(tool, {"image": file}, job)
                out = json.loads((job / "table-boxes.json").read_text(encoding="utf-8"))
                for made in ("table.html", "table-boxes.json"):
                    shutil.copyfile(job / made, evidence / f"{name}-{made}")
                if want is None:
                    row.update(structure="MISS", misses=[f"made a table of {out['rows']} rows and {out['columns']} columns"])
                else:
                    misses, words = compare(want, out)
                    row.update(structure="MISS" if misses else "RIGHT", misses=misses, words=words, notes=out["notes"])
            except (Blocked, ValueError) as exc:
                row.update(structure="RIGHT" if want is None else "MISS", refused=str(exc), misses=[] if want is None else ["refused"])
            row["seconds"] = round(time.perf_counter() - began, 2)
            rows.append(row)
    score = {"model": {k: model[k] for k in ("repo", "revision", "bytes")},
             "structure_right": sum(r["structure"] == "RIGHT" for r in rows), "of": len(rows),
             "cells": sum(r.get("words", {}).get("cells", 0) for r in rows),
             "cells_right": sum(r.get("words", {}).get("right", 0) for r in rows),
             "cells_wrong": sum(len(r.get("words", {}).get("wrong", ())) for r in rows),
             "real_table_pictures": "NOT_RUN: the repository has none", "cases": rows}
    (evidence / "score.json").write_text(json.dumps(score, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(score, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:4])
