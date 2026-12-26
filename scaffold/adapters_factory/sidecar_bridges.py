"""External L4 sidecar bridges for Open WebUI and Khoj (Wave 2 / W2-3 / Decision 7).

Charter §12 annotations:
- HANDSFREE_LEVEL = "H0"
- DATA_CLASS_MAX = "P0" (strictly loopback-only; cloud endpoints refused)
- OS_IMAGE_ALLOWED = False, D13_COUNSEL_CLEARED = False
- Both run as strictly separate external Podman containers (never bundled into HIVE archives).
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from scaffold.v4_runtime.router import RETIRED_LITELLM_PORT

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"
OS_IMAGE_ALLOWED = False
D13_COUNSEL_CLEARED = False

DEFAULT_OPEN_WEBUI_URL = "http://127.0.0.1:18720"
DEFAULT_KHOJ_URL = "http://127.0.0.1:18730"
OPEN_WEBUI_MAX_USERS = 50


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a: Any, **k: Any) -> None:
        return None


def _check_strict_loopback(url: str, label: str, *, allow_internal_dns: frozenset[str] = frozenset()) -> str:
    p = urllib.parse.urlsplit(str(url).strip())
    allowed_hosts = {"127.0.0.1"} | set(allow_internal_dns)
    if p.scheme != "http" or p.hostname not in allowed_hosts or p.username or p.password:
        raise PermissionError(f"{label} refuses non-loopback endpoint {url!r}")
    if p.port == RETIRED_LITELLM_PORT:
        raise PermissionError(f"{label} refuses retired LiteLLM port :4000")
    return str(url).rstrip("/")


class OpenWebUIBridge:
    """Loopback adapter and telemetry-disabled policy config for external Open WebUI (L4 sidecar)."""

    def __init__(
        self,
        base_url: str = DEFAULT_OPEN_WEBUI_URL,
        *,
        upstream_api_base: str = "http://localai:8080/v1",
        max_users: int = OPEN_WEBUI_MAX_USERS,
        timeout_s: float = 5.0,
        opener: Any = None,
    ):
        self.base_url = _check_strict_loopback(base_url, "OpenWebUIBridge")
        self.upstream_api_base = _check_strict_loopback(
            upstream_api_base,
            "OpenWebUIBridge.upstream",
            allow_internal_dns=frozenset({"localai"}),
        )
        if type(max_users) is not int or not 1 <= max_users <= OPEN_WEBUI_MAX_USERS:
            raise ValueError(
                f"OpenWebUIBridge max_users must be 1..{OPEN_WEBUI_MAX_USERS} under custom branding licence"
            )
        self.max_users = max_users
        self.timeout_s = float(timeout_s)
        self._opener = opener if opener is not None else urllib.request.build_opener(
            urllib.request.ProxyHandler({}), _NoRedirect()
        )

    def safe_env(self) -> dict[str, str]:
        return {
            "OPENAI_API_BASE_URL": self.upstream_api_base,
            "OFFLINE_MODE": "true",
            "ENABLE_VERSION_UPDATE_CHECK": "false",
            "WEBUI_AUTH": "true",
            "ENABLE_SIGNUP": "false",
            "SCARF_NO_ANALYTICS": "true",
            "DO_NOT_TRACK": "true",
        }

    def health(self) -> dict[str, Any]:
        url = _check_strict_loopback(self.base_url + "/health", "OpenWebUIBridge")
        try:
            req = urllib.request.Request(url, method="GET")
            with self._opener.open(req, timeout=self.timeout_s) as resp:
                resp.read(65_536)
                ok = 200 <= int(getattr(resp, "status", 200)) < 300
            return {
                "ok": ok,
                "offline": False,
                "endpoint": self.base_url,
                "architecture": "external_l4_container",
                "bundled": False,
                "os_image_allowed": OS_IMAGE_ALLOWED,
                "d13_counsel_cleared": D13_COUNSEL_CLEARED,
                "max_users": self.max_users,
            }
        except (urllib.error.URLError, OSError, ValueError) as exc:
            return {
                "ok": False,
                "offline": True,
                "endpoint": self.base_url,
                "error": f"Open WebUI unavailable: {type(exc).__name__}",
                "architecture": "external_l4_container",
                "bundled": False,
                "os_image_allowed": OS_IMAGE_ALLOWED,
                "d13_counsel_cleared": D13_COUNSEL_CLEARED,
                "max_users": self.max_users,
            }

    def status_summary(self) -> dict[str, Any]:
        return {
            "id": "mod.open-webui",
            "label": "Open WebUI",
            "endpoint": self.base_url,
            "upstream_api_base": self.upstream_api_base,
            "max_users": self.max_users,
            "architecture": "external_l4_container",
            "bundled": False,
            "os_image_allowed": OS_IMAGE_ALLOWED,
            "d13_counsel_cleared": D13_COUNSEL_CLEARED,
            "license_policy": "custom_50_user_branding_external_only_d13_hold",
            "telemetry_opt_out_configured": True,
        }


class KhojBridge:
    """Loopback read-only adapter for external Khoj personal search sidecar (L4 container)."""

    def __init__(
        self,
        base_url: str = DEFAULT_KHOJ_URL,
        *,
        membrane: Any = None,
        timeout_s: float = 5.0,
        opener: Any = None,
    ):
        self.base_url = _check_strict_loopback(base_url, "KhojBridge")
        self.membrane = membrane
        self.timeout_s = float(timeout_s)
        self._opener = opener if opener is not None else urllib.request.build_opener(
            urllib.request.ProxyHandler({}), _NoRedirect()
        )

    def safe_env(self) -> dict[str, str]:
        return {
            "KHOJ_TELEMETRY_DISABLE": "True",
            "KHOJ_NO_HTTPS": "True",
            "KHOJ_DEBUG": "False",
            "KHOJ_DOMAIN": "127.0.0.1",
            "KHOJ_ALLOWED_DOMAIN": "127.0.0.1",
        }

    def _is_stopped(self) -> bool:
        if self.membrane is not None and hasattr(self.membrane, "control_state"):
            return bool(self.membrane.control_state().get("stop_latched", False))
        return False

    def health(self) -> dict[str, Any]:
        url = _check_strict_loopback(self.base_url + "/api/health", "KhojBridge")
        try:
            req = urllib.request.Request(url, method="GET")
            with self._opener.open(req, timeout=self.timeout_s) as resp:
                resp.read(65_536)
                ok = 200 <= int(getattr(resp, "status", 200)) < 300
            return {
                "ok": ok,
                "offline": False,
                "endpoint": self.base_url,
                "architecture": "external_l4_container",
                "bundled": False,
                "license_policy": "network_copyleft_external_only_d13_hold",
                "os_image_allowed": OS_IMAGE_ALLOWED,
                "d13_counsel_cleared": D13_COUNSEL_CLEARED,
                "cloud_sync_allowed": False,
            }
        except (urllib.error.URLError, OSError, ValueError) as exc:
            return {
                "ok": False,
                "offline": True,
                "endpoint": self.base_url,
                "error": f"Khoj unavailable: {type(exc).__name__}",
                "architecture": "external_l4_container",
                "bundled": False,
                "license_policy": "network_copyleft_external_only_d13_hold",
                "os_image_allowed": OS_IMAGE_ALLOWED,
                "d13_counsel_cleared": D13_COUNSEL_CLEARED,
                "cloud_sync_allowed": False,
            }

    def search(self, query: str, *, limit: int = 10) -> dict[str, Any]:
        if self._is_stopped():
            return {"ok": False, "stopped": True, "hits": [], "data_class": DATA_CLASS_MAX}
        q = str(query).strip()
        if not q:
            raise ValueError("search query must not be empty")
        capped = max(1, min(int(limit), 50))
        qs = urllib.parse.urlencode({"q": q, "n": capped})
        url = _check_strict_loopback(f"{self.base_url}/api/search?{qs}", "KhojBridge")
        try:
            req = urllib.request.Request(url, method="GET")
            with self._opener.open(req, timeout=self.timeout_s) as resp:
                data = json.loads(resp.read(2_000_000).decode("utf-8"))
            hits = data if isinstance(data, list) else (data.get("results") or [])
            return {
                "ok": True,
                "offline": False,
                "hits": hits[:capped],
                "data_class": DATA_CLASS_MAX,
                "read_only": True,
                "cloud_sync_allowed": False,
            }
        except (urllib.error.URLError, OSError, ValueError) as exc:
            return {
                "ok": False,
                "offline": True,
                "hits": [],
                "error": f"Khoj unavailable: {type(exc).__name__}",
                "data_class": DATA_CLASS_MAX,
                "read_only": True,
            }
