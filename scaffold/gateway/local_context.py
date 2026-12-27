"""Short, CPU-only owner probes through the admitted Nanbeige / llama-swap lane.

No desktop server, prompt log or GPU tenant is reused. A loopback listener,
two bounded contexts and their per-run access token expire with the job.
"""
from __future__ import annotations

from contextlib import contextmanager, suppress
from contextvars import copy_context
import threading
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
import time

from scaffold.capabilities.core import Blocked
from scaffold.capabilities.execution import cancelled, stopped
from scaffold.capabilities.process_lease import launch

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
MODEL = "nanbeige4.3-3b"
PORT = 8080
ENDPOINT = f"http://127.0.0.1:{PORT}/v1"
BACKEND_PORT = 19286
MODEL_SHA = "13e6af49c47760a4f05cb438ca6d0828ff351f937e9f3fd78ae87a54b23c67d8"


def _admitted():
    from . import gwenv, big_model
    pins = json.loads((gwenv.ROOT / "pins.yaml").read_text("utf-8"))
    model = pins["models"]["nanbeige"]
    if model["status"] != "ADMITTED" or model["sha256"] != MODEL_SHA:
        raise Blocked("Recheck the local Nanbeige admission before starting it.")
    cache = gwenv.GW / "checked"
    manifest = json.loads(Path(__file__).with_name("nanbeige-members.json").read_text("utf-8"))
    groups = {"llama.cpp": gwenv.LLAMA, "llama-swap": gwenv.SWAP.parent, "llama.cpp-cudart": gwenv.CUDART}
    if set(manifest) != set(groups):
        raise Blocked("The CPU runtime inventory is incomplete.")
    libs = {}
    for key, directory in groups.items():
        record = manifest[key]
        if record["archive"] != pins["tools"][key]["sha256"] or pins["tools"][key]["status"] != "HASH_VERIFIED_INSTALLED":
            raise Blocked("The CPU runtime no longer matches the approved archive.")
        libs.update(record["members"])
    try:
        for directory in groups.values():
            for dll in directory.glob("*.dll"):
                if dll.name not in libs:
                    raise Blocked("An unlisted runtime library is present.")
        for name, (size, digest) in libs.items():
            stopped(cancelled)
            for directory in set(groups.values()):
                path = directory / name
                if path.exists():
                    big_model._verify_pack({"path":str(path), "size_bytes":size, "sha256":digest},
                                           cache / (directory.parent.name + "-" + name + ".json"))
            if not any((path/name).is_file() for path in groups.values()):
                raise Blocked("An admitted CPU runtime library is missing.")
        if not gwenv.SWAP.is_file() or not (gwenv.LLAMA / "llama-server.exe").is_file():
            raise Blocked("This device needs the installed llama-swap and llama.cpp pair.")
        big_model._verify_pack(model, cache / "nanbeige.json")
    except InterruptedError:
        raise
    except (OSError, big_model.Refused):
        raise Blocked("The local CPU pack is missing or has changed. No download was attempted.") from None
    return Path(model["path"]), gwenv


def _port_free(port):
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            raise Blocked("The local inference port is occupied. The existing service was left alone.") from None


def _config(server, model, token, auth, slots, threads):
    # All paths come from fixed pins and the private working directory.
    def quote(value):
        path = Path(value).as_posix()
        if any(c in path for c in "\"\r\n") or not Path(value).is_absolute():
            raise Blocked("The admitted install path is invalid.")
        return '"' + path + '"'
    cmd = (
        f'{quote(server)} --host 127.0.0.1 --port ' + chr(36) + '{PORT}'
        f' --api-key-file {quote(auth)} -m {quote(model)} --offline --alias {MODEL} --no-webui --no-warmup'
        f' --device none -ngl 0 --no-kv-offload --no-op-offload -t {threads} -c 4096 -np {slots}'
        ' --fit off --jinja --reasoning off --metrics'
    )
    return {"healthCheckTimeout": 300, "logLevel":"error", "startPort":BACKEND_PORT,
            "apiKeys":[token], "models":{MODEL:{"cmd":cmd, "ttl":90}}}


class Session:
    def __init__(self, key, process, slots, elapsed):
        self.key, self.process, self.slots, self.start_s = key, process, slots, elapsed

    def complete(self, prompt, *, schema=None, budget=64):
        """The router can only address this leased model. No tool execution or fallback."""
        import httpx
        from scaffold.v4_runtime.router import DirectRouter
        if self.process.poll() is not None:
            raise Blocked("The temporary local endpoint stopped.")
        stopped(cancelled)
        key = self.key
        class Authorized(httpx.HTTPTransport):
            def handle_request(self, request):
                if str(request.url) != ENDPOINT + "/chat/completions":
                    raise PermissionError("Unexpected model route.")
                request.headers["authorization"] = "Bearer " + key
                return super().handle_request(request)
        router = DirectRouter(endpoint=ENDPOINT, model=MODEL, timeout_s=330,
                              transport=Authorized(trust_env=False))
        body = router._build_local_body(prompt, MODEL, {"temperature":0, "max_tokens":budget,
                                                        "seed":91, "cache_prompt":False},
                                        response_schema=schema)
        before = time.monotonic()
        try:
            data = router._post_once(ENDPOINT + "/chat/completions", body)
        except httpx.HTTPStatusError as error:
            stopped(cancelled)
            raise Blocked(f"The local CPU lane refused the request (HTTP {error.response.status_code}).") from None
        except httpx.HTTPError:
            stopped(cancelled)
            raise Blocked("The local CPU lane did not respond within its budget.") from None
        stopped(cancelled)
        choice = data["choices"][0]
        text = choice["message"]["content"].strip()
        usage, t = data["usage"], data.get("timings", {})
        if not text or usage["completion_tokens"] <= 0 or usage["prompt_tokens"] <= 0:
            raise ValueError("Empty model answer.")
        return {"content":text,"prompt_tokens":usage["prompt_tokens"],"completion_tokens":usage["completion_tokens"],
                "prompt_ms":t.get("prompt_ms"),"decode_ms":t.get("predicted_ms"),
                "elapsed_s":round(time.monotonic()-before,4),"finish_reason":choice.get("finish_reason")}

    def residency(self):
        import psutil
        owner = psutil.Process(self.process.pid)
        servers = [p for p in owner.children(recursive=True) if p.name().lower() == "llama-server.exe"]
        if len(servers) != 1:
            raise Blocked("Could not verify a single CPU model process.")
        memory = servers[0].memory_info()
        return {"rss_bytes":memory.rss, "private_bytes":getattr(memory,"private",memory.rss),
                "slots":self.slots, "servers":len(servers), "context_total":4096, "gpu_layers":0}


@contextmanager
def _watch_stop(process):
    """Interrupt a blocking HTTP completion by closing its private router.

    The outer process lease then reaps the model and all descendants. No
    process is ever selected by name or by looking up a listening port.
    """
    closing = threading.Event()

    def watch():
        while not closing.wait(.1):
            if cancelled():
                with suppress(OSError):
                    process.kill()
                return

    monitor = threading.Thread(target=copy_context().run, args=(watch,), daemon=True)
    monitor.start()
    try:
        yield
    finally:
        closing.set()
        monitor.join(timeout=3)
        stopped(cancelled)


@contextmanager
def session(*, job_root, slots=1, threads=3, diagnostics=None):
    if os.name != "nt":
        raise Blocked("This device needs an independently admitted CPU inference pack.")
    if slots not in (1,2) or threads not in (2,3,4):
        raise ValueError("Use one or two CPU slots.")
    import httpx
    from . import big_model
    from .creator_worker import _owned_port
    if big_model.available_commit() < 10 << 30:
        raise Blocked("The CPU model needs at least 10 GiB of free memory commit.")
    for port in (PORT, BACKEND_PORT):
        _port_free(port)
    model, gw = _admitted()
    with tempfile.TemporaryDirectory(prefix="hx-cpu-", dir=job_root) as working:
        root = Path(working)
        token = secrets.token_urlsafe(39)
        config, auth = root/"config.yaml", root/"job.auth"
        auth.write_text(token+"\n",encoding="ascii")
        config.write_text(json.dumps(_config(gw.LLAMA/"llama-server.exe",model,token,auth,slots,threads)),encoding="utf-8")
        env = gw.swap_env()
        env.update(TEMP=working,TMP=working,HOME=working,USERPROFILE=working,
                   CUDA_VISIBLE_DEVICES="-1",HF_HUB_OFFLINE="1",GGML_CUDA_VISIBLE_DEVICES="")
        command = [gw.SWAP, "-listen", f"127.0.0.1:{PORT}", "-config", config]
        start = time.monotonic()
        stderr = diagnostics if diagnostics is not None else subprocess.DEVNULL
        # Windows may retain the image process's current directory after the
        # final process is signalled. No private files live in the stable cwd.
        with launch(command,gw.GW/"cwd",env,max_mib=8192,max_processes=6,stdout=stderr,stderr=stderr) as process:
            with httpx.Client(trust_env=False,timeout=2,follow_redirects=False) as client:
                while time.monotonic()-start < 60:
                    stopped(cancelled)
                    if process.poll() is not None:
                        raise Blocked("The admitted CPU router could not start.")
                    try:
                        response=client.get(ENDPOINT+"/models")
                    except httpx.TransportError:
                        time.sleep(.15)
                        continue
                    if response.status_code not in (401,403) or not _owned_port(process,PORT):
                        raise Blocked("The temporary inference endpoint failed its private access check.")
                    result=client.get(ENDPOINT+"/models",headers={"authorization":"Bearer "+token})
                    if not result.is_success or MODEL not in [m["id"] for m in result.json()["data"]]:
                        raise Blocked("The temporary inference endpoint did not list the admitted model.")
                    break
                else:
                    raise Blocked("The CPU router did not start in time.")
            with _watch_stop(process):
                yield Session(token,process,slots,round(time.monotonic()-start,3))
