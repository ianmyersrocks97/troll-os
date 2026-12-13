"""Positive child-environment allowlists for the S0-03 native gateway (no inherited provider keys).

Only names listed here (plus values built here) reach llama-swap / LiteLLM / cosign. Nothing is
copied from the host environment except a few OS variables listed in OS_PASSTHROUGH.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RT = ROOT / "runtime"
GW = RT / "gateway"
PY = RT / "python-no-build-s0-02-fix" / "Scripts"
LLAMA = RT / "tools" / "llama.cpp" / "b12977"
CUDART = RT / "tools" / "llama.cpp-cudart" / "b12977"
SWAP = RT / "tools" / "llama-swap" / "282" / "llama-swap.exe"
CRED_TARGET = "hexGenieOS/litellm/2026-12-12"
OS_PASSTHROUGH = ["SYSTEMROOT", "SystemDrive", "windir", "COMSPEC", "PATHEXT", "PROCESSOR_ARCHITECTURE",
                  "NUMBER_OF_PROCESSORS", "OS", "USERNAME", "COMPUTERNAME", "ProgramData", "CUDA_VISIBLE_DEVICES"]


def base_env(extra_path=()):
    """Fresh environment: OS basics + private HOME/TEMP under runtime/gateway + loopback-only proxy rules."""
    home, tmp = GW / "home", GW / "tmp"
    for d in (home, tmp, GW / "cwd", GW / "logs"):
        d.mkdir(parents=True, exist_ok=True)
    env = {k: os.environ[k] for k in OS_PASSTHROUGH if k in os.environ}
    sysroot = env.get("SYSTEMROOT", r"C:\Windows")
    env.update({
        "PATH": os.pathsep.join([*map(str, extra_path), sysroot + r"\System32", sysroot]),
        "TEMP": str(tmp), "TMP": str(tmp), "HOME": str(home), "USERPROFILE": str(home),
        "APPDATA": str(home / "AppData" / "Roaming"), "LOCALAPPDATA": str(home / "AppData" / "Local"),
        "NO_PROXY": "127.0.0.1,localhost", "PYTHONUTF8": "1", "PYTHONNOUSERSITE": "1", "DO_NOT_TRACK": "1",
    })
    return env


def swap_env():
    return base_env([LLAMA, CUDART])


def gateway_env(master_key, run_id):
    sys.path.insert(0, str(ROOT / "tools"))
    import telemetry  # parent-owned; imported read-only for its approved variable set
    env = base_env([PY])
    env.update({
        "LITELLM_MASTER_KEY": master_key,
        "LITELLM_LOCAL_MODEL_COST_MAP": "True",      # no GitHub cost-map fetch
        "LITELLM_TELEMETRY": "False", "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
        "CUSTOM_TIKTOKEN_CACHE_DIR": str(RT / "tiktoken-cache"), "TIKTOKEN_CACHE_DIR": str(RT / "tiktoken-cache"),
        "DISABLE_ADMIN_UI": "True",
    })
    env = telemetry.environment("HX-S0-03", "BUILD", "B", run_id, base=env)
    env.pop("CLAUDE_CODE_ENABLE_TELEMETRY", None)   # Claude Code switch; irrelevant to the gateway
    return env


def cosign_env():
    return base_env()
