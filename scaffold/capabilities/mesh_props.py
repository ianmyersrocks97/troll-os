"""HIVE-701..705: checks on a digital prop before it is placed.

"mesh" is a supplied OBJ or binary STL. Values are in the mesh's own units;
without "units" they are relative, because no scale is guessed. HIVE-703 also
needs the NetworkX library.
"""
from __future__ import annotations

import math
import struct

from .core import Blocked, Tool
from .geometry_mesh import _read
from .libraries import guarded
from .media_base import checkpoint, number, read_json, target, write_json
from .room_scan import UNITS, units

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
SHAPES = ("sphere", "box", "cylinder")


def _load(root, name):
    try:
        mesh = _read(root, name)
    except (OSError, ValueError, IndexError, struct.error) as exc:
        raise ValueError(f"The mesh file could not be read: {exc}") from None
    checkpoint()
    return mesh


def _solid(root, name):
    mesh = _load(root, name)
    if not mesh.is_volume:
        raise Blocked("This mesh is open or its faces point inconsistently, so volume and balance "
                      "would be meaningless. Close it first.")
    return mesh


def _report(root, name, data):
    write_json(target(root, name), data)
    return {"files": [name]}


# --- 701 bodies ---
def _bodies_run(d, root):
    import numpy as np
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    mesh = _load(root, d.get("mesh"))
    faces = len(mesh.faces)
    _, edge = np.unique(mesh.edges_sorted, axis=0, return_inverse=True)
    edge = edge.reshape(-1)
    size = faces + edge.max() + 1
    graph = coo_matrix((np.ones(len(edge)), (mesh.edges_face, faces + edge)), shape=(size, size))
    labels = connected_components(graph, directed=False)[1][:faces]
    shared = np.bincount(edge)
    bodies = []
    for label in np.unique(labels):
        mine = labels == label
        corners = np.unique(mesh.faces[mine])
        bodies.append({"faces": int(mine.sum()), "vertices": len(corners),
                       "closed": bool((shared[edge[mine[mesh.edges_face]]] == 2).all()),
                       "min": mesh.vertices[corners].min(0).tolist(), "max": mesh.vertices[corners].max(0).tolist()})
        if len(bodies) > 500:
            raise Blocked("More than 500 separate bodies. This mesh looks like loose triangles.")
    bodies.sort(key=lambda b: (-b["faces"], b["min"]))
    return _report(root, "bodies.json", {"units": units(d), "bodies": bodies, "faces": faces})


# --- 702 balance point ---
def _balance_run(d, root):
    mesh = _solid(root, d.get("mesh"))
    return _report(root, "balance-point.json", {
        "units": units(d), "center_of_mass": mesh.center_mass.tolist(), "volume": float(mesh.volume),
        "assumes": "uniform density"})


# --- 703 resting orientations ---
def _fingerprint(points, center):
    """Heights and distances from the upright line through the center: the same for any spin about it."""
    import numpy as np
    offset = points - center
    rows = np.round(np.c_[points[:, 2], np.hypot(offset[:, 0], offset[:, 1])], 5)
    return tuple(map(tuple, rows[np.lexsort(rows.T)].tolist()))


@guarded(703, "mesh")
def _poses_run(d, root):
    import numpy as np
    from trimesh.poses import compute_stable_poses
    given_center = d.get("center_of_mass")
    mesh = _solid(root, d.get("mesh")) if given_center is None else _load(root, d.get("mesh"))
    if given_center is None:
        center = mesh.center_mass
    else:
        if type(given_center) is not list or len(given_center) != 3:
            raise ValueError("A center of mass is three numbers: x, y, z.")
        center = np.array([number(v, -1e7, 1e7) for v in given_center], float)
    if len(mesh.convex_hull.vertices) > 5000:
        raise Blocked("The outer hull has over 5000 corners. Simplify the mesh first.")
    checkpoint()
    transforms, chances = compute_stable_poses(mesh, center_mass=center, sigma=0.0, n_samples=1, threshold=0.0)
    checkpoint()
    size = float(np.ptp(mesh.vertices, axis=0).max())
    found = {}
    for transform, chance in zip(np.asarray(transforms), np.asarray(chances)):
        placed = mesh.convex_hull.vertices @ transform[:3, :3].T + transform[:3, 3]
        seat = transform[:3, :3] @ center + transform[:3, 3]
        # ponytail: mirror-image poses of a lopsided prop share a fingerprint and are merged
        print_ = _fingerprint(placed / size, seat / size)
        if print_ in found:
            found[print_]["chance"] += float(chance)
            found[print_]["equivalent_poses"] += 1
        else:
            found[print_] = {"chance": float(chance), "equivalent_poses": 1, "transform": transform.tolist(),
                             "down": (-transform[2, :3]).tolist(), "center_height": float(seat[2])}
    if not found:
        raise Blocked("No steady resting pose was found for this mesh.")
    return _report(root, "resting-poses.json", {
        "units": units(d), "center_of_mass": center.tolist(),
        "center_assumed": "uniform density" if given_center is None else "as supplied",
        "poses": sorted(found.values(), key=lambda p: (-p["chance"], p["center_height"])),
        "note": "A tipping estimate on a flat virtual surface; friction and knocks are not modelled."})


# --- 704 inertia ---
def _inertia_run(d, root):
    import numpy as np
    mesh = _solid(root, d.get("mesh"))
    if units(d) in UNITS:
        if "density" not in d:
            raise ValueError("Give the density in kg per cubic metre along with the units.")
        scale, density = UNITS[d["units"]], float(number(d["density"], 0.001, 100_000))
        labels = {"mass_unit": "kg", "inertia_unit": "kg m^2"}
    else:
        if "density" in d:
            raise ValueError("A density needs the mesh units (mm, cm, m or in). No scale is guessed.")
        scale = density = 1.0
        labels = {"mass_unit": "relative: volume at density 1", "inertia_unit": "relative: density 1, mesh units^5"}
    tensor = np.asarray(mesh.moment_inertia) * density * scale ** 5
    return _report(root, "inertia.json", {
        "units": units(d), "density": density, "mass": float(mesh.volume) * density * scale ** 3, **labels,
        "about": "center of mass, in the mesh's own axes", "tensor": tensor.tolist(),
        "principal_moments": np.linalg.eigvalsh(tensor).tolist()})


# --- 705 collision proxy ---
def _basis(axis):
    import numpy as np
    axis = axis / np.linalg.norm(axis)
    u = np.cross(axis, (1, 0, 0) if abs(axis[0]) < 0.9 else (0, 1, 0))
    u /= np.linalg.norm(u)
    return u, np.cross(axis, u), axis


def _proxy_run(d, root):
    import numpy as np
    from trimesh.bounds import oriented_bounds
    from trimesh.nsphere import minimum_nsphere
    allowed = d.get("allowed", list(SHAPES))
    if type(allowed) is not list or not allowed or any(s not in SHAPES for s in allowed):
        raise ValueError("Allowed shapes are a list from sphere, box and cylinder.")
    mesh = _solid(root, d.get("mesh"))
    points = np.asarray(mesh.convex_hull.vertices, float)
    if len(points) > 5000:
        raise Blocked("The outer hull has over 5000 corners. Simplify the mesh first.")
    center = np.asarray(minimum_nsphere(points)[0], float)
    radius = float(np.linalg.norm(points - center, axis=1).max())
    shapes = {"sphere": {"center": center.tolist(), "radius": radius, "volume": 4 / 3 * math.pi * radius ** 3}}
    transform = np.asarray(oriented_bounds(points)[0])
    axes = transform[:3, :3]
    local = points @ axes.T
    low, high = local.min(0), local.max(0)
    shapes["box"] = {"center": ((low + high) / 2 @ axes).tolist(), "axes": axes.tolist(),
                     "size": (high - low).tolist(), "volume": float(np.prod(high - low))}
    best = None
    # ponytail: tries the box and principal axes only, not every direction
    for axis in (*axes, *np.asarray(mesh.principal_inertia_vectors)):
        checkpoint()
        u, v, w = _basis(axis)
        flat, along = points @ np.array([u, v]).T, points @ w
        middle = np.asarray(minimum_nsphere(flat)[0], float)
        r = float(np.linalg.norm(flat - middle, axis=1).max())
        height = float(np.ptp(along))
        volume = math.pi * r * r * height
        if best is None or volume < best["volume"]:
            mid = middle[0] * u + middle[1] * v + (along.max() + along.min()) / 2 * w
            best = {"center": mid.tolist(), "axis": w.tolist(), "radius": r, "height": height, "volume": volume}
    shapes["cylinder"] = best
    for shape in shapes.values():
        shape["overhead"] = shape["volume"] / float(mesh.volume) - 1
    return _report(root, "collision-proxy.json", {
        "units": units(d), "mesh_volume": float(mesh.volume), "shapes": shapes, "allowed": allowed,
        "recommended": min(allowed, key=lambda s: shapes[s]["volume"])})


# --- independent checks: their own mesh reader, union-find and tetrahedron sums ---
def _triangles(root, name):
    import numpy as np
    path = root / name
    if path.suffix.lower() == ".stl":
        raw = path.read_bytes()
        return np.array([struct.unpack_from("<9f", raw, 96 + 50 * i)
                         for i in range(struct.unpack_from("<I", raw, 80)[0])], float).reshape(-1, 3, 3)
    points, faces = [], []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        parts = line.split("#")[0].split()
        if parts[:1] == ["v"]:
            points.append([float(x) for x in parts[1:]])
        elif parts[:1] == ["f"]:
            corners = [points[int(x.split("/")[0]) - 1] for x in parts[1:]]
            faces.extend([corners[0], corners[i], corners[i + 1]] for i in range(1, len(corners) - 1))
    return np.array(faces, float)


def _bodies_check(d, result, root):
    out = read_json(root / "bodies.json")
    faces = _triangles(root, d["mesh"])
    parent, owner = list(range(len(faces))), {}

    def find(i):
        while parent[i] != i:
            parent[i] = i = parent[parent[i]]
        return i

    for i, face in enumerate(faces):
        a, b, c = (tuple(p.round(8).tolist()) for p in face)
        for edge in ((a, b), (b, c), (c, a)):
            key = tuple(sorted(edge))
            if key in owner:
                parent[find(i)] = find(owner[key])
            owner.setdefault(key, i)
    sizes = {}
    for i in range(len(faces)):
        sizes[find(i)] = sizes.get(find(i), 0) + 1
    return out["faces"] == len(faces) and [b["faces"] for b in out["bodies"]] == sorted(sizes.values(), reverse=True)


def _integrals(faces):
    """Volume, center and second-moment matrix from signed tetrahedra about the box middle."""
    import numpy as np
    origin = (faces.reshape(-1, 3).max(0) + faces.reshape(-1, 3).min(0)) / 2
    volume, first, second = 0.0, np.zeros(3), np.zeros((3, 3))
    for face in faces - origin:
        det = float(np.linalg.det(face))
        total = face.sum(0)
        volume += det / 6
        first += det / 24 * total
        second += det / 120 * (face.T @ face + np.outer(total, total))
    center = first / volume
    second -= volume * np.outer(center, center)
    return volume, center + origin, np.trace(second) * np.eye(3) - second


def _balance_check(d, result, root):
    import numpy as np
    out = read_json(root / "balance-point.json")
    faces = _triangles(root, d["mesh"])
    volume, center, _ = _integrals(faces)
    size = float(np.ptp(faces.reshape(-1, 3), axis=0).max())
    return bool(math.isclose(out["volume"], volume, rel_tol=1e-6)
                and np.allclose(out["center_of_mass"], center, atol=size * 1e-6))


def _hull2d(points):
    """Corners of the outline around flat points, counter-clockwise."""
    def half(rows):
        out = []
        for p in rows:
            while len(out) > 1 and ((out[-1][0] - out[-2][0]) * (p[1] - out[-2][1])
                                    <= (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])):
                out.pop()
            out.append(p)
        return out[:-1]

    ordered = sorted(map(tuple, points.tolist()))
    return half(ordered) + half(ordered[::-1])


def _poses_check(d, result, root):
    """Each pose touches the table and holds its center of mass above what touches."""
    import numpy as np
    out = read_json(root / "resting-poses.json")
    faces = _triangles(root, d["mesh"])
    points = faces.reshape(-1, 3)
    center = np.array(d["center_of_mass"], float) if "center_of_mass" in d else _integrals(faces)[1]
    size = float(np.ptp(points, axis=0).max())
    if not np.allclose(out["center_of_mass"], center, atol=size * 1e-6) or not out["poses"]:
        return False
    seen = set()
    for pose in out["poses"]:
        transform = np.array(pose["transform"])
        turn = transform[:3, :3]
        placed = points @ turn.T + transform[:3, 3]
        seat = turn @ center + transform[:3, 3]
        if (not np.allclose(turn @ turn.T, np.eye(3), atol=1e-6) or np.linalg.det(turn) < 0
                or abs(placed[:, 2].min()) > size * 1e-5
                or not np.allclose(pose["down"], -turn[2], atol=1e-9)
                or abs(seat[2] - pose["center_height"]) > size * 1e-6):
            return False
        foot = _hull2d(np.round(placed[placed[:, 2] < size * 1e-5][:, :2] / size, 7))
        if len(foot) < 3:
            return False
        spot = seat[:2] / size
        for (ax, ay), (bx, by) in zip(foot, foot[1:] + foot[:1]):
            if (bx - ax) * (spot[1] - ay) - (by - ay) * (spot[0] - ax) < -1e-5:
                return False
        seen.add(_fingerprint(np.unique(np.round(placed / size, 7), axis=0), seat / size))
    return (len(seen) == len(out["poses"]) and all(p["chance"] >= 0 for p in out["poses"])
            and sum(p["chance"] for p in out["poses"]) <= 1 + 1e-6)


def _inertia_check(d, result, root):
    import numpy as np
    out = read_json(root / "inertia.json")
    volume, _, tensor = _integrals(_triangles(root, d["mesh"]))
    scale = {None: 1.0, "mm": 1e-3, "cm": 1e-2, "m": 1.0, "in": 0.0254}[d.get("units")]
    density = d.get("density", 1.0)
    want = tensor * density * scale ** 5
    reach = float(np.abs(want).max()) * 1e-6
    return bool(math.isclose(out["mass"], volume * density * scale ** 3, rel_tol=1e-6)
                and np.allclose(out["tensor"], want, rtol=0, atol=reach)
                and np.allclose(sorted(out["principal_moments"]), np.linalg.eigvalsh(want), rtol=0, atol=reach))


def _proxy_check(d, result, root):
    """Every corner lies inside every proxy, and the volumes and choice follow from the shapes."""
    import numpy as np
    out = read_json(root / "collision-proxy.json")
    faces = _triangles(root, d["mesh"])
    points, volume = faces.reshape(-1, 3), _integrals(faces)[0]
    slack = float(np.ptp(points, axis=0).max()) * 1e-6
    ball, box, can = (out["shapes"][s] for s in SHAPES)
    if np.linalg.norm(points - ball["center"], axis=1).max() > ball["radius"] + slack:
        return False
    if (np.abs((points - box["center"]) @ np.array(box["axes"]).T) > np.array(box["size"]) / 2 + slack).any():
        return False
    offset, axis = points - can["center"], np.array(can["axis"])
    along = offset @ axis
    if (np.abs(along).max() > can["height"] / 2 + slack
            or np.linalg.norm(offset - np.outer(along, axis), axis=1).max() > can["radius"] + slack):
        return False
    wanted = (4 / 3 * math.pi * ball["radius"] ** 3, math.prod(box["size"]),
              math.pi * can["radius"] ** 2 * can["height"])
    for shape, value in zip((ball, box, can), wanted):
        if not (math.isclose(shape["volume"], value, rel_tol=1e-6)
                and math.isclose(shape["overhead"], value / volume - 1, abs_tol=1e-5)):
            return False
    allowed = d.get("allowed", list(SHAPES))
    return out["recommended"] in allowed and all(
        out["shapes"][out["recommended"]]["volume"] <= out["shapes"][s]["volume"] for s in allowed)


# --- examples ---
def _write_obj(root, *meshes):
    lines, base = [], 1
    for mesh in meshes:
        lines += [f"v {x:.10g} {y:.10g} {z:.10g}\n" for x, y, z in mesh.vertices]
        lines += [f"f {a + base} {b + base} {c + base}\n" for a, b, c in mesh.faces]
        base += len(mesh.vertices)
    (root / "prop.obj").write_text("".join(lines), encoding="ascii")
    return "prop.obj"


def _cube(at=(0, 0, 0), size=(2, 2, 2)):
    import trimesh
    mesh = trimesh.creation.box(extents=size)
    mesh.apply_translation(at)
    return mesh


def _bodies_example(root):
    import trimesh
    loose = trimesh.Trimesh([[9, 0, 0], [10, 0, 0], [9, 1, 0]], [[0, 1, 2]], process=False)
    return {"mesh": _write_obj(root, _cube(), _cube((5, 0, 0)), loose)}


def _balance_example(root):
    return {"mesh": _write_obj(root, _cube((3, 4, 5)))}


def _poses_example(root):
    return {"mesh": _write_obj(root, _cube(size=(1, 2, 3)))}


def _inertia_example(root):
    return {"mesh": _write_obj(root, _cube(size=(1, 1, 1))), "units": "m", "density": 1000}


def _proxy_example(root):
    import trimesh
    return {"mesh": _write_obj(root, trimesh.creation.cylinder(radius=1, height=4, sections=32))}


_BOUND = "Reads one OBJ or binary STL of at most 100,000 triangles and 8 MiB attached, on the CPU."

TOOLS = [
    Tool(701, _bodies_run, _bodies_example, _bodies_check, scope="bounded",
         limits=_BOUND + " Bodies are faces joined by edges; touching at one corner does not join them.",
         aliases=("detached body inventory",)),
    Tool(702, _balance_run, _balance_example, _balance_check, scope="bounded",
         limits=_BOUND + " Closed meshes only, uniform density; overlapping bodies count twice and inward "
         "facing ones count as cavities.", aliases=("virtual balance point",)),
    Tool(703, _poses_run, _poses_example, _poses_check, scope="bounded",
         limits=_BOUND + " The mesh must be closed unless a center of mass is supplied. Poses come from the "
         "outer hull on a flat surface; no friction or knocks.",
         aliases=("resting orientation shortlist",)),
    Tool(704, _inertia_run, _inertia_example, _inertia_check, scope="bounded",
         limits=_BOUND + " Closed meshes only, one uniform density. A digital estimate, not a physical rating.",
         aliases=("rotation resistance estimate",)),
    Tool(705, _proxy_run, _proxy_example, _proxy_check, scope="bounded",
         limits=_BOUND + " Closed meshes only. Encloses the corners; box and cylinder are tight but not proven "
         "the smallest possible.", aliases=("collision proxy recommendation",)),
]
