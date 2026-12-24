"""Pantheon driver: a new 3D god from a sentence, through the pipeline that made the 24 (pipelines/pantheon_3d).

Five steps: pictures -> somebody looks -> meshes -> body -> pack. Every step's file is one zip holding everything made so far, so the graph's
hash check covers all of it. Nothing is installed in the Home Room; that stays a separate, reviewed change.
`pictures` and `meshes` take the graphics card through HIVE's swap lane and refuse while the shared ledger shows somebody else on it.
Disposition: EXTEND. media_3d and TripoSR make a plain mesh from one picture: no rig, no face, no clips.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import zipfile
from pathlib import Path
from typing import Any

from scaffold.adapters_factory.media_3d import sha256_file
from scaffold.exec_graph.blender_driver import _one
from scaffold.exec_graph.graph import Action, GraphError, check_value

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"
PIPELINE = Path(__file__).resolve().parents[2] / "pipelines/pantheon_3d"
ART = Path(os.environ.get("HIVE_PANTHEON_ART", "D:/Repos/hexgenie-pantheon-sources/assets/pantheon_refs"))      # private: never in this repo
MAKER = Path(json.loads((PIPELINE / "pins.json").read_text("utf8"))["comfyui"]["home"]) / ".venv/Scripts/python.exe"
FACES = Path(os.environ.get("HIVE_PANTHEON_FACES", "D:/hive-work/pantheon-faces-env/Scripts/python.exe"))       # ADR.md: requirements-faces.lock
SLUG = r"(?!(?:con|prn|aux|nul)$)[a-z][a-z_]{1,22}[a-z]"
TEXT = r"[^\x00-\x1f{}]{12,600}"
STEP = {"name": {"type": "string", "constraints": {"pattern": SLUG}}, "look": {"type": "string", "constraints": {"pattern": TEXT}},
        "item": {"type": "string", "constraints": {"pattern": SLUG}}, "item_look": {"type": "string", "constraints": {"pattern": TEXT}},
        "body": {"type": "string", "constraints": {"pattern": SLUG}}, "seed": {"type": "integer", "constraints": {"min": 0, "max": 2**31}}}


def _need(args: dict[str, Any], kinds: dict[str, Any]) -> None:
    if set(args) != set(kinds):
        raise GraphError(f"needs exactly: {', '.join(kinds) or 'nothing'}")
    for k, p in kinds.items():
        check_value(k, p, args[k])


def stage(name: str, python: Path, job: Path) -> None:
    """No time limit from outside: killing a card stage would leave the everyday model unloaded. The engine has its own limits."""
    log = job.parent / "log.txt"
    with open(log, "w", encoding="utf-8") as out:
        code = subprocess.run([str(python), "-B", str(PIPELINE / "make_god.py"), name, str(job)], stdout=out, stderr=subprocess.STDOUT,
                              stdin=subprocess.DEVNULL, env={**os.environ, "PYTHONIOENCODING": "utf-8"}).returncode
    if code:
        raise RuntimeError(f"{name} failed: {' '.join(log.read_text('utf-8', errors='replace').split()[-60:])}")


def _zip(folder: Path, out: Path) -> Path:
    out.unlink(missing_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for path in sorted(p for p in folder.rglob("*") if p.is_file()):
            z.writestr(zipfile.ZipInfo(path.relative_to(folder).as_posix()), path.read_bytes())      # no dates: same files, same hash
    return out


def _fresh(out: Path) -> Path:
    job = out / "job"
    shutil.rmtree(job, ignore_errors=True)
    job.mkdir()
    return job


def pictures(args: dict[str, Any], inputs: list[Path], out: Path) -> Path:
    _need(args, STEP)
    if inputs:
        raise GraphError("this is the first step")
    gods = json.loads((PIPELINE / "gods.json").read_text("utf8"))
    if args["name"] in gods:
        raise GraphError(f"{args['name']} already exists")
    if args["body"] not in gods or not (ART / args["body"] / "front.png").is_file():
        raise GraphError(f"no picture of {args['body']} in {ART}")
    job = _fresh(out)
    (job / "job.json").write_text(json.dumps({**args, "art": str(ART)}, indent=1), "utf8")
    stage("pictures", MAKER, job)
    shutil.copy(job / "sheet.png", out / "LOOK_AT_THIS.png")
    return _zip(job, out / "pictures.zip")


def approve(args: dict[str, Any], inputs: list[Path], out: Path) -> Path:
    """The mesh copies every mistake in the pictures and costs the most time, so somebody looks first. The code names these exact pictures."""
    _need(args, {"seen": {"type": "string"}})
    code = sha256_file(_one(inputs))[:12]
    if args["seen"] != code:
        raise RuntimeError(f"look at {inputs[0].parent / 'LOOK_AT_THIS.png'}; if all four pictures are right, set seen={code}, else change the words or the seed")
    return Path(shutil.copy(inputs[0], out / "approved.zip"))


def _later(name: str, python: Path):
    def run(args: dict[str, Any], inputs: list[Path], out: Path) -> Path:
        _need(args, {})
        job = _fresh(out)
        with zipfile.ZipFile(_one(inputs)) as z:
            z.extractall(job)
        stage(name, python, job)
        return _zip(job, out / f"{name}.zip")
    return run


def driver() -> dict[str, Action]:
    # Only the check of the code is repeatable. The card, and Blender's photographs taken with it, are not promised to be bit for bit the same.
    return {"paint_pictures": Action(pictures, False), "approve_pictures": Action(approve, True), "build_meshes": Action(_later("meshes", MAKER), False),
            "rig_body": Action(_later("body", MAKER), False), "pack_god": Action(_later("pack", FACES), False)}
