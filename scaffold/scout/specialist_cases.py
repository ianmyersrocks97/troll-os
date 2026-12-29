"""Input bounds, output shape and independent owner checks, shared by Scout and the five jobs."""
from __future__ import annotations

import math
import re
import wave

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
SAMPLES = {
    "language": "short WAV clips in two or more languages and a mixed clip to decline",
    "sound": "WAV clips marked with the sound heard each second, including quiet clips",
    "prop": "photos marked with the object's box, including photos without it",
    "handwriting": "cropped lines of your handwriting with your own transcript",
    "chart": "charts with known tables and ambiguous charts to decline",
}


def valid(ok):
    if not ok:
        raise ValueError("Check the marked examples or the kept model's result.")


def phrase(value, length=100):
    valid(type(value) is str and 0 < len(value) <= length and value.strip() and value.isprintable())
    return value


def wav(path):
    """16 kHz, signed 16-bit mono, 0.5 to 30 seconds. No generic media decoder."""
    try:
        with wave.open(str(path), "rb") as recording:
            frames = recording.getnframes()
            if (recording.getsampwidth(), recording.getframerate(), recording.getnchannels()) == (2, 16000, 1):
                if 8000 <= frames <= 480000 and len(raw := recording.readframes(frames)) == 2 * frames:
                    return raw
    except (wave.Error, EOFError):
        pass
    raise ValueError("Choose a 16-bit mono WAV at 16 kHz between half a second and 30 seconds.")


def table(rows):
    """Rectangular estimates with named columns, row labels and numeric observations only."""
    valid(type(rows) is list and 3 <= len(rows) <= 65 and type(rows[0]) is list and 2 <= len(rows[0]) <= 12)
    for i, row in enumerate(rows):
        valid(type(row) is list and len(row) == len(rows[0]))
        for j, cell in enumerate(row):
            phrase(cell, 72)
            if i and j:
                valid(re.fullmatch(r"[-+]?\d{1,15}(?:\.\d{1,10})?%?", cell))
    valid(len(set(rows[0])) == len(rows[0]) and len({r[0] for r in rows[1:]}) == len(rows) - 1)
    for column in list(zip(*rows[1:]))[1:]:
        valid(len({x.endswith("%") for x in column}) == 1)
    return rows


def box(bounds, size):
    valid(type(bounds) is list and len(bounds) == 4 and all(type(n) in (int, float) and math.isfinite(n) for n in bounds))
    x, y, a, b = bounds
    valid(0 <= x < a <= size[0] and 0 <= y < b <= size[1])
    return bounds


def output(check, case, said):
    """Re-validate even when checking a previously saved result."""
    if check == "language":
        return None if said is None else phrase(said)
    if check == "sound":
        valid(type(said) is list and len(said) == (case["frames"] + 15999) // 16000)
        return [None if label is None else phrase(label) for label in said]
    if check == "prop":
        valid(type(said) is list and len(said) <= 20)
        for item in said:
            valid(type(item) is dict and set(item) == {"box", "score"} and type(item["score"]) in (int, float)
                  and .3 <= item["score"] <= 1)
            box(item["box"], case["size"])
        return said
    if check == "handwriting":
        return None if said is None else phrase(said, 256)
    valid(check == "chart")
    return None if said is None else table(said)


def sample(check, folder, row):
    from PIL import Image

    field = "audio" if check in ("language", "sound") else "image"
    path = (folder / row[field]).resolve()
    valid(path.is_relative_to(folder.resolve()) and path.is_file() and path.stat().st_size <= 16 << 20)
    case = {field: str(path), "expect": row["answer"]}
    if field == "audio":
        valid(row.get("consent") is True)
        case["frames"] = len(wav(path)) // 2
    else:
        with Image.open(path, formats=("PNG", "JPEG")) as picture:
            valid(picture.width * picture.height <= 16_000_000 and not getattr(picture, "is_animated", False))
            case["size"] = list(picture.size)
    if check == "prop":
        case["query"] = phrase(row["query"], 64)
        if row["answer"] is not None:
            box(row["answer"], case["size"])
    else:
        output(check, case, row["answer"])
    case["must"] = row["answer"] is None or check == "sound" and not any(row["answer"])
    return case


def balanced(check, cases):
    if not cases:
        return False
    answers = [c["expect"] for c in cases]
    if check == "language":
        return None in answers and len(set(answers)) >= 3
    if check == "sound":
        return any(not any(row) for row in answers) and any(any(row) for row in answers)
    if check == "handwriting":
        return all(answers)
    return None in answers and any(answers)


def right(check, case, said):
    from .checks import _overlap

    answer = output(check, case, said)
    target = case["expect"]
    if check == "prop":
        return not answer if target is None else len(answer) == 1 and _overlap(answer[0]["box"], target) >= .5
    return target == answer
