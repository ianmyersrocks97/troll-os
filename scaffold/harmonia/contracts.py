"""HIVE v4 effect-side contracts (HV4-04 firewall, HV4-12 reserved money names).

Pydantic models only: no I/O, no model clients, no money logic. `LedgerSplit` and
`RewardPolicy` are reserved names with a version field and nothing else (HV4-12 / Q6).
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

HANDSFREE_LEVEL = "H0"  # Contracts are data only; voice layer arrives in Focus 4

EffectKind = Literal["read", "local_write", "outbound", "irreversible", "money"]
DataClass = Literal["P0", "P1", "P2"]


class ActionProposal(BaseModel):
    """Effect-side twin of the Charter §5.3 Proposal, evaluated by the HV4-04 firewall."""

    id: str
    task_id: str
    source: str
    tool_id: str
    effect_kind: EffectKind
    targets: list[str]
    risk_tier: int = Field(ge=0, le=3)
    data_class: DataClass
    preview_plain: str
    reversible: bool
    undo_ref: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class FirewallDecision(BaseModel):
    """Deterministic firewall verdict. MODIFY may only narrow (HV4-04 / G8)."""

    proposal_id: str
    verdict: Literal["ALLOW", "MODIFY", "ESCALATE", "BLOCK"]
    rule_id: str
    why_plain: str
    narrowed_fields: list[str] = Field(default_factory=list)
    decided_ts: str
    effective_targets: list[str] | None = None
    effective_risk_tier: int | None = None

    @field_validator("why_plain")
    @classmethod
    def _why_short(cls, v: str) -> str:
        if len(v.split()) > 25:
            raise ValueError("why_plain must be 25 words or fewer")
        return v


class ControlState(BaseModel):
    rotation: Literal["ACTIVE", "CONSOLIDATING", "DORMANT", "OVERRIDE"]
    manual_lock: bool
    stop_latched: bool
    offline_switch: bool
    generation: int
    urgency: float = 0.0
    uncertainty: float = 0.0
    novelty: float = 0.0
    error_pressure: float = 0.0
    resource_pressure: float = 0.0
    safety_risk: float = 0.0
    consolidation_due: bool = False


class MemoryCommit(BaseModel):
    commit_id: str
    parent_id: str | None
    ts: str
    author: Literal["user", "harmonia", "hive"]
    rows_changed: int
    reason_plain: str


class CoachArchetype(BaseModel):
    id: Literal[
        "fitness", "nutrition", "learning", "finance", "art", "vocational_ops",
        "studio_brand", "studio_video", "studio_audio", "studio_game",
        "studio_tutor", "studio_research", "studio_executive", "studio_bookkeeping",
        "studio_data", "studio_marketing", "studio_project", "studio_software",
        "studio_it", "studio_cad", "studio_legal", "studio_health",
    ]
    corpus_version: str
    rollback_ref: str | None
    in_lane: list[str]
    out_of_lane: list[str]
    data_class_max: DataClass
    risk_tier_max: int


class LedgerSplit(BaseModel):
    """HV4-12: reserved name. No fields beyond version, no logic, no tables."""

    model_config = ConfigDict(extra="forbid")
    schema_version: str = "0.1"
    reserved: Literal[True] = True


class RewardPolicy(BaseModel):
    """HV4-12: reserved name. No fields beyond version, no logic, no tables."""

    model_config = ConfigDict(extra="forbid")
    schema_version: str = "0.1"
    reserved: Literal[True] = True
