"""Five optional offline readers. Only the Scout can supply a signed, tested and kept model."""
from __future__ import annotations

import re
import wave
from pathlib import Path
from tempfile import TemporaryDirectory

from scaffold.scout import connected
from scaffold.scout.specialist_cases import output, wav
from .capture_policy import require_capture
from .execution import cancelled, stopped
from .productivity_base import digest, load, report, require, source, text, tools
from .table_reader import _picture

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
_SPECS = {
    663: ("identify the spoken language", "One short 16 kHz mono WAV. Uncertain or conflicting labels yield no choice."),
    665: ("bookmark sound events", "One likely sound per second in a 16 kHz mono WAV. Review candidates in the recording."),
    670: ("find a named prop", "Possible object locations in pixels in a single PNG or JPG. Check each match."),
    718: ("read this handwritten line", "One cropped handwritten line. Check the draft against your original crop."),
    719: ("turn this chart into a table", "Estimates for one simple chart. Check the axes, units and scale before using them."),
}
_KIND = {663: "language", 665: "sound", 670: "prop", 718: "handwriting", 719: "chart"}


def _input(n, data, root):
    if n in (663, 665):
        require(set(data) == {"audio", "consent"} and data["consent"] is True,
                "Confirm consent to process this recording locally.")
        path = source(root, data["audio"], (".wav",), 2 << 20)
        return {"frames": len(wav(path)) // 2}, path, None
    require_capture(data)
    require(set(data) <= {"image", "capture_consent"} | ({"query"} if n == 670 else set()))
    image = _picture(root, data["image"])
    case = {"size": list(image.size)}
    if n == 670:
        query = text(data["query"], 64)
        require(re.fullmatch(r"[\w -]+", query), "Give the object a short name.")
        case["query"] = query
    return case, source(root, data["image"], maximum=16 << 20), image


def _body(n, case, path, said, model):
    said = output(_KIND[n], case, said)
    result = {"source_sha256": digest(path), "model": {k: text(model[k]) for k in ("repo", "revision")},
              "review": _SPECS[n][1], **case}
    if n == 665:
        result["seconds"] = [{"start": i, "end": min(i + 1, case["frames"] / 16000), "candidate": label}
                             for i, label in enumerate(said)]
    else:
        result[{663: "language", 670: "matches", 718: "draft", 719: "estimates"}[n]] = said
    return result


def _run(n, data, root):
    case, path, image = _input(n, data, root)
    key = f"HIVE-{n}"
    with TemporaryDirectory(dir=root, prefix="reader-") as scratch:
        if image is not None:
            picture = Path(scratch) / "crop.png"
            image.save(picture)
            request = dict(case, image=str(picture))
        else:
            request = dict(case, audio=str(path))
        said, model = connected.ask(key, request, scratch, cancelled)
    stopped(cancelled)
    require(model["need"] == key and model["check"] == _KIND[n])
    return {"files": [report(root, key.lower(), _body(n, case, path, said, model))]}


def _check(n, data, result, root):
    case, path, _ = _input(n, data, root)
    [file] = result["files"]
    body = load(root, file)
    said = ([row["candidate"] for row in body["seconds"]] if n == 665
            else body[{663: "language", 670: "matches", 718: "draft", 719: "estimates"}[n]])
    return file == f"hive-{n}.json" and body == _body(n, case, path, said, body["model"])


def _example(n, root):
    if n in (663, 665):
        with wave.open(str(root / "silence.wav"), "wb") as audio:
            audio.setparams((1, 2, 16000, 0, "NONE", "none"))
            audio.writeframes(bytes(32000))
        return {"audio": "silence.wav", "consent": True}
    from PIL import Image, ImageDraw
    image = Image.new("RGB", (400, 180), "white")
    pen = ImageDraw.Draw(image)
    if n == 670:
        pen.ellipse((120, 25, 250, 155), fill="red")
    if n == 718:
        pen.line([(40, 30), (40, 150), (75, 90), (110, 150), (110, 30)], "black", 4)
        pen.line([(150, 34), (200, 34), (175, 34), (175, 150), (150, 150), (200, 150)], "black", 4)
    if n == 719:
        pen.text((10, 4), "Sales in units", fill="black")
        for x, count in ((90, 40), (250, 90)):
            pen.rectangle((x, 145-count, x+60, 145), fill="navy")
            pen.text((x, 125-count), str(count), fill="black")
            pen.text((x, 150), "Jan" if x == 90 else "Feb", fill="black")
    image.save(root / "sample.png")
    return {"image": "sample.png", **({"query": "red ball"} if n == 670 else {})}


TOOLS = tools(_SPECS, _run, _example, _check)
