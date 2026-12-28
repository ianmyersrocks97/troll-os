"""HIVE-696..700: flat regions for maps and menus, with Shapely on the CPU.

Coordinates are the ones supplied; without "units" they are relative. Nothing is
snapped, and every result is a new file for review.
"""
from __future__ import annotations

from collections import Counter
import math

from .core import Blocked, Tool
from .libraries import guarded
from .media_base import checkpoint
from .planning import amount, given
from .productivity_base import load, report, require
from .room_scan import units

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
LIMIT = 1e7
MAX_POINTS = 2000


def _point(value):
    require(type(value) is list and len(value) == 2, "A point is a list of two numbers: x, y.")
    return (float(amount(value[0], -LIMIT, LIMIT)), float(amount(value[1], -LIMIT, LIMIT)))


def _ring(value):
    require(type(value) is list and 3 <= len(value) <= MAX_POINTS + 1, f"An outline has 3 to {MAX_POINTS} points.")
    points = [_point(p) for p in value]
    if points[0] == points[-1]:
        points = points[:-1]
    require(len(set(points)) >= 3, "An outline needs at least three different points.")
    return points


def _polygon(value, holes=()):
    from shapely.geometry import Polygon
    from shapely.validation import explain_validity
    shape = Polygon(_ring(value), [_ring(h) for h in holes])
    require(shape.is_valid and shape.area > 0, f"The outline is not a valid area: {explain_validity(shape)}. "
            "HIVE-700 previews a repair.")
    return shape


def _parts(shape, kind):
    """Every part of one geometry type, however deeply Shapely grouped them."""
    if shape.geom_type == kind:
        return [] if shape.is_empty else [shape]
    return [p for g in getattr(shape, "geoms", ()) for p in _parts(g, kind)]


def _rings(shape):
    return {"ring": [list(p) for p in shape.exterior.coords][:-1],
            "holes": [[list(p) for p in h.coords][:-1] for h in shape.interiors], "area": shape.area}


def _lines(shapes):
    return [[list(p) for p in line.coords] for line in shapes]


# 696 nearest anchor --------------------------------------------------------
@guarded(696, "anchors or boundary")
def _territory_run(data, root):
    from shapely.geometry import Polygon
    d = given(root, data)
    boundary = _polygon(d.get("boundary"))
    rows = d.get("anchors")
    require(type(rows) is list and 2 <= len(rows) <= 100, "Give 2 to 100 anchors.")
    require(all(type(r) is dict and {"id", "at"} <= set(r) and isinstance(r["id"], str) and 0 < len(r["id"]) <= 40
                for r in rows), "Each anchor has an id and a point called at.")
    anchors = {r["id"]: _point(r["at"]) for r in rows}
    require(len(anchors) == len(rows) == len(set(anchors.values())), "Anchor ids and places must all differ.")
    low_x, low_y, high_x, high_y = boundary.bounds
    territories = []
    for name, (x, y) in anchors.items():
        cell = boundary
        for other, (ox, oy) in anchors.items():
            if other == name:
                continue
            checkpoint()
            gap = math.hypot(ox - x, oy - y)
            nx, ny = (ox - x) / gap, (oy - y) / gap
            mx, my = (x + ox) / 2, (y + oy) / 2
            far = 10 * (high_x - low_x + high_y - low_y + gap + abs(mx - low_x) + abs(my - low_y))
            # the half of the plane nearer this anchor than the other
            half = Polygon([(mx - ny * far, my + nx * far), (mx + ny * far, my - nx * far),
                            (mx + ny * far - nx * far, my - nx * far - ny * far),
                            (mx - ny * far - nx * far, my + nx * far - ny * far)])
            cell = cell.intersection(half)
        parts = [p for p in _parts(cell, "Polygon") if p.area > boundary.area * 1e-9]
        territories.append({"id": name, "at": [x, y], "area": sum(p.area for p in parts),
                            "parts": [_rings(p) for p in parts]})
    return {"files": [report(root, "territories", {
        "units": units(d), "boundary_area": boundary.area, "territories": territories,
        "tie_rule": "A point equally near two anchors belongs to the one whose id sorts first.",
        "note": "Nearness is in a straight line and ignores walls."})]}


# 697 label point -----------------------------------------------------------
@guarded(697, "room outline")
def _label_run(data, root):
    from shapely.geometry import box
    from shapely.ops import polylabel
    d = given(root, data)
    room = _polygon(d.get("outline"), d.get("holes", []))
    low_x, low_y, high_x, high_y = room.bounds
    spot = polylabel(room, tolerance=max(high_x - low_x, high_y - low_y) / 1000)
    out = {"units": units(d), "point": [spot.x, spot.y], "clearance": spot.distance(room.boundary)}
    text = d.get("text")
    if text is not None:
        require(type(text) is dict and {"width", "height"} <= set(text), "A text box has a width and a height.")
        w, h = amount(text["width"], 1e-9, LIMIT), amount(text["height"], 1e-9, LIMIT)
        label = box(spot.x - w / 2, spot.y - h / 2, spot.x + w / 2, spot.y + h / 2)
        outside = label.difference(room).area
        out.update(text={"width": w, "height": h}, text_fits=outside <= label.area * 1e-9,
                   text_overflow_area=outside)
    return {"files": [report(root, "label-point", out)]}


# 698 broken boundaries -----------------------------------------------------
def _segments(d):
    rows = d.get("segments")
    require(type(rows) is list and 0 < len(rows) <= 500, "Give 1 to 500 wall segments.")
    require(all(type(r) is list and len(r) == 2 for r in rows), "Each wall segment is two points.")
    out = [(_point(a), _point(b)) for a, b in rows]
    require(all(a != b for a, b in out), "A wall segment needs two different ends.")
    return out


@guarded(698, "wall segments")
def _walls_run(data, root):
    from shapely.geometry import LineString
    from shapely.ops import polygonize_full, unary_union
    d = given(root, data)
    walls = _segments(d)
    noded = unary_union([LineString(w) for w in walls])
    checkpoint()
    regions, cuts, dangles, invalid = polygonize_full(noded)
    dangling = _parts(dangles, "LineString")
    degree = Counter(tuple(end) for line in _parts(noded, "LineString")
                     for end in (line.coords[0], line.coords[-1]))
    return {"files": [report(root, "boundaries", {
        "units": units(d), "walls": len(walls),
        "regions": sorted((_rings(p) for p in _parts(regions, "Polygon")), key=lambda r: (-r["area"], r["ring"])),
        "dangling": _lines(dangling), "cut_edges": _lines(_parts(cuts, "LineString")),
        "invalid_rings": _lines(_parts(invalid, "LineString")),
        "loose_ends": sorted(list(point) for point, count in degree.items() if count == 1),
        "note": "Walls join only where their coordinates meet exactly; small gaps are reported as loose ends."})]}


# 699 shared-edge simplification --------------------------------------------
@guarded(699, "map regions")
def _simplify_run(data, root):
    from shapely.ops import linemerge, polygonize, unary_union
    d = given(root, data)
    require("tolerance" in d, "Give the tolerance in the map's own units. It is not guessed.")
    tolerance = amount(d["tolerance"], 1e-9, LIMIT)
    rows = d.get("regions")
    require(type(rows) is list and 0 < len(rows) <= 200, "Give 1 to 200 regions.")
    require(all(type(r) is dict and {"id", "ring"} <= set(r) and isinstance(r["id"], str) for r in rows)
            and len({r["id"] for r in rows}) == len(rows), "Each region has its own id and a ring.")
    shapes = [_polygon(r["ring"]) for r in rows]
    require(sum(len(s.exterior.coords) for s in shapes) <= 4 * MAX_POINTS, "The map has too many points.")
    total = sum(s.area for s in shapes)
    require(abs(unary_union(shapes).area - total) <= total * 1e-9, "The regions overlap each other.")
    edges = unary_union([s.exterior for s in shapes])
    arcs = edges if edges.geom_type == "LineString" else linemerge(edges)
    # each shared arc is simplified once, so both neighbours keep the same border
    simpler = [arc.simplify(tolerance, preserve_topology=True) for arc in _parts(arcs, "LineString")]
    checkpoint()
    made = list(polygonize(unary_union(simpler)))
    refused = "That tolerance would break the map. Use a smaller one."
    result, used = [], set()
    for row, shape in zip(rows, shapes):
        overlap = [piece.intersection(shape).area for piece in made]
        best = max(range(len(made)), key=overlap.__getitem__, default=None)
        if best is None or best in used or overlap[best] < shape.area / 2:
            raise Blocked(refused)
        used.add(best)
        piece = made[best]
        if piece.interiors:
            raise Blocked("A region with a hole or a region inside another is not supported.")
        result.append({"id": row["id"], "ring": _rings(piece)["ring"], "area": piece.area,
                       "area_change": piece.area - shape.area, "points_before": len(shape.exterior.coords) - 1,
                       "points_after": len(piece.exterior.coords) - 1,
                       "max_shift": shape.exterior.hausdorff_distance(piece.exterior)})
    area = sum(r["area"] for r in result)
    if abs(unary_union([made[i] for i in used]).area - area) > area * 1e-9:
        raise Blocked(refused)
    return {"files": [report(root, "simplified-map", {
        "units": units(d), "tolerance": tolerance, "regions": result,
        "points_before": sum(r["points_before"] for r in result),
        "points_after": sum(r["points_after"] for r in result)})]}


# 700 outline repair --------------------------------------------------------
@guarded(700, "outline")
def _repair_run(data, root):
    from shapely.geometry import Polygon
    from shapely.validation import explain_validity, make_valid
    d = given(root, data)
    drawn = Polygon(_ring(d.get("outline")))
    fixed = drawn if drawn.is_valid else make_valid(drawn)
    areas = [p for p in _parts(fixed, "Polygon") if p.area > 0]
    lines = _parts(fixed, "LineString") + _parts(fixed, "LinearRing")
    points = _parts(fixed, "Point")
    return {"files": [report(root, "outline-repair", {
        "units": units(d), "was_valid": drawn.is_valid, "problem": None if drawn.is_valid else explain_validity(drawn),
        "polygons": [_rings(p) for p in areas], "collapsed_lines": _lines(lines),
        "collapsed_points": [[p.x, p.y] for p in points],
        "parts_before": 1, "parts_after": len(areas) + len(lines) + len(points),
        "area_after": sum(p.area for p in areas),
        "needs_review": len(areas) != 1 or bool(lines or points or any(p.interiors for p in areas)),
        "note": "A candidate only. The original outline was not changed."})]}


# --- independent checks: plain arithmetic, never Shapely ----------------------
def _edges(ring):
    return [(tuple(ring[i]), tuple(ring[(i + 1) % len(ring)])) for i in range(len(ring))]


def _area(ring):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in _edges(ring))) / 2


def _near(point, a, b):
    """Distance from a point to one segment."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    along = ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / (dx * dx + dy * dy or 1)
    along = min(1.0, max(0.0, along))
    return math.hypot(point[0] - a[0] - along * dx, point[1] - a[1] - along * dy)


def _inside(point, rings):
    """Even-odd rule over the outline and its holes."""
    x, y = point
    inside = False
    for ring in rings:
        for (ax, ay), (bx, by) in _edges(ring):
            if (ay > y) != (by > y) and x < ax + (y - ay) / (by - ay) * (bx - ax):
                inside = not inside
    return inside


def _grid(ring, steps=40):
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    return [(min(xs) + (i + 0.4871) / steps * (max(xs) - min(xs)), min(ys) + (j + 0.5129) / steps * (max(ys) - min(ys)))
            for i in range(steps) for j in range(steps)]


def _cross(a, b, c, d):
    """True when two segments cross strictly inside both."""
    def turn(p, q, r):
        value = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return 0 if abs(value) <= 1e-9 * (1 + math.dist(p, q) * math.dist(p, r)) else (1 if value > 0 else -1)
    return turn(a, b, c) * turn(a, b, d) < 0 and turn(c, d, a) * turn(c, d, b) < 0


def _territory_check(data, result, root):
    d, out = given(root, data), load(root, "territories.json")
    boundary = _ring_of(d["boundary"])
    anchors = {r["id"]: r["at"] for r in d["anchors"]}
    cells = {t["id"]: t for t in out["territories"]}
    if set(cells) != set(anchors):
        return False
    for cell in cells.values():
        if abs(sum(_area(p["ring"]) for p in cell["parts"]) - cell["area"]) > _area(boundary) * 1e-6:
            return False
    if abs(sum(c["area"] for c in cells.values()) - _area(boundary)) > _area(boundary) * 1e-6:
        return False
    slack = max(math.dist(a, b) for a, b in _edges(boundary)) * 1e-6
    for point in _grid(boundary):
        if not _inside(point, [boundary]):
            continue
        order = sorted((math.dist(point, at), name) for name, at in anchors.items())
        if order[1][0] - order[0][0] <= slack:
            continue
        holding = [n for n, c in cells.items() if any(_inside(point, [p["ring"]]) for p in c["parts"])]
        if holding != [order[0][1]]:
            return False
    return True


def _ring_of(ring):
    return ring[:-1] if ring[0] == ring[-1] else ring


def _label_check(data, result, root):
    d, out = given(root, data), load(root, "label-point.json")
    rings = [_ring_of(d["outline"]), *map(_ring_of, d.get("holes", []))]
    walls = [e for ring in rings for e in _edges(ring)]

    def clearance(point):
        return min(_near(point, a, b) for a, b in walls)

    spot, size = out["point"], max(math.dist(a, b) for a, b in walls)
    if not _inside(spot, rings) or abs(clearance(spot) - out["clearance"]) > size * 1e-6:
        return False
    # no sampled point sits clearly deeper inside the room
    if any(_inside(p, rings) and clearance(p) > out["clearance"] + size * 0.01 for p in _grid(rings[0])):
        return False
    if "text" not in d:
        return "text_fits" not in out
    w, h = d["text"]["width"] / 2 * (1 - 1e-7), d["text"]["height"] / 2 * (1 - 1e-7)
    corners = [(spot[0] - w, spot[1] - h), (spot[0] + w, spot[1] - h),
               (spot[0] + w, spot[1] + h), (spot[0] - w, spot[1] + h)]
    fits = (all(_inside(c, rings) for c in corners)
            and not any(_cross(a, b, c, e) for a, b in _edges(corners) for c, e in walls)
            and not any(abs(p[0] - spot[0]) < w and abs(p[1] - spot[1]) < h for ring in rings for p in ring))
    return out["text_fits"] == fits


def _noded(walls):
    """Split every wall where another meets or crosses it."""
    cuts = [{0.0, 1.0} for _ in walls]
    for i, (a, b) in enumerate(walls):
        dx, dy = b[0] - a[0], b[1] - a[1]
        for j, (c, e) in enumerate(walls):
            if i == j:
                continue
            for p in (c, e):
                if _near(p, a, b) <= 1e-9:
                    cuts[i].add(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy))
            if _cross(a, b, c, e):
                ex, ey = e[0] - c[0], e[1] - c[1]
                cuts[i].add(((c[0] - a[0]) * ey - (c[1] - a[1]) * ex) / (dx * ey - dy * ex))
    edges = set()
    for (a, b), places in zip(walls, cuts):
        points = [(round(a[0] + t * (b[0] - a[0]), 7), round(a[1] + t * (b[1] - a[1]), 7)) for t in sorted(places)]
        edges |= {tuple(sorted(pair)) for pair in zip(points, points[1:]) if pair[0] != pair[1]}
    return edges


def _bounded_regions(edges):
    """Faces of a flat drawing: edges - points + separate pieces."""
    parent = {}

    def find(p):
        while parent.setdefault(p, p) != p:
            parent[p] = p = parent[parent[p]]
        return p

    for a, b in edges:
        parent[find(a)] = find(b)
    return len(edges) - len(parent) + len({find(p) for p in list(parent)})


def _length(lines):
    return sum(math.dist(a, b) for line in lines for a, b in zip(line, line[1:]))


def _walls_check(data, result, root):
    d, out = given(root, data), load(root, "boundaries.json")
    edges = _noded(_segments(d))
    remaining = set(edges)
    while True:  # peel off everything that ends in nothing: the dangling walls
        ends = Counter(p for edge in remaining for p in edge)
        loose = {edge for edge in remaining if ends[edge[0]] == 1 or ends[edge[1]] == 1}
        if not loose:
            break
        remaining -= loose
    # a cut edge is one whose removal loses no region
    cut = {edge for edge in remaining if _bounded_regions(remaining - {edge}) == _bounded_regions(remaining)}
    ends = Counter(p for edge in edges for p in edge)
    scale = 1 + _length(edges)
    return (len(out["regions"]) == _bounded_regions(remaining - cut)
            and abs(_length(out["dangling"]) - _length(edges - remaining)) <= scale * 1e-6
            and abs(_length(out["cut_edges"]) - _length(cut)) <= scale * 1e-6
            and len(out["loose_ends"]) == sum(1 for count in ends.values() if count == 1))


def _simplify_check(data, result, root):
    d, out = given(root, data), load(root, "simplified-map.json")
    before = {r["id"]: _ring_of(r["ring"]) for r in d["regions"]}
    after = {r["id"]: r["ring"] for r in out["regions"]}
    if set(before) != set(after):
        return False
    old_points = {(float(p[0]), float(p[1])) for ring in before.values() for p in ring}
    used = Counter()
    for name, ring in after.items():
        if len(ring) > len(before[name]) + len(old_points) or not all(tuple(p) in old_points for p in ring):
            return False
        used.update(tuple(sorted(edge)) for edge in _edges(ring))
        if any(min(_near(p, a, b) for a, b in _edges(ring)) > d["tolerance"] * (1 + 1e-9) for p in before[name]):
            return False
    edges = list(used)
    if max(used.values()) > 2 or any(_cross(*e, *f) for i, e in enumerate(edges) for f in edges[i + 1:]):
        return False
    # regions that shared a border still share one, and none covers another
    shared = {}
    for label, rings in (("before", before), ("after", after)):
        sets = {n: _noded(_edges([tuple(map(float, p)) for p in r])) for n, r in rings.items()}
        shared[label] = {(a, b) for a in sets for b in sets if a < b and sets[a] & sets[b]}
    if shared["before"] - shared["after"]:
        return False
    for point in _grid([p for ring in after.values() for p in ring]):
        if sum(_inside(point, [ring]) for ring in after.values()) > 1:
            return False
    return out["points_after"] == sum(map(len, after.values()))


def _repair_check(data, result, root):
    """The candidate covers what the even-odd rule covers, using only the drawn lines."""
    d, out = given(root, data), load(root, "outline-repair.json")
    drawn = _ring_of(d["outline"])
    rings = [r for p in out["polygons"] for r in (p["ring"], *p["holes"])]
    slack = max(math.dist(a, b) for a, b in _edges(drawn)) * 1e-6 + 1e-9
    for ring in rings + out["collapsed_lines"]:
        if any(min(_near(p, a, b) for a, b in _edges(drawn)) > slack for p in ring):
            return False
    for ring in rings:
        edges = _edges(ring)
        if any(_cross(*e, *f) for i, e in enumerate(edges) for f in edges[i + 1:]):
            return False
    if any(_inside(p, [drawn]) != _inside(p, rings) for p in _grid(drawn)
           if min(_near(p, a, b) for a, b in _edges(drawn)) > slack):
        return False
    area = sum(_area(p["ring"]) - sum(map(_area, p["holes"])) for p in out["polygons"])
    return abs(area - out["area_after"]) <= slack and out["parts_after"] == (
        len(out["polygons"]) + len(out["collapsed_lines"]) + len(out["collapsed_points"]))


# --- examples ------------------------------------------------------------------
_ROOM = [[0, 0], [10, 0], [10, 6], [0, 6]]


def _territory_example(root):
    return {"boundary": _ROOM, "anchors": [{"id": "left", "at": [2, 3]}, {"id": "right", "at": [8, 3]}]}


def _label_example(root):
    return {"outline": [[0, 0], [10, 0], [10, 10], [7, 10], [7, 3], [3, 3], [3, 10], [0, 10]],
            "text": {"width": 2, "height": 1}}


def _walls_example(root):
    corners = [[0, 0], [4, 0], [4, 3], [0, 3]]
    return {"segments": [list(e) for e in zip(corners, corners[1:] + corners[:1])] + [[[4, 3], [6, 4]]]}


def _simplify_example(root):
    border = [[5, 0], [5.1, 2], [4.9, 4], [5, 6]]
    return {"tolerance": 0.5, "regions": [
        {"id": "west", "ring": [[0, 0], *border, [0, 6]]},
        {"id": "east", "ring": [[10, 0], [10, 6], *border[::-1]]}]}


def _repair_example(root):
    return {"outline": [[0, 0], [4, 4], [4, 0], [0, 4]]}


_BOUND = "Flat coordinates supplied by you, on the CPU; nothing is snapped or changed in place. "

TOOLS = [
    Tool(696, _territory_run, _territory_example, _territory_check, scope="bounded",
         limits=_BOUND + "Up to 100 anchors, straight-line nearness; walls inside the room are ignored."),
    Tool(697, _label_run, _label_example, _label_check, scope="bounded",
         limits=_BOUND + "Finds a deep interior point to within 1/1000 of the room; only a box centred there is tried."),
    Tool(698, _walls_run, _walls_example, _walls_check, scope="bounded",
         limits=_BOUND + "Up to 500 straight walls that join only at exact coordinates."),
    Tool(699, _simplify_run, _simplify_example, _simplify_check, scope="bounded",
         limits=_BOUND + "Regions without holes; refuses a tolerance that would overlap, split or lose a region."),
    Tool(700, _repair_run, _repair_example, _repair_check, scope="bounded",
         limits=_BOUND + "One outline at a time, as a preview. Review changed part counts before using it."),
]
