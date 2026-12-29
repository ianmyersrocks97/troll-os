"""face_dots.py on a drawn face: green places are found, and pictures that cannot be trusted are refused."""
import face_dots
import numpy as np
import pytest
from PIL import Image, ImageDraw

EYES, MOUTH = [(.4, .45, .04, .02), (.6, .45, .04, .02)], [(.5, .7, .08, .03)]


def face(green=(), by=(0, 0), tint=None):
    p = Image.new("RGB", (500, 500), (150, 150, 155))
    d = ImageDraw.Draw(p)
    d.ellipse((120, 100, 380, 420), fill=(200, 130, 50))
    if tint:
        p = Image.blend(p, Image.new("RGB", p.size, tint), .3)
    for x, y, w, h in green:
        x, y = x + by[0], y + by[1]
        ImageDraw.Draw(p).ellipse([n * 500 for n in (x - w, y - h, x + w, y + h)], fill=(20, 230, 40))
    return p


def test_the_places_come_back_as_marks():
    m = face_dots.marks(face(), [face(EYES), face(EYES, (.01, 0)), face([*EYES, (.5, .6, .01, .01)], (0, .01))], [face(MOUTH)] * 3)
    assert m["middle"] == pytest.approx(.5, abs=.005) and m["eye"] == pytest.approx([.1, .45, .04, .02], abs=.005) and m["mouth"] == pytest.approx([.7, .056], abs=.005)
    assert m["brow"] < m["eye"][1] < m["nose"] < m["mouth"][0] < m["chin"]


@pytest.mark.parametrize("eyes,mouth,says", [
    ([face()] * 3, [face(MOUTH)] * 3, "0 green places"), ([face(EYES[:1])] * 3, [face(MOUTH)] * 3, "1 green places"), ([face([EYES[0], (.6, .52, .04, .02)])] * 3, [face(MOUTH)] * 3, "not level"),
    ([face(EYES, (.15, 0))] * 3, [face(MOUTH)] * 3, "either side"), ([face(EYES, tint=(0, 0, 0))] * 3, [face(MOUTH)] * 3, "changed the rest"), ([face(EYES), face(EYES, (.06, 0))], [face(MOUTH)] * 3, "disagree about the eyes"),
    ([face(EYES), face(), face()], [face(MOUTH)] * 3, "2 of 3"), ([face(EYES)] * 3, [face(MOUTH), face(MOUTH, (0, .05)), face(MOUTH, (0, .1))], "disagree about the mouth"), ([face(EYES)] * 3, [face(MOUTH, (0, -.3))] * 3, "under the eyes")])
def test_what_cannot_be_trusted_is_refused(eyes, mouth, says):
    with pytest.raises(face_dots.NoFace, match=says):
        face_dots.marks(face(), eyes, mouth)


def test_the_approved_face_is_laid_on_the_eyes_and_mouth_of_the_mesh():
    seen, raw = ({"middle": m, "eye": [a, y, .05, .04], "nose": .5, "mouth": [y + b, .06]} for m, a, y, b in ((.5, .1, .45, .2), (.52, .12, .4, .22)))
    moved, marks = face_dots.fitted(face([(.4, .45, .02, .02), (.5, .65, .02, .02)]), seen, raw)
    spots = face_dots.green(face(), moved)
    assert sorted(s[1:3] for s in spots) == [pytest.approx((.4, .4), abs=.01), pytest.approx((.52, .62), abs=.01)]
    assert marks["eye"] == pytest.approx([.12, .4, .06, .044], abs=.001) and marks["nose"] == .5
    with pytest.raises(face_dots.NoFace, match="stretched"):
        face_dots.fitted(face(), seen, {**raw, "eye": [.2, .4, .05, .04]})


def test_the_inside_of_a_mouth_stays_behind_a_short_chin():
    import faces
    x, y = (v.ravel() for v in np.meshgrid(np.linspace(-.12, .12, 41), np.linspace(-.2, .12, 55)))
    z = np.where(y > -.075, .1 - 2 * x * x, -.03 - 2 * x * x)                  # a muzzle that ends 2.5 cm below its mouth, and a throat far behind it
    i = np.arange(54 * 41).reshape(54, 41)[:, :-1].ravel()
    rows = {"POSITION": np.stack([x, y, z], 1), "NORMAL": np.tile([0, 0, 1.], (len(x), 1)), "TEXCOORD_0": np.zeros((len(x), 2)), "WEIGHTS": np.ones((len(x), 1))}
    marks = faces.by_hand({"middle": 0, "eye": [.05, 0, .02, .01], "brow": -.02, "nose": .01, "mouth": [.05, .03], "chin": .09, "side": .08}) * [1, -1]
    _, _, _, (hollow, *_) = faces.build(marks, rows, np.concatenate([np.stack([i, i + 1, i + 41], 1), np.stack([i + 1, i + 42, i + 41], 1)]), 0, .06, arched=True)
    out = hollow[hollow[:, 1] < -.08]
    assert len(out) and (out[:, 2] < -.03 - 2 * out[:, 0] ** 2).all()
    sheet = hollow.reshape(5, 9, 3)                                            # and no part of it cuts through the chin on its way back
    assert (sheet[2:, :, 2] < -.03).all()


def test_an_animal_is_fitted_by_eyes_and_nose():
    seen, raw = ({"middle": m, "eye": [a, y, .05, .04], "nose": n, "mouth": [.8, .06]} for m, a, y, n in ((.5, .1, .45, .7), (.52, .11, .4, .57)))
    moved, marks = face_dots.on_muzzle(face([(.4, .45, .02, .02), (.5, .7, .02, .02)]), seen, raw)
    assert sorted(s[1:3] for s in face_dots.green(face(), moved)) == [pytest.approx((.41, .4), abs=.012), pytest.approx((.52, .57), abs=.012)]
    assert marks["eye"] == pytest.approx([.11, .4, .055, .044], abs=.001)
    with pytest.raises(face_dots.NoFace, match="stretched"):
        face_dots.on_muzzle(face(), seen, {**raw, "nose": .45})
    m = face_dots.muzzle(face(), [face(EYES)] * 3, [face([(.5, .62, .05, .04)])] * 3)
    assert m["nose"] == pytest.approx(.62, abs=.005) and m["nose"] < m["mouth"][0] < m["chin"]
    with pytest.raises(face_dots.NoFace, match="disagree about the nose"):
        face_dots.muzzle(face(), [face(EYES)] * 3, [face([(.5, .62 + d, .05, .04)]) for d in (0, .05, .1)])
