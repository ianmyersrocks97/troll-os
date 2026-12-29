"""Pantheon driver: a new 3D god from a sentence, through the pipeline that made the 24 (pipelines/pantheon_3d).

Five steps: pictures -> somebody looks -> meshes -> body -> pack. Every step's file is one zip holding everything made so far, so the graph's
hash check covers all of it. Nothing is installed in the Home Room; that stays a separate, reviewed change.
`pictures` and `meshes` take the graphics card through HIVE's swap lane and refuse while the shared ledger shows somebody else on it.
Disposition: EXTEND. media_3d and TripoSR make a plain mesh from one picture: no rig, no face, no clips.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any, Callable

from scaffold.adapters_factory.media_3d import sha256_file
from scaffold.exec_graph.blender_driver import _one
from scaffold.exec_graph.graph import Action, GraphError
from scaffold.prompt_ir.creation import Recipe

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"
PIPELINE = Path(__file__).resolve().parents[2] / "pipelines/pantheon_3d"
ART = Path(os.environ.get("HIVE_PANTHEON_ART", "D:/Repos/hexgenie-pantheon-sources/assets/pantheon_refs"))      # private: never in this repo
FACES = Path(os.environ.get("HIVE_PANTHEON_FACES", "D:/hive-work/pantheon-faces-env/Scripts/python.exe"))       # ADR.md: requirements-faces.lock
_spec = importlib.util.spec_from_file_location("pantheon_make_god", PIPELINE / "make_god.py")
make_god = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(make_god)                       # its check() is the one rule for an order, here and in every stage
RECIPE = Path(__file__).parent / "examples/god.json"
# What the painter needs in an order, learned on the first gods. For whoever turns a wish into one: a person, or the local model through IntentPlanner.fill.
_gods = json.loads((PIPELINE / "gods.json").read_text("utf8"))
GUIDE = (
    "The order goes to a painter who knows nothing about gods and paints only what the words name. Keep everything the WISH asks for, in its own words, and fill in the rest from what is known "
    "of this god: age, build, clothes and colours of the right people and climate.\n"
    "look: one line of ten to twelve parts, each with its material, colour and shape, visible things only, seen from the front, in this order: name and whether man or woman; build, with shoulders and arms; head and face; colour of the eyes; "
    "hair and what is on the head; clothes; arms; legs; shoes. Both hands are empty here: never mention the item in look. No action, mood, magic or background.\n"
    "Clothes, in look: the finest that this people wore in the age of its gods, never plain and never modern. The colours and materials the WISH names lead, the others stay small. Name each layer from the skin outwards with its material, colour and length, its woven or embroidered pattern, "
    "its trim, and the metal ornaments and jewellery; say what covers the legs, as SETTLED tells it, down to where it ends, under any armour.\n"
    "back: the same clothes, hair and headdress as seen from behind, about four short parts, only what shows there: no face, no clasp or buckle of the front.\n"
    "The head and face are human, with hair, unless the WISH itself says the head is an animal's; animals that only belong to the god do not count. Only if it does, say right after the name that the whole head is that of a real animal and which, then its fur or feathers with the colour, its ears, its muzzle or beak "
    "and its eyes, that the fur ends at the top of the neck, and the colour of the bare human skin of neck, arms and hands; then no human face and no human hair.\n"
    "item_look: the item as this god's own people made and used it. Starts with what it really is, by its usual name, no article; then, as KNOWN tells it, its shape from top to bottom with every part that makes it that thing, material and colour; exactly one object, nobody holding it.\n"
    "name: only the god's own name. seed: any number."
)
ANIMAL_GUIDE = (
    "The order goes to a painter who paints only what the words name. Keep everything the WISH asks for, in its own words, and fill in the rest from the real animal.\n"
    "look: one line of eight to ten parts, each with its colour and shape, visible things only, no name: its size and build; its coat with colour, length and thickness as the real animal has it; head, ears, muzzle and colour of the eyes; "
    "legs and paws or hooves; the tail, as long and as full as the real one; last whatever makes it special, with its size, shape and colour and exactly where on the body it grows: on head, neck, shoulders, back or tail, firmly attached, "
    "never loose in the air, never on or between the legs. It has exactly four legs, one head and one tail. No posture, action, mood, person, second animal or background.\n"
    "animal: the kind of animal the WISH names, by its plain usual name only, without magic, material or colour. name: a short name of its own for this creature. colour: of the light around it. seed: any number."
)
KIND = ("What sort of thing does the being in the WISH hold, by how the real one is held? The size is that of the real thing.\n" + "\n".join(f"{kind}: {what}." for kind, (what, _) in make_god.HOLDS.items()))
SEX = "Does the being in the WISH have the body of a woman or of a man? A goddess, queen or priestess is a woman, also with an animal's head."


LEGS_WORN = ("How were the legs of the being in the WISH covered, by what the WISH says, or else by what its own people really wore, a woman or a man, in the age when that being was worshipped? " +
             "Trousers only for a people who wore them then, such as riders and peoples of the cold north.")


def settle(ask: Callable[[str, tuple[str, ...]], str | None]) -> dict[str, Any] | None:
    """How the item is held, and whose pose is borrowed: a woman's for a woman, because the build shows through."""
    kind, sex = ask(KIND, tuple(make_god.HOLDS)), ask(SEX, ("woman", "man"))
    legs = ask(LEGS_WORN, make_god.LEGWEAR)
    if kind is None or sex is None or legs is None:
        return None
    lenders = make_god.HOLDS[kind][1]
    return {"kind": kind, "legs": legs, "body": next((b for b in lenders if make_god.is_woman(_gods[b]["look"]) is (sex == "woman")), lenders[0])}


# What kind of body a wish asks for -> the recipe, the driver's rule for its order, and the guide. "other" has none yet and is refused.
LEGS = ("In the WISH somebody asks for one being. How does the body of that being stand? two: upright on two legs like a person; every god, goddess, spirit or person does, also with an animal's head, and so does whoever wears clothes or holds a thing in a hand, "
        "and also when an animal belongs to them. four: on four legs, as a real four-legged animal does. other: neither, such as a bird, a snake or a fish.")
BODIES = {
    "two": Recipe(json.loads(RECIPE.read_text("utf8")), lambda job: _order(job), GUIDE, make_god.PAINTER, make_god.words, settle),
    "four": Recipe(json.loads(RECIPE.with_name("animal.json").read_text("utf8")), lambda job: _order(job, make_god.check_animal), ANIMAL_GUIDE, make_god.PAINTER, make_god.words),
}


def stage(name: str, python: Path, job: Path) -> None:
    """Never kill a card stage: it has to put the everyday model back. So no time limit here (the engine has its own), and after Ctrl-C,
    which the stage hears too, wait until it has cleaned up."""
    log, stopped = job.parent / "log.txt", None
    with open(log, "w", encoding="utf-8") as out:
        process = subprocess.Popen([str(python), "-B", str(PIPELINE / "make_god.py"), name, str(job)], stdout=out, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL, env={**os.environ, "PYTHONIOENCODING": "utf-8", "HIVE_PANTHEON_ART": str(ART), "HIVE_PANTHEON_FACES": str(FACES)})
        while True:
            try:
                code = process.wait()
                break
            except KeyboardInterrupt as exc:
                stopped = exc
    if stopped:
        raise stopped
    if code:
        raise RuntimeError(f"{name} failed: {' '.join(log.read_text('utf-8', errors='replace').split()[-60:])}")


def _zip(folder: Path, out: Path) -> Path:
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for path in sorted(p for p in folder.rglob("*") if p.is_file()):
            z.writestr(zipfile.ZipInfo(path.relative_to(folder).as_posix()), path.read_bytes())      # no dates: same files, same hash
    return out


def _fresh(out: Path) -> Path:
    """An empty job folder, and nothing left of the last try that could pass for a new result."""
    for old in (*out.glob("*.zip"), out / "LOOK_AT_THIS.png"):
        old.unlink(missing_ok=True)
    job = out / "job"
    if job.exists():
        shutil.rmtree(job)
    job.mkdir()
    return job


def _order(job: Any, rule: Any = make_god.check) -> dict[str, Any]:
    try:
        return rule(job)
    except ValueError as exc:
        raise GraphError(str(exc)) from exc


def pictures(args: dict[str, Any], inputs: list[Path], out: Path) -> Path:
    order = _order(args)
    if inputs:
        raise GraphError("this is the first step")
    if not (ART / order["body"] / "front.png").is_file():
        raise GraphError(f"no picture of {order['body']} in {ART}")
    job = _fresh(out)
    (job / "job.json").write_text(json.dumps(order, indent=1), "utf8")
    stage("pictures", Path(sys.executable), job)
    shutil.copy(job / "sheet.png", out / "LOOK_AT_THIS.png")
    return _zip(job, out / "pictures.zip")


def animal(args: dict[str, Any], inputs: list[Path], out: Path) -> Path:
    """Three pictures of an animal on four legs."""
    order = _order(args, make_god.check_animal)
    if inputs:
        raise GraphError("this is the first step")
    job = _fresh(out)
    (job / "job.json").write_text(json.dumps(order, indent=1), "utf8")
    try:
        stage("animal", Path(sys.executable), job)
    finally:                                             # pictures that disagree are refused, but somebody may want to see why
        if (job / "sheet.png").exists():
            shutil.copy(job / "sheet.png", out / "LOOK_AT_THIS.png")
    return _zip(job, out / "pictures.zip")


def approve(args: dict[str, Any], inputs: list[Path], out: Path) -> Path:
    """The mesh copies every mistake in the pictures and costs the most time, so somebody looks first. The code names these exact pictures."""
    if set(args) != {"seen"}:
        raise GraphError("needs exactly: seen")
    (out / "approved.zip").unlink(missing_ok=True)
    code = sha256_file(_one(inputs))[:12]
    if args["seen"] != code:
        raise RuntimeError(f"look at {inputs[0].parent / 'LOOK_AT_THIS.png'}; if all the pictures are right, set seen={code}, else change the words or the seed")
    return Path(shutil.copy(inputs[0], out / "approved.zip"))


def _later(name: str, python: Path, rule: Any = make_god.check, cast: bool = False):
    def run(args: dict[str, Any], inputs: list[Path], out: Path) -> Path:
        args = dict(args)
        again = args.pop("cast", 0) if cast else 0       # another mesh from the same approved pictures
        if args or type(again) is not int or not 0 <= again < 100:
            raise GraphError("this step takes no words; they were settled with the pictures")
        source, job = _one(inputs), _fresh(out)
        with zipfile.ZipFile(source) as z:
            _order(json.loads(z.read("job.json")), rule)       # the zip may not be ours: a graph file can be edited by hand
            z.extractall(job)                            # drops drive letters, leading slashes and ".."
        if again:
            (job / "cast.json").write_text(json.dumps(again), "utf8")
        (job / "sheet.png").unlink(missing_ok=True)      # the pictures' own sheet: the last step makes a new one
        try:
            stage(name, python, job)
        finally:                                         # also when it was refused: the sheet shows why
            if (job / "sheet.png").exists():
                shutil.copy(job / "sheet.png", out / "LOOK_AT_THIS.png")
        return _zip(job, out / f"{name}.zip")
    return run


def driver() -> dict[str, Action]:
    # Only the check of the code is repeatable. The card, and Blender's photographs taken with it, are not promised to be bit for bit the same.
    return {"paint_pictures": Action(pictures, False), "paint_animal": Action(animal, False), "approve_pictures": Action(approve, True), "build_meshes": Action(_later("meshes", Path(sys.executable), cast=True), False),
            "rig_body": Action(_later("body", Path(sys.executable)), False), "pack_god": Action(_later("pack", FACES), False),
            "build_animal": Action(_later("animal_mesh", Path(sys.executable), make_god.check_animal, True), False), "rig_animal": Action(_later("animal_body", Path(sys.executable), make_god.check_animal), False)}
