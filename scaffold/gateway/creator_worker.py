"""One private local engine per subprocess. No web views, downloads or desktop control."""
from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid

from . import creator

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


class Refusal(Exception):
    """Only closed reason codes can cross the process boundary."""


def _roster(engine):
    from scaffold.hive_root import HIVE_SRC
    sys.path.insert(0, str(HIVE_SRC))
    from hive import roster, gpu_swap
    if engine not in roster.ids() or roster.problems(engine):
        raise Refusal("approval")
    return gpu_swap


def card(root, engine, gpu_swap, required):
    """After pin verification ask the supervising process for a single lease."""
    from . import vram_swap as vram, creator_gpu, media_lane
    if gpu_swap.running() or gpu_swap.lanes_held():
        raise Refusal("busy")
    (root / "need-card").touch(exist_ok=False)
    deadline = time.monotonic() + 180
    while not (root / "grant").is_file():
        if time.monotonic() >= deadline or (root / "cancel").exists():
            raise Refusal("timeout")
        time.sleep(.08)
    owner = (root / "grant").read_text("ascii")
    state = media_lane._read(media_lane._data_dir() / media_lane.GPU_STATE) or {}
    if (not re.fullmatch("creator-[0-9a-f]{32}", owner)
            or state.get("owner") != owner or state.get("model") != engine or state.get("creator_lease") != 1
            or gpu_swap.running() or (root / "cancel").exists()):
        raise Refusal("busy")
    try:
        if creator_gpu.inventory(engine) != []:
            raise Refusal("busy")
        vram._check_priority()
    except vram.GpuBusy:
        raise Refusal("busy") from None
    except (RuntimeError, OSError, ValueError):
        raise Refusal("service") from None
    sample = vram.sample_vram_mib()
    if not sample or sample.get("free_mib", 0) < required + 2048:
        raise Refusal("busy")
    return owner


def _admit_model(engine):
    from . import lms_lane
    try:
        lms_lane._check_commit(engine)
    except lms_lane.ModelMissing:
        raise Refusal("unavailable") from None
    except lms_lane.LowCommit:
        raise Refusal("memory") from None
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError):
        raise Refusal("service") from None


@contextlib.contextmanager
def local_model(engine, *, slots=1, context=4096, cpu=False, owner=None):
    """Per-job name and TTL ensure the only unload target is our own load."""
    from . import vram_swap as vram, lms_lane, big_model
    if not big_model.port_open(1234):
        raise Refusal("unavailable")
    _admit_model(engine)
    name = "hive-job-" + (owner[8:] if owner else uuid.uuid4().hex)
    command = ["load", engine, "--identifier", name, "--ttl", "120", "-c", str(context),
               "--parallel", str(slots), "-y"]
    if cpu:
        command += ["--gpu", "off"]
    elif engine in creator.OFFLOAD:
        command += ["--gpu", creator.OFFLOAD[engine]]
    try:
        vram._run_lms(*command)
        models = lms_lane._loaded()
        if name not in models or models[name].get("modelKey") != engine:
            raise Refusal("start")
        if not cpu and vram.sample_vram_mib()["free_mib"] < 2048:
            raise Refusal("memory")
        yield name
    finally:
        try:
            loaded = lms_lane._loaded()
            if name in loaded:
                if loaded[name].get("modelKey") != engine:
                    raise Refusal("cleanup")
                vram._run_lms("unload", name)
                if name in lms_lane._loaded():
                    raise Refusal("cleanup")
        except Exception:
            raise Refusal("cleanup") from None


def _owned_port(process, port):
    import psutil
    try:
        server = psutil.Process(process.pid)
        for member in (server, *server.children(recursive=True)):
            for tcp in member.net_connections(kind="tcp"):
                if tcp.status == psutil.CONN_LISTEN and tcp.laddr == ("127.0.0.1", port):
                    return True
    except psutil.Error:
        pass
    return False


@contextlib.contextmanager
def server(lane, engine):
    spec = lane._server(engine)
    if not spec:
        yield
        return
    port, command, cwd, env, url = spec
    if lane.big_model.port_open(port):
        raise Refusal("service")
    if lane._engine(engine)[0] == "comfy":
        command.extend(["--disable-all-custom-nodes", "--disable-api-nodes", "--disable-metadata"])
    log = lane.OUT_ROOT / "server.log"
    path = lane._state_path(engine)
    state = {"procs": []}
    process = lane._spawn(command, cwd, env, log, tied=True)
    try:
        lane.big_model._record(process, path, state)
        lane._wait_ready(process, url, log, path, state)
        if not _owned_port(process, port):
            raise Refusal("service")
        yield
    finally:
        lane._kill(state["procs"])


def _media(path, kind, settings, root):
    """Strip embedded prompts and read back the audio or video stream locally."""
    from scaffold.adapters_factory.media_paths import find_ffmpeg_binary
    from . import media_lane
    base = [str(find_ffmpeg_binary()), "-nostdin", "-v", "error", "-n", "-protocol_whitelist", "file,pipe",
            "-i", str(path), "-map_metadata", "-1", "-map_chapters", "-1"]
    target = root / ("clean" + creator.TYPES[kind])
    if kind == "video":
        # The movie lane is silent. Never pass a generated or incidental soundtrack through.
        cmd = [*base, "-map", "0:v:0", "-an", "-c:v", "copy", "-movflags", "+faststart", str(target)]
    else:
        cmd = [*base, "-map", "0:a:0", "-vn", "-c:a", "pcm_s16le", "-ar", "44100", str(target)]
    flags = dict(timeout=60, check=True, env=media_lane._child_env(), stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    subprocess.run(cmd, stdout=subprocess.DEVNULL, **flags)
    if kind == "video":
        frame = subprocess.run([str(find_ffmpeg_binary("ffprobe")), "-v", "error", "-select_streams", "v:0",
                                "-count_frames", "-show_entries", "stream=width,height,nb_read_frames", "-of", "json",
                                str(target)], stdout=subprocess.PIPE, **flags)
        stream = json.loads(frame.stdout)["streams"][0]
        if (stream["width"], stream["height"], int(stream["nb_read_frames"])) != (
                settings["width"], settings["height"], settings["frames"]):
            raise Refusal("invalid")
    return target


def _work(root, engine, args):
    from . import media_lane as lane
    gpu_swap = _roster(engine)
    kind, gpu, _ = lane._engine(engine)
    if kind != creator.ENGINES[engine][0] or "image" in args:
        raise Refusal("input")
    lane.PRIVATE_ROOT = lane.INPUT_ROOT = root
    lane.OUT_ROOT = root / "local"
    # Never connect to the owner's existing UI port.
    lane.COMFY_PORT = 18188
    out = lane.OUT_ROOT / ("output-" + uuid.uuid4().hex)
    out.mkdir(parents=True)
    if kind in {"mesh", "ocr", "vision"}:
        args["image"] = str(creator.confined(root, "input.png"))
    try:
        args = lane.validate(engine, args)
    except (ValueError, lane.big_model.Refused):
        raise Refusal("input") from None
    need = creator.COMMIT_GIB[engine]
    free = lane._commit_free_gib()
    if free is None or free < need:
        raise Refusal("memory")
    if gpu and (gpu_swap.running() or gpu_swap.lanes_held()):
        raise Refusal("busy")
    try:
        lane._verify(engine)
    except (OSError, ValueError, lane.big_model.Refused):
        raise Refusal("pin") from None
    if (root / "cancel").exists():
        raise Refusal("timeout")
    minimum = creator.CARD_MIB.get(engine, 0)
    if gpu != bool(minimum):
        raise Refusal("approval")
    if gpu:
        spec = lane._server(engine)
        if spec and lane.big_model.port_open(spec[0]):
            raise Refusal("service")
        if kind == "vision":
            if not lane.big_model.port_open(lane.LMS_PORT):
                raise Refusal("unavailable")
            _admit_model(engine)
    owner = card(root, engine, gpu_swap, minimum) if gpu else None
    phase = "start"
    try:
        if kind == "vision":
            with local_model(engine, owner=owner) as identifier:
                phase = "run"
                if (root / "cancel").exists():
                    raise Refusal("timeout")
                made = lane._job_vision(identifier, args, out)
        else:
            with server(lane, engine):
                phase = "run"
                made = lane.JOBS[kind](engine, args, out)
    except lane.LowCommit:
        raise Refusal("memory") from None
    except (RuntimeError, subprocess.SubprocessError):
        raise Refusal(phase) from None
    made = creator.confined(out, made.relative_to(out).as_posix())
    if made.stat().st_size > creator.MAX_BYTES:
        raise Refusal("invalid")
    if kind in {"music", "video"}:
        made = _media(made, kind, args, root)
    raw = made.read_bytes()
    if kind == "ocr" and not raw.strip():
        raise Refusal("empty")
    if kind != "video" and not creator.valid(kind, raw, args):
        raise Refusal("invalid")
    return made, creator.TYPES[kind]


def main(root):
    try:
        if os.name != "nt":
            raise Refusal("host")
        request = json.loads((root / "request.json").read_bytes())
        engine = request["engine"]
        if engine not in creator.ENGINES:
            raise Refusal("unavailable")
        made, suffix = _work(root, engine, request["settings"])
        if (root / "cancel").exists() or not 0 < made.stat().st_size <= creator.MAX_BYTES:
            raise Refusal("invalid")
        with made.open("rb") as source, (root / ("result" + suffix)).open("xb") as target:
            shutil.copyfileobj(source, target)
        return 0
    except Refusal as exc:
        code = str(exc)
    except (ImportError, FileNotFoundError, PermissionError):
        code = "unavailable"
    except Exception:
        code = "run"
    (root / "failure").write_text(code if code in creator.ERRORS else "run", encoding="ascii")
    return 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]).resolve(strict=True)))
