"""Focus 5 Harmonia channels: ambient (H6), approvals + window focus (H7), body signals (H9), gestures + audit (H10).

Shared helpers only; every channel module carries its own Charter §12 annotations. Read-only imports from
`scaffold.harmonia` (Membrane, check_egress, EffectFirewall); nothing here edits that package.
"""
from __future__ import annotations

from contextlib import nullcontext
import json
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scaffold.harmonia.contracts import ActionProposal, FirewallDecision  # noqa: E402
from scaffold.harmonia.firewall import EffectFirewall  # noqa: E402
from scaffold.harmonia.membrane import _scan_pullback  # noqa: E402
from scaffold.harmonia.schema import local_now_iso  # noqa: E402

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"


def log_provenance(membrane: Any, action: str, why: str, rule_id: str, signals: list[Any]) -> int:
    """Charter 5A: one plain-language provenance row (<= 25 words, no M7 pull-back wording). Returns the row id."""
    if len(why.split()) > 25:
        raise ValueError("5A: why_plain must be 25 words or fewer")
    hit = _scan_pullback({"why": why})
    if hit:
        raise ValueError(f"M7: pull-back mechanic {hit!r} is forbidden")
    conn_lock = getattr(membrane, "_conn_lock", None)
    with (conn_lock if conn_lock is not None else nullcontext()):
        with membrane.conn:
            cur = membrane.conn.execute(
                "INSERT INTO provenance_log (ts, proposal_id, action, why_plain, rule_id, signals_json, override, override_ts) "
                "VALUES (?, NULL, ?, ?, ?, ?, NULL, NULL)",
                (local_now_iso(), action, why, rule_id, json.dumps(signals, default=str)),
            )
            return int(cur.lastrowid)


def firewall_gate(membrane: Any, *, action_id: str, tool_id: str, effect_kind: str, targets: list[str], risk_tier: int,
                  preview: str, reversible: bool = True, data_class: str = "P0") -> FirewallDecision:
    """Evaluate one effect through the deterministic HV4-04 firewall (stop latch, offline switch, injection text)."""
    proposal = ActionProposal(id=action_id, task_id=action_id, source="harmonia", tool_id=tool_id, effect_kind=effect_kind,
                              targets=targets, risk_tier=risk_tier, data_class=data_class, preview_plain=preview,
                              reversible=reversible, undo_ref=None)
    return EffectFirewall(membrane).evaluate(proposal)


def spoken(text: str, max_sentences: int = 2, max_words: int = 40) -> str:
    """Charter 3.5 speech budget: at most two sentences, and a hard word cap."""
    import re

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", " ".join(text.split())) if s.strip()]
    out = " ".join(sentences[:max_sentences])
    words = out.split()
    if len(words) > max_words:
        out = " ".join(words[:max_words]).rstrip(",;:") + "."
    return out


from .ambient import AmbientController, HomeAssistantAdapter  # noqa: E402
from .approvals_and_uia import ApprovalManager, HiveHandoff, WindowFocusReader  # noqa: E402
from .body_signals import BodySignals, GadgetbridgeReader  # noqa: E402
from .gestures_and_audit import (  # noqa: E402
    GestureRouter, MovementSession, OneEuroFilter, run_handsfree_14_loop_audit,
)

__all__ = [
    "AmbientController", "ApprovalManager", "BodySignals", "GadgetbridgeReader", "GestureRouter", "HiveHandoff",
    "HomeAssistantAdapter", "MovementSession", "OneEuroFilter", "WindowFocusReader", "firewall_gate",
    "log_provenance", "run_handsfree_14_loop_audit", "spoken",
]
