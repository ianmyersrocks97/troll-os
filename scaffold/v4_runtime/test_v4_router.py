"""Spec v4 §3.1 direct router: skills first, loopback-only httpx+tenacity, $0 gated CLI, no LiteLLM."""
from __future__ import annotations

import ast
import sqlite3
from pathlib import Path

import httpx
import pytest

from scaffold.v4_governance.sqlite_ledger import SqliteUsageLedger
from scaffold.v4_runtime import router as router_mod
from scaffold.v4_runtime.router import DECLINE_OPTIONS, DirectRouter, make_router, validate_local_endpoint

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P1"
ROOT = Path(__file__).resolve().parents[2]


def _reply(text="local answer"):
    return {"choices": [{"message": {"role": "assistant", "content": text}}]}


def _transport(handler):
    calls = []

    def wrapped(request):
        calls.append(request)
        return handler(request, len(calls))

    return httpx.MockTransport(wrapped), calls


def _forbidden(request, n):
    raise AssertionError("no model call expected")


def _ledger(tmp_path, name="ledger.sqlite"):
    return SqliteUsageLedger(tmp_path / name, budget_usd=0.0, busy_timeout_ms=50)


def test_module_charter_metadata():
    assert router_mod.HANDSFREE_LEVEL == "H3" and router_mod.DATA_CLASS_MAX == "P1"


def test_zero_model_skill_runs_before_any_model():
    transport, calls = _transport(_forbidden)
    r = DirectRouter(transport=transport, skills={"clock": lambda t: "12:00" if "time" in t else None})
    out = r.route("what time is it", confidence=0.0)
    assert out["mode"] == "zero-model" and out["result"] == "12:00"
    assert out["model_calls"] == 0 and out["cost_usd"] == 0.0 and r.model_calls == 0 and calls == []
    assert "clock" in r.last_why_spoken() and "no model" in r.last_why_spoken()


def test_local_model_via_mock_transport_retries_once_on_transient_error():
    def handler(request, n):
        if n == 1:
            raise httpx.ConnectError("llama-swap still loading", request=request)
        return httpx.Response(200, json=_reply())

    transport, calls = _transport(handler)
    r = DirectRouter(transport=transport, model="local-second")
    out = r.route("summarise this", payload_class="P1", confidence=0.9)
    assert out["mode"] == "local-model" and out["result"] == "local answer" and out["cost_usd"] == 0.0
    assert len(calls) == 2 and str(calls[1].url) == "http://127.0.0.1:8080/v1/chat/completions"
    assert out["destination"] == "http://127.0.0.1:8080/v1" and out["target"] == "local-second"


def test_retry_is_exactly_one_and_non_transient_is_not_retried():
    t503, calls503 = _transport(lambda req, n: httpx.Response(503))
    out = DirectRouter(transport=t503).route("hi")
    assert len(calls503) == 2 and out["mode"] == "declined" and out["options"] == list(DECLINE_OPTIONS)
    t400, calls400 = _transport(lambda req, n: httpx.Response(400))
    assert DirectRouter(transport=t400).route("hi")["mode"] == "declined" and len(calls400) == 1


def test_redirect_from_local_endpoint_refused():
    t, calls = _transport(lambda req, n: httpx.Response(302, headers={"Location": "http://evil.example/v1"}))
    with pytest.raises(PermissionError, match="redirect"):
        DirectRouter(transport=t).route("hi")
    assert len(calls) == 1


@pytest.mark.parametrize("ep", ["http://127.0.0.1:4000/v1", "http://localhost:4000/v1", "http://[::1]:4000/v1"])
def test_retired_litellm_4000_refused(ep):
    with pytest.raises(PermissionError, match="Owner Ruling 3.1"):
        DirectRouter(endpoint=ep)


@pytest.mark.parametrize("ep", ["http://10.0.0.5:8080/v1", "https://127.0.0.1:8080/v1", "http://evil.example:8080/v1",
                                "http://127.0.0.1:9999/v1", "http://localhost.evil.com:8080/v1", "file:///etc/passwd"])
def test_non_loopback_or_unknown_port_refused(ep):
    with pytest.raises(PermissionError):
        validate_local_endpoint(ep)


def test_all_four_local_endpoints_accepted():
    for ep in router_mod.LOCAL_ENDPOINTS.values():
        assert validate_local_endpoint(ep) == ep


@pytest.mark.parametrize("pc", ["speech", "sensor-derived", "P0", None, ""])
def test_never_egress_classes_refused_and_recorded(tmp_path, pc):
    sent = []
    r = DirectRouter(hosted_cli=lambda t: sent.append(t) or "x", ledger=_ledger(tmp_path),
                     standing_rules=lambda req: True)
    with pytest.raises(PermissionError, match="X06/B15"):
        r.route("my voice note", payload_class=pc, hosted_approved=True)
    assert sent == []
    last = r.why_log[-1]
    assert last["mode"] == "declined" and last["destination"] == "refused" and last["reason"] == "X06/B15:never_egress"
    assert "never leaves" in r.last_why_spoken()


def test_hosted_cli_runs_only_with_rules_egress_and_zero_budget_ledger(tmp_path):
    led = _ledger(tmp_path)
    r = DirectRouter(hosted_cli=lambda t: "hosted answer", ledger=led, standing_rules=lambda req: True,
                     profile_boundaries={"allow_remote": True, "data_class_max": "P1"})
    out = r.route("plan my week", payload_class="P2", hosted_approved=True, action_id="act-1")
    assert out["mode"] == "hosted-cli" and out["result"] == "hosted answer" and out["cost_usd"] == 0.0
    assert led.get_reservation("act-1")["state"] == "settled" and led.verify_chain()

    for kwargs, reason in (
        ({"standing_rules": None}, "standing_rules"),
        ({"standing_rules": lambda req: False}, "standing_rules"),
        ({"profile_boundaries": {"allow_remote": False}}, "egress"),
        ({"ledger": None}, "D16"),
        ({"ledger": SqliteUsageLedger(tmp_path / "paid.sqlite", budget_usd=5.0)}, "D16"),
        ({"hosted_cli": None}, "no_cli"),
    ):
        sent = []
        base = {"hosted_cli": lambda t: sent.append(t) or "x", "ledger": _ledger(tmp_path, "l2.sqlite"),
                "standing_rules": lambda req: True}
        with pytest.raises(PermissionError, match=reason):
            DirectRouter(**{**base, **kwargs}).route("plan", payload_class="P2", hosted_approved=True)
        assert sent == []


def test_locked_sqlite_ledger_fails_closed(tmp_path):
    led = _ledger(tmp_path)
    holder = sqlite3.connect(str(tmp_path / "ledger.sqlite"), timeout=0)
    holder.execute("BEGIN EXCLUSIVE")
    sent = []
    try:
        r = DirectRouter(hosted_cli=lambda t: sent.append(t) or "x", ledger=led, standing_rules=lambda req: True)
        with pytest.raises(PermissionError, match="LedgerUnavailableError"):
            r.route("plan", payload_class="P2", hosted_approved=True)
    finally:
        holder.rollback()
        holder.close()
    assert sent == [] and r.why_log[-1]["mode"] == "declined"


def test_below_confidence_declines_with_three_options_and_no_call():
    transport, calls = _transport(_forbidden)
    seen = []
    r = make_router(transport=transport, confidence_threshold=0.7, on_why=seen.append)
    out = r.route("do something vague", confidence=0.4)
    assert out["mode"] == "declined" and out["options"] == ["think hosted", "teach me", "skip"]
    assert out["result"] is None and out["model_calls"] == 0 and calls == []
    assert seen and seen[-1]["mode"] == "declined" and seen[-1]["reason"] == "below_confidence"


def test_why_record_fields_and_last_why_spoken():
    r = DirectRouter(transport=_transport(lambda req, n: httpx.Response(200, json=_reply()))[0])
    assert r.last_why_spoken() == "I haven't routed anything yet."
    r.route("hello", payload_class="P1", confidence=0.95, action_id="a-9")
    rec = r.why_log[-1]
    assert set(rec) >= {"action_id", "target", "mode", "cost_usd", "confidence", "payload_class", "destination", "why_line"}
    assert rec["action_id"] == "a-9" and rec["mode"] == "local-model" and rec["payload_class"] == "P1"
    spoken = r.last_why_spoken()
    assert spoken == rec["why_line"] and 1 <= spoken.count(".") + spoken.count(";") <= 3 and "\n" not in spoken


def test_stdlib_fallback_when_httpx_and_tenacity_absent(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def no_wheels(name, *a, **k):
        if name in ("httpx", "tenacity"):
            raise ImportError(name)
        return real_import(name, *a, **k)

    attempts = []

    class FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b'{"choices": [{"message": {"content": "stdlib ok"}}]}'

    class FakeOpener:
        def open(self, req, timeout):
            attempts.append(req.full_url)
            if len(attempts) == 1:
                raise ConnectionRefusedError("not up yet")
            return FakeResp()

    monkeypatch.setattr(builtins, "__import__", no_wheels)
    monkeypatch.setattr(router_mod.urllib.request, "build_opener", lambda *h: FakeOpener())
    out = DirectRouter().route("hi")
    assert out["result"] == "stdlib ok" and attempts == ["http://127.0.0.1:8080/v1/chat/completions"] * 2


def test_zero_litellm_imports_across_runtime_surfaces():
    sc = ROOT / "scaffold"
    files = [p for d in sorted(sc.glob("v4_*")) if d.is_dir() for p in d.rglob("*.py")]
    for d in ("stage6", "coordinator", "harmonia", "voice"):
        files += list((sc / d).rglob("*.py"))
    files += [sc / "gateway" / "g1_live_llm.py", sc / "gateway" / "launch_gateway.py"]
    assert len(files) > 20
    offenders = []
    for f in files:
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"), filename=str(f))):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            elif isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) in (
                    "import_module", "__import__") and node.args and isinstance(node.args[0], ast.Constant):
                names = [str(node.args[0].value)]
            offenders += [f"{f.relative_to(ROOT)}:{n}" for n in names if n.split(".")[0].lower() == "litellm"]
    assert offenders == []


def test_hosted_cli_error_leaves_valid_last_why_spoken(tmp_path):
    from scaffold.v4_governance.sqlite_ledger import SqliteUsageLedger

    led = SqliteUsageLedger(tmp_path / "led.sqlite", budget_usd=0.0)

    def _boom(_text: str) -> str:
        raise RuntimeError("cli down")

    r = DirectRouter(hosted_cli=_boom, ledger=led, standing_rules=lambda _req: True)
    with pytest.raises(RuntimeError, match="cli down"):
        r.route("help", payload_class="P1", hosted_approved=True)
    spoken = r.last_why_spoken()
    assert "RuntimeError" in spoken and "released" in spoken


def test_mixed_case_never_egress_and_failed_local_model_calls_and_boundary_override():
    for bad in ("Speech", " sensor-derived "):
        r = DirectRouter()
        with pytest.raises(PermissionError, match="never_egress"):
            r.route("hi", payload_class=bad, hosted_approved=True)
        assert "never leaves" in r.last_why_spoken()

    def _fail(_req):
        import httpx
        raise httpx.ConnectError("refused")

    import httpx
    r_local = DirectRouter(transport=httpx.MockTransport(_fail))
    out = r_local.route("hello")
    assert out["mode"] == "declined" and r_local.model_calls == 0

    called = []
    r_pb = DirectRouter(hosted_cli=lambda t: called.append(t) or "ok", standing_rules=lambda _req: True,
                        profile_boundaries={"data_class_max": "P1"})
    with pytest.raises(PermissionError, match="egress:denied"):
        r_pb.route("secret", payload_class="P1", hosted_approved=True,
                   profile_boundaries={"data_class_max": "P0"})
    assert called == [] and r_pb.profile_boundaries == {"data_class_max": "P1"}


def test_shadow_artifact_passive_non_interference_and_failure_isolation():
    from scaffold.learning.learned_router import train_and_evaluate_logo
    from scaffold.learning.router_dataset import build_calibration_fixture

    artifact, _ = train_and_evaluate_logo(build_calibration_fixture(seed=42), force_pure_python=True)
    transport_plain, _ = _transport(lambda req, n: httpx.Response(200, json=_reply("local ok")))
    transport_shadow, _ = _transport(lambda req, n: httpx.Response(200, json=_reply("local ok")))
    skills = {"clock": lambda t: "12:00" if "time" in t else None}

    r_plain = DirectRouter(transport=transport_plain, skills=skills)
    r_shadow = DirectRouter(transport=transport_shadow, skills=skills, shadow_artifact=artifact)

    for idx, (text, conf) in enumerate([
        ("what time is it", 1.0),
        ("summarize key themes and explain schedule draft notes", 0.9),
        ("maybe do something unclear somehow idk", 0.2),
    ]):
        aid = f"shadow-{idx}"
        out_plain = r_plain.route(text, confidence=conf, action_id=aid)
        out_shadow = r_shadow.route(text, confidence=conf, action_id=aid)
        assert out_shadow == out_plain

    assert len(r_shadow.shadow_log) == 3
    for entry in r_shadow.shadow_log:
        assert set(entry) == {
            "action_id",
            "text_sha256",
            "shadow_label",
            "shadow_confidence",
            "deterministic_mode",
            "disagreed",
        }
        assert len(entry["text_sha256"]) == 64
        assert isinstance(entry["disagreed"], bool)

    # A broken shadow artifact must NEVER raise or alter deterministic routing.
    r_shadow.set_shadow_artifact(object())
    out_broken = r_shadow.route("what time is it", action_id="shadow-broken")
    assert out_broken["mode"] == "zero-model" and out_broken["result"] == "12:00"
    assert len(r_shadow.shadow_log) == 3


def test_b11_user_overrides_undo_and_m3_actor_enforcement():
    transport, calls = _transport(lambda req, n: httpx.Response(200, json=_reply("override local")))
    skills = {
        "first_skill": lambda t: "first-out" if "ping" in t else None,
        "second_skill": lambda t: "second-out" if "ping" in t else None,
    }
    r = DirectRouter(transport=transport, skills=skills, user_overrides={"  Drop Me  ": "decline"})
    assert r.list_user_overrides() == {"drop me": "decline"}

    # Decline override beats skills and local model, returning B12 decline with override_applied=True.
    declined = r.route("drop me ping", confidence=1.0)
    assert declined["mode"] == "declined" and declined["override_applied"] is True
    assert declined["options"] == list(DECLINE_OPTIONS) and calls == []

    # Matching registered skill override runs that specific skill first with override_applied=True.
    r.set_user_override("ping", "second_skill", reason="prefer_second", actor="user")
    chosen = r.route("ping check", confidence=0.1)
    assert chosen["mode"] == "zero-model" and chosen["target"] == "second_skill"
    assert chosen["result"] == "second-out" and chosen["override_applied"] is True

    # Tier-0 skill wins over local-model override when the prompt matches a registered Tier-0 skill.
    r.set_user_override("ping", "local-model", reason="force_local", actor="user")
    skill_wins = r.route("ping check", confidence=0.1)
    assert skill_wins["mode"] == "zero-model" and skill_wins["target"] == "first_skill"
    assert calls == []

    # Undo restores previous override ("second_skill"), then second undo removes "ping" override.
    u1 = r.undo_user_override(actor="user")
    assert u1["undone"] is True and u1["key"] == "ping" and u1["restored_mode"] == "second_skill"
    assert r.route("ping check")["target"] == "second_skill"
    u2 = r.undo_user_override(actor="user")
    assert u2["undone"] is True and u2["restored_mode"] is None
    assert r.route("ping check")["target"] == "first_skill"

    # M3: non-user actors are refused for both set and undo.
    for bad_actor in ("hive", "learned_router", "system", ""):
        with pytest.raises(PermissionError, match="M3"):
            r.set_user_override("ping", "decline", actor=bad_actor)
        with pytest.raises(PermissionError, match="M3"):
            r.undo_user_override(actor=bad_actor)


def test_b11_override_word_boundary_local_model_confidence_and_shadow_cap():
    from scaffold.learning.learned_router import train_and_evaluate_logo
    from scaffold.learning.router_dataset import build_calibration_fixture

    artifact, _ = train_and_evaluate_logo(build_calibration_fixture(seed=42), force_pure_python=True)
    transport, calls = _transport(lambda req, n: httpx.Response(200, json=_reply("override ok")))
    r = DirectRouter(transport=transport, skills={}, shadow_artifact=artifact)

    # Word-boundary matching: override "2" must not match "12".
    r.set_user_override("2", "decline", actor="user")
    assert r.route("chapter 12 overview", confidence=0.9)["mode"] == "local-model"
    assert r.route("step 2 now", confidence=0.9)["mode"] == "declined"

    # Non-skill local-model override respects confidence bar.
    r.set_user_override("draft memo", "local-model", actor="user")
    low = r.route("draft memo soon", confidence=0.1)
    assert low["mode"] == "declined"
    calls_before = len(calls)
    high = r.route("draft memo soon", confidence=0.9)
    assert high["mode"] == "local-model" and high["override_applied"] is True and len(calls) == calls_before + 1

    # Shadow log is bounded at 500 entries.
    for i in range(510):
        r.route("chapter 12 overview", confidence=0.9, action_id=f"cap-{i}")
    assert len(r.shadow_log) == 500
    assert r.shadow_log[-1]["action_id"] == "cap-509"


def test_schema_constrained_output_valid_repair_and_decline():
    import json

    schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["action", "count"],
        "properties": {"action": {"type": "string"}, "count": {"type": "integer"}},
    }

    # 1. Valid structured output passes on first call.
    t_ok, calls_ok = _transport(lambda req, n: httpx.Response(200, json=_reply('{"action":"trim","count":2}')))
    r_ok = DirectRouter(transport=t_ok)
    out_ok = r_ok.route("trim two clips", response_schema=schema, schema_name="clip_op")
    sent_body = json.loads(calls_ok[0].content)
    assert out_ok["mode"] == "local-model" and json.loads(out_ok["result"]) == {"action": "trim", "count": 2}
    assert out_ok["model_calls"] == 1 and r_ok.model_calls == 1
    assert sent_body["max_tokens"] == 768
    assert sent_body["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "clip_op", "strict": True, "schema": schema},
    }

    # 2. Malformed JSON -> exactly 1 repair call succeeds (model_calls == 2).
    t_rep, calls_rep = _transport(
        lambda req, n: httpx.Response(200, json=_reply("not json" if n == 1 else '{"action":"ok","count":1}'))
    )
    r_rep = DirectRouter(transport=t_rep)
    out_rep = r_rep.route("do op", response_schema=schema)
    assert out_rep["mode"] == "local-model" and json.loads(out_rep["result"]) == {"action": "ok", "count": 1}
    assert len(calls_rep) == 2 and out_rep["model_calls"] == 2 and r_rep.model_calls == 2

    # 3. Two failures -> decline cleanly with no extra stacked retries (model_calls == 2).
    t_bad, calls_bad = _transport(lambda req, n: httpx.Response(200, json=_reply('{"action":"bad"}')))
    r_bad = DirectRouter(transport=t_bad)
    out_bad = r_bad.route("do op", response_schema=schema)
    assert out_bad["mode"] == "declined" and out_bad["reason"] == "schema_validation_failed"
    assert len(calls_bad) == 2 and out_bad["model_calls"] == 2 and r_bad.model_calls == 2

    # 4. NaN constant is rejected strictly and repaired/declined.
    t_nan, calls_nan = _transport(lambda req, n: httpx.Response(200, json=_reply('{"action":"bad","count":NaN}')))
    out_nan = DirectRouter(transport=t_nan).route("do op", response_schema=schema)
    assert out_nan["mode"] == "declined" and len(calls_nan) == 2


def test_token_limits_and_caller_schema_beats_request_extra():
    import contextlib
    import json

    schema = {"type": "object", "required": ["ok"], "properties": {"ok": {"type": "boolean"}}}
    seen = []

    def handler(req, n):
        seen.append(json.loads(req.content))
        return httpx.Response(200, json=_reply('{"ok": true}'))

    t, _ = _transport(handler)
    r = DirectRouter(
        transport=t,
        resolve_local=lambda: contextlib.nullcontext({
            "endpoint": "http://127.0.0.1:8080/v1",
            "model": "local-second",
            "request_extra": {
                "max_tokens": 4096,
                "response_format": {"type": "text"},
                "temperature": 0,
            },
        }),
    )
    out = r.route("check", response_schema=schema)
    assert out["mode"] == "local-model"
    assert seen[0]["max_tokens"] == 768
    assert seen[0]["temperature"] == 0
    assert seen[0]["response_format"]["type"] == "json_schema"
    assert seen[0]["response_format"]["json_schema"]["schema"] == schema

    # No response_schema leaves request body unchanged apart from token limits.
    seen.clear()
    r2 = DirectRouter(transport=_transport(handler)[0])
    r2.route("plain question")
    assert seen[0] == {"model": "local-second", "messages": [{"role": "user", "content": "plain question"}], "max_tokens": 768}

    # Input > 2048 estimated tokens is refused without calling the endpoint.
    t_forbid, calls_forbid = _transport(_forbidden)
    long_text = "x" * 7000
    out_long = DirectRouter(transport=t_forbid).route(long_text)
    assert out_long["mode"] == "declined" and out_long["reason"] == "input_token_limit_exceeded"
    assert calls_forbid == []


def test_repair_checks_input_limit_holds_lease_counts_failed_post_and_is_thread_safe():
    import contextlib
    import threading

    schema = {"type": "object", "required": ["ok"], "properties": {"ok": {"type": "boolean"}}}

    # 1. 2047-token prompt whose first reply fails schema must NOT send >2048-token repair prompt.
    t_lim, calls_lim = _transport(lambda req, n: httpx.Response(200, json=_reply("not json")))
    r_lim = DirectRouter(transport=t_lim)
    near_limit = "x" * (2046 * 3)  # len//3 + 1 == 2047
    out_lim = r_lim.route(near_limit, response_schema=schema)
    assert out_lim["mode"] == "declined" and out_lim["reason"] == "input_token_limit_exceeded"
    assert len(calls_lim) == 1 and out_lim["model_calls"] == 1

    # 2. Repair call executes while resolve_local() lease is STILL held.
    lease_active = [False]
    lease_states = []

    @contextlib.contextmanager
    def tracked_lease():
        lease_active[0] = True
        try:
            yield {"endpoint": "http://127.0.0.1:8080/v1", "model": "local-second"}
        finally:
            lease_active[0] = False

    def lease_handler(req, n):
        lease_states.append(lease_active[0])
        return httpx.Response(200, json=_reply("bad" if n == 1 else '{"ok": true}'))

    t_lease, _ = _transport(lease_handler)
    r_lease = DirectRouter(transport=t_lease, resolve_local=tracked_lease)
    out_lease = r_lease.route("check", response_schema=schema)
    assert out_lease["mode"] == "local-model" and lease_states == [True, True] and lease_active[0] is False

    # 3. Failed repair HTTP post is still counted in declined model_calls and router.model_calls.
    def fail_repair(req, n):
        if n == 1:
            return httpx.Response(200, json=_reply("bad"))
        return httpx.Response(500)

    t_fail, calls_fail = _transport(fail_repair)
    r_fail = DirectRouter(transport=t_fail)
    out_fail = r_fail.route("check", response_schema=schema)
    assert out_fail["mode"] == "declined" and len(calls_fail) == 2
    assert out_fail["model_calls"] == 2 and r_fail.model_calls == 2

    # 4. Concurrent route() calls report accurate per-request model_calls == 1.
    barrier = threading.Barrier(2, timeout=5)

    def conc_handler(req, n):
        barrier.wait()
        return httpx.Response(200, json=_reply("ok"))

    t_conc, _ = _transport(conc_handler)
    r_conc = DirectRouter(transport=t_conc)
    results = []
    threads = [threading.Thread(target=lambda: results.append(r_conc.route("hi"))) for _ in range(2)]
    for th in threads:
        th.start()
    for th in threads:
        th.join(5)
    assert len(results) == 2
    assert [res["model_calls"] for res in results] == [1, 1]
    assert r_conc.model_calls == 2

    # 5. P0 schema failure logs only the exception type in schema_error (never quotes model text).
    p0_secret = "HIV_RESULT_JANE_ROE_SECRET"
    t_p0, _ = _transport(lambda req, n: httpx.Response(200, json=_reply(f'{{"ok": "{p0_secret}"}}')))
    r_p0 = DirectRouter(transport=t_p0)
    out_p0 = r_p0.route("check", payload_class="P0", response_schema=schema)
    assert out_p0["mode"] == "declined"
    assert out_p0["schema_error"] == "ValidationError"
    assert p0_secret not in str(out_p0)


def test_transient_retry_blocks_third_schema_repair_and_conservative_token_counter():
    schema = {"type": "object", "required": ["ok"], "properties": {"ok": {"type": "boolean"}}}

    # 1. Transient 503 on call 1 + bad JSON on retry (call 2) must NOT stack a 3rd schema-repair call.
    def _503_then_bad(req, n):
        if n == 1:
            return httpx.Response(503)
        return httpx.Response(200, json=_reply("not-json"))

    t_stack, calls_stack = _transport(_503_then_bad)
    r_stack = DirectRouter(transport=t_stack)
    out_stack = r_stack.route("do op", response_schema=schema)
    assert out_stack["mode"] == "declined" and out_stack["reason"] == "schema_validation_failed"
    assert len(calls_stack) == 2 and out_stack["model_calls"] == 2 and r_stack.model_calls == 2

    # 2. Dense symbol string exceeds 2048 tokens under conservative token estimate (no network call).
    t_sym, calls_sym = _transport(_forbidden)
    out_sym = DirectRouter(transport=t_sym).route("{}" * 1500)
    assert out_sym["mode"] == "declined" and out_sym["reason"] == "input_token_limit_exceeded"
    assert calls_sym == []

    # 3. Custom token_counter hook is enforced.
    t_cnt, calls_cnt = _transport(_forbidden)
    out_cnt = DirectRouter(transport=t_cnt, token_counter=lambda _t: 2500).route("short")
    assert out_cnt["mode"] == "declined" and out_cnt["reason"] == "input_token_limit_exceeded"
    assert calls_cnt == []

    # 4. Token counter raising on schema-repair prompt declines gracefully and preserves model_calls.
    def _bad_json_once(req, n):
        return httpx.Response(200, json=_reply("not-json"))

    def _raise_on_repair(prompt: str) -> int:
        if "previous reply failed JSON schema validation" in prompt:
            raise ValueError("bad tokenizer")
        return 10

    t_err, calls_err = _transport(_bad_json_once)
    r_err = DirectRouter(transport=t_err, token_counter=_raise_on_repair)
    out_err = r_err.route("do op", response_schema=schema)
    assert out_err["mode"] == "declined" and out_err["reason"] == "schema_validation_failed"
    assert len(calls_err) == 1 and out_err["model_calls"] == 1 and r_err.model_calls == 1
