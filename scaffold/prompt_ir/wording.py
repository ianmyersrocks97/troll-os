"""Stage 6 has a reader: the same meaning, worded for the model that gets it. Rules are data (fixtures/models.json), each marked "guide" or "measured here".

A profile is looked up by the exact id of the model that serves the call. An unknown one gets the neutral default, and "known" says so.
Nothing is ever cut to fit: too long is a ValueError, so the order goes back to its writer. Standard library only; the picture stage imports this too.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

MODELS = Path(__file__).resolve().parent / "fixtures" / "models.json"
NEGATION = re.compile(r"\b(no|not|without|never)\b", re.I)


def profile(model: str | None) -> dict[str, Any]:
    data = json.loads(MODELS.read_text("utf8"))
    return {**data["default"], **data["models"].get(model, {}), "model": model, "known": model in data["models"]}


def positive(text: str) -> tuple[str, list[str]]:
    """The text without what it says is absent, and those pieces. For a reader that sees the word "beard" in "no beard"."""
    kept, unsaid = [], []
    for clause in re.split(r"(?<=[,;:.])\s+", text):
        if not (found := NEGATION.search(clause)):
            kept.append(clause)
            continue
        end = clause[-1] if clause[-1] in ",;:." else ""
        unsaid.append(clause[found.start():].rstrip(",;:. "))
        if head := re.sub(r"(\s*\b(and|or|but|with|has|have|is|are|there))+\s*$", "", clause[:found.start()].rstrip(), flags=re.I).strip(" ,;:"):
            kept.append(head + end)
    return re.sub(r"[,;:]$", ".", " ".join(kept).strip()), unsaid


def say(reader: dict[str, Any], parts: list[tuple[str, Any]]) -> tuple[str, list[str]]:
    """(role, content) pairs -> (the prompt for this reader, what it leaves unsaid). Content is text, or a list for a reader of fields."""
    rank = {role: i for i, role in enumerate(reader["order"])}
    lines, unsaid = [], []
    for role, content in sorted((p for p in parts if p[1]), key=lambda p: rank.get(p[0], len(rank))):
        if reader["form"] == "fields":
            lines.append(f"{role.upper().replace(' ', '_')}={json.dumps(content, ensure_ascii=False)}")
            continue
        text = content if isinstance(content, str) else "; ".join(content)
        if reader["negation"] == "say what is there":
            text, gone = positive(text)
            unsaid += gone
        text = text.strip()
        lines.append(text if text[-1:] in ".!?" else text.rstrip(",;: ") + ".")
    out = ("\n" if reader["form"] == "fields" else " ").join(lines)
    if reader["max_words"] and (n := len(out.split())) > reader["max_words"]:
        raise ValueError(f"too long for {reader['model']}: {n} words, there is room for {reader['max_words']}; say it shorter, but keep every must-have")
    return out, unsaid
