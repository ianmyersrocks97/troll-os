"""HIVE-646..650: room and prop scans from a supplied point file.

"scan" is a .xyz, .ply or .obj file (only its points are read). Distances are in
the scan's own units. Without "units" they are relative: no scale is guessed.
No camera is opened and nothing runs on a GPU.
"""
from __future__ import annotations

import io
import math
import re

from .core import Blocked, Tool
from .media_base import checkpoint, number, read_json, source, target, write_json

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
MAX_POINTS = 200_000
MAX_PAIRS = 20_000_000
UNITS = {"mm": 0.001, "cm": 0.01, "m": 1.0, "in": 0.0254}


def units(d):
    value = d.get("units")
    if value is None:
        return "unknown: relative file units"
    if value not in UNITS:
        raise ValueError("Units must be mm, cm, m or in.")
    return value


def _points(root, name):
    import numpy as np
    path = source(root, name, (".xyz", ".ply", ".obj"), 8 << 20)
    suffix, raw = path.suffix.lower(), path.read_bytes()
    try:
        if suffix == ".ply":
            import trimesh
            declared = re.search(rb"element vertex (\d+)", raw[:4096])
            points = np.asarray(trimesh.load(io.BytesIO(raw), file_type="ply", process=False).vertices, float)
            if not declared or len(points) != int(declared[1]):
                raise ValueError
        else:
            lines = raw.decode("utf-8-sig").splitlines()
            rows = [s.split()[1:] if suffix == ".obj" else s.replace(",", " ").split() for s in lines
                    if s.startswith("v ") or suffix == ".xyz" and s.strip() and not s.lstrip().startswith("#")]
            points = np.array([[float(x) for x in row[:3]] for row in rows], float)
    except Exception:
        raise ValueError("The scan file is damaged: every point needs three numbers.") from None
    if points.ndim != 2 or points.shape[1:] != (3,) or not 4 <= len(points) <= MAX_POINTS:
        raise ValueError(f"The scan needs 4 to {MAX_POINTS} points with x, y and z.")
    if not np.isfinite(points).all() or np.abs(points).max() > 1e7:
        raise ValueError("Scan coordinates must be finite and below ten million.")
    checkpoint()
    return points


def _diagonal(points):
    import numpy as np
    value = float(np.linalg.norm(np.ptp(points, axis=0)))
    if value <= 0:
        raise ValueError("Every scan point is in the same place.")
    return value


def _setting(d, key, default):
    return float(number(d[key], 1e-9, 1e7)) if key in d else default


def _cloud(root, name, points):
    with target(root, name).open("x", encoding="ascii", newline="\n") as stream:
        stream.write("".join(f"{x:.10g} {y:.10g} {z:.10g}\n" for x, y, z in points))
    return name


def _report(root, name, data):
    write_json(target(root, name), data)
    return name


def _pairs(tree, points, radius):
    """Neighbour lists, refused before they can exhaust memory."""
    if int(tree.query_ball_point(points, radius, return_length=True).sum()) > MAX_PAIRS:
        raise ValueError("That radius gives every point too many neighbours. Use a smaller one or fewer points.")
    checkpoint()
    return tree.query_ball_point(points, radius)


def _spacing(tree, points):
    import numpy as np
    distance = tree.query(points, 2)[0][:, 1]
    distance = distance[distance > 0]
    if not len(distance):
        raise ValueError("Every scan point is duplicated in the same place.")
    return float(np.median(distance))


# --- 646 progressive previews ---
def _voxel(points, size):
    """One real scan point per occupied cube: the one nearest that cube's average."""
    import numpy as np
    _, group = np.unique(np.floor((points - points.min(0)) / size).astype("int64"), axis=0, return_inverse=True)
    group = group.reshape(-1)
    mean = np.zeros((group.max() + 1, 3))
    np.add.at(mean, group, points)
    mean /= np.bincount(group)[:, None]
    order = np.lexsort((((points - mean[group]) ** 2).sum(1), group))
    return order[np.unique(group[order], return_index=True)[1]]


def _preview_run(d, root):
    import numpy as np
    points = _points(root, d.get("scan"))
    diagonal = _diagonal(points)
    coarse, fine = _setting(d, "coarse", diagonal / 40), _setting(d, "fine", diagonal / 160)
    if fine >= coarse:
        raise ValueError("The fine voxel must be smaller than the coarse voxel.")
    keep, corners = set(_voxel(points, coarse).tolist()), d.get("corners", [])
    if type(corners) is not list or len(corners) > 64:
        raise ValueError("Mark at most 64 room corners.")
    for corner in corners:
        if type(corner) is not list or len(corner) != 3:
            raise ValueError("Each marked corner is [x, y, z].")
        distance = np.linalg.norm(points - [number(v, -1e7, 1e7) for v in corner], axis=1)
        if distance.min() > coarse:
            raise Blocked("A marked corner has no scan point within one coarse voxel. The scan does not cover it.")
        keep.add(int(distance.argmin()))
    if len(keep) >= len(points):
        raise Blocked("This scan is too sparse to reduce at that voxel size. Use a larger coarse voxel.")
    fine_rows = sorted(set(_voxel(points, fine).tolist()))
    return {"files": [_cloud(root, "coarse.xyz", points[sorted(keep)]), _cloud(root, "fine.xyz", points[fine_rows]),
                      _report(root, "room-preview.json", {
                          "units": units(d), "scan_points": len(points), "coarse_points": len(keep),
                          "fine_points": len(fine_rows), "coarse_voxel": coarse, "fine_voxel": fine,
                          "corners_checked": len(corners)})]}


# --- 647 dominant plane ---
def _plane_run(d, root):
    import numpy as np
    points = _points(root, d.get("scan"))
    tolerance = _setting(d, "tolerance", _diagonal(points) / 200)
    rng = np.random.default_rng(0)
    sample = points[rng.choice(len(points), min(len(points), 5000), replace=False)]
    best, score = None, 0
    for turn in range(800):
        if not turn % 100:
            checkpoint()
        a, b, c = sample[rng.choice(len(sample), 3, replace=False)]
        normal = np.cross(b - a, c - a)
        length = np.linalg.norm(normal)
        if length <= tolerance * tolerance * 1e-6:
            continue
        normal /= length
        count = int((np.abs((sample - a) @ normal) <= tolerance).sum())
        if count > score:
            best, score = (a, normal), count
    if best is None:
        raise Blocked("The scan points lie on a line. No surface can be fitted.")
    center, normal = best
    for _ in range(3):
        inside = np.abs((points - center) @ normal) <= tolerance
        center = points[inside].mean(0)
        normal = np.linalg.svd(points[inside] - center, full_matrices=False)[2][2]
    inside = np.abs((points - center) @ normal) <= tolerance
    if inside.sum() < max(10, 0.15 * len(points)):
        raise Blocked("No single flat surface holds 15 percent of this scan. No anchor is offered.")
    gravity, direction, tilt = d.get("gravity"), "unknown: no gravity direction given", None
    if gravity is not None:
        if type(gravity) is not list or len(gravity) != 3:
            raise ValueError("Gravity is the downward direction [x, y, z].")
        down = np.array([number(v, -1e7, 1e7) for v in gravity], float)
        if not np.linalg.norm(down):
            raise ValueError("Gravity is the downward direction [x, y, z].")
        down /= np.linalg.norm(down)
        if normal @ down > 0:
            normal = -normal
        tilt = math.degrees(math.acos(min(1.0, float(-(normal @ down)))))
        direction = "horizontal" if tilt <= 10 else "vertical" if tilt >= 80 else "sloped"
    return {"files": [_cloud(root, "surface-inliers.xyz", points[inside]), _report(root, "surface-anchor.json", {
        "units": units(d), "normal": normal.tolist(), "point_on_plane": center.tolist(), "tolerance": tolerance,
        "inliers": int(inside.sum()), "scan_points": len(points), "orientation": direction, "tilt_degrees": tilt})]}


# --- 648 prop clusters ---
def _cluster_run(d, root):
    import numpy as np
    from scipy.spatial import cKDTree
    from sklearn.cluster import DBSCAN
    points = _points(root, d.get("scan"))
    tree = cKDTree(points)
    eps = _setting(d, "distance", 4 * _spacing(tree, points))
    minimum = number(d.get("min_points", 8), 3, 1000, integer=True)
    _pairs(tree, points, eps)
    labels = DBSCAN(eps=eps, min_samples=minimum).fit_predict(points)
    groups = [{"group": int(g), "points": int((labels == g).sum()), "min": points[labels == g].min(0).tolist(),
               "max": points[labels == g].max(0).tolist()} for g in sorted(set(labels.tolist()) - {-1})]
    return {"files": [_report(root, "prop-clusters.json", {
        "units": units(d), "distance": eps, "min_points": minimum, "groups": groups,
        "unassigned": int((labels == -1).sum()), "labels": labels.tolist()})]}


# --- 649 oriented box ---
def _box_run(d, root):
    import numpy as np
    from trimesh.bounds import oriented_bounds
    points = _points(root, d.get("scan"))
    spread = np.linalg.svd(points - points.mean(0), compute_uv=False)
    if spread[2] <= spread[0] * 1e-6:
        raise Blocked("These points are flat or on a line, so a box size would be meaningless.")
    checkpoint()
    transform = np.asarray(oriented_bounds(points)[0])
    axes = transform[:3, :3]
    local = points @ axes.T + transform[:3, 3]
    low, high = local.min(0), local.max(0)
    extents, middle = high - low, (high + low) / 2
    q, half = local - middle, extents / 2
    missing = []
    for k in range(3):
        u, v = (i for i in range(3) if i != k)
        for side in (-1, 1):
            face = q[np.abs(q[:, k] - side * half[k]) <= 0.05 * extents[k]][:, [u, v]] / half[[u, v]]
            face = face[(np.abs(face) <= 0.7).all(1)]
            if len(np.unique(np.minimum(((face + 0.7) / 1.4 * 3).astype(int), 2), axis=0)) < 5:
                missing.append(f"{'-' if side < 0 else '+'}{k}")
    order = np.argsort(-extents)
    return {"files": [_report(root, "prop-size.json", {
        "units": units(d), "sizes_largest_first": extents[order].tolist(), "axes": axes[order].tolist(),
        "center": ((middle - transform[:3, 3]) @ axes).tolist(), "points": len(points),
        "faces_not_seen": missing, "incomplete": bool(missing),
        "note": "Sizes cover only the scanned points." if missing else "All six box faces have points."})]}


# --- 650 view-dependent visibility ---
def _visible_run(d, root):
    import numpy as np
    from scipy.spatial import cKDTree
    points = _points(root, d.get("scan"))
    camera = d.get("camera")
    if type(camera) is not list or len(camera) != 3:
        raise ValueError("Give the camera position [x, y, z] in the scan's units.")
    offset = points - [number(v, -1e7, 1e7) for v in camera]
    ranges = np.linalg.norm(offset, axis=1)
    if ranges.min() <= _diagonal(points) * 1e-9:
        raise ValueError("The camera sits on a scan point. Move it off the surface.")
    ray = offset / ranges[:, None]
    tree = cKDTree(ray)
    angle = (math.radians(float(number(d["angle_degrees"], 0.001, 20))) if "angle_degrees" in d
             else 2.5 * _spacing(tree, ray))
    depth = _setting(d, "depth_tolerance", _diagonal(points) / 50)
    near = _pairs(tree, ray, 2 * math.sin(angle / 2))
    visible = np.array([ranges[i] <= ranges[row].min() + depth for i, row in enumerate(near)])
    degrees = math.degrees(angle)
    warning = ("Low confidence: the scan is sparse from here, so hidden points may show through."
               if len(points) < 2000 or degrees > 3 else None)
    return {"files": [_cloud(root, "visible.xyz", points[visible]), _report(root, "visibility.json", {
        "units": units(d), "camera": camera, "scan_points": len(points), "visible": int(visible.sum()),
        "angle_degrees": degrees, "depth_tolerance": depth, "warning": warning,
        "indices": np.flatnonzero(visible).tolist()})]}


# --- independent checks: their own file reading and their own geometry ---
def _again(root, name):
    import numpy as np
    path = root / name
    if path.suffix.lower() == ".ply":
        import trimesh
        return np.asarray(trimesh.load(path, process=False).vertices, float)
    rows = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        parts = line.replace(",", " ").split()
        if not parts or parts[0].startswith("#") or path.suffix.lower() == ".obj" and parts[0] != "v":
            continue
        rows.append([float(x) for x in parts[parts[0] == "v":][:3]])
    return np.array(rows)


def _preview_check(d, result, root):
    from scipy.spatial import cKDTree
    scan, coarse, fine = _again(root, d["scan"]), _again(root, "coarse.xyz"), _again(root, "fine.xyz")
    out, tree = read_json(root / "room-preview.json"), cKDTree(scan)
    reach = max(1e-9, abs(scan).max() * 1e-9)
    ok = len(coarse) == out["coarse_points"] < len(scan) and len(fine) == out["fine_points"]
    ok = ok and tree.query(coarse)[0].max() <= reach and tree.query(fine)[0].max() <= reach
    # every scan point is still represented within one voxel cube (its diagonal)
    for cloud, size in ((coarse, out["coarse_voxel"]), (fine, out["fine_voxel"])):
        ok = ok and cKDTree(cloud).query(scan)[0].max() <= size * 3 ** 0.5 + reach
    corners = d.get("corners", [])
    return bool(ok and (not corners or cKDTree(coarse).query(corners)[0].max() <= out["coarse_voxel"]))


def _plane_check(d, result, root):
    import numpy as np
    out, scan = read_json(root / "surface-anchor.json"), _again(root, d["scan"])
    normal, on = np.array(out["normal"]), np.array(out["point_on_plane"])
    off = np.abs((scan - on) @ normal)
    kept = _again(root, "surface-inliers.xyz")
    return bool(math.isclose(float(np.linalg.norm(normal)), 1, abs_tol=1e-6)
                and len(kept) == out["inliers"] == int((off <= out["tolerance"]).sum()) >= 0.15 * len(scan)
                and np.abs((kept - on) @ normal).max() <= out["tolerance"] * 1.001
                and (d.get("gravity") is None) == out["orientation"].startswith("unknown"))


def _cluster_check(d, result, root):
    """Re-derive the DBSCAN rules from a distance tree and a graph walk."""
    import numpy as np
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree
    out, scan = read_json(root / "prop-clusters.json"), _again(root, d["scan"])
    labels = np.array(out["labels"])
    near = cKDTree(scan).query_ball_point(scan, out["distance"])
    core = np.array([len(row) >= out["min_points"] for row in near])
    edges = [(i, j) for i in np.flatnonzero(core) for j in near[i] if core[j]]
    a, b = zip(*edges) if edges else ((), ())
    part = connected_components(coo_matrix((np.ones(len(a)), (a, b)), shape=(len(scan),) * 2), directed=False)[1]
    pairs = {(int(part[i]), int(labels[i])) for i in np.flatnonzero(core)}
    if not len(pairs) == len({p for p, _ in pairs}) == len({g for _, g in pairs}) == len(out["groups"]):
        return False
    for i in np.flatnonzero(~core):
        allowed = {int(labels[j]) for j in near[i] if core[j]}
        if int(labels[i]) not in (allowed or {-1}):
            return False
    return (out["unassigned"] == int((labels == -1).sum())
            and all(g["points"] == int((labels == g["group"]).sum()) for g in out["groups"]))


def _box_check(d, result, root):
    import numpy as np
    out, scan = read_json(root / "prop-size.json"), _again(root, d["scan"])
    axes, sizes = np.array(out["axes"]), np.array(out["sizes_largest_first"])
    local = (scan - out["center"]) @ axes.T
    return bool(np.allclose(axes @ axes.T, np.eye(3), atol=1e-6)
                and np.allclose(np.abs(local).max(0), sizes / 2, rtol=1e-6)
                and np.prod(sizes) <= np.prod(np.ptp(scan, axis=0)) * (1 + 1e-6)
                and out["incomplete"] == bool(out["faces_not_seen"]))


def _visible_check(d, result, root):
    """Brute-force up to 400 evenly spaced points against the whole scan."""
    import numpy as np
    out, scan = read_json(root / "visibility.json"), _again(root, d["scan"])
    offset = scan - d["camera"]
    ranges = np.linalg.norm(offset, axis=1)
    ray = offset / ranges[:, None]
    limit, seen = math.cos(math.radians(out["angle_degrees"])), set(out["indices"])
    for i in range(0, len(scan), max(1, len(scan) // 400)):
        ahead = ray @ ray[i] >= limit - 1e-12
        if (ranges[i] <= ranges[ahead].min() + out["depth_tolerance"]) != (i in seen):
            return False
    return len(seen) == out["visible"] == len(_again(root, "visible.xyz"))


# --- examples ---
def _sheet(corner, u, v, n):
    import numpy as np
    a, b = (x.ravel()[:, None] for x in np.meshgrid(np.linspace(0, 1, n), np.linspace(0, 1, n)))
    return np.asarray(corner, float) + a * np.asarray(u, float) + b * np.asarray(v, float)


def _box_surface(size, n=12):
    import numpy as np
    x, y, z = size
    faces = [((0, 0, 0), (x, 0, 0), (0, y, 0)), ((0, 0, z), (x, 0, 0), (0, y, 0)),
             ((0, 0, 0), (x, 0, 0), (0, 0, z)), ((0, y, 0), (x, 0, 0), (0, 0, z)),
             ((0, 0, 0), (0, y, 0), (0, 0, z)), ((x, 0, 0), (0, y, 0), (0, 0, z))]
    return np.unique(np.vstack([_sheet(*face, n) for face in faces]), axis=0)


def _write_example(root, points, **settings):
    (root / "scan.xyz").write_text("".join(f"{x} {y} {z}\n" for x, y, z in points), encoding="ascii")
    return {"scan": "scan.xyz", **settings}


def _preview_example(root):
    return _write_example(root, _box_surface((4, 3, 2), 30), coarse=0.5, fine=0.2,
                          corners=[[0, 0, 0], [4, 3, 2]])


def _plane_example(root):
    import numpy as np
    clutter = np.random.default_rng(1).uniform((3, 3, 1), (5, 5, 3), (60, 3))
    return _write_example(root, np.vstack([_sheet((0, 0, 0.75), (1.2, 0, 0), (0, 0.8, 0), 25), clutter]),
                          gravity=[0, 0, -1], units="m")


def _cluster_example(root):
    import numpy as np
    specks = [(5, 5, 5), (-5, 2, 1), (2, -6, 3)]
    return _write_example(root, np.vstack([_box_surface((1, 1, 1), 8), _box_surface((1, 1, 1), 8) + (3, 0, 0), specks]))


def _box_example(root):
    import numpy as np
    c, s = math.cos(0.5), math.sin(0.5)
    return _write_example(root, _box_surface((3, 2, 1)) @ np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]]) + (5, 1, 2))


def _visible_example(root):
    import numpy as np
    front, rear = _sheet((-1, -1, 2), (2, 0, 0), (0, 2, 0), 60), _sheet((-1, -1, 4), (2, 0, 0), (0, 2, 0), 30)
    return _write_example(root, np.vstack([front, rear]), camera=[0, 0, 0])


_BOUND = f"Reads the points of one supplied .xyz, .ply or .obj file, at most {MAX_POINTS} points and 8 MiB, on the CPU."

TOOLS = [
    Tool(646, _preview_run, _preview_example, _preview_check, scope="bounded",
         limits=_BOUND + " Corners are kept only when you mark them.", aliases=("progressive room previews",)),
    Tool(647, _plane_run, _plane_example, _plane_check, scope="bounded",
         limits=_BOUND + " Finds one dominant plane, which can join separate surfaces at the same height. "
         "Horizontal is only claimed with a gravity direction.", aliases=("surface anchor candidates",)),
    Tool(648, _cluster_run, _cluster_example, _cluster_check, scope="bounded",
         limits=_BOUND + " Remove the floor or table points first. Touching props form one group.",
         aliases=("separate prop clusters",)),
    Tool(649, _box_run, _box_example, _box_check, scope="bounded",
         limits=_BOUND + " Sizes are of the scanned points. Round or partly scanned props are flagged incomplete.",
         aliases=("rotated prop dimensions",)),
    Tool(650, _visible_run, _visible_example, _visible_check, scope="bounded",
         limits=_BOUND + " An estimate from points, not surfaces: sparse fronts leak and surfaces seen edge-on "
         "can hide themselves.", aliases=("view dependent visibility",)),
]
