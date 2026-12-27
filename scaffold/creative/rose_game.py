"""Offline arcade export for the parametric flower, with no external scripts or assets."""
from __future__ import annotations

import base64
import json
from pathlib import Path

import numpy as np

from scaffold.creative.rose_studio import scene
from scaffold.coordinator.genie_actions import ActionError

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


def game(p, out: Path, stop):
    """Bake a small indexed mesh. Only numeric metadata and base64 buffers enter the script."""
    vertices = []
    faces = []
    count = 0
    for name, v, f, color in scene(p, closed=False, fine=False):
        if stop():
            raise ActionError("The game export was stopped.")
        vertices.append(np.column_stack((v, np.broadcast_to(color / 255., v.shape))))
        faces.append(f + count)
        count += len(v)

    def encode(values, dtype):
        return base64.b64encode(np.concatenate(values).astype(dtype).tobytes()).decode("ascii")

    packet = {"vertices": encode(vertices, "<f4"), "faces": encode(faces, "<u2"), "petals": p["petal_count"],
              "color": p["petal_color"]}
    html = Path(__file__).with_name("rose_game.html").read_text(encoding="utf-8")
    if html.count("__SCENE__") != 1 or count > 65535:
        raise ActionError("The game template is incomplete.")
    dest = out / "night-garden.html"
    dest.write_text(html.replace("__SCENE__", json.dumps(packet, separators=(",", ":"))), encoding="utf-8")
    return dest
