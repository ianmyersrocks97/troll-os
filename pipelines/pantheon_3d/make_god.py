"""One stage of making a new god in a private folder. scaffold/exec_graph/god_driver.py runs this; the 24 gods and the Home Room are never touched.

  <HIVE python>          make_god.py pictures|meshes|body <job folder>
  <face_marks.py python> make_god.py eyes|pack            <job folder>       (body runs "eyes" itself, with $HIVE_PANTHEON_FACES)
  <HIVE python>          make_god.py animal|animal_mesh|animal_body <job folder>       (a four-legged one: pictures, mesh, then joints, weights, stand and walk)

job.json in the job folder is the whole order; check() reads it again before every stage. "body" is one of the 24 gods: the new one gets that
god's pose, proportions, joints, gestures, grip and task, so the item must be the kind that god holds (HOLDS).
"""
import functools
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
VIEWS = ("front", "left", "back")
SLUG = r"(?!(?:con|prn|aux|nul)$)[a-z][a-z_]{1,22}[a-z]"
TEXT = r"[^\x00-\x1f{}]{12,600}"
JOB = {"name": SLUG, "look": TEXT, "item": SLUG, "item_look": TEXT, "kind": r"[a-z]+", "body": SLUG, "colour": r"#[0-9A-Fa-f]{6}"}
# What an order may leave out: what is seen from behind, what covers the legs (orders from before 26 and 27 December have neither), and photographs to paint from.
LEGWEAR = ("long dress or skirt", "short skirt or kilt", "trousers", "long robe or gown")
PHOTO = r"|[a-z0-9][a-z0-9_.-]{1,60}"
WRONG = "(?:back hand [12]|(?:front|back) shoulder [12](?: [a-z][a-z -]{2,40})?|back neck|item)"      # parts somebody who looked at the earlier pictures wants mended, 1 on the left of the picture: "back hand 1, front shoulder 1 gold cape, item"
MAY = {"back": TEXT, "legs": "|".join(LEGWEAR), "item_picture": PHOTO, "look_picture": PHOTO, "earlier_picture": PHOTO, "head": "|human|animal", "wrong": rf"|{WRONG}(?:, {WRONG})*"}
MADE = Path(os.environ.get("HIVE_PANTHEON_MADE", "D:/hive-work/gods"))         # one folder per run: "earlier_picture" names the one whose pictures are kept and only mended
REFERENCES = Path(os.environ.get("HIVE_PANTHEON_REFERENCES", "D:/hive-work/god-references"))      # one folder per photograph, with its source.json: never in this repo
SOURCE = ("what", "museum", "object", "page", "licence", "file", "sha256", "shows")
FREE = ("CC0", "Public Domain")
ANIMAL = {"name": SLUG, "animal": r"[a-z][a-z ]{1,30}[a-z]", "look": TEXT, "colour": JOB["colour"]}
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
# is not visible" wiped Janus' second face off the back of his head. All of this says what is there, never what is not: see PAINTER's profile.
PAINTER = "flux-2-klein-4b-fp8.safetensors"              # what generate_gods.edit loads; every picture is checked against what the engine says it used
TURN = {
    "left": "Rotate the same character 90 degrees: exact side profile, facing the left edge of the image, showing the left side of the body. Standing still with "
            "both feet together: the near leg completely hides the far leg, so exactly one leg and one shoe can be seen.",
    "back": "Rotate the same character 180 degrees: seen exactly from behind, showing everything on the back of the head, the back and the heels. The character looks away from the camera.",
}
POSE = ("Full body from the top of the head to the soles of the feet, facing the camera exactly, standing upright on both feet in a symmetrical A-pose, arms straight and held away from the body "
        "at 40 degrees, both hands empty and open with all fingers visible, legs slightly apart, neutral calm face, mouth closed.")
LIGHT = "Large soft studio light from the front, even on all sides, on a plain flat light grey background that fills the whole picture evenly."
STYLE = "Style: smooth, finely sculpted 3D game character render with natural painted skin, cloth, fur and metal. Mood: calm."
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


STANCE = ("The animal stands still and square on level ground, all four legs straight, apart and separate, the head level and looking straight ahead, the mouth closed. The whole animal is "
          "in the picture, from the nose to the tip of the tail and from the highest point to the paws, seen from far away through a long lens, the camera level at the height of the chest.")
PHOTO_OF = "{0} is a museum photograph of a real {1}. Outline, parts, where each part sits, proportions and ornament are exactly those of the photograph."
HUMAN = (" Only the head is an animal's. Everything below the neck is a human being: bare human skin of one even warm colour on neck, arms, hands and feet, human hands with five fingers and short pale nails in that same "
         "skin colour. Behind, the clothes fall smooth and unbroken from the waist over the hips down to their hem.")
FUR = "Style: finely sculpted 3D game animal render, fur in solid clearly shaped locks. Mood: calm."
# Side view first: it shows the most of a four-legged body, and the other two are painted from it. Worded on 27 December 2026 with some forty pictures of one wolf: what no words
# brought out, a head in exact profile, views.one_ear() mends; and of several pictures views.animal() picks the ones that agree.
TAIL = "The one tail is lifted and stretched out behind in one line with the back, its whole length in open air far from the hind legs, its tip pointing away from the body."
ANIMAL_TURN = {
    "left": "Exact side profile, facing the left edge of the image, showing the left side of the body. The head too is in exact profile: one ear, one eye. All four legs can be counted: each far leg stands "
            "half a step ahead of the near one, background showing between them. " + TAIL,
    "front": "Rotate the same animal 90 degrees: seen exactly from the front, perfectly symmetrical, the left half a mirror image of the right half. The two front legs stand side by side and apart; each one covers the hind leg behind it. The chest covers the belly and the tail.",
    "back": "The animal of both reference images, turned round: seen exactly from behind, perfectly symmetrical, the left half a mirror image of the right half, with the back of the head and both upright ears above the shoulders. The tail is short from here: it hangs in the middle from the rump "
            "only down to the knees of the hind legs and ends there in its tip, halfway between belly and ground. Below it the whole space between the two hind legs is open background down to the floor.",
}
AGAIN = ("Change only the tail of this animal. " + TAIL + " Legs and paws are covered with short smooth fur only. Keep the animal, its head in profile, the ears and the eye, coat, colours, legs, pose, everything that grows on it, and the plain grey background exactly as they are.")
TRIED = 6                                                # pictures of each part that is mended: a hand comes out right in one or two of six
DOTTED = 3                                               # pictures of an animal's head with green eyes, and with a green mouth
TRIES = 6                                                # pictures of each side of an animal, of which the ones that agree are kept
SLIT, WIDE = r"\b(?:cat|kitten|fox|snake|gecko|crocodile)\b", r"\b(?:horse|pony|donkey|zebra|deer|stag|elk|goat|sheep|ram|cow|bull|ox|antelope|unicorn)\b"


# What painters get wrong on a standing person again and again. The question a local model answers about the enlarged part, its answer when all is well, the views it is asked about, and the words that
# mend it. Words tried on Bastet, 27 December 2026; the questions on the 21 finished sets: see ADR.md.
JUDGE = "gemma-4-e4b-it-qat"                              # the 26 B one does not fit beside other work on this PC (22 GB of free memory)
CLOSED = " Answer with one word: "
FAULTS = {
    "hand": ("the palm of a hand is seen from behind", ("back",), "A hand of a person or a statue. Do we look at the inside of the hand (the palm: soft pads, creases, no finger nails) or at the outside (the back of the hand: knuckles, tendons, finger nails)?" + CLOSED + "PALM or BACK.", "BACK",
             "Turn this hand around: rotate the forearm half a turn, so that the palm faces away from the camera and we look at the back of the hand, with four knuckles, tendons and five finger nails. Same place, same size, same spread fingers, same skin colour. Keep the bracelet, the light and the background exactly as they are."),
    "shoulder": ("cloth fades into skin at a shoulder", ("front", "back"), None, "",       # no local model saw this one (three questions, 17 parts): views.fade() measures it
                 "The {cloth} lies over the outer half of this shoulder as one solid piece of thick cloth, the same {cloth} as on the other side, and ends towards the neck in a clear sharp hem. The skin beside it is bare and even in colour. Keep everything else exactly as it is."),
    "neck": ("the fur of the neck has another colour from behind", ("back",), "Left: a figure from the front. Right: the same figure from behind. Look only at the neck, between the head and the clothes. Has it the same colour and the same covering (skin, fur, feathers or cloth) in both?" + CLOSED + "YES or NO.", "YES",
             "Change only the colour of the neck: between the head and the collar the short fur is {front}. The head above stays {head}. Keep everything else exactly as it is."),      # shown the front as well, it painted a face on the back of the head
    "item": ("a part of the item is of another metal", ("item",), "An object that should be made of {metal} all over. Is any metal part of it of a clearly different colour, such as a grey steel bar on a brown bronze object? Shadows and highlights do not count." + CLOSED + "YES or NO.", "NO",
             "Change only the colour of the metal: every part of this object, also bars, pins and small figures, is of the same {metal} as its largest part. The whole object is made of one metal in one colour. Keep every shape, part, ornament, place, size, the light and the background exactly as they are."),
}
METAL = r"\b(bronze|brass|copper|gold|silver|iron|steel)\b"


def eyes_of(job):
    """An animal's eyes as its kind has them. Left to itself the painter gives every creature the eyes of a person, with a small iris in white."""
    kind = job["animal"]
    pupil = "narrow upright" if re.search(SLIT, kind) else "wide level" if re.search(WIDE, kind) else "round"
    said = " ".join(re.sub(r"\b(?:softly|glow\w*|shin\w*|bright\w*)\b", "", m[0]).strip() for m in re.finditer(r"[^,;.]*\beyes?\b[^,;.]*", job["look"], re.I))
    lids = "" if pupil == "wide level" else "narrow, slanting upwards to the outside, the upper lid flat across the top of the iris, "
    return f"The eyes are those of a real {kind}{f' ({said})' if said else ''}: {lids}the coloured iris fills the whole opening between the lids, with a {pupil} black pupil in its middle, a black rim all around and short smooth fur right up to it"


def _wording():
    sys.path[:0] = [p for p in (str(HERE.parents[1]),) if p not in sys.path]
    from scaffold.prompt_ir import wording
    return wording


def words(job, model=PAINTER):
    """Every prompt an order becomes, worded for the model that reads it: {"model", "known", "views": {view: prompt}, "item", "subject", "unsaid"}. The prompt engine checks
    these same words for the must-haves, and the picture stage paints from them. Raises ValueError when the reader has no room for all of it."""
    wording = _wording()
    reader, unsaid = wording.profile(model), []

    def say(*parts):
        text, gone = wording.say(reader, list(parts))
        unsaid.extend(g for g in gone if g not in unsaid)
        return text
    def named(name, text):                               # the order knows who and what it is; the painter should too
        name = name.replace("_", " ")
        return text if name.lower() in text.lower() else f"{name}: {text}"
    photo = {key: reference(job[f"{key}_picture"]) for key in ("item", "look") if job.get(f"{key}_picture")}
    if "animal" in job:
        kind = job["animal"]
        subject = f"One single {kind}, clearly a real {kind} in build, head, coat and tail: {job['look']}"
        same = f"Keep it the same {kind} with the same coat, markings, colours and size"
        eyes = eyes_of(job)
        views = {v: say(("change", turn if v != "left" else PHOTO_OF.format("The reference image", photo["look"]["what"]) if "look" in photo else ""), ("subject", subject), ("keep", f"{turn} {eyes}" if v == "left" else f"{same}. {eyes}"), ("pose", STANCE), ("light", LIGHT), ("style", FUR)) for v, turn in ANIMAL_TURN.items()}
        if job.get("earlier_picture"):
            views["left"] = say(("change", AGAIN))
        return {"model": model, "known": reader["known"], "item": "", "subject": say(("subject", subject)), "unsaid": unsaid, "views": views,
                "tail": say(("change", f"Shorten the tail of this {kind} to half its length. Its tip ends in the middle of this picture. Between the two lower legs there is open plain grey background and floor"), ("keep", "Keep the legs, the coat, the colours, the light and the background exactly as they are")),
                **{key: say(("change", f"Change only the {key} of this {kind}. {how}{eyes}"), ("keep", "Keep the head, ears, coat, nose, mouth, colours, everything that grows on it, the light, the size and the background exactly as they are"))
                   for key, how in (("eyes", ""), ("eye", "The head is in exact profile: one single eye is seen, and the forehead and brow in front of it are plain smooth fur up to the edge. "))}}
    look, item_look = named(job["name"].title(), job["look"]), named(job["item"], job["item_look"])
    keep = ("Keep only the pose of the person in the reference image, the size, and the heights of head, shoulders, hands, hips, knees and feet in the frame. Sex, build, muscles, face, hair, clothes and colours "
            "are all new and exactly as described here")
    human = HUMAN if beast(job) else ""                       # beside a black cat's head it painted black hands and a tail (26 Dec)
    keep += human
    likeness = " " + PHOTO_OF.format("The second reference image", photo["look"]["what"]) if "look" in photo else ""
    views = {"front": say(("change", "Replace the person in the first reference image with a completely different character." + likeness if likeness else "Replace the person with a completely different character."), ("subject", look), ("keep", keep), ("pose", POSE), ("light", LIGHT), ("style", STYLE))}
    for view, turn in TURN.items():
        # What stays comes right after the turn. With the look of the front in between, the side view was the front again (26 Dec).
        change = turn + " Keep the same character in the same A-pose, at the same height in the frame, with the same outfit and the same colours. Full body, both hands empty." + human
        views[view] = say(("change", change), ("subject", f"Seen from behind: {job['back']}" if view == "back" and "back" in job else look), ("light", LIGHT), ("style", STYLE))
    slim = "Its thin shaft is taller than a person and makes up nearly all of its length; the head at its top is small. " if job["kind"] == "staff" else ""
    real = PHOTO_OF.format("The reference image", photo["item"]["what"]) + " Paint it as it was on the day it was made: whole, every part in its place, clean and polished." if "item" in photo else ""
    item = say(("change", real), ("subject", f"One single {item_look}"), ("pose", slim + "The object is alone in empty space, upright and centred, whole from end to end, seen straight from the front"), ("light", LIGHT),
               ("style", "Style: smooth, finely sculpted 3D game object render with natural materials. Mood: calm."))
    return {"model": model, "known": reader["known"], "views": views, "item": item, "subject": say(("subject", f"{look.rstrip('.')}. {item_look}")), "unsaid": unsaid}


BEAST = re.compile(r"\breal \w+(?:['\u2019]s)? head\b|\bhead (?:is )?(?:that )?of an? real\b|\b(?:muzzle|snout|whiskers)\b", re.I)
TROUSERS = re.compile(r"\b(?:trousers|pants|leggings|breeches|jeans|shorts)\b", re.I)
# fur, or the animal's skin, said of a part below the neck
FURRY = re.compile(r"\b(?:shoulders?|arms?|hands?|chest|body|legs?|feet)\b[^,;.]{0,30}\b(?:covered|clad) (?:by|in|with)\b[^,;.]{0,30}\bfur\b", re.I)
HAIR = re.compile(r"\b(?:hair|plaits?|braid(?:s|ed)?|ponytail|beard)\b", re.I)


def reference(name):
    """A photograph an order names: its source.json, with "path". Refused when it, its licence or its hash is missing or wrong. "shows" are the museum's own words."""
    if not re.fullmatch(PHOTO[1:], name):
        raise ValueError(f"{name!r:.80} is no name of a reference picture")
    folder = REFERENCES / name
    try:
        source = json.loads((folder / "source.json").read_text("utf8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"reference picture {name}: no readable source.json in {folder}") from e
    if not isinstance(source, dict) or not all(source.get(k) for k in SOURCE) or not isinstance(source["shows"], list):
        raise ValueError(f"reference picture {name}: source.json needs {', '.join(SOURCE)}")
    if source["licence"] not in FREE or not str(source["page"]).startswith("https://"):
        raise ValueError(f"reference picture {name}: its licence must be {' or '.join(FREE)}, stated on the page it names")
    path = folder / Path(str(source["file"])).name
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != source["sha256"]:
        raise ValueError(f"reference picture {name}: the file is missing or is not the one its source.json names")
    return {**source, "path": path}


def earlier(job):
    """The zip with the pictures of the earlier run an order names, when they show the same being; else None or ValueError."""
    if not job.get("earlier_picture"):
        return None
    path = MADE / job["earlier_picture"] / "steps/n1_pictures/pictures.zip"
    try:
        with zipfile.ZipFile(path) as z:
            old = json.loads(z.read("job.json"))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as e:
        raise ValueError(f"earlier picture {job['earlier_picture']}: no pictures in {path.parent}") from e
    if not isinstance(old, dict) or any(old.get(k) != job.get(k) for k in ("name", "animal", "look", "item", "item_look")):
        raise ValueError(f"earlier picture {job['earlier_picture']}: that run painted somebody else; an order that keeps pictures keeps their words")
    return path


def beast(job):
    """Whether the head is an animal's: the order's own word, or else what its look says."""
    return job["head"] == "animal" if job.get("head") else BEAST.search(job["look"]) is not None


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
    for key in ("item_picture", "look_picture"):
        if job.get(key):
            reference(job[key])
    earlier(job)
    gods = json.loads((HERE / "gods.json").read_text("utf8"))
    if job["name"] in gods:
        raise ValueError(f"{job['name']} already exists")
    return gods


def check_animal(job):
    """The same for an animal on four legs: no lender, no item. It is always painted standing, so other postures in the words are refused."""
    fields(job, ANIMAL, ("look_picture", "earlier_picture"))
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
    if beast(job) and HAIR.search(_wording().positive(f"{job['look']}. {job.get('back', '')}")[0]):      # "no hair" is fine
        raise ValueError("the head is an animal's: it has fur or feathers all over, also at the back; leave out hair, plaits and beard")
    if job.get("legs", "trousers") != "trousers" and (said := TROUSERS.search(f"{job['look']}. {job.get('back', '')}")):      # modern on a people who wore none (27 Dec)
        raise ValueError(f"legs: her or his people wore a {job['legs']}, so write that in look and back in place of {said[0]!r}")
    if beast(job) and (said := FURRY.search(f"{job['look']}. {job.get('back', '')}")):
        raise ValueError(f"only the head is an animal's: {said[0]!r} would spread its fur over the body; say that the fur ends at the top of the neck, and name the colour of the human skin below it")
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
    import views
    from PIL import Image, ImageOps
    others = busy(gg.COORDINATION)
    if others:
        sys.exit(f"the graphics card is in use by {', '.join(others)}; nothing was started")
    gg.GODS, gg.REFS, gg.WORK = json.loads((root / "gods.json").read_text("utf8")), root / "refs", root / "work"
    said = words(job) if stage in ("pictures", "animal") else None
    if said:
        (root / "words.json").write_text(json.dumps(said, indent=1, ensure_ascii=False), "utf8")

    def paint(prompt, images, seed, size, path):
        made = gg.edit(prompt, images, seed, *size)
        if gg.SERVED != [PAINTER]:
            raise RuntimeError(f"the words were written for {PAINTER}, but the engine painted with {gg.SERVED}")
        shutil.move(made, path)

    def photo(key):
        """The photograph the order names for this, as the painter's input; it stays in its own folder, its source goes with the result."""
        if not job.get(f"{key}_picture"):
            return []
        source = reference(job[f"{key}_picture"])
        (root / f"{key}_picture.json").write_text(json.dumps({**source, "path": str(source["path"])}, indent=1, ensure_ascii=False), "utf8")
        return [gg.upload(source["path"], f"{job['name']}_{key}_photo{source['path'].suffix}")]

    def mask(path):
        """What the mesher's own cutter sees in a picture, kept beside it."""
        out = path.with_suffix(".mask.png")
        if not out.exists():
            shutil.move(gg.mask(gg.upload(path, f"{job['name']}_{path.name}")), out)
        return Image.open(out)

    def repaint(path, box, prompt, seed, within=None, turned=False):
        """One part of a picture painted again, large, as in a mirror when turned; everything outside the box stays as it was, byte for byte."""
        picture, (x, y, w, h) = Image.open(path).convert("RGB"), box
        size = [round(n * (1024 * 1024 / (w * h)) ** .5 / 16) * 16 for n in (w, h)]
        part = root / "work" / job["name"] / "part.png"
        part.parent.mkdir(parents=True, exist_ok=True)
        mirror = ImageOps.mirror if turned else lambda p: p
        mirror(picture.crop((x, y, x + w, y + h))).resize(size, Image.LANCZOS).save(part)
        paint(prompt, [gg.upload(part, f"{job['name']}_part.png")], seed, size, part)
        return views.patch(picture, box, mirror(Image.open(part)), within)

    def animal(name, spec, seed, force):
        """Several pictures of each side; the ones that agree best are kept, and a set that disagrees is refused by animal() below."""
        folder, tries = gg.REFS / name, root / "work" / name / "tries"
        tries.mkdir(parents=True, exist_ok=True)

        def best(view, images, judge, size=(896, 1152)):
            for n in range(seed, seed + TRIES):
                if not (tries / f"{view}_{n}.png").exists():
                    paint(said["views"][view], images(), n, size, tries / f"{view}_{n}.png")
            costs = {}
            for path in (tries / f"{view}_{n}.png" for n in range(seed, seed + TRIES)):
                try:
                    costs[path] = judge(mask(path))
                except ValueError:                       # hardly anything there
                    pass
            if not costs:
                raise SystemExit(f"nothing to be seen in any {view} picture")
            print(f"  {view}: " + ", ".join(f"{p.stem} {c:.1f}" for p, c in costs.items()), flush=True)
            return min(costs, key=costs.get)

        def before():
            if path := earlier(job):
                with zipfile.ZipFile(path) as z:
                    (tries / "earlier.png").write_bytes(z.read(f"refs/{name}/left.png"))
                (root / "earlier_picture.json").write_text(json.dumps({"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}), "utf8")
                return [gg.upload(tries / "earlier.png", f"{name}_earlier.png")]
            return photo("look")
        left = best("left", before, views.side_cost, (1152, 896))
        front = best("front", lambda: [gg.upload(left, f"{name}_left.png")], lambda m: views.cost(views.animal(mask(left), m)))
        back = best("back", lambda: [gg.upload(left, f"{name}_left.png"), gg.upload(front, f"{name}_front.png")], lambda m: views.cost(views.animal(mask(left), mask(front), m)))
        # From behind the tail always comes out too long, whatever the words (some fifty pictures), so its lower half is painted again until it ends where the side picture has it.
        hangs = views.side(mask(left))["tail_low"]
        if hangs is not None and hangs - views.ends(mask(back))["middle_low"] > .04:
            costs = {back: views.cost(views.animal(mask(left), mask(front), mask(back)))}
            for n in range(seed, seed + TRIES):
                path = tries / f"tail_{n}.png"
                if not path.exists():
                    repaint(back, views.tail_box(mask(back)), said["tail"], n, mask(back)).save(path)
                costs[path] = views.cost(views.animal(mask(left), mask(front), mask(path)))
            print("  tail: " + ", ".join(f"{p.stem} {c:.1f}" for p, c in costs.items()), flush=True)
            back = min(costs, key=costs.get)
        for view, path in (("left", left), ("front", front), ("back", back)):
            shutil.copy(path, folder / f"{view}.png")
        ear, mended = views.one_ear(Image.open(left).convert("RGB"), mask(left))
        print(f"  far ear covered: {mended}")
        ear.save(tries / "one_ear.png")
        for view, path in (("left", tries / "one_ear.png"), ("front", front)):
            repaint(path, views.head_box(mask(path), view, Image.open(path).size), said["eye" if view == "left" else "eyes"], seed,
                    views.inner(mask(path)) if view == "left" else mask(path)).save(folder / f"{view}.png")      # else the far eye peeps out at the brow
        for view in ANIMAL_TURN:
            shutil.copy(folder / f"{view}.png", tries / f"final_{view}.png")
            (tries / f"final_{view}.mask.png").unlink(missing_ok=True)
            mask(tries / f"final_{view}.png")

    def pictures(god, spec, seed, force):
        folder = gg.REFS / god
        for view, prompt in said["views"].items():
            path = folder / f"{view}.png"
            if path.exists():                            # the engine was restarted in between
                continue
            guide = gg.upload(root / "pose.png", f"{god}_pose.png") if view == "front" else gg.upload(folder / "front.png", f"{god}_front.png")
            paint(prompt, [guide, *(photo("look") if view == "front" else [])], seed, (896, 1152), path)
            if view == "back":
                gg.fix_mirrored_back(folder / "front.png", path)
                if mend := MARKS.get(god, {}).get("mend_back"):
                    paint(mend, [gg.upload(path, f"{god}_back.png")], seed, (896, 1152), path)
        for item in spec["items"]:
            path = folder / "items" / f"{item}.png"
            path.parent.mkdir(exist_ok=True)
            if not path.exists():
                paint(said["item"], photo("item"), seed, (1024, 1024), path)

    def meshes(god, spec, seed, force):
        gg.mesh(god, {**spec, "views": spec["mesh_views"]}, seed, force)
        gg.item_mesh(god, spec, seed, force)

    def mend(god, spec, seed, force):
        """TRIED pictures of every part judged wrong, each the whole view with that part alone painted again."""
        folder, tries = gg.REFS / god, root / "work" / god / "tries"
        for f in json.loads((root / "faults.json").read_text("utf8")):
            path, kind = root / f["picture"], f["fault"]
            for n in range(TRIED):
                out = tries / f"{f['id']}_{n}.png"
                if out.exists():
                    continue
                if kind == "item":
                    paint(f["words"], [gg.upload(path, f"{god}_item.png")], seed + n, (1024, 1024), out)
                    continue
                # A left hand was turned round in one of six, a right one in none; seen in a mirror it was one of six as well.
                repaint(path, f["paint"], f["words"], seed + n, turned=f["id"][-1] == "2").save(out)

    def dots(god, spec, seed, force):
        """An animal's head, on the mesh and in the approved picture, with its eyes, then its mouth, and a four-legged one's nose, filled with green, for face_dots.marks()."""
        import face_dots
        for shot, start in ((root / "work" / god / "raw_face.png", ""), (root / "work" / god / "head.png", "head_")):
            for what, prompt in {**face_dots.WORDS, **(face_dots.NOSE if "animal" in job else {})}.items():
                for n in range(DOTTED):
                    if not (out := shot.with_name(f"{start}{what}_{n}.png")).exists():
                        paint(prompt, [gg.upload(shot, f"{god}_{shot.name}")], seed + n, (1024, 1024), out)

    gg.STAGES = {"pictures": pictures, "mend": mend, "dots": dots, "meshes": meshes, "animal": animal, "animal_mesh": gg.mesh}
    cast = root / "cast.json"                           # another mesh from the same pictures starts from another number
    seed = job["seed"] + (json.loads(cast.read_text("utf8")) if cast.exists() else 0)
    sys.argv = ["generate_gods.py", stage, "--god", job["name"], "--seed", str(seed)]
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


def warm(engine):
    """Read a model's files once, before anything is unloaded: LM Studio gives up on a model that takes more than a few minutes to come from a slow disk (27 December: 5 GB did)."""
    import generate_gods as gg
    for pin in gg.lane._pins(engine):
        with open(pin["path"], "rb", buffering=0) as f:
            while f.read(1 << 24):
                pass


def judged(asked):
    """What the local model that sees answers: [(picture, question)] -> [answer]. Same card, same lane, same ledger as the painter; the everyday model is back afterwards."""
    import generate_gods as gg
    if others := busy(gg.COORDINATION):
        sys.exit(f"the graphics card is in use by {', '.join(others)}; nothing was started")
    warm(JUDGE)
    end = "NOT CLEAN, run `python -m scaffold.gateway.media_lane stop`"
    gg.say("job-start", f"pantheon questions about pictures to {JUDGE}; everyday model offline until job-done")
    try:
        for last in (False, False, True):                # a start that fails gives the everyday model back by itself, so it may be tried again
            try:
                gg.lane.start(JUDGE)
                break
            except RuntimeError as e:
                if last:
                    raise
                print(f"  {JUDGE} did not start, once more: {e}", flush=True)
                warm(JUDGE)
        try:
            return [Path(gg.lane.run(JUDGE, {"image": str(picture), "question": question})["output"]).read_text("utf8").strip() for picture, question in asked]
        finally:
            gg.lane.stop(JUDGE)
            end = "everyday model restored"
    finally:
        gg.say("job-done", f"pantheon questions finished; {end}")


def looks_at(job, root):
    """Every place in the pictures where a painter's usual faults would be: [{"id", "fault", "picture", "box", "question", "like"?}]."""
    import views
    from PIL import Image
    refs, out, metal = Path("refs") / job["name"], [], {m.lower() for m in re.findall(METAL, job["item_look"], re.I)}
    found = {v: views.parts(views.plain(Image.open(root / refs / f"{v}.png"))) for v in ("front", "back")}
    for fault, (_, where, question, _, _) in FAULTS.items():
        if fault == "item":
            if len(metal) == 1:                          # of two metals nobody can say which part is of the wrong one
                out.append({"id": "item", "fault": fault, "picture": (refs / "items" / f"{job['item']}.png").as_posix(), "box": None, "question": question.format(metal=min(metal))})
        elif fault != "neck" or beast(job):              # a man's hair and beard end where they like
            for view in where:
                out += [{"id": f"{view}_{part.replace(' ', '')}", "fault": fault, "picture": (refs / f"{view}.png").as_posix(), "box": box, "question": question} for part, box in found[view].items() if part.split()[0] == fault]
                if fault == "neck":
                    out[-1]["like"] = f"work/{job['name']}/tries/neck.png"
                    cut(root / refs / "front.png", found["front"]["neck"], root / out[-1]["like"])
    named = {}
    for n in filter(None, job.get("wrong", "").split(", ")):
        part, said = re.fullmatch(r"(.*?[12]|back neck|item) ?(.*)", n).groups()
        named[part.replace(" ", "_", 1).replace(" ", "")] = said
    if gone := set(named) - {f["id"] for f in out}:
        sys.exit(f"the order says these are wrong, but they cannot be found in the pictures: {', '.join(sorted(gone))}")
    metals = min(metal, default=None)
    for f in out:
        cloth, box = named.get(f["id"]) or "cloth", f["box"]
        f.update(named=f["id"] in named, paint=box)
        front = head = None
        if f["fault"] == "neck":                         # the painter needs more room round it than the judge
            (x, y, w, h), high = box, round(1.1 * box[3])
            f["paint"] = [round(x + w / 2 - .85 * h), round(y + .055 * h), round(1.7 * h), high]
            back = Image.open(root / f["picture"])
            like = Image.open(root / f["like"])
            front = views.colour_name(like.crop((round(.4 * like.width), round(.55 * like.height), round(.6 * like.width), round(.8 * like.height))))
            head = views.colour_name(back.crop((round(x + .35 * w), y, round(x + .65 * w), round(y + .3 * h))))
        f.update(front=front, words=FAULTS[f["fault"]][4].format(metal=metals, cloth=cloth, front=front, head=head))
    return out


def soft(picture, box):
    """views.fade() of one part of a picture."""
    import views
    from PIL import Image
    x, y, w, h = box
    p = Image.open(picture).convert("RGB")
    return round(views.fade(p.crop((x, y, x + w, y + h)), views.plain(p).crop((x, y, x + w, y + h))), 1)


def cut(picture, box, out, beside=None):
    """One part of a picture, enlarged, with another one to its left when it is to be compared."""
    from PIL import Image
    p = Image.open(picture).convert("RGB")
    if box:
        x, y, w, h = box
        p = p.crop((x, y, x + w, y + h)).resize((512, round(512 * h / w)), Image.LANCZOS)
    if beside:
        q = Image.open(beside).convert("RGB")
        page = Image.new("RGB", (q.width + 24 + p.width, max(q.height, p.height)), "white")
        page.paste(q, (0, 0))
        page.paste(p, (q.width + 24, 0))
        p = page
    out.parent.mkdir(parents=True, exist_ok=True)
    p.save(out)
    return out


def mended(job, root):
    """The pictures of an earlier run with only what is wrong in them painted again: {what was wrong: what became of it}. Every pixel outside those parts stays as somebody liked it."""
    import numpy as np
    import views
    from PIL import Image
    refs, tries = root / "refs" / job["name"], root / "work" / job["name"] / "tries"
    tries.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(earlier(job)) as z:
        for name in [*(f"{v}.png" for v in VIEWS), f"items/{job['item']}.png"]:
            (refs / name).parent.mkdir(parents=True, exist_ok=True)
            (refs / name).write_bytes(z.read(f"refs/{job['name']}/{name}"))
            (tries / f"earlier_{Path(name).name}").write_bytes(z.read(f"refs/{job['name']}/{name}"))
    (root / "earlier_picture.json").write_text(json.dumps({"path": str(earlier(job)), "sha256": hashlib.sha256(earlier(job).read_bytes()).hexdigest()}), "utf8")
    places = looks_at(job, root)

    def look(pairs):
        """[(part, picture, name)] -> what the judge says of each, or for a shoulder how soft its borders are."""
        asked = [(cut(p, f["box"], tries / f"asked_{name}.png", root / f["like"] if "like" in f else None), f["question"]) for f, p, name in pairs if f["question"]]
        said = iter(judged(asked) if asked else ())
        return [next(said) if f["question"] else soft(p, f["box"]) for f, p, _ in pairs]

    def worth(f, n, answers):
        """How good a mended picture is; None when it is no mending. Measured where the judge is no help: it took white fur under an orange head for a fault, and a steel bar for bronze."""
        old, new = Image.open(tries / f"earlier_{Path(f['picture']).name}"), Image.open(tries / f"{f['id']}_{n}.png")
        if f["fault"] == "shoulder":
            f["tries"].append(answer := views.new_hem(old, new, f["box"]))
        elif f["fault"] == "neck":
            f["tries"].append(answer := views.new_colour(old, new, f["paint"], f["front"]))
        else:
            f["tries"].append(said := next(answers))
            answer = fine(f, said) and (views.one_metal(old, new) if f["fault"] == "item" else views.kept(old, new, f["box"]))
        return answer or None

    def fine(f, answer):
        return answer.strip(" .*").upper() == FAULTS[f["fault"]][3] if f["question"] else answer <= views.FADE
    for f, a in zip(places, look([(f, root / f["picture"], f["id"]) for f in places])):
        f["answer"] = a
    faults = [f for f in places if f["named"] or not fine(f, f["answer"])]
    (root / "looked_at.json").write_text(json.dumps(places, indent=1), "utf8")
    (root / "faults.json").write_text(json.dumps(faults, indent=1), "utf8")
    print("found wrong: " + ("; ".join(f"{f['id']}: {FAULTS[f['fault']][0]}" for f in faults) or "nothing"), flush=True)
    if not faults:
        return {}
    on_card(job, root, "mend")
    answers = iter(look([(f, tries / f"{f['id']}_{n}.png", f"{f['id']}_{n}") for f in faults if f["fault"] in ("hand", "item") for n in range(TRIED)]))
    left = {}
    for f in faults:
        f["tries"] = []
        good = {n: w for n in range(TRIED) if (w := worth(f, n, answers)) is not None}
        good = max(good, key=good.get, default=None)
        left[f["id"]] = f"{FAULTS[f['fault']][0]}: " + ("not mended in {} tries".format(TRIED) if good is None else f"mended, try {good + 1}")
        if good is not None:                             # several parts of one picture were painted apart from each other
            path = root / f["picture"]
            old, new = (np.asarray(Image.open(p).convert("RGB")) for p in (tries / f"earlier_{path.name}", tries / f"{f['id']}_{good}.png"))
            now = np.asarray(Image.open(path).convert("RGB"))
            mine = (old != new).any(2, keepdims=True) & (now == old).all(2, keepdims=True)      # where two parts overlap, the one mended first stays
            Image.fromarray(np.where(mine, new, now)).save(path)
    (root / "faults.json").write_text(json.dumps(faults, indent=1), "utf8")
    print("; ".join(f"{k}: {v}" for k, v in left.items()))
    return left


def pictures(job, root):
    refs = root / "refs" / job["name"]
    refs.mkdir(parents=True, exist_ok=True)
    if job.get("earlier_picture"):
        done = mended(job, root)
        sheet(root, [refs / f"{v}.png" for v in VIEWS] + [refs / "items" / f"{job['item']}.png"])
        if bad := [f"{k}: {v}" for k, v in done.items() if "not mended" in v]:
            sys.exit("; ".join(bad))
        return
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
    import views
    from PIL import Image
    sheet(root, [refs / f"{v}.png" for v in ANIMAL_TURN])
    bad = views.animal(*(Image.open(root / "work" / job["name"] / "tries" / f"final_{v}.mask.png") for v in ANIMAL_TURN))
    (root / "views.json").write_text(json.dumps(bad, indent=1), "utf8")
    if said := views.wrong(bad):
        sys.exit(f"these pictures do not show the same animal: {'; '.join(said)}")


def animal_mesh(job, root):
    on_card(job, root, "animal_mesh")


def dotted(job, root):
    """The painter points at the face on the mesh's head (work/<name>/raw_face.png) and in the approved picture of it (head.png) -> marks(shot, start), which may raise NoFace."""
    import face_dots
    from PIL import Image
    folder = root / "work" / job["name"]
    on_card(job, root, "dots")
    return lambda shot, start: face_dots.marks(Image.open(folder / shot), *([Image.open(folder / f"{start}{what}_{n}.png") for n in range(DOTTED)] for what in ("eyes", "mouth")))


def animal_likeness(job, root, pack):
    """What animal_pack.build() needs to lay the approved picture on this animal's face; None, and why is said, when the two faces are not found or do not fit."""
    import animal_face
    import animal_pack
    import face_dots
    from PIL import Image
    folder = root / "work" / job["name"]
    animal_pack.photograph(pack, folder, head=True)
    (folder / "head.png").replace(folder / "raw_face.png")
    window = json.loads((folder / "head.json").read_text("utf8"))
    animal_face.cut_head(Image.open(root / "refs" / job["name"] / "front.png"), Image.open(folder / "tries/final_front.mask.png"), **window).save(folder / "head.png")
    found = dotted(job, root)
    try:
        seen = found("head.png", "head_")
        face, marks = face_dots.fitted(Image.open(folder / "head.png"), seen, found("raw_face.png", ""))
    except face_dots.NoFace as e:                        # a horse's eyes are at the sides of its head
        return print(f"{job['name']} keeps the face of the mesh: {e}")
    try:                                                 # a muzzle comes towards us, so between eyes and mouth picture and mesh differ
        (_, was, _), (_, now, _) = (face_dots.middle_of(face_dots.one_mouth, Image.open(folder / shot), [Image.open(folder / f"{start}nose_{n}.png") for n in range(DOTTED)], "nose")
                                    for shot, start in (("head.png", "head_"), ("raw_face.png", "")))
        eye, mouth = marks["eye"][1], marks["mouth"][0]
        was = eye + (was - seen["eye"][1]) * (mouth - eye) / (seen["mouth"][0] - seen["eye"][1])
        face = face_dots.nose_too(face, marks, was, now)
    except face_dots.NoFace as e:
        print(f"{job['name']}: the nose stays where the picture has it: {e}")
    face.save(folder / "face.png")
    (root / "face_by_hand.json").write_text(json.dumps(marks), "utf8")
    return face, window["frame"], marks


def animal_body(job, root):
    """The card only for the painter who points at the face, and for Blender's photographs. A mesh that is no animal on four legs is photographed too, so somebody can see why it was refused."""
    import animal_pack
    work, pack = root / "work" / job["name"], root / f"{job['name']}.glb"
    mesh, refused = work / "mesh.glb", None
    try:
        data, facts = animal_pack.build(mesh.read_bytes(), job["name"], job["colour"])
        pack.write_bytes(data)
        if face := animal_likeness(job, root, pack):
            data, facts = animal_pack.build(mesh.read_bytes(), job["name"], job["colour"], face=face)
            pack.write_bytes(data)
        (root / "facts.json").write_text(json.dumps(facts, indent=1), "utf8")
        print(json.dumps(facts))
    except animal_pack.NotAnAnimal as e:
        refused = str(e)
    sheet(root, animal_pack.photograph(mesh if refused else pack, work / "shots"))
    if refused:
        sys.exit(f"this mesh was refused: {refused}")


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
    if beast(job):                                       # nothing finds an animal's face, so the painter points at it, on the mesh and in the picture
        import face_dots
        from PIL import Image
        gg.head_crop(root / "refs" / god / "front.png", folder / "head.png")
        found = dotted(job, root)
        try:
            spec["face_by_hand"] = found("raw_face.png", "")
        except face_dots.NoFace as e:
            sys.exit(f"the face of this head could not be found: {e}. Look at eyes_*.png and mouth_*.png in {folder.as_posix()}")
        try:                                             # as for people: the mesh's own face is a smear beside the picture that was approved
            face, spec["face_by_hand"] = face_dots.fitted(Image.open(folder / "head.png"), found("head.png", "head_"), spec["face_by_hand"])
            face.save(folder / "face.png")
        except face_dots.NoFace as e:
            print(f"{god} keeps the face of the mesh: {e}")
        (root / "gods.json").write_text(json.dumps({god: spec}, indent=1), "utf8")
        (root / "face_by_hand.json").write_text(json.dumps(spec["face_by_hand"]), "utf8")
    else:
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


def shaft_in_the_fist(glb, height):
    """The item's GLB moved sideways so that its shaft, not the middle of its outline, stands where the fist is: a strap or a blade on one side pushed
    it out of the hand. height: where the fist holds it."""
    import numpy as np
    end = 20 + int.from_bytes(glb[12:16], "little")
    doc, blob = json.loads(glb[20:end]), bytearray(glb[end:])
    place = doc["accessors"][doc["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
    view = doc["bufferViews"][place["bufferView"]]
    step = view.get("byteStride", 12) // 4
    points = np.frombuffer(blob, "<f4", offset=8 + view.get("byteOffset", 0) + place.get("byteOffset", 0), count=place["count"] * step - step + 3)
    rows = np.lib.stride_tricks.as_strided(points, (place["count"], 3), (step * 4, 4))
    held = rows[abs(rows[:, 1] - height) < .1]
    if len(held) < 8:                                   # shorter than the fist is high: leave it
        return glb
    rows -= (held.min(0) + held.max(0)) / 2 * [1, 0, 1]
    place["min"], place["max"] = rows.min(0).tolist(), rows.max(0).tolist()
    text = json.dumps(doc, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    return glb[:8] + (20 + len(text) + len(blob)).to_bytes(4, "little") + len(text).to_bytes(4, "little") + glb[16:20] + text + bytes(blob)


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
    import numpy as np

    import faces
    import fingers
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
    if "stands" in held:
        for path in (root / "output").glob(f"item_{god}_{item}*.glb"):
            path.write_bytes(shaft_in_the_fist(path.read_bytes(), held["stands"]))
    doc, blob = read_glb(root / "output" / f"god_{god}.glb")
    skin = doc["meshes"][0]["primitives"][0]
    found = hem(np.array(home.values(doc, blob, skin["attributes"]["POSITION"])), np.array(home.values(doc, blob, skin["indices"])).astype(int).reshape(-1, 3))
    robe = MARKS.get(god, {}).get("robe", found and (found, .5))
    print(f"{god} robe: {robe}, measured {found}")
    if robe:
        home.GODS[god]["robe"] = robe
    home.WORK[god] = home.WORK[hands]
    home.faces.build = functools.partial(faces.build, arched=True)      # here, so the packer of the 24 stays as it is
    made, pixels = {}, {}
    for quality, _, *rest in home.QUALITY:
        rest[1] *= 1 + (quality == "full")               # his skin lies in small pieces, so at 1024 px his pupils blur; there is room for 2048
        made[quality], pixels[quality] = home.pack(god, quality, *rest), rest[1]
        if MARKS.get(god, {}).get("one_sided"):
            made[quality] = one_sided(made[quality])
    made, grip = fingers.add(made)
    (root / "fingers.json").write_text(json.dumps(grip, indent=2) + "\n", "utf8")
    print("hands:", json.dumps(grip["hands"]))
    pins = {}
    for quality, ending, *_ in home.QUALITY:
        data, path = made[quality], root / f"{god}{ending}.glb"
        path.write_bytes(data)
        bad = wrong(read_glb(path)[0], god, {*home.POSEIDON, "BREATHE", "WALK", *home.ACTS}, len(faces.SHAPES))
        if bad or len(data) > 4 * 1024 * 1024:
            sys.exit(f"{path.name}, {len(data)} bytes: {'; '.join(bad) or 'too large'}")
        pins[path.name] = {"god": god, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "quality": quality, "texturePixels": pixels[quality]}
    (root / "pins.json").write_text(json.dumps(pins, indent=2) + "\n", "utf8")
    work = root / "work" / god
    sheet(root, [work / "shots" / "posed.png", work / "shots" / "left.png", work / "shots" / "back.png", work / "marks.png", work / "items" / item / "front.png"])


ANIMAL_STAGES = {"animal": animal, "animal_mesh": animal_mesh, "animal_body": animal_body}


def main():
    stage, root = sys.argv[1], Path(sys.argv[2]).resolve()
    began = time.monotonic()
    try:
        job = (check_animal if stage in ANIMAL_STAGES else check)(json.loads((root / "job.json").read_text("utf8")))
    except ValueError as e:
        sys.exit(str(e))
    if stage in ANIMAL_STAGES:
        (root / "gods.json").write_text(json.dumps({job["name"]: {"animal": job["animal"], "look": job["look"], "views": list(VIEWS), "one_scale": True}}, indent=1), "utf8")
        ANIMAL_STAGES[stage](job, root)
        return print(f"{stage} done in {time.monotonic() - began:.0f} s")
    import pack_home
    gods, hands = json.loads((HERE / "gods.json").read_text("utf8")), HANDS.get((job["body"], job["kind"]), job["body"])
    base, held = gods[job["body"]], pack_home.GODS[hands]["item"]["file"]
    spec = {"system": "made by the hive", "crops": {}, "look": job["look"], "views": list(VIEWS), "mesh_views": MARKS.get(job["name"], {}).get("views", base.get("views", list(VIEWS))), "height": base.get("height", 1.8), "joints": {**base["joints"], **MARKS.get(job["name"], {}).get("joints", {}), "borrowed": True, **({"snout": True} if beast(job) else {})}, "face_as_framed": True,
            "items": {job["item"]: {"look": job["item_look"], "length": gods[hands]["items"][held]["length"]}}}
    if stage == "pack" and beast(job):                   # what the body stage found in the picture of its own head
        spec["face_by_hand"] = json.loads((root / "face_by_hand.json").read_text("utf8"))
    (root / "gods.json").write_text(json.dumps({job["name"]: spec}, indent=1), "utf8")      # always from the checked order, never from an earlier step
    {"pictures": pictures, "meshes": meshes, "body": body, "eyes": eyes, "pack": pack}[stage](job, root)
    print(f"{stage} done in {time.monotonic() - began:.0f} s")


if __name__ == "__main__":
    main()
