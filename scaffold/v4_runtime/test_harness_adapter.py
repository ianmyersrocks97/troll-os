"""HIVE adapter for the vendored sovereign harness: inspectors, audited router, verifier, status (all offline)."""
from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from scaffold.v4_runtime import harness_adapter as ha
from scaffold.v4_runtime import harness_status as hs
from scaffold.v4_runtime.router import DirectRouter

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ha.HARNESS_ROOT / "canaries" / "fixtures"


def _fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _transport(payload):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, json=payload)

    return httpx.MockTransport(handler), calls


# ---- inspectors ---------------------------------------------------------------------------------------
def test_anthropic_inspector_flags_sticky_fallback_and_model_mismatch():
    fx = _fixture("sticky_fallback_iterations_only.json")
    rep = ha.audit_anthropic(fx["response"], fx["request"])
    assert {"sticky_fallback", "model_mismatch"} <= set(rep["categories"])
    assert rep["watched"] == {"refusal": False, "sticky_fallback": True, "model_mismatch": True}


def test_anthropic_inspector_accepts_raw_sse_and_flags_billed_refusal():
    fx = _fixture("refusal_billed_reasoning_extraction_sse.json")
    rep = ha.audit_anthropic(fx["response_sse"], fx["request"])
    assert "billed_prestream_reasoning_extraction" in rep["categories"]


def test_openai_inspector_flags_content_filter_refusal_and_clean_passes():
    fx = _fixture("openai_content_filter.json")
    assert ha.audit_openai(fx["response"], fx["request"])["watched"]["refusal"] is True
    clean = {"model": "local-second", "choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}]}
    assert ha.audit_openai(clean, {"model": "local-second"})["clean"] is True


def test_inspectors_reject_malformed_input():
    with pytest.raises(ValueError):
        ha.audit_openai(["not", "a", "response"])
    with pytest.raises(ValueError):
        ha.audit_anthropic({"type": "message", "model": "bad model name!"}, {"model": "m"})


def test_harness_import_is_pinned_to_the_vendored_folder():
    mod = ha.harness_module("inspectors.common")
    assert ha.HARNESS_ROOT in Path(mod.__file__).resolve().parents
    with pytest.raises(ha.HarnessImportError):
        ha.harness_module("gateway.server")  # namesake of scaffold/gateway: refused, never guessed
    with pytest.raises(ha.HarnessImportError):
        ha.harness_module("os")


def test_llama_swap_aliases_come_from_the_existing_config():
    aliases = ha.llama_swap_aliases()
    assert aliases["local-second"] == ["nanbeige4.3-3b"] and "local-second" in aliases["nanbeige4.3-3b"]
    assert ha.llama_swap_aliases(ROOT / "does-not-exist.yaml") == {}


# ---- audited router -----------------------------------------------------------------------------------
def test_audited_router_keeps_routing_and_records_clean_audit(tmp_path):
    reply = {"model": "nanbeige4.3-3b", "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}
    transport, calls = _transport(reply)
    tel = tmp_path / "telemetry.jsonl"
    r = ha.make_audited_router(transport=transport, telemetry_path=tel)
    assert isinstance(r, DirectRouter)
    out = r.route("hello there")
    assert out["mode"] == "local-model" and out["result"] == "ok" and out["cost_usd"] == 0.0
    assert calls == ["http://127.0.0.1:8080/v1/chat/completions"]  # still the loopback llama-swap seat
    assert out["audit_categories"] == []  # alias local-second -> nanbeige4.3-3b is not a mismatch
    rec = json.loads(tel.read_text(encoding="utf-8").splitlines()[0])
    assert rec["route"] == "hive-router" and rec["sovereign.findings"] == []
    assert "hello there" not in tel.read_text(encoding="utf-8") and "ok" not in rec.values()


def test_audited_router_flags_mismatch_and_refusal_without_declining_by_default():
    reply = {"model": "some-other-model",
             "choices": [{"message": {"content": None, "refusal": "no"}, "finish_reason": "content_filter"}]}
    transport, _ = _transport(reply)
    r = ha.AuditedRouter(transport=transport, model_aliases={})
    out = r.route("hello")
    assert out["mode"] == "local-model"
    assert set(out["audit_categories"]) == {"model_mismatch", "refusal"}
    assert r.audit_log[-1]["watched"]["model_mismatch"] is True


def test_audited_router_declines_on_configured_findings():
    reply = {"model": "local-second", "choices": [{"message": {"refusal": "no"}, "finish_reason": "content_filter"}]}
    transport, _ = _transport(reply)
    r = ha.AuditedRouter(transport=transport, decline_on={"refusal"})
    out = r.route("hello")
    assert out["mode"] == "declined" and out["result"] is None
    assert out["reason"] == "local_unavailable:HarnessAuditRejected"
    assert out["audit_categories"] == ["refusal"]


def test_audited_router_still_refuses_retired_litellm_and_remote_hosts():
    with pytest.raises(PermissionError):
        ha.AuditedRouter(endpoint="http://127.0.0.1:4000/v1")
    with pytest.raises(PermissionError):
        ha.AuditedRouter(endpoint="https://api.anthropic.com/v1")


def test_unauditable_reply_is_recorded_as_api_error():
    transport, _ = _transport({"model": "bad model name!", "choices": [{"message": {"content": "x"}}]})
    r = ha.AuditedRouter(transport=transport)
    assert r.route("hello")["result"] == "x"
    assert r.audit_log[-1]["categories"] == ["api_error"]


def test_audited_router_declines_on_finding_in_schema_repair_reply():
    replies = [
        {"model": "nanbeige4.3-3b", "choices": [{"message": {"content": "not json"}, "finish_reason": "stop"}]},
        {"model": "nanbeige4.3-3b", "choices": [{"message": {"content": None, "refusal": "no"}, "finish_reason": "content_filter"}]},
    ]
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, json=replies[len(calls) - 1])

    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"], "additionalProperties": False}
    r = ha.AuditedRouter(transport=httpx.MockTransport(handler), decline_on={"refusal"})
    out = r.route("return ok json", response_schema=schema, schema_name="ok_schema")
    assert out["mode"] == "declined" and out["result"] is None
    assert out["reason"] == "local_unavailable:HarnessAuditRejected"
    assert out["audit_categories"] == ["refusal"]
    assert out["model_calls"] == 2 and len(r.audit_log) == 2


def test_audited_router_attaches_repair_reply_audit_categories_not_first_reply():
    replies = [
        {"model": "some-other-model", "choices": [{"message": {"content": "not json"}, "finish_reason": "stop"}]},
        {"model": "nanbeige4.3-3b", "choices": [{"message": {"content": '{"ok": true}'}, "finish_reason": "stop"}]},
    ]
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, json=replies[len(calls) - 1])

    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"], "additionalProperties": False}
    r = ha.AuditedRouter(transport=httpx.MockTransport(handler))
    out = r.route("return ok json", response_schema=schema, schema_name="ok_schema")
    assert out["mode"] == "local-model" and json.loads(out["result"]) == {"ok": True}
    assert out["audit_categories"] == []
    assert out["model_calls"] == 2 and len(r.audit_log) == 2
    assert r.audit_log[0]["categories"] == ["model_mismatch"]
    assert r.audit_log[1]["categories"] == []


# ---- verifier -----------------------------------------------------------------------------------------
JUNIT_OK = ('<?xml version="1.0"?><testsuite name="t" tests="2" failures="0" errors="0" skipped="0">'
            '<testcase classname="c" name="a"/><testcase classname="c" name="b"/></testsuite>')


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                           "-c", "commit.gpgsign=false", *args],
                          check=True, capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    r = tmp_path / "repo"
    r.mkdir()
    _git(r, "init", "-q")
    (r / "a.py").write_text("x = 1\n", encoding="utf-8")
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", "init")
    return r


def test_verify_snapshot_pass_writes_receipt_and_last_verification_reads_it(repo, tmp_path):
    junit = tmp_path / "junit.xml"
    junit.write_text(JUNIT_OK, encoding="utf-8")
    receipt = tmp_path / "receipt.json"
    out = ha.verify_snapshot(repo, junit, receipt=receipt)
    assert out["status"] == "PASS" and out["failed_checks"] == []
    last = ha.last_verification(receipt)
    assert last["status"] == "PASS" and last["junit_executed"] == 2 and len(last["receipt_sha256"]) == 64


def test_verify_snapshot_fails_on_hidden_index_flag_and_skipped_tests(repo, tmp_path):
    _git(repo, "update-index", "--assume-unchanged", "a.py")
    junit = tmp_path / "junit.xml"
    junit.write_text(JUNIT_OK.replace('name="b"/>', 'name="b"><skipped/></testcase>')
                     .replace('skipped="0"', 'skipped="1"'), encoding="utf-8")
    receipt = tmp_path / "r.json"
    out = ha.verify_snapshot(repo, junit, receipt=receipt)
    assert out["status"] == "FAIL"
    assert {"hidden_index_flags", "junit_report"} <= set(out["failed_checks"])
    assert ha.last_verification(receipt)["status"] == "FAIL"


def test_last_verification_never_fabricates_a_pass(tmp_path):
    assert ha.last_verification(tmp_path / "missing.json")["status"] == "NOT_RUN"
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert ha.last_verification(bad)["status"] == "FAIL"
    with pytest.raises(ValueError):
        ha.verify_snapshot(tmp_path, tmp_path / "j.xml", min_tests=0)


# ---- status -------------------------------------------------------------------------------------------
class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class _Opener:
    def __init__(self, body=None, exc=None):
        self.body, self.exc, self.urls = body, exc, []

    def open(self, req, timeout):
        self.urls.append(req.full_url)
        if self.exc:
            raise self.exc
        return _Resp(json.dumps(self.body).encode())


def test_gateway_health_is_loopback_8787_only():
    for bad in ("http://localhost:8787", "http://[::1]:8787", "http://LOCALHOST:8787", "http://127.0.0.2:8787",
                "http://127.0.0.1:8080", "http://127.0.0.1:4000", "https://127.0.0.1:8787", "http://example.com:8787"):
        with pytest.raises(PermissionError):
            hs.gateway_health(bad, opener=_Opener({}))
    ok = _Opener({"status": "ok", "routes": ["/v1/messages"], "fallback_upstream": "llama_swap", "remote_egress": False})
    h = hs.gateway_health(opener=ok)
    assert h["status"] == "ok" and ok.urls == ["http://127.0.0.1:8787/healthz"] and h["remote_egress"] is False
    assert hs.gateway_health(opener=_Opener(exc=ConnectionRefusedError()))["status"] == "unreachable"
    assert hs.gateway_health(opener=_Opener({"status": "bad"}))["status"] == "error"


def test_telemetry_summary_counts_watched_findings_and_tails(tmp_path):
    tel = tmp_path / "t.jsonl"
    assert hs.telemetry_summary(tel)["status"] == "NOT_RUN"
    lines = [{"ts": "1", "sovereign.findings": ["refusal", "upstream_error"], "sovereign.local_fallback": "llama_swap"},
             {"ts": "2", "sovereign.findings": ["sticky_fallback", "model_mismatch"],
              "gen_ai.request.model": "a", "gen_ai.response.model": "b"},
             {"ts": "3", "sovereign.findings": []}]
    tel.write_text("\n".join(json.dumps(x) for x in lines) + "\nnot json\n", encoding="utf-8")
    s = hs.telemetry_summary(tel)
    assert s["counts"] == {"refusal": 1, "sticky_fallback": 1, "model_mismatch": 1}
    assert s["status"] == "ALERT" and s["records"] == 3 and s["invalid_lines"] == 1
    assert [r["ts"] for r in s["recent"]] == ["2", "1"] and s["model_swaps"] == {"a -> b": 1}


def test_harness_status_shape_and_profile(tmp_path):
    st = hs.harness_status(telemetry=tmp_path / "none.jsonl", receipt=tmp_path / "none.json",
                           opener=_Opener(exc=ConnectionRefusedError()))
    assert st["schema"] == hs.SCHEMA and st["paid_usd"] == 0.0
    assert st["gateway"]["status"] == "unreachable"
    assert st["audit"]["status"] == "NOT_RUN" and st["verifier"]["status"] == "NOT_RUN"
    assert st["profile"]["listen"] == "127.0.0.1:8787" and st["profile"]["remote_egress"] is False
    assert st["profile"]["local_fallback"] == "http://127.0.0.1:8080"


def test_cli_audit_exit_codes(tmp_path, capsys):
    fx = _fixture("sticky_fallback_iterations_only.json")
    (tmp_path / "r.json").write_text(json.dumps(fx["response"]), encoding="utf-8")
    (tmp_path / "q.json").write_text(json.dumps(fx["request"]), encoding="utf-8")
    assert hs.main(["audit", "--provider", "anthropic", "--response", str(tmp_path / "r.json"),
                    "--request", str(tmp_path / "q.json")]) == 2
    assert "sticky_fallback" in capsys.readouterr().out
    assert hs.main(["audit", "--provider", "openai", "--response", str(tmp_path / "missing.json")]) == 3


def test_adapter_modules_import_no_litellm_and_stay_small():
    import ast
    banned_imports = {"litellm", "requests", "httpx", "aiohttp", "socket", "subprocess", "openai", "anthropic"}
    for name in ("harness_adapter.py", "harness_status.py"):
        src = (Path(__file__).parent / name).read_text(encoding="utf-8")
        tree = ast.parse(src)
        mods = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                mods |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                mods.add(node.module.split(".")[0])
        bad = mods & banned_imports
        assert not bad, f"{name} imports {sorted(bad)}"
        if name != "harness_status.py":
            assert "urllib" not in mods, f"{name} must not open sockets"
        assert not (mods & {"os"}) or "environ" not in src and "getenv" not in src, f"{name} reads the environment"
        for token in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "resolve_api_key", "api.anthropic.com", "api.openai.com"):
            assert token not in src, f"{name} mentions {token}"
        assert len(src.splitlines()) < 500
    assert "scaffold.v4_runtime.harness_adapter" in sys.modules
