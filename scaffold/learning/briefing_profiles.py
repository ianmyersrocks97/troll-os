"""Editable Markdown Topic Profiles & Local Morning Briefing Synthesizer (Phase 2 #16 Horizon).

Extends the existing `sleep_cycle.py:400` `Morning_Briefing.md` workflow with human-editable
Markdown topic profiles (`Briefing_Profile.md`) so the user can steer what lands in their
daily local digest without any external news scraper or cloud SaaS account.
"""
from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

DEFAULT_PROFILE_MARKDOWN = """# Morning Briefing Profile

## Cadence
- Window: 24h
- Max items per topic: 5

## Topics
- Local AI & Hardware | priority=high | desk=omni_terminal | keywords=gpu,vram,colibri,basalt,laya,model
- Home Ecosystem & Safety | priority=high | desk=archive_vault | keywords=backup,caddy,wireguard,nftables,luks,vault
- 3D, Media & Forge Builds | priority=normal | desk=craft_workbench | keywords=mesh,rig,render,game,audio,video
- Planning & Reviews | priority=normal | desk=wall_board | keywords=plan,review,test,audit,annotation
"""

_TOPIC_LINE_RE = re.compile(r"^\s*-\s+([^|\n]+?)(?:\s*\|\s*(.*))?$")


@dataclass(frozen=True)
class BriefingTopic:
    name: str
    priority: str
    desk: str
    keywords: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "keywords": list(self.keywords)}


def parse_briefing_profile(markdown_text: str) -> dict[str, Any]:
    """Parse an editable Markdown briefing profile into topics, window_hours, and max_items."""
    section = ""
    window_hours = 24
    max_items = 5
    topics: list[BriefingTopic] = []

    for raw_line in markdown_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("## "):
            section = line[3:].strip().lower()
            continue
        if section == "cadence" and line.startswith("-"):
            m_win = re.search(r"window\s*:\s*(\d+)", line, re.I)
            if m_win:
                window_hours = max(1, min(168, int(m_win.group(1))))
            m_max = re.search(r"max\s+items[^:]*:\s*(\d+)", line, re.I)
            if m_max:
                max_items = max(1, min(50, int(m_max.group(1))))
        elif section == "topics" and line.startswith("-"):
            m = _TOPIC_LINE_RE.match(line)
            if not m:
                continue
            name = m.group(1).strip()
            meta_str = m.group(2) or ""
            priority = "normal"
            desk = "omni_terminal"
            keywords: list[str] = []
            for part in meta_str.split("|"):
                part = part.strip()
                if "=" not in part:
                    continue
                k, v = [x.strip() for x in part.split("=", 1)]
                kl = k.lower()
                if kl == "priority" and v.lower() in ("high", "normal", "low"):
                    priority = v.lower()
                elif kl == "desk":
                    desk = v.lower()
                elif kl == "keywords":
                    keywords = [kw.strip().lower() for kw in v.split(",") if kw.strip()]
            if not keywords:
                keywords = [w.lower() for w in re.findall(r"[A-Za-z0-9]{3,}", name)]
            topics.append(BriefingTopic(name=name, priority=priority, desk=desk, keywords=tuple(keywords)))

    return {
        "window_hours": window_hours,
        "max_items_per_topic": max_items,
        "topics": topics,
    }


def load_or_create_profile(profile_path: Path) -> dict[str, Any]:
    path = Path(profile_path)
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(DEFAULT_PROFILE_MARKDOWN, encoding="utf-8")
    return parse_briefing_profile(path.read_text(encoding="utf-8"))


def synthesize_morning_briefing(
    *,
    profile: dict[str, Any],
    journal_summaries: list[dict[str, Any]] | None = None,
    open_blockers: list[dict[str, Any]] | None = None,
    annotation_hints: dict[str, Any] | None = None,
    sleep_job_lines: list[str] | None = None,
    output_path: Path | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Build a topic-routed local `Morning_Briefing.md` from local HIVE/Troll OS signals."""
    ts = time.time() if now is None else float(now)
    date_label = time.strftime("%d %B %Y", time.localtime(ts))
    max_per = int(profile.get("max_items_per_topic", 5))
    topics: list[BriefingTopic] = list(profile.get("topics") or ())

    # Flatten candidate local signals
    candidates: list[dict[str, str]] = []
    for js in journal_summaries or ():
        desk = str(js.get("desk_id") or "")
        seat = str(js.get("seat") or "Specialist")
        for entry in js.get("recent") or ():
            candidates.append({"desk": desk, "text": f"[{seat}] {entry}"})
    for corr in (annotation_hints or {}).get("recent_corrections") or ():
        candidates.append({
            "desk": str(corr.get("desk_id") or ""),
            "text": f"[Annotation `{corr.get('rating')}` on `{corr.get('task_id')}`] {corr.get('correction')}",
        })

    # Route signals to matching topics (high priority first)
    prio_rank = {"high": 0, "normal": 1, "low": 2}
    ordered_topics = sorted(topics, key=lambda t: prio_rank.get(t.priority, 1))
    sections: list[dict[str, Any]] = []
    matched_indices: set[int] = set()

    for topic in ordered_topics:
        hits: list[str] = []
        for idx, item in enumerate(candidates):
            low = item["text"].lower()
            desk_hit = bool(topic.desk and item["desk"] == topic.desk)
            kw_hit = any(kw in low for kw in topic.keywords)
            if desk_hit or kw_hit:
                hits.append(item["text"])
                matched_indices.add(idx)
                if len(hits) >= max_per:
                    break
        sections.append({"topic": topic.name, "priority": topic.priority, "items": hits})

    unmatched = [c["text"] for i, c in enumerate(candidates) if i not in matched_indices][:max_per]

    md: list[str] = [f"# Morning Briefing — {date_label}", ""]
    if open_blockers:
        md.append("## Needs You / Open Blockers")
        for b in open_blockers[:10]:
            md.append(f"- **[{b.get('topic', 'general')}]** ({b.get('sender', 'agent')}): {b.get('body', '')}")
        md.append("")

    for sec in sections:
        if not sec["items"]:
            continue
        md.append(f"## {sec['topic']} ({sec['priority']})")
        for line in sec["items"]:
            md.append(f"- {line}")
        md.append("")

    if unmatched:
        md.append("## Other Local Activity")
        for line in unmatched:
            md.append(f"- {line}")
        md.append("")

    if sleep_job_lines:
        md.append("## Overnight Local Jobs")
        for line in sleep_job_lines:
            md.append(line if line.startswith("- ") else f"- {line}")
        md.append("")

    if len(md) <= 2:
        md.append("- Quiet overnight window — no blockers or pending work items.\n")

    markdown = "\n".join(md).rstrip() + "\n"
    if output_path is not None:
        p = Path(output_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(markdown, encoding="utf-8")

    return {
        "ok": True,
        "date": date_label,
        "topic_count": len(ordered_topics),
        "matched_items": len(matched_indices),
        "blocker_count": len(open_blockers or ()),
        "markdown": markdown,
        "output_path": str(output_path) if output_path else None,
    }
