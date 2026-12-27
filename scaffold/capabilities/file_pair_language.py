"""Assign two selected basenames to a private task. Never accept a client directory or key text."""
from __future__ import annotations

from pathlib import Path
import re

from scaffold.creative.design import ActionError
from .core import confined
from .execution import stopped
from .productivity_base import BUDGET, require, source

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


def parse(words, names):
    request = re.sub(r"^(?:(?:can|could|would) you )?(?:please )?", "",
                     " ".join(words.casefold().split()).rstrip("!?."))
    if re.fullmatch(r"(?:sync|synchronize|merge) (?:these |my |the )?(?:two |2 )?(?:zip files|zip snapshots)"
                    r"(?: keeping conflicts separate| into two copies)?", request):
        n = 28
    elif re.fullmatch(r"(?:combine|consolidate|archive) (?:these |my |the )?(?:two |2 )?"
                      r"(?:project zips|project zip files|projects from zip files)(?: for review)?", request):
        n = 40
    elif m := re.fullmatch(r"(?:encrypt|seal) (?:my|this|the selected) (file|journal entry|journal)"
                           r" (?:with|using) (?:my |a |the )?(?:separate |local |selected ){0,2}key file", request):
        n = 29 if m[1] == "file" else 86
    else:
        return None
    if n in (28, 40):
        if len(names) != 2 or not all(Path(f).suffix.lower() == ".zip" for f in names):
            raise ActionError("Choose two ZIP files with the files at the top level.")
        return n, {"archives": names.copy()}
    keys = [f for f in names if Path(f).suffix.lower() == ".key"]
    if len(names) != 2 or len(keys) != 1:
        raise ActionError("Choose one document and one separate local .key file. Never type the key here.")
    doc = next(f for f in names if f != keys[0])
    if n == 86 and Path(doc).suffix.lower() not in (".txt", ".md"):
        raise ActionError("Choose a text or Markdown journal entry.")
    return n, {"key_file": keys[0], "privacy": "encrypted",
               "source" if n == 29 else "journal_file": doc}


def bind(number, data, root, names, stop):
    """Adapt trusted picker copies to existing path-based operations after approval."""
    if number == 86 and "journal_file" in data:
        require(set(data) == {"key_file", "privacy", "journal_file"} and
                data["privacy"] == "encrypted" and len(names) == 2 and
                {data["journal_file"], data["key_file"]} == set(names))
        raw = source(root, data["journal_file"], (".md", ".txt"), 256000).read_bytes()
        return {"entry": raw.decode("utf-8"), "privacy": "encrypted", "key_file": data["key_file"]}
    if number not in (28, 40) or "archives" not in data:
        return data
    from .office_tools_files import _unpack, _CODE, _SAFE, MAX_FILES

    require(set(data) == {"archives"} and data["archives"] == names and len(names) == 2)
    groups = []
    count = total = 0
    for name, side in zip(names, ("left", "right")):
        stopped(stop)
        contents = _unpack(root, name, _CODE if number == 40 else _SAFE - {".zip"})
        total += sum(map(len, contents.values()))
        count += len(contents)
        require(total <= BUDGET and count <= MAX_FILES and (number != 40 or len(contents) <= 30),
                "Split the selection into smaller projects.")
        require(all("/" not in f and "\\" not in f for f in contents),
                "Use ZIP archives with files at the top level only.")
        groups.append((side, contents))
    # Both archives were checked before writing the first private file.
    projects = []
    for side, contents in groups:
        confined(root, side, must_exist=False).mkdir(mode=0o700)
        files = []
        for leaf, payload in contents.items():
            stopped(stop)
            relative = f"{side}/{leaf}"
            with confined(root, relative, must_exist=False).open("xb") as stream:
                stream.write(payload)
            files.append(relative)
        projects.append({"id": side, "depends": [], "files": files})
    if number == 40:
        return {"projects": projects}
    return {"left": "left", "right": "right", "policy": "merge-uncontested",
            "files": [name for project in projects for name in project["files"]]}
