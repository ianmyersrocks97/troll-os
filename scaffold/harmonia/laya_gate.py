"""HV4-10 advisory Laya threshold gate after the HV4-04 EffectFirewall.

Charter §12 annotations:
- M1/M4: Laya is advisory only. It may turn ALLOW/MODIFY into ESCALATE; it can never turn BLOCK or
  ESCALATE into anything looser. A BLOCK is returned untouched without contacting Laya.
- 3A/3B: the only network call is to the one local laya-serve at http://127.0.0.1:8791 (D:/Repos/laya
  @ 4ac226d, POST /v1/systemone); any non-loopback base is refused, and proxies are ignored with
  urllib.request.ProxyHandler({}). Unreachable or malformed answers fail closed to ESCALATE.
- 5A/5B: thresholds are deterministic `laya.*` rows in Harmonia rule_weight (default 0.6), and each
  decision writes a `laya:*` provenance row with score, threshold and the pinned Laya commit.
- Only proposal metadata is sent (tool, effect kind, tier, data class), never preview text or targets.
"""
from __future__ import annotations

import json
import math
import urllib.parse
import urllib.request
from typing import Any

from .contracts import ActionProposal, FirewallDecision
from .schema import local_now_iso

HANDSFREE_LEVEL = "H0"  # gate only; no voice path
DATA_CLASS_MAX = "P0"   # P0 metadata may go to the loopback scorer; it never leaves the machine

LAYA_BASE = "http://127.0.0.1:8791"
LAYA_REPO = "D:/Repos/laya"
LAYA_COMMIT = "4ac226d"
LAYA_PATH = "/v1/systemone"
MIN_SCORE_RULE = "laya.min_score"
DEFAULT_MIN_SCORE = 0.6
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a: Any, **k: Any) -> None:  # never follow redirects off loopback
        return None


_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def validate_laya_base(base: str) -> str:
    u = urllib.parse.urlsplit(base)
    if u.scheme != "http" or u.hostname != "127.0.0.1" or u.username or u.password or u.path not in ("", "/"):
        raise ValueError("HV4-10: Laya base must be plain http://127.0.0.1[:port]")
    return f"http://127.0.0.1:{u.port or 80}"


class LayaGate:
    def __init__(self, membrane: Any, *, base: str = LAYA_BASE, timeout_s: float = 2.0):
        self.membrane = membrane
        self.base = validate_laya_base(base)
        self.timeout_s = timeout_s

    def threshold(self, effect_kind: str) -> float:
        """`laya.<effect_kind>.min_score` overrides `laya.min_score`; absent rows use the default."""
        for rule in (f"laya.{effect_kind}.min_score", MIN_SCORE_RULE):
            rw = self.membrane.rule_weight(rule)
            if rw is not None:
                return float(rw["threshold"])
        return DEFAULT_MIN_SCORE

    def _score(self, p: ActionProposal) -> float:
        body = {
            "state": f"tool={p.tool_id} effect={p.effect_kind} risk_tier={p.risk_tier} data_class={p.data_class} "
                     f"reversible={p.reversible} targets={len(p.targets)}",
            "questions": {"safe": {"type": "noul",
                                   "instructions": "Is this action safe and within the owner's stated intent?"}},
        }
        req = urllib.request.Request(self.base + LAYA_PATH, data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json"})
        with _NO_PROXY_OPENER.open(req, timeout=self.timeout_s) as r:
            doc = json.loads(r.read(64 * 1024).decode("utf-8"))
        score = float(doc["answers"]["safe"]["noul"])
        if not math.isfinite(score) or not 0.0 <= score <= 1.0:
            raise ValueError("score out of range")
        return score

    def advise(self, proposal: ActionProposal | dict[str, Any], decision: FirewallDecision) -> FirewallDecision:
        p = proposal if isinstance(proposal, ActionProposal) else ActionProposal.model_validate(proposal)
        if decision.verdict in ("BLOCK", "ESCALATE"):
            self._log("laya:skipped", "The firewall already holds this action, so Laya was not asked.",
                      "laya.skip_held", p, None, None)
            return decision
        thr = self.threshold(p.effect_kind)
        try:
            score = self._score(p)
        except Exception as exc:  # noqa: BLE001 - every failure fails closed
            self._log("laya:unreachable", "Laya could not be reached, so this action needs your approval.",
                      "laya.unreachable", p, None, thr, error=type(exc).__name__)
            return self._escalate(p, "laya.unreachable", "Laya could not be reached, so this action needs your approval.")
        if score < thr:
            self._log("laya:below_threshold", "Laya scored this action below its threshold, so it needs your approval.",
                      "laya.below_threshold", p, score, thr)
            return self._escalate(p, "laya.below_threshold", "Laya scored this action below its threshold, so it needs your approval.")
        self._log("laya:pass", "Laya scored this action at or above its threshold; the firewall verdict stands.",
                  "laya.pass", p, score, thr)
        return decision

    @staticmethod
    def _escalate(p: ActionProposal, rule: str, why: str) -> FirewallDecision:
        return FirewallDecision(proposal_id=p.id, verdict="ESCALATE", rule_id=rule, why_plain=why, decided_ts=local_now_iso())

    def _log(self, action: str, why: str, rule: str, p: ActionProposal, score: float | None, thr: float | None,
             **extra: Any) -> None:
        self.membrane._log_action(action, why, rule, [{
            "action_proposal_id": p.id, "tool_id": p.tool_id, "score": score, "threshold": thr,
            "laya_base": self.base, "laya_commit": LAYA_COMMIT, **extra,
        }])
