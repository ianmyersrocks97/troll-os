"""python -m pytest test_animal.py   (numpy, scipy). A made-up four-legged body of tubes gives its joints back, others are refused, and the walk keeps its paws."""
import json
from pathlib import Path

import numpy as np
import pytest

import skeleton_animal as A
import walk
import walk_animal as G

LEFT = {"UpperArm": (.13, -.26, .60), "Forearm": (.13, -.20, .36), "ForePaw": (.13, -.25, .11), "Thigh": (.13, .30, .60), "Shin": (.13, .22, .38), "Hock": (.13, .37, .26), "HindPaw": (.13, .34, .11)}
MADE = {"C_Neck": (0, -.36, .68), "C_Head": (0, -.45, .82), "C_Tail1": (0, .42, .62)} | {f"{s}_{b}": (x * sign, y, z) for b, (x, y, z) in LEFT.items() for s, sign in (("L", 1), ("R", -1))}


def tube(a, b, ra, rb, n=20):
    """A closed round-ended tube from a to b."""
    a, b = np.array(a, float), np.array(b, float)
    d = walk.unit(b - a)
    u = walk.unit(np.cross(d, np.eye(3)[np.argmin(abs(d))]))
    v = np.cross(d, u)
    rings = [(a - d * ra * np.cos(t), ra * np.sin(t)) for t in np.linspace(.15, np.pi / 2, 5)] + [(a + (b - a) * k, ra + (rb - ra) * k) for k in np.linspace(.1, .9, 9)]
    rings += [(b + d * rb * np.cos(t), rb * np.sin(t)) for t in np.linspace(np.pi / 2, .15, 5)]
    turn = np.linspace(0, 2 * np.pi, n, endpoint=False)
    points = np.concatenate([[rings[0][0]]] + [c + r * (np.cos(turn)[:, None] * u + np.sin(turn)[:, None] * v) for c, r in rings] + [[rings[-1][0]]])
    faces = [(0, 1 + (i + 1) % n, 1 + i) for i in range(n)] + [(len(points) - 1, len(points) - 1 - n + i, len(points) - 1 - n + (i + 1) % n) for i in range(n)]
    for k in range(len(rings) - 1):
        for i in range(n):
            p, q = 1 + k * n + i, 1 + k * n + (i + 1) % n
            faces += [(p, q, p + n), (q, q + n, p + n)]
    return points, np.array(faces)


def animal(legs=("L_Fore", "R_Fore", "L_Hind", "R_Hind"), more=(), tail=True):
    at = {k: np.array(v) for k, v in MADE.items()}
    parts = [((0, -.26, .60), (0, .30, .60), .135, .115), ((0, -.26, .62), at["C_Head"], .10, .07), (at["C_Head"], (0, -.66, .78), .085, .05)]
    parts += [((sign * .05, -.42, .87), (sign * .08, -.40, .985), .025, .01) for sign in (1, -1)] + ([((0, .36, .61), (0, .74, .50), .035, .025)] if tail else [])
    for leg in legs:
        s, end = leg.split("_")
        row = ["UpperArm", "Forearm", "ForePaw"] if end == "Fore" else ["Thigh", "Shin", "Hock", "HindPaw"]
        thick = [.06, .045, .035] if end == "Fore" else [.075, .05, .035, .033]
        row = [at[f"{s}_{b}"] for b in row]
        parts += [(a, b, t, u) for a, b, t, u in zip(row, row[1:], thick, thick[1:])]
        parts += [(row[-1], row[-1] * (1, 1, 0) + (0, -.02, .035), .034, .034), (row[-1] * (1, 1, 0) + (0, 0, .036), row[-1] * (1, 1, 0) + (0, -.07, .036), .036, .034)]
    points, faces = [], []
    for part in [*parts, *more]:
        p, f = tube(*part)
        faces.append(f + sum(map(len, points)))
        points.append(p)
    return np.concatenate(points), np.concatenate(faces)


@pytest.fixture(scope="module")
def made():
    points, faces = animal()
    found = A.find(points, faces)
    return points, faces, found, A.weights(found, faces)


def off(points, found, turn=0):
    """How far each joint lies from where it was built, in body heights."""
    low, high = A.turned(points, turn).min(0), A.turned(points, turn).max(0)
    middle = np.append((low + high)[:2] / 2, low[2])
    return {b: float(np.linalg.norm(found["at"][b] - (np.array(v) - middle) / (high[2] - low[2]))) for b, v in MADE.items()}


def test_the_joints_come_back(made):
    points, _, found, _ = made
    miss = off(points, found)
    print({b: round(v * 100, 1) for b, v in miss.items()})
    legs = [v for b, v in miss.items() if b[0] != "C"]
    assert np.mean(legs) < .03 and max(legs) < .06 and max(miss.values()) < .09
    assert set(found["at"]) == set(A.NAMES) and len(A.NAMES) == 26


@pytest.mark.parametrize("turn", (-35, 50, 180))
def test_a_body_given_turned_is_turned_back(turn):
    points, faces = animal()
    found = A.find(A.turned(points, turn) * 7, faces)
    assert abs((found["turn"] + turn + 180) % 360 - 180) < 4 and abs(found["height"] - 7 * np.ptp(points[:, 2])) < 1e-9
    assert np.mean(list(off(points, found).values())) < .045


def test_a_body_that_leans_is_put_on_its_feet(made):
    points, faces = made[:2]
    c, s = np.cos(np.radians(6)), np.sin(np.radians(6))
    leaning = points @ np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    found = A.find(leaning, faces)
    assert max(off(points, found).values()) < .09
    assert all(np.ptp(tips[:, 2]) < .05 and tips[:, 2].min() < .03 for tips in found["tips"].values())


def test_a_tail_that_hangs_to_the_floor_and_touches_a_leg_is_no_leg():
    hock = np.array(MADE["L_Hock"])
    tail = [((0, .36, .61), (0, .50, .30), .05, .06), ((0, .50, .30), (0, .60, .05), .06, .045)]
    points, faces = animal(tail=False, more=[*tail, (hock, (0, .50, .30), .02, .02)])        # grown together with the leg at one spot
    found = A.find(points, faces)
    legs = [v for b, v in off(points, found).items() if "Tail" not in b and b[0] != "C"]
    assert np.mean(legs) < .03 and max(legs) < .06
    end = A.weights(found, faces)[found["points"][:, 1] > found["points"][:, 1].max() - .06]
    assert end[:, [A.NAMES.index(f"C_Tail{i}") for i in range(1, 5)]].sum(1).min() > .99


def test_bodies_that_are_not_one_animal_on_four_legs_are_refused():
    with pytest.raises(A.NotAnAnimal, match="3 feet"):
        A.find(*animal(("L_Fore", "R_Fore", "L_Hind")))
    with pytest.raises(A.NotAnAnimal, match="5 feet"):
        A.find(*animal(more=[((0, .05, .5), (0, .05, .04), .05, .04)]))
    with pytest.raises(A.NotAnAnimal, match="3 feet"):              # hind legs grown together
        A.find(*animal(more=[((-.13, .32, .06), (.13, .32, .06), .06, .06), ((-.13, .34, .2), (.13, .34, .2), .1, .1)]))
    with pytest.raises(A.NotAnAnimal, match="loose piece"):
        A.find(*animal(more=[((.7, 0, .1), (.7, 0, .6), .09, .09)]))
    with pytest.raises(A.NotAnAnimal, match="round"):
        A.find(*zip_parts([((0, 0, .7), (0, 0, .71), .28, .28)] + [((x * .2, y * .2, .6), (x * .2, y * .2, .05), .05, .05) for x in (1, -1) for y in (1, -1)]))


def zip_parts(parts):
    points, faces = [], []
    for part in parts:
        p, f = tube(*part)
        faces.append(f + sum(map(len, points)))
        points.append(p)
    return np.concatenate(points), np.concatenate(faces)


def test_weights(made):
    _, _, found, table = made
    p = found["points"]
    assert np.allclose(table.sum(1), 1) and (table >= 0).all() and (table > 0).sum(1).max() <= 4
    side = np.array([b[0] for b in A.NAMES])
    knee = abs(found["at"]["L_Forearm"][0])
    for s, other, sign in (("L", "R", 1), ("R", "L", -1)):
        assert table[p[:, 0] * sign > .2 * knee][:, side == other].sum() == 0
    paw = (p[:, 2] < .06) & (p[:, 0] > 0) & (p[:, 1] < 0)
    assert paw.sum() > 50 and np.allclose(table[paw, A.NAMES.index("L_ForePaw")], 1)
    ear = (p[:, 2] > .93)
    assert np.allclose(table[ear, A.NAMES.index("C_Head")], 1)


def test_a_crystal_on_the_back_is_stiff():
    points, faces = animal(more=[((0, .05, .7), (0, .12, .93), .03, .008)])
    found = A.find(points, faces)
    table = A.weights(found, faces)
    tip = table[(found["points"][:, 2] > .84) & (found["points"][:, 1] > -.05)]
    assert len(tip) > 20 and np.ptp(tip, 0).max() < .001


def test_the_walk_keeps_its_paws(made):
    import animal_proof
    _, faces, found, table = made
    clip, bones, m = animal_proof.measure(found["points"], faces, found, table)
    print(m)
    assert m["slide"] < .01 and m["under"] < .003 and m["fewest down"] >= 2 and m["ends differ"] == 0 and m["lift"] > .03 and m["stride"] > .3
    assert clip[1][0] == clip[1][-1] and clip[2][0] == clip[2][-1]
    # left hind, left front, right hind, right front
    assert [leg for leg, _ in sorted(G.BEAT.items(), key=lambda b: b[1])] == [("L", "hind"), ("L", "front"), ("R", "hind"), ("R", "front")]


def test_it_stands_and_breathes(made):
    import animal_proof
    bones = G.bones_of(made[2]["at"])
    poses = animal_proof.played(bones, G.stand(bones), np.arange(50) / 50)
    for leg in G.BEAT:
        paw = np.array([at[f"{leg[0]}_{G.LIMB[leg[1]][3]}"] for _, at in poses])
        assert np.ptp(paw, 0).max() < .001
    assert np.ptp([turned["C_Chest"][2, 1] for turned, _ in poses]) > .001


def test_the_gods_step_as_before():
    z = np.array(json.loads((Path(__file__).with_name("walk_motionbricks.json")).read_text("utf8"))["motionbricks"]["L_ankle"])[:, 2]
    for n in (32, 45):
        a, b = walk.footfall(walk.resample(z, np.arange(n) / n), 1.3), walk.footfall(walk.resample(z, np.arange(n) / n), 1.3, .5)
        assert all(np.array_equal(x, y) for x, y in zip(a, b)) and a[0].sum() == n // 2 + 1


def textured(points, faces):
    """The made-up body as the mesher writes it: one mesh, one material with a picture."""
    import io

    from PIL import Image

    import animal_pack as K
    g, picture = K.Glb(), io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(picture, "PNG")
    up = np.stack([points[:, 0], points[:, 2], -points[:, 1]], 1).astype("<f4")
    skin = {"POSITION": g.add(up, "VEC3", True), "NORMAL": g.add((up / np.linalg.norm(up, axis=1, keepdims=True)).astype("<f4"), "VEC3"),
            "TEXCOORD_0": g.add(np.zeros((len(up), 2), "<f4"), "VEC2")}
    g.doc |= {"images": [{"bufferView": g.view(picture.getvalue()), "mimeType": "image/png"}], "textures": [{"source": 0}],
              "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicFactor": 1}}],
              "meshes": [{"primitives": [{"attributes": skin, "indices": g.add(faces.ravel().astype("<u4"), "SCALAR"), "material": 0}]}], "nodes": [{"mesh": 0}], "scenes": [{"nodes": [0]}]}
    return g.bytes()


def test_the_pack_stands_on_the_floor_and_carries_both_clips():
    import animal_pack as K
    points, faces = animal()
    data, facts = K.build(textured(points * 3, faces), "tube", "#ffffff", height=2.0)
    doc, blob = K.read(data)
    at = K.values(doc, blob, doc["meshes"][0]["primitives"][0]["attributes"]["POSITION"])
    share = K.values(doc, blob, doc["meshes"][0]["primitives"][0]["attributes"]["WEIGHTS_0"])
    assert abs(at[:, 1].min()) < 1e-5 and abs(at[:, 1].max() - 2) < 1e-5 and abs(share.sum(1) - 1).max() < 1e-5
    assert [a["name"] for a in doc["animations"]] == ["STAND", "WALK"] and len(doc["skins"][0]["joints"]) == 26 == facts["bones"]
    assert doc["materials"][0]["pbrMetallicRoughness"]["metallicFactor"] == 0 and doc["images"][0]["mimeType"] == "image/jpeg"
    # the bones' own places undo the inverse bind: a body at rest stays as it is
    where, todo = {}, [(doc["skins"][0]["skeleton"], np.zeros(3))]
    while todo:
        n, base = todo.pop()
        where[n] = base + doc["nodes"][n]["translation"]
        todo += [(c, where[n]) for c in doc["nodes"][n].get("children", [])]
    inverse = K.values(doc, blob, doc["skins"][0]["inverseBindMatrices"]).reshape(-1, 4, 4)
    assert all(abs(where[n] + m[3, :3]).max() < 1e-5 for n, m in zip(doc["skins"][0]["joints"], inverse))
    with pytest.raises(A.NotAnAnimal):
        K.build(textured(*animal(legs=("L_Fore", "R_Fore", "L_Hind"))), "three", "#ffffff")


def test_a_shape_without_volume_is_refused_with_a_reason():
    points, faces = animal()
    for squash in ([1, 1, 0], [0, 1, 1], [1, 0, 0], [0, 0, 0], [np.nan, 1, 1]):
        with np.errstate(all="ignore"), pytest.raises(A.NotAnAnimal, match="no volume"):
            A.find(points * squash, faces)


def test_every_view_gets_the_same_scale():
    pytest.importorskip("psutil")
    import generate_gods as gg
    boxes = {"front": (240, 590), "left": (750, 590), "back": (210, 600)}
    pads = gg.one_scale(boxes)
    scale = {v: 1 / (max(w, h) * pads[v]) * h for v, (w, h) in boxes.items()}      # how much of the frame its height takes
    assert pads["left"] == 1.1 and max(scale.values()) - min(scale.values()) < .002
    assert set(gg.one_scale({"front": (400, 800), "left": (300, 800)}).values()) == {1.1}      # taller than wide: as it always was
    with pytest.raises(SystemExit):
        gg.one_scale({"front": (100, 200), "left": (500, 200)})


def test_a_picture_goes_on_the_face_and_the_eyes_shut():
    """A ball for a head: the picture is on its front and nowhere else, without gaps between triangles; shut lids come down over the eyes and nothing else moves."""
    from PIL import Image

    import animal_face as AF
    n = 60
    u, v = np.meshgrid(np.linspace(0, 1, n), np.linspace(0, 1, n))
    a, b = (u.ravel() - .5) * 2 * np.pi, (v.ravel() - .5) * np.pi
    p = np.stack([np.cos(b) * np.sin(a), -np.sin(b), np.cos(b) * np.cos(a)], 1) * .5
    i = np.arange(n * n).reshape(n, n)
    q, r, s, t = (x.ravel() for x in (i[:-1, :-1], i[:-1, 1:], i[1:, :-1], i[1:, 1:]))
    faces = np.concatenate([np.stack([q, s, r], 1), np.stack([r, s, t], 1)])
    uv = np.stack([u.ravel(), v.ravel()], 1)
    marks = {"middle": .5, "eye": [.12, .45, .04, .03], "mouth": [.65, .06], "brow": .4, "nose": .55, "chin": .72, "side": .2}
    frame = (0, 0, 1.2)
    skin = {"colour": Image.new("RGB", (512, 512), "blue"), "bumps": Image.new("RGB", (512, 512), "white"), "shade": Image.new("RGB", (512, 512), "black")}
    made = AF.painted(skin, p, faces, uv, Image.new("RGB", (100, 100), "red"), frame, marks)
    colour = np.asarray(made["colour"]).astype(int)
    assert (colour[236:276, 236:276, 0] > 250).all() and (np.asarray(made["shade"])[250:262, 250:262] == (255, 0, 0)).all()
    assert (colour[:, :120] == (0, 0, 255)).all() and (colour[:, 392:] == (0, 0, 255)).all(), "the back of the head stays"
    rows, finer, shut = AF.blink({"POSITION": p, "NORMAL": p * 2, "TEXCOORD_0": uv, "WEIGHTS": np.ones((len(p), 1))}, faces, 0, frame, marks)
    assert len(finer) > len(faces) and np.isfinite(shut).all() and .03 < -shut[:, 1].min() < .08
    eye = (.12 * 1.2, .05 * 1.2)
    far = np.linalg.norm(np.abs(rows["POSITION"][:, :2]) * (1, 0) + rows["POSITION"][:, :2] * (0, 1) - eye, axis=1)
    assert np.abs(shut[far > .2]).max() < 1e-9 and np.abs(shut[rows["POSITION"][:, 2] < 0]).max() < 1e-9
    assert np.linalg.norm(rows["POSITION"] + shut, axis=1).min() > .47, "the lids slide over the head, not into it"
