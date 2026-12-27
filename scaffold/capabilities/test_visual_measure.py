"""HIVE-651..655 against the checks written in the capability file of 26 Dec 2026."""
import json
import math

from PIL import Image, ImageDraw
import pytest

from scaffold.capabilities.core import Blocked
from scaffold.capabilities.execution import execute
from scaffold.capabilities.operations import get_tool


def picture(root, name, *boxes, size=(64, 48), ground=0, ink=255, shape="rectangle"):
    image = Image.new("L", size, ground)
    draw = ImageDraw.Draw(image)
    for box in boxes:
        getattr(draw, shape)(box, fill=ink)
    image.save(root / name)
    return name


def run(n, root, data):
    receipt = execute(get_tool(f"HIVE-{n}"), data, root)
    name = next(f for f in receipt["files"] if f.endswith(".json"))
    return json.loads((root / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("ground,ink", [(0, 255), (255, 0)], ids=["light-on-dark", "dark-on-light"])
def test_651_detached_dot_is_separate_and_the_blob_is_whole(tmp_path, ground, ink):
    name = picture(tmp_path, "g.png", (5, 5, 34, 34), (50, 8, 53, 11), ground=ground, ink=ink)
    out = run(651, tmp_path, {"image": name})
    assert out["components"] == 2 and out["main"]["pixels"] == 900
    assert out["detached"] == [{"pixels": 16, "left": 50, "top": 8, "right": 54, "bottom": 12}]


def test_652_filling_the_ring_changes_zero_to_one(tmp_path):
    ring = Image.new("L", (40, 40), 0)
    draw = ImageDraw.Draw(ring)
    draw.rectangle((5, 5, 30, 30), fill=255)
    draw.rectangle((12, 12, 20, 20), fill=0)
    ring.save(tmp_path / "ring.png")
    filled = picture(tmp_path, "filled.png", (5, 5, 30, 30), size=(40, 40))
    out = run(652, tmp_path, {"image": filled, "reference": "ring.png"})
    assert (out["reference_euler"], out["euler"], out["matches"]) == (0, 1, False)


def test_653_clicks_inside_a_lobe_hit_and_the_gap_misses(tmp_path):
    name = picture(tmp_path, "m.png", (4, 10, 23, 37), (40, 10, 59, 37))
    out = run(653, tmp_path, {"image": name, "points": [[10.5, 20.5], [31.5, 20.5], [59.5, 37.5], [60.5, 20.5]]})
    assert [t["lobe"] for t in out["tested"]] == [1, None, 2, None]
    assert sorted(out["lobes"][0]["polygons"][0]) == [[4, 10], [4, 38], [24, 10], [24, 38]]


@pytest.mark.parametrize("line", [[[0, 3], [63, 3]], [[63, 3], [0, 3]]], ids=["outward", "inward"])
def test_654_known_gradient_crosses_at_the_expected_pixels(tmp_path, line):
    # brightness 255 - 5x: 90 percent (229.5) at x = 5.1, 10 percent (25.5) at x = 45.9
    image = Image.new("L", (64, 8))
    image.putdata([max(0, 255 - 5 * x) for _ in range(8) for x in range(64)])
    image.save(tmp_path / "aura.png")
    out = run(654, tmp_path, {"image": "aura.png", "line": line})
    assert math.isclose(out["crossings"]["90"]["x"], 5.1) and math.isclose(out["crossings"]["10"]["x"], 45.9)
    assert math.isclose(out["edge_width_pixels"], 40.8)


def test_654_a_flat_line_has_no_edge(tmp_path):
    with pytest.raises(Blocked, match="barely changes"):
        run(654, tmp_path, {"image": picture(tmp_path, "f.png"), "line": [[0, 0], [20, 0]]})


def test_655_translation_keeps_area_and_stretch_raises_eccentricity(tmp_path):
    names = [picture(tmp_path, "a.png", (10, 10, 19, 19)), picture(tmp_path, "b.png", (30, 10, 39, 19)),
             picture(tmp_path, "c.png", (10, 10, 29, 19))]
    a, b, c = run(655, tmp_path, {"frames": names})["frames"]
    assert a["area"] == b["area"] == 100 and c["area"] == 200
    assert a["centroid"] == [14.5, 14.5] and b["centroid"] == [34.5, 14.5]
    assert a["eccentricity"] == b["eccentricity"] == 0
    assert math.isclose(c["eccentricity"], math.sqrt(0.75))  # a 2:1 rectangle


INPUT = {651: lambda n: {"image": n}, 652: lambda n: {"image": n, "reference_euler": 0},
         653: lambda n: {"image": n}, 654: lambda n: {"image": n, "line": [[0, 0], [5, 0]]},
         655: lambda n: {"frames": [n, n]}}


@pytest.mark.parametrize("n", sorted(INPUT))
@pytest.mark.parametrize("name,body", [("m.png", b""), ("m.png", b"\x89PNG\r\n\x1a\nbroken"), ("absent.png", None),
                                       ("blank.png", "blank"), (None, None)],
                         ids=["empty-file", "damaged", "absent", "no-shape", "nothing"])
def test_damaged_or_empty_input_writes_nothing(tmp_path, n, name, body):
    if body == "blank":
        picture(tmp_path, name)
    elif body is not None:
        (tmp_path / name).write_bytes(body)
    before = sorted(p.name for p in tmp_path.iterdir())
    with pytest.raises((Blocked, ValueError, OSError)):
        execute(get_tool(f"HIVE-{n}"), INPUT[n](name) if name else {}, tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == before


@pytest.mark.parametrize("n,report,key,wrong", [
    (651, "islands.json", "components", 3), (652, "cutouts.json", "euler", 0),
    (653, "hit-polygons.json", "lobes", []), (654, "glow-profile.json", "edge_width_pixels", 2.0),
    (655, "orb-shape.json", "frames", []),
])
def test_the_independent_check_rejects_a_wrong_answer(tmp_path, n, report, key, wrong):
    tool = get_tool(f"HIVE-{n}")
    data = tool.example(tmp_path)
    result = tool.run(data, tmp_path)
    assert tool.verify(data, result, tmp_path)
    path = tmp_path / report
    out = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(dict(out, **{key: wrong})), encoding="utf-8")
    assert not tool.verify(data, result, tmp_path)
