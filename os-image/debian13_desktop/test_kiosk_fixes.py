"""Regression tests for the six H1a review findings. Each test fails without its fix."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
LIBEXEC = HERE / "rootfs_overlay" / "usr" / "libexec" / "hexgenie"
GUEST = HERE / "guest" / "h1a_kiosk_gates.py"
sys.path.insert(0, str(LIBEXEC))

from kiosk_contract import COMMITTED_URI, READ_GET_EXACT, READ_GET_QUERY, REPLY_JS_BODY  # noqa: E402
from kiosk_host import dispatch_coord, dispatch_sway  # noqa: E402
from kiosk_protocol import (  # noqa: E402
    DocumentSession,
    ProtocolError,
    authorize_coord,
    isolated_world_missing,
    parse_coord_request,
    parse_message,
    reply_call_spec,
)

URI = COMMITTED_URI


def _session():
    s = DocumentSession(URI)
    return s, s.mint(URI, top_frame=True)


def _req(cap, **extra):
    msg = {"v": 1, "id": "r1", "cap": cap, "method": "GET", "path": "/api/health", "body": None}
    msg.update(extra)
    return msg


def _load_gates():
    spec = importlib.util.spec_from_file_location("h1a_kiosk_gates", GUEST)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_b1_reply_script_body_is_constant_and_payload_stays_in_arguments():
    payloads = [
        {"v": 1, "id": "id-quote", "cap": "c", "ok": True, "result": {"q": 'quote " and \\ slash'}, "error": None},
        {"v": 1, "id": "id-script", "cap": "c", "ok": True, "result": "</script><script>alert(1)</script>", "error": None},
        {"v": 1, "id": "id-sep", "cap": "c", "ok": True, "result": "line\u2028sep\u2029", "error": None},
        {"v": 1, "id": "id-mega", "cap": "c", "ok": True, "result": "x" * (1024 * 1024), "error": None},
    ]
    bodies = []
    for payload in payloads:
        body, arguments = reply_call_spec(payload)
        bodies.append(body)
        assert body == REPLY_JS_BODY
        marker = json.dumps(payload["result"], ensure_ascii=True)
        if len(marker) < 200:
            assert marker not in body
        assert payload["id"] not in body
        assert "replyJson" in arguments
        decoded = json.loads(arguments["replyJson"])
        assert decoded["result"] == payload["result"]
        assert arguments["replyJson"] not in body
    assert len(set(bodies)) == 1
    src = (LIBEXEC / "hexgenie-kiosk.py").read_text(encoding="utf-8")
    assert "call_async_javascript_function" in src
    assert "json.dumps(payload" not in src
    assert "window.%s(%s)" not in src
    assert "evaluate_javascript" not in src
    assert "run_javascript_in_world" not in src


def test_b2_error_replies_echo_request_cap_not_live_session_cap():
    s, cap1 = _session()
    s.revoke()
    cap2 = s.mint(URI)
    assert cap2 != cap1

    def boom(method, path, body):
        raise AssertionError("stale request must not reach the coordinator")

    stale = dispatch_coord(s, _req(cap1, id="same"), boom, uri=URI, top_frame=True)
    assert stale["ok"] is False and stale["error"] == "stale_capability"
    assert stale["cap"] == cap1
    assert stale["cap"] != cap2
    live = dispatch_coord(s, _req(cap2, id="same"), lambda m, p, b: {"ok": True}, uri=URI, top_frame=True)
    assert live["ok"] is True and live["cap"] == cap2
    bad = dispatch_coord(s, "not-json{", boom, uri=URI, top_frame=True)
    assert bad["ok"] is False and bad["cap"] == ""
    sway = dispatch_sway(s, {"v": 1, "id": "s1", "cap": cap1, "op": "get_tree"}, lambda op: {}, uri=URI, top_frame=True)
    assert sway["ok"] is False and sway["cap"] == cap1


def test_i1_isolated_world_selection_fails_closed_with_fakes():
    class FullMgr:
        def register_script_message_handler_in_world(self, name, world):
            return None

    class FullScript:
        @staticmethod
        def new_for_world(*_a, **_k):
            return object()

    class FullView:
        def call_async_javascript_function(self, *_a, **_k):
            return None

    class DefaultMgr:
        def register_script_message_handler(self, name):
            return None

    class DefaultScript:
        @staticmethod
        def new(*_a, **_k):
            return object()

    class DefaultView:
        def run_javascript(self, *_a, **_k):
            return None

    assert isolated_world_missing(FullMgr(), FullScript, FullView()) == []
    missing = isolated_world_missing(DefaultMgr(), DefaultScript, DefaultView())
    assert "register_script_message_handler_in_world" in missing
    assert "UserScript.new_for_world" in missing
    assert "call_async_javascript_function" in missing
    src = (LIBEXEC / "hexgenie-kiosk.py").read_text(encoding="utf-8")
    assert "register_script_message_handler(" not in src.replace("register_script_message_handler_in_world", "")
    assert "UserScript.new(" not in src.replace("UserScript.new_for_world", "")
    assert "kiosk bridge refused" in src


def test_i2_routes_are_canonical_literal_get_and_shape_matched():
    authorize_coord("GET", "/api/health", None)
    authorize_coord("GET", "/api/tasks/t1", None)
    authorize_coord("GET", "/api/v4/slots/world", None)
    authorize_coord("GET", "/api/v4/slots/world?pack=p1", None)
    authorize_coord("GET", "/api/f17/teach/courses/c0", None)
    authorize_coord("GET", "/api/memory/search?q=a&project_id=default&limit=10", None)
    for path in READ_GET_EXACT:
        authorize_coord("GET", path, None)
        for key in READ_GET_QUERY.get(path, ()):
            authorize_coord("GET", path + "?" + key + "=1", None)
    refused = [
        ("GET", "/api/v4/slots/worldevil"),
        ("GET", "/api/tasks/%2e%2e/health"),
        ("GET", "/api/health/%2fsecret"),
        ("get", "/api/health"),
        ("GET", "/api/health/junk"),
        ("GET", "/api/health?x=1"),
        ("GET", "/api/tasks/t1/extra"),
        ("GET", "/api//health"),
        ("GET", "/api/health/../health"),
        ("GET", "/api/health\\x"),
        ("GET", "/api/tasks/"),
    ]
    for method, path in refused:
        with pytest.raises(ProtocolError) as err:
            authorize_coord(method, path, None)
        assert err.value.code in ("forbidden_method", "effects_refused", "malformed")


def test_i3_strict_version_bounds_and_dispatch_contains_exceptions():
    s, cap = _session()
    parse_coord_request(_req(cap))
    for bad_v in (True, 1.0, "1", 2):
        with pytest.raises(ProtocolError):
            parse_coord_request(_req(cap, v=bad_v))
    nested = _req(cap)
    cur = nested
    for _ in range(40):
        nxt = {"k": 1}
        cur["body"] = nxt
        cur = nxt
    with pytest.raises(ProtocolError):
        parse_message(json.dumps(nested))
    with pytest.raises(ProtocolError):
        parse_message('{"v":1,"id":"r1","cap":"%s","method":"GET","path":"/api/health","body":"\ud800"}' % cap)

    def sock_boom(method, path, body):
        raise OSError("socket down")

    sock = dispatch_coord(s, _req(cap), sock_boom, uri=URI, top_frame=True)
    assert sock["ok"] is False and sock["error"] in ("malformed", "disconnect")
    assert sock["cap"] == cap

    def bad_json(method, path, body):
        raise json.JSONDecodeError("bad", "x", 0)

    bad = dispatch_coord(s, _req(cap, id="j1"), bad_json, uri=URI, top_frame=True)
    assert bad["ok"] is False and bad["cap"] == cap
    sway = dispatch_sway(s, {"v": 1, "id": "s9", "cap": cap, "op": "get_tree"},
                         lambda op: (_ for _ in ()).throw(RuntimeError("ipc")), uri=URI, top_frame=True)
    assert sway["ok"] is False and sway["cap"] == cap
    src = (LIBEXEC / "hexgenie-kiosk.py").read_text(encoding="utf-8")
    assert "kiosk callback contained" in src


def test_i4_gate_aggregation_and_not_in_guest_detection(capsys):
    gates = _load_gates()
    assert gates.in_guest({
        "os": "linux", "hostname": "hexgenie", "html": True, "guest_marker": True, "run_hexgenie": True,
    }) is True
    assert gates.in_guest({
        "os": "win32", "hostname": "hexgenie", "html": True, "guest_marker": True,
    }) is False
    assert gates.in_guest({
        "os": "linux", "hostname": "workstation", "html": True, "guest_marker": True,
    }) is False
    summary = gates.aggregate([
        {"gate": "roundtrip", "status": "PASS"},
        {"gate": "p95", "status": "FAIL"},
        {"gate": "escape_home", "status": "NOT_RUN"},
    ])
    assert summary["pass"] == 1 and summary["fail"] == 1 and summary["not_run"] == 1
    assert summary["exit"] == 1 and summary["ok"] is False
    assert gates.in_guest() is False
    rc = gates.main(["all"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "NOT_RUN" in out
    assert "PASS" not in out
    assert out.count("NOT_RUN") >= len(gates.GATES)


def test_zero_collected_guard_is_this_file():
    assert Path(__file__).name == "test_kiosk_fixes.py"
