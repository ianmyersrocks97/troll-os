"""Positive child-environment allowlists for the S0-03 native gateway (no inherited provider keys).

Only names listed here (plus values built here) reach llama-swap / LiteLLM / cosign. Nothing is
copied from the host environment except the shared OS-name allowlist. Gateway
HOME/TEMP/PATH are then replaced with the dedicated runtime locations.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_ENV_RT = os.environ.get("HEXGENIE_RUNTIME_ROOT", "").strip()
# Pinned tools (python runtime, llama.cpp, llama-swap, tiktoken cache) live in a runtime tree.
# Order: explicit HEXGENIE_RUNTIME_ROOT, then this checkout's runtime/ when its tools/ exist,
# then the shared hexGenieOS runtime. GW stays under ROOT either way, so unified-v3's pids.json,
# logs/, home/, tmp/ and cwd/ never collide with D:/Plans/hexGenieOS/runtime/gateway.
RT = (Path(_ENV_RT) if _ENV_RT
      else ROOT / "runtime" if (ROOT / "runtime" / "tools").exists()
      else Path("D:/Plans/hexGenieOS/runtime"))
GW = ROOT / "runtime" / "gateway"
PY = RT / "python-no-build-s0-02-fix" / "Scripts"
LLAMA = RT / "tools" / "llama.cpp" / "b12977"
CUDART = RT / "tools" / "llama.cpp-cudart" / "b12977"
SWAP = RT / "tools" / "llama-swap" / "282" / "llama-swap.exe"
CRED_TARGET = "hexGenieOS/litellm/2026-12-12"
sys.path.insert(0, str(ROOT / "tools"))
import telemetry


def base_env(extra_path=()):
    """Fresh environment: OS basics + private HOME/TEMP under runtime/gateway + loopback-only proxy rules."""
    home, tmp = GW / "home", GW / "tmp"
    for d in (home, tmp, GW / "cwd", GW / "logs"):
        d.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in telemetry.os_environment().items()
           if k.upper() not in {"HOMEDRIVE", "HOMEPATH"}}
    sysroot = next((v for k, v in env.items() if k.upper() == "SYSTEMROOT"), r"C:\Windows")
    env.update({
        "PATH": os.pathsep.join([*map(str, extra_path), sysroot + r"\System32", sysroot]),
        "TEMP": str(tmp), "TMP": str(tmp), "TMPDIR": str(tmp), "HOME": str(home), "USERPROFILE": str(home),
        "APPDATA": str(home / "AppData" / "Roaming"), "LOCALAPPDATA": str(home / "AppData" / "Local"),
        "NO_PROXY": "127.0.0.1,localhost", "PYTHONUTF8": "1", "PYTHONNOUSERSITE": "1", "DO_NOT_TRACK": "1",
    })
    return env


def swap_env():
    return base_env([LLAMA, CUDART])


def gateway_env(master_key, run_id):
    env = base_env([PY])
    env = telemetry.environment("HX-S0-03", "BUILD", "B", run_id, base=env)
    env.update({
        "LITELLM_MASTER_KEY": master_key,
        "LITELLM_LOCAL_MODEL_COST_MAP": "True",      # no GitHub cost-map fetch
        "LITELLM_TELEMETRY": "False", "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
        "CUSTOM_TIKTOKEN_CACHE_DIR": str(RT / "tiktoken-cache"), "TIKTOKEN_CACHE_DIR": str(RT / "tiktoken-cache"),
        "DISABLE_ADMIN_UI": "True",
    })
    env.pop("CLAUDE_CODE_ENABLE_TELEMETRY", None)   # Claude Code switch; irrelevant to the gateway
    return env


def cosign_env():
    return base_env()
