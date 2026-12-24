"""One stage of making a new god in a private folder. scaffold/exec_graph/god_driver.py runs this; the 24 gods and the Home Room are never touched.

  <ComfyUI-pantheon3d python> make_god.py pictures|meshes|body <job folder>
  <face_marks.py python>      make_god.py pack                 <job folder>

The job folder holds job.json: {"name", "look", "item", "item_look", "body", "seed"}. "body" is one of the 24 gods: the new one gets that god's
pose, proportions, joints, gestures and way of holding things, so every clip fits. The stages are the ones in ADR.md, pointed at the job folder.
"""
import json
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
VIEWS = ("front", "left", "back")
# Bodies whose marks, pose or colour repairs fit only themselves cannot be borrowed.
OWN = {"face_by_hand", "pose", "keep", "face", "cloth", "no_gold", "violet_skin"}
LEDGER_HOURS = 6                                         # an older start without an end is a forgotten entry, not a running job


def bodies(gods):
    return [g for g, spec in gods.items() if g != "poseidon" and not OWN & set(spec)]      # his gestures are kept in a table of their own


def busy(ledger, now=None):
    """Who says they are using the graphics card. HIVE's swap lane still refuses any other program that is really on it."""
    now, last = now or datetime.now(timezone.utc), {}
    for line in Path(ledger).read_text("utf8", errors="replace").splitlines():
        try:
            row = json.loads(line)
            who, what = str(row.get("writer") or row.get("agent")), str(row.get("action") or row.get("event"))
            when = datetime.fromisoformat(row["ts"].replace("Z", "+00:00"))
            hours = (now - when).total_seconds() / 3600
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if what in ("job-start", "start"):
            last[who] = hours
        elif what in ("job-done", "done", "stop"):
            last.pop(who, None)
    return sorted(who for who, hours in last.items() if hours < LEDGER_HOURS)


def on_card(job, root, stage):
    """Run one generate_gods.py stage on the job's own folders, with its swap lane, ledger entries and restart after a full memory."""
    import generate_gods as gg
    others = busy(gg.COORDINATION)
    if others:
        sys.exit(f"the graphics card is in use by {', '.join(others)}; nothing was started")
    gg.GODS, gg.REFS, gg.WORK = json.loads((root / "gods.json").read_text("utf8")), root / "refs", root / "work"

    def pictures(god, spec, seed, force):
        front = gg.REFS / god / "front.png"
        if not front.exists():
            guide = gg.upload(root / "pose.png", f"{god}_pose.png")
            shutil.move(gg.edit(f"Replace the person with a completely different character: {spec['look']}. From the reference image keep only the pose, the body "
                                f"proportions and the place in the frame; do not keep its face, hair, clothes or colours. Facing the camera exactly. {gg.POSE} {gg.CLEAN}",
                                [guide], seed, 896, 1152), front)
        gg.refs(god, spec, seed, force)                  # the front is there, so this paints the other views from it
        gg.item_refs(god, spec, seed, force)

    def meshes(god, spec, seed, force):
        gg.mesh(god, spec, seed, force)
        gg.item_mesh(god, spec, seed, force)

    gg.STAGES = {"pictures": pictures, "meshes": meshes}
    sys.argv = ["generate_gods.py", stage, "--god", job["name"], "--seed", str(job["seed"])]
    try:
        gg.main()
    except SystemExit as e:
        if e.code:
            raise


def pictures(job, root):
    from PIL import Image

    import pack_home
    gods, art = json.loads((HERE / "gods.json").read_text("utf8")), Path(job["art"])
    if job["name"] in gods or job["body"] not in bodies(gods):
        sys.exit("the name is taken, or that body cannot be borrowed")
    base, held = gods[job["body"]], pack_home.GODS[job["body"]]["item"]["file"]
    spec = {"system": "made by the hive", "crops": {}, "look": job["look"], "views": list(VIEWS), "height": base.get("height", 1.8), "joints": base["joints"],
            "items": {job["item"]: {"look": job["item_look"], "length": base["items"][held]["length"]}}}
    (root / "gods.json").write_text(json.dumps({job["name"]: spec}, indent=1), "utf8")
    (root / "refs" / job["name"]).mkdir(parents=True)
    shutil.copy(art / job["body"] / "front.png", root / "pose.png")
    on_card(job, root, "pictures")
    made = [root / "refs" / job["name"] / f"{v}.png" for v in VIEWS] + [root / "refs" / job["name"] / "items" / f"{job['item']}.png"]
    sheet = Image.new("RGB", (640 * len(made), 820), "white")
    for i, path in enumerate(made):
        picture = Image.open(path).convert("RGB")
        picture.thumbnail((640, 820))
        sheet.paste(picture, (640 * i, 0))
    sheet.save(root / "sheet.png")


def meshes(job, root):
    on_card(job, root, "meshes")


def body(job, root):
    """Blender twice, as in ADR.md: the first pass photographs the raw face, which the clean face picture is lined up with."""
    import finish
    import generate_gods as gg
    god, item = job["name"], job["item"]
    spec = json.loads((root / "gods.json").read_text("utf8"))[god]
    folder = root / "work" / god
    finish.OUT, gg.REFS, gg.WORK = root / "output", root / "refs", root / "work"
    finish.OUT.mkdir(exist_ok=True)
    rig, shots = root / "gods.json", folder / "shots"
    finish.build(folder / "mesh.glb", f"god_{god}", spec["height"], shots, rig)
    shutil.copy(shots / "face.png", folder / "raw_face.png")
    gg.face(god, spec, job["seed"], True)
    finish.build(folder / "mesh.glb", f"god_{god}", spec["height"], shots, rig, folder / "face.png")
    finish.build(folder / "items" / f"{item}.glb", f"item_{god}_{item}", spec["items"][item]["length"], folder / "items" / item)
    for name, rigged in ((f"god_{god}", True), (f"item_{god}_{item}", False)):
        for ending in ("", "_light"):
            try:
                print(name + ending, finish.verify(finish.OUT / f"{name}{ending}.glb", rigged))
            except (AssertionError, KeyError) as e:
                sys.exit(f"{name}{ending}: {e}")


def pack(job, root):
    import hashlib

    import face_marks
    import pack_home as home
    from finish import read_glb
    god, item = job["name"], job["item"]
    face_marks.HERE = root                               # gods.json, the face picture and faces.json
    face_marks.MODEL = Path(sys.prefix) / "face_landmarker.task"     # kept beside its environment; face_marks checks the pin
    sys.argv = ["face_marks.py", "--god", god]
    face_marks.main()
    home.OUT, home.MARKS = root / "output", json.loads((root / "faces.json").read_text("utf8"))
    base = home.GODS[job["body"]]
    held = {k: v for k, v in base["item"].items() if k not in ("twin", "scale")}     # those two repair or slim one god's own item
    home.GODS[god] = {**base, "item": {**held, "file": item, "name": item.replace("_", " ").title()}}
    home.WORK[god] = home.WORK[job["body"]]
    pins = {}
    for quality, ending, *rest in home.QUALITY:
        data = home.pack(god, quality, *rest)
        path = root / f"{god}{ending}.glb"
        path.write_bytes(data)
        clips = {a["name"] for a in read_glb(path)[0]["animations"]}
        lost = {*home.POSEIDON, "BREATHE", "WALK", *home.ACTS} - clips
        if lost or len(data) > 4 * 1024 * 1024:
            sys.exit(f"{path.name}: {len(data)} bytes, missing clips {sorted(lost)}")
        pins[path.name] = {"god": god, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "quality": quality, "texturePixels": rest[1]}
    (root / "pins.json").write_text(json.dumps(pins, indent=2) + "\n", "utf8")


if __name__ == "__main__":
    stage, folder = sys.argv[1], Path(sys.argv[2]).resolve()
    began = time.monotonic()
    {"pictures": pictures, "meshes": meshes, "body": body, "pack": pack}[stage](json.loads((folder / "job.json").read_text("utf8")), folder)
    print(f"{stage} done in {time.monotonic() - began:.0f} s")
