"""HIVE-641..645 on drawn board views with a known camera. No camera is opened."""
import json

import numpy as np
import pytest

pytest.importorskip("cv2")

from . import camera_calibration as cam
from .core import Blocked
from .execution import execute
from .operations import get_tool, unavailable
from .test_planning import BAD, solve, spoken, tamper_is_caught

LENS = cam.SAMPLE_LENS
TURN, PLACE = cam._rotation((0.5, 0.1, 0.05)), np.array([-100.0, -60.0, 450.0])


def copy(tmp_path, data, name):
    folder = tmp_path / name
    folder.mkdir()
    for file in data.get("images", []) + [x for p in data.get("pairs", []) for x in p]:
        (folder / file).write_bytes((tmp_path / file).read_bytes())
    return folder


def test_the_projection_used_by_checks_matches_a_hand_computed_point():
    lens = {**LENS, "focal_px": [100.0, 200.0], "center_px": [10.0, 20.0], "distortion": [0.1, 0, 0, 0, 0]}
    # ray (0.5, 0): r2 = 0.25, radial 1.025, so x = 100 * 0.5125 + 10
    assert np.allclose(cam._forward(np.array([0.5, 0.0]), lens), [61.25, 20.0])


def test_641_recovers_the_known_lens_and_holds_corners_out(tmp_path):
    data = get_tool("HIVE-641").example(tmp_path)
    out = solve(641, tmp_path, data, "profile.json")
    assert np.allclose(out["focal_px"], LENS["focal_px"], rtol=0.01)
    assert np.allclose(out["center_px"], LENS["center_px"], atol=4)
    assert abs(out["distortion"][0] - LENS["distortion"][0]) < 0.03
    assert out["held_out_corners"] == 6 * 11 and out["edge_corners"] > 0
    assert 0 < out["held_out_rms_px"] < 0.3 and out["passed"] and len(out["views"]) == 6
    tamper_is_caught(641, tmp_path, data, "profile.json", lambda o: o.update(focal_px=[520.0, 505.0]))
    strict = copy(tmp_path, data, "strict")
    assert not solve(641, strict, {**data, "tolerance_px": 0.05}, "profile.json")["passed"]


def test_641_refuses_flat_views_missing_boards_and_a_guessed_board(tmp_path):
    for n in range(3):
        cam._png(tmp_path, f"flat{n}.png", cam._draw(LENS, np.eye(3), (n * 0.3, 0, 11)))
        cam._png(tmp_path, f"blank{n}.png", np.full((480, 640), 200, np.uint8))
    for names, words in ((["flat0.png", "flat1.png", "flat2.png"], "tilted the same"),
                         (["blank0.png", "blank1.png", "blank2.png"], "found in 0 view")):
        with pytest.raises(Blocked, match=words):
            execute(get_tool("HIVE-641"), {"images": names, "board": cam._BOARD}, tmp_path)
    with pytest.raises(ValueError, match="not guessed"):
        execute(get_tool("HIVE-641"), {"images": ["flat0.png"]}, tmp_path)
    assert not (tmp_path / "profile.json").exists()


def bend(path):
    """How far the top row of corners strays from a straight line, in pixels."""
    row = cam._corners(cam._picture(path.parent, path.name), 9, 6)[:9]
    return float(np.linalg.svd(row - row.mean(0), compute_uv=False)[1])


def test_642_straightens_lines_and_keeps_the_marked_area(tmp_path):
    cam._png(tmp_path, "frame.png", cam._draw(LENS, np.eye(3), (0, 0, 9)))
    data = {"image": "frame.png", "profile": LENS, "keep": [[60, 40], [580, 440]]}
    out = solve(642, tmp_path, data, "correction.json")
    assert bend(tmp_path / "corrected.png") < 0.25 * bend(tmp_path / "frame.png")
    assert out["marked_area_kept"] and 0.5 < out["valid_fraction"] <= 1
    assert all(0 <= x <= 639 and 0 <= y <= 479 for x, y in out["marked_points"])
    tamper_is_caught(642, tmp_path, data, "correction.json", lambda o: o.update(marked_points=[[1, 1], [2, 2]]))
    image = cam._picture(tmp_path, "corrected.png", colour=True)
    (tmp_path / "corrected.png").unlink()
    cam._png(tmp_path, "corrected.png", 255 - image)
    assert not get_tool("HIVE-642").verify(data, {}, tmp_path)


def test_642_refuses_another_resolution(tmp_path):
    cam._png(tmp_path, "small.png", np.zeros((240, 320), np.uint8))
    with pytest.raises(ValueError, match="resolution"):
        execute(get_tool("HIVE-642"), {"image": "small.png", "profile": LENS}, tmp_path)


def test_643_known_pose_and_withheld_marker(tmp_path):
    data = {"profile": LENS, "markers": cam._desk(), "units": "mm", "withheld": "m5"}
    out = solve(643, tmp_path, data, "pose.json")
    assert np.allclose(out["rotation"], TURN, atol=1e-4) and np.allclose(out["translation"], PLACE, atol=0.05)
    assert np.allclose(out["camera_position"], -TURN.T @ PLACE, atol=0.1)
    assert out["withheld_error_px"] < 0.01 and out["markers_used"] == 5 and out["passed"]
    tamper_is_caught(643, tmp_path, data, "pose.json",
                     lambda o: o.update(translation=[-90, -60, 450], camera_position=[0, 0, 0]))


def test_643_a_moved_withheld_marker_fails_and_weak_points_are_refused(tmp_path):
    markers = cam._desk()
    markers[-1]["image"][0] += 20
    out = solve(643, tmp_path, {"profile": LENS, "markers": markers}, "pose.json")
    assert out["withheld_error_px"] == pytest.approx(20, abs=0.1) and not out["passed"]
    assert out["units"].startswith("unknown")
    line = [{"id": str(n), "desk": [n * 10, 0], "image": [n * 10 + 5, 100]} for n in range(6)]
    folder = tmp_path / "line"
    folder.mkdir()
    with pytest.raises(Blocked, match="one line"):
        execute(get_tool("HIVE-643"), {"profile": LENS, "markers": line}, folder)
    with pytest.raises(ValueError, match="5 to 200"):
        execute(get_tool("HIVE-643"), {"profile": LENS, "markers": markers[:4]}, folder)
    assert not list(folder.iterdir())


def test_644_recovers_the_spacing_and_compares_the_measurement(tmp_path):
    data = get_tool("HIVE-644").example(tmp_path)
    out = solve(644, tmp_path, data, "stereo.json")
    # the right camera sees everything 0.8 squares of 25 mm further left
    assert np.allclose(out["translation"], [-20, 0, 0], atol=0.6) and out["units"] == "mm"
    assert np.allclose(out["rotation"], np.eye(3), atol=0.01) and out["spacing_agrees"] and not out["rejected"]
    tamper_is_caught(644, tmp_path, data, "stereo.json", lambda o: o.update(spacing=40, translation=[-40, 0, 0]))
    other = copy(tmp_path, data, "other")
    out = solve(644, other, {**data, "measured_spacing": 30}, "stereo.json")
    assert not out["spacing_agrees"] and out["spacing_difference"] == pytest.approx(-1 / 3, abs=0.03)


def test_644_rejects_an_inconsistent_pair(tmp_path):
    data = get_tool("HIVE-644").example(tmp_path)
    data["pairs"][2] = [data["pairs"][2][0], data["pairs"][3][1]]
    out = solve(644, tmp_path, data, "stereo.json")
    assert [r["pair"] for r in out["rejected"]] == [2] and len(out["kept"]) == 5
    bare = {k: v for k, v in data.items() if k not in ("square", "units", "measured_spacing")}
    folder = copy(tmp_path, data, "bare")
    out = solve(644, folder, bare, "stereo.json")
    assert out["units"].startswith("relative") and out["spacing"] == pytest.approx(0.8, abs=0.03)
    mixed = [[left, data["pairs"][(n + 1) % 6][1]] for n, (left, _) in enumerate(data["pairs"])]
    with pytest.raises((Blocked, ValueError)):
        execute(get_tool("HIVE-644"), {**data, "pairs": mixed}, copy(tmp_path, data, "mixed"))


def test_645_alarms_only_when_the_camera_moved(tmp_path):
    pose = {"rotation": TURN.tolist(), "translation": PLACE.tolist()}
    data = {"profile": LENS, "pose": pose, "markers": cam._desk()}
    out = solve(645, tmp_path, data, "drift.json")
    assert not out["alarm"] and out["max_px"] < 0.01
    moved = tmp_path / "moved"
    moved.mkdir()
    data = {**data, "markers": cam._desk(shift=(9.0, -4.0))}
    out = solve(645, moved, data, "drift.json")
    assert out["alarm"] and out["overlays"].startswith("paused") and len(out["over_threshold"]) == 6
    assert out["errors"][0]["error_px"] == pytest.approx(97 ** 0.5, abs=0.01)
    tamper_is_caught(645, moved, data, "drift.json", lambda o: o.update(alarm=False))


@pytest.mark.parametrize("number", range(641, 646))
def test_damaged_and_empty_inputs_are_refused_and_write_nothing(tmp_path, number):
    (tmp_path / "bad.png").write_bytes(b"\x89PNG\r\n\x1a\nnot a picture")
    (tmp_path / "empty.png").write_bytes(b"")
    damaged = {641: {"images": ["bad.png"] * 3, "board": cam._BOARD}, 642: {"image": "empty.png", "profile": LENS},
               643: {"profile": {**LENS, "focal_px": [0, 0]}, "markers": cam._desk()},
               644: {"profile": LENS, "board": cam._BOARD, "pairs": [["bad.png", "bad.png"]] * 3},
               645: {"profile": LENS, "markers": cam._desk(), "pose": {"rotation": [[2, 0, 0]] * 3,
                                                                     "translation": [0, 0, 1]}}}
    for data in (damaged[number], {}):
        with pytest.raises(BAD):
            execute(get_tool(f"HIVE-{number}"), data, tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["bad.png", "empty.png"]
