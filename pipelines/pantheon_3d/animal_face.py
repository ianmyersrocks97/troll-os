"""The approved picture of a four-legged animal's face on its mesh, and a blink. numpy, scipy, Pillow.

The mesher paints a face as a smear, eyes first. People and gods with an animal's head get their picture laid on by blender/optimize_glb.py; this does it for animals.
frame: (x, y, width) of a square window on the head seen from straight in front, in metres of the finished animal; blender/animal_shots.py photographs it.
Places are glTF's: Y up, the animal looks along +Z. Marks are face_dots.marks(): parts of the window.
"""
import numpy as np
from PIL import Image
from scipy import ndimage

import faces as F

LOOK = 1024                                              # dots of the depth picture


def cut_head(front, mask, frame, height, middle):
    """The same window out of the approved front picture. mask: what stands in it; height, middle: of the mesh seen from in front, metres."""
    left, top, right, bottom = mask.convert("L").point(lambda v: 255 * (v > 127)).getbbox()
    one = (bottom - top) / height                       # dots in a metre
    size, x, y = frame[2] * one, (left + right) / 2 + (frame[0] - middle) * one, bottom - frame[1] * one
    return front.convert("RGB").transform((LOOK, LOOK), Image.AFFINE, (size / LOOK, 0, x - size / 2, 0, size / LOOK, y - size / 2), Image.BICUBIC, fillcolor=front.convert("RGB").getpixel((5, 5)))


def dots(corners, size, margin=0.0):
    """(rows, columns, shares of the three corners) of the picture dots a triangle covers. corners: in dots."""
    low, high = np.floor(corners.min(0) - margin).astype(int), np.ceil(corners.max(0) + margin).astype(int)
    x, y = np.meshgrid(np.arange(max(low[0], 0), min(high[0], size[0] - 1) + 1), np.arange(max(low[1], 0), min(high[1], size[1] - 1) + 1))
    (ax, ay), (bx, by), (cx, cy) = corners
    area = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay)
    if abs(area) < 1e-9 or not x.size:
        return np.empty(0, int), np.empty(0, int), np.empty((0, 3))
    k1 = ((x - ax) * (cy - ay) - (cx - ax) * (y - ay)) / area
    k2 = ((bx - ax) * (y - ay) - (x - ax) * (by - ay)) / area
    edge = margin / np.sqrt(abs(area)) + 1e-6
    on = (k1 >= -edge) & (k2 >= -edge) & (k1 + k2 <= 1 + edge)
    return y[on], x[on], np.stack([1 - k1 - k2, k1, k2], -1)[on]


def on_window(points, frame):
    return np.stack([(points[:, 0] - frame[0]) / frame[2] + .5, .5 - (points[:, 1] - frame[1]) / frame[2]], 1)


def painted(pictures, points, triangles, uv, face, frame, marks):
    """The skin's pictures {"colour", "bumps", "shade"} with the face laid on: only skin that is seen from in front, fading out round the face."""
    out = {k: np.asarray(p.convert("RGB")).astype(float) for k, p in pictures.items()}
    seen, corners = on_window(points, frame), points[triangles]
    across = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    facing = across[:, 2] / np.maximum(np.linalg.norm(across, axis=1), 1e-12)
    near = (facing > 0) & ((seen[triangles] > -.1) & (seen[triangles] < 1.1)).all((1, 2))
    depth = np.full((LOOK, LOOK), -np.inf)
    for t in triangles[near]:
        y, x, k = dots(seen[t] * LOOK - .5, (LOOK, LOOK))
        depth[y, x] = np.maximum(depth[y, x], k @ points[t, 2])
    pic = np.asarray(face.convert("RGB").resize((LOOK, LOOK), Image.LANCZOS)).astype(float)
    away, eye = marks["eye"][:2]
    middle, down = marks["middle"], marks["mouth"][0] - eye
    centre, reach = np.array([middle, eye + .35 * down]), np.array([2.6 * away, 1.6 * down])      # forehead, cheeks and throat; not the ears
    _, place = np.unique(points.round(5), axis=0, return_inverse=True)      # how much the skin looks at us, evened out over its neighbours: decided for each triangle alone it left a patchwork
    place, soft = place.ravel()[triangles], np.zeros((place.max() + 1, 3))
    for _ in range(4):
        total = np.zeros_like(soft)
        np.add.at(total, place.ravel(), np.repeat(across, 3, 0))
        soft = total / np.maximum(np.linalg.norm(total, axis=1, keepdims=True), 1e-12)
        across = soft[place].mean(1) * np.linalg.norm(across, axis=1, keepdims=True)
    for key, picture in out.items():
        size, much, new = picture.shape[1::-1], np.zeros((*picture.shape[:2], 1)), np.zeros_like(picture)
        for margin in (1.2, 0):                         # the rim round each triangle first, so that a dot belongs to the triangle it lies in
            for t, at in zip(triangles[near], place[near]):
                y, x, k = dots(uv[t] * size - .5, size, margin)
                if not len(y):
                    continue
                spot, n = k @ seen[t], k @ soft[at, 2]
                col, row = (spot * LOOK - .5).T
                r, c = np.clip(np.round([row, col]).astype(int), 0, LOOK - 1)
                shown = k @ points[t, 2] > depth[r, c] - .012 * frame[2] / np.maximum(n, .3)
                much[y, x, 0] = F.ease((1 - np.linalg.norm((spot - centre) / reach, axis=1)) / .4) * F.ease((n - .1) / .3) * shown
                if key == "colour":
                    new[y, x] = np.stack([ndimage.map_coordinates(pic[..., i], (row, col), order=1, mode="nearest") for i in range(3)], 1)
        if key != "colour":
            new = np.array([128., 128, 255]) if key == "bumps" else picture * (0, 1, 1) + (255, 0, 0)      # smooth; and red is how much light gets there
        out[key] = picture * (1 - much) + new * much
    return {k: Image.fromarray(v.round().clip(0, 255).astype("uint8")) for k, v in out.items()}


def blink(rows, triangles, head, frame, marks):
    """(finer skin, triangles, how far each point goes when both eyes shut). The skin over the eyes slides down over them; nothing is cut open."""
    away, level, wide, tall = marks["eye"]              # the painter fills the iris; the lids reach out to both corners and round the dark rim
    spots = F.by_hand({**marks, "eye": (away, level, 1.6 * wide, 1.2 * tall)})
    spots = np.stack([(spots[:, 0] - .5) * frame[2] + frame[0], (.5 - spots[:, 1]) * frame[2] + frame[1]], 1)
    face = F.Face(spots, rows, rows["WEIGHTS"][:, head])
    p, eyes = rows["POSITION"], np.array([face.eye["L"], face.eye["R"]])
    by = (np.linalg.norm(p[:, None, :2] - eyes[None], axis=2).min(1) < .25 * face.span) & (rows["NORMAL"][:, 2] > .15) & (rows["WEIGHTS"][:, head] > .5)
    if not by.any():
        raise ValueError("there is no skin where the eyes should be")
    face.front = float(np.quantile(p[by, 2], .8)) + .5 * face.span      # faces.py reckons from the nose, and a muzzle carries that far away from the eyes

    def too_long(a, b):
        mid = (a + b) / 2
        d = np.linalg.norm(mid[:, None, :2] - eyes[None], axis=2).min(1) / face.span
        return np.where((d < .6) & (mid[:, 2] > face.front - 1.25 * face.span) & (np.linalg.norm(a - b, axis=1) > .05 * face.span * (1 + 2 * F.ease((d - .35) / .25))), .5, np.nan)
    for _ in range(5):
        count = len(triangles)
        rows, triangles = F.split(rows, triangles, too_long)
        if len(triangles) == count:
            break
    rows["NORMAL"] = rows["NORMAL"] / np.maximum(np.linalg.norm(rows["NORMAL"], axis=1, keepdims=True), 1e-9)
    face.sample(rows, rows["WEIGHTS"][:, head])
    move = face.moves(rows["POSITION"], np.zeros(len(rows["POSITION"]), bool))["blink"]
    move *= 1.06                                        # faces.py leaves a slit open; on a pale animal that shows as a blue line
    return rows, triangles, move * (rows["WEIGHTS"][:, head] * (rows["NORMAL"][:, 2] > -.2))[:, None]
