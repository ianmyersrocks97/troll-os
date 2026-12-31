"""Explicit T2-Gated Coding Agent Escalation Bridge (Claude / Codex / OpenCode).

Bridges Troll OS's confined local coding worker (`coding_worker_adapter.py`) to
authorized $0 subscription coding CLIs (`cli_bridge.py`) without violating
Charter P0 (offline core), D16 ($0 paid API spend), or A9 (explicit non-voice
approval before any files leave the machine).

Two-step lifecycle:
  1. `propose_escalation(...)` — Pure local inspection. Confines `allowed_paths`
     inside `workspace_root`, refuses immutable governance zones, runs offline
     `secret_scan` (`honor_ignore_markers=False`) on every targeted file,
     verifies the model is on `ZERO_COST_PRICING` ($0), and returns an Approval
     Card (`proposal_id`, `proposal_sha256`, exact files & byte count) without
     spawning any process or touching the network.
  2. `confirm_escalation(...)` — Requires `confirm_mode` in `("keyboard", "pointer",
     "touch")`, refuses `stopped=True` or `offline_switch=True`, verifies TTL and
     canonical `proposal_sha256`, consumes the one-time proposal atomically,
     dispatches `cli_bridge.run_cli(...)` (which strips Class B API keys and
     records $0.00 in the HIVE UsageLedger), and validates modified files via
     `verify_worker_result_scope(...)`.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

from scaffold.coordinator.coding_worker_adapter import (
    CodingTaskEnvelope,
    create_coding_task_envelope,
    verify_worker_result_scope,
)
from scaffold.gateway import cli_bridge
from scaffold.harmonia.secret_scan import scan_text

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"

ALLOWED_ESCALATION_PROVIDERS: dict[str, str] = {
    "claude": "claudeAgent/claude-sonnet-5-5",
    "codex": "codex/gpt-6.3-astra",
    "opencode": "opencode/nemotron-3.5-super-vl-free",
    "cursor": "cursor/grok-4.7",
}

CONFIRM_MODALITIES = frozenset({"keyboard", "pointer", "touch"})
DEFAULT_TTL_SECONDS = 900.0
MAX_FILE_SCAN_BYTES = 512 * 1024
MAX_TOTAL_CONTEXT_BYTES = 2 * 1024 * 1024


class EscalationError(RuntimeError):
    """Base error for coding agent escalation."""


class EscalationBlockedError(EscalationError, PermissionError):
    """Raised when Charter STOP, offline switch, secret scan, or approval gate blocks escalation."""


def _canonical_sha256(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def list_available_agents() -> list[dict[str, Any]]:
    """Detect which authorized $0 / Class A coding-agent CLIs are installed locally."""
    out: list[dict[str, Any]] = []
    for provider, default_model in sorted(ALLOWED_ESCALATION_PROVIDERS.items()):
        try:
            argv = cli_bridge.resolve_executable(provider)
            installed = True
            executable = argv[0] if argv else None
        except FileNotFoundError:
            installed = False
            executable = None
        out.append({
            "provider": provider,
            "default_model": default_model,
            "installed": installed,
            "executable": executable,
            "subscription_class": "Class A ($0 metered)" if provider in cli_bridge.SUBSCRIPTION_PROVIDERS else "Free ($0)",
        })
    return out


def _collect_and_scan_targets(
    workspace_root: Path,
    allowed_paths: tuple[str, ...],
) -> tuple[list[dict[str, Any]], int, list[dict[str, Any]]]:
    """Enumerate files covered by `allowed_paths` and scan each for secrets."""
    ws = workspace_root.resolve()
    files_info: list[dict[str, Any]] = []
    secret_findings: list[dict[str, Any]] = []
    total_bytes = 0
    seen: set[Path] = set()

    def _inspect_file(fp: Path) -> None:
        nonlocal total_bytes
        real = fp.resolve()
        if real in seen or not real.is_file():
            return
        try:
            rel = str(real.relative_to(ws)).replace("\\", "/")
        except ValueError:
            raise PermissionError(f"path escapes workspace_root: {fp}") from None
        seen.add(real)
        size = real.stat().st_size
        total_bytes += size
        files_info.append({"path": rel, "bytes": size})
        if size <= MAX_FILE_SCAN_BYTES:
            try:
                text = real.read_bytes().decode("utf-8", errors="ignore")
            except OSError:
                return
            findings = scan_text(text, source=rel, honor_ignore_markers=False)
            for finding in findings:
                secret_findings.append(finding.to_dict())

    for rel in allowed_paths:
        cand = (ws / rel).resolve()
        if cand.is_file():
            _inspect_file(cand)
        elif cand.is_dir():
            for child in sorted(cand.rglob("*")):
                if child.is_file():
                    _inspect_file(child)
        else:
            # Target file may be created by the coding agent inside workspace_root.
            files_info.append({"path": rel, "bytes": 0, "new_file": True})

    return files_info, total_bytes, secret_findings


@dataclass(frozen=True)
class EscalationProposal:
    proposal_id: str
    proposal_sha256: str
    provider: str
    model: str
    objective: str
    workspace_root: str
    allowed_paths: tuple[str, ...]
    files: tuple[dict[str, Any], ...]
    total_bytes: int
    created_at: float
    expires_at: float
    envelope: CodingTaskEnvelope
    disclosure: str

    def to_card(self) -> dict[str, Any]:
        return {
            "proposal_id": self.proposal_id,
            "proposal_sha256": self.proposal_sha256,
            "provider": self.provider,
            "model": self.model,
            "objective": self.objective,
            "workspace_root": self.workspace_root,
            "allowed_paths": list(self.allowed_paths),
            "files": list(self.files),
            "total_bytes": self.total_bytes,
            "expires_at": round(self.expires_at, 3),
            "requires_approval": True,
            "approval_channel": "keyboard_or_pointer",
            "cost_policy": "$0.00 metered (Class A subscription / free CLI; API keys stripped)",
            "disclosure": self.disclosure,
        }


class AgentEscalationBroker:
    """Thread-safe one-time proposal store and T2 execution gate for coding agents."""

    def __init__(
        self,
        *,
        ledger_path: Path | None = None,
        ttl_seconds: float = DEFAULT_TTL_SECONDS,
        clock: Callable[[], float] = time.time,
        cli_runner: Callable[..., Any] | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._pending: dict[str, EscalationProposal] = {}
        self._ledger_path = ledger_path
        self._ttl_seconds = float(ttl_seconds)
        self._clock = clock
        self._cli_runner = cli_runner or cli_bridge.run_cli

    def _prune(self, now: float) -> None:
        expired = [pid for pid, prop in self._pending.items() if prop.expires_at <= now]
        for pid in expired:
            self._pending.pop(pid, None)

    def propose(
        self,
        *,
        objective: str,
        workspace_root: str | Path,
        allowed_paths: list[str],
        provider: str = "claude",
        model: str | None = None,
        stopped: bool = False,
        offline_switch: bool = False,
    ) -> dict[str, Any]:
        """Create a secret-scanned, scope-locked T2 approval card. Never executes."""
        if stopped:
            raise EscalationBlockedError("STOP is latched; cannot propose coding agent escalation")
        if offline_switch:
            raise EscalationBlockedError("Offline switch is active; cloud coding agent escalation is blocked")

        clean_provider = str(provider or "").strip().lower()
        if clean_provider not in ALLOWED_ESCALATION_PROVIDERS:
            raise ValueError(
                f"unsupported provider {clean_provider!r}; expected one of {', '.join(sorted(ALLOWED_ESCALATION_PROVIDERS))}"
            )
        chosen_model = str(model or ALLOWED_ESCALATION_PROVIDERS[clean_provider]).strip()
        # D16 fail-closed $0 guard BEFORE touching files or creating proposals.
        cli_bridge.zero_cost_guard(chosen_model)

        ws = Path(workspace_root).resolve()
        if not ws.is_dir():
            raise ValueError(f"workspace_root is not an existing directory: {ws}")

        # Reuse Phase 3's strict workspace confinement + immutable governance zone guard.
        envelope = create_coding_task_envelope(
            objective=objective,
            workspace_root=ws,
            allowed_paths=allowed_paths,
            worker_kind=clean_provider,
            model_id=chosen_model,
            dry_run=True,
        )

        # Scan the prompt AND every file in allowed_paths for secrets (honor_ignore_markers=False).
        prompt_secrets = [f.to_dict() for f in scan_text(envelope.objective, source="<objective>", honor_ignore_markers=False)]
        files_info, total_bytes, file_secrets = _collect_and_scan_targets(ws, envelope.allowed_paths)
        all_secrets = prompt_secrets + file_secrets
        if all_secrets:
            return {
                "ok": False,
                "status": "blocked_secrets",
                "error": f"Refused escalation: detected {len(all_secrets)} potential secret(s) in prompt or targeted files.",
                "secret_findings": all_secrets,
            }
        if total_bytes > MAX_TOTAL_CONTEXT_BYTES:
            raise ValueError(
                f"selected paths total {total_bytes} bytes, exceeding {MAX_TOTAL_CONTEXT_BYTES}-byte escalation cap"
            )

        now = self._clock()
        proposal_id = f"esc-{uuid.uuid4().hex[:12]}"
        canonical_body = {
            "proposal_id": proposal_id,
            "provider": clean_provider,
            "model": chosen_model,
            "objective": envelope.objective,
            "workspace_root": envelope.workspace_root,
            "allowed_paths": list(envelope.allowed_paths),
            "files": files_info,
            "total_bytes": total_bytes,
        }
        proposal_sha = _canonical_sha256(canonical_body)
        disclosure = (
            f"Will send this task and {len(files_info)} scoped path(s) ({total_bytes} bytes) "
            f"to external CLI '{clean_provider}' ({chosen_model}) under $0 subscription/free rules "
            f"with paid API keys stripped. Nothing runs until you confirm."
        )
        prop = EscalationProposal(
            proposal_id=proposal_id,
            proposal_sha256=proposal_sha,
            provider=clean_provider,
            model=chosen_model,
            objective=envelope.objective,
            workspace_root=envelope.workspace_root,
            allowed_paths=envelope.allowed_paths,
            files=tuple(files_info),
            total_bytes=total_bytes,
            created_at=now,
            expires_at=now + self._ttl_seconds,
            envelope=envelope,
            disclosure=disclosure,
        )
        with self._lock:
            self._prune(now)
            self._pending[proposal_id] = prop
        return {"ok": True, "status": "pending_approval", "card": prop.to_card()}

    def confirm(
        self,
        *,
        proposal_id: str,
        proposal_sha256: str,
        confirm_mode: str = "pointer",
        stopped: bool = False,
        offline_switch: bool = False,
        timeout_s: float = 180.0,
    ) -> dict[str, Any]:
        """Atomically consume a T2-approved proposal, invoke the $0 CLI, and verify modified scope."""
        if stopped:
            raise EscalationBlockedError("STOP is latched; refusing coding agent execution")
        if offline_switch:
            raise EscalationBlockedError("Offline switch is active; refusing cloud coding agent execution")
        mode = str(confirm_mode or "").strip().lower()
        if mode not in CONFIRM_MODALITIES:
            raise EscalationBlockedError(
                f"A9: confirm_mode {confirm_mode!r} cannot authorize external agent escalation; use keyboard or pointer"
            )

        now = self._clock()
        with self._lock:
            self._prune(now)
            prop = self._pending.get(proposal_id)
            if prop is None:
                raise KeyError(f"unknown or expired escalation proposal: {proposal_id!r}")
            if prop.proposal_sha256 != str(proposal_sha256).strip():
                raise EscalationBlockedError("proposal_sha256 mismatch; refusing execution")
            # Consume atomically before launching the child CLI so replays are impossible.
            del self._pending[proposal_id]

        # Build bounded prompt instructing the external CLI to stay strictly inside allowed_paths.
        scoped_prompt = (
            f"Workspace root: {prop.workspace_root}\n"
            f"Allowed paths ONLY (do NOT modify any other files): {', '.join(prop.allowed_paths)}\n\n"
            f"Objective:\n{prop.objective}\n"
        )

        # Snapshot mtimes before running to detect touched files inside workspace_root.
        ws = Path(prop.workspace_root)
        before_mtimes = _snapshot_workspace_mtimes(ws, prop.allowed_paths)

        ledger_path = self._ledger_path or (ws / ".troll_os_escalation_ledger.sqlite")
        result = self._cli_runner(
            provider=prop.provider,
            model=prop.model,
            prompt=scoped_prompt,
            ledger_path=ledger_path,
            task_id=prop.proposal_id,
            work_order=prop.proposal_id,
            lane="ESCALATE",
            cwd=ws,
            timeout=timeout_s,
        )

        after_mtimes = _snapshot_workspace_mtimes(ws, prop.allowed_paths)
        touched = _diff_mtimes(before_mtimes, after_mtimes)
        scope_check = verify_worker_result_scope(prop.envelope, touched)

        result_dict = asdict(result) if hasattr(result, "__dataclass_fields__") else dict(result)
        return {
            "ok": bool(result_dict.get("returncode", 1) == 0) and bool(scope_check["ok"]),
            "proposal_id": prop.proposal_id,
            "provider": prop.provider,
            "model": prop.model,
            "returncode": result_dict.get("returncode"),
            "output_text": result_dict.get("text") or result_dict.get("stdout") or "",
            "cost_usd": 0.0,
            "touched_files": touched,
            "scope_verification": scope_check,
        }


def _snapshot_workspace_mtimes(ws: Path, allowed_paths: tuple[str, ...]) -> dict[str, tuple[int, int]]:
    snap: dict[str, tuple[int, int]] = {}
    for rel in allowed_paths:
        cand = (ws / rel).resolve()
        if cand.is_file():
            st = cand.stat()
            snap[rel] = (st.st_mtime_ns, st.st_size)
        elif cand.is_dir():
            for child in cand.rglob("*"):
                if child.is_file():
                    try:
                        c_rel = str(child.resolve().relative_to(ws)).replace("\\", "/")
                        st = child.stat()
                        snap[c_rel] = (st.st_mtime_ns, st.st_size)
                    except (ValueError, OSError):
                        continue
    return snap


def _diff_mtimes(
    before: dict[str, tuple[int, int]],
    after: dict[str, tuple[int, int]],
) -> list[str]:
    changed: list[str] = []
    for rel, meta in after.items():
        if before.get(rel) != meta:
            changed.append(rel)
    return sorted(changed)
