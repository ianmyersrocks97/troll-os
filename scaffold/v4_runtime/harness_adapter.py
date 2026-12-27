"""HIVE adapter for the vendored sovereign LLM harness (scaffold/sovereign_harness). Disposition: EXTEND.

The harness is the safeguard-telemetry and tamper-evident-verification layer beside the existing loopback
seat (llama-swap 127.0.0.1:8080, Strata 127.0.0.1:8081). It is not a second router and not a second source
of truth: DirectRouter (router.py) still decides who answers; this module only lets it, and any other HIVE
runtime caller, use the harness pieces:

- audit_anthropic / audit_openai: the offline Anthropic / OpenAI response inspectors (no network, no keys).
- AuditedRouter: a DirectRouter that audits every Tier-1 local reply with the OpenAI inspector, attaches the
  finding categories to the B8 "why" record, optionally declines on chosen findings and appends one
  telemetry line in the harness schema.
- verify_snapshot / last_verification: the frozen-snapshot verifier (git index flags, sequencer residue,
  hooks, clean tree, manifest, JUnit) and its last receipt.

Nothing here calls a paid provider, reads an API key or opens a socket (see harness_status.py for the one
loopback health probe). The harness modules are imported lazily from its own folder; a same-named module
elsewhere on sys.path is refused rather than silently used.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from scaffold.v4_runtime.router import AuditRejectedError, DirectRouter

HARNESS_ROOT = Path(__file__).resolve().parents[1] / "sovereign_harness"
LLAMA_SWAP_YAML = Path(__file__).resolve().parents[1] / "config" / "llama-swap.yaml"
HIVE_CONFIG = HARNESS_ROOT / "gateway" / "config.hive.json"
LOGS_DIR = HARNESS_ROOT / "logs"
DEFAULT_TELEMETRY = LOGS_DIR / "telemetry.jsonl"
DEFAULT_RECEIPT = LOGS_DIR / "verify_receipt.json"
WATCHED_FINDINGS = ("refusal", "sticky_fallback", "model_mismatch")
AUDIT_LOG_MAX = 500
_IMPORT_LOCK = threading.Lock()


class HarnessImportError(ImportError):
    """A harness module could not be imported from scaffold/sovereign_harness."""


class HarnessAuditRejected(AuditRejectedError):
    """Raised inside AuditedRouter._local_chat / _local_repair_chat when a decline_on finding fires."""


def harness_module(name: str):
    """Import ``name`` (e.g. 'inspectors.openai_audit') from the vendored harness, never from elsewhere."""
    # Only packages with no HIVE namesake: top-level 'gateway' / 'sandbox' can resolve to scaffold/* when a
    # test runner puts scaffold/ on sys.path (harness_status loads gateway/config.py by file path instead).
    if name.split(".")[0] not in {"inspectors", "evaluator", "observability"}:
        raise HarnessImportError(f"{name!r} is not an importable harness package")
    root = str(HARNESS_ROOT)
    with _IMPORT_LOCK:
        if root not in sys.path:
            sys.path.append(root)  # lowest priority: never shadows HIVE modules
        try:
            mod = importlib.import_module(name)
        except ImportError as exc:
            raise HarnessImportError(f"cannot import harness module {name!r}: {exc}") from exc
    where = Path(getattr(mod, "__file__", "") or "").resolve()
    if HARNESS_ROOT not in where.parents:
        raise HarnessImportError(f"{name!r} resolved to {where}, outside {HARNESS_ROOT} (shadowed)")
    return mod


# ---- inspectors ------------------------------------------------------------------------------------------
def _report_dict(report) -> dict[str, Any]:
    out = report.to_dict()
    out["watched"] = {c: c in out["categories"] for c in WATCHED_FINDINGS}
    return out


def audit_anthropic(response: Any, request: Any = None, *,
                    model_aliases: Mapping[str, list[str]] | None = None) -> dict[str, Any]:
    """Audit an Anthropic Messages response (dict, or raw SSE text). Raises ValueError on malformed input."""
    mod = harness_module("inspectors.anthropic_audit")
    if isinstance(response, str):
        response = mod.load_response_text(response)
    return _report_dict(mod.audit_response(response, request, model_aliases=model_aliases))


def audit_openai(response: Any, request: Any = None, *,
                 model_aliases: Mapping[str, list[str]] | None = None) -> dict[str, Any]:
    """Audit an OpenAI-compatible chat completion (dict, or raw SSE text). Raises ValueError on malformed input."""
    mod = harness_module("inspectors.openai_audit")
    if isinstance(response, str):
        response = mod.parse_openai_sse(response)
    return _report_dict(mod.audit_chat_completion(response, request, model_aliases=model_aliases))


def telemetry_record(report: Mapping[str, Any], *, route: str, upstream: str,
                     local_fallback: str | None = None) -> dict[str, Any]:
    """One JSONL line in the harness gateway schema (gen_ai.* names, bodies never included)."""
    return {
        "ts": datetime.now(timezone.utc).isoformat(),
        "route": route,
        "upstream": upstream,
        "gen_ai.system": report.get("provider"),
        "gen_ai.request.model": report.get("gen_ai.request.model"),
        "gen_ai.response.model": report.get("gen_ai.response.model"),
        "gen_ai.response.finish_reasons": list(report.get("gen_ai.response.finish_reasons") or []),
        "sovereign.findings": sorted(report.get("categories") or []),
        "sovereign.local_fallback": local_fallback,
        "stream": False,
    }


_TELEMETRY_LOCK = threading.Lock()


def append_telemetry(path: str | Path, record: Mapping[str, Any]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, sort_keys=True, default=str)
    with _TELEMETRY_LOCK, path.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def llama_swap_aliases(path: str | Path = LLAMA_SWAP_YAML) -> dict[str, list[str]]:
    """alias -> [model id] (and back) from the existing llama-swap config, so 'local-second' answered by
    'nanbeige4.3-3b' is not a model_mismatch. Read-only; any problem yields {} (strict matching)."""
    try:
        import yaml
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        models = data.get("models") if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001 - optional enrichment only
        return {}
    out: dict[str, list[str]] = {}
    for model_id, spec in (models or {}).items():
        aliases = spec.get("aliases") if isinstance(spec, dict) else None
        if not isinstance(model_id, str) or not isinstance(aliases, list):
            continue
        names = [a for a in aliases if isinstance(a, str)]
        for alias in names:
            out.setdefault(alias, []).append(model_id)
        out.setdefault(model_id, []).extend(names)
    return out


# ---- router integration ----------------------------------------------------------------------------------
class AuditedRouter(DirectRouter):
    """DirectRouter whose Tier-1 local replies pass through the harness OpenAI inspector.

    Same routing, same endpoints (loopback only, :4000 refused), same $0 rules. Additions:
    - every local reply is audited; the categories land on the why record as ``audit_categories``;
    - ``decline_on`` (subset of the inspector categories) turns a matching reply into the router's normal
      graceful decline ("local_unavailable:HarnessAuditRejected") instead of returning it;
    - ``model_aliases`` defaults to the llama-swap aliases (scaffold/config/llama-swap.yaml);
    - ``telemetry_path`` appends one harness-schema line per audited reply (no prompt or reply text).
    """

    def __init__(self, *args: Any, decline_on: Iterable[str] = (), telemetry_path: str | Path | None = None,
                 model_aliases: Mapping[str, list[str]] | None = None, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self.decline_on = frozenset(decline_on)
        self.telemetry_path = Path(telemetry_path) if telemetry_path else None
        self.model_aliases = dict(llama_swap_aliases() if model_aliases is None else model_aliases)
        self.audit_log: list[dict[str, Any]] = []
        self._pending_audit: dict[str, Any] | None = None

    def _audit_reply(self, reply: Any, endpoint: str, model: str) -> dict[str, Any]:
        try:
            report = audit_openai(reply, {"model": model}, model_aliases=self.model_aliases)
        except ValueError as exc:  # AuditInputError subclasses ValueError
            report = {"provider": "openai", "gen_ai.request.model": model, "gen_ai.response.model": None,
                      "gen_ai.response.finish_reasons": [], "clean": False, "categories": ["api_error"],
                      "findings": [{"category": "api_error", "severity": "warn",
                                    "detail": f"unauditable local reply: {type(exc).__name__}", "evidence": {}}],
                      "watched": {c: False for c in WATCHED_FINDINGS}}
        self.audit_log.append(report)
        if len(self.audit_log) > AUDIT_LOG_MAX:
            del self.audit_log[:-AUDIT_LOG_MAX]
        if self.telemetry_path is not None:
            append_telemetry(self.telemetry_path,
                             telemetry_record(report, route="hive-router", upstream=endpoint))
        return report

    def _enforce_audit(self, reply: dict, endpoint: str | None, model: str | None) -> dict:
        report = self._audit_reply(reply, endpoint or self.endpoint, model or self.model)
        hit = self.decline_on & set(report["categories"])
        if hit:
            self._pending_audit = None
            raise HarnessAuditRejected("harness audit rejected local reply: " + ",".join(sorted(hit)))
        self._pending_audit = report
        return reply

    def _local_chat(self, text: str, endpoint: str | None = None, model: str | None = None,
                    request_extra: dict | None = None, *,
                    response_schema: dict[str, Any] | None = None,
                    schema_name: str = "hive_response",
                    _req_calls: list[int] | None = None, _attempts: list[int] | None = None) -> dict:
        reply = super()._local_chat(
            text, endpoint, model, request_extra,
            response_schema=response_schema, schema_name=schema_name, _req_calls=_req_calls, _attempts=_attempts,
        )
        return self._enforce_audit(reply, endpoint, model)

    def _local_repair_chat(self, repair_prompt: str, endpoint: str, model: str,
                           request_extra: dict | None = None, *,
                           response_schema: dict[str, Any] | None = None,
                           schema_name: str = "hive_response",
                           _req_calls: list[int] | None = None) -> dict:
        reply = super()._local_repair_chat(
            repair_prompt, endpoint, model, request_extra,
            response_schema=response_schema, schema_name=schema_name, _req_calls=_req_calls,
        )
        return self._enforce_audit(reply, endpoint, model)

    def _why(self, action_id, target, mode, confidence, payload_class, destination, why_line, **extra) -> dict:
        if mode == "local-model" and self._pending_audit is not None:
            extra.setdefault("audit_categories", sorted(self._pending_audit["categories"]))
            self._pending_audit = None
        elif mode == "declined" and str(extra.get("reason", "")).endswith("HarnessAuditRejected"):
            last = self.audit_log[-1] if self.audit_log else {}
            extra.setdefault("audit_categories", sorted(last.get("categories") or []))
        return super()._why(action_id, target, mode, confidence, payload_class, destination, why_line, **extra)


def make_audited_router(**kwargs: Any) -> AuditedRouter:
    """Factory mirroring router.make_router; same kwargs plus decline_on / telemetry_path."""
    return AuditedRouter(**kwargs)


# ---- frozen-snapshot verifier ----------------------------------------------------------------------------
def verify_snapshot(repo: str | Path, junit: str | Path, *, manifest: str | Path | None = None,
                    min_tests: int = 1, allow_dirty: bool = False, require_fresh: bool = False,
                    receipt: str | Path | None = None) -> dict[str, Any]:
    """Run the harness verifier. Returns its report dict plus ``status`` PASS|FAIL and ``failed_checks``."""
    if min_tests < 1:
        raise ValueError("min_tests must be >= 1")
    mod = harness_module("evaluator.verify_frozen_snapshot")
    report = mod.run_verification(repo, junit, manifest=manifest, min_tests=min_tests,
                                  allow_dirty=allow_dirty, require_fresh=require_fresh)
    if receipt is not None:
        mod.write_receipt(report, Path(receipt))
    out = report.to_dict()
    out["status"] = "PASS" if report.passed else "FAIL"
    out["failed_checks"] = report.failed_checks()
    return out


def last_verification(receipt: str | Path = DEFAULT_RECEIPT) -> dict[str, Any]:
    """Summarise the newest verifier receipt. Missing receipt -> NOT_RUN (never a fabricated PASS)."""
    path = Path(receipt)
    if not path.is_file():
        return {"status": "NOT_RUN", "reason": "no verifier receipt yet", "receipt": str(path)}
    try:
        raw = path.read_bytes()
        data = json.loads(raw.decode("utf-8"))
        checks = data["checks"]
        if not isinstance(data.get("passed"), bool) or not isinstance(checks, list):
            raise ValueError("receipt is missing passed/checks")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {"status": "FAIL", "reason": f"unreadable verifier receipt: {type(exc).__name__}",
                "receipt": str(path)}
    junit = data.get("junit") if isinstance(data.get("junit"), dict) else {}
    failed = [str(c.get("name")) for c in checks if isinstance(c, dict) and not c.get("passed")]
    passed = data["passed"] and not failed
    return {
        "status": "PASS" if passed else "FAIL",
        "failed_checks": failed,
        "checks": len(checks),
        "head": data.get("head"),
        "verified_at": data.get("verified_at"),
        "junit_executed": junit.get("executed"),
        "junit_sha256": junit.get("sha256"),
        "receipt": str(path),
        "receipt_sha256": hashlib.sha256(raw).hexdigest(),
    }
