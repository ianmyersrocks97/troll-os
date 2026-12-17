"""Produce two closed, synthetic W28 diagnostic requests. No arbitrary model input."""
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from g1_policy import authorize, ROOT
from scaffold.runner import genie_notes as notes

RECIPES = ("harbor-compare", "orchard-checklist-c1-c3")


def requests():
    rows = []
    for name in RECIPES:
        changes, _ = notes.extract(name)
        claim, = [c for c in changes if c["id"] == "C1"]
        before, after = [claim[side]["text"] for side in ("before", "after")]
        question = (f"Old note: {before}\nNew note: {after}\n"
                    "What is the NEW booking deadline? Return only the date in YYYY-MM-DD format.")
        row = dict(recipe=name, question=question, sources=notes.citations([claim]))
        digest = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()
        rows.append(dict(**row, work_id="HX-W28-" + digest[:24].upper()))
    return rows


def approved():
    rows = requests()
    decisions = authorize(tuple(r["work_id"] for r in rows))
    return [dict(**r, decision=d) for r, d in zip(rows, decisions, strict=True)]


if __name__ == "__main__":
    print(json.dumps(approved(), sort_keys=True))
