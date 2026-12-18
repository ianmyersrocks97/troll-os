"""Focus 5 HV4-04 completion: Cedar policy layer beside the deterministic EffectFirewall.

Charter §12 annotations:
- M1-M7 (Membrane rules) are encoded as one default Cedar policy set evaluated by the real cedarpy 4.12.2
  engine: P0 never leaves (M2/§10.3), T3 and money are forbidden by default (M4), path traversal and
  out-of-workspace targets are forbidden (M5), Stop latch and Offline Switch win (M3/M7), only safe local
  reads and bounded local writes are permitted (M6 stays with the voice slice, untouched here).
- Cedar semantics give default-deny and forbid-overrides-permit for free.
- 5A (Inspectable triggers): every decision names the matched policy ids and a plain sentence.
- Zero model, network or cloud imports; this file is rules only.

gate_action() runs the EffectFirewall first and Cedar second and keeps the stricter verdict:
Cedar can only tighten (an explicit forbid is BLOCK, no permit is ESCALATE); it never loosens.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cedarpy

from scaffold.harmonia.contracts import ActionProposal, ControlState, FirewallDecision
from scaffold.harmonia.firewall import _TRAVERSAL_RE, EffectFirewall
from scaffold.harmonia.schema import local_now_iso

from .runner import confine_path

HANDSFREE_LEVEL = "H0"  # rules only; no voice path
DATA_CLASS_MAX = "P0"   # decides over P0 proposals but reads none of their content
MAX_WRITE_TARGETS = 8

# (policy id, Cedar text). Order matters only for naming: cedarpy reports them as policy<N>.
DEFAULT_POLICY_LIST: tuple[tuple[str, str], ...] = (
    ("permit.safe_local_read",
     'permit(principal, action == Action::"read", resource) when {'
     ' context.risk_tier <= 1 && context.all_in_workspace && !context.traversal };'),
    ("permit.bounded_local_write",
     'permit(principal, action == Action::"local_write", resource) when {'
     f' context.risk_tier <= 1 && context.target_count >= 1 && context.target_count <= {MAX_WRITE_TARGETS}'
     ' && context.all_in_workspace && !context.traversal && context.reversible };'),
    ("forbid.m2_p0_outbound",
     'forbid(principal, action == Action::"outbound", resource) when { context.data_class == "P0" };'),
    ("forbid.m4_money_default",
     'forbid(principal, action == Action::"money", resource) unless { context.allow_t3 };'),
    ("forbid.m4_t3_default",
     'forbid(principal, action, resource) when { context.risk_tier >= 3 } unless { context.allow_t3 };'),
    ("forbid.m5_path_traversal",
     'forbid(principal, action, resource) when { context.traversal };'),
    ("forbid.m5_outside_workspace",
     'forbid(principal, action, resource) when {'
     ' (action == Action::"read" || action == Action::"local_write") && !context.all_in_workspace };'),
    ("forbid.m3_stop_latched",
     'forbid(principal, action, resource) when { context.stop_latched } unless { action == Action::"read" };'),
    ("forbid.m7_offline_switch",
     'forbid(principal, action == Action::"outbound", resource) when { context.offline_switch };'),
)
DEFAULT_POLICIES = "\n".join(text for _, text in DEFAULT_POLICY_LIST)
_POLICY_NAMES = {f"policy{i}": name for i, (name, _) in enumerate(DEFAULT_POLICY_LIST)}


@dataclass(frozen=True)
class CedarDecision:
    allowed: bool
    explicit_forbid: bool
    policy_ids: list[str]
    errors: list[str]
    why_plain: str
    request: dict[str, Any] = field(repr=False)


def _ctl(control: ControlState | dict[str, Any] | None) -> dict[str, Any]:
    if isinstance(control, ControlState):
        return control.model_dump()
    return dict(control or {})


def build_request(
    p: ActionProposal, control: ControlState | dict[str, Any] | None, workspace_roots: tuple[str | Path, ...],
    *, allow_t3: bool = False, targets: list[str] | None = None,
) -> dict[str, Any]:
    tgts = p.targets if targets is None else targets
    ctl = _ctl(control)
    texts = [*tgts, p.preview_plain, *(str(v) for v in p.metadata.values())]
    in_ws = bool(workspace_roots) and all(any(confine_path(t, r) is not None for r in workspace_roots) for t in tgts)
    return {
        "principal": f"Agent::{json.dumps(p.source)}",
        "action": f"Action::{json.dumps(p.effect_kind)}",
        "resource": f"Tool::{json.dumps(p.tool_id)}",
        "context": {
            "data_class": p.data_class,
            "risk_tier": p.risk_tier,
            "reversible": bool(p.reversible),
            "target_count": len(tgts),
            "traversal": any(_TRAVERSAL_RE.search(s) for s in texts),
            "all_in_workspace": in_ws,
            "stop_latched": bool(ctl.get("stop_latched")),
            "offline_switch": bool(ctl.get("offline_switch")),
            "allow_t3": bool(allow_t3),
        },
    }


def evaluate_cedar_policy(
    proposal: ActionProposal | dict[str, Any],
    control: ControlState | dict[str, Any] | None = None,
    *,
    workspace_roots: tuple[str | Path, ...] = (),
    policies: str = DEFAULT_POLICIES,
    allow_t3: bool = False,
    targets: list[str] | None = None,
) -> CedarDecision:
    """Evaluate one ActionProposal against the Cedar policy set (default: Charter M1-M7)."""
    p = proposal if isinstance(proposal, ActionProposal) else ActionProposal.model_validate(proposal)
    req = build_request(p, control, tuple(str(os.fspath(r)) for r in workspace_roots), allow_t3=allow_t3, targets=targets)
    res = cedarpy.is_authorized(req, policies, [])
    ids = [_POLICY_NAMES.get(r, r) if policies is DEFAULT_POLICIES else r for r in res.diagnostics.reasons]
    errors = [str(e) for e in res.diagnostics.errors]
    allowed = bool(res.allowed) and not errors
    forbid = not allowed and bool(ids)
    if allowed:
        why = f"Cedar policy {ids[0] if ids else 'permit'} allows this action."
    elif forbid:
        why = f"Cedar policy {ids[0]} forbids this action."
    else:
        why = "No Cedar policy permits this action, so it is denied by default."
    return CedarDecision(allowed, forbid, ids, errors, why, req)


_ORDER = {"ALLOW": 0, "MODIFY": 1, "ESCALATE": 2, "BLOCK": 3}


def gate_action(
    proposal: ActionProposal | dict[str, Any],
    firewall: EffectFirewall,
    control: ControlState | dict[str, Any] | None = None,
    *,
    workspace_roots: tuple[str | Path, ...] = (),
    policies: str = DEFAULT_POLICIES,
    allow_t3: bool = False,
) -> tuple[FirewallDecision, CedarDecision]:
    """EffectFirewall then Cedar; the stricter verdict wins. Cedar sees the firewall's narrowed targets."""
    p = proposal if isinstance(proposal, ActionProposal) else ActionProposal.model_validate(proposal)
    fw = firewall.evaluate(p, control)
    ctl = control if control is not None else (firewall.membrane.control_state() if firewall.membrane is not None else None)
    cd = evaluate_cedar_policy(p, ctl, workspace_roots=workspace_roots, policies=policies, allow_t3=allow_t3,
                               targets=fw.effective_targets)
    cedar_verdict = "ALLOW" if cd.allowed else ("BLOCK" if cd.explicit_forbid else "ESCALATE")
    if _ORDER[cedar_verdict] <= _ORDER[fw.verdict]:
        return fw, cd
    rule = f"cedar.{cd.policy_ids[0]}" if cd.policy_ids else "cedar.default_deny"
    return FirewallDecision(proposal_id=p.id, verdict=cedar_verdict, rule_id=rule, why_plain=cd.why_plain,
                            decided_ts=local_now_iso()), cd
