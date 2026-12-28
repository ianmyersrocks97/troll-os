"""HIVE-701, 702, 704, 705 against the checks written in the capability file of 26 Dec 2026."""
import json
import math

import numpy as np
import pytest
import trimesh

from scaffold.capabilities.core import Blocked
from scaffold.capabilities.execution import execute
from scaffold.capabilities.mesh_props import _cube, _write_obj
from scaffold.capabilities.operations import get_tool


def run(n, root, *meshes, **settings):
    data = {"mesh": _write_obj(root, *meshes), **settings}
    receipt = execute(get_tool(f"HIVE-{n}"), data, root)
    return json.loads((root / receipt["files"].popitem()[0]).read_text(encoding="utf-8"))


def open_shell():
    cube = _cube()
    return trimesh.Trimesh(cube.vertices, cube.faces[2:], process=False)


def test_701_two_cubes_and_a_loose_triangle(tmp_path):
    loose = trimesh.Trimesh([[9, 0, 0], [10, 0, 0], [9, 1, 0]], [[0, 1, 2]], process=False)
    out = run(701, tmp_path, _cube(), _cube((5, 0, 0)), loose)
    assert [(b["faces"], b["closed"]) for b in out["bodies"]] == [(12, True), (12, True), (1, False)]


def test_702_centered_box_returns_its_center(tmp_path):
    out = run(702, tmp_path, _cube((3, 4, 5)))
    assert np.allclose(out["center_of_mass"], [3, 4, 5]) and math.isclose(out["volume"], 8)
    assert out["units"].startswith("unknown")


@pytest.mark.parametrize("n", [702, 704, 705])
def test_an_open_shell_is_refused(tmp_path, n):
    with pytest.raises(Blocked, match="open"):
        run(n, tmp_path, open_shell())


def test_704_uniform_cube_has_equal_principal_moments(tmp_path):
    # 1 m cube of 1000 kg/m3: mass 1000 kg, I = m a^2 / 6
    out = run(704, tmp_path, _cube(size=(1, 1, 1)), units="m", density=1000)
    assert math.isclose(out["mass"], 1000) and np.allclose(out["principal_moments"], [1000 / 6] * 3)
    assert out["inertia_unit"] == "kg m^2" and out["density"] == 1000


def test_704_scales_millimetres_and_stays_relative_without_units(tmp_path):
    (tmp_path / "a").mkdir(), (tmp_path / "b").mkdir()
    mm = run(704, tmp_path / "a", _cube(size=(1000, 2000, 3000)), units="mm", density=500)
    # 6 m3 at 500 = 3000 kg; Ixx = m (4 + 9) / 12
    assert math.isclose(mm["mass"], 3000) and math.isclose(mm["tensor"][0][0], 3250)
    bare = run(704, tmp_path / "b", _cube(size=(1, 1, 1)))
    assert bare["mass_unit"].startswith("relative") and math.isclose(bare["mass"], 1)


@pytest.mark.parametrize("settings", [{"units": "m"}, {"density": 1000}], ids=["no-density", "no-units"])
def test_704_never_guesses_scale_or_density(tmp_path, settings):
    with pytest.raises(ValueError, match="density"):
        run(704, tmp_path, _cube(), **settings)


def test_705_prefers_the_tight_cylinder_and_encloses(tmp_path):
    out = run(705, tmp_path, trimesh.creation.cylinder(radius=1, height=4, sections=32))
    can = out["shapes"]["cylinder"]
    assert out["recommended"] == "cylinder" and math.isclose(can["radius"], 1, rel_tol=1e-3)
    assert math.isclose(can["height"], 4, rel_tol=1e-6) and can["overhead"] < 0.01


def test_705_stays_inside_the_allowed_shapes(tmp_path):
    out = run(705, tmp_path, _cube(), allowed=["sphere"])
    assert out["recommended"] == "sphere" and math.isclose(out["shapes"]["sphere"]["radius"], math.sqrt(3))
    assert math.isclose(out["shapes"]["box"]["overhead"], 0, abs_tol=1e-9)


@pytest.mark.parametrize("n", [701, 702, 704, 705])
@pytest.mark.parametrize("name,body", [("p.obj", ""), ("p.obj", "v 0 0 zero\n"), ("p.obj", "v 0 0 0\nf 1 2 3\n"),
                                       ("p.stl", "solid x"), (None, None)],
                         ids=["empty-file", "bad-number", "bad-face", "bad-stl", "nothing"])
def test_damaged_or_empty_input_writes_nothing(tmp_path, n, name, body):
    if name:
        (tmp_path / name).write_text(body, encoding="ascii")
    with pytest.raises(ValueError, match="mesh file|relative file name"):
        execute(get_tool(f"HIVE-{n}"), {"mesh": name} if name else {}, tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ([name] if name else [])


@pytest.mark.parametrize("n,report,key,wrong", [
    (701, "bodies.json", "bodies", []), (702, "balance-point.json", "center_of_mass", [0, 0, 0]),
    (704, "inertia.json", "mass", 1.0), (705, "collision-proxy.json", "recommended", "sphere"),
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


def test_703_a_box_has_three_face_down_candidates(tmp_path):
    pytest.importorskip("networkx")
    out = run(703, tmp_path, _cube(size=(1, 2, 3)))
    poses = out["poses"]
    # resting on the 2x3, 1x3 and 1x2 faces: the center sits half of the remaining side up
    assert sorted(round(p["center_height"], 6) for p in poses) == [0.5, 1.0, 1.5]
    assert [p["equivalent_poses"] for p in poses] == [2, 2, 2] and math.isclose(sum(p["chance"] for p in poses), 1)
    assert poses[0]["center_height"] == pytest.approx(0.5) and out["center_assumed"] == "uniform density"


def test_703_refuses_an_open_shell_without_a_center_and_checks_its_own_work(tmp_path):
    pytest.importorskip("networkx")
    with pytest.raises(Blocked, match="open"):
        run(703, tmp_path, open_shell())
    for bad in ({}, {"mesh": "gone.obj"}):
        with pytest.raises(ValueError):
            execute(get_tool("HIVE-703"), bad, tmp_path)
    folder = tmp_path / "box"
    folder.mkdir()
    tool = get_tool("HIVE-703")
    data = tool.example(folder)
    result = tool.run(data, folder)
    assert tool.verify(data, result, folder)
    path = folder / "resting-poses.json"
    out = json.loads(path.read_text(encoding="utf-8"))
    tipped = [[1, 0, 0, 0], [0, 0.8, -0.6, 0], [0, 0.6, 0.8, 0], [0, 0, 0, 1]]
    out["poses"][0]["transform"] = tipped
    path.write_text(json.dumps(out), encoding="utf-8")
    assert not tool.verify(data, result, folder)
