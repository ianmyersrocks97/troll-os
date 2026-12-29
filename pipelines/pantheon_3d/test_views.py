"""views.py on drawn animals: a set that agrees passes, and each fault the ice wolf had is named."""
import numpy as np
import pytest
import views
from PIL import Image, ImageDraw


def drawn(view, ear=0, tail=.13, legs=.17, extra=(), tails=1):
    """The outline of a plain four-legged animal, 600 px tall. ear: how far one ear stands from where it should; tail: how high its tip ends; all in body heights."""
    T, ground = 600, 700
    m = Image.new("L", (1152, 896) if view == "left" else (896, 1152), 0)
    d = ImageDraw.Draw(m)

    def shape(points, x0=200 if view == "left" else 448):
        d.polygon([(x0 + x * T, ground - y * T) for x, y in points], fill=255)
    if view == "left":
        shape([(0, .7), (.3, .85), (1.2, .7), (1.2, .4), (.3, .4), (0, .62)])
        for x in (.32, .42, 1.0, 1.12):
            shape([(x, .5), (x + .07, .5), (x + .07, 0), (x, 0)])
        for x in (.25, *([.25 - ear] if ear else [])):
            shape([(x - .05, .78), (x, 1), (x + .05, .78)])
        for n in range(tails):
            shape([(1.15, .7), (1.5, tail + .25 * n), (1.4, tail + .25 * n), (1.15, .6)])
    else:
        shape([(-.18, .85), (.18, .85), (.18, .4), (-.18, .4)])
        for s in (-1, 1):
            shape([(s * .05, .8), (s * .1 + (ear if s > 0 else 0), 1), (s * .16, .8)])
            shape([(s * legs, .5), (s * (legs - .08), .5), (s * (legs - .08), 0), (s * legs, 0)])
        if view == "back":
            shape([(-.03, .5), (.03, .5), (.02, tail), (-.02, tail)])
    for x, y in extra:
        shape([(x, y), (x + .05, y), (x + .05, y + .05), (x, y + .05)])
    return m


SET = ("left", "front", "back")


def test_pictures_of_one_animal_pass():
    assert views.wrong(views.animal(*map(drawn, SET))) == []


@pytest.mark.parametrize("view,change,says", [("left", {"ear": .15}, "both ears"), ("left", {"tails": 2}, "two tails"), ("left", {"extra": [(1.3, .1)]}, "loose in the air in the side"), ("front", {"legs": .3}, "legs stand wider"),
                                              ("back", {"tail": 0}, "tail hangs lower"), ("back", {"ear": .12}, "ears stand wider"), ("back", {"extra": [(-.5, .05)]}, "loose in the air in the back")])
def test_each_fault_is_named(view, change, says):
    said = views.wrong(views.animal(*(drawn(v, **(change if v == view else {})) for v in SET)))
    assert any(says in s for s in said), said


def test_the_far_ear_is_covered_and_nothing_else_changes():
    mask = drawn("left", ear=.12)
    picture = Image.composite(Image.new("RGB", mask.size, (60, 90, 160)), Image.new("RGB", mask.size, (185, 186, 190)), mask)
    out, mended = views.one_ear(picture, mask)
    after = Image.fromarray(((np.abs(np.asarray(out).astype(int) - (185, 186, 190)).sum(2) > 60) * 255).astype("uint8"))
    assert mended and len(views.side(after)["ears"]) == 1
    assert (np.asarray(out)[330:] == np.asarray(picture)[330:]).all()           # everything below the head
    assert views.one_ear(picture, drawn("left")) == (picture, False)


def test_a_patch_leaves_every_other_pixel_alone():
    old = Image.fromarray(np.random.default_rng(1).integers(0, 255, (300, 200, 3), "uint8"))
    new = np.asarray(views.patch(old, (50, 60, 80, 100), Image.new("RGB", (512, 640), "red")))
    same = (new == np.asarray(old)).all(2)
    assert not same[70:150, 60:120].all() and same[:60].all() and same[160:].all() and same[:, :50].all() and same[:, 130:].all()


def test_cloth_that_fades_into_skin_is_told_from_a_hem():
    x = np.linspace(0, 1, 160)[None, :, None]
    skin, cloth = np.array([215, 160, 125.]), np.array([40, 120, 60.])
    whole = Image.new("L", (160, 160), 255)
    hard, soft = (Image.fromarray(np.broadcast_to(skin * (1 - k) + cloth * k, (160, 160, 3)).astype("uint8")) for k in (x > .5, np.clip((x - .3) / .4, 0, 1)))
    assert views.fade(soft, whole) > views.FADE > 10 > views.fade(hard, whole)


def test_a_new_hem_is_measured_and_a_spill_is_not():
    """Cloth painted over the outer half of a shoulder leaves one long new edge; nothing new, or half the picture in another colour, is no mending."""
    old = Image.new("RGB", (300, 300), (185, 186, 190))
    ImageDraw.Draw(old).rectangle((50, 50, 250, 250), fill=(215, 160, 125))
    box, hem, spill = (60, 60, 180, 180), old.copy(), old.copy()
    ImageDraw.Draw(hem).polygon([(60, 60), (100, 60), (60, 180)], fill=(170, 140, 50))
    ImageDraw.Draw(spill).rectangle((60, 60, 150, 240), fill=(170, 140, 50))
    assert views.new_hem(old, hem, box) > 100 and views.new_hem(old, old, box) == 0 == views.new_hem(old, spill, box)
    assert views.kept(old, hem, box) == 1 and views.kept(old, old.crop((0, 0, 300, 300)).rotate(20), (0, 0, 300, 300)) < .95


def test_colours_are_named():
    assert [views.colour_name(Image.new("RGB", (9, 9), c)) for c in ((240, 238, 235), (20, 20, 22), (200, 130, 50), (90, 55, 25), (90, 50, 140))] == ["white", "black", "orange", "brown", "dark purple"]


def test_a_neck_that_got_its_colour_and_a_thing_of_one_metal_are_measured():
    ground = Image.new("RGB", (300, 300), (185, 186, 190))
    neck, white, red = ground.copy(), ground.copy(), ground.copy()
    for p, c in ((neck, None), (white, (240, 238, 235)), (red, (200, 40, 40))):
        ImageDraw.Draw(p).rectangle((100, 50, 200, 250), fill=(200, 130, 50))
        c and ImageDraw.Draw(p).rectangle((100, 150, 200, 190), fill=c)
    box = (80, 60, 140, 180)
    assert views.new_colour(neck, white, box, "white") > .1 and views.new_colour(neck, red, box, "white") == 0 == views.new_colour(neck, neck, box, "white")

    def thing(metal, bar):
        p = ground.copy()
        ImageDraw.Draw(p).rectangle((100, 50, 200, 250), fill=metal)
        ImageDraw.Draw(p).rectangle((100, 100, 200, 160), fill=bar)
        return p
    bronze, copper, steel = (140, 100, 55), (190, 110, 60), (150, 152, 155)
    old = thing(bronze, steel)
    assert views.one_metal(old, thing(bronze, bronze)) > views.one_metal(old, thing(copper, copper)) > 0 == views.one_metal(old, old)
