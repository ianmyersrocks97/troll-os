"""Loopback local-LLM endpoint fallback (llama-swap :8080 when LM Studio :1234 is offline)
and lightweight GPU-lease pre-yield notification hooks for the Sandbox WebGL2 client.

Strictly loopback-only (127.0.0.1 / localhost), zero proxy, zero external traffic.
"""
from __future__ import annotations

import contextlib
import json
import socket
import threading
import time
import urllib.parse
import urllib.request
from typing import Any, Callable

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

LLAMA_SWAP_BASE = "http://127.0.0.1:8080"
LLAMA_SWAP_V1 = f"{LLAMA_SWAP_BASE}/v1"
DEFAULT_SWAP_MODEL = "local-second"

_HOOK_LOCK = threading.Lock()
_GPU_LEASE_HOOKS: list[Callable[[dict[str, Any]], None]] = []
_GPU_LEASE_DEPTH = 0


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise PermissionError(f"refusing redirect from loopback endpoint to {newurl!r}")


_NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirectHandler())


def register_gpu_lease_hook(fn: Callable[[dict[str, Any]], None]) -> Callable[[], None]:
    """Register a thread-safe listener for heavy GPU lease transitions (requested / released)."""
    with _HOOK_LOCK:
        _GPU_LEASE_HOOKS.append(fn)

    def _unregister() -> None:
        with _HOOK_LOCK:
            with contextlib.suppress(ValueError):
                _GPU_LEASE_HOOKS.remove(fn)

    return _unregister


def is_gpu_lease_active() -> bool:
    """True while one or more nested GPU leases are currently held."""
    with _HOOK_LOCK:
        return _GPU_LEASE_DEPTH > 0


def notify_gpu_lease(phase: str, *, engine: str, need_mib: int = 0) -> None:
    """Ref-counted broadcast of GPU lease transitions (emits only on 0->1 and 1->0)."""
    global _GPU_LEASE_DEPTH
    is_req = phase == "requested"
    with _HOOK_LOCK:
        if is_req:
            _GPU_LEASE_DEPTH += 1
            emit = _GPU_LEASE_DEPTH == 1
        else:
            if _GPU_LEASE_DEPTH == 0:
                return
            _GPU_LEASE_DEPTH -= 1
            emit = _GPU_LEASE_DEPTH == 0
        hooks = list(_GPU_LEASE_HOOKS) if emit else []
    if not emit:
        return
    event = {
        "type": "gpu_lease",
        "phase": "requested" if is_req else "released",
        "engine": str(engine)[:64],
        "need_mib": int(need_mib),
        "ts": time.time(),
    }
    for fn in hooks:
        try:
            fn(event)
        except Exception:  # noqa: BLE001 - notification must never abort a lease
            pass


def loopback_port_open(endpoint: str | None, *, timeout_s: float = 0.08) -> bool:
    """Fast loopback TCP reachability check (<80ms) before committing a route to an offline port."""
    if not endpoint or not isinstance(endpoint, str):
        return False
    parsed = urllib.parse.urlparse(endpoint)
    host = (parsed.hostname or "").lower()
    if host not in ("127.0.0.1", "localhost", "::1") or not parsed.port:
        return False
    target_host = "127.0.0.1" if host == "localhost" else host
    try:
        with socket.create_connection((target_host, parsed.port), timeout=timeout_s):
            return True
    except OSError:
        return False


def probe_llama_swap(*, base: str = LLAMA_SWAP_BASE, timeout_s: float = 0.6) -> dict[str, Any] | None:
    """Return {'endpoint', 'model', 'loaded_models', 'available_models'} when llama-swap :8080 is live."""
    parsed = urllib.parse.urlsplit(str(base or "").strip().rstrip("/"))
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost", "::1") or parsed.username or parsed.password:
        return None
    if not loopback_port_open(base, timeout_s=0.08):
        return None
    wire_host = "[::1]" if parsed.hostname == "::1" else "127.0.0.1"
    port = parsed.port or 8080
    origin = f"http://{wire_host}:{port}"
    url = origin + "/v1/models"
    try:
        with _NO_PROXY.open(url, timeout=timeout_s) as resp:
            if resp.status != 200:
                return None
            payload = json.loads(resp.read(256 * 1024).decode("utf-8", errors="replace"))
    except Exception:  # noqa: BLE001
        return None
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not rows:
        return None
    loaded: list[str] = []
    available: list[str] = []
    for item in rows:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        mid = item["id"]
        available.append(mid)
        status = item.get("status")
        if isinstance(status, dict) and status.get("value") == "loaded":
            loaded.append(mid)
    chosen = loaded[0] if loaded else (DEFAULT_SWAP_MODEL if DEFAULT_SWAP_MODEL in available else available[0])
    return {
        "endpoint": base.rstrip("/") + "/v1",
        "model": chosen,
        "loaded_models": loaded,
        "available_models": available,
    }


def resolve_live_choice(choice: dict[str, Any] | None) -> dict[str, Any]:
    """Keep `choice` when its loopback port is live; otherwise fall back to live llama-swap (:8080)."""
    if isinstance(choice, dict):
        endpoint = choice.get("endpoint")
        model = choice.get("model")
        if model and loopback_port_open(endpoint):
            return choice
        # Respect explicit swap-in-progress / gpu-held refusal reasons from gpu_swap.interactive.
        if model is None and choice.get("reason") in (
            "swap_in_progress",
            "gpu_held_outside_hive",
            "gpu_held_by_unapproved_model",
        ):
            return choice
    swap = probe_llama_swap()
    if swap is not None:
        return {
            "backend": swap["model"],
            "endpoint": swap["endpoint"],
            "model": swap["model"],
            "reason": "llama_swap_live_fallback",
            "preferred": swap["model"],
            "role": "local-swap",
            "request_extra": {},
        }
    return choice if isinstance(choice, dict) else {
        "endpoint": LLAMA_SWAP_V1,
        "model": DEFAULT_SWAP_MODEL,
        "reason": "local_fallback_default",
        "preferred": None,
    }
