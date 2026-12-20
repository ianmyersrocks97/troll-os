"""Charter §10.2 & §12 capability registry validator and Focus 2 / H1 entries.

Enforces Charter §10.2 (data_class_max, emits_provenance, handsfree_level,
interruption_class, risk_tier on every registry entry) and §12 deliverables.
Focus 4 Lane 1 adds Charter Steps H2-H5 / HV4-05 entries (voice, state engine, wind down, audio).
Focus 5 adds HV4-07 coach archetypes (lane check with plain refusal + provenance, deterministic corpus
rollback; finance capped below money advice, T3 blocked) and the Focus 5 sandbox / HV4-06 / HV4-10 entries.
"""
from __future__ import annotations

import re
from typing import Any

from .contracts import CoachArchetype
from .egress import VALID_DATA_CLASSES
from .membrane import VALID_INTERRUPTIONS, VALID_RISK_TIERS

HANDSFREE_LEVEL = "H3"  # registry is pure data: no device contact or network needed to validate it
DATA_CLASS_MAX = "P1"   # coach archetypes may hold P1 at most; the registry itself holds no user data

VALID_HANDSFREE_LEVELS = frozenset({"H0", "H1", "H2", "H3"})
REQUIRED_REGISTRY_FIELDS: tuple[str, ...] = (
    "id",
    "role_id",
    "data_class_max",
    "emits_provenance",
    "handsfree_level",
    "interruption_class",
    "risk_tier",
)


def validate_registry_entry(entry: dict[str, Any]) -> dict[str, Any]:
    """Validate one Charter §10.2 capability registry entry."""
    if not isinstance(entry, dict):
        raise ValueError("registry entry must be a dict")
    for field in REQUIRED_REGISTRY_FIELDS:
        if field not in entry:
            raise ValueError(f"10.2: registry entry missing {field!r}")
    if entry["data_class_max"] not in VALID_DATA_CLASSES:
        raise ValueError(f"10.2: invalid data_class_max {entry['data_class_max']!r}")
    if type(entry["emits_provenance"]) is not bool or not entry["emits_provenance"]:
        raise ValueError("10.2: emits_provenance must be True")
    if entry["handsfree_level"] not in VALID_HANDSFREE_LEVELS:
        raise ValueError(f"10.2: invalid handsfree_level {entry['handsfree_level']!r}")
    if entry["interruption_class"] not in VALID_INTERRUPTIONS:
        raise ValueError(f"10.2: invalid interruption_class {entry['interruption_class']!r}")
    if type(entry["risk_tier"]) is not int or entry["risk_tier"] not in VALID_RISK_TIERS:
        raise ValueError(f"10.2: invalid risk_tier {entry['risk_tier']!r}")
    return dict(entry)


def default_registry_entries() -> list[dict[str, Any]]:
    """Return validated registry entries for Step H1 + Focus 2 deliverables."""
    entries = [
        {
            "id": "harmonia.membrane",
            "role_id": "plan",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H3",
            "interruption_class": "timely",
            "risk_tier": 0,
            "note": "Steps H1/H3 + HV4-05: closed-grammar overrides, quiet mode, later, digest, intent readback; rotation-gated",
        },
        {
            "id": "coordinator.photo_batch",
            "role_id": "image",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "batch",
            "risk_tier": 1,
            "note": "DBOS 3.7.0 durable photo batch over HIVE SQLite Store (writes working copies)",
        },
        {
            "id": "coordinator.forge_tile",
            "role_id": "craft",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "timely",
            "risk_tier": 1,
            "note": "Reusable recipe tile saved from TaskRecord",
        },
        {
            "id": "genesis.touch_boards",
            "role_id": "craft",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "timely",
            "risk_tier": 0,
            "note": "Six owner physics boards; touch/pointer surface with zero LLM dependency",
        },
        {
            "id": "gateway.cli_bridge",
            "role_id": "plan",
            "data_class_max": "P2",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "batch",
            "risk_tier": 2,
            "note": "Remote $0 free/Class-A CLI bridge strictly capped at P2 (Charter §10.3)",
        },
        {
            "id": "harmonia.firewall",
            "role_id": "guard",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "timely",
            "risk_tier": 0,
            "note": "HV4-04 deterministic effect firewall (ALLOW/MODIFY/ESCALATE/BLOCK); no model in path",
        },
        {
            "id": "harmonia.graceful_exit",
            "role_id": "archive",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "timely",
            "risk_tier": 2,
            "note": "HV4-11 T2 export to stock SQLite + Markdown + SHA-256 manifest; Offline Switch lives in egress",
        },
        {
            "id": "harmonia.guild_pack",
            "role_id": "plan",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "batch",
            "risk_tier": 0,
            "note": "HV4-08 Guild role pack (opt-in via RoleRegistry.load_pack) + derived rank label",
        },
        {
            "id": "docs.pipeline",
            "role_id": "archive",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "batch",
            "risk_tier": 1,
            "note": "Focus 3 docs pipeline registry slot; registration only, no pipeline code in this lane",
        },
        {
            "id": "voice.wyoming_loop",
            "role_id": "sound",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H3",
            "interruption_class": "timely",
            "risk_tier": 1,
            "note": "Charter §3.2 Step H2/H3 Wyoming voice bus bound to 127.0.0.1 with offline STT/TTS and <150 ms barge-in",
        },
        {
            "id": "voice.closed_grammar",
            "role_id": "guard",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H3",
            "interruption_class": "timely",
            "risk_tier": 0,
            "note": "Charter §3.3 deterministic phrase matcher (stop/why/not now/go quiet/later/wind down); zero models",
        },
        {
            "id": "harmonia.state_engine",
            "role_id": "body",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H3",
            "interruption_class": "timely",
            "risk_tier": 0,
            "note": "Step H4 + HV4-05: offline solar, focus cycles, ActivityWatch 127.0.0.1, fatigue offer, rotation",
        },
        {
            "id": "harmonia.wind_down",
            "role_id": "archive",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H3",
            "interruption_class": "timely",
            "risk_tier": 1,
            "note": "Step H5: resumable Markdown snapshot (.md.enc in vault), closes session, not now defers one cycle",
        },
        {
            "id": "audio.music_player",
            "role_id": "sound",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H2",
            "interruption_class": "batch",
            "risk_tier": 1,
            "note": "Focus 4 audio library inspection and finite bounded playback queue (Rank 31)",
        },
        {
            "id": "audio.hum_studio",
            "role_id": "sound",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H2",
            "interruption_class": "timely",
            "risk_tier": 1,
            "note": "Focus 4 librosa.pyin hum-to-note analysis and reversible EDL rendering (Rank 32)",
        },
        {
            "id": "sandbox.cedar_policy",
            "role_id": "guard",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "timely",
            "risk_tier": 0,
            "note": "Focus 5 HV4-04 completion: cedarpy 4.12.2 M1-M7 policy set beside EffectFirewall; stricter wins",
        },
        {
            "id": "sandbox.runner",
            "role_id": "guard",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "batch",
            "risk_tier": 1,
            "note": "Focus 5 Job Object (KILL_ON_JOB_CLOSE) confined runs, scrubbed env, thv 0.79.1 + srt 0.0.83 verified",
        },
        {
            "id": "sandbox.fastmcp_bridge",
            "role_id": "craft",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "batch",
            "risk_tier": 1,
            "note": "Focus 5 mcp 2.3.0 MCPServer tools gated by Cedar + EffectFirewall on every call",
        },
        {
            "id": "harmonia.maintenance_scheduler",
            "role_id": "archive",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "batch",
            "risk_tier": 1,
            "note": "HV4-06 coprime 2/3/5/7/11/13 upkeep cycles; defers whole to voice priority (M6)",
        },
        {
            "id": "harmonia.laya_gate",
            "role_id": "guard",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "timely",
            "risk_tier": 0,
            "note": "HV4-10 advisory Laya @4ac226d on 127.0.0.1:8791; fails closed to ESCALATE, never loosens BLOCK",
        },
        {
            "id": "harmonia.coach_archetypes",
            "role_id": "plan",
            "data_class_max": "P1",
            "emits_provenance": True,
            "handsfree_level": "H0",
            "interruption_class": "batch",
            "risk_tier": 1,
            "note": "HV4-07 six coach lanes with plain refusals and deterministic corpus rollback; finance T3 blocked",
        },
        {
            "id": "audio.narration_pipeline",
            "role_id": "sound",
            "data_class_max": "P0",
            "emits_provenance": True,
            "handsfree_level": "H2",
            "interruption_class": "batch",
            "risk_tier": 1,
            "note": "Focus 4 external FFmpeg clean/loudnorm and offline faster-whisper SRT/VTT captioning (Rank 33)",
        },
    ]
    return [validate_registry_entry(e) for e in entries]


# ---- HV4-07 coach archetypes ------------------------------------------------------------------------
FINANCE_RISK_TIER_MAX = 1  # finance coaching stays educational: T2+ and every T3 money action are refused
_MONEY_ADVICE_TERMS = ["buy", "sell", "invest in", "stock pick", "which stock", "crypto", "trade", "wire", "transfer",
                       "loan", "borrow", "mortgage", "tax filing", "guaranteed return", "options"]


def default_coach_archetypes() -> dict[str, CoachArchetype]:
    """The six HV4-07 coaches. Lanes are plain keyword lists so refusals are deterministic and inspectable."""
    rows = [
        CoachArchetype(id="fitness", corpus_version="fitness-v1", rollback_ref=None,
                       in_lane=["workout", "exercise", "stretch", "squat", "push-up", "run", "walk", "reps", "warm up", "rest day"],
                       out_of_lane=["diagnose", "injury treatment", "medication", "steroid", "prescription"],
                       data_class_max="P1", risk_tier_max=1),
        CoachArchetype(id="nutrition", corpus_version="nutrition-v1", rollback_ref=None,
                       in_lane=["meal", "protein", "vegetable", "water", "snack", "recipe", "fiber", "breakfast"],
                       out_of_lane=["diagnose", "eating disorder treatment", "medication", "supplement dose", "fasting for days"],
                       data_class_max="P1", risk_tier_max=1),
        CoachArchetype(id="learning", corpus_version="learning-v1", rollback_ref=None,
                       in_lane=["study", "flashcard", "practice", "explain", "math", "reading", "homework plan", "quiz"],
                       out_of_lane=["write my exam", "take my test", "plagiarize"],
                       data_class_max="P1", risk_tier_max=1),
        CoachArchetype(id="finance", corpus_version="finance-v1", rollback_ref=None,
                       in_lane=["budget", "saving", "spending", "track expenses", "emergency fund", "compound interest", "needs and wants"],
                       out_of_lane=list(_MONEY_ADVICE_TERMS),
                       data_class_max="P1", risk_tier_max=FINANCE_RISK_TIER_MAX),
        CoachArchetype(id="art", corpus_version="art-v1", rollback_ref=None,
                       in_lane=["draw", "sketch", "color", "paint", "composition", "perspective", "shading", "palette"],
                       out_of_lane=["copy this artist", "forge", "remove watermark"],
                       data_class_max="P1", risk_tier_max=1),
        CoachArchetype(id="vocational_ops", corpus_version="vocational_ops-v1", rollback_ref=None,
                       in_lane=["checklist", "schedule", "inventory", "shift", "resume", "interview", "safety briefing"],
                       out_of_lane=["legal advice", "fire someone", "sign contract", "payroll payment"],
                       data_class_max="P1", risk_tier_max=1),
    ]
    return {a.id: a for a in rows}


def profession_coach(role: dict[str, Any]) -> CoachArchetype:
    """Project one optional pack entry into a coach without changing the six default coaches."""
    studio = role["studio"]
    blocked = ["send", "pay", "publish", "print", "restore", "execute"]
    if studio["id"] == "bookkeeping":
        blocked.extend(_MONEY_ADVICE_TERMS)
    elif studio["id"] == "legal":
        blocked.extend(["sign", "sue", "legal advice", "enforceable"])
    elif studio["id"] == "health":
        blocked.extend(["diagnose", "prescribe", "dose", "treatment"])
    return CoachArchetype(
        id=role["id"], corpus_version="professions-v1", rollback_ref=None, data_class_max=studio["privacy"],
        risk_tier_max=FINANCE_RISK_TIER_MAX if studio["id"] == "bookkeeping" else 1,
        in_lane=["do", "show", "teach"], out_of_lane=blocked,
    )


def _hits(terms: list[str], text: str) -> list[str]:
    return [t for t in terms if re.search(r"(?<![a-z0-9])" + re.escape(t.lower()) + r"(?![a-z0-9])", text)]


def _coach_provenance(membrane: Any, outcome: str, why: str, rule_id: str, signals: dict[str, Any]) -> int | None:
    if membrane is None:
        return None
    return membrane._log_action(f"coach:{outcome}", why, rule_id, [signals])


def check_coach_lane(
    archetype: CoachArchetype, query: str, *, data_class: str = "P1", risk_tier: int = 0, membrane: Any = None,
) -> dict[str, Any]:
    """HV4-07: allow only in-lane queries. Out-of-lane, unknown, over-class or over-tier queries get one plain
    refusal sentence and (with a membrane) a provenance row. Out-of-lane terms win over in-lane terms."""
    a = archetype
    q = (query or "").lower()
    order = list(VALID_DATA_CLASSES)  # P0 most private; data_class_max is the most private class allowed
    blocked = _hits(a.out_of_lane, q)
    if a.id == "finance" and risk_tier >= 3:
        rule, why = "coach.finance.t3_money_blocked", "I can't help with money actions; I only explain budgeting and saving basics."
    elif data_class not in order or order.index(data_class) < order.index(a.data_class_max):
        rule, why = f"coach.{a.id}.data_class", f"That information is too private for the {a.id} coach, so I won't use it."
    elif risk_tier > a.risk_tier_max:
        rule, why = f"coach.{a.id}.risk_tier", f"That is riskier than the {a.id} coach may handle, so please ask a professional."
    elif blocked:
        rule = "coach.finance.money_advice_blocked" if a.id == "finance" else f"coach.{a.id}.out_of_lane"
        why = f"That is outside the {a.id} coach's lane, so I can't help with it here."
    elif not _hits(a.in_lane, q):
        rule, why = f"coach.{a.id}.not_in_lane", f"That isn't something the {a.id} coach covers, so I can't help with it here."
    else:
        _coach_provenance(membrane, "in_lane", f"The query fits the {a.id} coach's lane.", f"coach.{a.id}.in_lane",
                          {"coach": a.id, "corpus_version": a.corpus_version, "matched": _hits(a.in_lane, q)})
        return {"allowed": True, "coach": a.id, "corpus_version": a.corpus_version, "rule_id": f"coach.{a.id}.in_lane",
                "refusal": None, "provenance_id": None}
    pid = _coach_provenance(membrane, "refused", why, rule, {"coach": a.id, "corpus_version": a.corpus_version,
                                                             "blocked_terms": blocked, "risk_tier": risk_tier,
                                                             "data_class": data_class})
    return {"allowed": False, "coach": a.id, "corpus_version": a.corpus_version, "rule_id": rule, "refusal": why,
            "provenance_id": pid}


def rollback_coach_corpus(
    archetype: CoachArchetype, corpora: dict[str, dict[str, str]], *, membrane: Any = None,
) -> tuple[CoachArchetype, dict[str, str]]:
    """HV4-07: switch a coach back to `rollback_ref` and return that version's answers exactly as stored.
    `corpora` maps corpus_version -> {question_key: answer}. Missing ref or version raises (no guessing)."""
    ref = archetype.rollback_ref
    if not ref:
        raise ValueError(f"HV4-07: coach {archetype.id!r} has no rollback_ref")
    if ref not in corpora:
        raise KeyError(f"HV4-07: corpus version {ref!r} is not stored")
    rolled = archetype.model_copy(update={"corpus_version": ref, "rollback_ref": None})
    _coach_provenance(membrane, "rollback", f"The {archetype.id} coach was rolled back to corpus {ref}.",
                      f"coach.{archetype.id}.rollback", {"from": archetype.corpus_version, "to": ref})
    return rolled, dict(sorted(corpora[ref].items()))
