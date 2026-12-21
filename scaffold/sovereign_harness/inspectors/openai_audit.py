#!/usr/bin/env python3
"""Audit OpenAI-compatible chat completion responses (refusal + model mismatch).

Refusals: choices[].finish_reason == "content_filter" or choices[].message.refusal set.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Mapping

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from inspectors.common import (  # noqa: E402
    API_ERROR, MODEL_MISMATCH, REFUSAL, AuditInputError, AuditReport, Finding, models_match,
    optional_list, require_mapping, validate_model_name,
)


def parse_openai_sse(text: str) -> dict:
    """Collapse an OpenAI-style streaming response into a chat.completion object."""
    model = None
    finish: str | None = None
    refusal_parts: list[str] = []
    content_parts: list[str] = []
    seen = False
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            continue
        try:
            chunk = require_mapping(json.loads(data), "chunk")
        except json.JSONDecodeError as exc:
            raise AuditInputError(f"invalid JSON chunk: {exc}") from exc
        seen = True
        model = chunk.get("model") or model
        for choice in optional_list(chunk.get("choices"), "choices"):
            if not isinstance(choice, Mapping):
                continue
            delta = choice.get("delta") or {}
            if isinstance(delta, Mapping):
                if delta.get("content"):
                    content_parts.append(str(delta["content"]))
                if delta.get("refusal"):
                    refusal_parts.append(str(delta["refusal"]))
            finish = choice.get("finish_reason") or finish
    if not seen:
        raise AuditInputError("no SSE data chunks found")
    message: dict = {"role": "assistant", "content": "".join(content_parts) or None}
    if refusal_parts:
        message["refusal"] = "".join(refusal_parts)
    return {"object": "chat.completion", "model": model,
            "choices": [{"index": 0, "message": message, "finish_reason": finish}]}


def audit_chat_completion(response: Any, request: Any = None, *,
                          model_aliases: Mapping[str, list[str]] | None = None) -> AuditReport:
    response = require_mapping(response, "response")
    requested = None
    if request is not None:
        requested = validate_model_name(require_mapping(request, "request").get("model"),
                                        "request.model")
    if "error" in response and "choices" not in response:
        err = response.get("error") if isinstance(response.get("error"), Mapping) else {}
        return AuditReport("openai", requested, None, None, [Finding(
            API_ERROR, "warn", f"API error: {err.get('type') or err.get('code') or 'unknown'}")])
    served = validate_model_name(response.get("model"), "response.model")
    choices = optional_list(response.get("choices"), "response.choices")
    finish_reasons = []
    refusal_texts = []
    for i, choice in enumerate(choices):
        if not isinstance(choice, Mapping):
            raise AuditInputError(f"choices[{i}] must be an object")
        if choice.get("finish_reason"):
            finish_reasons.append(str(choice["finish_reason"]))
        msg = choice.get("message")
        if isinstance(msg, Mapping) and msg.get("refusal"):
            refusal_texts.append(str(msg["refusal"])[:200])
    report = AuditReport("openai", requested, served, finish_reasons[0] if finish_reasons else None)
    if "content_filter" in finish_reasons or refusal_texts:
        report.findings.append(Finding(
            REFUSAL, "warn", "finish_reason=content_filter or message.refusal present",
            {"finish_reasons": finish_reasons, "refusal_excerpt": refusal_texts[:1]}))
    if served and not models_match(requested, served, model_aliases):
        report.findings.append(Finding(
            MODEL_MISMATCH, "critical", f"requested {requested!r} but served by {served!r}",
            {"gen_ai.request.model": requested, "gen_ai.response.model": served}))
    return report
