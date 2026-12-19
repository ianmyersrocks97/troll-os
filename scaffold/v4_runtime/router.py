"""Spec v4 §3.1 Zero-LiteLLM direct router: deterministic skills -> loopback model -> optional $0 CLI.

Charter §12 / Owner Ruling 3.1 annotations:
- Tier 0: registered zero-model skills always run first (model_calls == 0, cost_usd == 0.0).
- Tier 1: OpenAI-compatible POST to a validated loopback endpoint (:8080 llama-swap, :8081 Strata,
  :1234 LM Studio, :11434 Ollama) over httpx(trust_env=False, follow_redirects=False) with a tenacity
  one-retry policy. No LiteLLM: :4000 is retired and refused, as is any non-loopback host. httpx and
  tenacity are imported lazily; without them (offline Debian 13) stdlib urllib + a two-try loop is used.
- Tier 2: an outsourced $0 Class A CLI (D-THINK-CLI / D16) runs only when standing rules,
  harmonia check_egress(profile_boundaries=...) and a $0-budget SqliteUsageLedger reserve all pass.
  Any failing gate raises PermissionError and the CLI is never called.
- X06 / B15: speech, sensor-derived, P0 and untagged payloads never leave the device.
- B12: below the confidence bar with no matching skill the router declines with
  ["think hosted", "teach me", "skip"]; it never guesses and never makes an unapproved remote call.
- B8: every decision appends a one-line "why" record; last_why_spoken() is the voice answer.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
import uuid
from typing import Any, Callable

from scaffold.harmonia.egress import check_egress, normalize_data_class

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P1"

LOCAL_ENDPOINTS = {
    "llama_swap": "http://127.0.0.1:8080/v1",
    "strata": "http://127.0.0.1:8081/v1",
    "lm_studio": "http://127.0.0.1:1234/v1",
    "ollama": "http://127.0.0.1:11434/v1",
}
DEFAULT_ENDPOINT = LOCAL_ENDPOINTS["llama_swap"]
LOCAL_PORTS = frozenset({8080, 8081, 1234, 11434})
RETIRED_LITELLM_PORT = 4000
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
NEVER_EGRESS_CLASSES = frozenset({"speech", "sensor-derived"})
DECLINE_OPTIONS = ("think hosted", "teach me", "skip")
DEFAULT_CONFIDENCE_THRESHOLD = 0.6

Skill = Callable[[str], Any]  # returns a result, or None when it does not handle the request


def validate_local_endpoint(endpoint: str) -> str:
    """http + loopback + one of the four local ports. Raises PermissionError before any network."""
    p = urllib.parse.urlparse(endpoint)
    if p.scheme != "http":
        raise PermissionError(f"router endpoints must be plain loopback http, got {p.scheme!r}")
    if (p.hostname or "").lower() not in LOOPBACK_HOSTS:
        raise PermissionError(f"router is loopback-only; host {p.hostname!r} refused")
    if p.port == RETIRED_LITELLM_PORT:
        raise PermissionError("Host LiteLLM (:4000) retired per Owner Ruling 3.1; use llama-swap :8080 or Strata :8081")
    if p.port not in LOCAL_PORTS:
        raise PermissionError(f"port {p.port!r} is not a known local model server ({sorted(LOCAL_PORTS)})")
    return endpoint.rstrip("/")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise PermissionError(f"refusing redirect from a loopback model endpoint to {newurl!r}")


def _is_transient(exc: BaseException) -> bool:
    try:
        import httpx
    except ImportError:
        httpx = None
    if httpx is not None:
        if isinstance(exc, httpx.HTTPStatusError):
            return exc.response.status_code in (502, 503, 504)
        if isinstance(exc, httpx.TransportError):
            return True
    if isinstance(exc, urllib.request.HTTPError):
        return exc.code in (502, 503, 504)
    return isinstance(exc, (OSError, TimeoutError)) and not isinstance(exc, PermissionError)


class DirectRouter:
    """One door for "who answers this": skill, local model, or (approved) free hosted CLI."""

    def __init__(
        self,
        *,
        endpoint: str = DEFAULT_ENDPOINT,
        model: str = "local-second",
        skills: dict[str, Skill] | None = None,
        confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
        hosted_cli: Callable[[str], str] | None = None,
        ledger: Any = None,
        standing_rules: Callable[[dict[str, Any]], bool] | None = None,
        profile_boundaries: dict[str, Any] | None = None,
        on_why: Callable[[dict[str, Any]], Any] | None = None,
        transport: Any = None,
        timeout_s: float = 120.0,
    ):
        self.endpoint = validate_local_endpoint(endpoint)
        self.model = model
        self.skills: dict[str, Skill] = dict(skills or {})
        self.confidence_threshold = float(confidence_threshold)
        self.hosted_cli = hosted_cli
        self.ledger = ledger
        self.standing_rules = standing_rules
        self.profile_boundaries = profile_boundaries
        self.on_why = on_why
        self.transport = transport  # httpx transport override (tests: httpx.MockTransport)
        self.timeout_s = timeout_s
        self.why_log: list[dict[str, Any]] = []
        self.model_calls = 0

    def register_skill(self, name: str, fn: Skill) -> None:
        self.skills[name] = fn

    # ---- why log ---------------------------------------------------------------------------------
    def _why(self, action_id, target, mode, confidence, payload_class, destination, why_line, **extra) -> dict:
        entry = {"action_id": action_id, "target": target, "mode": mode, "cost_usd": 0.0,
                 "confidence": confidence, "payload_class": payload_class, "destination": destination,
                 "why_line": why_line, **extra}
        self.why_log.append(entry)
        if self.on_why is not None:
            self.on_why(dict(entry))
        return entry

    def last_why_spoken(self) -> str:
        for entry in reversed(self.why_log):
            if isinstance(entry, dict) and "why_line" in entry:
                return entry["why_line"]
        return "I haven't routed anything yet."

    def _decline(self, action_id, confidence, pc, why_line, reason) -> dict:
        e = self._why(action_id, "none", "declined", confidence, pc, "none", why_line, reason=reason)
        return {**e, "result": None, "model_calls": 0, "options": list(DECLINE_OPTIONS)}

    # ---- the route -------------------------------------------------------------------------------
    def route(
        self,
        text: str,
        *,
        payload_class: str | None = None,
        confidence: float = 1.0,
        hosted_approved: bool = False,
        action_id: str | None = None,
        profile_boundaries: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Tier 0 skills, then Tier 1 local model (confidence >= bar), then Tier 2 only if approved."""
        action_id = action_id or uuid.uuid4().hex
        raw_pc = payload_class.strip().lower() if isinstance(payload_class, str) else payload_class
        pc = raw_pc if raw_pc in NEVER_EGRESS_CLASSES else normalize_data_class(payload_class)

        for name, skill in self.skills.items():
            result = skill(text)
            if result is not None:
                e = self._why(action_id, name, "zero-model", confidence, pc, "on-device",
                              f"I answered with the built-in {name} skill, so no model ran and it cost nothing.")
                return {**e, "result": result, "model_calls": 0}

        if hosted_approved:
            pb = self.profile_boundaries if profile_boundaries is None else profile_boundaries
            return self._hosted(text, action_id, confidence, pc, profile_boundaries=pb)

        if confidence < self.confidence_threshold:
            return self._decline(
                action_id, confidence, pc,
                "I wasn't sure enough to answer, so I stopped instead of guessing. "
                "You can say think hosted, teach me, or skip.",
                "below_confidence",
            )

        try:
            reply = self._local_chat(text)
        except PermissionError:
            raise
        except Exception as exc:  # noqa: BLE001 - an unreachable local model is a graceful decline
            return self._decline(
                action_id, confidence, pc,
                "The local model didn't answer, so I stopped rather than send this anywhere else. "
                "You can say think hosted, teach me, or skip.",
                f"local_unavailable:{type(exc).__name__}",
            )
        content = ((reply.get("choices") or [{}])[0].get("message") or {}).get("content")
        e = self._why(action_id, self.model, "local-model", confidence, pc, self.endpoint,
                      f"I asked the local model {self.model} on this machine; nothing left the device and it cost $0.")
        return {**e, "result": content, "model_calls": 1}

    # ---- Tier 1: loopback model ------------------------------------------------------------------
    def _post_once(self, url: str, body: dict) -> dict:
        try:
            import httpx
        except ImportError:
            httpx = None
        if httpx is not None:
            with httpx.Client(trust_env=False, follow_redirects=False, transport=self.transport,
                              timeout=self.timeout_s) as client:
                r = client.post(url, json=body)
                if r.is_redirect:
                    raise PermissionError(f"refusing redirect from a loopback model endpoint ({r.status_code})")
                r.raise_for_status()
                return r.json()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
        req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with opener.open(req, timeout=self.timeout_s) as resp:
            return json.loads(resp.read())

    def _local_chat(self, text: str) -> dict:
        url = self.endpoint + "/chat/completions"
        body = {"model": self.model, "messages": [{"role": "user", "content": text}]}
        try:
            from tenacity import Retrying, retry_if_exception, stop_after_attempt, wait_none
        except ImportError:
            try:
                res = self._post_once(url, body)
                self.model_calls += 1
                return res
            except Exception as exc:  # noqa: BLE001
                if not _is_transient(exc):
                    raise
                res = self._post_once(url, body)  # the one retry
                self.model_calls += 1
                return res
        for attempt in Retrying(stop=stop_after_attempt(2), wait=wait_none(),
                                retry=retry_if_exception(_is_transient), reraise=True):
            with attempt:
                res = self._post_once(url, body)
                self.model_calls += 1
                return res
        raise RuntimeError("unreachable")  # pragma: no cover

    # ---- Tier 2: approved $0 hosted CLI ----------------------------------------------------------
    def _refuse(self, action_id, confidence, pc, why_line, reason, exc=None):
        self._why(action_id, "hosted-cli", "declined", confidence, pc, "refused", why_line, reason=reason)
        raise PermissionError(f"{reason}: {why_line}") from exc

    def _hosted(
        self,
        text: str,
        action_id: str,
        confidence: float,
        pc: str,
        *,
        profile_boundaries: dict[str, Any] | None = None,
    ) -> dict:
        if pc in NEVER_EGRESS_CLASSES or pc == "P0":
            self._refuse(action_id, confidence, pc,
                         f"I kept this on the device: {pc} data never leaves it.", "X06/B15:never_egress")
        if self.hosted_cli is None:
            self._refuse(action_id, confidence, pc, "There's no free hosted helper set up, so I didn't send anything.",
                         "D-THINK-CLI:no_cli")
        req = {"action_id": action_id, "payload_class": pc, "route": "hosted-cli"}
        if self.standing_rules is None or self.standing_rules(req) is not True:
            self._refuse(action_id, confidence, pc, "Your standing rules don't allow a hosted call for this.",
                         "standing_rules:denied")
        try:
            check_egress("hosted-cli", pc, is_local=False, route_max_class="P1", opted_in_p1=True,
                         provenance_hook=lambda rec: self.why_log.append({"provenance": rec, "action_id": action_id}),
                         profile_boundaries=profile_boundaries)
        except PermissionError as exc:
            self._refuse(action_id, confidence, pc, "The privacy rules block sending this off the device.",
                         "egress:denied", exc)
        from scaffold.v4_governance.sqlite_ledger import BudgetExceededError, LedgerUnavailableError
        if self.ledger is None or getattr(self.ledger, "budget_micro", None) != 0:
            self._refuse(action_id, confidence, pc, "There's no $0 spend ledger, so I didn't make the hosted call.",
                         "D16:ledger_missing_or_nonzero_budget")
        try:
            self.ledger.reserve(action_id, 0.0, purpose="hosted-cli")
        except (LedgerUnavailableError, BudgetExceededError) as exc:
            self._refuse(action_id, confidence, pc, "The spend ledger couldn't be checked, so I didn't make the hosted call.",
                         f"D16:{type(exc).__name__}", exc)
        try:
            result = self.hosted_cli(text)
        except BaseException as exc:
            self.ledger.release(action_id)
            self._why(
                action_id,
                "hosted-cli",
                "declined",
                confidence,
                pc,
                "failed",
                f"The hosted helper failed ({type(exc).__name__}); your ledger reservation was released.",
                reason=f"hosted_failed:{type(exc).__name__}",
            )
            raise
        self.ledger.settle(action_id, 0.0)
        self.model_calls += 1
        e = self._why(action_id, "hosted-cli", "hosted-cli", confidence, pc, "hosted:cli",
                      "You approved it, so I asked the free hosted helper; it cost $0 and the ledger recorded it.")
        return {**e, "result": result, "model_calls": 1}


def make_router(**kwargs: Any) -> DirectRouter:
    """Factory for coordinator wiring; same kwargs as DirectRouter."""
    return DirectRouter(**kwargs)
