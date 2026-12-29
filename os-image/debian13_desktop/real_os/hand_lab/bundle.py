"""Offline owner-only camera practice page. Reuse the Arena pins, never fetch assets."""
from base64 import b64encode
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAGE = "usr/share/troll-os/gesture-lab.html"


def validate_map(guide):
    groups = guide["groups"]
    ids = [f"G{n:02}" for n in range(1, 41)]
    if ("Everywhere" not in groups or len(groups) != 35 or len(guide["functions"]) != 1047
            or len({f[1] for f in guide["functions"]}) != 1047
            or any([r[0] for r in rows] != ids or any(len(r) != 6 for r in rows) for rows in groups.values())):
        raise ValueError("Incomplete gesture map")


def assets(repo, cache):
    arena = repo / "scaffold/interface/genesis/arena"
    pins = json.loads((arena / "assets-lock.json").read_bytes())["mediapipe"]
    paths = {"mp-module": "vision_bundle.mjs", "mp-loader": "wasm/vision_wasm_internal.js",
             "mp-wasm": "wasm/vision_wasm_internal.wasm", "mp-hand": "hand_landmarker.task",
             "mp-pose": "pose_landmarker_lite.task"}
    blobs = {}
    for key, path in {**{k: cache / v for k, v in paths.items()}, "mp-license": arena / "mediapipe-LICENSE.txt"}.items():
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 16 << 20:
            raise ValueError("Missing or invalid local gesture asset " + key)
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != pins[key]:
            raise ValueError("Gesture asset digest mismatch " + key)
        blobs[key] = data
    guide = json.loads((HERE / "map.json").read_bytes())
    validate_map(guide)
    script = (HERE / "matcher.js").read_text("utf8") + "\n" + (HERE / "lab.js").read_text("utf8")
    page = (HERE / "index.html").read_text("utf8")
    for key in paths:
        page = page.replace("@" + key + "@", b64encode(blobs[key]).decode("ascii"))
    page = page.replace("@guide@", json.dumps(guide, separators=(",", ":")).replace("<", r"\u003c"))
    page = page.replace("@script@", script)
    return {PAGE: page.encode(), "usr/share/doc/troll-gesture-lab/copyright": blobs["mp-license"],
            "usr/share/applications/troll-gesture-lab.desktop": (HERE / "troll-gesture-lab.desktop").read_bytes()}
