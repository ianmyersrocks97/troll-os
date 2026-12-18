"""Focus 5 sandboxed tool server over the real MCP SDK (mcp 2.3.0, `mcp.server.mcpserver.MCPServer`).

Charter §12 annotations:
- M1 (One door): every tool call is turned into an ActionProposal and gated by EffectFirewall + Cedar
  (gate_action) inside the tool body, so a call over any MCP transport cannot skip the gate.
- 3A/M5: file tools are confined to one workspace (confine_path); `sandbox_run` uses run_sandboxed.
- 5A (Inspectable triggers): the firewall writes firewall_audit + provenance_log rows; this bridge adds a
  `cedar:*` and a `tool:*` provenance row per call through the Harmonia Membrane.
- No model, no cloud SDK; the server binds no port unless a caller chooses a transport.
"""
from __future__ import annotations

import itertools
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from scaffold.harmonia.contracts import ActionProposal
from scaffold.harmonia.firewall import EffectFirewall

from .cedar_policy import gate_action
from .runner import SandboxPolicy, confine_path, run_sandboxed

HANDSFREE_LEVEL = "H0"  # tool surface only; no voice path
DATA_CLASS_MAX = "P0"   # workspace files may be P0; nothing leaves the machine
MAX_READ_BYTES = 256 * 1024
MAX_WRITE_BYTES = 256 * 1024


class SandboxedToolServer:
    """Focus 5 tools (read / write / run) behind Cedar + EffectFirewall, provenance in the Membrane."""

    def __init__(self, membrane: Any, workspace: str | Path, *, timeout_s: float = 30.0):
        self.membrane = membrane
        self.workspace = Path(workspace).resolve()
        self.policy = SandboxPolicy(self.workspace, timeout_s=timeout_s)
        self.firewall = EffectFirewall(membrane, allowed_roots=(str(self.workspace),))
        self._seq = itertools.count(1)
        self.server = MCPServer("hive-focus5-sandbox", instructions="Sandboxed local tools; every call is policy-gated.")
        self._register()

    # ---- gate ------------------------------------------------------------------------------------
    def _gate(self, tool_id: str, effect_kind: str, targets: list[str], preview: str, risk_tier: int) -> dict[str, Any] | None:
        p = ActionProposal(
            id=f"mcp-{tool_id}-{next(self._seq)}", task_id="focus5.mcp", source="tool:mcp", tool_id=tool_id,
            effect_kind=effect_kind, targets=targets, risk_tier=risk_tier, data_class="P0",
            preview_plain=preview[:200], reversible=effect_kind == "read" or effect_kind == "local_write",
        )
        dec, cd = gate_action(p, self.firewall, workspace_roots=(self.workspace,))
        self.membrane._log_action(
            f"cedar:{'Allow' if cd.allowed else 'Deny'}", cd.why_plain, "cedar." + (cd.policy_ids[0] if cd.policy_ids else "default_deny"),
            [{"action_proposal_id": p.id, "tool_id": tool_id, "policies": cd.policy_ids}],
        )
        if dec.verdict in ("ALLOW", "MODIFY"):
            return None
        self._log(tool_id, f"refused:{dec.verdict}", dec.why_plain, dec.rule_id)
        return {"ok": False, "verdict": dec.verdict, "rule_id": dec.rule_id, "why": dec.why_plain}

    def _log(self, tool_id: str, outcome: str, why: str, rule_id: str) -> None:
        self.membrane._log_action(f"tool:{tool_id}:{outcome}", why, rule_id, [{"tool_id": tool_id}])

    def _abs(self, path: str) -> str:
        # Firewall and Cedar both judge the literal path; confinement resolution happens there and here.
        return path if Path(path).is_absolute() else str(self.workspace / path)

    # ---- tools -----------------------------------------------------------------------------------
    # Tools are async so they run on the server's event-loop thread: the Membrane's sqlite3 connection is
    # single-thread, and MCPServer would otherwise run sync tools on a worker thread.
    # ponytail: sandbox_run blocks the loop for up to timeout_s; one local caller at a time is the design.
    def _register(self) -> None:
        srv = self.server

        @srv.tool(name="sandbox_read_file", description="Read a UTF-8 text file inside the sandbox workspace.")
        async def sandbox_read_file(path: str) -> dict[str, Any]:
            target = self._abs(path)
            refused = self._gate("sandbox_read_file", "read", [target], f"Read {path}", 0)
            if refused:
                return refused
            real = confine_path(target, self.workspace)
            if real is None or not real.is_file():
                self._log("sandbox_read_file", "missing", "The file is not inside the workspace.", "sandbox.not_found")
                return {"ok": False, "verdict": "BLOCK", "rule_id": "sandbox.not_found", "why": "The file is not inside the workspace."}
            text = real.read_bytes()[:MAX_READ_BYTES].decode("utf-8", "replace")
            self._log("sandbox_read_file", "ok", "Read a workspace file.", "sandbox.read")
            return {"ok": True, "text": text}

        @srv.tool(name="sandbox_write_file", description="Write a UTF-8 text file inside the sandbox workspace.")
        async def sandbox_write_file(path: str, text: str) -> dict[str, Any]:
            target = self._abs(path)
            refused = self._gate("sandbox_write_file", "local_write", [target], f"Write {len(text)} characters to {path}", 1)
            if refused:
                return refused
            real = confine_path(target, self.workspace)
            data = text.encode("utf-8")
            if real is None or len(data) > MAX_WRITE_BYTES:
                self._log("sandbox_write_file", "refused", "The write is outside the workspace or too large.", "sandbox.write_bounds")
                return {"ok": False, "verdict": "BLOCK", "rule_id": "sandbox.write_bounds", "why": "The write is outside the workspace or too large."}
            real.parent.mkdir(parents=True, exist_ok=True)
            real.write_bytes(data)
            self._log("sandbox_write_file", "ok", "Wrote a workspace file.", "sandbox.write")
            return {"ok": True, "bytes": len(data)}

        @srv.tool(name="sandbox_run", description="Run a command (argv list) confined to the sandbox workspace.")
        async def sandbox_run(argv: list[str]) -> dict[str, Any]:
            refused = self._gate("sandbox_run", "local_write", [str(self.workspace / ".sandbox-run")], "Run: " + " ".join(argv)[:180], 1)
            if refused:
                return refused
            res = run_sandboxed(list(argv), self.policy)
            self._log("sandbox_run", "refused" if res.refused else "ran", res.why_plain, res.rule_id)
            return {"ok": not res.refused and res.returncode == 0, "refused": res.refused, "rule_id": res.rule_id,
                    "why": res.why_plain, "returncode": res.returncode, "stdout": res.stdout, "stderr": res.stderr,
                    "timed_out": res.timed_out}

    async def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Call a tool through the MCP server's own dispatch and return its structured result."""
        result = await self.server.call_tool(name, arguments)
        return dict(result.structured_content or {})
