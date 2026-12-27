"""CPU renderer for the same embedded GLB subset and views as Genesis model-view.mjs.

There is no browser, URL resolution, script evaluation, GPU, remote import or scene
loader. Work and buffer sizes are bounded independently of the metadata in the file.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
import re
import struct

import numpy as np


@dataclass(frozen=True)
class Scene:
    parts: tuple
    triangles: int
    radius: float
    flower: bool
    flat: bool

    def pose(self, mode):
        if mode == "2D":
            return 0.0, math.pi / 2 if self.flat else 0.0, 1.0
        if mode == "2.5D":
            return -0.6, 0.616, 1.0
        if mode == "3D":
            return -0.6, 0.88 if self.flower else 0.51, 1.14 if self.flower else 1.0
        raise ValueError("Unsupported view")


def _require(condition):
    if not condition:
        raise ValueError("Unsupported model preview")


def _index(sequence, index):
    _require(isinstance(sequence, list) and type(index) is int and 0 <= index < len(sequence))
    return sequence[index]


def read_geometry(data: bytes):
    _require(isinstance(data, bytes) and 28 <= len(data) <= 32 << 20)
    magic, version, total, n, tag = struct.unpack_from("<4sIII4s", data)
    start = 28 + n
    _require(magic == b"glTF" and version == 2 and total == len(data) and tag == b"JSON"
             and n <= 4 << 20 and n % 4 == 0 and start < len(data))
    size, tag = struct.unpack_from("<I4s", data, start - 8)
    _require(tag == b"BIN\0" and start + size == len(data) and size % 4 == 0)
    doc = json.loads(data[20:start - 8].decode("utf-8"))
    _require(isinstance(doc, dict) and len(doc["buffers"]) == 1 and not doc.get("images"))
    source = doc["buffers"][0]
    length = source.get("byteLength")
    _require(type(length) is int and 0 < length <= size <= length + 3 and "uri" not in source)
    meshes = doc["meshes"]
    _require(isinstance(meshes, list) and 1 <= len(meshes) <= 256 and
             all(not set(node).intersection(("matrix", "rotation", "translation", "scale"))
                 for node in doc.get("nodes", ())))

    def accessor(index, shapes, components):
        a = _index(doc["accessors"], index)
        view = _index(doc["bufferViews"], a["bufferView"])
        count, shape, component = a["count"], a["type"], a["componentType"]
        _require(not a.get("sparse") and view.get("buffer") == 0 and shape in shapes and
                 component in components and type(count) is int and count > 0)
        dtype = np.dtype({5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}[component])
        lanes = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[shape]
        step = lanes * dtype.itemsize
        pos, delta, span = view.get("byteOffset", 0), a.get("byteOffset", 0), view["byteLength"]
        _require(all(type(v) is int and v >= 0 for v in (pos, delta, span)) and
                 view.get("byteStride", step) == step and (pos + delta) % dtype.itemsize == 0 and
                 delta + step * count <= span and pos + span <= length)
        return np.frombuffer(data, dtype=dtype, count=count * lanes, offset=start + pos + delta).reshape(count, lanes)

    vertices = triangles = 0
    parts = []
    low, high = np.full(3, np.inf), np.full(3, -np.inf)
    flower = any(re.fullmatch(r"Petal-\d+", mesh.get("name", "")) for mesh in meshes)
    for mesh in meshes:
        for prim in mesh["primitives"]:
            _require(prim.get("mode", 4) == 4 and len(parts) < 300)
            attr = prim["attributes"]
            points = accessor(attr["POSITION"], ("VEC3",), (5126,))
            faces = accessor(prim["indices"], ("SCALAR",), (5121, 5123, 5125)).reshape(-1, 3)
            vertices += len(points)
            triangles += len(faces)
            _require(vertices <= 550000 and triangles <= 400000 and np.isfinite(points).all()
                     and faces.max() < len(points))
            low, high = np.minimum(low, points.min(axis=0)), np.maximum(high, points.max(axis=0))
            if "COLOR_0" in attr:
                rgb = accessor(attr["COLOR_0"], ("VEC3", "VEC4"), (5121, 5126))[:, :3]
                _require(len(rgb) == len(points))
            else:
                material = _index(doc["materials"], prim["material"]) if "material" in prim else {}
                rgba = material.get("pbrMetallicRoughness", {}).get("baseColorFactor", [.65, .55, .34, 1])
                _require(type(rgba) is list and len(rgba) == 4)
                rgb = np.broadcast_to(np.asarray(rgba[:3], dtype="f8"), points.shape)
            if rgb.dtype != np.uint8:
                _require(np.isfinite(rgb).all())
                rgb = np.rint(255 * np.clip(rgb.astype("f8"), 0., 1.) ** (1 / 2.2)).astype("u1")
            parts.append((points.copy(), rgb, faces))
    _require(triangles > 0)
    center = (low + high) * .5
    radius = 0.
    for points, _, _ in parts:
        points -= center
        radius = max(radius, float(np.max(np.sum(points.astype("f8") ** 2, axis=1))))
    _require(math.isfinite(radius) and radius > 0)
    return Scene(tuple(parts), triangles, math.sqrt(radius), flower, bool(high[1] - low[1] < .35 * (high[0] - low[0])))


def _shade(points, rgb, faces, width, height, pixels, depth, budget):
    """Rasterize a bounded batch of triangles. At most 65,536 pixel tests per inner batch."""
    tri = points[faces].astype("f8")
    a, b, c = tri.transpose(1, 2, 0)
    dx, dy, dz = b - a
    ex, ey, ez = c - a
    nx, ny, nz = dy * ez - dz * ey, dz * ex - dx * ez, dx * ey - dy * ex
    left, top = np.maximum(0, np.floor(tri[:, :, :2].min(axis=1))).astype("i4").T
    right, bottom = np.minimum([width - 1, height - 1], np.ceil(tri[:, :, :2].max(axis=1))).astype("i4").T
    keep = (np.abs(nz) >= 1e-6) & (left <= right) & (top <= bottom)
    if not keep.any():
        return budget
    span = right - left + 1
    counts = np.where(keep, span * (bottom - top + 1), 0)
    ends = np.cumsum(counts, dtype="i8")
    budget -= int(ends[-1])
    _require(budget >= 0)
    starts = ends - counts
    normal = np.sign(nz) / np.where(keep, np.sqrt(nx * nx + ny * ny + nz * nz), 1)
    light = np.maximum(0., (-.39 * nx - .64 * ny + .66 * nz) * normal)
    shine = 35 * light ** 8 + 80 * (1 - np.minimum(1., nz * normal)) ** 3
    pigment = rgb[faces].mean(axis=1)
    color = pigment * (.43 + .73 * light[:, None]) + shine[:, None] * [1., .95, .85]
    color = np.rint(np.clip(color, 0, 255)).astype("u1")
    for first in range(0, int(ends[-1]), 65536):
        offsets = np.arange(first, min(first + 65536, int(ends[-1])))
        k = np.searchsorted(ends, offsets, side="right")
        j, i = np.divmod(offsets - starts[k], span[k])
        i, j = i + left[k], j + top[k]
        sx, sy = i + .5 - a[0, k], j + .5 - a[1, k]
        u = (sx * ey[k] - sy * ex[k]) / nz[k]
        t = (dx[k] * sy - dy[k] * sx) / nz[k]
        inside = (u >= 0.) & (t >= 0.) & (u + t <= 1.)
        p = (j * width + i)[inside]
        k = k[inside]
        z = (a[2, k] + u[inside] * dz[k] + t[inside] * ez[k]).astype("f4")
        visible = z > depth[p]
        np.maximum.at(depth, p, z)
        visible &= z == depth[p]
        hit = p[visible][::-1]
        pixels[hit, :3] = color[k[visible][::-1]]
        pixels[hit, 3] = 255
    return budget


def project(scene, width, height, yaw, pitch, zoom, perspective):
    """Return inert, transparent, tightly packed RGBA pixels."""
    _require(0 < width <= 680 and 0 < height <= 420 and .5 <= zoom <= 2.6
             and math.isfinite(yaw) and math.isfinite(pitch))
    pixels = np.zeros((width * height, 4), dtype="u1")
    depth = np.full(width * height, -np.inf, dtype="f4")
    cy, sy, cp, sp = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch)
    scale, budget = .44 * min(width, height) * zoom, 24000000
    for points, rgb, faces in scene.parts:
        x, y, z = points.astype("f8").T / scene.radius
        rx, rz = x * cy + z * sy, z * cy - x * sy
        ry, d = y * cp - rz * sp, rz * cp + y * sp
        size = scale / (1. - .2 * d) if perspective else scale
        screen = np.column_stack((width * .5 + rx * size, height * .5 - ry * size, d * scale)).astype("f4")
        for first in range(0, len(faces), 8192):
            budget = _shade(screen, rgb, faces[first:first + 8192], width, height, pixels, depth, budget)
    return pixels.tobytes()
