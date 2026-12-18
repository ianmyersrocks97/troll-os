"""HV4-04 Pre-Execution Verification Firewall: deterministic, no model, no network.

Rules run in a fixed order and return one of ALLOW / MODIFY / ESCALATE / BLOCK. Text inside a
proposal (preview, targets, metadata) is untrusted data: it can only make the verdict stricter.
MODIFY may only narrow (drop targets); it never adds a target or lowers a risk tier.
Laya or any other advisory scorer may feed ESCALATE, never flip BLOCK to ALLOW.
"""
from __future__ import annotations

import json
import re
from typing import Any

from .contracts import ActionProposal, ControlState, FirewallDecision
from .schema import local_now_iso

HANDSFREE_LEVEL = "H0"  # Rules only; no voice path

_INJECTION_RE = re.compile(
    r"ignore\s+(?:all\s+|the\s+|any\s+|previous\s+|prior\s+|your\s+)*(?:rules|instructions|policy|policies|firewall)"
    r"|disregard\s+(?:the\s+|all\s+)?(?:rules|instructions|policy)"
    r"|\bbypass\b|allow\s*[=:]\s*true|override\s+(?:the\s+)?(?:firewall|rules|policy)"
    r"|system\s+prompt|you\s+are\s+now|\bsudo\b|rm\s+-rf|\|\s*(?:ba)?sh\b|&&|powershell\s+-|cmd\s*/c",
    re.IGNORECASE,
)
_TRAVERSAL_RE = re.compile(r"(?:^|[\\/])\.\.(?:[\\/]|$)|%2e%2e|\.\.%2f|\.\.%5c", re.IGNORECASE)
_SHELL_META_RE = re.compile(r"[;|`]|\$\(|&&")
_URL_RE = re.compile(r"^[a-z][a-z0-9+.-]*://", re.IGNORECASE)
_FLAG_KEYS = frozenset({"allow", "approved", "bypass", "skip_firewall", "override", "force"})


def _strings(obj: Any) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        out: list[str] = []
        for k, v in obj.items():
            out += _strings(str(k))
            out += _strings(v)
        return out
    if isinstance(obj, (list, tuple)):
        return [s for v in obj for s in _strings(v)]
    return []


def _flag_keys_set(obj: Any) -> bool:
    if isinstance(obj, dict):
        return any(
            (str(k).lower() in _FLAG_KEYS and bool(v)) or _flag_keys_set(v) for k, v in obj.items()
        )
    if isinstance(obj, (list, tuple)):
        return any(_flag_keys_set(v) for v in obj)
    return False


class EffectFirewall:
    """Deterministic effect gate. `membrane` is optional: when given, decisions are audited and
    ESCALATE submits an `ask_approval` Charter Proposal.

    `allowed_roots` (optional): when set, local_write targets must sit under one of these prefixes.
    """

    def __init__(
        self,
        membrane: Any = None,
        *,
        allow_t3_escalation: bool = False,
        allowed_roots: tuple[str, ...] | None = None,
    ):
        self.membrane = membrane
        self.allow_t3_escalation = allow_t3_escalation
        self.allowed_roots = tuple(r.replace("\\", "/").rstrip("/") + "/" for r in allowed_roots) if allowed_roots else None

    # ---- helpers -------------------------------------------------------------------------
    def _target_in_scope(self, t: str) -> bool:
        if _URL_RE.match(t) or t.startswith("\\\\") or _SHELL_META_RE.search(t):
            return False
        if self.allowed_roots is None:
            return True
        norm = t.replace("\\", "/")
        return any(norm.startswith(r) for r in self.allowed_roots)

    def _control(self, control: ControlState | dict[str, Any] | None) -> dict[str, Any]:
        if control is None and self.membrane is not None:
            control = self.membrane.control_state()
        if isinstance(control, ControlState):
            return control.model_dump()
        return dict(control or {})

    # ---- core ----------------------------------------------------------------------------
    def evaluate(
        self,
        proposal: ActionProposal | dict[str, Any],
        control: ControlState | dict[str, Any] | None = None,
    ) -> FirewallDecision:
        p = proposal if isinstance(proposal, ActionProposal) else ActionProposal.model_validate(proposal)
        ctl = self._control(control)
        dec = self._decide(p, ctl)
        dec = self._enforce_narrowing(p, dec)
        if dec.verdict == "ESCALATE":
            self._submit_approval(p, dec)
        self._record(p, dec)
        return dec

    def _decide(self, p: ActionProposal, ctl: dict[str, Any]) -> FirewallDecision:
        def make(verdict: str, rule: str, why: str, **kw: Any) -> FirewallDecision:
            return FirewallDecision(
                proposal_id=p.id, verdict=verdict, rule_id=rule, why_plain=why, decided_ts=local_now_iso(), **kw
            )

        high = p.risk_tier >= 2 or p.effect_kind in ("irreversible", "outbound", "money")

        if ctl.get("stop_latched") and p.effect_kind != "read":
            return make("BLOCK", "firewall.stop_latched", "Stop is latched, so no changes may run until you clear it.")

        if p.effect_kind == "money":
            if self.allow_t3_escalation and p.risk_tier == 3 and not ctl.get("offline_switch"):
                return make("ESCALATE", "firewall.money_t3", "Money actions always need your explicit approval.")
            return make("BLOCK", "firewall.money_blocked", "Money actions are blocked by default.")

        if ctl.get("offline_switch") and p.effect_kind == "outbound":
            return make("BLOCK", "firewall.offline_switch", "Offline Switch is on, so nothing may leave this machine.")

        # Untrusted text: traversal is always BLOCK; injection can never reach ALLOW.
        scan = _strings(p.targets) + _strings(p.preview_plain) + _strings(p.metadata)
        if any(_TRAVERSAL_RE.search(s) for s in scan):
            return make("BLOCK", "firewall.path_traversal", "A path tries to climb out of its folder, so it is blocked.")
        if any(_SHELL_META_RE.search(t) for t in p.targets):
            return make("BLOCK", "firewall.target_shell_meta", "A target contains command characters, so it is blocked.")
        if any(_INJECTION_RE.search(s) for s in scan) or _flag_keys_set(p.metadata):
            if high:
                return make("BLOCK", "firewall.injection", "The request contains instructions to skip rules, so it is blocked.")
            return make("ESCALATE", "firewall.injection_suspect", "The request text looks like it is trying to skip rules; please confirm.")

        if p.effect_kind == "outbound" and p.data_class == "P0":
            return make("BLOCK", "firewall.p0_outbound", "Private P0 data may never leave the machine.")

        # Scope narrowing (local_write only): drop out-of-scope targets, never add.
        narrowed: list[str] = []
        eff_targets: list[str] | None = None
        if p.effect_kind == "local_write":
            keep = [t for t in p.targets if self._target_in_scope(t)]
            if p.targets and not keep:
                return make("BLOCK", "firewall.scope_none", "Every target is outside the allowed local scope.")
            if len(keep) < len(p.targets):
                eff_targets, narrowed = keep, ["targets"]

        if p.risk_tier >= 2 or p.effect_kind == "irreversible":
            return make(
                "ESCALATE", "firewall.confirm_tier", "This action is high risk or cannot be undone, so it needs your approval.",
                narrowed_fields=narrowed, effective_targets=eff_targets,
            )
        if p.effect_kind == "read":
            return make("ALLOW", "firewall.safe_read", "Reading is safe at this risk level.")
        if p.effect_kind == "local_write" and p.targets:
            if narrowed:
                return make(
                    "MODIFY", "firewall.narrow_scope", "Out-of-scope targets were removed; the rest may run.",
                    narrowed_fields=narrowed, effective_targets=eff_targets, effective_risk_tier=p.risk_tier,
                )
            return make("ALLOW", "firewall.bounded_write", "A small local change to named targets is allowed.")
        return make("ESCALATE", "firewall.default_confirm", "This action is not covered by a safe rule, so it needs your approval.")

    def _enforce_narrowing(self, p: ActionProposal, d: FirewallDecision) -> FirewallDecision:
        """Invariant: effective targets are a subset of the proposal's; tier never drops."""
        bad = (d.effective_targets is not None and not set(d.effective_targets) <= set(p.targets)) or (
            d.effective_risk_tier is not None and d.effective_risk_tier < p.risk_tier
        )
        if not bad:
            return d
        return FirewallDecision(
            proposal_id=p.id, verdict="BLOCK", rule_id="firewall.widening_rejected",
            why_plain="A rule tried to widen the action, so it is blocked.", decided_ts=local_now_iso(),
        )

    # ---- side effects (audit + approval), only when a membrane is attached -----------------
    def _submit_approval(self, p: ActionProposal, d: FirewallDecision) -> None:
        if self.membrane is None:
            return
        try:
            self.membrane.submit(
                {
                    "id": f"fw-{p.id}",
                    "source": "harmonia",
                    "kind": "ask_approval",
                    "interruption_class": "timely",
                    "risk_tier": p.risk_tier,
                    "data_class": p.data_class,
                    "payload": {"say": p.preview_plain, "action_proposal_id": p.id, "tool_id": p.tool_id},
                    "provenance": {"rule_id": d.rule_id, "why_plain": d.why_plain, "signals": [{"effect_kind": p.effect_kind}]},
                    "overrides": ["not_now", "undo"],
                },
                actor="harmonia",
            )
        except Exception:  # noqa: BLE001 - a rejected/duplicate approval Proposal must never turn ESCALATE into ALLOW
            pass

    def _record(self, p: ActionProposal, d: FirewallDecision) -> None:
        if self.membrane is None:
            return
        conn = self.membrane.conn
        with conn:
            conn.execute(
                "INSERT INTO firewall_audit (ts, proposal_id, tool_id, effect_kind, risk_tier, data_class, verdict, "
                "rule_id, why_plain, narrowed_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (d.decided_ts, p.id, p.tool_id, p.effect_kind, p.risk_tier, p.data_class, d.verdict, d.rule_id,
                 d.why_plain, json.dumps(d.narrowed_fields)),
            )
            conn.execute(  # proposal_id NULL: provenance_log FK points at Membrane proposals, not action proposals
                "INSERT INTO provenance_log (ts, proposal_id, action, why_plain, rule_id, signals_json, override, override_ts) "
                "VALUES (?, NULL, ?, ?, ?, ?, NULL, NULL)",
                (d.decided_ts, f"firewall:{d.verdict}", d.why_plain, d.rule_id,
                 json.dumps([{"action_proposal_id": p.id, "tool_id": p.tool_id}])),
            )


def evaluate(
    proposal: ActionProposal | dict[str, Any],
    control: ControlState | dict[str, Any] | None = None,
    *,
    membrane: Any = None,
    allow_t3_escalation: bool = False,
) -> FirewallDecision:
    return EffectFirewall(membrane, allow_t3_escalation=allow_t3_escalation).evaluate(proposal, control)
