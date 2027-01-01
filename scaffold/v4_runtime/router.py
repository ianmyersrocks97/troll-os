"""Spec v4 §3.1 Zero-LiteLLM direct router: deterministic skills -> loopback model -> optional $0 CLI.

Charter §12 / Owner Ruling 3.1 annotations:
- Tier 0: registered zero-model skills always run first (model_calls == 0, cost_usd == 0.0).
- Tier 1: OpenAI-compatible POST to a validated loopback endpoint (:8080 llama-swap, :8081 Strata,
  :1234 LM Studio, :11434 Ollama, and the opt-in :10102 Basalt big model) over httpx(trust_env=False, follow_redirects=False) with a tenacity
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

import hashlib
import contextlib
import contextvars
import json
import math
import re
import threading
import urllib.parse
import urllib.request
import uuid
from typing import Any, Callable

from scaffold.learning import flight_recorder
from scaffold.harmonia.egress import check_egress, normalize_data_class

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P1"

LOCAL_ENDPOINTS = {
    "llama_swap": "http://127.0.0.1:8080/v1",
    "strata": "http://127.0.0.1:8081/v1",
    "lm_studio": "http://127.0.0.1:1234/v1",
    "ollama": "http://127.0.0.1:11434/v1",
    # Opt-in big model (Basalt), by explicit name only: scaffold/gateway/big_model.py starts it.
    "local-big": "http://127.0.0.1:10102/v1",
}
DEFAULT_ENDPOINT = LOCAL_ENDPOINTS["llama_swap"]
LOCAL_PORTS = frozenset({8080, 8081, 1234, 11434, 10102})
RETIRED_LITELLM_PORT = 4000
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
NEVER_EGRESS_CLASSES = frozenset({"speech", "sensor-derived"})
DECLINE_OPTIONS = ("think hosted", "teach me", "skip")
DEFAULT_CONFIDENCE_THRESHOLD = 0.6
MAX_LOCAL_INPUT_TOKENS = 2048
MAX_LOCAL_OUTPUT_TOKENS = 768


class _InputLimitExceeded(ValueError):
    """Raised before calling a local endpoint when input exceeds MAX_LOCAL_INPUT_TOKENS."""


class AuditRejectedError(RuntimeError):
    """Raised by audited router subclasses when a reply fails an audit policy check."""


def _parse_strict_json_object(raw: Any) -> Any:
    if not isinstance(raw, str):
        raise ValueError("response content is not a string")

    def _no_const(_name: str) -> Any:
        raise ValueError("non-finite JSON constant")

    return json.loads(raw, parse_constant=_no_const)


def _validate_schema_output(raw: Any, response_schema: dict[str, Any]) -> str:
    import jsonschema

    parsed = _parse_strict_json_object(raw)
    jsonschema.validate(instance=parsed, schema=response_schema)
    return json.dumps(parsed, ensure_ascii=False, allow_nan=False)

# The job of the request being routed, for `resolve_local` (the hive's roster reads it). Plain word rules, no model call; {} = unsure = the everyday role.
LOCAL_JOB: contextvars.ContextVar[dict] = contextvars.ContextVar("v4_local_job", default={})
_JOB_RULES = (   # first match wins; each is anchored on what the user literally asks for
    ("hard-reasoning", 0, re.compile(r"\b(think (really |very )?(hard|deeply)|reason (carefully|deeply)|deep analysis)\b", re.I)),
    ("small-code", 1000, re.compile(r"\b(fix|refactor|rename|edit|debug|rewrite)\b[^\n]*\b(function|method|class|script|code|regex|bug|\w+\.(py|js|ts|tsx|jsx|css|html|c|cpp|cs|rs|go|sh|ps1|sql))\b", re.I)),
    ("classify", 500, re.compile(r"^\s*(please\s+)?(classify|categori[sz]e)\b", re.I)),
    ("tag", 500, re.compile(r"^\s*(please\s+)?(tag|label)\s+(this|these|the)\b", re.I)),
    ("extract-short", 500, re.compile(r"^\s*(please\s+)?extract\b", re.I)),
    ("summarise-short", 500, re.compile(r"^\s*(please\s+)?summari[sz]e\b", re.I)),
)


def _count_input_tokens(text: str, token_counter: Callable[[str], int] | None = None) -> int:
    if callable(token_counter):
        return int(token_counter(text))
    return max(len(text.encode("utf-8")) // 3 + 1, len(re.findall(r"\w+|[^\w\s]", text)))


def job_of(text: str) -> dict[str, Any]:
    """{"input_tokens", "task_type"?}. A rule with a size limit does not apply to a longer text; the roster itself sends a long input to its long-document role."""
    tokens = len(text.encode("utf-8")) // 3 + 1
    kind = next((name for name, limit, rule in _JOB_RULES if (not limit or tokens <= limit) and rule.search(text)), None)
    return {"input_tokens": tokens, **({"task_type": kind} if kind else {})}


Skill = Callable[[str], Any]  # returns a result, or None when it does not handle the request


def validate_local_endpoint(endpoint: str) -> str:
    """http + loopback + one of the five local ports. Raises PermissionError before any network."""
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


def _got_http_response(exc: BaseException) -> bool:
    try:
        import httpx
    except ImportError:
        httpx = None
    if httpx is not None and isinstance(exc, httpx.HTTPStatusError):
        return True
    return isinstance(exc, urllib.request.HTTPError)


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
        confidence_threshold: float | Callable[[], float] = DEFAULT_CONFIDENCE_THRESHOLD,
        hosted_cli: Callable[[str], str] | None = None,
        ledger: Any = None,
        standing_rules: Callable[[dict[str, Any]], bool] | None = None,
        profile_boundaries: dict[str, Any] | None = None,
        on_why: Callable[[dict[str, Any]], Any] | None = None,
        transport: Any = None,
        timeout_s: float = 120.0,
        shadow_artifact: Any = None,
        user_overrides: dict[str, str] | None = None,
        resolve_local: Callable[[], Any] | None = None,
        voice_priority_check: Callable[[], bool] | None = None,
        respect_voice_priority: bool = True,
        token_counter: Callable[[str], int] | None = None,
        max_excerpt_tokens: int | Callable[[], int] | None = None,
        confidence_estimator: Callable[[str], float | None] | None = None,
        use_estimated_confidence: bool = False,
    ):
        self.endpoint = validate_local_endpoint(endpoint)
        self.model = model
        # optional: () -> context manager of {"endpoint","model","reason","preferred",("role"),("request_extra")}; model None = call nothing now.
        # Held open for the whole request, so the chosen model cannot be swapped out under it (hive.gpu_swap.interactive).
        self.resolve_local = resolve_local
        self.voice_priority_check = voice_priority_check
        self.respect_voice_priority = bool(respect_voice_priority)
        self.token_counter = token_counter
        self._max_excerpt_tokens = max_excerpt_tokens
        self.confidence_estimator = confidence_estimator
        self.use_estimated_confidence = bool(use_estimated_confidence)
        self.skills: dict[str, Skill] = dict(skills or {})
        self._threshold = confidence_threshold
        self.hosted_cli = hosted_cli
        self.ledger = ledger
        self.standing_rules = standing_rules
        self.profile_boundaries = profile_boundaries
        self.on_why = on_why
        self.transport = transport  # httpx transport override (tests: httpx.MockTransport)
        self.timeout_s = timeout_s
        self.explain: Callable[[BaseException], str | None] | None = None   # Troll OS: its model service says itself why it could not answer
        self.why_log: list[dict[str, Any]] = []
        self.model_calls = 0
        self._calls_lock = threading.Lock()
        self.shadow_artifact: Any = shadow_artifact
        self.shadow_log: list[dict[str, Any]] = []
        self._user_overrides: dict[str, str] = {}
        self._override_history: list[dict[str, Any]] = []
        if user_overrides:
            for k, v in user_overrides.items():
                self.set_user_override(k, v, reason="init_user_override", actor="user")

    @property
    def confidence_threshold(self) -> float:
        """A fixed number, or one read live from self-tuning."""
        return float(self._threshold() if callable(self._threshold) else self._threshold)

    @property
    def max_excerpt_tokens(self) -> int:
        """Bounded excerpt token budget (within MAX_LOCAL_INPUT_TOKENS)."""
        raw = self._max_excerpt_tokens() if callable(self._max_excerpt_tokens) else self._max_excerpt_tokens
        if raw is None:
            return 1024
        return max(0, min(int(raw), MAX_LOCAL_INPUT_TOKENS))

    def _estimate_confidence(self, text: str) -> float | None:
        """Optional calibrated local-answer confidence in [0.0, 0.9999] from an explicit estimator only.

        Watch-only `shadow_artifact` is NEVER consulted here: shadow predictions remain strictly
        observational until promoted through frozen evaluation and a signed D10 user grant.
        """
        if self.confidence_estimator is not None:
            try:
                est = self.confidence_estimator(text)
                if (
                    isinstance(est, (int, float))
                    and not isinstance(est, bool)
                    and math.isfinite(float(est))
                    and 0.0 <= float(est) < 1.0
                ):
                    return min(round(float(est), 4), 0.9999)
            except Exception:  # noqa: BLE001
                pass
        return None

    def register_skill(self, name: str, fn: Skill) -> None:
        self.skills[name] = fn

    # ---- shadow mode & B11 user overrides --------------------------------------------------------
    def set_shadow_artifact(self, artifact: Any) -> None:
        """Attach or clear a passive shadow LearnedRouterArtifact (never alters routing)."""
        self.shadow_artifact = artifact

    @staticmethod
    def _normalize_override_key(key: str) -> str:
        if not isinstance(key, str) or not key.strip():
            raise ValueError("override key must be a non-empty string")
        return " ".join(key.strip().lower().split())

    @staticmethod
    def _override_opaque_id(norm_key: str) -> str:
        """Opaque non-reversible identifier for `why_log` so raw override text is never logged (M4)."""
        return "ovr_" + hashlib.sha256(norm_key.encode("utf-8")).hexdigest()[:12]

    def set_user_override(
        self,
        key: str,
        mode: str,
        *,
        reason: str = "user_override",
        actor: str = "user",
    ) -> dict[str, Any]:
        """B11/M3: Set a user-owned routing override. Only actor='user' is permitted."""
        if actor != "user":
            raise PermissionError(f"M3: only actor='user' may set user overrides, got {actor!r}")
        norm_key = self._normalize_override_key(key)
        if not isinstance(mode, str) or not mode.strip():
            raise ValueError("override mode must be a non-empty string")
        norm_mode = mode.strip()
        if norm_mode not in ("decline", "local-model", "zero-model") and norm_mode not in self.skills:
            raise ValueError(
                f"unsupported override mode {mode!r}; expected 'decline', 'local-model', 'zero-model', "
                f"or a registered skill ({sorted(self.skills)})"
            )
        prev = self._user_overrides.get(norm_key)
        self._user_overrides[norm_key] = norm_mode
        entry = {
            "op": "set",
            "key": norm_key,
            "mode": norm_mode,
            "previous_mode": prev,
            "reason": str(reason),
            "actor": actor,
        }
        self._override_history.append(entry)
        return dict(entry)

    def undo_user_override(self, *, actor: str = "user") -> dict[str, Any]:
        """B11/M3: Undo the most recent user override change. Only actor='user' is permitted."""
        if actor != "user":
            raise PermissionError(f"M3: only actor='user' may undo user overrides, got {actor!r}")
        if not self._override_history:
            return {"undone": False, "key": None, "removed_mode": None, "restored_mode": None}
        last = self._override_history.pop()
        key = last["key"]
        prev_mode = last["previous_mode"]
        removed_mode = last["mode"]
        if prev_mode is None:
            self._user_overrides.pop(key, None)
        else:
            self._user_overrides[key] = prev_mode
        return {
            "undone": True,
            "key": key,
            "removed_mode": removed_mode,
            "restored_mode": prev_mode,
        }

    def list_user_overrides(self) -> dict[str, str]:
        """Return a copy of active normalized user overrides."""
        return dict(sorted(self._user_overrides.items()))

    def _match_user_override(self, text: str) -> tuple[str, str] | None:
        if not self._user_overrides or not isinstance(text, str):
            return None
        norm_text = " ".join(text.strip().lower().split())
        if not norm_text:
            return None
        if norm_text in self._user_overrides:
            return norm_text, self._user_overrides[norm_text]
        for k in sorted(self._user_overrides, key=lambda item: (-len(item), item)):
            if re.search(rf"(?<!\w){re.escape(k)}(?!\w)", norm_text):
                return k, self._user_overrides[k]
        return None

    def _record_shadow(self, action_id: str, text: str, deterministic_mode: str) -> None:
        """Passively score text with shadow_artifact; never raises and never alters routing."""
        if self.shadow_artifact is None:
            return
        try:
            from scaffold.learning.learned_router import predict as _shadow_predict

            pred = _shadow_predict(self.shadow_artifact, text, exact_category=False)
            shadow_label = str(pred["label"])
            shadow_confidence = float(pred["confidence"])
            mode_map = {
                "zero-model": "zero_model",
                "local-model": "local_model",
                "declined": "decline",
                "hosted-cli": "hosted_cli",
            }
            det_label = mode_map.get(deterministic_mode, deterministic_mode)
            self.shadow_log.append({
                "action_id": action_id,
                "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "shadow_label": shadow_label,
                "shadow_confidence": shadow_confidence,
                "deterministic_mode": deterministic_mode,
                "disagreed": shadow_label != det_label,
            })
            if len(self.shadow_log) > 500:
                del self.shadow_log[:-500]
        except Exception:  # noqa: BLE001 - shadow mode must never break deterministic routing
            return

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

    def _decline(self, action_id, confidence, pc, why_line, reason, **extra) -> dict:
        e = self._why(action_id, "none", "declined", confidence, pc, "none", why_line, reason=reason, **extra)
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
        response_schema: dict[str, Any] | None = None,
        schema_name: str = "hive_response",
        voice_request: bool = False,
        excerpts: list[str] | tuple[str, ...] | None = None,
    ) -> dict[str, Any]:
        """Tier 0 skills, then Tier 1 local model (confidence >= bar), then Tier 2 only if approved."""
        action_id = action_id or uuid.uuid4().hex
        raw_pc = payload_class.strip().lower() if isinstance(payload_class, str) else payload_class
        pc = raw_pc if raw_pc in NEVER_EGRESS_CLASSES else normalize_data_class(payload_class)

        effective_confidence = confidence
        if self.use_estimated_confidence and confidence == 1.0:
            est = self._estimate_confidence(text)
            if est is not None:
                effective_confidence = est

        # Settings are numbers and flags only; the request itself never reaches the recorder.
        with flight_recorder.span("router", settings=(self.confidence_threshold, self.timeout_s,
                                                      bool(hosted_approved), bool(voice_request),
                                                      self.max_excerpt_tokens if excerpts else 0)) as flight:
            out = self._route_core(
                text,
                action_id=action_id,
                pc=pc,
                confidence=effective_confidence,
                hosted_approved=hosted_approved,
                profile_boundaries=profile_boundaries,
                response_schema=response_schema,
                schema_name=schema_name,
                voice_request=voice_request,
                excerpts=excerpts,
            )
            flight["result"] = out["mode"]
            if flight["tool"] == "router" and out["target"] != "none":
                flight["tool"] = out["target"]
        self._record_shadow(action_id, text, out["mode"])
        return out

    def _is_voice_priority_active(self) -> bool:
        if self.voice_priority_check is not None:
            return bool(self.voice_priority_check())
        try:
            from scaffold.gateway.vram_swap import is_voice_priority_active
        except Exception:  # noqa: BLE001 - optional host module
            return False
        return bool(is_voice_priority_active())

    def _route_core(
        self,
        text: str,
        *,
        action_id: str,
        pc: str,
        confidence: float,
        hosted_approved: bool,
        profile_boundaries: dict[str, Any] | None,
        response_schema: dict[str, Any] | None = None,
        schema_name: str = "hive_response",
        voice_request: bool = False,
        excerpts: list[str] | tuple[str, ...] | None = None,
    ) -> dict[str, Any]:
        override = self._match_user_override(text)
        if override is not None:
            matched_key, override_mode = override
            if override_mode == "decline":
                return self._decline(
                    action_id,
                    confidence,
                    pc,
                    "You set a routing override to decline this request, so I stopped instead of running a model. "
                    "You can say think hosted, teach me, or skip.",
                    "user_override:decline",
                    override_applied=True,
                    override_id=self._override_opaque_id(matched_key),
                    override_mode=override_mode,
                )
            if override_mode in self.skills:
                result = self.skills[override_mode](text)
                if result is not None:
                    e = self._why(
                        action_id,
                        override_mode,
                        "zero-model",
                        confidence,
                        pc,
                        "on-device",
                        f"Your override ran the built-in {override_mode} skill first, so no model ran and it cost nothing.",
                        override_applied=True,
                        override_id=self._override_opaque_id(matched_key),
                        override_mode=override_mode,
                    )
                    return {**e, "result": result, "model_calls": 0}
            elif override_mode == "zero-model":
                for name, skill in self.skills.items():
                    result = skill(text)
                    if result is not None:
                        e = self._why(
                            action_id,
                            name,
                            "zero-model",
                            confidence,
                            pc,
                            "on-device",
                            f"Your zero-model override answered with the built-in {name} skill, so no model ran and it cost nothing.",
                            override_applied=True,
                            override_id=self._override_opaque_id(matched_key),
                            override_mode=override_mode,
                        )
                        return {**e, "result": result, "model_calls": 0}
                return self._decline(
                    action_id,
                    confidence,
                    pc,
                    "Your zero-model override found no matching skill, so I stopped instead of calling a model. "
                    "You can say think hosted, teach me, or skip.",
                    "user_override:zero_model_no_skill",
                    override_applied=True,
                    override_id=self._override_opaque_id(matched_key),
                    override_mode=override_mode,
                )

        # Tier 0 deterministic skills always take precedence over non-decline / non-skill overrides (P2 lock).
        for name, skill in self.skills.items():
            result = skill(text)
            if result is not None:
                e = self._why(action_id, name, "zero-model", confidence, pc, "on-device",
                              f"I answered with the built-in {name} skill, so no model ran and it cost nothing.")
                return {**e, "result": result, "model_calls": 0}

        def _pack_for_model() -> tuple[str, dict[str, Any]]:
            if not excerpts:
                return text, {}
            from scaffold.v4_runtime.context_pruner import select_excerpts

            pruned = select_excerpts(
                text,
                excerpts,
                max_excerpt_tokens=self.max_excerpt_tokens,
                max_total_tokens=MAX_LOCAL_INPUT_TOKENS,
                token_counter=self.token_counter,
            )
            return pruned.prompt, {"context_pruning": pruned.telemetry()}

        if override is not None and override[1] == "local-model":
            matched_key, override_mode = override
            if confidence < self.confidence_threshold:
                return self._decline(
                    action_id, confidence, pc,
                    "I wasn't sure enough to answer, so I stopped instead of guessing. "
                    "You can say think hosted, teach me, or skip.",
                    "below_confidence",
                )
            model_text, prune_extra = _pack_for_model()
            return self._ask_local(model_text, action_id, confidence, pc, "Your override asked", override_applied=True,
                                   override_id=self._override_opaque_id(matched_key), override_mode=override_mode,
                                   response_schema=response_schema, schema_name=schema_name,
                                   voice_request=voice_request, job_text=text, **prune_extra)

        if hosted_approved:
            if excerpts:
                raise PermissionError(
                    "Untagged local context excerpts cannot be forwarded to a hosted model without independent egress classification."
                )
            pb = self.profile_boundaries if profile_boundaries is None else profile_boundaries
            return self._hosted(text, action_id, confidence, pc, profile_boundaries=pb)

        if confidence < self.confidence_threshold:
            return self._decline(
                action_id, confidence, pc,
                "I wasn't sure enough to answer, so I stopped instead of guessing. "
                "You can say think hosted, teach me, or skip.",
                "below_confidence",
            )

        model_text, prune_extra = _pack_for_model()
        return self._ask_local(model_text, action_id, confidence, pc, "I asked",
                               response_schema=response_schema, schema_name=schema_name,
                               voice_request=voice_request, job_text=text, **prune_extra)

    @contextlib.contextmanager
    def _local_choice(self):
        if self.resolve_local is None:
            yield {"endpoint": self.endpoint, "model": self.model}
        else:
            with self.resolve_local() as choice:
                yield choice

    def _ask_local(self, text, action_id, confidence, pc, lead, *,
                   response_schema: dict[str, Any] | None = None,
                   schema_name: str = "hive_response",
                   voice_request: bool = False,
                   job_text: str | None = None, **extra) -> dict:
        job = LOCAL_JOB.set(job_of(text if job_text is None else job_text))
        try:
            return self._ask_chosen(text, action_id, confidence, pc, lead,
                                    response_schema=response_schema, schema_name=schema_name,
                                    voice_request=voice_request, **extra)
        finally:
            LOCAL_JOB.reset(job)

    def _ask_chosen(self, text, action_id, confidence, pc, lead, *,
                    response_schema: dict[str, Any] | None = None,
                    schema_name: str = "hive_response",
                    voice_request: bool = False, **extra) -> dict:
        if self.respect_voice_priority and not voice_request and self._is_voice_priority_active():
            return self._decline(
                action_id,
                confidence,
                pc,
                "Voice has compute priority right now, so I yielded instead of making you wait.",
                "voice_priority_yield",
                **extra,
            )
        req_calls = [0]
        attempts = [0]
        with self._local_choice() as choice:
            model, why = choice.get("model"), choice.get("reason")
            if why:
                extra = {**extra, "model_choice_reason": why, "preferred_model": choice.get("preferred")}
            role = choice.get("role")
            if role:
                extra = {**extra, "model_role": role}
            if model is None:
                held = ("the graphics card holds a model the hive has not approved" if why == "gpu_held_by_unapproved_model"
                        else "the local models are being swapped")
                return self._decline(action_id, confidence, pc,
                                     f"No local model is free because {held}, so I stopped rather than make you wait. "
                                     "You can say think hosted, teach me, or skip.", f"local_switching:{why}", **extra)
            endpoint = validate_local_endpoint(choice["endpoint"])
            flight_recorder.note(tool=model)
            try:
                reply = self._local_chat(
                    text, endpoint, model, choice.get("request_extra"),
                    response_schema=response_schema, schema_name=schema_name,
                    _req_calls=req_calls, _attempts=attempts,
                )
            except _InputLimitExceeded:
                return self._decline(action_id, confidence, pc,
                                     f"The request exceeded the {MAX_LOCAL_INPUT_TOKENS}-token local input limit, so I stopped.",
                                     "input_token_limit_exceeded", **extra)
            except PermissionError:
                raise
            except Exception as exc:  # noqa: BLE001 - an unreachable local model is a graceful decline
                declined = self._decline(action_id, confidence, pc, (self.explain and self.explain(exc)) or
                                         "The local model didn't answer, so I stopped rather than send this anywhere else. "
                                         "You can say think hosted, teach me, or skip.",
                                         f"local_unavailable:{type(exc).__name__}", **extra)
                declined["model_calls"] = req_calls[0]
                return declined
            flight_recorder.note(tokens=(reply.get("usage") or {}).get("total_tokens"))
            content = ((reply.get("choices") or [{}])[0].get("message") or {}).get("content")
            if response_schema is not None:
                try:
                    content = _validate_schema_output(content, response_schema)
                except Exception as exc:  # noqa: BLE001 - one schema-repair call inside lease, no stacked retry
                    # A13: never stack schema repair on top of an already-spent transient retry (max 2 total attempts).
                    if attempts[0] >= 2 or req_calls[0] >= 2:
                        # M4 privacy guarantee: log only exception category across all data classes.
                        err_summary = type(exc).__name__
                        declined = self._decline(
                            action_id,
                            confidence,
                            pc,
                            "The local model did not return valid JSON matching the required schema, so I stopped.",
                            "schema_validation_failed",
                            schema_error=err_summary,
                            **extra,
                        )
                        declined["model_calls"] = req_calls[0]
                        return declined
                    repair_prompt = (
                        f"{text}\n\n"
                        f"Your previous reply failed JSON schema validation ({type(exc).__name__}: {str(exc)[:180]}). "
                        "Return ONLY valid JSON matching the schema."
                    )
                    try:
                        if _count_input_tokens(repair_prompt, self.token_counter) > MAX_LOCAL_INPUT_TOKENS:
                            declined = self._decline(
                                action_id, confidence, pc,
                                f"The schema repair prompt exceeded the {MAX_LOCAL_INPUT_TOKENS}-token local input limit, so I stopped.",
                                "input_token_limit_exceeded",
                                **extra,
                            )
                            declined["model_calls"] = req_calls[0]
                            return declined
                        attempts[0] += 1
                        repair_reply = self._local_repair_chat(
                            repair_prompt, endpoint, model, choice.get("request_extra"),
                            response_schema=response_schema, schema_name=schema_name,
                            _req_calls=req_calls,
                        )
                        flight_recorder.note(tokens=(repair_reply.get("usage") or {}).get("total_tokens"))
                        repair_content = ((repair_reply.get("choices") or [{}])[0].get("message") or {}).get("content")
                        content = _validate_schema_output(repair_content, response_schema)
                    except PermissionError:
                        raise
                    except AuditRejectedError as audit_exc:
                        declined = self._decline(
                            action_id, confidence, pc,
                            "The local model didn't answer, so I stopped rather than send this anywhere else. "
                            "You can say think hosted, teach me, or skip.",
                            f"local_unavailable:{type(audit_exc).__name__}",
                            **extra,
                        )
                        declined["model_calls"] = req_calls[0]
                        return declined
                    except Exception as repair_exc:  # noqa: BLE001
                        # M4 privacy guarantee: log only exception category across all data classes (never raw model/schema text).
                        err_summary = type(repair_exc).__name__
                        declined = self._decline(
                            action_id, confidence, pc,
                            "The local model did not return valid JSON matching the required schema, so I stopped.",
                            "schema_validation_failed",
                            schema_error=err_summary,
                            **extra,
                        )
                        declined["model_calls"] = req_calls[0]
                        return declined
        note = {None: "", "preferred_is_running": " It is the hive's pick.",
                "running_model_used_no_swap_for_interactive":
                    f" The hive prefers {choice.get('preferred')}, but I do not make you wait for a model swap.",
                "hive_choice_unavailable": " The hive's choice was unavailable, so this is the built-in default."}.get(why, "")
        e = self._why(action_id, model, "local-model", confidence, pc, endpoint,
                      f"{lead} the local model {model}{f' (role: {role})' if role else ''} on this machine; nothing left the device and it cost $0.{note}", **extra)
        return {**e, "result": content, "model_calls": req_calls[0]}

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

    def _build_local_body(self, text: str, model: str, request_extra: dict | None = None, *,
                          response_schema: dict[str, Any] | None = None,
                          schema_name: str = "hive_response") -> dict:
        body = {**(request_extra or {}), "model": model, "messages": [{"role": "user", "content": text}]}
        raw_max = body.get("max_tokens")
        if raw_max is None or isinstance(raw_max, bool):
            body["max_tokens"] = MAX_LOCAL_OUTPUT_TOKENS
        else:
            body["max_tokens"] = max(1, min(int(raw_max), MAX_LOCAL_OUTPUT_TOKENS))
        if response_schema is not None:
            # Caller's schema always beats any response_format supplied in request_extra.
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": str(schema_name or "hive_response"),
                    "strict": True,
                    "schema": response_schema,
                },
            }
        return body

    def _local_chat(self, text: str, endpoint: str | None = None, model: str | None = None,
                    request_extra: dict | None = None, *,
                    response_schema: dict[str, Any] | None = None,
                    schema_name: str = "hive_response",
                    _req_calls: list[int] | None = None,
                    _attempts: list[int] | None = None) -> dict:
        if _count_input_tokens(text, self.token_counter) > MAX_LOCAL_INPUT_TOKENS:
            raise _InputLimitExceeded(f"input exceeds {MAX_LOCAL_INPUT_TOKENS} tokens")
        endpoint, model = endpoint or self.endpoint, model or self.model
        url = endpoint + "/chat/completions"
        body = self._build_local_body(text, model, request_extra,
                                      response_schema=response_schema, schema_name=schema_name)

        def _count_and_post() -> dict:
            if _attempts is not None:
                _attempts[0] += 1
            try:
                res = self._post_once(url, body)
            except Exception as exc:  # noqa: BLE001
                if _got_http_response(exc):
                    if _req_calls is not None:
                        _req_calls[0] += 1
                    with self._calls_lock:
                        self.model_calls += 1
                raise
            if _req_calls is not None:
                _req_calls[0] += 1
            with self._calls_lock:
                self.model_calls += 1
            return res

        try:
            from tenacity import Retrying, retry_if_exception, stop_after_attempt, wait_none
        except ImportError:
            try:
                return _count_and_post()
            except Exception as exc:  # noqa: BLE001
                if not _is_transient(exc):
                    raise
                return _count_and_post()  # the one retry
        for attempt in Retrying(stop=stop_after_attempt(2), wait=wait_none(),
                                retry=retry_if_exception(_is_transient), reraise=True):
            with attempt:
                return _count_and_post()
        raise RuntimeError("unreachable")  # pragma: no cover

    def _local_repair_chat(self, repair_prompt: str, endpoint: str, model: str,
                           request_extra: dict | None = None, *,
                           response_schema: dict[str, Any] | None = None,
                           schema_name: str = "hive_response",
                           _req_calls: list[int] | None = None) -> dict:
        repair_body = self._build_local_body(
            repair_prompt, model, request_extra,
            response_schema=response_schema, schema_name=schema_name,
        )
        try:
            res = self._post_once(endpoint + "/chat/completions", repair_body)
        except Exception as exc:  # noqa: BLE001
            if _got_http_response(exc):
                if _req_calls is not None:
                    _req_calls[0] += 1
                with self._calls_lock:
                    self.model_calls += 1
            raise
        if _req_calls is not None:
            _req_calls[0] += 1
        with self._calls_lock:
            self.model_calls += 1
        return res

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
