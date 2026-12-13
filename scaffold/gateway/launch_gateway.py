"""S0-03 launcher: native Windows llama-swap (127.0.0.1:8080) + LiteLLM (127.0.0.1:4000).

  python launch_gateway.py preflight        # verifier PASS + hashes + fresh OSV/cosign -> evidence
  python launch_gateway.py swap|gateway     # start one detached child with its own env allowlist
  python launch_gateway.py status|stop      # stop kills only recorded PIDs whose image path matches

The master key is created once in Windows Credential Manager (target hexGenieOS/litellm/2026-12-12),
read only to build the child's env, and never printed. Run with the pinned runtime python.
"""
import json
import secrets
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gwenv  # noqa: E402
import hive_wincred  # noqa: E402

ROOT, GW = gwenv.ROOT, gwenv.GW
PIDS = GW / "pids.json"
CFG = ROOT / "scaffold" / "config"


def _pids():
    return json.loads(PIDS.read_text()) if PIDS.exists() else {}


def _spawn(name, argv, env):
    stamp = time.time_ns()
    log = GW / "logs" / f"{name}-{stamp}.log"
    with log.open("xb") as f:
        p = subprocess.Popen(argv, cwd=GW / "cwd", env=env, stdin=subprocess.DEVNULL, stdout=f, stderr=f,
                             creationflags=0x08000000 | 0x00000200)  # NO_WINDOW | NEW_PROCESS_GROUP
    pids = _pids()
    pids[name] = {"pid": p.pid, "exe": str(argv[0]), "log": str(log), "argv": [str(a) for a in argv],
                  "env_names": sorted(env), "started": time.time()}
    PIDS.write_text(json.dumps(pids, indent=2))
    return p, log


def master_key():
    key = hive_wincred.read(gwenv.CRED_TARGET)
    if key is None:
        key = "sk-hexgenie-" + secrets.token_urlsafe(32)
        hive_wincred.create(gwenv.CRED_TARGET, key, "hexGenieOS local LiteLLM gateway key (no provider access)")
    return key


def _wait(url, secs, headers=None):
    for _ in range(int(secs * 2)):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=2) as r:
                return r.status
        except Exception:
            time.sleep(.5)
    return None


def start_swap():
    p, log = _spawn("llama-swap", [gwenv.SWAP, "-listen", "127.0.0.1:8080", "-config", CFG / "llama-swap.yaml"],
                    gwenv.swap_env())
    print(json.dumps({"pid": p.pid, "log": str(log), "listening": _wait("http://127.0.0.1:8080/v1/models", 30)}))


def start_gateway():
    run_id = "gateway-" + str(time.time_ns())
    argv = [gwenv.PY / "python.exe", "-I", "-X", "utf8", "-c",
            "from litellm.proxy.proxy_cli import run_server; run_server()",
            "--config", CFG / "litellm.config.yaml", "--host", "127.0.0.1", "--port", "4000"]
    p, log = _spawn("litellm", argv, gwenv.gateway_env(master_key(), run_id))
    print(json.dumps({"pid": p.pid, "log": str(log), "run_id": run_id,
                      "liveliness": _wait("http://127.0.0.1:4000/health/liveliness", 120)}))


def stop(only=None):
    import ctypes
    for name, rec in _pids().items():
        if only and name != only:
            continue
        h = ctypes.windll.kernel32.OpenProcess(0x1000 | 0x0001, False, rec["pid"])  # QUERY_LIMITED | TERMINATE
        if not h:
            print(name, "not running"); continue
        buf = ctypes.create_unicode_buffer(1024); n = ctypes.c_ulong(1024)
        ctypes.windll.kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n))
        if Path(buf.value).resolve() == Path(rec["exe"]).resolve():
            # venv python.exe is a shim that spawns the real interpreter: end the whole tree, by PID only
            subprocess.run(["taskkill", "/PID", str(rec["pid"]), "/T", "/F"],
                           capture_output=True, env=gwenv.telemetry.os_environment())
            print(name, "stopped", rec["pid"])
        else:
            print(name, "pid reused by", buf.value, "- not touched")
        ctypes.windll.kernel32.CloseHandle(h)


def preflight():
    import prelaunch_check
    print(json.dumps(prelaunch_check.run(), indent=2))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    {"preflight": preflight, "swap": start_swap, "gateway": start_gateway, "stop": lambda: stop(sys.argv[2] if len(sys.argv) > 2 else None),
     "status": lambda: print(json.dumps(_pids(), indent=2))}[cmd]()
