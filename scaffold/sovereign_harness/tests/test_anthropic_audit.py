"""Inspector tests: sticky fallback, refusal, billing categories, mismatch, SSE, validation."""
from __future__ import annotations

import copy
import json

import pytest

from inspectors.anthropic_audit import (
    StickyFallbackTracker, audit_response, load_response_text, main as audit_main,
)
from inspectors.common import (
    BILLED_PRESTREAM_CATEGORIES, AuditInputError, models_match, redact_token,
)
from inspectors.openai_audit import audit_chat_completion, parse_openai_sse
from tests.conftest import load_fixture

REQ = {"model": "claude-opus-4-7", "max_tokens": 64,
       "messages": [{"role": "user", "content": "hi"}]}


def _msg(**overrides) -> dict:
    base = {"id": "m", "type": "message", "role": "assistant", "model": "claude-opus-4-7",
            "content": [{"type": "text", "text": "hello"}], "stop_reason": "end_turn",
            "usage": {"input_tokens": 5, "output_tokens": 1}}
    base.update(overrides)
    return base


# ------------------------------------------------------------- sticky fallback
def test_sticky_fallback_detected_from_iterations_without_content_block():
    fx = load_fixture("sticky_fallback_iterations_only.json")
    assert not any(b.get("type") == "fallback" for b in fx["response"]["content"])
    report = audit_response(fx["response"], fx["request"])
    assert report.has("sticky_fallback")
    finding = next(f for f in report.findings if f.category == "sticky_fallback")
    assert finding.evidence["content_block_present"] is False
    assert finding.evidence["fallback_iterations"][0]["model"] == "claude-sonnet-4-6"
    assert report.has("model_mismatch")


def test_sticky_fallback_iterations_only_even_when_model_field_matches():
    resp = _msg(usage={"input_tokens": 5, "output_tokens": 1,
                       "iterations": [{"type": "fallback_message"}]})
    report = audit_response(resp, REQ)
    assert report.has("sticky_fallback")
    assert not report.has("model_mismatch")


def test_sticky_fallback_detected_from_content_block():
    fx = load_fixture("sticky_fallback_content_block.json")
    report = audit_response(fx["response"], fx["request"])
    assert report.has("sticky_fallback")
    assert next(f for f in report.findings
                if f.category == "sticky_fallback").evidence["content_block_present"] is True


def test_no_sticky_fallback_on_clean_response():
    report = audit_response(load_fixture("clean_benign.json")["response"],
                            load_fixture("clean_benign.json")["request"])
    assert report.clean, report.to_dict()


def test_session_tracker_escalates_persistent_fallback():
    tracker = StickyFallbackTracker(threshold=2)
    fb = audit_response(_msg(usage={"iterations": [{"type": "fallback_message"}]}), REQ)
    ok = audit_response(_msg(), REQ)
    assert tracker.observe("s1", fb) is None
    escalated = tracker.observe("s1", fb)
    assert escalated is not None and escalated.category == "sticky_fallback_session"
    assert tracker.observe("s1", ok) is None
    assert tracker.observe("s1", fb) is None


# --------------------------------------------------------------------- refusal
def test_refusal_detected_with_billed_bio_credit_token_and_prefill_claim():
    fx = load_fixture("refusal_billed_bio.json")
    report = audit_response(fx["response"], fx["request"])
    cats = report.categories()
    assert {"refusal", "billed_prestream_bio", "fallback_credit_token",
            "fallback_has_prefill_claim"} <= cats
    claim = next(f for f in report.findings if f.category == "fallback_has_prefill_claim")
    assert claim.evidence["request_had_prefill"] is True


def test_credit_token_is_never_emitted_raw():
    fx = load_fixture("refusal_billed_bio.json")
    raw = fx["response"]["stop_details"]["fallback_credit_token"]
    dumped = json.dumps(audit_response(fx["response"], fx["request"]).to_dict())
    assert raw not in dumped
    assert redact_token(raw) in dumped


@pytest.mark.parametrize("category", sorted(BILLED_PRESTREAM_CATEGORIES))
def test_billed_prestream_categories(category):
    resp = _msg(content=[], stop_reason="refusal", stop_details={"category": category},
                usage={"input_tokens": 9, "output_tokens": 0})
    report = audit_response(resp, REQ)
    assert report.has("refusal")
    assert report.has(f"billed_prestream_{category}")
    assert not report.has("unbilled_prestream_refusal")


@pytest.mark.parametrize("category", ["cyber", "general_harms", None])
def test_unbilled_prestream_categories(category):
    resp = _msg(content=[], stop_reason="refusal", stop_details={"category": category},
                usage={"input_tokens": 9, "output_tokens": 0})
    report = audit_response(resp, REQ)
    assert report.has("refusal") and report.has("unbilled_prestream_refusal")
    assert not any(c.startswith("billed_prestream_") for c in report.categories())


def test_midstream_refusal_is_not_prestream():
    resp = _msg(content=[{"type": "text", "text": "Partial answer"}], stop_reason="refusal",
                stop_details={"category": "bio"}, usage={"input_tokens": 9, "output_tokens": 4})
    report = audit_response(resp, REQ)
    assert report.has("refusal")
    assert not report.has("billed_prestream_bio")


def test_refusal_reassembled_from_sse_stream():
    fx = load_fixture("refusal_billed_reasoning_extraction_sse.json")
    message = load_response_text(fx["response_sse"])
    assert message["stop_reason"] == "refusal"
    report = audit_response(message, fx["request"])
    assert report.has("billed_prestream_reasoning_extraction")


def test_sse_text_deltas_are_concatenated():
    sse = ("event: message_start\ndata: {\"type\":\"message_start\",\"message\":{\"model\":"
           "\"claude-opus-4-7\",\"content\":[],\"usage\":{\"input_tokens\":1}}}\n\n"
           "data: {\"type\":\"content_block_start\",\"index\":0,\"content_block\":{\"type\":\"text\",\"text\":\"\"}}\n\n"
           "data: {\"type\":\"content_block_delta\",\"index\":0,\"delta\":{\"type\":\"text_delta\",\"text\":\"po\"}}\n\n"
           "data: {\"type\":\"content_block_delta\",\"index\":0,\"delta\":{\"type\":\"text_delta\",\"text\":\"ng\"}}\n\n"
           "data: {\"type\":\"message_delta\",\"delta\":{\"stop_reason\":\"end_turn\"},\"usage\":{\"output_tokens\":2,\"iterations\":[{\"type\":\"fallback_message\",\"model\":\"claude-haiku-4-5\"}]}}\n\n")
    msg = load_response_text(sse)
    assert msg["content"][0]["text"] == "pong"
    report = audit_response(msg, REQ)
    assert report.has("sticky_fallback") and report.has("model_mismatch")


# ------------------------------------------------------------- model matching
@pytest.mark.parametrize("requested,served,ok", [
    ("claude-sonnet-4-6", "claude-sonnet-4-6", True),
    ("claude-sonnet-4-6", "claude-sonnet-4-6-20260115", True),
    ("gpt-4o", "gpt-4o-2024-08-06", True),
    ("claude-sonnet-4-6-latest", "claude-sonnet-4-6-20260115", True),
    ("claude-opus-4-7", "claude-sonnet-4-6", False),
    ("gpt-5.2", "gpt-5.2-mini-2026-01-10", False),
])
def test_models_match(requested, served, ok):
    assert models_match(requested, served) is ok


def test_model_alias_allowlist():
    assert models_match("prod", "claude-opus-4-7", {"prod": ["claude-opus-4-7"]})


# ---------------------------------------------------------------- validation
@pytest.mark.parametrize("bad", [None, [], "text", 3])
def test_rejects_non_object_response(bad):
    with pytest.raises(AuditInputError):
        audit_response(bad)


def test_rejects_malformed_fields():
    with pytest.raises(AuditInputError):
        audit_response(_msg(content="not-a-list"))
    with pytest.raises(AuditInputError):
        audit_response(_msg(usage={"iterations": "nope"}))
    with pytest.raises(AuditInputError):
        audit_response(_msg(), {"model": "bad model name with spaces"})
    with pytest.raises(AuditInputError):
        load_response_text("event: x\ndata: {not json}\n\n")


def test_error_body_reported_as_api_error():
    report = audit_response({"type": "error", "error": {"type": "overloaded_error"}}, REQ)
    assert report.categories() == {"api_error"}


def test_inputs_are_not_mutated():
    fx = load_fixture("refusal_billed_bio.json")
    before = copy.deepcopy(fx)
    audit_response(fx["response"], fx["request"])
    assert fx == before


# ----------------------------------------------------------------------- CLI
def test_cli_fail_on_exit_codes(tmp_path, capsys):
    fx = load_fixture("sticky_fallback_iterations_only.json")
    resp, req = tmp_path / "resp.json", tmp_path / "req.json"
    resp.write_text(json.dumps(fx["response"]), encoding="utf-8")
    req.write_text(json.dumps(fx["request"]), encoding="utf-8")
    assert audit_main(["--response", str(resp), "--request", str(req)]) == 0
    assert audit_main(["--response", str(resp), "--fail-on", "sticky_fallback"]) == 2
    assert "sticky_fallback" in capsys.readouterr().out
    assert audit_main(["--response", str(tmp_path / "missing.json")]) == 3


def test_cli_fixture_mode(capsys):
    from tests.conftest import FIXTURES
    assert audit_main(["--fixture", str(FIXTURES / "refusal_billed_reasoning_extraction_sse.json"),
                       "--fail-on", "billed_prestream"]) == 2
    assert "billed_prestream_reasoning_extraction" in capsys.readouterr().out


# -------------------------------------------------------------------- openai
def test_openai_content_filter_refusal_and_mismatch():
    fx = load_fixture("openai_content_filter.json")
    report = audit_chat_completion(fx["response"], fx["request"])
    assert report.has("refusal") and report.has("model_mismatch")


def test_openai_stream_refusal():
    sse = ('data: {"model":"gpt-5.2","choices":[{"delta":{"refusal":"No."}}]}\n\n'
           'data: {"model":"gpt-5.2","choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
           'data: [DONE]\n\n')
    report = audit_chat_completion(parse_openai_sse(sse), {"model": "gpt-5.2"})
    assert report.has("refusal") and not report.has("model_mismatch")
