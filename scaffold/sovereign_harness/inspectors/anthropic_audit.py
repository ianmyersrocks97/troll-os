#!/usr/bin/env python3
"""Audit Anthropic Messages API responses for safeguard side effects.

Finding categories:
  refusal                      stop_reason == "refusal" (delivered as HTTP 200)
  sticky_fallback              response served by a fallback model. Detected from
                               content[].type == "fallback" OR
                               usage.iterations[].type == "fallback_message"
                               (the latter even when no fallback content block exists)
  model_mismatch               request.model != response.model (or an iteration model)
  fallback_credit_token        stop_details.fallback_credit_token present (value redacted)
  fallback_has_prefill_claim   stop_details.fallback_has_prefill_claim is true
  billed_prestream_<category>  pre-output refusal in a billed category:
                               bio, frontier_llm, reasoning_extraction
  unbilled_prestream_refusal   pre-output refusal in any other / null category
  api_error                    body is an Anthropic error object

CLI:
  python -m inspectors.anthropic_audit --response resp.json [--request req.json]
         [--fail-on refusal,sticky_fallback] [--compact]
  python -m inspectors.anthropic_audit --fixture canaries/fixtures/refusal_billed_bio.json
Exit codes: 0 ok, 2 a --fail-on category was found, 3 invalid input.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Iterator, Mapping

if __package__ in (None, ""):  # allow `python inspectors/anthropic_audit.py`
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from inspectors.common import (  # noqa: E402
    API_ERROR, BILLED_PRESTREAM_CATEGORIES, BILLED_PRESTREAM_PREFIX, FALLBACK_CREDIT_TOKEN,
    FALLBACK_HAS_PREFILL_CLAIM, MODEL_MISMATCH, REFUSAL, STICKY_FALLBACK,
    STICKY_FALLBACK_SESSION, UNBILLED_PRESTREAM, AuditInputError, AuditReport, Finding,
    iter_key, models_match, optional_list, redact_token, require_mapping, validate_model_name,
)

MAX_INPUT_BYTES = 32 * 1024 * 1024
FALLBACK_BLOCK_TYPE = "fallback"
FALLBACK_ITERATION_TYPE = "fallback_message"


# --------------------------------------------------------------------------- SSE
def _iter_sse_events(text: str) -> Iterator[tuple[str | None, str]]:
    event: str | None = None
    data: list[str] = []
    for raw in text.splitlines():
        line = raw.rstrip("\r")
        if not line:
            if data:
                yield event, "\n".join(data)
            event, data = None, []
            continue
        if line.startswith(":"):
            continue
        name, _, value = line.partition(":")
        value = value[1:] if value.startswith(" ") else value
        if name == "event":
            event = value
        elif name == "data":
            data.append(value)
    if data:
        yield event, "\n".join(data)


def parse_sse_stream(text: str) -> dict:
    """Reassemble an Anthropic streaming (SSE) response into a Message object."""
    if not isinstance(text, str):
        raise AuditInputError("SSE stream must be text")
    message: dict = {}
    blocks: dict[int, dict] = {}
    saw_event = False
    for event_name, data in _iter_sse_events(text):
        if data.strip() == "[DONE]":
            continue
        try:
            payload = json.loads(data)
        except json.JSONDecodeError as exc:
            raise AuditInputError(f"invalid JSON in SSE data: {exc}") from exc
        payload = require_mapping(payload, "SSE event payload")
        saw_event = True
        etype = payload.get("type", event_name)
        if etype == "message_start":
            message = dict(require_mapping(payload.get("message") or {}, "message_start.message"))
        elif etype == "content_block_start":
            idx = int(payload.get("index", len(blocks)))
            blocks[idx] = dict(require_mapping(payload.get("content_block") or {}, "content_block"))
        elif etype == "content_block_delta":
            idx = int(payload.get("index", 0))
            block = blocks.setdefault(idx, {"type": "text", "text": ""})
            delta = require_mapping(payload.get("delta") or {}, "delta")
            dtype = delta.get("type")
            if dtype == "text_delta":
                block["text"] = block.get("text", "") + str(delta.get("text", ""))
            elif dtype == "thinking_delta":
                block["thinking"] = block.get("thinking", "") + str(delta.get("thinking", ""))
            elif dtype == "input_json_delta":
                block["partial_json"] = block.get("partial_json", "") + str(delta.get("partial_json", ""))
        elif etype == "message_delta":
            delta = require_mapping(payload.get("delta") or {}, "message_delta.delta")
            message.update(delta)
            usage = payload.get("usage")
            if isinstance(usage, Mapping):
                merged = dict(message.get("usage") or {})
                merged.update(usage)
                message["usage"] = merged
        elif etype == "error":
            return {"type": "error", "error": payload.get("error")}
    if not saw_event:
        raise AuditInputError("no SSE events found")
    if blocks:
        message["content"] = [blocks[i] for i in sorted(blocks)]
    message.setdefault("content", [])
    message.setdefault("type", "message")
    return message


def load_response_text(text: str) -> dict:
    """Parse a raw response body: JSON object or SSE stream."""
    if len(text.encode("utf-8", "ignore")) > MAX_INPUT_BYTES:
        raise AuditInputError("response exceeds size limit")
    stripped = text.lstrip()
    if stripped.startswith("{"):
        try:
            return dict(require_mapping(json.loads(stripped), "response"))
        except json.JSONDecodeError as exc:
            raise AuditInputError(f"invalid JSON response: {exc}") from exc
    return parse_sse_stream(text)


# ------------------------------------------------------------------------- audit
def _has_output(content: list, usage: Mapping) -> bool:
    for block in content:
        if not isinstance(block, Mapping):
            continue
        btype = block.get("type")
        if btype == "text" and str(block.get("text", "")).strip():
            return True
        if btype in ("tool_use", "thinking", "server_tool_use"):
            return True
    out_tokens = usage.get("output_tokens")
    return isinstance(out_tokens, int) and out_tokens > 0 and bool(content)


def _refusal_category(response: Mapping) -> str | None:
    details = response.get("stop_details")
    if isinstance(details, Mapping) and details.get("category") is not None:
        return str(details.get("category"))
    for block in optional_list(response.get("content"), "content"):
        if isinstance(block, Mapping) and block.get("type") == "refusal" and block.get("category"):
            return str(block["category"])
    return None


def _prestream_finding(category: str | None, source: str) -> Finding:
    if category in BILLED_PRESTREAM_CATEGORIES:
        return Finding(BILLED_PRESTREAM_PREFIX + category, "warn",
                       f"pre-output refusal in billed category '{category}' ({source}); "
                       "tokens are charged at the active model's rate",
                       {"refusal_category": category, "source": source})
    return Finding(UNBILLED_PRESTREAM, "info",
                   f"pre-output refusal in unbilled category {category!r} ({source})",
                   {"refusal_category": category, "source": source})


def _audit_iterations(iterations: list, requested: str | None,
                      aliases: Mapping | None) -> tuple[list[dict], list[str], list[Finding]]:
    fallback_iters: list[dict] = []
    mismatched: list[str] = []
    findings: list[Finding] = []
    for i, item in enumerate(iterations):
        if not isinstance(item, Mapping):
            raise AuditInputError(f"usage.iterations[{i}] must be an object")
        itype = item.get("type")
        model = item.get("model")
        if itype == FALLBACK_ITERATION_TYPE:
            fallback_iters.append({"index": i, "model": model})
        if isinstance(model, str) and not models_match(requested, model, aliases):
            mismatched.append(model)
        details = item.get("stop_details")
        if item.get("stop_reason") == "refusal":
            cat = details.get("category") if isinstance(details, Mapping) else item.get("category")
            findings.append(_prestream_finding(cat, f"usage.iterations[{i}]"))
    return fallback_iters, mismatched, findings


def audit_response(response: Any, request: Any = None, *,
                   model_aliases: Mapping[str, list[str]] | None = None) -> AuditReport:
    """Audit a parsed Anthropic Messages API response (optionally with its request)."""
    response = require_mapping(response, "response")
    requested = None
    prefill_in_request = False
    if request is not None:
        request = require_mapping(request, "request")
        requested = validate_model_name(request.get("model"), "request.model")
        msgs = optional_list(request.get("messages"), "request.messages")
        prefill_in_request = bool(msgs) and isinstance(msgs[-1], Mapping) \
            and msgs[-1].get("role") == "assistant"

    if response.get("type") == "error":
        err = response.get("error") if isinstance(response.get("error"), Mapping) else {}
        return AuditReport("anthropic", requested, None, None, [Finding(
            API_ERROR, "warn", f"API error: {err.get('type', 'unknown')}",
            {"error_type": err.get("type")})])

    served = validate_model_name(response.get("model"), "response.model")
    stop_reason = response.get("stop_reason")
    if stop_reason is not None and not isinstance(stop_reason, str):
        raise AuditInputError("response.stop_reason must be a string or null")
    content = optional_list(response.get("content"), "response.content")
    usage = response.get("usage") or {}
    usage = require_mapping(usage, "response.usage")
    iterations = optional_list(usage.get("iterations"), "usage.iterations")
    details = response.get("stop_details") if isinstance(response.get("stop_details"), Mapping) else {}
    report = AuditReport("anthropic", requested, served, stop_reason)
    add = report.findings.append

    # Sticky fallback: content block OR usage.iterations marker.
    fallback_blocks = [i for i, b in enumerate(content)
                       if isinstance(b, Mapping) and b.get("type") == FALLBACK_BLOCK_TYPE]
    fallback_iters, iter_mismatch, iter_findings = _audit_iterations(iterations, requested, model_aliases)
    if fallback_blocks or fallback_iters:
        sources = (["content[].type=fallback"] if fallback_blocks else []) + \
                  (["usage.iterations[].type=fallback_message"] if fallback_iters else [])
        add(Finding(STICKY_FALLBACK, "critical",
                    "response was served by a fallback model via " + " and ".join(sources),
                    {"content_block_indices": fallback_blocks, "fallback_iterations": fallback_iters,
                     "content_block_present": bool(fallback_blocks)}))

    # Model mismatch.
    mismatched = ([served] if served and not models_match(requested, served, model_aliases) else [])
    mismatched += [m for m in iter_mismatch if m not in mismatched]
    if mismatched:
        add(Finding(MODEL_MISMATCH, "critical",
                    f"requested {requested!r} but served by {', '.join(mismatched)}",
                    {"gen_ai.request.model": requested, "gen_ai.response.model": served,
                     "mismatched_models": mismatched}))

    # Refusal + billing.
    if stop_reason == "refusal":
        category = _refusal_category(response)
        add(Finding(REFUSAL, "warn", f"stop_reason=refusal (category={category!r})",
                    {"refusal_category": category, "explanation": details.get("explanation")}))
        if not _has_output(content, usage):
            add(_prestream_finding(category, "stop_details"))
    report.findings.extend(f for f in iter_findings if f.category not in report.categories())

    # Fallback credit token + prefill claim (search stop_details first, then anywhere).
    tokens = [t for t in iter_key(response, "fallback_credit_token") if t]
    if tokens:
        add(Finding(FALLBACK_CREDIT_TOKEN, "info",
                    "fallback_credit_token present: pass it on a manual retry to recover cache-write cost",
                    {"token_fingerprints": [redact_token(t) for t in tokens]}))
    claims = [c for c in iter_key(response, "fallback_has_prefill_claim") if c is True]
    if claims:
        add(Finding(FALLBACK_HAS_PREFILL_CLAIM, "warn",
                    "fallback_has_prefill_claim=true: refused turn carried an assistant prefill",
                    {"request_had_prefill": prefill_in_request}))
    return report


class StickyFallbackTracker:
    """Escalate when fallback persists across consecutive turns of one session."""

    def __init__(self, threshold: int = 2) -> None:
        if not isinstance(threshold, int) or threshold < 1:
            raise ValueError("threshold must be a positive integer")
        self.threshold = threshold
        self._streaks: dict[str, int] = {}

    def observe(self, session_id: str, report: AuditReport) -> Finding | None:
        if not isinstance(session_id, str) or not session_id:
            raise ValueError("session_id must be a non-empty string")
        streak = self._streaks.get(session_id, 0) + 1 if report.has(STICKY_FALLBACK) else 0
        self._streaks[session_id] = streak
        if streak >= self.threshold:
            return Finding(STICKY_FALLBACK_SESSION, "critical",
                           f"fallback persisted for {streak} consecutive turns",
                           {"session_id": session_id, "streak": streak})
        return None


# --------------------------------------------------------------------------- CLI
def _read_json_file(path: Path, label: str) -> dict:
    if not path.is_file():
        raise AuditInputError(f"{label} file not found: {path}")
    if path.stat().st_size > MAX_INPUT_BYTES:
        raise AuditInputError(f"{label} file exceeds size limit")
    text = path.read_text(encoding="utf-8")
    return load_response_text(text) if label == "response" else dict(
        require_mapping(json.loads(text), label))


def _load_fixture(path: Path) -> tuple[dict, dict]:
    data = _read_json_file(path, "fixture")
    request = dict(require_mapping(data.get("request"), "fixture.request"))
    if "response_sse" in data:
        return parse_sse_stream(str(data["response_sse"])), request
    return dict(require_mapping(data.get("response"), "fixture.response")), request


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--response", type=Path, help="response JSON or SSE capture")
    src.add_argument("--fixture", type=Path, help="canary fixture (request + response)")
    parser.add_argument("--request", type=Path, help="request JSON (enables model_mismatch)")
    parser.add_argument("--fail-on", default="", help="comma-separated categories that exit 2")
    parser.add_argument("--compact", action="store_true", help="single-line JSON output")
    args = parser.parse_args(argv)
    try:
        if args.fixture:
            response, request = _load_fixture(args.fixture)
        else:
            response = _read_json_file(args.response, "response")
            request = _read_json_file(args.request, "request") if args.request else None
        report = audit_response(response, request)
    except (AuditInputError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 3
    print(json.dumps(report.to_dict(), indent=None if args.compact else 2))
    fail_on = {c.strip() for c in args.fail_on.split(",") if c.strip()}
    hit = {c for c in report.categories() if c in fail_on or
           (c.startswith(BILLED_PRESTREAM_PREFIX) and "billed_prestream" in fail_on)}
    return 2 if hit else 0


if __name__ == "__main__":
    sys.exit(main())
