"""Private, single-purpose jobs for engines installed on the owner's workstation.

The coordinator grants bytes, not host paths. A short-lived worker owns the
engine, all of its temporary files and its Windows process tree. Only the
verified result crosses back into the profile store.
"""
from __future__ import annotations

import contextlib
import io
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time
import wave

from scaffold.capabilities.core import Blocked, confined

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
ROOT = Path(__file__).resolve().parents[2]
MAX_BYTES = 32 << 20
# Budget each admitted engine separately, before the 2048 MiB desktop reserve.
# The pinned vision pairs (weights + projector) are 3227, 5862 and 14910 MiB.
# The large model is explicitly split across CPU and GPU. Its full footprint
# plus scratch and the safety reserve cannot fit on a 16 GiB card.
CARD_MIB = {
    "sdxl-base-1.0": 9600, "juggernaut-xl": 9600,
    "ltx-2.5-22b-dev-int8": 11400, "ace-step-1.5-turbo": 9000,
    "qwen3.5-4b": 5120, "gemma-4-e4b-it-qat": 8192, "gemma-4-26b-a4b-it-qat": 12800,
}
COMMIT_GIB = {
    "sdxl-base-1.0": 13, "juggernaut-xl": 13,
    # LTX's admitted weights and auxiliaries total 38.5 GiB. Reserve 2 GiB
    # for setup and keep the 5 GiB system floor before displacing a tenant.
    "ltx-2.5-22b-dev-int8": 46, "ace-step-1.5-turbo": 15,
    "qwen3.5-4b": 10, "gemma-4-e4b-it-qat": 12, "gemma-4-26b-a4b-it-qat": 22,
    "triposr": 11, "voicebox-kokoro-82m": 7, "qwen3-reranker-0.6b": 9,
    "tesseract-5.4-eng": 5,
}
OFFLOAD = {"gemma-4-26b-a4b-it-qat": "0.4"}
VISION_NOTICE = ("The selected image and question stay on this PC." if os.name != "nt" else "The selected image and question go to LM Studio on this PC. Its logging settings apply.")
CARD_NOTICE = ("Troll OS chooses the processor or graphics card based on available memory." if os.name != "nt" else "Uses the GPU. HIVE may pause the idle desktop model and restores it when the job ends.")

# Portable descriptors. Importing this table in the Debian shell never imports
# torch, psutil, a Windows SDK, or a host model client.
ENGINES = {
    "sdxl-base-1.0": ("comfy", "SDXL", "Create a PNG"),
    "juggernaut-xl": ("comfy", "Juggernaut XL", "Create a PNG"),
    "ltx-2.5-22b-dev-int8": ("video", "LTX 2.5", "Render a video"),
    "ace-step-1.5-turbo": ("music", "ACE-Step 1.5", "Create original instrumental audio"),
    "triposr": ("mesh", "TripoSR", "Reconstruct a GLB from one image"),
    "voicebox-kokoro-82m": ("speech", "Kokoro", "Read the supplied words aloud"),
    "tesseract-5.4-eng": ("ocr", "Tesseract", "Extract printed English text"),
    "qwen3.5-4b": ("vision", "Qwen 3.5 4B", "Answer a question about the selected image"),
    "gemma-4-e4b-it-qat": ("vision", "Gemma 4 E4B", "Answer a question about the selected image"),
    "gemma-4-26b-a4b-it-qat": ("vision", "Gemma 4 26B", "Answer a question about the selected image"),
    "qwen3-reranker-0.6b": ("rerank", "Qwen 3 Reranker", "Rank supplied passages"),
}
TYPES = {"comfy": ".png", "video": ".mp4", "music": ".wav", "speech": ".wav",
         "mesh": ".glb", "ocr": ".txt", "vision": ".txt", "rerank": ".json"}
ERRORS = {
    "busy": "Another job holds the local GPU or its memory reserve. That job was left alone.",
    "service": "The dedicated local engine port is busy or the service failed its identity check.",
    "approval": "This engine needs a matching local roster approval and load receipt.",
    "pin": "One or more installed engine files are missing or do not match their approved version.",
    "memory": "This job needs more free memory to run safely.",
    "unavailable": "The local engine or one of its required components is unavailable.",
    "start": "The local engine failed to start. Check its installation and free memory.",
    "run": "The engine did not finish this request. Try a smaller or simpler input.",
    "timeout": "The local job exceeded its run limit and was stopped.",
    "invalid": "The local engine returned an invalid or empty result.",
    "empty": "No readable text was found. Try a clearer picture with larger lettering.",
    "input": "Check the selected image and the requested settings.",
    "cleanup": "HIVE could not confirm resource release and desktop model recovery. Check local engine status before retrying.",
}


_OTHER_TASKS = {
    "comfy": 'For a built-in illustration, try "Draw a blue rose with 18 petals".',
    "video": 'For a built-in animation, try "Make a five second film of a blue rose".',
    "music": 'For a built-in loop, try "Create a gentle instrumental loop at 90 BPM".',
    "speech": 'With the speech pack, try "Read aloud: Hello world" for a stock voice.',
    "mesh": 'For a built-in model without a photo, try "Make a 3D blue rose".',
    "vision": 'For printed English text only, try "Read the sign" with one picture.',
    "rerank": "The cross-encoder and its approved runtime are required to rank passages.",
}


# Off Windows: exactly what is not here. The pieces, pins and sizes are in os-image/.../real_os/CREATOR_ADDON.md.
_TORCH = "It needs PyTorch for NVIDIA cards, a separate add-on of about 3 GB that does not exist for Troll OS yet, and "
_NOT_HERE = {
    "ltx-2.5-22b-dev-int8": _TORCH + "the LTX video model files (38 GB).",
    "ace-step-1.5-turbo": _TORCH + "the ACE-Step music model files (6 GB).",
    "triposr": _TORCH + "the approved TripoSR checkpoint and a reviewed Linux loader.",
    "voicebox-kokoro-82m": "This requires the private Kokoro ONNX model, Heart voice data and eSpeak NG.",
}


def blocked_reason(engine):
    """The catalog, planner and worker share the same platform boundary."""
    kind, label, _ = ENGINES[engine]
    if sys.platform == "linux" and kind == "speech":
        from scaffold.voice import kokoro_linux
        if kokoro_linux.installed():
            return None
    if sys.platform == "linux" and kind in ("vision", "comfy"):
        from .linux_creator import unavailable
        why = unavailable(engine)
        return f"{label}. {why} {_OTHER_TASKS[kind]}" if why else None
    if sys.platform == "linux" and engine == "qwen3-reranker-0.6b":
        from . import local_reranker
        return local_reranker.blocked_reason()
    if os.name != "nt" and kind != "ocr":
        return f"{label}. {_NOT_HERE.get(engine, 'It is not installed on this device.')} {_OTHER_TASKS[kind]}"
    return None


def image_bytes(raw):
    """Decode and re-encode once to strip metadata, private thumbnails and paths."""
    from PIL import Image, ImageOps
    if not isinstance(raw, bytes) or not 0 < len(raw) <= 8 << 20:
        raise ValueError("Select a PNG, JPEG or WebP up to 8 MiB.")
    with Image.open(io.BytesIO(raw), formats=("PNG", "JPEG", "WEBP")) as image:
        if max(image.size) > 8192 or image.width * image.height > 16_000_000 or getattr(image, "is_animated", False):
            raise ValueError("Select one still up to 16 megapixels.")
        image.verify()
    with Image.open(io.BytesIO(raw), formats=("PNG", "JPEG", "WEBP")) as image:
        rgba = ImageOps.exif_transpose(image).convert("RGBA")
        frame = Image.new("RGB", rgba.size, "white")
        frame.paste(rgba, mask=rgba.getchannel("A"))
        buf = io.BytesIO()
        frame.save(buf, "PNG")
        return buf.getvalue()


def _check_glb(raw):
    if len(raw) < 40 or struct.unpack_from("<4sII", raw) != (b"glTF", 2, len(raw)):
        return False
    size, tag = struct.unpack_from("<I4s", raw, 12)
    if tag != b"JSON" or size % 4 or not 0 < size <= min(1 << 20, len(raw)-28):
        return False
    n, tag = struct.unpack_from("<I4s", raw, 20+size)
    doc = json.loads(raw[20:20+size])
    if (tag != b"BIN\0" or n % 4 or 28+size+n != len(raw) or not doc.get("meshes")
            or doc.get("images") or len(doc["buffers"]) != 1 or "uri" in doc["buffers"][0]
            or not 0 <= n - doc["buffers"][0]["byteLength"] < 4):
        return False
    import trimesh
    model = trimesh.load(io.BytesIO(raw), file_type="glb", force="mesh", process=False)
    import numpy as np
    return bool(3 <= len(model.vertices) <= 500_000 and 1 <= len(model.faces) <= 1_000_000
                and np.isfinite(model.vertices).all() and model.faces.min() >= 0
                and model.faces.max() < len(model.vertices) and model.area > 0)


def valid(kind, raw, settings):
    if not raw or len(raw) > MAX_BYTES:
        return False
    if kind == "mesh":
        return _check_glb(raw)
    if kind in ("vision", "ocr"):
        return len(raw) <= (1 << 20) and bool(raw.decode("utf-8").strip()) and b"\0" not in raw
    if kind == "rerank":
        doc = json.loads(raw)
        scores = doc["scores"]
        return (len(scores) == len(settings["documents"]) and all(type(s) in (int, float) and 0 <= s <= 1 for s in scores)
                and doc["ranking"] == sorted(range(len(scores)), key=scores.__getitem__, reverse=True))
    if kind == "comfy":
        from PIL import Image
        with Image.open(io.BytesIO(raw), formats=("PNG",)) as im:
            if im.size != (settings["width"], settings["height"]):
                return False
            im.load()
            return any(b-a > 2 for a, b in im.convert("RGB").getextrema())
    if kind in ("speech", "music"):
        with wave.open(io.BytesIO(raw), "rb") as sound:
            rate, frames = sound.getframerate(), sound.getnframes()
            stride = sound.getnchannels() * sound.getsampwidth()
            if not (8000 <= rate <= 96000 and 0.05 <= frames / rate <= 600 and 1 <= stride <= 8):
                return False
            if kind == "music" and not math.isclose(frames/rate, settings["seconds"], abs_tol=2.0):
                return False
            pcm = sound.readframes(frames)
            return len(pcm) == frames * stride and bool(pcm.strip(b"\0"))
    return False


def private_env(root):
    allowed = {"PATH", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "SYSTEMROOT", "HOMEPATH", "HOMEDRIVE",
               "PROGRAMFILES", "PROGRAMDATA", "WINDIR", "PATHEXT", "COMSPEC", "SYSTEMDRIVE", "NUMBER_OF_PROCESSORS",
               "PROCESSOR_ARCHITECTURE", "PROCESSOR_IDENTIFIER", "CUDA_PATH", "PROGRAMFILES(X86)", "COMMONPROGRAMFILES"}
    env = {name: value for name, value in os.environ.items() if name.upper() in allowed}
    env.update(TMP=str(root), TEMP=str(root), PYTHONNOUSERSITE="1", PYTHONUTF8="1", NO_PROXY="127.0.0.1,localhost")
    # Torch's default cache calls getpass.getuser() and then imports Unix-only
    # pwd in the stripped Windows environment. Keep generated files in this job.
    env.update(TORCHINDUCTOR_CACHE_DIR=str(root / "ti"), TRITON_CACHE_DIR=str(root / "tr"),
               TORCH_EXTENSIONS_DIR=str(root / "te"))
    return env


@contextlib.contextmanager
def worker(root, env, module="creator_worker"):
    """Assign before resume. The host closes the job even if the Coordinator dies."""
    from scaffold.capabilities.process_lease import launch
    if module not in ("creator_worker", "inference_worker"):
        raise ValueError("Unrecognized worker.")
    command = [sys.executable, "-B", "-m", "scaffold.gateway." + module, str(root)]
    with launch(command, ROOT, env, max_mib=64 << 10) as child:
        yield child


def invoke(engine, settings, folder, *, image=None, stop=lambda: False, limit=1800):
    """Private worker protocol. Only closed drivers below may start the worker."""
    if engine not in ENGINES or type(settings) is not dict or "image" in settings:
        raise ValueError("Choose an installed engine and its typed settings.")
    kind, label, _ = ENGINES[engine]
    if (kind in ("mesh", "ocr", "vision")) != (image is not None):
        raise ValueError("Select the input required by the engine.")
    if stop():
        raise InterruptedError
    if why := blocked_reason(engine):
        raise Blocked(why)
    if os.name != "nt":
        if kind == "speech" and sys.platform == "linux":
            from scaffold.voice import kokoro_linux, local_speech
            text = kokoro_linux.validate(settings)
            try:
                result = local_speech._run(["/usr/bin/python3", "-IB", "-m", "scaffold.voice.kokoro_linux"],
                                           text.encode("utf-8"), timeout=min(limit, 180), cancelled=stop)
                if valid(kind, result, settings):
                    return result
            except InterruptedError:
                raise
            except (local_speech.SpeechUnavailable, wave.Error, EOFError):
                pass
            raise Blocked("The offline Heart voice could not read this. Try shorter English text or the stock voice.")
        if kind in ("vision", "comfy") and sys.platform == "linux":
            from . import linux_creator
            return linux_creator.invoke(engine, settings, image_bytes(image) if image is not None else None, stop, limit)
        if kind == "rerank" and sys.platform == "linux":
            from .media_lane import rerank_local
            result = rerank_local(settings, stop=stop, limit=limit)
            if not valid(kind, result, settings):
                raise Blocked(ERRORS["invalid"])
            return result
        if kind != "ocr" or settings:
            raise Blocked(ERRORS["input"])
        from scaffold.capabilities.local_ocr import recognize
        result = recognize(folder, image_bytes(image), stop=stop).encode("utf-8")
        if not valid("ocr", result, {}):
            raise Blocked(ERRORS["empty"] if not result else ERRORS["invalid"])
        return result
    with tempfile.TemporaryDirectory(prefix="creator-", dir=folder) as scratch:
        root = Path(scratch).resolve(strict=True)
        if image is not None:
            (root / "input.png").write_bytes(image_bytes(image))
        request = json.dumps({"engine": engine, "settings": settings}, allow_nan=False, ensure_ascii=False).encode("utf-8")
        if len(request) > 65536:
            raise ValueError("Use shorter settings.")
        if stop():
            raise InterruptedError
        (root / "request.json").write_bytes(request)
        env = private_env(root)
        # No user text, supplied paths or flags are interpolated in a command.
        until = time.monotonic() + min(1800, max(1, limit))
        # The lease outlives worker.__exit__, including on STOP. This order is
        # essential: the model must never be reloaded on top of an orphan child.
        granted = False
        with contextlib.ExitStack() as leases, worker(root, env) as child:
            while child.poll() is None:
                if stop() or time.monotonic() >= until:
                    (root / "cancel").touch()
                    if granted and kind == "vision":
                        # Let the child release only its own temporary LM Studio identifier.
                        try:
                            child.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            pass
                    if stop():
                        raise InterruptedError
                    raise Blocked(ERRORS["timeout"])
                if engine in CARD_MIB and not granted and (root / "need-card").is_file():
                    from .creator_gpu import lease
                    owner = leases.enter_context(lease(engine, stop))
                    if stop():
                        raise InterruptedError
                    if child.poll() is not None or time.monotonic() >= until:
                        raise Blocked(ERRORS["timeout"])
                    (root / "grant.tmp").write_text(owner, encoding="ascii")
                    (root / "grant.tmp").replace(root / "grant")
                    granted = True
                try:
                    child.wait(timeout=.15)
                except subprocess.TimeoutExpired:
                    pass
        if stop():
            raise InterruptedError
        if child.returncode:
            error = root / "failure"
            code = error.read_text("ascii") if error.is_file() else "unavailable"
            raise Blocked(f"{label}. " + ERRORS.get(code, ERRORS["run"]))
        result = confined(root, "result" + TYPES[kind])
        if not 0 < result.stat().st_size <= MAX_BYTES:
            raise Blocked(ERRORS["invalid"])
        return result.read_bytes()
