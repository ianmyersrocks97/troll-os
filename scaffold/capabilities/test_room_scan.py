"""HIVE-646..650 against the checks written in the capability file of 26 Dec 2026."""
import json
import math

import numpy as np
import pytest

from scaffold.capabilities.core import Blocked
from scaffold.capabilities.execution import execute
from scaffold.capabilities.operations import get_tool
from scaffold.capabilities.room_scan import _box_surface, _sheet

GRID = [(x, y, z) for x in range(4) for y in range(4) for z in range(4)]


def run(n, root, points, **settings):
    (root / "scan.xyz").write_text("".join(f"{x} {y} {z}\n" for x, y, z in points), encoding="ascii")
    receipt = execute(get_tool(f"HIVE-{n}"), {"scan": "scan.xyz", **settings}, root)
    name = next(f for f in receipt["files"] if f.endswith(".json"))
    return json.loads((root / name).read_text(encoding="utf-8"))


def cloud(root, name):
    return np.loadtxt(root / name, ndmin=2)


def test_646_eight_cubes_keep_eight_points_and_the_marked_corner(tmp_path):
    # a 4x4x4 grid in voxels of edge 2 is eight cubes; the marked corner adds itself
    out = run(646, tmp_path, GRID, coarse=2, fine=0.5, corners=[[3, 3, 3]])
    assert out["coarse_points"] == 9 and out["fine_points"] == 64
    assert np.linalg.norm(cloud(tmp_path, "coarse.xyz") - 3, axis=1).min() == 0
    assert out["units"].startswith("unknown")


def test_646_refuses_a_corner_the_scan_never_reached(tmp_path):
    with pytest.raises(Blocked, match="corner"):
        run(646, tmp_path, GRID, coarse=2, fine=0.5, corners=[[9, 9, 9]])


def tabletop():
    clutter = np.random.default_rng(1).uniform((3, 3, 1), (5, 5, 3), (60, 3))
    return np.vstack([_sheet((0, 0, 0.75), (1.2, 0, 0), (0, 0.8, 0), 25), clutter])


def test_647_recovers_the_tabletop_and_leaves_the_clutter(tmp_path):
    out = run(647, tmp_path, tabletop(), gravity=[0, 0, -1], units="m")
    assert out["inliers"] == 625 and out["orientation"] == "horizontal" and out["units"] == "m"
    assert np.allclose(out["normal"], [0, 0, 1]) and math.isclose(out["point_on_plane"][2], 0.75)


def test_647_will_not_say_horizontal_without_gravity(tmp_path):
    assert run(647, tmp_path, tabletop())["orientation"].startswith("unknown")


def test_647_offers_no_anchor_in_a_random_cloud(tmp_path):
    with pytest.raises(Blocked, match="No single flat surface"):
        run(647, tmp_path, np.random.default_rng(3).uniform(0, 1, (800, 3)))


def test_648_two_props_and_three_unassigned_specks(tmp_path):
    cube = _box_surface((1, 1, 1), 8)
    out = run(648, tmp_path, np.vstack([cube, cube + (3, 0, 0), [(5, 5, 5), (-5, 2, 1), (2, -6, 3)]]))
    assert [g["points"] for g in out["groups"]] == [len(cube)] * 2 and out["unassigned"] == 3
    assert out["labels"][-3:] == [-1, -1, -1]


def turned(points):
    c, s = math.cos(0.5), math.sin(0.5)
    return points @ np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]]) + (5, 1, 2)


def test_649_rotated_box_keeps_its_sizes(tmp_path):
    out = run(649, tmp_path, turned(_box_surface((3, 2, 1))))
    assert np.allclose(out["sizes_largest_first"], [3, 2, 1]) and not out["incomplete"]


def test_649_flags_a_scan_with_only_three_faces(tmp_path):
    seen = [_sheet((0, 0, 0), (3, 0, 0), (0, 2, 0), 20), _sheet((0, 0, 0), (3, 0, 0), (0, 0, 1), 20),
            _sheet((0, 0, 0), (0, 2, 0), (0, 0, 1), 20)]
    out = run(649, tmp_path, turned(np.vstack(seen)))
    assert out["incomplete"] and len(out["faces_not_seen"]) == 3


def test_649_refuses_a_flat_scan(tmp_path):
    with pytest.raises(Blocked, match="flat"):
        run(649, tmp_path, _sheet((0, 0, 0), (1, 0, 0), (0, 1, 0), 10))


def test_650_front_panel_hides_the_rear_panel(tmp_path):
    front, rear = _sheet((-1, -1, 2), (2, 0, 0), (0, 2, 0), 60), _sheet((-1, -1, 4), (2, 0, 0), (0, 2, 0), 30)
    out = run(650, tmp_path, np.vstack([front, rear]), camera=[0, 0, 0])
    assert out["visible"] == 3600 and max(out["indices"]) == 3599 and out["warning"] is None


def test_650_warns_on_a_sparse_scan(tmp_path):
    assert "Low confidence" in run(650, tmp_path, GRID, camera=[10, 11, 12])["warning"]


def test_650_needs_a_camera(tmp_path):
    with pytest.raises(ValueError, match="camera"):
        run(650, tmp_path, GRID)


def test_ply_with_missing_points_is_damaged(tmp_path):
    head = "ply\nformat ascii 1.0\nelement vertex 5\nproperty float x\nproperty float y\nproperty float z\nend_header\n"
    (tmp_path / "cut.ply").write_text(head + "0 0 0\n1 0 0\n0 1 0\n0 0 1\n", encoding="ascii")
    with pytest.raises(ValueError, match="damaged|needs"):
        execute(get_tool("HIVE-649"), {"scan": "cut.ply"}, tmp_path)


@pytest.mark.parametrize("n", range(646, 651))
@pytest.mark.parametrize("name,body", [("scan.xyz", ""), ("scan.xyz", "1 2 3\n4 five 6\n"), ("scan.ply", "ply\ngarbage"),
                                       (None, None)], ids=["empty-file", "bad-number", "bad-ply", "nothing"])
def test_damaged_or_empty_input_writes_nothing(tmp_path, n, name, body):
    if name:
        (tmp_path / name).write_text(body, encoding="ascii")
    with pytest.raises((ValueError, OSError)):
        execute(get_tool(f"HIVE-{n}"), {"scan": name, "camera": [0, 0, 0]} if name else {}, tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ([name] if name else [])


@pytest.mark.parametrize("n,report,key,wrong", [
    (646, "room-preview.json", "coarse_points", 1), (647, "surface-anchor.json", "inliers", 3),
    (648, "prop-clusters.json", "unassigned", 0), (649, "prop-size.json", "sizes_largest_first", [3, 3, 1]),
    (650, "visibility.json", "indices", [0]),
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
