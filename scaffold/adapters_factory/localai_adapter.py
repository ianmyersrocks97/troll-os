"""Loopback-only LocalAI inference adapter (Wave 2 / W2-2).

Charter §12 annotations:
- HANDSFREE_LEVEL = "H0"
- DATA_CLASS_MAX = "P0" (strictly loopback; zero remote egress, $0 cost)
- Storage guard: refuses C:, UNC, and device paths; model weights live under D:\\Models\\localai.
- Respects vram_swap.is_voice_priority_active() (Charter M6) and router token caps (2048/768).
- Zero installs, zero downloads, zero image pulls.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from scaffold.v4_runtime.router import (
    LOOPBACK_HOSTS,
    MAX_LOCAL_INPUT_TOKENS,
    MAX_LOCAL_OUTPUT_TOKENS,
    RETIRED_LITELLM_PORT,
    job_of,
)

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"
DEFAULT_LOCALAI_PORT = 18710
DEFAULT_LOCALAI_BASE_URL = f"http://127.0.0.1:{DEFAULT_LOCALAI_PORT}/v1"
DEFAULT_LOCALAI_MODEL_ROOT = Path("D:/Models/localai")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a: Any, **k: Any) -> None:
        return None


def validate_localai_base_url(base_url: str) -> str:
    """Permit strictly http:// loopback URLs and refuse retired :4000."""
    p = urllib.parse.urlsplit(str(base_url).strip())
    if p.scheme != "http" or p.hostname not in LOOPBACK_HOSTS or p.username or p.password:
        raise PermissionError(f"LocalAI refuses non-loopback endpoint {base_url!r}")
    if p.port == RETIRED_LITELLM_PORT:
        raise PermissionError("LocalAI refuses retired LiteLLM port :4000")
    return str(base_url).rstrip("/")


def validate_localai_model_root(path: str | Path) -> Path:
    """Refuse C:, UNC, and extended/device paths for LocalAI model storage."""
    raw = str(path).strip()
    if not raw:
        raise PermissionError("LocalAI refuses empty model storage path")
    if raw.startswith("\\\\") or raw.startswith("//") or raw.startswith("\\\\?\\") or raw.startswith("\\\\.\\"):
        raise PermissionError(f"LocalAI refuses UNC/device model storage path: {raw!r}")
    if len(raw) >= 2 and raw[1] == ":" and raw[0].upper() == "C":
        raise PermissionError(f"LocalAI refuses model storage path on C: ({raw!r}); use D:\\Models\\localai")
    if len(raw) >= 2 and raw[1] == ":" and raw[0].upper() != "D":
        raise PermissionError(f"LocalAI requires local D: model storage path (got {raw!r})")
    resolved = Path(raw).resolve()
    res_str = str(resolved)
    if res_str.startswith("\\\\") or (len(res_str) >= 2 and res_str[1] == ":" and res_str[0].upper() != "D"):
        raise PermissionError(f"LocalAI resolved model storage path must be on D: (got {res_str!r})")
    return resolved


class LocalAIAdapter:
    """Loopback OpenAI-compatible client for an external LocalAI sidecar on 127.0.0.1:18710."""

    def __init__(
        self,
        base_url: str = DEFAULT_LOCALAI_BASE_URL,
        *,
        model_root: str | Path = DEFAULT_LOCALAI_MODEL_ROOT,
        timeout_s: float = 30.0,
        opener: Any = None,
        voice_priority_check: Callable[[], bool] | None = None,
        membrane: Any = None,
        gpu_lease_check: Callable[[], bool] | None = None,
    ):
        self.base_url = validate_localai_base_url(base_url)
        self.model_root = validate_localai_model_root(model_root)
        self.timeout_s = float(timeout_s)
        self._opener = opener if opener is not None else urllib.request.build_opener(
            urllib.request.ProxyHandler({}), _NoRedirect()
        )
        self._voice_priority_check = voice_priority_check
        self.membrane = membrane
        self._gpu_lease_check = gpu_lease_check

    def _is_stopped(self) -> bool:
        if self.membrane is not None and hasattr(self.membrane, "control_state"):
            return bool(self.membrane.control_state().get("stop_latched", False))
        return False

    def _voice_active(self) -> bool:
        if self._voice_priority_check is not None:
            return bool(self._voice_priority_check())
        try:
            from scaffold.gateway.vram_swap import is_voice_priority_active
        except Exception:  # noqa: BLE001
            return False
        return bool(is_voice_priority_active())

    def _root_url(self) -> str:
        return self.base_url[:-3] if self.base_url.endswith("/v1") else self.base_url

    def _get_json(self, url: str) -> dict[str, Any]:
        validate_localai_base_url(url)
        req = urllib.request.Request(url, method="GET")
        with self._opener.open(req, timeout=self.timeout_s) as resp:
            return json.loads(resp.read(2_000_000).decode("utf-8"))

    def health(self) -> dict[str, Any]:
        url = self._root_url() + "/readyz"
        try:
            req = urllib.request.Request(url, method="GET")
            with self._opener.open(req, timeout=self.timeout_s) as resp:
                body = resp.read(65_536)
                ok = 200 <= int(getattr(resp, "status", 200)) < 300
            return {
                "ok": ok,
                "offline": False,
                "endpoint": self.base_url,
                "model_root": str(self.model_root),
                "data_class": DATA_CLASS_MAX,
                "cost_usd": 0.0,
                "bytes": len(body),
            }
        except (urllib.error.URLError, OSError, ValueError) as exc:
            return {
                "ok": False,
                "offline": True,
                "endpoint": self.base_url,
                "model_root": str(self.model_root),
                "data_class": DATA_CLASS_MAX,
                "cost_usd": 0.0,
                "error": f"LocalAI unavailable: {type(exc).__name__}",
            }

    def list_models(self) -> dict[str, Any]:
        try:
            data = self._get_json(self.base_url + "/models")
            models = [str(m.get("id")) for m in (data.get("data") or []) if isinstance(m, Mapping) and m.get("id")]
            return {"ok": True, "offline": False, "models": models, "data_class": DATA_CLASS_MAX, "cost_usd": 0.0}
        except (urllib.error.URLError, OSError, ValueError) as exc:
            return {"ok": False, "offline": True, "models": [], "error": type(exc).__name__, "data_class": DATA_CLASS_MAX}

    def chat(
        self,
        messages: Sequence[Mapping[str, str]],
        model: str,
        *,
        max_tokens: int = MAX_LOCAL_OUTPUT_TOKENS,
        voice_request: bool = False,
    ) -> dict[str, Any]:
        if self._is_stopped():
            return {
                "ok": False,
                "stopped": True,
                "reason": "stop_latched",
                "model_calls": 0,
                "cost_usd": 0.0,
                "data_class": DATA_CLASS_MAX,
            }
        if not voice_request and self._voice_active():
            return {
                "ok": False,
                "yielded": True,
                "reason": "voice_priority_yield",
                "model_calls": 0,
                "cost_usd": 0.0,
                "data_class": DATA_CLASS_MAX,
            }
        if self._gpu_lease_check is not None and not self._gpu_lease_check():
            return {
                "ok": False,
                "reason": "gpu_lease_unavailable",
                "model_calls": 0,
                "cost_usd": 0.0,
                "data_class": DATA_CLASS_MAX,
            }
        joined = "\n".join(str(m.get("content", "")) for m in messages)
        if job_of(joined)["input_tokens"] > MAX_LOCAL_INPUT_TOKENS:
            return {
                "ok": False,
                "reason": "input_token_limit_exceeded",
                "max_input_tokens": MAX_LOCAL_INPUT_TOKENS,
                "model_calls": 0,
                "cost_usd": 0.0,
                "data_class": DATA_CLASS_MAX,
            }
        clamped_max = max(1, min(int(max_tokens), MAX_LOCAL_OUTPUT_TOKENS))
        payload = json.dumps({
            "model": str(model),
            "messages": [dict(m) for m in messages],
            "max_tokens": clamped_max,
        }).encode("utf-8")
        url = validate_localai_base_url(self.base_url + "/chat/completions")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self._opener.open(req, timeout=self.timeout_s) as resp:
                data = json.loads(resp.read(2_000_000).decode("utf-8"))
            content = ((data.get("choices") or [{}])[0].get("message") or {}).get("content")
            return {
                "ok": True,
                "offline": False,
                "model": data.get("model", model),
                "content": content,
                "model_calls": 1,
                "cost_usd": 0.0,
                "data_class": DATA_CLASS_MAX,
                "max_tokens": clamped_max,
            }
        except (urllib.error.URLError, OSError, ValueError) as exc:
            return {
                "ok": False,
                "offline": True,
                "error": f"LocalAI unavailable: {type(exc).__name__}",
                "model_calls": 0,
                "cost_usd": 0.0,
                "data_class": DATA_CLASS_MAX,
            }
