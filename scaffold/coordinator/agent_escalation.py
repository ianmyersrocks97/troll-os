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
import math
import os
import shutil
import stat
import tempfile
import threading
import time
import uuid
from dataclasses import asdict, dataclass, replace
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
MIN_TIMEOUT_SECONDS = 1.0
MAX_TIMEOUT_SECONDS = 600.0


def _validate_timeout(timeout_s: Any) -> float:
    if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)):
        raise ValueError(f"timeout_s must be a finite number in [{MIN_TIMEOUT_SECONDS}, {MAX_TIMEOUT_SECONDS}], got {timeout_s!r}")
    try:
        val = float(timeout_s)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(
            f"timeout_s must be a finite number in [{MIN_TIMEOUT_SECONDS}, {MAX_TIMEOUT_SECONDS}], got {timeout_s!r}"
        ) from exc
    if not math.isfinite(val) or val < MIN_TIMEOUT_SECONDS or val > MAX_TIMEOUT_SECONDS:
        raise ValueError(f"timeout_s must be in [{MIN_TIMEOUT_SECONDS}, {MAX_TIMEOUT_SECONDS}], got {timeout_s!r}")
    return val


def _is_link(path: Path) -> bool:
    if path.is_symlink():
        return True
    try:
        st = os.lstat(path)
    except OSError:
        return False
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & reparse_flag)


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


def _check_no_links_to_root(cand: Path, ws: Path) -> None:
    if _is_link(cand):
        raise EscalationBlockedError(f"symlink/junction refused in escalation scope: {cand}")
    probe = cand.parent
    while probe != ws and probe != probe.parent:
        if probe.exists() and _is_link(probe):
            raise EscalationBlockedError(f"intermediate symlink/junction refused in escalation scope: {probe}")
        probe = probe.parent


def _collect_and_scan_targets(
    workspace_root: Path,
    allowed_paths: tuple[str, ...],
) -> tuple[list[dict[str, Any]], int, list[dict[str, Any]]]:
    """Enumerate files covered by `allowed_paths`, hash every byte, and fail-closed scan for secrets."""
    ws = workspace_root.resolve()
    files_info: list[dict[str, Any]] = []
    secret_findings: list[dict[str, Any]] = []
    total_bytes = 0
    seen: set[Path] = set()

    def _inspect_file(fp: Path) -> None:
        nonlocal total_bytes
        if _is_link(fp):
            raise EscalationBlockedError(f"symlink/junction refused in escalation scope: {fp}")
        real = fp.resolve()
        if real in seen:
            return
        try:
            rel = str(real.relative_to(ws)).replace("\\", "/")
        except ValueError:
            raise PermissionError(f"path escapes workspace_root: {fp}") from None
        seen.add(real)
        try:
            st = real.stat()
        except OSError as exc:
            raise EscalationBlockedError(f"cannot stat targeted file {rel!r}: {exc}") from exc
        size = st.st_size
        if size > MAX_FILE_SCAN_BYTES:
            raise EscalationBlockedError(
                f"file {rel!r} ({size} bytes) exceeds {MAX_FILE_SCAN_BYTES}-byte secret-scan limit"
            )
        try:
            raw_bytes = real.read_bytes()
        except OSError as exc:
            raise EscalationBlockedError(f"cannot read targeted file {rel!r} for secret scan: {exc}") from exc
        total_bytes += len(raw_bytes)
        file_sha = hashlib.sha256(raw_bytes).hexdigest()
        files_info.append({"path": rel, "bytes": len(raw_bytes), "sha256": file_sha})
        text = raw_bytes.decode("utf-8", errors="ignore")
        for finding in scan_text(text, source=rel, honor_ignore_markers=False):
            secret_findings.append(finding.to_dict())

    for rel in allowed_paths:
        raw_cand = ws / rel
        _check_no_links_to_root(raw_cand, ws)
        cand = raw_cand.resolve()
        try:
            cand.relative_to(ws)
        except ValueError:
            raise PermissionError(f"path escapes workspace_root: {rel}") from None
        if cand.is_file():
            _inspect_file(raw_cand)
        elif cand.is_dir():
            for dirpath, dirnames, filenames in os.walk(cand, followlinks=False):
                dp = Path(dirpath)
                for dname in list(sorted(dirnames)):
                    sub = dp / dname
                    if _is_link(sub):
                        raise EscalationBlockedError(f"symlink/junction directory refused in escalation scope: {sub}")
                for fname in sorted(filenames):
                    _inspect_file(dp / fname)
        else:
            # Target file may be created by the coding agent inside workspace_root.
            files_info.append({"path": rel, "bytes": 0, "new_file": True, "sha256": None})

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
        is_stopped_fn: Callable[[], bool] | None = None,
        is_offline_fn: Callable[[], bool] | None = None,
        membrane_factory: Callable[[], Any] | None = None,
        provenance_hook: Callable[[dict[str, Any]], Any] | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._pending: dict[str, EscalationProposal] = {}
        self._ledger_path = ledger_path
        self._ttl_seconds = float(ttl_seconds)
        self._clock = clock
        self._cli_runner = cli_runner or cli_bridge.run_cli
        self._is_stopped_fn = is_stopped_fn
        self._is_offline_fn = is_offline_fn
        self._membrane_factory = membrane_factory
        self._provenance_hook = provenance_hook

    def _effective_stopped(self, stopped: bool) -> bool:
        if stopped:
            return True
        if self._is_stopped_fn is None:
            return False
        try:
            return bool(self._is_stopped_fn())
        except Exception:  # noqa: BLE001 - fail closed when STOP state cannot be read
            return True

    def _effective_offline(self, offline_switch: bool) -> bool:
        if offline_switch:
            return True
        if self._is_offline_fn is None:
            return False
        try:
            return bool(self._is_offline_fn())
        except Exception:  # noqa: BLE001 - fail closed when offline switch cannot be read
            return True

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
        if self._effective_stopped(stopped):
            raise EscalationBlockedError("STOP is latched; cannot propose coding agent escalation")
        if self._effective_offline(offline_switch):
            raise EscalationBlockedError("Offline switch is active; cloud coding agent escalation is blocked")

        clean_provider = str(provider or "").strip().lower()
        if clean_provider not in ALLOWED_ESCALATION_PROVIDERS:
            raise ValueError(
                f"unsupported provider {clean_provider!r}; expected one of {', '.join(sorted(ALLOWED_ESCALATION_PROVIDERS))}"
            )
        chosen_model = str(model or ALLOWED_ESCALATION_PROVIDERS[clean_provider]).strip()
        # D16 fail-closed $0 + provider-binding guard BEFORE touching files or creating proposals.
        cli_bridge.validate_provider_model(clean_provider, chosen_model)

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
        """Atomically consume a T2-approved proposal, re-verify content/secrets, invoke the $0 CLI, and verify full workspace scope."""
        validated_timeout = _validate_timeout(timeout_s)
        if self._effective_stopped(stopped):
            raise EscalationBlockedError("STOP is latched; refusing coding agent execution")
        if self._effective_offline(offline_switch):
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

        ws = Path(prop.workspace_root)
        # Re-hash and re-scan objective + every scoped file immediately before spawning.
        prompt_secrets = [f.to_dict() for f in scan_text(prop.objective, source="<objective>", honor_ignore_markers=False)]
        current_files, current_total_bytes, file_secrets = _collect_and_scan_targets(ws, prop.allowed_paths)
        if prompt_secrets or file_secrets:
            raise EscalationBlockedError("Refused execution: secret detected on pre-execution re-scan")
        if current_files != list(prop.files) or current_total_bytes != prop.total_bytes:
            raise EscalationBlockedError("Refused execution: targeted files changed since approval")

        if self._effective_stopped(stopped):
            raise EscalationBlockedError("STOP is latched; refusing coding agent execution")
        effective_offline = self._effective_offline(offline_switch)
        if effective_offline:
            raise EscalationBlockedError("Offline switch is active; refusing cloud coding agent execution")

        # Stage ONLY the approved & secret-scanned files into an isolated temp workspace (N-4).
        staging = _stage_approved_files(ws, prop.files, prop.allowed_paths, prop.proposal_id)
        staging_envelope = replace(prop.envelope, workspace_root=str(staging))
        scoped_prompt = (
            f"Workspace root: {staging}\n"
            f"Allowed paths ONLY (do NOT modify any other files): {', '.join(prop.allowed_paths)}\n\n"
            f"Objective:\n{prop.objective}\n"
        )

        # Default ledger stays strictly outside both real workspace and staging dir.
        ledger_path = self._ledger_path or (
            Path(tempfile.gettempdir()) / f"troll_os_escalation_{prop.proposal_id}.jsonl"
        )
        before_snap = _snapshot_workspace(staging)

        membrane = None
        prov_hook = self._provenance_hook
        provenance_path = ledger_path.with_name(ledger_path.name + ".egress_provenance.jsonl")
        result: Any = None
        run_exc: BaseException | None = None
        touched: list[str] = []
        deleted: list[str] = []
        scope_check: dict[str, Any] = {"ok": False, "violations": ["not_run"], "accepted_files": []}
        applied = False
        try:
            if self._membrane_factory is not None:
                membrane = self._membrane_factory()
            elif prov_hook is None:
                def _durable_prov(record: dict[str, Any]) -> None:
                    provenance_path.parent.mkdir(parents=True, exist_ok=True)
                    entry = {
                        "ts": round(time.time(), 3),
                        "proposal_id": prop.proposal_id,
                        "files_count": len(prop.files),
                        "total_bytes": prop.total_bytes,
                        **record,
                    }
                    with provenance_path.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(entry, sort_keys=True) + "\n")

                prov_hook = _durable_prov

            live_stop_check = lambda: self._effective_stopped(stopped)
            try:
                result = self._cli_runner(
                    ledger_path=ledger_path,
                    provider=prop.provider,
                    model=prop.model,
                    prompt=scoped_prompt,
                    task_id=prop.proposal_id,
                    timeout=validated_timeout,
                    cwd=staging,
                    data_class="P1",
                    route_max_class="P1",
                    opted_in_p1=True,
                    offline_switch=effective_offline,
                    membrane=membrane,
                    provenance_hook=prov_hook,
                    stop_check=live_stop_check,
                )
            except BaseException as exc:
                run_exc = exc
        finally:
            if membrane is not None and hasattr(membrane, "close"):
                membrane.close()
            # Audit staging workspace on EVERY exit path (normal, STOP, timeout, crash) after tree teardown (N-3).
            after_snap = _snapshot_workspace(staging)
            touched, deleted = _diff_workspace(before_snap, after_snap)
            scope_check = verify_worker_result_scope(staging_envelope, touched)
            try:
                if run_exc is None:
                    result_dict = asdict(result) if hasattr(result, "__dataclass_fields__") else dict(result)
                    if (
                        int(result_dict.get("returncode", 1) or 0) == 0
                        and scope_check["ok"]
                        and not self._effective_stopped(stopped)
                        and not self._effective_offline(offline_switch)
                    ):
                        # Re-verify real workspace scoped files did not drift while the CLI ran.
                        now_files, now_total, now_secrets = _collect_and_scan_targets(ws, prop.allowed_paths)
                        if not now_secrets and now_files == list(prop.files) and now_total == prop.total_bytes:
                            _apply_staged_changes(ws, staging, touched, deleted)
                            applied = True
            finally:
                shutil.rmtree(staging, ignore_errors=True)

        if run_exc is not None:
            audit_note = f" [post-abort audit: touched={touched}, deleted={deleted}, scope_ok={scope_check['ok']}]"
            try:
                wrapped = type(run_exc)(f"{run_exc}{audit_note}")
            except Exception:  # noqa: BLE001 - preserve original exception if custom ctor fails
                wrapped = run_exc
            wrapped.touched_files = touched  # type: ignore[attr-defined]
            wrapped.deleted_files = deleted  # type: ignore[attr-defined]
            wrapped.scope_verification = scope_check  # type: ignore[attr-defined]
            raise wrapped from run_exc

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
            "deleted_files": deleted,
            "scope_verification": scope_check,
            "staged_isolated": True,
            "applied_to_workspace": applied,
            "egress_provenance_recorded": True,
        }


def _stage_approved_files(
    ws: Path,
    files: tuple[dict[str, Any], ...],
    allowed_paths: tuple[str, ...],
    proposal_id: str,
) -> Path:
    """Copy ONLY approved, secret-scanned scoped files into an isolated temp workspace."""
    staging = Path(tempfile.mkdtemp(prefix=f"troll_esc_{proposal_id}_")).resolve()
    try:
        for rel in allowed_paths:
            cand = (ws / rel).resolve()
            if cand.is_dir():
                dst_dir = (staging / rel).resolve()
                if not dst_dir.is_relative_to(staging):
                    raise EscalationBlockedError(f"staged directory escapes staging root: {rel}")
                dst_dir.mkdir(parents=True, exist_ok=True)
        for entry in files:
            rel = str(entry["path"])
            dst = staging / rel
            if not dst.resolve().is_relative_to(staging):
                raise EscalationBlockedError(f"staged path escapes staging root: {rel}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            if entry.get("new_file"):
                continue
            src = ws / rel
            if _is_link(src):
                raise EscalationBlockedError(f"symlink/junction refused during staging: {src}")
            dst.write_bytes(src.read_bytes())
        return staging
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def _apply_staged_changes(ws: Path, staging: Path, touched: list[str], deleted: list[str]) -> None:
    """Apply validated in-scope changes from isolated staging back to the real workspace atomically."""
    ws_root = ws.resolve()
    stage_root = staging.resolve()
    del_set = set(deleted)
    for rel in touched:
        dst = ws_root / rel
        _check_no_links_to_root(dst, ws_root)
        if not dst.resolve().is_relative_to(ws_root):
            raise EscalationBlockedError(f"apply target escapes workspace_root: {rel}")
        if rel in del_set:
            if dst.exists() and dst.is_file() and not _is_link(dst):
                dst.unlink()
            continue
        src = stage_root / rel
        if _is_link(src):
            raise EscalationBlockedError(f"refusing symlink created in staging workspace: {rel}")
        if not src.resolve().is_relative_to(stage_root) or not src.is_file():
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=dst.parent, suffix=".esc.tmp")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(src.read_bytes())
            os.replace(tmp_name, dst)
        except BaseException:
            Path(tmp_name).unlink(missing_ok=True)
            raise


def _snapshot_workspace(
    ws: Path,
    *,
    exclude_paths: set[Path] | None = None,
) -> dict[str, tuple[int, int, str | None]]:
    """Snapshot every regular file and symlink in the entire workspace root without following dir links."""
    root = ws.resolve()
    excludes = exclude_paths or set()
    snap: dict[str, tuple[int, int, str | None]] = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dp = Path(dirpath)
        keep_dirs: list[str] = []
        for dname in dirnames:
            sub = dp / dname
            if _is_link(sub):
                try:
                    rel = str(sub.relative_to(root)).replace("\\", "/")
                    st = os.lstat(sub)
                    target = os.readlink(sub)
                    snap[rel] = (st.st_mtime_ns, st.st_size, "link:" + hashlib.sha256(target.encode("utf-8", errors="replace")).hexdigest())
                except OSError:
                    continue
                continue
            keep_dirs.append(dname)
        dirnames[:] = keep_dirs
        for fname in filenames:
            fp = dp / fname
            try:
                if fp.resolve() in excludes:
                    continue
            except OSError:
                pass
            try:
                rel = str(fp.relative_to(root)).replace("\\", "/")
            except ValueError:
                continue
            try:
                st = os.lstat(fp)
                if _is_link(fp):
                    target = os.readlink(fp)
                    digest: str | None = "link:" + hashlib.sha256(target.encode("utf-8", errors="replace")).hexdigest()
                elif stat.S_ISREG(st.st_mode) and st.st_size <= MAX_FILE_SCAN_BYTES:
                    digest = hashlib.sha256(fp.read_bytes()).hexdigest()
                else:
                    digest = None
                snap[rel] = (st.st_mtime_ns, st.st_size, digest)
            except OSError:
                continue
    return snap


def _diff_workspace(
    before: dict[str, tuple[int, int, str | None]],
    after: dict[str, tuple[int, int, str | None]],
) -> tuple[list[str], list[str]]:
    touched = sorted(rel for rel in (set(before) | set(after)) if before.get(rel) != after.get(rel))
    deleted = sorted(rel for rel in before if rel not in after)
    return touched, deleted
