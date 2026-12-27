"""Opt-in big-model lane `local-big`: Qwen4-35B-A3B NVFP4 on Basalt (127.0.0.1:10102, loopback only).

Served outside llama-swap under the owner's exception for Basalt only
(decisions/OWNER_2026-12-22_big_model.md, ruling 3). The everyday model (gpt-oss-20b on LM Studio)
and this one cannot both be resident on a 16 GB card: `start` unloads the everyday model and pays the
load (797 s measured from the hard drive), `stop` restores it. Nothing starts this at boot and no
default route points at it. `start` refuses until the model pack's pin status is ADMITTED.
The declaration is in pins.yaml: tools.basalt and models.qwen4-35b-a3b-nvfp4-basalt.

  python -m scaffold.gateway.big_model start|stop|status    (use the pinned runtime python: psutil)

`stop` is the way to stop any server this helper started, including one a dead HIVE run left behind (HIVE itself only stops the instance whose
HIVE_SWAP_OWNER token it can match). A server started without this helper is left alone: close it yourself.

Select it in code with `big_model.router()`; `DirectRouter()` alone never does.
"""
import ctypes
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

import psutil

from scaffold.gateway import gwenv, vram_swap

PINS_PATH = gwenv.ROOT / "pins.yaml"
EVERYDAY_URL = "http://127.0.0.1:1234/v1/chat/completions"
ADMITTED = "ADMITTED"
COMPLETION_TIMEOUT_S = 300
STOP_TIMEOUT_S = 30
POLL_S = 2
PROGRESS_S = 15
STATE_NAME = "hexgenie-local-big.json"       # in the data dir: one server per machine, any checkout
HASH_CACHE_NAME = "pack-hash-cache.json"


class Refused(RuntimeError):
    """A guard said no."""


def say(text):
    print(f"[local-big] {text}", flush=True)


def declaration():
    pins = json.loads(PINS_PATH.read_text(encoding="utf-8"))
    tool = pins["tools"]["basalt"]
    lane = tool["lane"]
    return tool, lane, pins["models"][lane["model_pin"]]


def router(**kwargs):
    """A DirectRouter pointed at the big model. The only way a request reaches it."""
    from scaffold.v4_runtime.router import LOCAL_ENDPOINTS, make_router
    lane = declaration()[1]
    kwargs.setdefault("timeout_s", 600)
    return make_router(endpoint=LOCAL_ENDPOINTS[lane["name"]], model=lane["model_id"], **kwargs)


def _state_path(tool):
    return Path(tool["data_path"]) / STATE_NAME


def port_open(port):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _http_json(url, body=None, timeout=10):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with vram_swap._NO_PROXY_OPENER.open(request, timeout=timeout) as response:
        return json.loads(response.read())


def _complete(url, model, timeout, **extra):
    reply = _http_json(url, {"model": model, "max_tokens": 16, **extra,
                             "messages": [{"role": "user", "content": "Reply with one word: ready"}]}, timeout)
    if not reply.get("choices"):
        raise RuntimeError(f"{model} returned no completion: {reply!r}"[:300])
    return reply["choices"][0]


def _health(lane):
    """The server's own /health, or None while it is absent or still loading (503)."""
    try:
        return _http_json(lane["base_url"].removesuffix("/v1") + "/health", timeout=5)
    except (OSError, ValueError):
        return None


def _live_problem(health, lane):
    """Why the live server is not the pinned one, or None."""
    if not health or health.get("loaded") is not True:
        return "server is not answering /health with loaded=true"
    if health.get("model") != lane["model_id"] or health.get("max_context") != lane["context_tokens"]:
        return (f"live server has model {health.get('model')!r} context {health.get('max_context')!r}, "
                f"pinned {lane['model_id']!r} {lane['context_tokens']}")
    return None


def _sha256(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _on_d(path):
    """Resolved, so a junction or link cannot smuggle a C: target in under a D: name."""
    return Path(path).resolve().drive.upper() == "D:"


def _verify_runtime(tool):
    """Pinned zip, pinned extras, every unzipped file byte-equal to its zip member, and nothing else there."""
    root = Path(tool["runtime_path"])
    pinned = {tool["archive"]: tool["archive_sha256"], **tool["binaries"]}
    for name, digest in pinned.items():
        if not (root / name).is_file() or _sha256(root / name) != digest:
            raise Refused(f"Basalt file missing or changed: {root / name}")
    expected = set(pinned)
    with zipfile.ZipFile(root / tool["archive"]) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            name = info.filename.split("/", 1)[1]        # drop the release's top folder
            expected.add(name)
            path = root / name
            if (not path.is_file() or path.stat().st_size != info.file_size
                    or _sha256(path) != hashlib.sha256(archive.read(info)).hexdigest()):
                raise Refused(f"Basalt file differs from the pinned release: {path}")
    extra = sorted({p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} - expected)
    if extra:
        raise Refused(f"unexpected files in the Basalt runtime: {extra[:5]}")
    python = tool["python"]
    for path, digest in ((python["path"], python["sha256"]), (python["base_path"], python["base_sha256"])):
        if not Path(path).is_file() or _sha256(path) != digest:
            raise Refused(f"pinned Python interpreter missing or changed: {path}")


def _verify_pack(pin, cache):
    """Full SHA-256 once; later starts skip it only while path, size, mtime_ns and file id all match."""
    path = Path(pin["path"])
    if not path.is_file():
        raise Refused(f"model pack missing: {path}")

    def identity():
        st = path.stat()
        return [str(path), st.st_size, st.st_mtime_ns, st.st_dev, st.st_ino, pin["sha256"]]

    before = identity()
    try:
        if json.loads(cache.read_text(encoding="utf-8")) == before:
            return
    except (OSError, ValueError):
        pass
    say(f"checking SHA-256 of {pin['size_bytes'] / 1e9:.1f} GB of weights (several minutes from a hard drive)")
    if before[1] != pin["size_bytes"] or _sha256(path) != pin["sha256"] or identity() != before:
        raise Refused(f"model pack changed: {path}")
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(before), encoding="utf-8")


def _check_disk(guards):
    free = shutil.disk_usage("C:/").free
    if free < guards["min_free_c_bytes"]:
        raise Refused(f"C: has {free / 1e9:.1f} GB free, need {guards['min_free_c_bytes'] / 1e9:.0f} GB")


def preflight(tool, lane, pack):
    """Every check that needs no side effect, so a refusal leaves the everyday model loaded."""
    if pack.get("status") != ADMITTED:
        raise Refused(f"model pack is not admitted (pin status {pack.get('status')!r}); see decisions/OWNER_2026-12-22_big_model.md")
    for path in (pack["path"], tool["runtime_path"], tool["data_path"]):
        if not _on_d(path):
            raise Refused(f"must be on D:, got {path}")
    _check_disk(lane["guards"])
    if port_open(lane["port"]):
        raise Refused(f"port {lane['port']} is already in use")
    _verify_runtime(tool)
    _verify_pack(pack, Path(tool["data_path"]) / HASH_CACHE_NAME)


def available_commit():
    """Bytes of commit charge still available (RAM + pagefile). psutil does not report it on Windows."""
    class Status(ctypes.Structure):     # MEMORYSTATUSEX
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (name, ctypes.c_ulonglong) for name in
            ("total_phys", "avail_phys", "total_commit", "avail_commit", "total_virt", "avail_virt", "extended")]

    status = Status(length=ctypes.sizeof(Status))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise ctypes.WinError()
    return status.avail_commit


def _check_memory(guards):
    """Run after the everyday model is out: that is the memory the big one will actually get."""
    for label, free, need in (("RAM", psutil.virtual_memory().available, guards["min_free_ram_bytes"]),
                              ("commit", available_commit(), guards["min_free_commit_bytes"])):
        if free < need:
            raise Refused(f"{free / 2**30:.1f} GiB {label} free, need {need / 2**30:.1f} GiB")
    vram = vram_swap._wait_for_free(guards["min_free_vram_mib"])["free_mib"]
    if vram < guards["min_free_vram_mib"]:
        raise Refused(f"{vram} MiB VRAM free, need {guards['min_free_vram_mib']} MiB")


def spawn(tool, lane, pack):
    """Start Basalt's server with the measured settings and every writable location on D:."""
    runtime, data = Path(tool["runtime_path"]), Path(tool["data_path"])
    home, tmp, logs = data / "home", data / "tmp", data / "logs"
    for folder in (home, tmp, logs):
        folder.mkdir(parents=True, exist_ok=True)
    env = gwenv.base_env()
    env.update({
        "USERPROFILE": str(home), "HOME": str(home),
        "APPDATA": str(home / "AppData/Roaming"), "LOCALAPPDATA": str(home / "AppData/Local"),
        "TEMP": str(tmp), "TMP": str(tmp), "TMPDIR": str(tmp),
        "HF_HOME": str(home / "hf"), "HF_HUB_OFFLINE": "1", "CUDA_CACHE_PATH": str(home / "cuda-cache"),
        "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1",
    })
    command = [tool["python"]["path"], "-B", str(runtime / tool["wrapper"]),
               "--model", str(Path(pack["path"])), "--engine-bin", str(runtime / tool["engine"]),
               "--host", "127.0.0.1", "--port", str(lane["port"]), "--alias", lane["model_id"],
               "--max-context", str(lane["context_tokens"]), *lane["args"]]
    with open(logs / "local-big.log", "ab") as log:
        return subprocess.Popen(command, cwd=runtime, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))


def _tree(recorded):
    """The processes we started that still exist. Creation time guards against PID reuse."""
    found = {}
    for pid, created in recorded:
        try:
            process = psutil.Process(pid)
            if abs(process.create_time() - created) > 0.01:
                continue
            for p in [process, *process.children(recursive=True)]:
                found[p.pid] = p
        except psutil.NoSuchProcess:
            pass
    return list(found.values())


def _identities(processes):
    out = []
    for p in processes:
        try:
            out.append([p.pid, p.create_time()])
        except psutil.NoSuchProcess:
            pass
    return out


def _save(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".new")
    temporary.write_text(json.dumps(state), encoding="utf-8")
    os.replace(temporary, path)


def _record(process, path, state):
    """Save the child's identity before waiting on anything. A child we cannot record is killed."""
    try:
        state["procs"] = _identities([psutil.Process(process.pid)])
        _save(path, state)
    except BaseException:
        try:
            for child in psutil.Process(process.pid).children(recursive=True):
                child.kill()
        except psutil.NoSuchProcess:
            pass
        process.kill()
        process.wait(STOP_TIMEOUT_S)
        raise


def _unrecorded(tool, lane, state_path):
    """Our server when `start` died between Popen and saving its PID, whether or not its port is open yet.

    Only a process running the pinned wrapper on our port, created after the state file, qualifies.
    """
    wrapper = os.path.normcase(str(Path(tool["runtime_path"]) / tool["wrapper"]))
    since, port, found = state_path.stat().st_mtime - 2, str(lane["port"]), []
    for p in psutil.process_iter():
        try:
            command = p.cmdline()
            if (wrapper in map(os.path.normcase, command) and "--port" in command[:-1]
                    and command[command.index("--port") + 1] == port and p.create_time() >= since):
                found.append(p)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return _identities(found)


def _kill(recorded, tool, lane, state_path):
    """Stop exactly the processes we started and their children, then confirm the port closed."""
    port = lane["port"]
    recorded = recorded or _unrecorded(tool, lane, state_path)
    if not recorded and port_open(port):
        raise RuntimeError(f"no process is recorded but port {port} is open: the big model may still be running. "
                           f"Everyday model NOT restored; state kept at {state_path}. Close that server, "
                           "then run `stop` again.")
    processes = _tree(recorded)
    for p in processes:
        try:
            p.kill()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(processes, timeout=STOP_TIMEOUT_S)
    deadline = time.monotonic() + STOP_TIMEOUT_S
    while port_open(port) and time.monotonic() < deadline:
        time.sleep(0.5)
    if alive or port_open(port):
        raise RuntimeError(f"big model did not stop (pids {[p.pid for p in alive]}, port {port} "
                           f"{'open' if port_open(port) else 'closed'}); everyday model NOT restored")


def lms_loaded():
    """What LM Studio holds right now (`lms ps`), without touching it."""
    return json.loads(vram_swap._run_lms("ps", "--json"))


def restore_everyday():
    say("restoring the everyday model")
    model = vram_swap.INCIDENT_MODEL
    mine = next((r for r in lms_loaded() if r.get("identifier") == model), None)
    wanted = (vram_swap.INCIDENT_CONTEXT, vram_swap.INCIDENT_PARALLEL)
    if mine and mine.get("status") == "idle" and (mine.get("contextLength"), mine.get("parallel")) != wanted:
        vram_swap._run_lms("unload", model)       # a just-in-time load with other settings
        mine = None
    if not mine:
        vram_swap.restore_lmstudio()
    if not port_open(urllib.parse.urlsplit(EVERYDAY_URL).port):      # LM Studio restarted itself meanwhile; its server does not come back alone
        vram_swap._run_lms("server", "start")
    _complete(EVERYDAY_URL, model, COMPLETION_TIMEOUT_S)
    say(f"everyday model {model} is loaded and answering")


def _wait_ready(process, lane, path, state):
    """Wait for /health loaded=true, check it is the pinned server, then require one real completion."""
    start = said = time.monotonic()
    while True:
        if process.poll() is not None:
            raise RuntimeError(f"Basalt exited during load with code {process.returncode}")
        health = _health(lane)
        if health and health.get("loaded") is True:
            break
        now = time.monotonic()
        if now - start > lane["load_timeout_s"]:
            raise RuntimeError(f"model did not load within {lane['load_timeout_s']} s")
        procs = _identities(_tree(state["procs"]))
        if procs and procs != state["procs"]:
            state["procs"] = procs
            _save(path, state)
        if now - said >= PROGRESS_S:
            said = now
            say(f"still loading: {now - start:.0f} s of about {lane['measured_2026_12_22']['load_seconds']} s")
        time.sleep(POLL_S)
    problem = _live_problem(health, lane)
    if problem:
        raise Refused(problem)
    message = _complete(lane["base_url"] + "/chat/completions", lane["model_id"], COMPLETION_TIMEOUT_S,
                        chat_template_kwargs={"enable_thinking": False}).get("message") or {}
    if not (message.get("content") or message.get("reasoning_content")):
        raise RuntimeError("the big model answered with an empty completion")


def start():
    tool, lane, pack = declaration()
    path = _state_path(tool)
    with vram_swap.tenant_lock():
        if path.exists():
            raise Refused(f"already started or not cleanly stopped ({path}); run `stop` first")
        if path.with_name("hexgenie-media-lane.json").exists():
            raise Refused("a media engine holds the card or was not cleanly stopped")
        vram_swap._check_priority()
        preflight(tool, lane, pack)
        state = {"procs": [], "owner": os.environ.get("HIVE_SWAP_OWNER")}   # who asked for this instance; None = by hand
        _save(path, state)   # from here on `stop` can restore, even if this process dies
        untouched = False
        try:
            say("unloading the everyday model")
            try:
                vram_swap.unload_lmstudio()
            except vram_swap.GpuBusy:
                untouched = True     # someone else's tenant: nothing was unloaded
                raise
            if port_open(8080):
                vram_swap.unload_llama_swap()
            _check_memory(lane["guards"])
            process = spawn(tool, lane, pack)
            _record(process, path, state)
            _wait_ready(process, lane, path, state)
            state["procs"] = _identities(_tree(state["procs"]))
            _save(path, state)
            if lms_loaded():
                raise Refused("LM Studio loaded a model while the big one was loading; both cannot stay resident")
            _check_disk(lane["guards"])      # the pagefile may have grown during the load
        except BaseException:
            if untouched:
                path.unlink()
                raise
            say("start failed; undoing")
            _kill(state["procs"], tool, lane, path)     # raises and keeps the state file if it survives
            restore_everyday()                          # a failure here also keeps it, so `stop` can retry
            path.unlink(missing_ok=True)
            raise
    say(f"ready at {lane['base_url']} model {lane['model_id']}; `stop` restores the everyday model")


def stop():
    tool, lane, _ = declaration()
    path = _state_path(tool)
    with vram_swap.tenant_lock():
        if not path.exists():
            say("not started by this helper; nothing to stop"
                + (f" (port {lane['port']} is in use by something else, left alone)"
                   if port_open(lane["port"]) else ""))
            return
        say("stopping the big model")
        _kill(json.loads(path.read_text(encoding="utf-8"))["procs"], tool, lane, path)
        restore_everyday()
        path.unlink()


def status():
    """Read-only. `healthy` is None when the lane is simply off."""
    tool, lane, _ = declaration()
    path = _state_path(tool)
    saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    recorded = saved.get("procs", [])
    pids = [p.pid for p in _tree(recorded)]
    listening = port_open(lane["port"])
    problems, loaded = [], None
    try:
        loaded = [r.get("identifier") for r in lms_loaded()]
    except (OSError, ValueError, RuntimeError) as exc:
        problems.append(f"LM Studio inventory unavailable: {exc}")
    active = path.exists() or listening
    if active:
        if loaded and (listening or pids):
            problems.append(f"both models resident: LM Studio holds {loaded} while the big model is up")
        problem = _live_problem(_health(lane) if listening else None, lane)
        if problem:
            problems.append(problem)
        if not path.exists():
            problems.append(f"port {lane['port']} is open but this helper did not start it")
    return {"lane": lane["name"], "started": path.exists(), "pids": pids,
            "procs": recorded, "owner": saved.get("owner"), "port_open": listening,
            "lm_studio": loaded, "healthy": not problems if active else None, "problems": problems,
            "gpu": vram_swap.status()["vram"]}


def _asked_problem(asked, lane):
    """HIVE calls `start <model id> <context>`. A different pin on its side is refused here, before anything is unloaded, not after a long load."""
    want = [lane["model_id"], str(lane["context_tokens"])]
    return None if asked in ([], want) else f"asked for {' '.join(asked)}, this lane serves {' '.join(want)}: align the HIVE roster and pins.yaml"


def main(argv=None):
    command = (argv if argv is not None else sys.argv[1:]) or ["status"]
    if command[0] not in ("start", "stop", "status"):
        print("usage: python -m scaffold.gateway.big_model [start|stop|status]", file=sys.stderr)
        return 2
    try:
        if command[0] == "status":
            report = status()
            print(json.dumps(report, indent=2))
            return 1 if report["healthy"] is False else 0
        if command[0] == "start" and (problem := _asked_problem(command[1:], declaration()[1])):
            raise Refused(problem)
        {"start": start, "stop": stop}[command[0]]()
    except (RuntimeError, OSError) as exc:      # Refused and GpuBusy are RuntimeErrors
        say(f"failed: {exc}")
        return 1
    except KeyboardInterrupt:
        left = _state_path(declaration()[0]).exists()
        say("interrupted; " + ("cleanup is not finished: run `stop` to restore the everyday model" if left
                               else "nothing is left to clean up"))
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
