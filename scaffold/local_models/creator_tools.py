"""Private creator jobs in troll-models.service, using only owner-kept, pinned files.

No paths, command-line switches, filenames, chat roles or URLs from the caller.
The keeper checks hashes when importing and copying. The model user is read-only.
"""
from __future__ import annotations

import base64
import os
import struct
import subprocess
import tempfile
import time
from pathlib import Path

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P2"
VISION_BYTES = 8 << 20
SD = Path("/usr/libexec/hexgenie/sd/sd-cli")
# The image does not ship pins.yaml (it contains host paths). Check against it in tests.
PAIRS = {
    "qwen3.5-4b": ("25082a7dd3776cc3c741c6347d3bd04523f05796607b3fbc32fa3a25dfa1418c",
                   "ae08d9d7eceb8f2d0672d61b5e6aa78b611f2942b55ed71d21414980cc454b91"),
    "gemma-4-e4b-it-qat": ("676c35070db6dbe52f93e9c864ee0fba4eddea94b9c875d9cb10daff453fbaee",
                           "7498a37cb619e55f2fcf87eb931f56e99389ed6d432e4c5c66110694c0d65578"),
    "gemma-4-26b-a4b-it-qat": ("3eca3b8f6d7baf218a7dd6bba5fb59a56ee25fe2d567b6f5f589b4f697eca51d",
                               "a359953a076b877db30c31dbbb4c6d93b4a6e017ee5db5784247e4d4c0dd4f3b"),
}
ART = {
    "sdxl-base-1.0": "31e35c80fc4829d14f90153f4c74cd59c90b779f6afe05a74cd6120b893f7e5b",
    "juggernaut-xl": "c9e3e68f89b8e38689e1097d4be4573cf308de4e3fd044c64ca697bdb4aa8bca",
}


def note(digest, available=None):
    for engine, (model, projector) in PAIRS.items():
        if digest in (model, projector):
            if available is not None and not available[engine]:
                return f"Both files are here. Ask {engine} about an attached picture."
            need = "matching mmproj" if digest == model else "matching model"
            return f"Use with the {need} in Models to ask {engine} about pictures."
    for engine, model in ART.items():
        if digest == model:
            if available is not None:
                return available[engine] or f"Drawing files are here. Ask {engine} to draw a picture."
            return f"Draw with {engine} on a Troll OS image with the picture program."


def _kept(rows, digest, kind, fmt):
    return next((row for row in rows if row.get("sha256") == digest and row.get("id") == digest[:24]
                 and row.get("state") == "kept" and row["kind"] == kind and row["format"] == fmt), None)


def pair(rows, engine):
    model, projector = PAIRS[engine]
    main = _kept(rows, model, "chat", "gguf")
    eyes = _kept(rows, projector, "eyes", "gguf")
    if not main or not eyes:
        raise ValueError("Open Models and add both the supported model and its matching mmproj file.")
    # No reuse of a text-only process or memory estimate for picture questions.
    return {**main, "kind": "vision", "projector": eyes["file"], "id": "vision-" + main["id"],
            "size": main["size"] + eyes["size"], "need_mib": main["need_mib"] + eyes["need_mib"]}


def inventory(rows):
    out = {}
    for engine, (model, projector) in PAIRS.items():
        missing = []
        if not _kept(rows, model, "chat", "gguf"):
            missing.append("model GGUF")
        if not _kept(rows, projector, "eyes", "gguf"):
            missing.append("matching mmproj GGUF")
        out[engine] = "Open Models and add the supported " + " and ".join(missing) + "." if missing else ""
    for engine, model in ART.items():
        if not SD.is_file() or not os.access(SD, os.X_OK):
            out[engine] = "This image needs the stable-diffusion.cpp picture program."
        elif not _kept(rows, model, "other", "safetensors"):
            out[engine] = "Open Models and add its supported safetensors file."
        else:
            out[engine] = ""
    return out


def settings(engine, supplied):
    if type(supplied) is not dict:
        raise ValueError
    if engine in PAIRS:
        if set(supplied) != {"question"}:
            raise ValueError
        result = supplied
    elif engine in ART:
        result = {"negative": "blurry, low quality", "width": 1024, "height": 1024, "steps": 25, "seed": 1, **supplied}
        if set(result) != {"prompt", "negative", "width", "height", "steps", "seed"}:
            raise ValueError
        for key, low, high, multiple in (("width", 256, 1536, 8), ("height", 256, 1536, 8),
                                        ("steps", 1, 60, 1), ("seed", 0, 2**31 - 1, 1)):
            value = result[key]
            if type(value) is not int or not low <= value <= high or value % multiple:
                raise ValueError
    else:
        raise ValueError
    for key in (["question"] if engine in PAIRS else ["prompt", "negative"]):
        value = result[key]
        if (not isinstance(value, str) or not value.strip() or len(value) > (1000 if key == "question" else 2000)
                or any(ord(c) < 32 and c not in "\n\t" for c in value)
                or (key != "question" and any(c in value for c in "<>"))):
            raise ValueError
    return result


def request(kind, body):
    engine = body.get("engine")
    if not isinstance(engine, str) or engine not in (PAIRS if kind == "vision" else ART):
        raise ValueError
    args = settings(engine, body.get("settings"))
    if kind == "image":
        if set(body) != {"engine", "settings"}:
            raise ValueError
        return engine, {"settings": args}
    if set(body) != {"engine", "settings", "png"} or not isinstance(body["png"], str):
        raise ValueError
    png = base64.b64decode(body["png"], validate=True)
    if (not png.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR") or len(png) < 33
            or not all(0 < dim <= 1280 for dim in struct.unpack(">II", png[16:24]))):
        raise ValueError
    content = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + body["png"]}},
               {"type": "text", "text": args["question"]}]
    return engine, {"messages": [{"role": "user", "content": content}], "max_tokens": 512, "temperature": 0}


def draw(service, engine, args, caller, ends):
    from scaffold.local_models.service import models, gone, RAM_LEFT_MIB
    row = _kept(models(service.folder), ART[engine], "other", "safetensors")
    if not row or not SD.is_file():
        raise ValueError
    service._kill()
    room, _, card = service._may_use_card()
    # Explicit device only. Never let the runtime auto-select a busy graphics card.
    gpu = card and room >= 9600
    if service.ram() < RAM_LEFT_MIB + (10240 if gpu else 15360):
        raise Unavailable("Close a large program to make room for the picture model.")
    device = card["device"].lower() if gpu else "cpu"
    with tempfile.TemporaryDirectory(prefix="picture-") as scratch:
        root = Path(scratch)
        for key in ("prompt", "negative"):
            (root / key).write_text(args[key], encoding="utf-8")
        output = root / "picture.png"
        command = [str(SD), "--model", row["file"], "--backend", device, "--params-backend", device,
                   "--threads", str(max(1, (os.cpu_count() or 2) // 2)), "--prompt-file", str(root / "prompt"),
                   "--negative-prompt-file", str(root / "negative"), "--output", str(output)]
        if gpu:
            # The budget is the broker's allowance after its graphics reserve.
            command.extend(["--max-vram", f"{room / 1024:.6f}"])
        for name in ("width", "height", "steps", "seed"):
            command.extend(["--" + name, str(args[name])])
        with service.lock:
            service._check(ends)
            service.proc = proc = subprocess.Popen(command, cwd=root, start_new_session=True,
                                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                                   env={"LD_LIBRARY_PATH": str(SD.parent), "HOME": str(root), "LANG": "C.UTF-8"})
            service.row = {**row, "kind": "image"}
            service.where, service.title = ("card", card["name"]) if gpu else ("processor", "")
            service.why = "This picture model runs locally for this one picture."
        try:
            service.tell()
            until = time.monotonic() + 1500
            while proc.poll() is None:
                service._check(ends)
                if gone(caller):
                    raise ConnectionError
                if time.monotonic() >= until:
                    raise Unavailable("It took too long to draw the picture. Try fewer steps or a smaller size.")
                time.sleep(.15)
            service._check(ends)
            if proc.returncode or not output.is_file() or output.is_symlink() or not 0 < output.stat().st_size <= 16 << 20:
                raise Unavailable("The picture program could not finish. Try a smaller picture or check free memory.")
            return 200, output.read_bytes()
        finally:
            service._kill()
            service.tell()


class Unavailable(Exception):
    pass
