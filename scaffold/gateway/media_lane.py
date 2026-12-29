"""Media engines for HIVE's local roster: images, video, music, speech, OCR, image-to-3D, image questions, reranking.

Same contract as scaffold.gateway.lms_lane plus `run`:
  python -m scaffold.gateway.media_lane start|stop|status <engine id> [context]
  python -m scaffold.gateway.media_lane run <engine id> <job.json>        (use the pinned runtime python: psutil)

GPU engines take the card through the shared swap path: `start` unloads the everyday model (refusing any other tenant, untouched),
`stop` restores it (gpt-oss, 8192, 4 slots). `run` does both around one job unless this engine was already started by the same owner.
Only processes recorded in our own state file are ever killed; engines started by `run` also die with this process. Every pinned
file an engine opens is hash-checked first. Outputs go under D:/hive-work/media-out. Loopback only, no downloads.
MiniMax H3 is deliberately absent: its licence excludes the United States.
"""
import base64
import contextlib
import ctypes
import hashlib
import importlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path

# Keep workstation process management imports inside their callers. The
# isolated Troll OS CPU route has no LM Studio, GPU swap or psutil dependency.
def __getattr__(name):
    """The picture workers and the god-maker reach these through this module (lane.big_model). Load on first use."""
    if name in ("big_model", "lms_lane", "vram_swap"):
        return importlib.import_module("scaffold.gateway." + name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


OUT_ROOT = Path("D:/hive-work/media-out")
INPUT_ROOT = Path("D:/hive-work")          # job input files must live under here
# Only the dedicated one-job creator subprocess sets PRIVATE_ROOT. Its CLI
# bookkeeping must never read, append to or stop a persistent media session.
PRIVATE_ROOT = None
GPU_STATE = "hexgenie-media-lane.json"    # CPU engines get one state file each
PINS = Path(__file__).resolve().parents[2] / "pins.yaml"
EXTERNAL = Path("D:/External Tools")
COMFY, WAN, TRIPO = EXTERNAL / "ComfyUI", EXTERNAL / "Wan2GP", EXTERNAL / "TripoSR"
# The unpacked backend (the one-file voicebox-server.exe unpacks 0.6 GB per start). Its GPU is hidden: speech never takes the card.
VOICEBOX = Path(os.environ.get("APPDATA", "")) / "sh.voicebox.app/backends/cuda/voicebox-server-cuda.exe"
TESSERACT = Path("C:/Program Files/Tesseract-OCR/tesseract.exe")
RERANK_DIR = Path("D:/Models/reranker/Qwen3-Reranker-0.6B")
COMFY_PORT, VOICE_PORT, LMS_PORT = 8188, 17494, 1234      # 17493 is the owner's own Voicebox app: never used
READY_TIMEOUT_S, STOP_TIMEOUT_S = 1800, 120      # cold imports from the D: hard disk take minutes (26 Dec, disk shared by many jobs: over 900 s to start, over 30 s to end)
COMMIT_FLOOR_GIB = 5        # an engine is stopped below this much free commit
RESTORE_FREE_MIB = 10000    # the everyday model goes back only onto a card that is really free

# id: (kind, needs the card, output is AI-generated)
ENGINES = {
    "sdxl-base-1.0": ("comfy", True, True),
    "juggernaut-xl": ("comfy", True, True),
    "ltx-2.5-22b-dev-int8": ("video", True, True),
    "ace-step-1.5-turbo": ("music", True, True),
    "triposr": ("mesh", False, True),        # CPU: its pinned torch 2.5 has no kernels for this card
    "voicebox-kokoro-82m": ("speech", False, True),
    "tesseract-5.4-eng": ("ocr", False, False),
    "qwen3.5-4b": ("vision", True, True),
    "gemma-4-e4b-it-qat": ("vision", True, True),
    "gemma-4-26b-a4b-it-qat": ("vision", True, True),
    "qwen3-reranker-0.6b": ("rerank", False, False),
}
CHECKPOINTS = {"sdxl-base-1.0": "sd_xl_base_1.0.safetensors", "juggernaut-xl": "juggernautXL.safetensors"}
PIN_GROUPS = {"ltx-2.5-22b-dev-int8": "video", "ace-step-1.5-turbo": "music", "qwen3.5-4b": "vision", "qwen3-reranker-0.6b": "reranker"}
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


# ---------------------------------------------------------------- job validation (the boundary)
def _text(limit, default=None):
    def check(value):
        from scaffold.gateway import big_model
        if value is None and default is not None:
            return default
        if not isinstance(value, str) or not value.strip() or len(value) > limit or any(ord(c) < 32 and c not in "\n\t" for c in value):
            raise big_model.Refused(f"expected non-empty text of at most {limit} characters")
        return value
    return check


def _int(low, high, default, step=1, base=0):
    def check(value):
        from scaffold.gateway import big_model
        value = default if value is None else value
        if type(value) is not int or not low <= value <= high or (value - base) % step:
            raise big_model.Refused(f"expected an integer {low}..{high}" + (f" of the form {base}+n*{step}" if step > 1 else "") + f", got {value!r}")
        return value
    return check


def _file(value):
    from scaffold.gateway import big_model
    if not isinstance(value, str):
        raise big_model.Refused("expected an input file path")
    path = Path(value).resolve()
    if not path.is_relative_to(INPUT_ROOT.resolve()) or path.suffix.lower() not in IMAGE_SUFFIXES or not path.is_file():
        raise big_model.Refused(f"input must be an existing image under {INPUT_ROOT}: {value!r}")
    return str(path)


def _documents(value):
    from scaffold.gateway import big_model
    if not isinstance(value, list) or not 1 <= len(value) <= 64:
        raise big_model.Refused("documents must be a list of 1..64 texts")
    return [_text(4000)(v) for v in value]


SEED = _int(0, 2**31 - 1, 1)
SCHEMAS = {
    "comfy": {"prompt": _text(2000), "negative": _text(2000, "blurry, low quality"), "width": _int(256, 1536, 1024, 8),
              "height": _int(256, 1536, 1024, 8), "steps": _int(1, 60, 25), "seed": SEED},
    "video": {"prompt": _text(2000), "width": _int(256, 1280, 512, 64), "height": _int(256, 704, 320, 64),
              "frames": _int(17, 241, 49, 8, 17), "steps": _int(8, 50, 30), "seed": SEED},
    "music": {"caption": _text(500), "lyrics": _text(2000, "[Instrumental]"), "seconds": _int(5, 240, 15), "seed": SEED},
    "mesh": {"image": _file},
    "speech": {"text": _text(1000), "voice": _text(32, "af_heart")},
    "ocr": {"image": _file},
    "vision": {"image": _file, "question": _text(1000)},
    "rerank": {"query": _text(1000), "documents": _documents},
}


def validate(engine, job):
    from scaffold.gateway import big_model
    kind = _engine(engine)[0]
    schema = SCHEMAS[kind]
    if not isinstance(job, dict) or set(job) - set(schema):
        raise big_model.Refused(f"job for {engine} takes only: {', '.join(schema)}")
    out = {name: check(job.get(name)) for name, check in schema.items()}
    if kind == "speech" and not out["voice"].replace("_", "").isalnum():
        raise big_model.Refused("voice must be a preset voice id such as af_heart")
    if kind == "speech" and not any(p["path"].endswith(f"/voices/{out['voice']}.pt") for p in _pins(engine)):
        raise big_model.Refused(f"voice {out['voice']} has no pinned file")
    return out


def _engine(engine):
    from scaffold.gateway import big_model
    if engine not in ENGINES:
        raise big_model.Refused(f"unknown media engine {engine!r}; known: {', '.join(ENGINES)}")
    return ENGINES[engine]


# ---------------------------------------------------------------- state, processes, the card
def _data_dir():
    from scaffold.gateway import big_model
    return Path(big_model.declaration()[0]["data_path"])


def _state_path(engine):
    if PRIVATE_ROOT is not None:
        return PRIVATE_ROOT / "processes.json"
    return _data_dir() / (GPU_STATE if _engine(engine)[1] else f"hexgenie-media-{engine}.json")


def _read(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _holder():
    """The engine on the card. A pipeline may have started one of its own (pantheon3d) that only it lists: any card engine then stands in for it."""
    name = (_read(_data_dir() / GPU_STATE) or {}).get("model")
    return name if name in ENGINES else "sdxl-base-1.0"


def _lock(engine):
    from scaffold.gateway import vram_swap
    return vram_swap.tenant_lock() if _engine(engine)[1] else contextlib.nullcontext()


def _child_env(**extra):
    tmp = OUT_ROOT / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k != "HIVE_SWAP_OWNER" and not k.upper().endswith(("_TOKEN", "_KEY", "_SECRET"))}
    env.update(TEMP=str(tmp), TMP=str(tmp), HF_HOME="D:/hf-cache", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
               PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", NO_PROXY="127.0.0.1,localhost", **extra)
    if PRIVATE_ROOT is not None:
        # Resolve installed executables before this point; no creator inherits
        # a writable user profile, application directory or credential cache.
        home = OUT_ROOT / "home"
        roaming, local, cache = home / "roaming", home / "local", home / "cache"
        for path in (roaming, local, cache):
            path.mkdir(parents=True, exist_ok=True)
        env.update(HOME=str(home), USERPROFILE=str(home), HOMEDRIVE=home.drive,
                   HOMEPATH=str(home)[len(home.drive):], APPDATA=str(roaming), LOCALAPPDATA=str(local),
                   CUDA_CACHE_PATH=str(cache / "cuda"), XDG_CACHE_HOME=str(cache),
                   XDG_CONFIG_HOME=str(home / "config"), XDG_DATA_HOME=str(home / "data"),
                   HF_HOME=str(cache / "hf"), HF_HUB_CACHE="D:/hf-cache/hub",
                   HUGGINGFACE_HUB_CACHE="D:/hf-cache/hub",  # huggingface_hub < 0.20 (TripoSR) reads only this name
                   HF_TOKEN_PATH=str(home / "hf-token"), HF_HUB_DISABLE_IMPLICIT_TOKEN="1",
                   TORCH_HOME=str(cache / "torch"), MPLCONFIGDIR=str(cache / "mpl"),
                   GRADIO_ANALYTICS_ENABLED="False", HF_HUB_DISABLE_TELEMETRY="1",
                   DO_NOT_TRACK="1", PIP_NO_INDEX="1", HF_DATASETS_OFFLINE="1")
    return env


def _pins(engine):
    """Every pinned file this engine opens, from pins.yaml."""
    from scaffold.gateway import big_model
    pins = json.loads(PINS.read_text(encoding="utf-8"))["media_models"]
    local = pins["local"].get(engine)
    rows = [f for f in pins["files"] if f["group"] == PIN_GROUPS.get(engine)] + ([local, *local.get("extra_files", [])] if local else [])
    rows += [g for g in pins["generated"] if engine in g["engines"]]
    if not rows:
        raise big_model.Refused(f"{engine} has no pinned files")
    return [{"path": r.get("path") or r["file"], "size_bytes": r["bytes"], "sha256": r["sha256"]} for r in rows]


def _verify(engine):
    """Full SHA-256 once per file; later starts skip it while path, size, time and file id are unchanged."""
    from scaffold.gateway import big_model
    for pin in _pins(engine):
        big_model._verify_pack(pin, _data_dir() / "media-hashes" / f"{hashlib.sha256(pin['path'].encode()).hexdigest()[:24]}.json")


_job = None


def _tie(process):
    """Put a suspended child in a job object that Windows empties when this process ends, however it ends; then let it run."""
    global _job
    from scaffold.sandbox import runner
    try:
        if _job is None:
            _job = runner._create_job(1 << 20, 512)      # limits far above any engine: only kill-on-close matters here
        handle = int(process._handle)
        if not runner._k32().AssignProcessToJobObject(_job, handle) or ctypes.windll.ntdll.NtResumeProcess(ctypes.c_void_p(handle)):
            raise RuntimeError("could not tie the engine to this process; it was not started")
    except BaseException:
        process.kill()       # never leave a suspended orphan
        raise


def _spawn(command, cwd, env, log, tied=False):
    tied = tied and os.name == "nt"
    with open(log, "ab") as out:
        process = subprocess.Popen([str(c) for c in command], cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | (0x4 if tied else 0))    # CREATE_SUSPENDED
    if tied:
        _tie(process)
    return process


def _remember(path, state):
    """Keep every descendant seen so far on record, so a child is still ours after its parent is gone."""
    from scaffold.gateway import big_model
    known = {tuple(p) for p in state["procs"]}
    now = known | {tuple(p) for p in big_model._identities(big_model._tree(state["procs"]))}
    if now != known:
        state["procs"] = sorted(map(list, now))
        if path.exists():
            big_model._save(path, state)


class LowCommit(RuntimeError):
    """The protected system memory reserve would be lost."""


def _check_video_memory(engine):
    if engine == "ltx-2.5-22b-dev-int8":
        from .creator import COMMIT_GIB
        free = _commit_free_gib()
        need = COMMIT_GIB[engine]
        if free is None or free < need:
            raise LowCommit(f"LTX 2.5 needs {need} GiB of free memory commit before starting.")


def _check_commit(log):
    """Give up while the PC can still recover: a full commit charge takes other apps down."""
    free = _commit_free_gib()
    if free is not None and free < COMMIT_FLOOR_GIB:
        raise LowCommit(f"stopped the engine: only {free:.1f} GiB of memory commit left; see {log}")


def _kill(recorded):
    """Kill exactly the processes we recorded (pid + creation time) and their children."""
    import psutil
    from scaffold.gateway import big_model
    processes = big_model._tree(recorded)
    for p in processes:
        with contextlib.suppress(psutil.NoSuchProcess):
            p.kill()
    _, alive = psutil.wait_procs(processes, timeout=STOP_TIMEOUT_S)
    if alive:
        raise RuntimeError(f"media engine did not stop (pids {[p.pid for p in alive]}); everyday model NOT restored")


def _server(engine):
    """(port, command, cwd, env, health url) of an engine that runs as a server, else None."""
    kind = _engine(engine)[0]
    if kind == "comfy":
        out = OUT_ROOT / "comfy"
        (out / "user").mkdir(parents=True, exist_ok=True)      # ComfyUI refuses a missing --user-directory
        # Pinned copies of the models only save time, and with little memory commit free they are what makes _check_commit stop the engine (26 Dec).
        return (COMFY_PORT, [COMFY / ".venv/Scripts/python.exe", "main.py", "--listen", "127.0.0.1", "--port", str(COMFY_PORT),
                             "--disable-auto-launch", "--disable-pinned-memory", "--output-directory", out, "--temp-directory", out / "temp",
                             "--user-directory", out / "user", "--database-url", "sqlite:///:memory:",
                             # Windows counts card memory as commit too. GB of the card to leave free, for a day when others fill the memory.
                             "--vram-headroom", str(float(os.environ.get("HIVE_COMFY_HEADROOM_GB", 0))),
                             # On such a day models are read from their files, and our node puts the picture features of a mesh in one (27 Dec: these filled it).
                             *(["--fast-disk", "--extra-model-paths-config", PINS.parent / "pipelines/pantheon_3d/comfy_nodes.yaml"]
                               if float(os.environ.get("HIVE_COMFY_HEADROOM_GB", 0)) else [])],
                COMFY, _child_env(), f"http://127.0.0.1:{COMFY_PORT}/system_stats")
    if kind == "speech":
        return (VOICE_PORT, [VOICEBOX, "--host", "127.0.0.1", "--port", str(VOICE_PORT), "--data-dir", OUT_ROOT / "voicebox-data"],
                OUT_ROOT, _child_env(CUDA_VISIBLE_DEVICES="-1"), f"http://127.0.0.1:{VOICE_PORT}/health")
    return None


def _wait_ready(process, url, log, path, state):
    from scaffold.gateway import big_model
    deadline = time.monotonic() + READY_TIMEOUT_S
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"engine exited with code {process.returncode}; see {log}")
        _remember(path, state)
        _check_commit(log)
        with contextlib.suppress(OSError, ValueError):
            big_model._http_json(url, timeout=5)
            return
        time.sleep(1)
    raise RuntimeError(f"engine did not answer within {READY_TIMEOUT_S} s; see {log}")


def _start(engine, tied=False):
    """Caller holds the lock. tied: the engine must not outlive this process. From the saved state on, `stop` can undo everything, even if this process dies."""
    from scaffold.gateway import big_model, lms_lane, vram_swap
    gpu = _engine(engine)[1]
    path = _state_path(engine)
    if path.exists():
        raise big_model.Refused(f"already started or not cleanly stopped ({path}); run `stop` first")
    server = _server(engine)
    if server and big_model.port_open(server[0]):
        raise big_model.Refused(f"port {server[0]} is already in use by something this helper did not start; left alone")
    if gpu:
        if any(path.with_name(n).exists() for n in (big_model.STATE_NAME, lms_lane.STATE_NAME)):
            raise big_model.Refused("another member holds the card or was not cleanly stopped")
        vram_swap._check_priority()
        _check_video_memory(engine)
    _verify(engine)
    state = {"model": engine, "owner": os.environ.get("HIVE_SWAP_OWNER"), "procs": []}
    big_model._save(path, state)
    if gpu:
        try:
            vram_swap.unload_lmstudio()
        except BaseException:
            path.unlink()       # someone else's tenant: nothing was unloaded
            raise
    try:
        if server:
            OUT_ROOT.mkdir(parents=True, exist_ok=True)
            log = OUT_ROOT / f"{engine}-server.log"
            process = _spawn(server[1], server[2], server[3], log, tied)
            big_model._record(process, path, state)
            _wait_ready(process, server[4], log, path, state)
            _remember(path, state)
    except BaseException:
        _stop(engine)          # raises, and keeps the state file, when the everyday model cannot be restored
        raise


def _stop(engine):
    from scaffold.gateway import big_model, vram_swap
    path = _state_path(engine)
    state = _read(path)
    if state is None:
        return
    if path.name == GPU_STATE and state.get("creator_lease") == 1:
        from scaffold.gateway.creator_gpu import recover
        return recover(path, state)
    _kill(state.get("procs", []))
    if path.name == GPU_STATE:          # not the engine it names: see _holder
        free = vram_swap._wait_for_free(RESTORE_FREE_MIB)["free_mib"]
        if free < RESTORE_FREE_MIB:
            raise RuntimeError(f"only {free} MiB of the card is free, so something is still on it; everyday model NOT restored, "
                               f"state kept at {path}. Close it, then run `stop` again.")
        big_model.restore_everyday()
    path.unlink(missing_ok=True)


def start(engine, context=None):
    from scaffold.gateway import lms_lane
    if _engine(engine)[0] == "vision":
        _verify(engine)
        return lms_lane.start(engine, context or 4096)
    if _engine(engine)[0] in ("ocr", "rerank"):
        return None             # one-shot CPU tools: nothing to keep running
    with _lock(engine):
        _start(engine)


def _card_state():
    from scaffold.gateway import big_model
    path = _data_dir() / GPU_STATE
    if path.is_symlink() or (path.exists() and (not path.is_file() or path.stat().st_size > 64 * 1024)):
        raise big_model.Refused("Unexpected GPU state file. No recovery attempted.")
    row = _read(path)
    if row is None and not path.exists():
        return {}
    if not isinstance(row, dict) or not isinstance(row.get("model"), str):
        raise big_model.Refused("Invalid GPU state. No recovery attempted.")
    return row


def stop(engine=None):
    # Select the default holder and read any recovery record under a single
    # lock. An LMS stop must never race a newer creator reservation.
    from scaffold.gateway import big_model, lms_lane, vram_swap
    gpu = engine is None or _engine(engine)[1]
    with vram_swap.tenant_lock() if gpu else contextlib.nullcontext():
        if gpu:
            state = _card_state()
            if "creator_lease" in state:
                from scaffold.gateway.creator_gpu import recover
                if engine is not None and state.get("model") != engine:
                    raise big_model.Refused("The active creator changed. Check its status first.")
                return recover(_data_dir() / GPU_STATE, state)
            if engine is not None and _engine(engine)[0] == "vision":
                if state:
                    raise big_model.Refused("A different media engine holds the card.")
                return lms_lane._stop_locked(engine)
        engine = engine or _holder()
        if not _state_path(engine).exists():
            big_model.say("nothing was started by this helper; nothing to stop")
            return None
        _stop(engine)


def status(engine=None):
    """Read-only. A creator reservation is in use or awaiting explicit recovery."""
    from scaffold.gateway import big_model, lms_lane
    asked = engine
    if engine is None or _engine(engine)[1]:
        try:
            state = _card_state()
        except (ValueError, OSError, RuntimeError):
            return {"lane": "media", "started": True, "pids": [], "owner": None, "port_open": False,
                    "loaded": False, "healthy": False, "problems": ["Invalid GPU state. Recovery is blocked."]}
        if "creator_lease" in state:
            from scaffold.gateway.creator_gpu import status as creator_status
            return creator_status(state)
    engine = engine or _holder()
    if _engine(engine)[0] == "vision":
        return lms_lane.status(engine)
    saved = _read(_state_path(engine)) or {}
    server = _server(engine) if _engine(engine)[0] in ("comfy", "speech") else None
    pids = [p.pid for p in big_model._tree(saved.get("procs", []))]
    listening = bool(server) and big_model.port_open(server[0])
    problems = []
    if saved and asked and saved.get("model") != engine:
        problems.append(f"this helper holds {saved.get('model')}, not {engine}")
    elif saved and server and not (pids and listening):
        problems.append("the engine server is not running")
    by_hand = not saved and listening
    return {"lane": "media", "started": bool(saved), "pids": pids, "owner": saved.get("owner"), "port_open": by_hand,
            "loaded": saved.get("model") == engine, "healthy": (not problems) if saved or by_hand else None, "problems": problems}


# ---------------------------------------------------------------- one job
def _commit_free_gib():
    """Windows commit still available (what runs out before RAM does); None elsewhere."""
    if os.name != "nt":
        return None

    class MemoryStatus(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in
                    ("phys", "avail_phys", "commit", "avail_commit", "virtual", "avail_virtual", "extended")]

    memory = MemoryStatus(length=ctypes.sizeof(MemoryStatus))
    return memory.avail_commit / 2**30 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)) else None


def _wait(process, timeout, log, path, state):
    """Like process.wait, with the commit floor, and keeping the engine's children on record."""
    deadline = time.monotonic() + timeout
    while True:
        with contextlib.suppress(subprocess.TimeoutExpired):
            return process.wait(2)
        _remember(path, state)
        _check_commit(log)
        if time.monotonic() > deadline:
            raise subprocess.TimeoutExpired(process.args, timeout)


def _run_cli(engine, command, cwd, env, log, timeout):
    """A one-job engine process: it and every child are gone when this returns, raises, or this process dies."""
    import psutil
    from scaffold.gateway import big_model
    path = _state_path(engine)
    state = _read(path)
    process = _spawn(command, cwd, env, log, tied=True)
    if state is not None:
        big_model._record(process, path, state)
    else:
        state = {"procs": big_model._identities([psutil.Process(process.pid)])}
    try:
        code = _wait(process, timeout, log, path, state)
    finally:
        _kill(state["procs"])
    if code:
        raise RuntimeError(f"engine exited with code {code}; see {log}")


def _checkpoint_graph(engine, job, prefix):
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": CHECKPOINTS[engine]}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": job["prompt"], "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": job["negative"], "clip": ["1", 1]}},
        "4": {"class_type": "EmptyLatentImage", "inputs": {"width": job["width"], "height": job["height"], "batch_size": 1}},
        "5": {"class_type": "KSampler", "inputs": {"seed": job["seed"], "steps": job["steps"], "cfg": 6.5, "sampler_name": "dpmpp_2m",
              "scheduler": "karras", "denoise": 1.0, "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0]}},
        "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SaveImage", "inputs": {"images": ["6", 0], "filename_prefix": prefix}},
    }


def _job_comfy(engine, job, out):
    from scaffold.gateway import big_model
    base = f"http://127.0.0.1:{COMFY_PORT}"
    queued = big_model._http_json(f"{base}/prompt", {"prompt": _checkpoint_graph(engine, job, out.name)}, 60)["prompt_id"]
    deadline = time.monotonic() + 1800
    while time.monotonic() < deadline:
        record = big_model._http_json(f"{base}/history/{queued}", timeout=30).get(queued)
        if record:
            if record.get("status", {}).get("status_str") == "error":
                raise RuntimeError(f"ComfyUI job failed: {json.dumps(record['status'])[-600:]}")
            image = record["outputs"]["7"]["images"][0]
            made = (OUT_ROOT / "comfy" / image.get("subfolder", "") / image["filename"]).resolve()
            if not made.is_relative_to((OUT_ROOT / "comfy").resolve()):
                raise RuntimeError(f"ComfyUI named an output outside its folder: {made}")
            return Path(shutil.move(made, out / made.name))
        _check_commit(OUT_ROOT / f"{engine}-server.log")
        time.sleep(1)
    raise RuntimeError("ComfyUI job did not finish in 1800 s")


def _wan_settings(engine, job):
    if _engine(engine)[0] == "video":
        # Full Dev sampling without the distilled LoRA (the preset's 8-step default needs that extra 8.9 GB file).
        return {"model_type": "hive_ltx25_dev_int8", "prompt": job["prompt"], "resolution": f"{job['width']}x{job['height']}",
                "video_length": job["frames"], "num_inference_steps": job["steps"], "guidance_phases": 1, "sample_solver": "euler",
                "guidance_scale": 3.0, "audio_guidance_scale": 7.0, "alt_guidance_scale": 1.0, "alt_scale": 0.0, "seed": job["seed"]}
    return {"model_type": "ace_step_v1_5_turbo_lm_1_7b", "prompt": job["lyrics"], "alt_prompt": job["caption"], "audio_prompt_type": "",
            "duration_seconds": job["seconds"], "num_inference_steps": 8, "shift": 1.0, "guidance_scale": 1.0, "scheduler_type": "euler",
            "seed": job["seed"]}


def _job_wan(engine, job, out):
    _check_video_memory(engine)
    config = OUT_ROOT / "wan-config"      # our copy: a headless run never rewrites the owner's wgp_config.json
    config.mkdir(parents=True, exist_ok=True)
    if not (config / "wgp_config.json").exists():
        shutil.copyfile(WAN / "wgp_config.json", config / "wgp_config.json")
    settings = out / "settings.json"
    settings.write_text(json.dumps(_wan_settings(engine, job)), encoding="utf-8")
    command = [WAN / ".venv/Scripts/python.exe", "wgp.py", "--process", settings, "--output-dir", out, "--config", config]
    if engine == "ltx-2.5-22b-dev-int8":
        # Wan2GP profile 5 streams weights without reserving another pinned
        # copy in host RAM. A process option never rewrites the user's preset.
        command.extend(["--profile", "5"])
    _run_cli(engine, command, WAN, _child_env(), out / "engine.log", 7200)
    suffixes = (".mp4",) if _engine(engine)[0] == "video" else (".wav", ".mp3", ".flac", ".m4a", ".ogg")
    made = sorted((p for p in out.iterdir() if p.suffix.lower() in suffixes), key=lambda p: p.stat().st_mtime)
    if not made:
        raise RuntimeError(f"Wan2GP wrote no output; see {out / 'engine.log'}")
    return made[-1]


def _job_mesh(engine, job, out):
    model = Path(next(p["path"] for p in _pins(engine) if p["path"].endswith(".ckpt"))).parent     # the pinned folder, not a cache name
    _run_cli(engine, [TRIPO / ".venv/Scripts/python.exe", "run.py", job["image"], "--pretrained-model-name-or-path", model, "--no-remove-bg", "--output-dir", out,
                      "--model-save-format", "glb", "--device", "cpu"], TRIPO, _child_env(TORCH_FORCE_WEIGHTS_ONLY_LOAD="1"),    # model.ckpt: tensors only
             out / "engine.log", 1800)
    return out / "0" / "mesh.glb"


def _job_speech(engine, job, out):
    from scaffold.gateway import big_model, vram_swap
    base = f"http://127.0.0.1:{VOICE_PORT}"
    name = f"hive-{job['voice']}"
    profile = next((p for p in big_model._http_json(f"{base}/profiles", timeout=60) if p["name"] == name), None)
    profile = profile or big_model._http_json(f"{base}/profiles", {"name": name, "voice_type": "preset", "preset_engine": "kokoro",
                                                                   "preset_voice_id": job["voice"], "default_engine": "kokoro"}, 60)
    made = big_model._http_json(f"{base}/generate", {"profile_id": profile["id"], "text": job["text"], "engine": "kokoro"}, 300)
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        with vram_swap._NO_PROXY_OPENER.open(f"{base}/history/{made['id']}", timeout=60) as reply:
            record = json.loads(reply.read())
        if record.get("status") == "failed":
            raise RuntimeError(f"Voicebox failed: {record.get('error')}")
        if record.get("status") == "completed":
            path = out / "speech.wav"
            with vram_swap._NO_PROXY_OPENER.open(f"{base}/audio/{made['id']}", timeout=60) as audio:
                path.write_bytes(audio.read())
            return path
        _check_commit(OUT_ROOT / f"{engine}-server.log")
        time.sleep(1)
    raise RuntimeError("Voicebox did not finish in 600 s")


def _job_ocr(engine, job, out):
    _run_cli(engine, [TESSERACT, job["image"], out / "text", "-l", "eng"], out, _child_env(), out / "engine.log", 120)
    return out / "text.txt"


def _job_vision(engine, job, out):
    from scaffold.gateway import big_model
    image = Path(job["image"])
    kind = "jpeg" if image.suffix.lower() in (".jpg", ".jpeg") else image.suffix.lower()[1:]
    url = f"data:image/{kind};base64,{base64.b64encode(image.read_bytes()).decode()}"
    reply = big_model._http_json(f"http://127.0.0.1:{LMS_PORT}/v1/chat/completions", {
        "model": engine, "max_tokens": 1500, "temperature": 0.2,
        "messages": [{"role": "user", "content": [{"type": "text", "text": job["question"]},
                                                  {"type": "image_url", "image_url": {"url": url}}]}]}, 600)
    content = (reply["choices"][0]["message"].get("content") or "").strip()
    if not content:
        raise RuntimeError("the vision model answered with no text")
    path = out / "answer.txt"
    path.write_text(content, encoding="utf-8")
    return path


def rerank_local(job, *, stop, limit):
    """Run the one approved local CPU cross-encoder, without the Windows worker."""
    from . import local_reranker
    return local_reranker.rank(job, stop, limit)


def _job_rerank(engine, job, out):
    request = out / "job.json"
    request.write_text(json.dumps(job), encoding="utf-8")
    worker = Path(__file__).with_name("rerank_worker.py")
    _run_cli(engine, [COMFY / ".venv/Scripts/python.exe", "-I", "-B", worker, RERANK_DIR, request, out / "scores.json"],
             out, _child_env(CUDA_VISIBLE_DEVICES="-1", OMP_NUM_THREADS="3", MKL_NUM_THREADS="3"),
             out / "engine.log", 1800)
    return out / "scores.json"


JOBS = {"comfy": _job_comfy, "video": _job_wan, "music": _job_wan, "mesh": _job_mesh, "speech": _job_speech, "ocr": _job_ocr,
        "vision": _job_vision, "rerank": _job_rerank}


def run(engine, job):
    """One job. Returns {"engine", "output", "ai_generated", "load_s", "run_s"}; what we started is stopped again."""
    from scaffold.gateway import big_model, lms_lane
    kind, gpu, generated = _engine(engine)
    job = validate(engine, job)          # before anything is touched
    out = OUT_ROOT / engine / f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    out.mkdir(parents=True)
    keeps_running = kind in ("comfy", "video", "music", "mesh", "speech")
    began = time.monotonic()
    with _lock(engine) if kind != "vision" else contextlib.nullcontext():
        ours = False
        if keeps_running:
            state = _read(_state_path(engine))
            if state is None:
                _start(engine, tied=True)
                ours = True
            elif state["model"] != engine or state.get("owner") != os.environ.get("HIVE_SWAP_OWNER"):
                raise big_model.Refused(f"the card is held for {state['model']} by someone else")
        elif kind == "vision":
            now = lms_lane.status(engine)
            if not now["started"]:
                start(engine)
                ours = True
            elif not now["healthy"] or now["owner"] != os.environ.get("HIVE_SWAP_OWNER"):
                raise big_model.Refused(f"the card is held for something else: {now['problems'] or 'another owner'}")
        else:
            _verify(engine)
        loaded = time.monotonic()
        try:
            made = JOBS[kind](engine, job, out)
            ran = time.monotonic()
            if not made.is_file() or not made.stat().st_size:
                raise RuntimeError(f"no output at {made}")
        finally:
            if ours:
                lms_lane.stop() if kind == "vision" else _stop(engine)
    result = {"engine": engine, "output": made.as_posix(), "ai_generated": generated,
              "load_s": round(loaded - began, 1), "run_s": round(ran - loaded, 1)}
    (out / "result.json").write_text(json.dumps(result), encoding="utf-8")
    return result


def main(argv=None):
    from scaffold.gateway import big_model
    command, *rest = (argv if argv is not None else sys.argv[1:]) or ["status"]
    try:
        if command == "status":
            report = status(*rest[:1])
            print(json.dumps(report, indent=2))
            return 1 if report["healthy"] is False else 0
        if command == "start":
            start(*rest[:2])
        elif command == "stop":
            stop(rest[0] if rest else None)
        elif command == "run":
            source = Path(rest[1])
            if source.stat().st_size > 100_000:
                raise big_model.Refused("job file is too large")
            print(json.dumps(run(rest[0], json.loads(source.read_text(encoding="utf-8")))))
        else:
            print("usage: python -m scaffold.gateway.media_lane start|stop|status|run <engine> [context|job.json]", file=sys.stderr)
            return 2
    except (RuntimeError, OSError, ValueError, KeyError, IndexError) as exc:      # Refused and GpuBusy are RuntimeErrors
        big_model.say(f"failed: {exc!r}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
