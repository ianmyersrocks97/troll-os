"""Blender driver (Tier 2, headless). One background Blender stays open, so a small edit does not pay its start-up time.

Only the three actions below exist; the worker never receives code from a graph.
ponytail: called directly in-process, not over an MCP transport. Wrap DRIVER in a stdio MCP server when a second program needs it.
"""
from __future__ import annotations

import json
import queue
import re
import subprocess
import threading
from pathlib import Path
from typing import Any

from scaffold.adapters_factory.media_3d import BLENDER_REQUIRED_FLAGS, find_blender_binary
from scaffold.exec_graph.graph import Action, GraphError, check_value

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"
MARK = "@@HIVE@@"


class Blender:
    def __init__(self, timeout: float = 60):
        self.timeout, self.proc, self.lines = timeout, None, queue.Queue()
        self.lock = threading.Lock()

    def _start(self) -> None:
        self.lines = lines = queue.Queue()
        self.proc = proc = subprocess.Popen(
            [str(find_blender_binary()), *BLENDER_REQUIRED_FLAGS, "--python-exit-code", "1", "--python",
             str(Path(__file__).with_name("blender_worker.py"))],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace")

        def pump() -> None:
            for line in proc.stdout:
                if line.startswith(MARK):
                    lines.put(line[len(MARK):])
            lines.put(None)
        threading.Thread(target=pump, daemon=True).start()

    def call(self, op: str, out: Path, **req: Any) -> Path:
        with self.lock:
            if self.proc is None or self.proc.poll() is not None:
                self._start()
            out.unlink(missing_ok=True)  # an old file must never pass for a new result
            try:
                self.proc.stdin.write(json.dumps({"op": op, "out": str(out), **req}) + "\n")
                self.proc.stdin.flush()
                raw = self.lines.get(timeout=self.timeout)
            except (queue.Empty, OSError) as exc:
                self.close()
                raise RuntimeError("Blender did not answer and was closed") from exc
            if raw is None:
                self.close()
                raise RuntimeError("Blender stopped")
            answer = json.loads(raw)
            if not answer["ok"]:
                raise RuntimeError(answer["error"])
            return out

    def close(self) -> None:
        if self.proc:
            self.proc.kill()
            self.proc.wait()
            self.proc = None

    def __enter__(self) -> "Blender":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def driver(self) -> dict[str, Action]:
        def need(args: dict[str, Any], **kinds: dict[str, Any]) -> None:
            if set(args) != set(kinds):
                raise GraphError(f"needs exactly: {', '.join(kinds)}")
            for k, p in kinds.items():
                check_value(k, p, args[k])

        def petals(args, inputs, out):
            need(args, count={"type": "integer", "constraints": {"min": 1, "max": 200}},
                 golden_angle={"type": "number", "constraints": {"min": 0, "max": 360}})
            return self.call("petals", out / "scene.blend", **args)

        def material(args, inputs, out):
            need(args, target={"type": "string"}, base_color={"type": "color_hex"},
                 roughness={"type": "number", "constraints": {"min": 0, "max": 1}})
            return self.call("material", out / "scene.blend", src=str(_one(inputs)), **args)

        def glb(args, inputs, out):
            need(args, filepath={"type": "string"})
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,60}\.glb", args["filepath"]):
                raise GraphError("filepath must be a plain name ending in .glb")
            return self.call("glb", out / args["filepath"], src=str(_one(inputs)))

        return {"create_rose_petals": Action(petals, True), "set_principled_bsdf": Action(material, True),
                "bpy.ops.export_scene.gltf": Action(glb, True)}


def _one(inputs: list[Path]) -> Path:
    if len(inputs) != 1:
        raise GraphError("this step needs exactly one earlier step")
    return inputs[0]
