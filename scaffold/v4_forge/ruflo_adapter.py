"""V4 Ruflo adapter + Jev advisor (Spec v4 §0.2 / §5.2, Phase 5).

Charter §12 annotations:
- 3A (On-device state): Ruflo may only touch a staging memory file inside the staging folder. The live
  `.swarm/memory.db` is never opened, written or passed to the binary.
- 3B (Graceful degradation): with no Ruflo binary installed the adapter says so honestly and does nothing.
- 5A (Inspectable triggers): every refusal and result names its rule id; the allowlist is checked first.
- M1 (One door): an unlisted tool is refused before anything is spawned. Jev only advises; the firewall verdict
  decides, and advice can only tighten it, never loosen it.

ponytail: JevAdvisor runs its transport in a daemon thread; a hung transport is abandoned (Python cannot kill a
thread), not stopped. Move it behind the sandbox runner if a real transport ever blocks.
"""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import Any, Callable, Iterable

HANDSFREE_LEVEL = "H0"  # no voice path; adapters run only behind a gated Proposal
DATA_CLASS_MAX = "P1"   # staging memory may hold local paths; nothing leaves the machine

DEFAULT_APPS_YAML = Path(__file__).resolve().parents[1] / "config" / "apps.yaml"
STAGING_DB_NAME = "ruflo_staging_memory.db"
MAX_TIMEOUT_S = 60.0
JEV_TIMEOUT_CEILING_S = 2.0
_TOOL_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,80}$")


def _load_app_tools(apps_yaml_path: Path | None, app_id: str) -> frozenset[str]:
    import yaml  # lazy: only needed when an app allowlist is read

    data = yaml.safe_load(Path(apps_yaml_path or DEFAULT_APPS_YAML).read_text(encoding="utf-8")) or {}
    app = (data.get("apps") or {}).get(app_id)
    if app is None:
        raise ValueError(f"ruflo_app_not_found: {app_id}")
    return frozenset(str(t) for t in app.get("tools") or [])


class RufloAdapter:
    """Allowlisted, staging-only, sandboxed bridge to a Ruflo binary. Deny by default."""

    def __init__(
        self,
        staging_dir: Path,
        *,
        allowed_tools: Iterable[str] | None = None,
        apps_yaml_path: Path | None = None,
        app_id: str | None = None,
        binary_path: Path | None = None,
        runner: Callable[..., Any] | None = None,
        timeout_s: float = 30.0,
    ) -> None:
        staging = Path(staging_dir)
        if any(p.lower() == ".swarm" for p in staging.resolve().parts):
            raise PermissionError("ruflo_live_memory_refused")
        staging.mkdir(parents=True, exist_ok=True)
        self.staging_dir = staging.resolve()
        tools = frozenset(allowed_tools) if allowed_tools is not None else None
        if app_id is not None:
            app_tools = _load_app_tools(apps_yaml_path, app_id)
            tools = app_tools if tools is None else tools & app_tools
        self.allowed_tools: frozenset[str] = tools if tools is not None else frozenset()  # no source = deny all
        self.binary_path = Path(binary_path) if binary_path is not None else None
        self._runner = runner
        self.timeout_s = max(0.1, min(float(timeout_s), MAX_TIMEOUT_S))

    # -- memory isolation -------------------------------------------------------------------------
    def validate_memory_path(self, memory_db_path: str | Path | None = None) -> Path:
        """Return the staging memory path, or raise PermissionError for the live store / anything outside staging."""
        raw = (self.staging_dir / STAGING_DB_NAME) if memory_db_path is None else Path(memory_db_path)
        if any(part.lower() == ".swarm" for part in raw.parts):
            raise PermissionError("ruflo_live_memory_refused")
        candidate = raw if raw.is_absolute() else (self.staging_dir / raw)
        check_paths = [candidate]
        p_cur = candidate.parent
        while p_cur != p_cur.parent and p_cur != self.staging_dir and self.staging_dir in p_cur.parents:
            check_paths.append(p_cur)
            p_cur = p_cur.parent
        for item in check_paths:
            try:
                st = os.lstat(item)
            except OSError:
                st = None
            if st is not None and (item.is_symlink() or bool(getattr(st, "st_file_attributes", 0) & 0x400)):
                raise PermissionError("ruflo_live_memory_refused")
        resolved = candidate.resolve()
        if any(part.lower() == ".swarm" for part in resolved.parts):
            raise PermissionError("ruflo_live_memory_refused")
        if resolved.parent != self.staging_dir and self.staging_dir not in resolved.parents:
            raise PermissionError("ruflo_memory_outside_staging")
        return resolved

    # -- call -------------------------------------------------------------------------------------
    def call(self, tool: str, args: dict[str, Any] | None = None, *, memory_db_path: str | Path | None = None) -> dict[str, Any]:
        if tool not in self.allowed_tools:  # first gate: nothing is validated or spawned for an unlisted tool
            raise PermissionError("ruflo_tool_not_in_allowlist")
        if not _TOOL_RE.match(tool):
            raise ValueError("ruflo_tool_name_invalid")
        db = self.validate_memory_path(memory_db_path)
        base = {"tool": tool, "allowlist_checked": True, "memory_isolated": True, "memory_db": str(db)}
        binary = self.binary_path
        if binary is None or not Path(binary).is_file():
            return {**base, "ok": False, "binary_present": False, "reason": "ruflo_binary_not_installed"}
        argv = [str(binary), "tool", tool, "--memory-db", str(db), "--args-json", json.dumps(args or {}, separators=(",", ":"))]
        res = self._run(argv)
        stdout = str(getattr(res, "stdout", "") or "")
        out: dict[str, Any] = {
            **base, "binary_present": True,
            "ok": (not getattr(res, "refused", False)) and getattr(res, "returncode", None) == 0 and not getattr(res, "timed_out", False),
            "refused": bool(getattr(res, "refused", False)), "rule_id": getattr(res, "rule_id", ""),
            "returncode": getattr(res, "returncode", None), "timed_out": bool(getattr(res, "timed_out", False)),
            "stdout": stdout, "stderr": str(getattr(res, "stderr", "") or ""),
        }
        try:
            out["result"] = json.loads(stdout)
        except ValueError:
            pass
        return out

    def _run(self, argv: list[str]) -> Any:
        if self._runner is not None:
            from scaffold.sandbox.runner import SandboxPolicy  # lazy

            return self._runner(argv, SandboxPolicy(workspace=self.staging_dir, timeout_s=self.timeout_s))
        from scaffold.sandbox.runner import SandboxPolicy, run_sandboxed  # lazy: Win32 job objects

        return run_sandboxed(argv, SandboxPolicy(workspace=self.staging_dir, timeout_s=self.timeout_s), cwd=self.staging_dir)


_ALLOW, _ESCALATE, _BLOCK = "ALLOW", "ESCALATE", "BLOCK"


class JevAdvisor:
    """Advisory-only second opinion. It can ask for a tighter verdict; it can never loosen one."""

    def __init__(self, *, timeout_s: float = 1.5, transport_fn: Callable[[dict], Any] | None = None) -> None:
        t = float(timeout_s)
        self.timeout_s = min(t, JEV_TIMEOUT_CEILING_S) if t > 0 else 0.0  # also catches NaN
        self._transport = transport_fn

    @staticmethod
    def _abstain(reason: str) -> dict[str, Any]:
        return {"advisory": "abstain", "available": False, "can_override_gate": False, "reason": reason}

    def advise(self, proposal: dict) -> dict[str, Any]:
        if self._transport is None:
            return self._abstain("jev_transport_missing")
        box: dict[str, Any] = {}

        def work() -> None:
            try:
                box["value"] = self._transport(proposal)
            except Exception as exc:  # noqa: BLE001 - any transport failure fails closed
                box["error"] = type(exc).__name__

        th = threading.Thread(target=work, daemon=True)
        th.start()
        th.join(self.timeout_s)
        if th.is_alive():
            return self._abstain("jev_timeout")
        if "error" in box:
            return self._abstain(f"jev_error:{box['error']}")
        val = box.get("value")
        if not isinstance(val, dict) or not isinstance(val.get("advisory"), str):
            return self._abstain("jev_bad_response")
        return {**val, "advisory": val["advisory"].strip().lower(), "available": True, "can_override_gate": False}

    @staticmethod
    def apply_advisory(firewall_verdict: str, advice: dict) -> str:
        """Monotonic: BLOCK and ESCALATE never change; ALLOW may tighten to ESCALATE; unknown verdicts become BLOCK."""
        v = firewall_verdict.strip().upper() if isinstance(firewall_verdict, str) else ""
        if v in (_BLOCK, _ESCALATE):
            return v
        if v != _ALLOW:
            return _BLOCK
        adv = advice.get("advisory") if isinstance(advice, dict) else None
        if isinstance(adv, str) and adv.strip().lower() in ("escalate", "block"):
            return _ESCALATE
        return _ALLOW
