"""Deterministic glTF 2.0 binary baker for the 7-bone HexGenie humanoid rig.

Pure Python (struct + json). No third-party glTF libraries.
"""

from __future__ import annotations

import json
import math
import struct
from typing import Iterable

GLB_MAGIC = 0x46546C67
GLB_VERSION = 2
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942
FLOAT = 5126

BONE_ORDER = ("Root", "Hips", "Spine", "Chest", "Head", "LeftHand", "RightHand")
BONE_PARENT = {
    "Root": None,
    "Hips": "Root",
    "Spine": "Hips",
    "Chest": "Spine",
    "Head": "Chest",
    "LeftHand": "Chest",
    "RightHand": "Chest",
}
BONE_REST_TRANSLATION = {
    "Root": (0.0, 0.0, 0.0),
    "Hips": (0.0, 0.95, 0.0),
    "Spine": (0.0, 0.3, 0.0),
    "Chest": (0.0, 0.35, 0.0),
    "Head": (0.0, 0.32, 0.0),
    "LeftHand": (-0.55, -0.05, 0.25),
    "RightHand": (0.55, -0.05, 0.25),
}


def normalize_quat(q: Iterable[float]) -> tuple[float, float, float, float]:
    x, y, z, w = (float(v) for v in q)
    length = math.sqrt(x * x + y * y + z * z + w * w)
    if length <= 1e-12:
        return (0.0, 0.0, 0.0, 1.0)
    inv = 1.0 / length
    x, y, z, w = x * inv, y * inv, z * inv, w * inv
    if w < 0.0:
        x, y, z, w = -x, -y, -z, -w
    return (x, y, z, w)


def quat_from_euler_xyz(rx: float, ry: float, rz: float) -> tuple[float, float, float, float]:
    cx, sx = math.cos(rx * 0.5), math.sin(rx * 0.5)
    cy, sy = math.cos(ry * 0.5), math.sin(ry * 0.5)
    cz, sz = math.cos(rz * 0.5), math.sin(rz * 0.5)
    return normalize_quat(
        (
            sx * cy * cz + cx * sy * sz,
            cx * sy * cz - sx * cy * sz,
            cx * cy * sz + sx * sy * cz,
            cx * cy * cz - sx * sy * sz,
        )
    )


IDENTITY_QUAT = (0.0, 0.0, 0.0, 1.0)


def _pad4(n: int) -> int:
    return (4 - (n % 4)) % 4


def _minmax_scalar(values: list[float]) -> tuple[list[float], list[float]]:
    return [min(values)], [max(values)]


def _minmax_vec(rows: list[tuple[float, ...]]) -> tuple[list[float], list[float]]:
    width = len(rows[0])
    mins = [min(row[i] for row in rows) for i in range(width)]
    maxs = [max(row[i] for row in rows) for i in range(width)]
    return mins, maxs


class _Buffer:
    def __init__(self) -> None:
        self.data = bytearray()
        self.views: list[dict] = []
        self.accessors: list[dict] = []

    def add_floats(self, flat: list[float], type_name: str, mins: list[float], maxs: list[float]) -> int:
        while len(self.data) % 4:
            self.data.append(0)
        offset = len(self.data)
        packed = struct.pack("<" + "f" * len(flat), *flat)
        self.data.extend(packed)
        view_index = len(self.views)
        self.views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(packed)})
        width = {"SCALAR": 1, "VEC3": 3, "VEC4": 4, "MAT4": 16}[type_name]
        self.accessors.append(
            {
                "bufferView": view_index,
                "componentType": FLOAT,
                "count": len(flat) // width,
                "type": type_name,
                "min": mins,
                "max": maxs,
            }
        )
        return len(self.accessors) - 1


def _nodes() -> list[dict]:
    children: dict[str, list[int]] = {name: [] for name in BONE_ORDER}
    index = {name: i for i, name in enumerate(BONE_ORDER)}
    for name, parent in BONE_PARENT.items():
        if parent is not None:
            children[parent].append(index[name])
    nodes = []
    for name in BONE_ORDER:
        node: dict = {"name": name, "translation": list(BONE_REST_TRANSLATION[name])}
        if children[name]:
            node["children"] = children[name]
        nodes.append(node)
    return nodes


def bake_glb(clip_name: str, duration_sec: float, tracks: dict[str, dict]) -> bytes:
    if duration_sec <= 0:
        raise ValueError("duration_sec must be > 0")
    buf = _Buffer()
    samplers: list[dict] = []
    channels: list[dict] = []
    node_index = {name: i for i, name in enumerate(BONE_ORDER)}

    for bone, payload in tracks.items():
        if bone not in node_index:
            raise ValueError(f"unknown bone: {bone}")
        times = [float(t) for t in payload["times"]]
        if len(times) < 2:
            raise ValueError(f"{bone} needs at least 2 keyframes")
        t_min, t_max = _minmax_scalar(times)
        time_acc = buf.add_floats(times, "SCALAR", t_min, t_max)

        if "translation" in payload:
            rows = [tuple(float(c) for c in row) for row in payload["translation"]]
            if len(rows) != len(times) or any(len(r) != 3 for r in rows):
                raise ValueError(f"{bone} translation keyframes mismatch")
            flat = [c for row in rows for c in row]
            mins, maxs = _minmax_vec(rows)
            out_acc = buf.add_floats(flat, "VEC3", mins, maxs)
            sampler_index = len(samplers)
            samplers.append({"input": time_acc, "output": out_acc, "interpolation": "LINEAR"})
            channels.append(
                {"sampler": sampler_index, "target": {"node": node_index[bone], "path": "translation"}}
            )

        if "rotation" in payload:
            rows = [normalize_quat(row) for row in payload["rotation"]]
            if len(rows) != len(times):
                raise ValueError(f"{bone} rotation keyframes mismatch")
            flat = [c for row in rows for c in row]
            mins, maxs = _minmax_vec(rows)
            out_acc = buf.add_floats(flat, "VEC4", mins, maxs)
            sampler_index = len(samplers)
            samplers.append({"input": time_acc, "output": out_acc, "interpolation": "LINEAR"})
            channels.append(
                {"sampler": sampler_index, "target": {"node": node_index[bone], "path": "rotation"}}
            )

    if not channels:
        raise ValueError("clip must contain at least one animation channel")

    # Rest transforms contain only translations. Invert their cumulative
    # offsets in column-major order, one matrix per joint in skin order.
    world = {}
    inverse = []
    for bone in BONE_ORDER:
        parent = world.get(BONE_PARENT[bone], (0, 0, 0))
        world[bone] = tuple(a + b for a, b in zip(parent, BONE_REST_TRANSLATION[bone]))
        x, y, z = world[bone]
        inverse.append((1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -x, -y, -z, 1))
    bind = buf.add_floats([v for row in inverse for v in row], "MAT4", *_minmax_vec(inverse))
    gltf = {
        "skins": [{"skeleton": 0, "joints": list(range(len(BONE_ORDER))), "inverseBindMatrices": bind}],
        "asset": {"version": "2.0", "generator": "hexgenie-procedural-baker"},
        "scene": 0,
        "scenes": [{"name": "HexGenieClipScene", "nodes": [0]}],
        "nodes": _nodes(),
        "animations": [{"name": clip_name, "samplers": samplers, "channels": channels}],
        "accessors": buf.accessors,
        "bufferViews": buf.views,
        "buffers": [{"byteLength": len(buf.data)}],
    }
    json_bytes = json.dumps(gltf, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    json_bytes += b" " * _pad4(len(json_bytes))
    bin_bytes = bytes(buf.data) + (b"\x00" * _pad4(len(buf.data)))

    json_chunk = struct.pack("<II", len(json_bytes), CHUNK_JSON) + json_bytes
    bin_chunk = struct.pack("<II", len(bin_bytes), CHUNK_BIN) + bin_bytes
    total = 12 + len(json_chunk) + len(bin_chunk)
    header = struct.pack("<III", GLB_MAGIC, GLB_VERSION, total)
    payload = header + json_chunk + bin_chunk
    verify_glb(payload, duration_sec)
    return payload


def clip_tracks_for(clip_stem: str, duration_sec: float) -> dict[str, dict]:
    t0, t1, t2 = 0.0, duration_sec * 0.4, duration_sec
    times = [t0, t1, t2]
    rest = BONE_REST_TRANSLATION
    ident = IDENTITY_QUAT

    if clip_stem == "street_shockwave_slam":
        slam = quat_from_euler_xyz(0.55, 0.0, 0.0)
        hands_down = quat_from_euler_xyz(0.85, 0.0, 0.15)
        return {
            "Hips": {
                "times": times,
                "translation": [rest["Hips"], (0.0, 0.55, 0.25), rest["Hips"]],
                "rotation": [ident, quat_from_euler_xyz(0.25, 0.0, 0.0), ident],
            },
            "Spine": {"times": times, "translation": [rest["Spine"]] * 3, "rotation": [ident, slam, ident]},
            "Chest": {
                "times": times,
                "translation": [rest["Chest"]] * 3,
                "rotation": [ident, quat_from_euler_xyz(0.35, 0.0, 0.0), ident],
            },
            "LeftHand": {
                "times": times,
                "translation": [rest["LeftHand"], (-0.35, -0.55, 0.55), rest["LeftHand"]],
                "rotation": [ident, hands_down, ident],
            },
            "RightHand": {
                "times": times,
                "translation": [rest["RightHand"], (0.35, -0.55, 0.55), rest["RightHand"]],
                "rotation": [ident, quat_from_euler_xyz(0.85, 0.0, -0.15), ident],
            },
        }

    if clip_stem == "elemental_fireball":
        twist = quat_from_euler_xyz(-0.3, -0.45, 0.0)
        return {
            "Chest": {"times": times, "translation": [rest["Chest"]] * 3, "rotation": [ident, twist, ident]},
            "RightHand": {
                "times": times,
                "translation": [rest["RightHand"], (0.35, 0.15, 0.95), rest["RightHand"]],
                "rotation": [ident, quat_from_euler_xyz(-0.4, -0.2, 0.1), ident],
            },
            "LeftHand": {
                "times": times,
                "translation": [rest["LeftHand"], (-0.45, 0.05, 0.15), rest["LeftHand"]],
                "rotation": [ident, quat_from_euler_xyz(0.1, 0.25, 0.0), ident],
            },
            "Head": {
                "times": times,
                "translation": [rest["Head"]] * 3,
                "rotation": [ident, quat_from_euler_xyz(-0.08, -0.2, 0.0), ident],
            },
        }

    if clip_stem == "cosmic_flight_dash":
        lean = quat_from_euler_xyz(-0.42, 0.0, 0.0)
        return {
            "Root": {
                "times": times,
                "translation": [rest["Root"], (0.0, 0.35, -0.8), rest["Root"]],
                "rotation": [ident, quat_from_euler_xyz(-0.12, 0.0, 0.0), ident],
            },
            "Hips": {
                "times": times,
                "translation": [rest["Hips"], (0.0, 2.15, -0.3), rest["Hips"]],
                "rotation": [ident, lean, ident],
            },
            "Spine": {"times": times, "translation": [rest["Spine"]] * 3, "rotation": [ident, lean, ident]},
            "LeftHand": {
                "times": times,
                "translation": [rest["LeftHand"], (-0.7, 0.25, -0.15), rest["LeftHand"]],
                "rotation": [ident, quat_from_euler_xyz(-0.6, 0.2, 0.3), ident],
            },
            "RightHand": {
                "times": times,
                "translation": [rest["RightHand"], (0.7, 0.25, -0.15), rest["RightHand"]],
                "rotation": [ident, quat_from_euler_xyz(-0.6, -0.2, -0.3), ident],
            },
        }

    if clip_stem == "titan_beam_charge":
        charge = quat_from_euler_xyz(-0.28, 0.0, 0.0)
        hold = [0.0, duration_sec * 0.25, duration_sec * 0.7, duration_sec]
        return {
            "Chest": {
                "times": hold,
                "translation": [rest["Chest"]] * 4,
                "rotation": [ident, charge, quat_from_euler_xyz(-0.18, 0.0, 0.0), ident],
            },
            "Head": {
                "times": hold,
                "translation": [rest["Head"], (0.0, 0.42, 0.18), (0.0, 0.4, 0.22), rest["Head"]],
                "rotation": [
                    ident,
                    quat_from_euler_xyz(-0.35, 0.0, 0.0),
                    quat_from_euler_xyz(-0.22, 0.0, 0.0),
                    ident,
                ],
            },
            "LeftHand": {
                "times": hold,
                "translation": [rest["LeftHand"], (-0.25, 0.35, 0.55), (-0.2, 0.4, 0.7), rest["LeftHand"]],
                "rotation": [ident, quat_from_euler_xyz(-0.9, 0.3, 0.2), quat_from_euler_xyz(-1.0, 0.2, 0.1), ident],
            },
            "RightHand": {
                "times": hold,
                "translation": [rest["RightHand"], (0.25, 0.35, 0.55), (0.2, 0.4, 0.7), rest["RightHand"]],
                "rotation": [ident, quat_from_euler_xyz(-0.9, -0.3, -0.2), quat_from_euler_xyz(-1.0, -0.2, -0.1), ident],
            },
        }

    raise ValueError(f"no procedural clip recipe for {clip_stem}")


def verify_glb(data: bytes, duration_sec: float | None = None) -> None:
    """Check the factory's embedded, tightly packed float animation profile."""
    def require(ok, message):
        if not ok:
            raise ValueError(message)

    def index(items, i):
        require(type(i) is int and 0 <= i < len(items), f"invalid index {i}")
        return items[i]

    try:
        require(struct.unpack_from("<III", data) == (GLB_MAGIC, 2, len(data)), "invalid GLB header")
        size, kind = struct.unpack_from("<II", data, 12)
        require(kind == CHUNK_JSON and size % 4 == 0 and size + 28 <= len(data), "invalid JSON chunk")
        doc = json.loads(data[20:20 + size].decode("utf-8"))
        length, kind = struct.unpack_from("<II", data, 20 + size)
        binary = memoryview(data)[28 + size:]
        require(kind == CHUNK_BIN and length == len(binary) and length % 4 == 0, "invalid BIN chunk")
        require(doc["asset"]["version"] == "2.0" and doc["buffers"] == [{"byteLength": length}],
                "expected glTF 2.0 with one embedded buffer")
        require(doc["nodes"] == _nodes() and index(doc["scenes"], doc["scene"])["nodes"] == [0],
                "invalid seven-bone hierarchy")
        skin, = doc["skins"]
        require(skin["skeleton"] == 0 and skin["joints"] == list(range(len(BONE_ORDER))), "invalid joints")

        views = doc["bufferViews"]
        for view in views:
            offset, size = view.get("byteOffset", 0), view["byteLength"]
            require(view["buffer"] == 0 and "byteStride" not in view and
                    type(offset) is int and type(size) is int and offset >= 0 and size > 0
                    and offset % 4 == size % 4 == 0 and offset + size <= length, "invalid bufferView")
        decoded = []
        for acc in doc["accessors"]:
            view = index(views, acc["bufferView"])
            width = {"SCALAR": 1, "VEC3": 3, "VEC4": 4, "MAT4": 16}[acc["type"]]
            count = acc["count"]
            require(acc["componentType"] == FLOAT and type(count) is int and count > 0
                    and acc.get("byteOffset", 0) == 0 and "sparse" not in acc
                    and count * width * 4 == view["byteLength"], "invalid accessor")
            start = view.get("byteOffset", 0)
            rows = list(struct.iter_unpack(f"<{width}f", binary[start:start + view["byteLength"]]))
            require(all(math.isfinite(v) for row in rows for v in row), "non-finite sample")
            for key, bound in zip(("min", "max"), _minmax_vec(rows)):
                require(len(acc[key]) == width and all(math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-7)
                        for a, b in zip(acc[key], bound)), "invalid accessor bounds")
            decoded.append(rows)

        matrices = index(decoded, skin["inverseBindMatrices"])
        require(len(matrices) == len(BONE_ORDER) and len(matrices[0]) == 16, "invalid inverse binds")
        animation, = doc["animations"]
        samplers = animation["samplers"]
        targets = set()
        used = set()
        for channel in animation["channels"]:
            sampler = index(samplers, channel["sampler"])
            used.add(channel["sampler"])
            target = channel["target"]
            index(doc["nodes"], target["node"])
            key = target["node"], target["path"]
            require(key not in targets and sampler.get("interpolation", "LINEAR") == "LINEAR",
                    "duplicate track or invalid interpolation")
            targets.add(key)
            times = index(decoded, sampler["input"])
            rows = index(decoded, sampler["output"])
            width = {"translation": 3, "rotation": 4}[target["path"]]
            require(len(times) == len(rows) >= 2 and len(rows[0]) == width and len(times[0]) == 1
                    and times[0][0] == 0 and all(a < b for a, b in zip(times, times[1:])), "invalid keyframes")
            if duration_sec is not None:
                require(math.isclose(times[-1][0], duration_sec, abs_tol=1e-5), "clip duration mismatch")
            if width == 4:
                require(all(abs(math.hypot(*row) - 1) < 1e-5 for row in rows), "invalid quaternion")
        require(len(used) == len(samplers) and {t[1] for t in targets} == {"rotation", "translation"},
                "invalid animation channels")
    except (KeyError, TypeError, IndexError, OverflowError, struct.error, AttributeError) as exc:
        raise ValueError(f"malformed GLB structure: {exc}") from exc
