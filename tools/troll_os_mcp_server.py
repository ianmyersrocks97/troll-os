"""Live Local Troll OS MCP Server (stdio transport for T3 Code, Claude Code, Codex CLI).

Bridges coding agents (Gemini/Antigravity in T3 Code, Claude, ChatGPT/Codex) directly
into the running local Troll OS Coordinator, HIVE memory, 10 Pantheon 3D desks,
11 local GPU creator engines, Windows app/window controls, and $0 coding-agent
escalation — while preserving every Charter invariant:

- Loopback-only (`127.0.0.1` / `localhost` / `::1`), zero secrets stored in MCP config
  (auto-discovers `ready.json` at call time and reads the rotating Bearer token locally).
- Two-step T2 approval preserved: `troll_plan_intent` never executes; `troll_confirm_intent`
  requires the exact `proposal_id` + `plan_sha256` and respects STOP (423) and guest (403).
- Safe defaults: `troll_launch_app` and `troll_focus_window` default to `dry_run=True`.
  Window focus requires explicit owner opt-in (`TROLL_OS_ALLOW_WINDOW_CONTROL=1` or grant file).
- `troll_stop` latches emergency STOP immediately; clearing STOP is intentionally NOT exposed.
- Zero external cloud SDKs; runs cleanly under Python 3.12 with `mcp` + stdlib.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_FORBIDDEN_EXE_EXTS = frozenset({".cmd", ".bat", ".vbs", ".js", ".jse", ".wsf", ".ps1", ".com"})

LOCAL_SERVICE_PORTS: dict[str, tuple[int, str]] = {
    "coordinator": (8765, "/api/health"),
    "llama_swap": (8080, "/v1/models"),
    "strata": (8081, "/v1/models"),
    "laya": (8791, "/health"),
    "ollama": (11434, "/api/tags"),
    "lm_studio": (1234, "/v1/models"),
}

_MODULE_CACHE: dict[str, Any] = {}


def _load_module_direct(cache_key: str, rel_path: str) -> Any:
    """Load a stdlib-only repo module directly without triggering heavy package __init__.py imports."""
    if cache_key in _MODULE_CACHE:
        return _MODULE_CACHE[cache_key]
    full = _REPO_ROOT / rel_path
    spec = importlib.util.spec_from_file_location(cache_key, str(full))
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {full}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[cache_key] = mod
    spec.loader.exec_module(mod)
    _MODULE_CACHE[cache_key] = mod
    return mod


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:  # type: ignore[override]
        return None


_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def validate_loopback_url(url: str) -> str:
    parsed = urllib.parse.urlparse(str(url or "").strip())
    if parsed.scheme not in ("http", "https") or (parsed.hostname or "").lower() not in _LOOPBACK_HOSTS:
        raise ValueError(f"Charter P0: Troll OS MCP server permits loopback URLs only, got {url!r}")
    return url.rstrip("/")


def candidate_ready_files() -> list[Path]:
    """Return ordered list of local paths where Troll OS Coordinator writes ready.json."""
    out: list[Path] = []
    env_path = os.environ.get("TROLL_OS_READY_FILE", "").strip()
    if env_path:
        out.append(Path(env_path))
    out.append(_REPO_ROOT / "runtime" / "ready.json")
    out.append(_REPO_ROOT / "runtime" / "live-audit-state" / "ready.json")
    out.append(Path(r"C:\hive-work\hx-hive-service\runtime\live-audit-state\ready.json"))
    local_app = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app:
        out.append(Path(local_app) / "HexGenieOS" / "ready.json")
        out.append(Path(local_app) / "TrollOS" / "ready.json")
    return out


def probe_local_port(port: int, timeout_s: float = 0.25) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=timeout_s):
            return True
    except OSError:
        return False


def discover_coordinator(ready_paths: list[Path] | None = None) -> dict[str, Any] | None:
    """Locate the freshest live (or freshest readable) loopback Coordinator ready.json on disk."""
    paths = ready_paths if ready_paths is not None else candidate_ready_files()
    candidates: list[tuple[bool, float, dict[str, Any]]] = []
    for path in paths:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            base_url = validate_loopback_url(str(data.get("baseUrl") or ""))
            token = str(data.get("token") or "")
            if not token:
                continue
            port = int(data.get("port") or urllib.parse.urlparse(base_url).port or 8765)
            mtime = path.stat().st_mtime
            live = probe_local_port(port, timeout_s=0.15)
            rec = {
                "base_url": base_url,
                "token": token,
                "port": port,
                "live": live,
                "ready_file": str(path),
                "launch_url": str(data.get("launchUrl") or base_url),
            }
            candidates.append((live, mtime, rec))
        except (OSError, ValueError, TypeError):
            continue
    if not candidates:
        return None
    # Prefer live Coordinator first, then freshest mtime.
    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return candidates[0][2]


def probe_local_services() -> dict[str, dict[str, Any]]:
    return {
        name: {"port": port, "listening": probe_local_port(port)}
        for name, (port, _path) in LOCAL_SERVICE_PORTS.items()
    }


def query_local_models(port: int = 8080, timeout_s: float = 1.5) -> dict[str, Any]:
    """Query loopback llama-swap / OpenAI-compatible /v1/models endpoint."""
    url = validate_loopback_url(f"http://127.0.0.1:{int(port)}/v1/models")
    if not probe_local_port(port, timeout_s=0.2):
        return {"ok": False, "endpoint": url, "error": f"port {port} not listening", "models": []}
    req = urllib.request.Request(url, method="GET")
    try:
        with _NO_PROXY_OPENER.open(req, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        models = [m.get("id") for m in (data.get("data") or []) if isinstance(m, dict) and m.get("id")]
        return {"ok": True, "endpoint": url, "count": len(models), "models": models}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "endpoint": url, "error": f"{type(exc).__name__}: {exc}", "models": []}


def _parse_app_bridge_yaml_stdlib(path: Path) -> dict[str, dict[str, Any]]:
    """Minimal stdlib parser for scaffold/config/app_bridge.yaml when PyYAML is unavailable."""
    apps: dict[str, dict[str, Any]] = {}
    current_id: str | None = None
    in_known_paths = False
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.rstrip()
        if not line or line.lstrip().startswith("#"):
            continue
        if line.startswith("  ") and not line.startswith("    ") and line.endswith(":"):
            current_id = line.strip()[:-1]
            apps[current_id] = {
                "executables": [],
                "known_windows_paths": [],
                "allowed_extensions": [],
                "disable_scripts_args": [],
                "supports_direct_open": True,
                "supports_app_launch": True,
            }
            in_known_paths = False
            continue
        if current_id is None:
            continue
        stripped = line.strip()
        if in_known_paths and line.startswith("      - "):
            val = stripped[2:].strip().strip('"').strip("'")
            apps[current_id]["known_windows_paths"].append(val)
            continue
        in_known_paths = False
        if ":" not in stripped:
            continue
        key, val = [p.strip() for p in stripped.split(":", 1)]
        if key == "known_windows_paths" and not val:
            in_known_paths = True
            continue
        if val.startswith("[") and val.endswith("]"):
            items = [x.strip().strip('"').strip("'") for x in val[1:-1].split(",") if x.strip()]
            apps[current_id][key] = items
        elif val.lower() in ("true", "false"):
            apps[current_id][key] = val.lower() == "true"
        else:
            apps[current_id][key] = val.strip('"').strip("'")
    return apps


def _detect_apps_stdlib() -> dict[str, dict[str, Any]]:
    cfg_path = _REPO_ROOT / "scaffold" / "config" / "app_bridge.yaml"
    specs = _parse_app_bridge_yaml_stdlib(cfg_path)
    out: dict[str, dict[str, Any]] = {}
    for app_id, spec in sorted(specs.items()):
        exe: str | None = None
        for cand in spec.get("executables", ()):
            found = shutil.which(cand)
            if found and Path(found).suffix.lower() not in _FORBIDDEN_EXE_EXTS:
                exe = found
                break
        if exe is None and os.name == "nt":
            for raw in spec.get("known_windows_paths", ()):
                expanded = os.path.expandvars(str(raw).replace("${LOCALAPPDATA}", "%LOCALAPPDATA%"))
                p = Path(expanded)
                if p.is_file() and not p.is_symlink() and p.suffix.lower() not in _FORBIDDEN_EXE_EXTS:
                    exe = str(p)
                    break
        out[app_id] = {
            "app_id": app_id,
            "label": spec.get("label", app_id),
            "spdx": spec.get("spdx"),
            "installed": exe is not None,
            "status": "installed" if exe is not None else "not installed",
            "executable": exe,
            "allowed_extensions": list(spec.get("allowed_extensions", ())),
            "supports_direct_open": bool(spec.get("supports_direct_open", True)),
            "supports_app_launch": bool(spec.get("supports_app_launch", spec.get("supports_direct_open", True))),
        }
    return out


class TrollCoordinatorClient:
    """Thin strictly-loopback HTTP client for the live Troll OS Coordinator."""

    def __init__(self, ready_paths: list[Path] | None = None, timeout_s: float = 15.0) -> None:
        self._ready_paths = ready_paths
        self._timeout_s = float(timeout_s)

    def connection(self) -> dict[str, Any] | None:
        return discover_coordinator(self._ready_paths)

    def request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        *,
        timeout_s: float | None = None,
    ) -> dict[str, Any]:
        conn = self.connection()
        if conn is None:
            return {
                "ok": False,
                "status_code": 0,
                "error": "Troll OS Coordinator ready.json not found. Start Troll OS with desktop_launcher.py first.",
            }
        if not conn.get("live"):
            return {
                "ok": False,
                "status_code": 0,
                "error": f"Coordinator at {conn['base_url']} is not currently listening (ready file: {conn['ready_file']}).",
            }
        rel_path = "/" + str(path).lstrip("/")
        url = validate_loopback_url(conn["base_url"]) + rel_path
        headers = {
            "Authorization": f"Bearer {conn['token']}",
            "Accept": "application/json",
        }
        data: bytes | None = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
        try:
            with _NO_PROXY_OPENER.open(req, timeout=timeout_s or self._timeout_s) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                try:
                    parsed = json.loads(raw)
                except ValueError:
                    parsed = {"raw": raw}
                return {"ok": True, "status_code": resp.status, "data": parsed}
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw)
            except ValueError:
                parsed = {"detail": raw}
            return {
                "ok": False,
                "status_code": exc.code,
                "error": parsed.get("detail") if isinstance(parsed, dict) else raw,
                "data": parsed,
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "status_code": 0,
                "error": f"Coordinator unreachable at {conn['base_url']}: {type(exc).__name__}: {exc}",
            }


class TrollOSMCPToolkit:
    """Testable core implementation of all Troll OS MCP tools (transport-independent)."""

    def __init__(
        self,
        client: TrollCoordinatorClient | None = None,
        state_dir: Path | None = None,
    ) -> None:
        self.client = client or TrollCoordinatorClient()
        self._state_dir = state_dir
        self._local_broker: Any = None

    def _get_broker(self):
        if self._local_broker is None:
            mod = _load_module_direct("_troll_mcp_agent_escalation", "scaffold/coordinator/agent_escalation.py")
            ledger = (self._state_dir / "v4_usage_ledger.sqlite") if self._state_dir else None
            self._local_broker = mod.AgentEscalationBroker(ledger_path=ledger)
        return self._local_broker

    def _is_stopped(self) -> bool:
        snap = self.client.request("GET", "/api/snapshot")
        if snap.get("ok") and isinstance(snap.get("data"), dict):
            data = snap["data"]
            if data.get("stop_latched") is True or data.get("stopped") is True:
                return True
            ctrl = data.get("control_state")
            if isinstance(ctrl, dict) and ctrl.get("stop_latched") is True:
                return True
        return False

    def troll_status(self) -> dict[str, Any]:
        """Get live health of the Troll OS Coordinator, STOP state, voice readiness, and local AI services."""
        conn = self.client.connection()
        health = self.client.request("GET", "/api/health")
        snapshot = self.client.request("GET", "/api/snapshot") if health.get("ok") else {"ok": False}
        services = probe_local_services()
        stop_latched = None
        active_profile = None
        if snapshot.get("ok") and isinstance(snapshot.get("data"), dict):
            sd = snapshot["data"]
            ctrl = sd.get("control_state") if isinstance(sd.get("control_state"), dict) else {}
            stop_latched = sd.get("stop_latched", ctrl.get("stop_latched"))
            active_profile = sd.get("active_profile") or sd.get("profile_id")
        return {
            "ok": bool(health.get("ok")),
            "coordinator": {
                "base_url": conn["base_url"] if conn else None,
                "ready_file": conn["ready_file"] if conn else None,
                "live": bool(conn.get("live")) if conn else False,
                "health": health.get("data") if health.get("ok") else None,
                "error": None if health.get("ok") else health.get("error"),
                "stop_latched": stop_latched,
                "active_profile": active_profile,
            },
            "local_services": services,
            "repo_root": str(_REPO_ROOT),
        }

    def troll_list_desks(self) -> dict[str, Any]:
        """List Troll OS's 10 Pantheon Sandbox 3D desks and their live build feed state."""
        desks = self.client.request("GET", "/api/comp/desks")
        live = self.client.request("GET", "/api/comp/desks/live") if desks.get("ok") else {"ok": False, "error": desks.get("error")}
        return {
            "ok": bool(desks.get("ok") or live.get("ok")),
            "desks": desks.get("data") if desks.get("ok") else {"error": desks.get("error")},
            "live_feed": live.get("data") if live.get("ok") else {"error": live.get("error")},
        }

    def troll_plan_intent(self, prompt: str, data_class: str = "P0") -> dict[str, Any]:
        """Create a safe, dry-run T2-gated execution plan in Troll OS (never executes until confirmed)."""
        clean = str(prompt or "").strip()
        if not clean:
            return {"ok": False, "error": "prompt must be non-empty"}
        res = self.client.request(
            "POST",
            "/api/comp/intent/plan",
            {"text": clean, "data_class": str(data_class or "P0")},
            timeout_s=30.0,
        )
        if not res.get("ok"):
            return res
        data = res.get("data") if isinstance(res.get("data"), dict) else {}
        t2 = data.get("t2_proposal") if isinstance(data.get("t2_proposal"), dict) else {}
        return {
            "ok": True,
            "status": data.get("status"),
            "requires_approval": data.get("requires_approval"),
            "proposal_id": t2.get("id"),
            "plan_sha256": data.get("plan_sha256"),
            "steps": data.get("steps") or data.get("sequential_steps") or [],
            "why_line": data.get("why_line"),
            "raw": data,
        }

    def troll_confirm_intent(
        self,
        proposal_id: str,
        plan_sha256: str,
        input_modality: str = "pointer",
    ) -> dict[str, Any]:
        """Confirm a planned Troll OS proposal using its exact proposal_id and plan_sha256 (A9 T2 gate)."""
        if input_modality not in ("keyboard", "pointer"):
            return {
                "ok": False,
                "status_code": 403,
                "error": "A9: input_modality must be 'keyboard' or 'pointer' (voice cannot approve T2 actions)",
            }
        return self.client.request(
            "POST",
            "/api/comp/intent/confirm",
            {
                "proposal_id": str(proposal_id).strip(),
                "plan_sha256": str(plan_sha256).strip(),
                "input_modality": input_modality,
            },
            timeout_s=30.0,
        )

    def troll_job_status(self, task_id: str) -> dict[str, Any]:
        """Check status, step progress, and outputs of a Troll OS intent job."""
        tid = urllib.parse.quote(str(task_id).strip(), safe="")
        if not tid:
            return {"ok": False, "error": "task_id must be non-empty"}
        return self.client.request("GET", f"/api/comp/intent/jobs/{tid}")

    def troll_memory_search(self, query: str, limit: int = 10) -> dict[str, Any]:
        """Search HIVE's verified local memory store with provenance."""
        q = str(query or "").strip()
        if not q:
            return {"ok": False, "error": "query must be non-empty"}
        qs = urllib.parse.urlencode({"q": q, "limit": max(1, min(50, int(limit)))})
        return self.client.request("GET", f"/api/memory/search?{qs}")

    def troll_list_apps(self) -> dict[str, Any]:
        """List detected Windows/desktop apps from Troll OS's declarative app bridge."""
        try:
            import yaml  # noqa: F401
            mod = _load_module_direct("_troll_mcp_app_bridge", "scaffold/v4_forge/app_bridge.py")
            return {"ok": True, "source": "local_app_bridge", "apps": mod.detect_apps()}
        except Exception:  # noqa: BLE001
            res = self.client.request("GET", "/api/comp/apps")
            if res.get("ok") and isinstance(res.get("data"), dict):
                return {"ok": True, "source": "coordinator", **res["data"]}
            return {"ok": True, "source": "local_stdlib_fallback", "apps": _detect_apps_stdlib()}

    def troll_launch_app(
        self,
        app_id: str,
        file_path: str | None = None,
        workspace_root: str | None = None,
        dry_run: bool = True,
    ) -> dict[str, Any]:
        """Safely preview or launch an allowlisted Windows app (OBS, Resolve, Obsidian, Blender, Chrome, Edge, etc.)."""
        if self._is_stopped():
            return {"ok": False, "status": "blocked_stop", "error": "STOP is latched"}
        try:
            import yaml  # noqa: F401
            mod = _load_module_direct("_troll_mcp_app_bridge", "scaffold/v4_forge/app_bridge.py")
            if file_path:
                ws = workspace_root or str(_REPO_ROOT)
                return mod.open_in_app(app_id, file_path, ws, actor="user", dry_run=bool(dry_run))
            return mod.launch_app(app_id, actor="user", dry_run=bool(dry_run))
        except ModuleNotFoundError:
            if file_path:
                return self.client.request(
                    "POST",
                    "/api/comp/apps/open",
                    {"app_id": app_id, "file_path": file_path, "dry_run": bool(dry_run)},
                )
            apps = _detect_apps_stdlib()
            spec = apps.get(app_id)
            if spec is None:
                return {"ok": False, "error": f"unknown app_id: {app_id!r}"}
            if not spec.get("supports_app_launch"):
                return {"ok": False, "error": f"{app_id} does not support standalone app launch"}
            exe = spec.get("executable")
            if not exe:
                return {"ok": False, "app_id": app_id, "installed": False, "status": "not installed", "launched": False}
            if dry_run:
                return {"ok": True, "app_id": app_id, "installed": True, "status": "ready", "argv": [exe], "shell": False, "launched": False, "dry_run": True}
            subprocess.Popen([exe], shell=False)
            return {"ok": True, "app_id": app_id, "installed": True, "status": "launched", "argv": [exe], "shell": False, "launched": True, "dry_run": False}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    def troll_list_windows(self, limit: int = 40) -> dict[str, Any]:
        """List visible top-level Windows desktop windows (read-only Win32 metadata, P0-safe)."""
        mod = _load_module_direct("_troll_mcp_windows_switcher", "scaffold/v4_forge/windows_switcher.py")
        wins = mod.list_windows(limit=limit)
        return {"ok": True, "count": len(wins), "windows": wins}

    def troll_focus_window(self, target: str, dry_run: bool = True) -> dict[str, Any]:
        """Preview or focus a Windows window by HWND or title/process substring (opt-in grant gated)."""
        mod = _load_module_direct("_troll_mcp_windows_switcher", "scaffold/v4_forge/windows_switcher.py")
        try:
            return mod.focus_window(
                target,
                actor="user",
                dry_run=bool(dry_run),
                stopped=self._is_stopped(),
                state_dir=self._state_dir,
            )
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    def troll_list_coding_agents(self) -> dict[str, Any]:
        """List installed $0 / Class A subscription coding-agent CLIs (Claude, Codex, OpenCode, Cursor)."""
        mod = _load_module_direct("_troll_mcp_agent_escalation", "scaffold/coordinator/agent_escalation.py")
        return {"ok": True, "agents": mod.list_available_agents()}

    def troll_propose_coding_escalation(
        self,
        objective: str,
        workspace_root: str,
        allowed_paths: list[str],
        provider: str = "claude",
        model: str | None = None,
    ) -> dict[str, Any]:
        """Create a secret-scanned, scope-locked T2 approval card to escalate a coding task to Claude/Codex ($0)."""
        try:
            return self._get_broker().propose(
                objective=objective,
                workspace_root=workspace_root,
                allowed_paths=list(allowed_paths),
                provider=provider,
                model=model,
                stopped=self._is_stopped(),
            )
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    def troll_execute_coding_escalation(
        self,
        proposal_id: str,
        proposal_sha256: str,
        confirm_mode: str = "pointer",
        timeout_s: float = 180.0,
    ) -> dict[str, Any]:
        """Execute a previously approved coding escalation proposal and verify modified file scope."""
        try:
            return self._get_broker().confirm(
                proposal_id=proposal_id,
                proposal_sha256=proposal_sha256,
                confirm_mode=confirm_mode,
                stopped=self._is_stopped(),
                timeout_s=timeout_s,
            )
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    def troll_local_models(self) -> dict[str, Any]:
        """List local models currently exposed by loopback llama-swap (:8080) and LM Studio (:1234)."""
        return {
            "llama_swap": query_local_models(8080),
            "lm_studio": query_local_models(1234),
            "services": probe_local_services(),
        }

    def troll_stop(self, reason: str = "MCP emergency stop") -> dict[str, Any]:
        """Immediately latch Troll OS emergency STOP to halt active automations and jobs."""
        return self.client.request("POST", "/api/stop", {"reason": str(reason or "MCP emergency stop")[:200]})


def build_mcp_server(toolkit: TrollOSMCPToolkit | None = None):
    """Construct the MCP server exposing all Troll OS tools over stdio (supports mcp 2.x and 1.x)."""
    import warnings

    warnings.filterwarnings("ignore", module=r"pydantic_settings")
    try:
        from mcp.server.mcpserver import MCPServer as _ServerCls
    except ImportError:
        from mcp.server.fastmcp import FastMCP as _ServerCls

    tk = toolkit or TrollOSMCPToolkit()
    mcp = _ServerCls(
        "troll-os",
        instructions=(
            "Local Troll OS bridge (loopback-only). Gives coding agents governed access to "
            "Troll OS status, 10 Pantheon desks, T2-gated intent planning, HIVE memory search, "
            "local GPU models, Windows apps & window focus, $0 Claude/Codex escalation, and emergency STOP."
        ),
    )

    mcp.tool()(tk.troll_status)
    mcp.tool()(tk.troll_list_desks)
    mcp.tool()(tk.troll_plan_intent)
    mcp.tool()(tk.troll_confirm_intent)
    mcp.tool()(tk.troll_job_status)
    mcp.tool()(tk.troll_memory_search)
    mcp.tool()(tk.troll_list_apps)
    mcp.tool()(tk.troll_launch_app)
    mcp.tool()(tk.troll_list_windows)
    mcp.tool()(tk.troll_focus_window)
    mcp.tool()(tk.troll_list_coding_agents)
    mcp.tool()(tk.troll_propose_coding_escalation)
    mcp.tool()(tk.troll_execute_coding_escalation)
    mcp.tool()(tk.troll_local_models)
    mcp.tool()(tk.troll_stop)
    return mcp


def main() -> None:
    server = build_mcp_server()
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
