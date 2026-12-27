"""One stage of making a new god in a private folder. scaffold/exec_graph/god_driver.py runs this; the 24 gods and the Home Room are never touched.

  <HIVE python>          make_god.py pictures|meshes|body <job folder>
  <face_marks.py python> make_god.py eyes|pack            <job folder>       (body runs "eyes" itself, with $HIVE_PANTHEON_FACES)
  <HIVE python>          make_god.py animal               <job folder>       (pictures of a four-legged one; it has no mesh or body step yet)

job.json in the job folder is the whole order; check() reads it again before every stage. "body" is one of the 24 gods: the new one gets that
god's pose, proportions, joints, gestures, grip and task, so the item must be the kind that god holds (HOLDS).
"""
import functools
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
VIEWS = ("front", "left", "back")
SLUG = r"(?!(?:con|prn|aux|nul)$)[a-z][a-z_]{1,22}[a-z]"
TEXT = r"[^\x00-\x1f{}]{12,600}"
JOB = {"name": SLUG, "look": TEXT, "item": SLUG, "item_look": TEXT, "kind": r"[a-z]+", "body": SLUG, "colour": r"#[0-9A-Fa-f]{6}"}
MAY = {"back": TEXT}                                     # what is seen from behind; orders from before 26 December have no such line
ANIMAL = {k: JOB[k] for k in ("name", "look", "colour")}
POSTURE = r"\b(sitting|lying|crouch\w*|running(?! (?:along|down|up|from|over|across))|leaping|jumping|rearing|howling|snarling|growling|roaring|bared|open (?:mouth|jaws)|(?:up|stands|standing) on (?:its |two )?hind legs|rider)\b"
# Kind of item -> what it must be like, and the bodies whose grip and task were made for it. Bodies with marks, poses or colour repairs that
# fit only themselves are left out, and so are Odin and Merlin: their arms and head reach out for a wide hat and wide sleeves.
HOLDS = {
    "staff": ("anything as tall as a person or taller, such as a spear, trident, crook or pole: 1.5 to 2.1 m, stands upright beside him, one end on the ground", ("athena", "hera", "sun_wukong")),
    "sceptre": ("anything with a handle that is held up in one fist, such as a rod, torch, bell or mirror: about 1 m, held upright by its lower third", ("hermes", "zeus", "gaia")),
    "orb": ("anything without a handle that lies in one hand, such as a globe, bowl, flame or fruit: about 40 cm, rests on the open palm, nothing below it", ("prometheus", "atlas", "gaia")),
    "pen": ("about 40 cm, a thin tool with its working point down", ("daedalus", "brigid")),
    "hammer": ("anything that strikes, such as a hammer, axe or club: about 85 cm, a heavy head on a handle", ("hephaestus",)),
    "harp": ("about 55 cm, cradled in the left arm and played with the right hand", ("apollo",)),
    "scroll": ("about 40 cm, held up in the left hand and read from", ("iris",)),
}
# Who lends a pose, but holds this kind of item the way another god does: grip, length, gestures and task come from that one. No woman of the 24
# holds a sceptre; Gaia stands with her arms as Hermes does. Her colour repairs stay with her: make_god never takes those over.
HANDS = {("gaia", "sceptre"): "hermes"}
# The 24 had their side views judged one by one. Here a stride in the side view gives the mesh a second pair of shoes (Thor, 26 Dec), and "the face
# is not visible" wiped Janus' second face off the back of his head.
TURN = {
    "left": "Rotate the same character 90 degrees: exact side profile, facing the left edge of the image, showing the left side of the body. Standing still with "
            "both feet together, no step: the near leg completely hides the far leg, so only one leg and only one shoe can be seen.",
    "back": "Rotate the same character 180 degrees: seen exactly from behind, showing everything on the back of the head, the back and the heels. The character looks away from the camera.",
}
# Marked by eye on finished bodies, where the lending god's marks do not fit: joints as in gods.json, robe as in pack_home.GODS (long clothes that
# ballooned at the knee: where they end, how much they swing), views the mesh is made from. All three are always painted and looked at, but a side
# view that still strides is left out, as for Hephaestus himself; without a mark the lending god's own views count;
# face: how far to move the face picture (x, y in pixels of face.png) when onto_face finds no face, as under Thor's helmet;
# one_sided: draw only the outside, for white cloth whose inner wall shows in grey patches once the body is thinned out (on boots it opens cracks);
# mend_back: one more edit of the finished back view, for something there that no words brought out (six tries for Janus' second face).
MARKS = {
    "saraswati": {"robe": (.09, .5), "one_sided": True},
    "hestia": {"robe": (.1, .5), "one_sided": True},
    "amun": {"robe": (.14, .5), "one_sided": True},
    "nike": {"robe": (.17, .5), "one_sided": True},
    "freya": {"joints": {"shoulder": [.107, .71], "elbow": [.195, .633], "wrist": [.285, .572], "hip": [.055, .46], "knee": [.07, .23], "ankle": [.083, .055], "toe": [.095, .02]}},
    "thor": {"face": (0, 26)},
    "khepri": {"face": (0, 12), "joints": {"ankle": [.097, .065], "toe": [.117, .02]}},
    "janus": {"one_sided": True, "mend_back": "Replace the hair on the back of this man's head with a golden metal mask of a bearded man's face: golden forehead, two eyes, nose, mouth and beard, "
                           "looking straight at the camera, as if he had a second, golden face at the back of his head. Keep the laurel wreath, the body seen from behind, the "
                           "clothes, the pose, the arms, the feet, the size and the plain grey background exactly as they are."},
}
LEDGER_HOURS = 6                                         # an older start without an end is a forgotten entry, not a running job


STANCE = ("The animal stands still and square on level ground, all four legs straight, apart and separate, the head level and looking straight ahead, the mouth closed, the tail "
          "held out behind, clear of the hind legs. The whole animal is in the picture, from the nose to the tip of the tail and from the highest point to the paws.")
FUR = "Finely sculpted 3D game animal render, fur in solid clearly shaped locks, even soft studio light, no cast shadows, plain flat light grey background, nothing else in the picture."
# Side view first: it shows the most of a four-legged body, and the other two are painted from it.
ANIMAL_VIEWS = {
    "left": "Exact side profile, facing the left edge of the image, showing the left side of the body. All four legs can be counted: the far front leg and the far hind leg each stand "
            "half a step ahead of the near one, with background showing between them.",
    "front": "Rotate the same animal 90 degrees: seen exactly from the front, the face and chest towards the camera, the two front legs side by side and apart.",
    "back": "Rotate the same animal 180 degrees from its front: seen exactly from behind, the rump and tail towards the camera, the two hind legs side by side and apart. It looks away; no face, no eyes.",
}


def is_woman(look):
    said = re.search(r"\b(woman|goddess|man|god)\b", look, re.I)
    return bool(said) and said[1].lower() in ("woman", "goddess")


def fields(job, needs, may=()):
    if not isinstance(job, dict) or set(job) - set(may) != {*needs, "seed"}:
        raise ValueError(f"the order needs exactly: {', '.join(needs)}, seed")
    for key, pattern in {**needs, **{k: MAY[k] for k in may if k in job}}.items():
        if not isinstance(job[key], str) or not re.fullmatch(pattern, job[key]):
            raise ValueError(f"{key} is not allowed: {job[key]!r:.80}")
    if type(job["seed"]) is not int or not 0 <= job["seed"] < 2**31:
        raise ValueError("seed must be a whole number from 0 to 2147483647")
    gods = json.loads((HERE / "gods.json").read_text("utf8"))
    if job["name"] in gods:
        raise ValueError(f"{job['name']} already exists")
    return gods


def check_animal(job):
    """The same for an animal on four legs: no lender, no item. It is always painted standing, so other postures in the words are refused."""
    fields(job, ANIMAL)
    if said := re.search(POSTURE, job["look"], re.I):
        raise ValueError(f"look must not say {said[0]!r}: it stands still on four legs with its mouth closed, alone")
    return job


def check(job):
    """Refuse an order that could leave its folder, take the name of one of the 24, or put an item in a hand that holds it wrongly."""
    gods = fields(job, JOB, MAY)
    lenders = HOLDS.get(job["kind"], ("", ()))[1]
    if job["body"] not in lenders:
        raise ValueError(f"{job['body']} does not hold a {job['kind']}; " + "; ".join(f"{k}: {', '.join(b)}" for k, (_, b) in HOLDS.items()))
    women = [b for b in lenders if is_woman(gods[b]["look"])]
    if women and is_woman(job["look"]) and job["body"] not in women:      # a man's shoulders and arms show through (26 Dec)
        raise ValueError(f"body: a woman borrows from a woman; for a {job['kind']} that is {' or '.join(women)}")
    return job


def busy(ledger, now=None):
    """Who says they are using the graphics card. HIVE's swap lane still refuses any other program that is really on it."""
    now, last = now or datetime.now(timezone.utc), {}
    if not Path(ledger).exists():
        return []
    for line in Path(ledger).read_text("utf8", errors="replace").splitlines():
        try:
            row = json.loads(line)
            who, what = str(row.get("writer") or row.get("agent")), str(row.get("action") or row.get("event"))
            when = datetime.fromisoformat(row["ts"].replace("Z", "+00:00")).astimezone(timezone.utc)      # without a zone it is this PC's time
        except (ValueError, KeyError, TypeError, AttributeError):
            continue                                     # without a time nobody can tell whether it is still running
        kind = "job" if what.startswith("job-") else "server"
        if what in ("job-start", "start"):
            last[who, kind] = (now - when).total_seconds() / 3600
        elif what in ("job-done", "done", "stop"):
            for ended in (("job", "server") if what == "done" else (kind,)):
                last.pop((who, ended), None)
    return sorted({who for (who, _), hours in last.items() if hours < LEDGER_HOURS})


def on_card(job, root, stage):
    """Run one generate_gods.py stage on the job's own folders, with its swap lane, ledger entries and restart after a full memory."""
    import generate_gods as gg
    others = busy(gg.COORDINATION)
    if others:
        sys.exit(f"the graphics card is in use by {', '.join(others)}; nothing was started")
    gg.GODS, gg.REFS, gg.WORK = json.loads((root / "gods.json").read_text("utf8")), root / "refs", root / "work"
    gg.TURN = {**TURN, "back": TURN["back"] + (f" Seen from behind: {job['back']}." if "back" in job else "")}

    def animal(name, spec, seed, force):
        folder = gg.REFS / name
        for view, turn in ANIMAL_VIEWS.items():
            first = view == "left"
            words = f"One single {spec['look']}. {turn}" if first else f"{turn} Same animal, same coat, same markings, same colours, same size: {spec['look']}."
            shutil.move(gg.edit(f"{words} {STANCE} {FUR}", [] if first else [gg.upload(folder / "left.png", f"{name}_left.png")], seed, *((1152, 896) if first else (896, 1152))), folder / f"{view}.png")

    def pictures(god, spec, seed, force):
        front = gg.REFS / god / "front.png"
        if not front.exists():
            guide = gg.upload(root / "pose.png", f"{god}_pose.png")
            shutil.move(gg.edit(f"Replace the person with a completely different character: {spec['look']}. From the reference image keep only the pose, the size "
                                f"and the heights of head, shoulders, hands, hips, knees and feet in the frame; do not keep its sex, muscles, build, face, hair, clothes or colours: "
                                f"the new character has exactly the sex and build described. Facing the camera exactly. {gg.POSE} {gg.CLEAN}",
                                [guide], seed, 896, 1152), front)
        back = gg.REFS / god / "back.png"
        mend = None if back.exists() else MARKS.get(god, {}).get("mend_back")
        gg.refs(god, spec, seed, force)                  # the front is there, so this paints the other views from it
        if mend:
            shutil.move(gg.edit(mend, [gg.upload(back, f"{god}_back.png")], seed, 896, 1152), back)
        gg.item_refs(god, spec, seed, force)

    def meshes(god, spec, seed, force):
        gg.mesh(god, {**spec, "views": spec["mesh_views"]}, seed, force)
        gg.item_mesh(god, spec, seed, force)

    gg.STAGES = {"pictures": pictures, "meshes": meshes, "animal": animal}
    sys.argv = ["generate_gods.py", stage, "--god", job["name"], "--seed", str(job["seed"])]
    try:
        gg.main()
    except SystemExit as e:
        if e.code:
            raise


def sheet(root, made):
    from PIL import Image
    page = Image.new("RGB", (640 * len(made), 820), "white")
    for i, path in enumerate(made):
        picture = Image.open(path).convert("RGB")
        picture.thumbnail((640, 820))
        page.paste(picture, (640 * i, 0))
    page.save(root / "sheet.png")


def pictures(job, root):
    refs = root / "refs" / job["name"]
    refs.mkdir(parents=True, exist_ok=True)
    shutil.copy(Path(os.environ["HIVE_PANTHEON_ART"]) / job["body"] / "front.png", root / "pose.png")
    try:
        on_card(job, root, "pictures")
    finally:
        (root / "pose.png").unlink()                     # another god's private picture does not travel with the result
    sheet(root, [refs / f"{v}.png" for v in VIEWS] + [refs / "items" / f"{job['item']}.png"])


def animal(job, root):
    refs = root / "refs" / job["name"]
    refs.mkdir(parents=True, exist_ok=True)
    on_card(job, root, "animal")
    sheet(root, [refs / f"{v}.png" for v in ANIMAL_VIEWS])


def meshes(job, root):
    on_card(job, root, "meshes")


def body(job, root):
    """Blender twice, as in ADR.md: the first pass photographs the raw face, which the clean face picture is lined up with."""
    import finish
    import generate_gods as gg
    god, item = job["name"], job["item"]
    spec = json.loads((root / "gods.json").read_text("utf8"))[god]
    folder = root / "work" / god
    os.environ["PANTHEON_OWN_COLOURS"] = "1"
    finish.OUT, gg.REFS, gg.WORK = root / "output", root / "refs", root / "work"
    finish.OUT.mkdir(exist_ok=True)
    shots = folder / "shots"
    finish.build(folder / "mesh.glb", f"god_{god}", spec["height"], shots)
    shutil.copy(shots / "face.png", folder / "raw_face.png")
    gg.face(god, spec, job["seed"], True)
    if not os.environ.get("HIVE_PANTHEON_FACES"):
        sys.exit("set HIVE_PANTHEON_FACES to the Python of the faces environment (ADR.md)")
    if subprocess.run([os.environ["HIVE_PANTHEON_FACES"], "-B", __file__, "eyes", str(root)], stdin=subprocess.DEVNULL).returncode:
        sys.exit("the eyes could not be looked at")
    finish.build(folder / "mesh.glb", f"god_{god}", spec["height"], shots, root / "gods.json", folder / "face.png")
    finish.build(folder / "items" / f"{item}.glb", f"item_{god}_{item}", spec["items"][item]["length"], folder / "items" / item)
    for name, rigged in ((f"god_{god}", True), (f"item_{god}_{item}", False)):
        for ending in ("", "_light"):
            try:
                print(name + ending, finish.verify(finish.OUT / f"{name}{ending}.glb", rigged))
            except (AssertionError, KeyError) as e:
                sys.exit(f"{name}{ending}: {e}")


def wrong(doc, god, clips, shapes):
    """What the Home Room would refuse or show badly in a finished pack; empty when it is fine."""
    extras, bad = doc["nodes"][doc["scenes"][0]["nodes"][0]]["extras"], []
    front = next(n for n in doc["nodes"] if n.get("name") == "guide-face-uv")
    moves = [doc["accessors"][t["POSITION"]] for t in doc["meshes"][front["mesh"]]["primitives"][0].get("targets", [])]
    far = [max(map(abs, a["min"] + a["max"])) for a in moves]
    for fine, what in ((extras["pantheon_id"] == god and extras["pantheon_role"] is None and extras["slot_id"] == "slot:place:unassigned", "it carries another god's name or place"),
                       ({a["name"] for a in doc["animations"]} == clips, "clips are missing"),
                       (.2 < extras["girth"] < 1, f"its reach is {extras['girth']} m"),
                       (len(doc["images"]) == 6 and all(i["mimeType"] == "image/jpeg" for i in doc["images"]), "pictures are missing"),
                       (len(front["extras"]["frontUV"]) == 4 and all(0 <= v <= 1 for v in front["extras"]["frontUV"]), "the face is not where it should be"),
                       (len(far) == shapes and all(0 < v < .05 for v in far), f"the face moves {far} m")):
        if not fine:
            bad.append(what)
    return bad


def look_for_marks(job, root, *extra):
    import face_marks
    face_marks.HERE = root                               # gods.json, the face picture and faces.json
    face_marks.MODEL = Path(sys.prefix) / "face_landmarker.task"     # kept beside its environment; face_marks checks the pin
    sys.argv = ["face_marks.py", "--god", job["name"], *extra]
    face_marks.main()


def shift(raw, picture):
    """How far to move the face picture (x, y in pixels) so its eyes, nose and mouth lie on those of the mesh. Both: those four places. (0, 0) when they
    disagree, for then the bake is too smeared to go by, as on Selene."""
    import numpy as np
    off = np.asarray(raw, float) - np.asarray(picture, float)
    return (0, 0) if np.ptp(off, 0).max() > 20 else tuple(int(v) for v in off.mean(0).round())


def onto_face(job, root):
    """The mesh's head is not always where the picture has it: Freya's eyes came out on her helmet, 45 px too high (26 Dec)."""
    import face_marks as fm
    import numpy as np
    from PIL import Image
    folder = root / "work" / job["name"]
    finder = fm.vision.FaceLandmarker.create_from_options(fm.vision.FaceLandmarkerOptions(
        base_options=fm.BaseOptions(model_asset_path=str(Path(sys.prefix) / "face_landmarker.task")), min_face_detection_confidence=.1, min_face_presence_confidence=.1))
    pictures = [Image.open(folder / n).convert("RGB") for n in ("raw_face.png", "face.png")]
    found = [finder.detect(fm.mp.Image(image_format=fm.mp.ImageFormat.SRGB, data=np.asarray(p))).face_landmarks for p in pictures]
    x, y = shift(*([(f[0][i].x * p.width, f[0][i].y * p.height) for i in (468, 473, 1, 13)] for f, p in zip(found, pictures))) if all(found) else (0, 0)
    x, y = MARKS.get(job["name"], {}).get("face", (x, y))
    print(f"{job['name']} face moved {x:+d} {y:+d} px")
    if x or y:
        face = pictures[1]
        moved = Image.new("RGB", face.size, face.getpixel((5, 5)))
        moved.paste(face, (x, y))
        moved.save(folder / "face.png")


def eyes(job, root):
    onto_face(job, root)
    look_for_marks(job, root, "--eyes")


def one_sided(glb):
    """The same GLB with its first material, his skin and cloth, drawn from outside only. Here, because the packer of the 24 is pinned."""
    end = 20 + int.from_bytes(glb[12:16], "little")
    text = glb[20:end].rstrip().replace(b'"doubleSided":true', b'"doubleSided":false', 1)
    text += b" " * (-len(text) % 4)
    rest = text + glb[end:]
    return glb[:8] + (20 + len(rest)).to_bytes(4, "little") + len(text).to_bytes(4, "little") + glb[16:20] + rest


def hem(points, triangles):
    """How high his clothes end, in parts of his height, when they are long enough to balloon at the knee; else None. Below a hem one can look
    between his legs; above it cloth closes the middle in front and behind. Right for all nine of 26 December: four long robes, five without.
    ponytail: a coat open in front, or legs grown together, reads as no robe or as a longer one; a mark in MARKS still wins."""
    import numpy as np
    corners = points[triangles] / points[:, 1].max()
    middle = corners[(corners[:, :, 0].min(1) < 0) & (corners[:, :, 0].max(1) > 0)].mean(1)
    for low in np.arange(.02, .2, .01):
        depth = middle[(middle[:, 1] >= low) & (middle[:, 1] < low + .03), 2]
        if len(depth) > 1 and np.ptp(depth) > .08:
            return round(float(min(middle[(middle[:, 1] >= low) & (middle[:, 1] < low + .03), 1])), 3)
    return None


def pack(job, root):
    import hashlib

    import numpy as np

    import faces
    import pack_home as home
    from finish import read_glb
    god, item = job["name"], job["item"]
    (root / "faces.json").unlink(missing_ok=True)
    look_for_marks(job, root)
    home.OUT, home.MARKS = root / "output", json.loads((root / "faces.json").read_text("utf8"))
    hands = HANDS.get((job["body"], job["kind"]), job["body"])
    base = {k: v for k, v in {**home.GODS[job["body"]], **{k: home.GODS[hands][k] for k in ("item", "feel")}}.items() if k not in ("role", "domain", "place", "seed", "robe")}      # his job, his clothes: not his body
    held = {k: v for k, v in base["item"].items() if k not in ("twin", "scale")}     # those two repair or slim one god's own item
    home.GODS[god] = {**base, "role": None, "place": "unassigned", "seed": job["colour"], "item": {**held, "file": item, "name": item.replace("_", " ").title()}}
    doc, blob = read_glb(root / "output" / f"god_{god}.glb")
    skin = doc["meshes"][0]["primitives"][0]
    found = hem(np.array(home.values(doc, blob, skin["attributes"]["POSITION"])), np.array(home.values(doc, blob, skin["indices"])).astype(int).reshape(-1, 3))
    robe = MARKS.get(god, {}).get("robe", found and (found, .5))
    print(f"{god} robe: {robe}, measured {found}")
    if robe:
        home.GODS[god]["robe"] = robe
    home.WORK[god] = home.WORK[hands]
    home.faces.build = functools.partial(faces.build, arched=True)      # here, so the packer of the 24 stays as it is
    pins = {}
    for quality, ending, *rest in home.QUALITY:
        rest[1] *= 1 + (quality == "full")               # his skin lies in small pieces, so at 1024 px his pupils blur; there is room for 2048
        data = home.pack(god, quality, *rest)
        if MARKS.get(god, {}).get("one_sided"):
            data = one_sided(data)
        path = root / f"{god}{ending}.glb"
        path.write_bytes(data)
        bad = wrong(read_glb(path)[0], god, {*home.POSEIDON, "BREATHE", "WALK", *home.ACTS}, len(faces.SHAPES))
        if bad or len(data) > 4 * 1024 * 1024:
            sys.exit(f"{path.name}, {len(data)} bytes: {'; '.join(bad) or 'too large'}")
        pins[path.name] = {"god": god, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "quality": quality, "texturePixels": rest[1]}
    (root / "pins.json").write_text(json.dumps(pins, indent=2) + "\n", "utf8")
    work = root / "work" / god
    sheet(root, [work / "shots" / "posed.png", work / "shots" / "left.png", work / "shots" / "back.png", work / "marks.png", work / "items" / item / "front.png"])


def main():
    stage, root = sys.argv[1], Path(sys.argv[2]).resolve()
    began = time.monotonic()
    try:
        job = (check_animal if stage == "animal" else check)(json.loads((root / "job.json").read_text("utf8")))
    except ValueError as e:
        sys.exit(str(e))
    if stage == "animal":
        (root / "gods.json").write_text(json.dumps({job["name"]: {"look": job["look"]}}, indent=1), "utf8")
        animal(job, root)
        return print(f"{stage} done in {time.monotonic() - began:.0f} s")
    import pack_home
    gods, hands = json.loads((HERE / "gods.json").read_text("utf8")), HANDS.get((job["body"], job["kind"]), job["body"])
    base, held = gods[job["body"]], pack_home.GODS[hands]["item"]["file"]
    spec = {"system": "made by the hive", "crops": {}, "look": job["look"], "views": list(VIEWS), "mesh_views": MARKS.get(job["name"], {}).get("views", base.get("views", list(VIEWS))), "height": base.get("height", 1.8), "joints": {**base["joints"], **MARKS.get(job["name"], {}).get("joints", {}), "borrowed": True}, "face_as_framed": True,
            "items": {job["item"]: {"look": job["item_look"], "length": gods[hands]["items"][held]["length"]}}}
    (root / "gods.json").write_text(json.dumps({job["name"]: spec}, indent=1), "utf8")      # always from the checked order, never from an earlier step
    {"pictures": pictures, "meshes": meshes, "body": body, "eyes": eyes, "pack": pack}[stage](job, root)
    print(f"{stage} done in {time.monotonic() - began:.0f} s")


if __name__ == "__main__":
    main()
