"""Run one installed HIVE operation, then re-read and check its actual outputs."""
from __future__ import annotations

import copy
from contextvars import ContextVar
import hashlib
import json
import zipfile
from pathlib import Path

from .core import Blocked, Tool, confined

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
MAX_FILE_COUNT = 128
MAX_BYTES = 32 * 1024 * 1024
# Pass STOP into long subprocess-backed tasks while preserving Tool.run(data, root).
_CURRENT_STOP = ContextVar("current_hive_cancel", default=lambda: False)


def cancelled():
    return _CURRENT_STOP.get()()


# Other formats travel in a ZIP. Active documents do not run in the desk's origin.
SINGLE = frozenset(".png .jpg .jpeg .gif .webp .wav .mp3 .mp4 .glb .pdf .docx .xlsx .pptx .txt .md .json .csv .zip .ics .html .stl .obj".split())


class CheckFailed(ValueError):
    """Execution returned, but the result could not be proven."""


def stopped(check):
    if check():
        raise InterruptedError("Stopped. No result was published.")


def check_outputs(tool: Tool, data, result, root, *, check=lambda: False):
    stopped(check)
    if type(result) is not dict:
        raise CheckFailed("No output record.")
    names = result.get("files")
    if (not isinstance(names, list) or not 0 < len(names) <= MAX_FILE_COUNT
            or not all(isinstance(n, str) for n in names) or len({n.casefold() for n in names}) != len(names)):
        raise CheckFailed("Expected distinct output files.")
    files = {}
    for name in names:
        stopped(check)
        file = confined(root, name)
        with file.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        files[name] = {"sha256": digest, "bytes": file.stat().st_size}
    if not sum(f["bytes"] for f in files.values()):
        raise CheckFailed("No output bytes.")
    if "sha256" in result and result["sha256"] != {name: info["sha256"] for name, info in files.items()}:
        raise CheckFailed("The declared output digest does not match the file.")
    if not tool.verify(data, result, root):
        raise CheckFailed("The operation-specific result check failed.")
    stopped(check)
    return files


def execute(tool: Tool, data: dict, root: Path, *, check=lambda: False):
    """A single execution path for real inputs and explicitly requested proofs."""
    if type(data) is not dict:
        raise ValueError("Use named settings for this operation.")
    stopped(check)
    original = copy.deepcopy(data)
    # Lazy: registry discovery must not load scaffold.learning.
    from scaffold.learning import flight_recorder

    state = _CURRENT_STOP.set(check)
    try:
        with flight_recorder.span(tool.id, settings=(tool.scope, tool.limits)):
            result = tool.run(data, root)
            stopped(check)
            files = check_outputs(tool, original, result, root, check=check)
    finally:
        _CURRENT_STOP.reset(state)
    return {"id": tool.id, "scope": tool.scope, "limits": tool.limits, "files": files}


def deliver(receipt, root, dest, *, check=lambda: False):
    """Only publish explicitly verified files. Omit source assets, scratch files and host paths."""
    files = receipt["files"]
    if sum(row["bytes"] for row in files.values()) > MAX_BYTES:
        raise Blocked("The result exceeds the 32 MiB delivery limit. Choose a shorter or smaller export.")

    def read(name):
        stopped(check)
        file = confined(root, name)
        data = file.read_bytes()
        if hashlib.sha256(data).hexdigest() != files[name]["sha256"]:
            raise CheckFailed("The output changed before delivery.")
        return data

    if len(files) == 1:
        name = next(iter(files))
        suffix = Path(name).suffix.lower()
        if suffix in SINGLE:
            # Keep client-supplied filenames out of the task list.
            target = dest / (receipt["id"].lower() + suffix)
            with target.open("xb") as stream:
                stream.write(read(name))
            return target
    target = dest / (receipt["id"].lower() + ".zip")
    with zipfile.ZipFile(target, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as output:
        for name in files:
            output.writestr("results/" + name, read(name))
        output.writestr("hive-result.json", json.dumps(receipt, ensure_ascii=False, allow_nan=False, indent=2))
    if target.stat().st_size > MAX_BYTES:
        raise Blocked("The exported archive exceeds the 32 MiB delivery limit.")
    return target
