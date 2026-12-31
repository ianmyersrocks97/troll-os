"""Local Coding Worker Protocol Adapter (Phase 3 #14 Cline / Apache-2.0 Worker Pattern).

Provides a clean, loopback-only JSON task envelope and patch-scope verifier for dispatching
bounded coding work from Trollie to local coding workers (Cline/OpenCode/Ruflo/local LLM):
- Enforces strictly loopback model endpoints (`http://127.0.0.1:8080/v1` default).
- Confines `allowed_paths` inside `workspace_root` and refuses any path inside immutable
  governance zones (`reforge_gate.py`, `decisions/`, `evals/`, `pins.yaml`, etc.).
- Verifies worker-reported modified files strictly match `allowed_paths` before handing off
  to Phase 2's `run_build_review_loop`.
"""
from __future__ import annotations

import urllib.parse
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from scaffold.evals.selective_tests import is_immutable_zone_path

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

DEFAULT_LOCAL_LLM_BASE = "http://127.0.0.1:8080/v1"
_LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})


def validate_worker_llm_base(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or (parsed.hostname or "").lower() not in _LOOPBACK:
        raise ValueError(f"Charter P0: coding worker must target loopback LLM only, got {url!r}")
    return url.rstrip("/")


def _norm_confined(rel_path: str, workspace_root: Path) -> str:
    ws = workspace_root.resolve()
    cand = (ws / rel_path).resolve()
    try:
        rel = cand.relative_to(ws)
    except ValueError as exc:
        raise ValueError(f"path escapes workspace_root: {rel_path!r}") from exc
    return str(rel).replace("\\", "/")


@dataclass(frozen=True)
class CodingTaskEnvelope:
    task_id: str
    worker_kind: str
    objective: str
    workspace_root: str
    allowed_paths: tuple[str, ...]
    llm_base_url: str
    model_id: str
    max_turns: int
    max_tokens: int
    dry_run: bool

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "allowed_paths": list(self.allowed_paths)}


def create_coding_task_envelope(
    *,
    objective: str,
    workspace_root: Path,
    allowed_paths: list[str],
    worker_kind: str = "cline_local",
    llm_base_url: str = DEFAULT_LOCAL_LLM_BASE,
    model_id: str = "local-everyday",
    max_turns: int = 8,
    max_tokens: int = 4096,
    dry_run: bool = False,
) -> CodingTaskEnvelope:
    """Create a strictly confined, loopback-only coding worker task envelope."""
    clean_obj = " ".join(str(objective or "").split()).strip()
    if not clean_obj:
        raise ValueError("objective must be non-empty")
    if not allowed_paths:
        raise ValueError("allowed_paths must list at least one target file or folder")
    safe_base = validate_worker_llm_base(llm_base_url)
    ws = Path(workspace_root).resolve()

    confined: list[str] = []
    for raw_p in allowed_paths:
        rel = _norm_confined(raw_p, ws)
        if is_immutable_zone_path(rel):
            raise PermissionError(f"immutable governance zone cannot be delegated to coding worker: {rel}")
        confined.append(rel)

    return CodingTaskEnvelope(
        task_id=f"cw-{uuid.uuid4().hex[:12]}",
        worker_kind=str(worker_kind).strip().lower(),
        objective=clean_obj[:1000],
        workspace_root=str(ws),
        allowed_paths=tuple(sorted(set(confined))),
        llm_base_url=safe_base,
        model_id=str(model_id).strip(),
        max_turns=max(1, min(25, int(max_turns))),
        max_tokens=max(256, min(32768, int(max_tokens))),
        dry_run=bool(dry_run),
    )


def verify_worker_result_scope(envelope: CodingTaskEnvelope, modified_files: list[str]) -> dict[str, Any]:
    """Verify every file modified by the coding worker stayed strictly within `allowed_paths`."""
    ws = Path(envelope.workspace_root)
    violations: list[str] = []
    accepted: list[str] = []

    for raw_p in modified_files:
        try:
            rel = _norm_confined(raw_p, ws)
        except ValueError as exc:
            violations.append(str(exc))
            continue
        if is_immutable_zone_path(rel):
            violations.append(f"immutable_zone:{rel}")
            continue
        in_scope = any(rel == a or rel.startswith(a.rstrip("/") + "/") for a in envelope.allowed_paths)
        if not in_scope:
            violations.append(f"out_of_scope:{rel}")
        else:
            accepted.append(rel)

    return {
        "ok": len(violations) == 0,
        "task_id": envelope.task_id,
        "accepted_files": sorted(set(accepted)),
        "violations": violations,
        "ready_for_build_review_loop": len(violations) == 0 and len(accepted) > 0,
    }
