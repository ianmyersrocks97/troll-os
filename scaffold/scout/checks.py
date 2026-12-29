"""Each need's own acceptance check: small inputs with known answers, and the rule for a pass.

The model never sees an expected answer. Cases marked "must" are the point of the
catalog row (for example: say nothing when the answer is not there), so one miss fails.
Needs that only the owner can mark read their cases from samples/<need>/cases.json.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import specialist_cases as specialists

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
PASS_SHARE = .8
MOST_SAMPLES, FEWEST_SAMPLES = 40, 5
CLOSE = .15     # a lead smaller than this is a tie, so the answer is "not sure"
OWNER_SAMPLES = {
    **specialists.SAMPLES,
    "depth": "photos with points you marked from near to far",
    "style": "pictures you sorted by style, with some that fit none",
}
BUILT = ("punctuation", "names", "sorting", "passage", "tables", "structure", "chat", *OWNER_SAMPLES)

_PARCEL = "The parcel left Oslo on Monday. {}It weighs four kilos and is insured."
_LEASE = "The lease covers the ground floor. {}Pets are allowed with written consent."
CASES = {
    "punctuation": [
        {"id": "two-sentences", "text": "the meeting starts at nine please bring your notes", "ends": {4: "."}, "must": True},
        {"id": "question", "text": "where did you put the keys", "ends": {5: "?"}, "must": True},
        {"id": "statement", "text": "we shipped the order on friday", "ends": {5: "."}},
        {"id": "list", "text": "we need apples pears and plums for the pie", "ends": {2: ",", 8: "."}},
        {"id": "question-then-answer", "text": "is the shop open today yes it closes at six", "ends": {4: "?", 9: "."}},
    ],
    "names": [
        {"id": "person-place", "text": "Maria Lopez will meet us in Chicago on Friday.",
         "expect": [["PER", "Maria Lopez"], ["LOC", "Chicago"]], "must": True},
        {"id": "company", "text": "The invoice from Siemens was approved by Tom Baker.",
         "expect": [["ORG", "Siemens"], ["PER", "Tom Baker"]], "must": True},
        {"id": "two-people", "text": "Aisha Khan asked Peter Novak to call the office in Berlin.",
         "expect": [["PER", "Aisha Khan"], ["PER", "Peter Novak"], ["LOC", "Berlin"]]},
        {"id": "nothing", "text": "Please water the plants and close the window.", "expect": []},
        {"id": "country", "text": "Our supplier in Portugal works with Volkswagen.",
         "expect": [["LOC", "Portugal"], ["ORG", "Volkswagen"]]},
    ],
    "sorting": [
        {"id": "bill", "text": "Your electricity bill of 84 euros is due on the 5th.", "labels": ["money", "travel", "health"], "expect": "money"},
        {"id": "flight", "text": "Your flight to Rome now leaves from gate 12.", "labels": ["money", "travel", "health"], "expect": "travel"},
        {"id": "dentist", "text": "A reminder of your dentist appointment tomorrow at ten.", "labels": ["money", "travel", "health"], "expect": "health"},
        {"id": "team", "text": "Practice is moved to the north pitch, bring your boots.", "labels": ["sports", "cooking", "law"], "expect": "sports"},
        {"id": "same-label-twice", "text": "Your flight to Rome now leaves from gate 12.", "labels": ["travel", "travelling"], "expect": None, "must": True},
    ],
    "passage": [
        {"id": "code", "question": "What is the pickup code?", "text": _PARCEL.format("The pickup code is 7741. "), "expect": "7741", "must": True},
        {"id": "code-removed", "question": "What is the pickup code?", "text": _PARCEL.format(""), "expect": None, "must": True},
        {"id": "rent", "question": "How much is the monthly rent?", "text": _LEASE.format("The monthly rent is 950 euros. "), "expect": "950 euros"},
        {"id": "rent-removed", "question": "How much is the monthly rent?", "text": _LEASE.format(""), "expect": None, "must": True},
        {"id": "origin", "question": "Where did the parcel leave from?", "text": _PARCEL.format(""), "expect": "Oslo"},
    ],
}


def _page(path, tables=(), chart=None, spanning=False):
    """Draw a page with ruled tables, and maybe a bar chart that is not one."""
    from PIL import Image, ImageDraw

    page = Image.new("RGB", (850, 1100), "white")
    pen = ImageDraw.Draw(page)
    for line in range(3):
        pen.text((80, 40 + 18 * line), "Quarterly report. Figures below are in thousands of units.", fill="black")
    for x, y, columns, rows in tables:
        for r in range(rows + 1):
            pen.line((x, y + 36 * r, x + 150 * columns, y + 36 * r), fill="black", width=2)
        for c in range(columns + 1):
            top = y + 36 if spanning and 1 < c < columns else y
            pen.line((x + 150 * c, top, x + 150 * c, y + 36 * rows), fill="black", width=2)
        for r in range(rows):
            for c in range(columns):
                if (r, c) == (2, 1) or spanning and r == 0 and c > 1:
                    continue   # a blank cell, or one covered by the spanning header
                pen.text((x + 150 * c + 12, y + 36 * r + 11), "Sales by year" if spanning and (r, c) == (0, 1)
                         else f"Head {c + 1}" if r == 0 else str((r * 37 + c * 91) % 500), fill="black")
    if chart:
        x, y = chart
        pen.line((x, y, x, y + 200, x + 320, y + 200), fill="black", width=2)
        for bar, tall in enumerate((60, 140, 95, 170)):
            pen.rectangle((x + 30 + 70 * bar, y + 200 - tall, x + 70 + 70 * bar, y + 200), fill="steelblue")
    page.save(path)
    return str(path)


def _drawn(check, folder):
    def box(x, y, columns, rows):
        return [x, y, x + 150 * columns, y + 36 * rows]
    if check == "tables":
        two, one, low = [(80, 150, 4, 6), (80, 820, 4, 5)], [(120, 300, 4, 8)], [(80, 640, 3, 7)]
        return [
            {"id": "two-and-chart", "image": _page(folder / "two.png", two, (100, 480)), "expect": [box(*t) for t in two], "must": True},
            {"id": "one", "image": _page(folder / "one.png", one), "expect": [box(*t) for t in one]},
            {"id": "one-and-chart", "image": _page(folder / "low.png", low, (400, 250)), "expect": [box(*t) for t in low]},
            {"id": "only-chart", "image": _page(folder / "none.png", (), (200, 400)), "expect": [], "must": True},
        ]
    from PIL import Image
    made = []
    for name, columns, rows, spanning, must in (("plain", 4, 6, False, False), ("spanning", 4, 6, True, True),
                                                ("wide", 5, 4, False, False), ("tall", 3, 9, False, False)):
        path = folder / (name + ".png")
        _page(path, [(20, 120, columns, rows)], spanning=spanning)
        with Image.open(path) as page:   # structure models read the table alone, with a small margin
            table = page.crop((0, 100, 40 + 150 * columns, 140 + 36 * rows))
        table.save(path)
        made.append({"id": name, "image": str(path), "expect": {"rows": rows, "columns": columns, "spanning": spanning}, "must": must})
    return made


def _samples(check, folder):
    """The owner's own marked files. Names stay on this device and must be inside the samples folder."""
    folder = Path(folder)
    try:
        rows = json.loads((folder / "cases.json").read_text(encoding="utf-8"))
        cases = []
        for i, row in enumerate(rows[:MOST_SAMPLES]):
            if check in specialists.SAMPLES:
                cases.append({"id": f"sample-{i + 1}", **specialists.sample(check, folder, row)})
                continue
            image = (folder / row["image"]).resolve()
            if not image.is_relative_to(folder.resolve()) or not image.is_file():
                raise ValueError
            case = {"id": f"sample-{i + 1}", "image": str(image)}
            if check == "depth":
                case["points"] = [[float(x), float(y)] for x, y in row["near_to_far"]]
                if len(case["points"]) < 2:
                    raise ValueError
            else:
                case["labels"], case["expect"] = [str(x) for x in row["labels"]], row["answer"]
                if len(case["labels"]) < 2 or case["expect"] not in (None, *case["labels"]):
                    raise ValueError
            cases.append(case)
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if check in specialists.SAMPLES and not specialists.balanced(check, cases):
        return []
    return cases


def why_not(check, samples):
    """A reason the trial cannot be done, known before anything is downloaded."""
    if check not in BUILT:
        return "The trial for this kind of model is not built yet, so there is no fair way to test it."
    if check in OWNER_SAMPLES:
        cases = _samples(check, samples)
        if cases is None:
            return f"The file {Path(samples) / 'cases.json'} could not be read, so there is nothing to test it with."
        if len(cases) < FEWEST_SAMPLES:
            return (f"It can only be tested with your own examples: {OWNER_SAMPLES[check]}. "
                    f"Attach cases.json and {FEWEST_SAMPLES} to 15 files, then say try number N with my examples.")
    return ""


def cases_for(check, samples, scratch):
    if check in OWNER_SAMPLES:
        return _samples(check, samples)
    return CASES[check] if check in CASES else _drawn(check, Path(scratch))


def asked(case):
    """What the model's process is told: never the answer."""
    return {k: v for k, v in case.items() if k not in ("expect", "ends", "must")}


def _overlap(a, b):
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    both = max(w, 0) * max(h, 0)
    return both / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - both or 1)


def _choice(scores, labels):
    top = sorted(scores, reverse=True)
    return labels[scores.index(top[0])] if top[0] - top[1] >= CLOSE else None


def right(check, case, said):
    if check in specialists.SAMPLES:
        return specialists.right(check, case, said)
    if check == "punctuation":
        words = said.split()
        bare = [re.sub(r"[.,?!:;-]+$", "", w) for w in words]
        return bare == case["text"].split() and all(words[i].endswith(mark) for i, mark in case["ends"].items())
    if check == "names":
        return sorted(map(tuple, said)) == sorted(map(tuple, case["expect"]))
    if check in ("sorting", "style"):
        return _choice(said, case["labels"]) == case["expect"]
    if check == "passage":
        return (None if said is None else case["text"][said[0]:said[1]].strip(" .")) == case["expect"]
    if check == "tables":
        found = [f["box"] for f in said if "table" in f["label"].casefold()]
        return len(found) == len(case["expect"]) and all(any(_overlap(f, box) >= .7 for f in found) for box in case["expect"])
    if check == "structure":
        count = {k: sum(f["label"].casefold() == k for f in said) for k in ("table row", "table column", "table spanning cell")}
        want = case["expect"]
        return (count["table row"], count["table column"], bool(count["table spanning cell"])) == (
            want["rows"], want["columns"], want["spanning"])
    points = case.get("points")
    return (check == "depth" and isinstance(points, list) and len(said) == len(points) >= 2
            and all(a > b for a, b in zip(said, said[1:])))


def marked(check, cases, answers):
    """[{case_id, passed, latency_s, must}]. A missing or malformed answer is a miss."""
    said = {a["case_id"]: a for a in answers}
    runs = []
    for case in cases:
        a = said.get(case["id"])
        try:
            passed = a is not None and bool(right(check, case, a["said"]))
        except (TypeError, ValueError, KeyError, IndexError, AttributeError):
            passed = False
        runs.append({"case_id": case["id"], "passed": passed, "latency_s": a["latency_s"] if a else 0.0,
                     "must": bool(case.get("must"))})
    return runs


def passes(runs):
    return bool(runs) and all(r["passed"] for r in runs if r["must"]) and \
        sum(r["passed"] for r in runs) >= PASS_SHARE * len(runs)
