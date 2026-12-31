"""Persistent Pantheon per-desk Markdown work journals (#12) & TopicBoard over NeedsYouQueue (#7).

Design invariants:
- Extends existing `DESK_CATALOG` (10 Sandbox 3D desks) and optional `NeedsYouQueue` without
  spawning a separate server on port 8765 (avoiding collision with HIVE Coordinator / telemetry).
- Zero cloud/SaaS dependencies (replaces Hugging Face Spaces msgboard deployment with local
  per-profile JSONL + Markdown persistence).
- Safe path confinement for desk IDs and topics.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path
from typing import Any

from scaffold.coordinator.desk_live_feed import DESK_CATALOG

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

_SAFE_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
ALLOWED_MSG_KINDS = frozenset({"handoff", "status", "decision", "needs_you", "blocker", "resolved"})


def _safe_slug(value: str, *, default: str = "general") -> str:
    clean = re.sub(r"[^a-z0-9_-]+", "_", str(value or "").strip().lower()).strip("_")[:64]
    if not clean or not _SAFE_SLUG_RE.fullmatch(clean):
        return default
    return clean


class DeskWorkJournal:
    """Persistent per-desk Markdown work journals for Autonomous Company / Pantheon seats (#12)."""

    def __init__(self, journals_dir: Path) -> None:
        self.journals_dir = Path(journals_dir)

    def _journal_path(self, desk_id: str) -> Path:
        slug = _safe_slug(desk_id, default="omni_terminal")
        return self.journals_dir / f"{slug}.md"

    def append_entry(
        self,
        *,
        desk_id: str,
        task_id: str,
        summary: str,
        software: str = "",
        status: str = "done",
        artifacts: list[str] | None = None,
        next_step: str = "",
        at: float | None = None,
    ) -> dict[str, Any]:
        slug = _safe_slug(desk_id, default="omni_terminal")
        meta = DESK_CATALOG.get(slug, {"label": slug, "seat": "Specialist", "role": "General"})
        ts = time.time() if at is None else float(at)
        date_str = time.strftime("%Y-%m-%d", time.localtime(ts))
        time_str = time.strftime("%H:%M:%S", time.localtime(ts))
        path = self._journal_path(slug)
        self.journals_dir.mkdir(parents=True, exist_ok=True)

        if not path.is_file():
            header = (
                f"# {meta['label']} Work Journal — {meta['seat']}\n"
                f"> Desk: `{slug}` | Role: {meta['role']}\n\n"
            )
            path.write_text(header, encoding="utf-8")

        existing = path.read_text(encoding="utf-8")
        day_heading = f"## {date_str}"
        chunk_lines: list[str] = []
        if day_heading not in existing:
            chunk_lines.append(f"\n{day_heading}\n")

        clean_summary = " ".join(str(summary or "").split())[:500]
        clean_task = _safe_slug(task_id, default="task")
        clean_status = _safe_slug(status, default="done")
        chunk_lines.append(f"- **[{time_str}] `{clean_task}` ({clean_status})** — {clean_summary}")
        if software:
            clean_sw = " ".join(str(software).split())[:120]
            chunk_lines.append(f"  - Software: `{clean_sw}`")
        if artifacts:
            names = [Path(str(a)).name[:120] for a in artifacts[:10] if str(a).strip()]
            if names:
                chunk_lines.append(f"  - Artifacts: {', '.join(f'`{n}`' for n in names)}")
        if next_step:
            chunk_lines.append(f"  - Next: {' '.join(str(next_step).split())[:240]}")

        with path.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(chunk_lines) + "\n")

        return {
            "ok": True,
            "desk_id": slug,
            "seat": meta["seat"],
            "journal_path": str(path),
            "date": date_str,
            "task_id": clean_task,
        }

    def read_recent(self, desk_id: str, *, max_lines: int = 40) -> str:
        path = self._journal_path(desk_id)
        if not path.is_file():
            return ""
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-max(1, int(max_lines)):])

    def summarize_all(self, *, max_entries_per_desk: int = 3) -> list[dict[str, Any]]:
        if not self.journals_dir.is_dir():
            return []
        out: list[dict[str, Any]] = []
        for path in sorted(self.journals_dir.glob("*.md")):
            desk = path.stem
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            entries = [ln[2:].strip() for ln in lines if ln.startswith("- **[")]
            out.append({
                "desk_id": desk,
                "seat": DESK_CATALOG.get(desk, {}).get("seat", "Specialist"),
                "entry_count": len(entries),
                "recent": entries[-max(1, int(max_entries_per_desk)):],
            })
        return out


class TopicBoard:
    """Local JSONL inter-agent topic board extending NeedsYouQueue without extra network ports (#7)."""

    def __init__(self, board_path: Path, *, needs_you_queue: Any = None) -> None:
        self.board_path = Path(board_path)
        self.needs_you_queue = needs_you_queue

    def post(
        self,
        *,
        topic: str,
        sender: str,
        body: str,
        kind: str = "status",
        target_desk: str = "",
        task_id: str = "",
        priority: str = "normal",
        at: float | None = None,
    ) -> dict[str, Any]:
        clean_kind = str(kind or "status").strip().lower()
        if clean_kind not in ALLOWED_MSG_KINDS:
            raise ValueError(f"kind must be one of {sorted(ALLOWED_MSG_KINDS)}")
        clean_topic = _safe_slug(topic, default="general")
        clean_sender = _safe_slug(sender, default="trollie")
        clean_body = " ".join(str(body or "").split())[:1000]
        if not clean_body:
            raise ValueError("message body cannot be empty")

        msg = {
            "msg_id": f"msg-{uuid.uuid4().hex[:12]}",
            "topic": clean_topic,
            "sender": clean_sender,
            "kind": clean_kind,
            "target_desk": _safe_slug(target_desk, default="") if target_desk else "",
            "task_id": _safe_slug(task_id, default="") if task_id else "",
            "priority": priority if priority in ("low", "normal", "high") else "normal",
            "body": clean_body,
            "created_at": round(time.time() if at is None else float(at), 3),
        }
        self.board_path.parent.mkdir(parents=True, exist_ok=True)
        with self.board_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(msg, ensure_ascii=False) + "\n")

        # Bridge `needs_you` / `blocker` posts into real `NeedsYouQueue.enqueue(...)` signature.
        escalated = False
        if clean_kind in ("needs_you", "blocker") and self.needs_you_queue is not None:
            fn = getattr(self.needs_you_queue, "enqueue", None)
            if callable(fn):
                fn(
                    msg["msg_id"],
                    mission_id=msg["task_id"] or f"topic:{clean_topic}",
                    question=f"[{clean_topic}] ({clean_sender}): {clean_body}",
                    default_action="defer",
                    urgent=(msg["priority"] == "high"),
                )
                escalated = True
        return {"ok": True, "message": msg, "escalated_to_needs_you": escalated}

    def list_messages(
        self,
        *,
        topic: str | None = None,
        kind: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        if not self.board_path.is_file():
            return []
        rows: list[dict[str, Any]] = []
        for line in self.board_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if topic and row.get("topic") != _safe_slug(topic):
                continue
            if kind and row.get("kind") != kind:
                continue
            rows.append(row)
        return rows[-max(1, int(limit)):]

    def open_blockers(self) -> list[dict[str, Any]]:
        """Return `needs_you`/`blocker` topics that have no later `resolved` post on the same topic."""
        msgs = self.list_messages(limit=500)
        resolved_at: dict[str, float] = {}
        for m in msgs:
            if m.get("kind") == "resolved":
                t = m.get("topic", "")
                resolved_at[t] = max(resolved_at.get(t, 0.0), float(m.get("created_at", 0.0)))
        out = []
        for m in msgs:
            if m.get("kind") in ("needs_you", "blocker"):
                t = m.get("topic", "")
                if float(m.get("created_at", 0.0)) > resolved_at.get(t, 0.0):
                    out.append(m)
        return out
