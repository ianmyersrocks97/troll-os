"""HIVE-641..645: camera checks on supplied pictures and marker points, with OpenCV on the CPU.

No camera is ever opened. The model is a pinhole with five distortion terms.
Desk and board distances stay in the units given; without them they are relative.
"""
from __future__ import annotations

from functools import lru_cache
import io

from .core import Blocked, Tool
from .libraries import guarded
from .media_base import checkpoint
from .planning import amount, given
from .productivity_base import entries, integer, load, report, require, source, target, write
from .room_scan import UNITS, units

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
PICTURES = (".png", ".jpg", ".jpeg", ".webp")
MAX_PIXELS = 12_000_000


def _picture(root, name, colour=False):
    import cv2
    import numpy as np
    from PIL import Image
    raw = source(root, name, PICTURES).read_bytes()
    try:
        width, height = Image.open(io.BytesIO(raw)).size
    except (OSError, ValueError, Image.DecompressionBombError):
        raise ValueError(f"{name} is not a readable picture.") from None
    require(width * height <= MAX_PIXELS, "Use pictures of at most 12 megapixels.")
    mode = cv2.IMREAD_COLOR if colour else cv2.IMREAD_GRAYSCALE
    image = cv2.imdecode(np.frombuffer(raw, np.uint8), mode | cv2.IMREAD_IGNORE_ORIENTATION)
    require(image is not None, f"{name} is not a readable picture.")
    return image


def _png(root, name, image):
    import cv2
    ok, data = cv2.imencode(".png", image)
    require(ok, "The picture could not be saved.")
    return write(root, name, data.tobytes())


def _board(d):
    board = d.get("board")
    require(type(board) is dict and {"columns", "rows"} <= set(board),
            "Give the board as its inner corner columns and rows. It is not guessed.")
    return integer(board["columns"], 3, 30), integer(board["rows"], 3, 30)


def _grid(columns, rows):
    import numpy as np
    grid = np.zeros((columns * rows, 3), np.float32)
    grid[:, :2] = np.mgrid[0:columns, 0:rows].T.reshape(-1, 2)
    return grid


def _corners(gray, columns, rows):
    import cv2
    import numpy as np
    checkpoint()
    found, corners = cv2.findChessboardCorners(
        gray, (columns, rows), flags=cv2.CALIB_CB_ADAPTIVE_THRESH | cv2.CALIB_CB_NORMALIZE_IMAGE)
    if not found:
        return None
    spacing = float(np.linalg.norm(np.diff(corners.reshape(rows, columns, 2), axis=1), axis=2).min())
    window = max(2, min(11, int(spacing / 4)))
    return cv2.cornerSubPix(gray, corners, (window, window), (-1, -1),
                            (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 0.001)).reshape(-1, 2)


def _matrix(profile):
    import numpy as np
    (fx, fy), (cx, cy) = profile["focal_px"], profile["center_px"]
    return np.array([[fx, 0, cx], [0, fy, cy], [0, 0, 1.0]]), np.array(profile["distortion"], float)


def _profile(value, root):
    """A lens profile typed in, or the profile.json made by HIVE-641."""
    if isinstance(value, str):
        source(root, value, (".json",))
        value = load(root, value)
    require(type(value) is dict and {"image_size", "focal_px", "center_px", "distortion"} <= set(value),
            "A lens profile has image_size, focal_px, center_px and distortion.")
    for field, count, low, high in (("image_size", 2, 16, 20_000), ("focal_px", 2, 1, 1e6),
                                    ("center_px", 2, -1e5, 1e5), ("distortion", 5, -1000, 1000)):
        require(type(value[field]) is list and len(value[field]) == count, f"{field} needs {count} numbers.")
        for number in value[field]:
            amount(number, low, high)
    return value


def _point(value, size=2):
    require(type(value) is list and len(value) == size, f"A point is a list of {size} numbers.")
    return [float(amount(x, -1e7, 1e7)) for x in value]


def _markers(rows, lowest):
    require(type(rows) is list and lowest <= len(rows) <= 200, f"Supply {lowest} to 200 markers.")
    out = []
    for row in rows:
        require(type(row) is dict and {"id", "desk", "image"} <= set(row) and isinstance(row["id"], str)
                and 0 < len(row["id"]) <= 40, "Each marker has an id, a desk point and an image point.")
        out.append((row["id"], _point(row["desk"]), _point(row["image"])))
    require(len({r[0] for r in out}) == len(out), "Marker ids must be different.")
    return out


def _projected(profile, rotation, translation, points):
    import cv2
    import numpy as np
    matrix, distortion = _matrix(profile)
    vector = cv2.Rodrigues(np.asarray(rotation, float))[0]
    return cv2.projectPoints(np.asarray(points, float), vector, np.asarray(translation, float),
                             matrix, distortion)[0].reshape(-1, 2)


# 641 lens profile ----------------------------------------------------------
@guarded(641, "calibration pictures")
def _lens_run(data, root):
    import cv2
    import numpy as np
    d = given(root, data)
    columns, rows = _board(d)
    names = entries(d.get("images"), 24)
    tolerance = amount(d.get("tolerance_px", 1.0), 0.05, 20)
    grid, size, views, without = _grid(columns, rows), None, [], []
    for name in names:
        gray = _picture(root, name)
        shape = gray.shape[1], gray.shape[0]
        require(size in (None, shape), "All views must come from one camera at one resolution.")
        size = shape
        corners = _corners(gray, columns, rows)
        if corners is None:
            without.append(name)
        else:
            views.append((name, corners))
    if len(views) < 3:
        raise Blocked(f"The whole board was found in {len(views)} view(s). At least three are needed.")
    held = np.arange(columns * rows) % 5 == 2
    fit, matrix, distortion, turns, shifts = cv2.calibrateCamera(
        [grid[~held]] * len(views), [c[~held] for _, c in views], size, None, None)
    normals = [cv2.Rodrigues(r)[0][:, 2] for r in turns]
    tilt = max(float(np.degrees(np.arccos(np.clip(a @ b, -1, 1)))) for a in normals for b in normals)
    if tilt < 5:
        raise Blocked("The board is tilted the same way in every view, so the focal length cannot be fixed. "
                      "Tilt it differently between views.")
    profile = {"image_size": list(size), "focal_px": [float(matrix[0, 0]), float(matrix[1, 1])],
               "center_px": [float(matrix[0, 2]), float(matrix[1, 2])],
               "distortion": distortion.reshape(-1)[:5].tolist()}
    errors, edge, listed = [], [], []
    for (name, corners), turn, shift in zip(views, turns, shifts):
        seen = cv2.projectPoints(grid, turn, shift, matrix, distortion)[0].reshape(-1, 2)
        error = np.linalg.norm(seen - corners, axis=1)[held]
        outer = (np.abs(corners[held] - np.array(size) / 2) > np.array(size) / 4).any(1)
        errors += error.tolist()
        edge += error[outer].tolist()
        listed.append({"image": name, "corners": corners.astype(float).tolist(),
                       "rotation": cv2.Rodrigues(turn)[0].tolist(), "translation": shift.reshape(-1).tolist()})
    cells = {(min(2, int(3 * x / size[0])), min(2, int(3 * y / size[1]))) for _, c in views for x, y in c}
    return {"files": [report(root, "profile", {
        **profile, "board": {"columns": columns, "rows": rows}, "views": listed, "views_without_board": without,
        "fit_rms_px": float(fit), "tolerance_px": tolerance,
        "held_out_corners": len(errors), "held_out_rms_px": float(np.sqrt(np.mean(np.square(errors)))),
        "held_out_max_px": float(max(errors)), "edge_corners": len(edge),
        "edge_max_px": float(max(edge)) if edge else None, "thirds_of_picture_reached": len(cells),
        "passed": bool(edge) and max(errors) <= tolerance,
        "note": "The profile holds only for this camera, lens, resolution and crop."})]}


# 642 correction preview ----------------------------------------------------
@guarded(642, "frame or lens profile")
def _correct_run(data, root):
    import cv2
    import numpy as np
    d = given(root, data)
    profile = _profile(d.get("profile"), root)
    image = _picture(root, d.get("image"), colour=True)
    size = image.shape[1], image.shape[0]
    require(list(size) == profile["image_size"], "The frame is not the resolution this lens profile was made at.")
    keep = d.get("keep", [])
    require(type(keep) is list and len(keep) <= 100, "Mark the working area as up to 100 points.")
    keep = np.array([_point(p) for p in keep], float).reshape(-1, 2)
    require(not len(keep) or ((keep >= 0) & (keep <= np.array(size) - 1)).all(), "Marked points must be in the frame.")
    matrix, distortion = _matrix(profile)
    for alpha in ((0.0, 0.25, 0.5, 0.75, 1.0) if len(keep) else (amount(d.get("alpha", 1.0), 0, 1),)):
        checkpoint()
        new = cv2.getOptimalNewCameraMatrix(matrix, distortion, size, alpha)[0]
        moved = (cv2.undistortPointsIter(keep.reshape(-1, 1, 2), matrix, distortion, np.eye(3), new,
                                         (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 100, 1e-9))
                 .reshape(-1, 2) if len(keep) else keep)
        inside = ((moved >= 0) & (moved <= np.array(size) - 1)).all(1)
        if inside.all():
            break
    across, down = cv2.initUndistortRectifyMap(matrix, distortion, np.eye(3), new, size, cv2.CV_32FC1)
    valid = (across >= 0) & (across <= size[0] - 1) & (down >= 0) & (down <= size[1] - 1)
    require(valid.any(), "Nothing of the frame survives this correction. Check the lens profile.")
    corrected = cv2.remap(image, across, down, cv2.INTER_LINEAR)
    ys, xs = np.nonzero(valid)
    return {"files": [_png(root, "corrected.png", corrected),
                      _png(root, "valid-region.png", valid.astype(np.uint8) * 255),
                      report(root, "correction", {
                          "alpha": alpha, "new_camera": new.tolist(), "valid_fraction": float(valid.mean()),
                          "valid_bounds": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
                          "marked_points": moved.tolist(), "marked_area_kept": bool(inside.all())})]}


# 643 desk pose -------------------------------------------------------------
@guarded(643, "marker points or lens profile")
def _pose_run(data, root):
    import cv2
    import numpy as np
    d = given(root, data)
    profile, unit = _profile(d.get("profile"), root), units(d)
    tolerance = amount(d.get("tolerance_px", 3.0), 0.1, 50)
    markers = _markers(d.get("markers"), 5)
    withheld = d.get("withheld", markers[-1][0])
    require(withheld in [m[0] for m in markers], "The withheld marker is not in the list.")
    used = [m for m in markers if m[0] != withheld]
    desk = np.array([[*m[1], 0] for m in used], float)
    seen = np.array([m[2] for m in used], float)
    for points, where in ((desk[:, :2], "on the desk"), (seen, "in the picture")):
        spread = np.linalg.svd(points - points.mean(0), compute_uv=False)
        if not spread[0] or spread[1] < 0.02 * spread[0]:
            raise Blocked(f"The markers lie almost on one line {where}. Spread them out.")
    matrix, distortion = _matrix(profile)
    ok, turn, shift = cv2.solvePnP(desk, seen, matrix, distortion, flags=cv2.SOLVEPNP_ITERATIVE)
    require(ok, "No camera pose fits these markers.")
    rotation, translation = cv2.Rodrigues(turn)[0], shift.reshape(-1)
    if (desk @ rotation.T + translation)[:, 2].min() <= 0:
        raise Blocked("No camera pose puts these markers in front of the camera. Check the point order.")
    error = np.linalg.norm(_projected(profile, rotation, translation, desk) - seen, axis=1)
    held = next(m for m in markers if m[0] == withheld)
    miss = float(np.linalg.norm(_projected(profile, rotation, translation, [[*held[1], 0]])[0] - held[2]))
    rms = float(np.sqrt(np.mean(error ** 2)))
    return {"files": [report(root, "pose", {
        "units": unit, "rotation": rotation.tolist(), "translation": translation.tolist(),
        "camera_position": (-rotation.T @ translation).tolist(), "markers_used": len(used),
        "used_rms_px": rms, "used_max_px": float(error.max()), "withheld": withheld,
        "withheld_error_px": miss, "tolerance_px": tolerance, "passed": max(rms, miss) <= tolerance})]}


# 644 stereo mount ----------------------------------------------------------
def _angle(a, b):
    import numpy as np
    return float(np.degrees(np.arccos(np.clip((np.trace(a @ b.T) - 1) / 2, -1, 1))))


@guarded(644, "paired pictures or lens profiles")
def _stereo_run(data, root):
    import cv2
    import numpy as np
    d = given(root, data)
    profiles = d.get("profiles") or {"left": d.get("profile"), "right": d.get("profile")}
    require(type(profiles) is dict and {"left", "right"} <= set(profiles), "Give a left and a right lens profile.")
    left, right = (_profile(profiles[side], root) for side in ("left", "right"))
    pairs = entries(d.get("pairs"), 20)
    require(all(type(p) is list and len(p) == 2 for p in pairs), "Each pair is a left and a right picture.")
    columns, rows = _board(d)
    square, unit = 1.0, "relative: board squares"
    if "square" in d or "units" in d:
        require("square" in d and d.get("units") in UNITS,
                "Give the printed square size together with its units (mm, cm, m or in).")
        square, unit = float(amount(d["square"], 0.001, 10_000)), d["units"]
    measured = d.get("measured_spacing")
    require(measured is None or unit in UNITS, "A measured spacing needs the square size and units too.")
    allowed = amount(d.get("spacing_tolerance", 0.05), 0.001, 0.5)
    grid = _grid(columns, rows) * square
    found, rejected = [], []
    for index, pair in enumerate(pairs):
        corners = []
        for name, profile in zip(pair, (left, right)):
            gray = _picture(root, name)
            require([gray.shape[1], gray.shape[0]] == profile["image_size"],
                    f"{name} is not the resolution of its lens profile.")
            corners.append(_corners(gray, columns, rows))
        if any(c is None for c in corners):
            rejected.append({"pair": index, "reason": "the whole board is not visible in both pictures"})
            continue
        poses = []
        for points, profile in zip(corners, (left, right)):
            _, turn, shift = cv2.solvePnP(grid, points, *_matrix(profile))
            poses.append((cv2.Rodrigues(turn)[0], shift.reshape(-1)))
        between = poses[1][0] @ poses[0][0].T
        found.append((index, corners, between, poses[1][1] - between @ poses[0][1]))
    require(len(found) >= 3, "At least three pairs with the whole board in both pictures are needed.")

    def apart(a, b):
        return _angle(a[2], b[2]) / 2 + float(np.linalg.norm(a[3] - b[3]) / (0.05 * np.linalg.norm(b[3])))

    middle = min(found, key=lambda m: sum(min(apart(o, m), 10) for o in found))
    kept = [f for f in found if _angle(f[2], middle[2]) <= 2
            and np.linalg.norm(f[3] - middle[3]) <= 0.05 * np.linalg.norm(middle[3])]
    rejected += [{"pair": f[0], "reason": "its camera spacing or angle disagrees with the other pairs"}
                 for f in found if f not in kept]
    if len(kept) < 3:
        raise Blocked("The pairs disagree with each other. Retake them with both cameras fixed and the board still.")
    (k1, d1), (k2, d2) = _matrix(left), _matrix(right)
    out = cv2.stereoCalibrate(
        [grid] * len(kept), [f[1][0] for f in kept], [f[1][1] for f in kept], k1, d1, k2, d2,
        tuple(left["image_size"]), flags=cv2.CALIB_FIX_INTRINSIC)
    rms, rotation, translation = float(out[0]), out[5], out[6].reshape(-1)
    spacing = float(np.linalg.norm(translation))
    result = {"units": unit, "square": square, "rotation": rotation.tolist(), "translation": translation.tolist(),
              "spacing": spacing, "stereo_rms_px": rms, "rejected": rejected,
              "kept": [{"pair": f[0], "left": f[1][0].astype(float).tolist(),
                        "right": f[1][1].astype(float).tolist()} for f in kept]}
    if measured is not None:
        measured = amount(measured, 0.001, 1e6)
        result.update(measured_spacing=measured, spacing_difference=spacing / measured - 1,
                      spacing_agrees=abs(spacing / measured - 1) <= allowed)
    return {"files": [report(root, "stereo", result)]}


# 645 drift -----------------------------------------------------------------
@guarded(645, "stored pose or marker points")
def _drift_run(data, root):
    import numpy as np
    d = given(root, data)
    profile = _profile(d.get("profile"), root)
    pose = d.get("pose")
    if isinstance(pose, str):
        source(root, pose, (".json",))
        pose = load(root, pose)
    require(type(pose) is dict and {"rotation", "translation"} <= set(pose),
            "Give the stored pose, or the pose.json made by HIVE-643.")
    rotation = np.array([_point(row, 3) for row in entries(pose["rotation"], 3)], float)
    translation = np.array(_point(pose["translation"], 3))
    require(rotation.shape == (3, 3) and np.allclose(rotation @ rotation.T, np.eye(3), atol=1e-4)
            and np.linalg.det(rotation) > 0, "The stored rotation is not a rotation.")
    threshold = amount(d.get("threshold_px", 3.0), 0.1, 100)
    markers = _markers(d.get("markers"), 3)
    desk = np.array([[*m[1], 0] for m in markers], float)
    require((desk @ rotation.T + translation)[:, 2].min() > 0, "The stored pose puts a marker behind the camera.")
    offset = np.array([m[2] for m in markers], float) - _projected(profile, rotation, translation, desk)
    size = np.linalg.norm(offset, axis=1)
    over = [m[0] for m, s in zip(markers, size) if s > threshold]
    return {"files": [report(root, "drift", {
        "threshold_px": threshold,
        "errors": [{"id": m[0], "expected_to_seen_px": o.tolist(), "error_px": float(s)}
                   for m, o, s in zip(markers, offset, size)],
        "max_px": float(size.max()), "rms_px": float(np.sqrt(np.mean(size ** 2))), "over_threshold": over,
        "alarm": bool(over),
        "overlays": "paused: recalibrate before they resume" if over else "may continue",
        "note": "One marker over the limit can be a bumped marker; all of them over it means the camera moved."})]}


# --- independent checks: our own camera arithmetic in NumPy, never OpenCV's ---
def _forward(rays, profile):
    """Normalised camera rays (x/z, y/z) to pixels."""
    import numpy as np
    k1, k2, p1, p2, k3 = profile["distortion"]
    x, y = rays[..., 0], rays[..., 1]
    r2 = x * x + y * y
    radial = 1 + r2 * (k1 + r2 * (k2 + r2 * k3))
    xd = x * radial + 2 * p1 * x * y + p2 * (r2 + 2 * x * x)
    yd = y * radial + p1 * (r2 + 2 * y * y) + 2 * p2 * x * y
    return np.stack([xd * profile["focal_px"][0] + profile["center_px"][0],
                     yd * profile["focal_px"][1] + profile["center_px"][1]], -1)


def _rays(pixels, profile):
    """Undo _forward by repeating until it settles."""
    import numpy as np
    want = (np.asarray(pixels, float) - profile["center_px"]) / profile["focal_px"]
    rays = want.copy()
    for _ in range(100):
        off = want - (_forward(rays, profile) - profile["center_px"]) / profile["focal_px"]
        rays += off
        if not np.abs(off).max() > 1e-10:
            break
    return rays


def _see(profile, rotation, translation, points):
    import numpy as np
    camera = np.asarray(points, float) @ np.asarray(rotation, float).T + np.asarray(translation, float)
    return _forward(camera[:, :2] / camera[:, 2:], profile)


def _sample(gray, points):
    import numpy as np
    height, width = gray.shape[:2]
    x = np.clip(points[..., 0], 0, width - 1.001)
    y = np.clip(points[..., 1], 0, height - 1.001)
    ix, iy = x.astype(int), y.astype(int)
    fx, fy = x - ix, y - iy
    if gray.ndim == 3:
        fx, fy = fx[..., None], fy[..., None]
    g = gray.astype(float)
    return (g[iy, ix] * (1 - fx) * (1 - fy) + g[iy, ix + 1] * fx * (1 - fy)
            + g[iy + 1, ix] * (1 - fx) * fy + g[iy + 1, ix + 1] * fx * fy)


def _saddles(gray, corners, columns, rows):
    """True when every point has the two-dark, two-light quadrants of a board corner."""
    import numpy as np
    grid = np.asarray(corners, float).reshape(rows, columns, 2)
    across, down = np.gradient(grid, axis=1), np.gradient(grid, axis=0)
    a, b = 0.2 * (across + down), 0.2 * (across - down)
    one = np.stack([_sample(gray, grid + a), _sample(gray, grid - a)])
    two = np.stack([_sample(gray, grid + b), _sample(gray, grid - b)])
    return bool(((one.min(0) > two.max(0) + 20) | (two.min(0) > one.max(0) + 20)).all())


def _held_errors(out, root):
    import numpy as np
    columns, rows = out["board"]["columns"], out["board"]["rows"]
    grid = np.array([[x, y, 0] for y in range(rows) for x in range(columns)], float)
    errors = []
    for view in out["views"]:
        if not _saddles(_picture(root, view["image"]), view["corners"], columns, rows):
            return None
        error = np.linalg.norm(_see(out, view["rotation"], view["translation"], grid) - view["corners"], axis=1)
        errors += error[2::5].tolist()
    return np.array(errors)


def _lens_check(data, result, root):
    import numpy as np
    d, out = given(root, data), load(root, "profile.json")
    errors = _held_errors(out, root)
    if errors is None or len(errors) != out["held_out_corners"]:
        return False
    names = [v["image"] for v in out["views"]] + out["views_without_board"]
    return bool(sorted(names) == sorted(d["images"])
                and abs(float(np.sqrt(np.mean(errors ** 2))) - out["held_out_rms_px"]) < 0.01
                and abs(float(errors.max()) - out["held_out_max_px"]) < 0.01
                and out["passed"] == bool(out["edge_corners"] and errors.max() <= out["tolerance_px"]))


def _correct_check(data, result, root):
    """Rebuild a grid of output pixels from the source frame with our own lens model."""
    import numpy as np
    d, out = given(root, data), load(root, "correction.json")
    profile = _profile(d["profile"], root)
    before, after = _picture(root, d["image"], colour=True), _picture(root, "corrected.png", colour=True)
    mask = _picture(root, "valid-region.png")
    width, height = profile["image_size"]
    if after.shape != before.shape or abs((mask > 0).mean() - out["valid_fraction"]) > 1e-6:
        return False
    ys, xs = np.mgrid[2:height - 2:7, 2:width - 2:7]
    camera = np.array(out["new_camera"])
    rays = np.stack([(xs - camera[0, 2]) / camera[0, 0], (ys - camera[1, 2]) / camera[1, 1]], -1)
    where = _forward(rays, profile)
    deep = ((where >= 1) & (where <= np.array([width - 2, height - 2]))).all(-1)
    out_of = ((where < -1) | (where > np.array([width, height]))).any(-1)
    if (mask[ys, xs][deep] == 0).any() or (mask[ys, xs][out_of] != 0).any() or not deep.any():
        return False
    if np.abs(_sample(before, where[deep]) - after[ys, xs][deep]).mean() > 3:
        return False
    keep = d.get("keep", [])
    if keep:
        rays = _rays(keep, profile)
        moved = rays * [camera[0, 0], camera[1, 1]] + [camera[0, 2], camera[1, 2]]
        inside = ((moved >= 0) & (moved <= np.array([width - 1, height - 1]))).all()
        if not np.allclose(moved, out["marked_points"], atol=0.05) or out["marked_area_kept"] != bool(inside):
            return False
    return True


def _pose_check(data, result, root):
    """The reported errors follow from the pose, and no small nudge fits the markers better."""
    import numpy as np
    d, out = given(root, data), load(root, "pose.json")
    profile, markers = _profile(d["profile"], root), d["markers"]
    rotation, translation = np.array(out["rotation"]), np.array(out["translation"])
    used = [m for m in markers if m["id"] != out["withheld"]]
    held = next(m for m in markers if m["id"] == out["withheld"])
    desk = np.array([[*m["desk"], 0] for m in used], float)
    seen = np.array([m["image"] for m in used], float)

    def cost(r, t):
        return float(((_see(profile, r, t, desk) - seen) ** 2).sum())

    best = cost(rotation, translation)
    step = 1e-4
    for axis in range(3):
        for sign in (-step, step):
            x, y = (axis + 1) % 3, (axis + 2) % 3
            turn = np.eye(3)
            turn[x, x] = turn[y, y] = np.cos(sign)
            turn[x, y], turn[y, x] = -np.sin(sign), np.sin(sign)
            shift = np.zeros(3)
            shift[axis] = sign * max(1.0, float(np.linalg.norm(translation)))
            if (cost(turn @ rotation, turn @ translation) < best - 1e-3 - best * 1e-3
                    or cost(rotation, translation + shift) < best - 1e-3 - best * 1e-3):
                return False
    miss = float(np.linalg.norm(_see(profile, rotation, translation, [[*held["desk"], 0]])[0] - held["image"]))
    rms = float(np.sqrt(best / len(used)))
    return bool(np.allclose(rotation @ rotation.T, np.eye(3), atol=1e-6) and np.linalg.det(rotation) > 0
                and np.allclose(out["camera_position"], -rotation.T @ translation)
                and abs(rms - out["used_rms_px"]) < 1e-3 and abs(miss - out["withheld_error_px"]) < 1e-3
                and out["passed"] == (max(rms, miss) <= out["tolerance_px"]))


def _stereo_check(data, result, root):
    """Triangulate with the reported spacing: neighbouring corners must be one square apart."""
    import numpy as np
    d, out = given(root, data), load(root, "stereo.json")
    profiles = d.get("profiles") or {"left": d["profile"], "right": d["profile"]}
    left, right = (_profile(profiles[side], root) for side in ("left", "right"))
    columns, rows = d["board"]["columns"], d["board"]["rows"]
    rotation, translation = np.array(out["rotation"]), np.array(out["translation"])
    first = np.hstack([np.eye(3), np.zeros((3, 1))])
    second = np.hstack([rotation, translation[:, None]])
    for pair in out["kept"]:
        names = d["pairs"][pair["pair"]]
        for name, side in zip(names, ("left", "right")):
            if not _saddles(_picture(root, name), pair[side], columns, rows):
                return False
        world = []
        for a, b in zip(_rays(pair["left"], left), _rays(pair["right"], right)):
            system = np.array([a[0] * first[2] - first[0], a[1] * first[2] - first[1],
                               b[0] * second[2] - second[0], b[1] * second[2] - second[1]])
            point = np.linalg.svd(system)[2][-1]
            world.append(point[:3] / point[3])
        world = np.array(world)
        step = np.linalg.norm(np.diff(world.reshape(rows, columns, 3), axis=1), axis=2)
        miss = np.concatenate([
            np.linalg.norm(_see(left, np.eye(3), np.zeros(3), world) - pair["left"], axis=1),
            np.linalg.norm(_see(right, rotation, translation, world) - pair["right"], axis=1)])
        if abs(float(np.median(step)) / out["square"] - 1) > 0.02 or np.median(miss) > 3 * out["stereo_rms_px"] + 1:
            return False
    spacing = float(np.linalg.norm(translation))
    if "measured_spacing" in out and (abs(out["spacing_difference"] - (spacing / d["measured_spacing"] - 1)) > 1e-9
                                      or out["spacing_agrees"] != (abs(spacing / d["measured_spacing"] - 1)
                                                                   <= d.get("spacing_tolerance", 0.05))):
        return False
    return (len(out["kept"]) >= 3 and abs(spacing - out["spacing"]) <= spacing * 1e-9
            and len(out["kept"]) + len(out["rejected"]) == len(d["pairs"]))


def _drift_check(data, result, root):
    import numpy as np
    d, out = given(root, data), load(root, "drift.json")
    pose = d["pose"]
    if isinstance(pose, str):
        pose = load(root, pose)
    desk = np.array([[*m["desk"], 0] for m in d["markers"]], float)
    offset = (np.array([m["image"] for m in d["markers"]], float)
              - _see(_profile(d["profile"], root), pose["rotation"], pose["translation"], desk))
    size = np.linalg.norm(offset, axis=1)
    over = [m["id"] for m, s in zip(d["markers"], size) if s > d.get("threshold_px", 3.0)]
    return bool(np.allclose([e["expected_to_seen_px"] for e in out["errors"]], offset, atol=1e-3)
                and out["over_threshold"] == over and out["alarm"] == bool(over))


# --- examples: a drawn board seen by a known camera ---------------------------
SAMPLE_LENS = {"image_size": [640, 480], "focal_px": [500.0, 505.0], "center_px": [322.0, 238.0],
               "distortion": [-0.22, 0.06, 0.001, -0.0008, 0.0]}
SAMPLE_VIEWS = (((0.0, 0.0, 0.0), (0.0, 0.0, 11.0)), ((0.35, 0.1, 0.05), (-1.6, -1.0, 12.0)),
                ((-0.3, 0.3, -0.04), (1.6, 0.8, 12.0)), ((0.1, -0.4, 0.1), (-1.4, 1.0, 11.5)),
                ((-0.2, -0.25, -0.1), (1.4, -1.0, 12.5)), ((0.4, -0.1, 0.0), (0.0, 0.6, 10.5)))
_BOARD = {"columns": 9, "rows": 6}


def _rotation(vector):
    import numpy as np
    angle = float(np.linalg.norm(vector))
    if not angle:
        return np.eye(3)
    x, y, z = np.asarray(vector) / angle
    cross = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + np.sin(angle) * cross + (1 - np.cos(angle)) * cross @ cross


@lru_cache(maxsize=2)
def _pixel_rays(size, focal, center, distortion):
    """Camera rays of a twice-as-fine pixel grid, shared by every drawn view of one lens."""
    import numpy as np
    pixels = np.stack(np.meshgrid(np.arange(size[0] * 2), np.arange(size[1] * 2)), -1) / 2 - 0.25
    rays = _rays(pixels, {"focal_px": focal, "center_px": center, "distortion": distortion})
    return np.dstack([rays, np.ones(rays.shape[:2])]).astype(np.float32)


def _draw(profile, rotation, translation, columns=9, rows=6):
    """A chessboard with `columns` x `rows` inner corners, centred on the board origin."""
    import numpy as np
    width, height = profile["image_size"]
    rays = _pixel_rays(*(tuple(profile[k]) for k in ("image_size", "focal_px", "center_px", "distortion")))
    rays = rays @ np.asarray(rotation, np.float32)
    origin = -rotation.T @ np.asarray(translation, float)
    hit = origin[:2] + (-origin[2] / rays[..., 2])[..., None] * rays[..., :2]
    cell = np.floor(hit + [(columns + 1) / 2, (rows + 1) / 2]).astype(int)
    on = ((cell >= 0) & (cell < [columns + 1, rows + 1])).all(-1)
    picture = np.where(on & (cell.sum(-1) % 2 == 0), 20.0, 235.0)
    return picture.reshape(height, 2, width, 2).mean((1, 3)).astype(np.uint8)


def _views(root, prefix="view", profile=SAMPLE_LENS, shift=(0.0, 0.0, 0.0)):
    import numpy as np
    names = []
    for number, (turn, place) in enumerate(SAMPLE_VIEWS):
        picture = _draw(profile, _rotation(turn), np.add(place, shift))
        names.append(_png(root, f"{prefix}-{number + 1}.png", picture))
    return names


def _desk(translation=(-100.0, -60.0, 450.0), shift=(0.0, 0.0)):
    import numpy as np
    points = [[0, 0], [200, 0], [200, 120], [0, 120], [100, 60], [60, 30]]
    seen = _see(SAMPLE_LENS, _rotation((0.5, 0.1, 0.05)), translation, [[*p, 0] for p in points])
    return [{"id": f"m{n}", "desk": p, "image": np.add(s, shift).tolist()}
            for n, (p, s) in enumerate(zip(points, seen), 1)]


def _lens_example(root):
    return {"images": _views(root), "board": _BOARD}


def _correct_example(root):
    name = _png(root, "frame.png", _draw(SAMPLE_LENS, _rotation((0, 0, 0)), (0, 0, 9)))
    return {"image": name, "profile": SAMPLE_LENS, "keep": [[120, 100], [520, 380]]}


def _pose_example(root):
    return {"profile": SAMPLE_LENS, "markers": _desk(), "units": "mm"}


def _stereo_example(root):
    return {"profile": SAMPLE_LENS, "board": _BOARD, "square": 25, "units": "mm", "measured_spacing": 20,
            "pairs": [list(p) for p in zip(_views(root, "left"), _views(root, "right", shift=(-0.8, 0, 0)))]}


def _drift_example(root):
    return {"profile": SAMPLE_LENS, "markers": _desk(shift=(9.0, -4.0)),
            "pose": {"rotation": _rotation((0.5, 0.1, 0.05)).tolist(), "translation": [-100.0, -60.0, 450.0]}}


_BOUND = "Supplied files only, on the CPU: a pinhole lens with five distortion terms, not a fisheye model. "

TOOLS = [
    Tool(641, _lens_run, _lens_example, _lens_check, scope="bounded",
         limits=_BOUND + "Chessboard views of up to 12 megapixels. Judge the profile by its held-out error."),
    Tool(642, _correct_run, _correct_example, _correct_check, scope="bounded",
         limits=_BOUND + "A still preview of one frame at the profile's own resolution."),
    Tool(643, _pose_run, _pose_example, _pose_check, scope="bounded",
         limits=_BOUND + "Flat desk markers only; the pose is in the units the markers were given in."),
    Tool(644, _stereo_run, _stereo_example, _stereo_check, scope="bounded",
         limits=_BOUND + "Trusts the two lens profiles; both cameras and the board must be still in each pair."),
    Tool(645, _drift_run, _drift_example, _drift_check, scope="bounded",
         limits=_BOUND + "Judges one set of marker points against a stored pose. It does not pause anything itself."),
]
