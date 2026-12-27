"""face_dots.py on a drawn face: dots are found, and pictures that cannot be trusted are refused."""
import face_dots
import pytest
from PIL import Image, ImageDraw

PLACES = {"eye": [(.4, .45), (.6, .45)], "nose": [(.5, .6)], "mouth": [(.42, .7), (.58, .7)]}
COLOUR = {"eye": (20, 230, 40), "nose": (240, 20, 220), "mouth": (20, 40, 240)}


def face():
    p = Image.new("RGB", (500, 500), (150, 150, 155))
    d = ImageDraw.Draw(p)
    d.ellipse((120, 100, 380, 420), fill=(200, 130, 50))
    for x, y in PLACES["eye"]:
        d.ellipse((x * 500 - 15, y * 500 - 8, x * 500 + 15, y * 500 + 8), fill=(40, 180, 190))
    return p


def dotted(places=PLACES, by=(0, 0), tint=None):
    p = face()
    if tint:
        p = Image.blend(p, Image.new("RGB", p.size, tint), .3)
    d = ImageDraw.Draw(p)
    for k, spots in places.items():
        for x, y in spots:
            x, y = (x + by[0]) * 500, (y + by[1]) * 500
            d.ellipse((x - 9, y - 9, x + 9, y + 9), fill=COLOUR[k])
    return p


def test_the_places_come_back_as_marks():
    m = face_dots.marks(face(), [dotted(), dotted(by=(.01, 0)), dotted(by=(0, .01))])
    assert abs(m["middle"] - .5) < .005 and abs(m["eye"][0] - .1) < .005 and abs(m["eye"][1] - .45) < .005 and abs(m["mouth"][0] - .7) < .005
    assert m["brow"] < m["eye"][1] < m["nose"] < m["mouth"][0] < m["chin"]


@pytest.mark.parametrize("pictures,says", [
    ([face()] * 3, "0 dots"), ([dotted({**PLACES, "eye": [(.4, .45)]})] * 3, "1 dots for the eyes"), ([dotted({**PLACES, "eye": [(.4, .45), (.6, .52)]})] * 3, "not level"),
    ([dotted({**PLACES, "nose": [(.5, .3)]})] * 3, "above the eyes"), ([dotted({**PLACES, "eye": [(.55, .45), (.75, .45)]})] * 3, "either side"),
    ([dotted(tint=(0, 0, 0))] * 3, "changed the picture"), ([dotted(), dotted(by=(.06, 0))], "disagree"), ([dotted(), face(), face()], "2 of 3")])
def test_what_cannot_be_trusted_is_refused(pictures, says):
    with pytest.raises(face_dots.NoFace, match=says):
        face_dots.marks(face(), pictures)
