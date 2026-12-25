"""Find eyes, brows and mouth on every finished god, so faces.py can build a moving face.

MediaPipe knows human faces only. A god with a trunk, beak, muzzle or stone head gets "face_by_hand" in gods.json instead, as shares of
shots/face.png: eye [distance from the middle, height, half width, half height], brow, nose, chin (heights), mouth [height, half width], side (half width),
optional corners [distance from the middle, height] of the mouth. With a muzzle, put "nose" between the eyes: depth is measured from there. With a
beak or trunk the mouth itself is out of sight: give it no width, then "open" only lowers what is below it.

  <venv with mediapipe 1.5.0>/python.exe face_marks.py [--god hera]      (CPU, offline once the model is there)

Reads work/<god>/shots/face.png, the straight-on head photograph finish.py takes, and writes faces.json: for each god the 478 points
MediaPipe names, in metres on the model (x: his left is +, y: up). Look at work/<god>/marks.png after adding a god.
Model: Google FaceLandmarker (Apache-2.0), https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision
from PIL import Image, ImageDraw, ImageFilter

from faces import BROWS, CHIN, CORNERS, EYES, LIPS, NOSE, SIDES

HERE = Path(__file__).resolve().parent
MODEL, SHA = HERE / "work/face_landmarker.task", "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"
CENTRE, SPAN = .885, .26                                 # the head camera in blender/optimize_glb.py, in body heights


def by_hand(k):
    """The same 478 places from a few measures. Only those faces.py reads are real; the rest sit on the nose."""
    middle = k.get("middle", .5)
    m = np.tile([middle, k["nose"]], (478, 1)).astype(float)
    away, eye_y, wide, tall = k["eye"]
    across = np.linspace(-1, 1, 9)
    for side, way in (("R", -1), ("L", 1)):              # his right eye is on the left of the picture
        for lid, up in zip(EYES[side], (-1, 1)):
            m[list(lid)] = np.stack([middle + way * away + wide * across, eye_y + up * tall * np.sqrt(1 - across ** 2)], 1)
        m[list(BROWS[side])] = np.stack([middle + way * (away + wide * np.linspace(1.3, -1.2, 5)), k["brow"] + .15 * wide * np.linspace(1, -1, 5) ** 2], 1)
    for lip in LIPS:
        m[list(lip)] = np.stack([middle + k["mouth"][1] * np.linspace(-1, 1, 11), np.full(11, k["mouth"][0])], 1)
    corner_x, corner_y = k.get("corners", (k["mouth"][1] * 1.08, k["mouth"][0]))
    for i, x in zip(CORNERS, (-1, 1)):
        m[i] = middle + x * corner_x, corner_y
    m[NOSE], m[CHIN] = (middle, k["nose"]), (middle, k["chin"])
    for i, x in zip(SIDES, (-1, 1)):
        m[i] = middle + x * k["side"], eye_y
    return m


def draw_eyes(picture, m):
    """The painter sometimes leaves an eye without a pupil: pale and blind from a step away. Draw a pupil, a dark rim and a spot of light between
    the lids, in the eye's own colour. m: the 478 places in pixels. Returns the picture and whether it was changed: both eyes or neither, and
    when in doubt neither, for a good eye painted over is worse than a pale one."""
    v, eyes = np.asarray(picture.convert("RGB")).astype(float), []
    yy, xx = np.mgrid[:v.shape[0], :v.shape[1]].astype(float)
    line = m[473] - m[468]
    if abs(line[1]) > .2 * line[0]:                                        # a tilted head, or a mirrored one
        return picture, False
    for side, first in (("R", 468), ("L", 473)):
        x, y = m[first]
        r = np.hypot(*(m[first + 1:first + 5] - m[first]).T).mean()
        up, low = (m[list(lid)] for lid in EYES[side])
        if not (r > 6 and 4 * r < x < v.shape[1] - 4 * r and 4 * r < y < v.shape[0] - 4 * r and low[:, 1].max() - up[:, 1].min() > .9 * r):
            return picture, False                                          # too small, at the edge, or closed
        d = np.hypot(xx - x, yy - y) / r
        own = v[(d > .5) & (d < .85) & (yy > y - .3 * r)].mean(0)          # below the lashes
        skin = v[(abs(xx - x) < .8 * r) & (abs(yy - y - 3 * r) < .6 * r)].mean(0)
        if np.percentile(v[d < .45].mean(1), 20) < 80 or np.abs((own - own.mean()) - (skin - skin.mean())).max() < 20 or own.mean() > skin.mean():
            return picture, False                                          # something dark is there already, or this is a lid, or it glows on purpose
        eyes.append((side, x, y, r, d, own))
    if np.abs(eyes[0][5] - eyes[1][5]).max() > 40:                          # a patch or hair over one of them
        return picture, False
    for side, x, y, r, d, own in eyes:
        lids = Image.new("L", picture.size)
        up, low = (m[list(lid)] for lid in EYES[side])
        ImageDraw.Draw(lids).polygon([tuple(p) for p in [*up, *low[::-1]]], fill=255)
        inside = np.asarray(lids.filter(ImageFilter.GaussianBlur(float(r) * .08))) / 255
        soft = lambda edge, wide=.16: np.clip((edge - d) / wide + .5, 0, 1)
        colour = v.mean(2, keepdims=True) + (v - v.mean(2, keepdims=True)) * .4              # the white of the eye is not violet
        for amount, paint in ((soft(1.08), own * (.75 - .45 * np.clip((d - .55) / .5, 0, 1))[..., None]), (soft(.46), own * .08),
                              (np.clip((.2 - np.hypot(xx - x + .34 * r, yy - y + .34 * r) / r) / .12 + .5, 0, 1), np.full(3, 250.))):
            colour = colour * (1 - amount[..., None]) + paint * amount[..., None]
        v = v * (1 - inside[..., None]) + colour * inside[..., None]
    return Image.fromarray(v.clip(0, 255).astype("uint8")), True


def main():
    gods = json.loads((HERE / "gods.json").read_text("utf8"))
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--god", action="append", choices=gods)
    p.add_argument("--eyes", action="store_true", help="only give work/<god>/face.png pupils if it has none, before it goes onto the mesh")
    a = p.parse_args()
    if not MODEL.exists() or hashlib.sha256(MODEL.read_bytes()).hexdigest() != SHA:
        sys.exit(f"{MODEL} is missing or not the pinned file: download it from the address above")
    sure = .5 if a.eyes else .1                              # marks are wanted on a mask too; pupils are not
    finder = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(MODEL)), min_face_detection_confidence=sure, min_face_presence_confidence=sure))
    if a.eyes:
        for god in a.god or gods:
            path = HERE / f"work/{god}/face.png"
            picture = Image.open(path).convert("RGB")
            found = finder.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.asarray(picture))).face_landmarks
            drawn = False
            if found:
                picture, drawn = draw_eyes(picture, np.array([(q.x * picture.width, q.y * picture.height) for q in found[0]]))
            if drawn:
                picture.save(path)
            print(god, "pupils drawn:", drawn)
        return
    path = HERE / "faces.json"
    made = json.loads(path.read_text("utf8")) if path.exists() else {}
    for god in a.god or gods:
        picture, tall = Image.open(HERE / f"work/{god}/shots/face.png").convert("RGB"), gods[god].get("height", 1.8)
        if "face_by_hand" in gods[god]:
            spots = by_hand(gods[god]["face_by_hand"]).tolist()
        else:
            found = finder.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.asarray(picture))).face_landmarks
            if not found:
                sys.exit(f"{god}: no face found in shots/face.png")
            spots = [(q.x, q.y) for q in found[0]]
        made[god] = [[round((x - .5) * SPAN * tall, 5), round((CENTRE + (.5 - y) * SPAN) * tall, 5)] for x, y in spots]
        draw = ImageDraw.Draw(picture)
        for x, y in spots:
            x, y = x * picture.width, y * picture.height
            draw.ellipse((x - 2, y - 2, x + 2, y + 2), fill="lime")
        picture.save(HERE / f"work/{god}/marks.png")
        print(god, "ok")
    path.write_text("{\n" + ",\n".join(f'"{g}": {json.dumps(v, separators=(",", ":"))}' for g, v in made.items()) + "\n}\n", "utf8", newline="\n")


if __name__ == "__main__":
    main()
