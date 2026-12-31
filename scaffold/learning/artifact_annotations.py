"""Artifact-first human annotation loop for Troll OS / Live Desk View (Phase 1 #2).

Bridges Trollie task artifacts with:
1. Per-profile local JSONL persistence (`<profile_dir>/artifact_annotations.jsonl`).
2. Optional loopback-only sync to local Apache-2.0 `D:\\External Tools\\artifact-server`
   using a strict no-proxy, no-redirect opener (`ProxyHandler({})`, `_NoRedirect`) so
   private correction text never leaks through HTTP_PROXY or redirects off loopback.
   URL validation runs BEFORE local persistence so bad URLs never write duplicate rows.
3. Non-PII summary signals to `scaffold.learning.flight_recorder`.
4. Local routing/quality hints via `recent_hints_for_desk()` for future Trollie plans.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from scaffold.learning import flight_recorder

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

ALLOWED_RATINGS = frozenset({"good", "needs_fix", "wrong_desk"})
_TASK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$")
_SAFE_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a: Any, **k: Any) -> None:
        return None


_LOOPBACK_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def validate_task_id(task_id: str) -> str:
    clean = str(task_id or "").strip()
    if not _TASK_ID_RE.fullmatch(clean):
        raise ValueError("invalid task_id")
    return clean


def _validate_loopback_url(url: str) -> str:
    clean = url.strip().rstrip("/")
    parsed = urllib.parse.urlparse(clean)
    _ = parsed.port  # Validates numeric port (raises ValueError on e.g. http://127.0.0.1:abc) before any write!
    if parsed.scheme not in ("http", "https") or (parsed.hostname or "").lower() not in _LOOPBACK_HOSTS:
        raise ValueError("artifact_server_url must be loopback (127.0.0.1 / localhost / ::1) per Charter P0")
    return clean


def _sync_to_artifact_server(record: dict[str, Any], server_url: str, *, timeout_s: float = 1.5) -> bool:
    """Optionally push an annotation comment to local loopback artifact-server (no proxy, no redirects)."""
    clean = _validate_loopback_url(server_url)
    endpoint = f"{clean}/api/artifacts/{urllib.parse.quote(record['task_id'])}/comments"
    payload = json.dumps({
        "annotation_id": record["annotation_id"],
        "desk_id": record["desk_id"],
        "rating": record["rating"],
        "artifact_name": record["artifact_name"],
        "body": record["correction"],
        "tags": record["tags"],
        "anchor": record["anchor"],
        "created_at": record["created_at"],
    }).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with _LOOPBACK_OPENER.open(req, timeout=timeout_s) as resp:
            return 200 <= getattr(resp, "status", 0) < 300
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


class ArtifactAnnotationStore:
    """Per-profile local JSONL store for human artifact review annotations and routing hints."""

    def __init__(self, profile_dir: Path, *, artifact_server_url: str | None = None) -> None:
        self.profile_dir = Path(profile_dir)
        self.store_path = self.profile_dir / "artifact_annotations.jsonl"
        self.artifact_server_url = (
            artifact_server_url
            if artifact_server_url is not None
            else os.environ.get("HIVE_ARTIFACT_SERVER_URL", "").strip()
        )

    def add(
        self,
        *,
        task_id: str,
        rating: str,
        desk_id: str = "general",
        artifact_name: str = "",
        correction: str = "",
        tags: list[str] | None = None,
        anchor: str = "",
    ) -> dict[str, Any]:
        # Validate loopback URL FIRST before writing to disk so invalid config never leaves duplicate rows!
        if self.artifact_server_url:
            _validate_loopback_url(self.artifact_server_url)

        clean_task = validate_task_id(task_id)
        clean_rating = str(rating or "").strip().lower()
        if clean_rating not in ALLOWED_RATINGS:
            raise ValueError(f"rating must be one of {sorted(ALLOWED_RATINGS)}")
        clean_desk = str(desk_id or "general").strip().lower()[:64]
        if not _SAFE_SLUG_RE.fullmatch(clean_desk):
            clean_desk = "general"
        clean_tags = [
            str(t).strip().lower()[:32]
            for t in (tags or [])
            if isinstance(t, str) and str(t).strip()
        ][:12]
        clean_corr = str(correction or "").strip()[:2000]
        clean_artifact = Path(str(artifact_name or "")).name[:120] if artifact_name else ""
        clean_anchor = str(anchor or "").strip()[:120]

        record = {
            "annotation_id": f"ann-{uuid.uuid4().hex[:12]}",
            "task_id": clean_task,
            "desk_id": clean_desk,
            "rating": clean_rating,
            "artifact_name": clean_artifact,
            "correction": clean_corr,
            "tags": clean_tags,
            "anchor": clean_anchor,
            "created_at": round(time.time(), 3),
        }

        self.profile_dir.mkdir(parents=True, exist_ok=True)
        with self.store_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

        synced = False
        if self.artifact_server_url:
            synced = _sync_to_artifact_server(record, self.artifact_server_url)

        flight_recorder.record(
            f"artifact_annotation.{clean_desk}",
            "ok" if clean_rating == "good" else "check_failed",
            settings=f"rating={clean_rating}|tags={len(clean_tags)}",
        )
        return {"ok": True, "annotation": record, "synced_to_artifact_server": synced}

    def list_for_task(self, task_id: str, *, limit: int = 100) -> list[dict[str, Any]]:
        clean_task = validate_task_id(task_id)
        if not self.store_path.is_file():
            return []
        out: list[dict[str, Any]] = []
        for line in self.store_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get("task_id") == clean_task:
                out.append(row)
        return out[-max(1, min(500, int(limit))):]

    def recent_hints_for_desk(self, desk_id: str | None = None, *, limit: int = 5) -> dict[str, Any]:
        if not self.store_path.is_file():
            return {"desk_id": desk_id, "total": 0, "ratings": {}, "recent_corrections": [], "top_tags": []}
        rows: list[dict[str, Any]] = []
        for line in self.store_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if desk_id and row.get("desk_id") != desk_id:
                continue
            rows.append(row)

        ratings: dict[str, int] = {}
        tag_counts: dict[str, int] = {}
        for r in rows:
            rt = str(r.get("rating") or "")
            ratings[rt] = ratings.get(rt, 0) + 1
            for t in r.get("tags") or ():
                tag_counts[t] = tag_counts.get(t, 0) + 1

        corrections = [
            {
                "annotation_id": r["annotation_id"],
                "task_id": r["task_id"],
                "desk_id": r["desk_id"],
                "rating": r["rating"],
                "correction": r["correction"],
                "tags": r.get("tags") or [],
            }
            for r in reversed(rows)
            if r.get("rating") in ("needs_fix", "wrong_desk") and r.get("correction")
        ][: max(1, int(limit))]

        top_tags = [k for k, _ in sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:8]]
        return {
            "desk_id": desk_id,
            "total": len(rows),
            "ratings": ratings,
            "top_tags": top_tags,
            "recent_corrections": corrections,
        }
