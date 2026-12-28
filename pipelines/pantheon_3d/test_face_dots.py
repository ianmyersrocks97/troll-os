"""face_dots.py on a drawn face: green places are found, and pictures that cannot be trusted are refused."""
import face_dots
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
