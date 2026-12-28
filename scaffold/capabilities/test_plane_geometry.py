"""HIVE-696..700 against the written checks and hand-computed areas."""
import pytest

pytest.importorskip("shapely")

from . import plane_geometry  # noqa: E402
from .core import Blocked  # noqa: E402
from .execution import execute  # noqa: E402
from .operations import get_tool  # noqa: E402
from .test_planning import BAD, solve, tamper_is_caught  # noqa: E402

ROOM = [[0, 0], [10, 0], [10, 6], [0, 6]]


def example(number, tmp_path):
    return get_tool(f"HIVE-{number}").example(tmp_path)


def test_696_two_symmetric_anchors_halve_the_room(tmp_path):
    data = example(696, tmp_path)
    out = solve(696, tmp_path, data, "territories.json")
    assert [t["area"] for t in out["territories"]] == [30, 30] and out["boundary_area"] == 60
    assert max(x for x, _ in out["territories"][0]["parts"][0]["ring"]) == pytest.approx(5)
    assert "sorts first" in out["tie_rule"] and out["units"].startswith("unknown")

    def swap(o):
        o["territories"][0]["id"], o["territories"][1]["id"] = "right", "left"

    tamper_is_caught(696, tmp_path, data, "territories.json", swap)
    with pytest.raises(ValueError, match="differ"):
        execute(get_tool("HIVE-696"), {"boundary": ROOM, "anchors": [{"id": "a", "at": [1, 1]},
                                                                     {"id": "b", "at": [1, 1]}]}, tmp_path)


def test_697_the_label_lands_inside_the_u_and_overflow_is_reported(tmp_path):
    data = example(697, tmp_path)
    out = solve(697, tmp_path, data, "label-point.json")
    x, y = out["point"]
    assert not (3 < x < 7 and y > 3) and out["clearance"] >= 1.5 - 0.02 and out["text_fits"]
    tamper_is_caught(697, tmp_path, data, "label-point.json", lambda o: o.update(point=[5, 8]))
    wide = tmp_path / "wide"
    wide.mkdir()
    out = solve(697, wide, {**data, "text": {"width": 9, "height": 4}}, "label-point.json")
    assert not out["text_fits"] and out["text_overflow_area"] > 1


def test_698_a_rectangle_with_a_spur_is_one_room_and_one_spur(tmp_path):
    data = example(698, tmp_path)
    out = solve(698, tmp_path, data, "boundaries.json")
    assert [r["area"] for r in out["regions"]] == [12] and out["loose_ends"] == [[6, 4]]
    assert len(out["dangling"]) == 1 and sorted(out["dangling"][0]) == [[4, 3], [6, 4]]
    assert out["cut_edges"] == [] and out["invalid_rings"] == []
    tamper_is_caught(698, tmp_path, data, "boundaries.json", lambda o: o.update(dangling=[]))


def test_698_crossings_and_a_bridge_between_two_rooms(tmp_path):
    def square(x):
        c = [[x, 0], [x + 2, 0], [x + 2, 2], [x, 2]]
        return [list(e) for e in zip(c, c[1:] + c[:1])]

    data = {"segments": square(0) + square(5) + [[[2, 1], [5, 1]], [[1, -1], [1, 3]]]}
    out = solve(698, tmp_path, data, "boundaries.json")
    # the upright wall splits the left square in two and pokes out above and below
    assert sorted(r["area"] for r in out["regions"]) == [2, 2, 4]
    assert len(out["dangling"]) == 2 and sum(plane_geometry._length([c]) for c in out["cut_edges"]) == 3


def test_699_fewer_points_and_the_border_stays_shared(tmp_path):
    data = example(699, tmp_path)
    out = solve(699, tmp_path, data, "simplified-map.json")
    west, east = out["regions"]
    assert out["points_before"] == 12 and out["points_after"] == 8
    assert west["area"] == east["area"] == 30
    assert {tuple(p) for p in west["ring"]} & {tuple(p) for p in east["ring"]} == {(5, 0), (5, 6)}
    tamper_is_caught(699, tmp_path, data, "simplified-map.json",
                     lambda o: o["regions"][0].update(ring=[[0, 0], [5, 0], [0, 6]]))


def test_699_needs_a_tolerance_and_refuses_overlapping_regions(tmp_path):
    data = example(699, tmp_path)
    with pytest.raises(ValueError, match="not guessed"):
        execute(get_tool("HIVE-699"), {"regions": data["regions"]}, tmp_path)
    twice = [data["regions"][0], {**data["regions"][0], "id": "again"}]
    with pytest.raises(ValueError, match="overlap"):
        execute(get_tool("HIVE-699"), {"regions": twice, "tolerance": 1}, tmp_path)


def test_700_a_bow_tie_becomes_two_flagged_triangles(tmp_path):
    data = example(700, tmp_path)
    out = solve(700, tmp_path, data, "outline-repair.json")
    assert not out["was_valid"] and "intersection" in out["problem"].lower()
    assert out["parts_after"] == 2 and out["area_after"] == 8 and out["needs_review"]
    tamper_is_caught(700, tmp_path, data, "outline-repair.json", lambda o: o["polygons"].pop())


def test_700_a_sound_outline_is_left_alone_and_a_flat_one_is_flagged(tmp_path):
    out = solve(700, tmp_path, {"outline": ROOM}, "outline-repair.json")
    assert out["was_valid"] and out["parts_after"] == 1 and out["area_after"] == 60 and not out["needs_review"]
    flat = tmp_path / "flat"
    flat.mkdir()
    out = solve(700, flat, {"outline": [[0, 0], [2, 0], [4, 0]]}, "outline-repair.json")
    assert out["polygons"] == [] and out["collapsed_lines"] and out["needs_review"]


@pytest.mark.parametrize("number", range(696, 701))
def test_damaged_and_empty_inputs_are_refused_and_write_nothing(tmp_path, number):
    bad = {"boundary": [[0, 0], [1, 1]], "anchors": [], "outline": [[0, 0], [1, "x"], [2, 2]],
           "segments": [[[0, 0], [0, 0]]], "regions": [{"id": "a", "ring": [[0, 0]]}], "tolerance": 1}
    (tmp_path / "broken.json").write_text("{", "utf-8")
    for data in (bad, {}, {"source": "broken.json"}, {"source": "../x.json"}):
        with pytest.raises(BAD):
            execute(get_tool(f"HIVE-{number}"), data, tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["broken.json"]
