"""In-memory HIVE-261 experiment. Only the private test launcher selects an engine."""
import hashlib
import json
import math
import struct
from collections import Counter

HEADER = b"HIVE-261".ljust(80, b"\0")
MAX_POINTS, MAX_FACES = 128, 256
MAX_STL = 84 + 50 * MAX_FACES


def check(ok):
    if not ok:
        raise ValueError("invalid geometry trial")


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def _extrude(ring, lo, hi):
    n = len(ring)
    points = tuple((x, y, z) for z in (lo, hi) for x, y in ring)
    bottom = [(0, i + 1, i) for i in range(1, n - 1)]
    top = [(n, n + i, n + i + 1) for i in range(1, n - 1)]
    sides = []
    for i in range(n):
        j = (i + 1) % n
        sides.extend(((i, j, n + j), (i, n + j, n + i)))
    return points, tuple(bottom + top + sides)


# CCW simple convex rings. The last one uses 60 unit-width strips under a chord.
SOLIDS = (
    _extrude(((-4, 3), (1, 3), (1, 10), (-4, 10)), -3, 1),
    _extrude(((-9, -5), (4, -5), (1, -1), (-9, -1), (-11, -2)), -6, 11),
    _extrude(tuple((x, x*x - 600) for x in range(-30, 31)), -2, 3),
)


def validate(mesh):
    check(type(mesh) is tuple and len(mesh) == 2)
    points, faces = mesh
    check(type(points) is type(faces) is tuple and 4 <= len(points) <= MAX_POINTS
          and 4 <= len(faces) <= MAX_FACES)
    for rows, low, high in ((points, -1024, 1024), (faces, 0, len(points) - 1)):
        check(all(type(r) is tuple and len(r) == 3 and
                  all(type(x) is int and low <= x <= high for x in r) for r in rows))
    check(len(set(points)) == len(points) and all(len(set(f)) == 3 for f in faces))
    check(mesh in SOLIDS)


def _scalar(points, faces):
    low = tuple(map(min, zip(*points)))
    high = tuple(map(max, zip(*points)))
    edges = Counter()
    volume6 = 0
    out = bytearray(HEADER + struct.pack("<I", len(faces)))
    for i, j, k in faces:
        edges.update(((i, j), (j, k), (k, i)))
        a, b, c = points[i], points[j], points[k]
        x, y, z = (u - v for u, v in zip(b, a))
        s, t, u = (p - q for p, q in zip(c, a))
        normal = (y*u - z*t, z*s - x*u, x*t - y*s)
        length = math.sqrt(sum(v*v for v in normal))
        check(length > 0)
        volume6 += sum(v*w for v, w in zip(a, normal))
        out.extend(struct.pack("<12fH", *(v / length for v in normal), *a, *b, *c, 0))
    check(volume6 > 0 and all(edges[i, j] == edges[j, i] == 1 for i, j in edges))
    return bytes(out), (low, high, volume6)


def _vector(points, faces, np):
    p, f = (np.asarray(rows, dtype=np.int64) for rows in (points, faces))
    # Unique directed edge codes and the exact same multiset reversed.
    nxt = f[:, [1, 2, 0]]
    edges = np.sort((f * len(p) + nxt).ravel())
    check(np.all(np.diff(edges) > 0) and np.array_equal(edges, np.sort((nxt * len(p) + f).ravel())))
    triangles = p[f]
    a, b, c = triangles.transpose(1, 0, 2)
    normals = np.cross(b - a, c - a)
    volume6 = int(np.sum(a * normals))
    lengths = np.sqrt(np.sum(normals * normals, axis=1))
    check(volume6 > 0 and np.all(lengths > 0))
    records = np.zeros(len(f), dtype=[("normal", "<f4", 3), ("vertices", "<f4", (3, 3)), ("attr", "<u2")])
    records["normal"] = normals / lengths[:, None]
    records["vertices"] = triangles
    data = HEADER + len(f).to_bytes(4, "little") + records.tobytes()
    return data, (tuple(p.min(axis=0).tolist()), tuple(p.max(axis=0).tolist()), volume6)


# Bound only inside the isolated child after RECORD and origin verification.
_numpy = None


def convert(mesh, arm):
    validate(mesh)
    check(type(arm) is str and arm in ("scalar", "numpy"))
    if arm == "scalar":
        return _scalar(*mesh)
    check(_numpy is not None)
    return _vector(*mesh, _numpy)


def inspect(mesh, raw):
    """Decode independently. Use projected minors and oriented XY prism volumes."""
    validate(mesh)
    points, faces = mesh
    check(type(raw) is bytes and len(raw) == 84 + 50 * len(faces) <= MAX_STL)
    check(raw[:80] == HEADER and int.from_bytes(raw[80:84], "little") == len(faces))
    indices = {p: i for i, p in enumerate(points)}
    sums = tuple(map(sum, zip(*points)))
    decoded, incidence = [], Counter()
    volume6 = 0
    for offset in range(84, len(raw), 50):
        check(raw[offset + 48:offset + 50] == b"\0\0")
        corners = []
        for start in range(offset + 12, offset + 48, 12):
            point = struct.unpack_from("<fff", raw, start)
            check(point in indices and all(v != 0 or math.copysign(1, v) > 0 for v in point))
            corners.append(indices[point])
        i, j, k = corners
        a, b, c = points[i], points[j], points[k]

        def minor(r, s):
            return a[r]*(b[s]-c[s]) + b[r]*(c[s]-a[s]) + c[r]*(a[s]-b[s])

        axis = minor(1, 2), minor(2, 0), minor(0, 1)
        # Strictly outward from the interior mean, excluding flat triangles.
        check(sum(v * (len(points)*x - total) for v, x, total in zip(axis, a, sums)) > 0)
        for h, v in enumerate(axis):
            pos = offset + 4*h
            check(raw[pos:pos+4] == struct.pack("<f", v / math.hypot(*axis)))
        volume6 += axis[2] * (a[2] + b[2] + c[2])
        decoded.append((i, j, k))
        incidence.update(((i, j), (j, k), (k, i)))
    used = {points[i] for tri in decoded for i in tri}
    low, high = tuple(map(min, zip(*used))), tuple(map(max, zip(*used)))
    sealed = all(incidence[i, j] == incidence[j, i] == 1 for i, j in incidence)
    return (low, high, volume6), tuple(decoded), sealed


def verify(mesh, output, target):
    check(type(output) is tuple and len(output) == 2)
    raw, claimed = output
    for result in claimed, target:
        check(type(result) is tuple and len(result) == 3 and type(result[2]) is int
              and all(type(p) is tuple and len(p) == 3 and all(type(x) is int for x in p)
                      for p in result[:2]))
    measured, ordered, sealed = inspect(mesh, raw)
    check(sealed and ordered == mesh[1] and measured == claimed == target)
    return sha(raw)
