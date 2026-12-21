"""H1a protocol tests. No gi/WebKit, no KVM. Positive, negative, malformed, fault."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
LIBEXEC = HERE / "rootfs_overlay" / "usr" / "libexec" / "hexgenie"
sys.path.insert(0, str(LIBEXEC))

from kiosk_contract import COMMITTED_URI, RESYNC_STEPS, STAGEBEAT_EVENT  # noqa: E402
from kiosk_host import MemoryCoordinator, dispatch_coord, dispatch_sway  # noqa: E402
from kiosk_protocol import (  # noqa: E402
    DocumentSession,
    ProtocolError,
    TokenStore,
    accept_reply,
    authorize_coord,
    authorize_sway,
    call_with_token_refresh,
    make_reply,
    make_stagebeat_event,
    navigation_allowed,
    parse_coord_request,
    parse_stagebeat_event,
    resync,
)

URI = COMMITTED_URI


def _session():
    s = DocumentSession(URI)
    cap = s.mint(URI, top_frame=True)
    return s, cap


def _req(cap, **extra):
    msg = {"v": 1, "id": "r1", "cap": cap, "method": "GET", "path": "/api/health", "body": None}
    msg.update(extra)
    return msg


def test_exact_uri_allows_committed_page_only():
    assert navigation_allowed(URI, URI) is True
    assert navigation_allowed(URI + "?x=1", URI) is False
    assert navigation_allowed(URI + "/extra", URI) is False
    assert navigation_allowed("about:blank", URI) is False
    assert navigation_allowed("file:///usr/lib/hexgenie/interface/genesis/HexGenieOS.html.bak", URI) is False
    assert navigation_allowed(None, URI) is False


def test_capability_mint_revoke_and_stale_after_same_uri_reload():
    s, cap1 = _session()
    s.check(cap1, uri=URI, top_frame=True)
    s.revoke()
    with pytest.raises(ProtocolError) as stale:
        s.check(cap1, uri=URI, top_frame=True)
    assert stale.value.code == "stale_capability"
    cap2 = s.mint(URI, top_frame=True)
    assert cap2 != cap1
    with pytest.raises(ProtocolError) as old:
        s.check(cap1, uri=URI, top_frame=True)
    assert old.value.code == "stale_capability"
    s.check(cap2, uri=URI, top_frame=True)
    reply = make_reply("r1", cap1, ok=True, result={"ok": True})
    with pytest.raises(ProtocolError) as pre:
        accept_reply(reply, s, uri=URI)
    assert pre.value.code == "stale_capability"


def test_subframe_and_wrong_document_refused():
    s = DocumentSession(URI)
    with pytest.raises(ProtocolError) as sub:
        s.mint(URI, top_frame=False)
    assert sub.value.code == "subframe"
    s, cap = _session()
    with pytest.raises(ProtocolError) as wrong:
        s.check(cap, uri="file:///tmp/other.html", top_frame=True)
    assert wrong.value.code == "wrong_document"
    with pytest.raises(ProtocolError) as frame:
        s.check(cap, uri=URI, top_frame=False)
    assert frame.value.code == "subframe"
    with pytest.raises(ProtocolError) as mint_wrong:
        DocumentSession(URI).mint("about:blank", top_frame=True)
    assert mint_wrong.value.code == "wrong_document"


def test_closed_schema_rejects_malformed_and_extra_keys():
    s, cap = _session()
    parse_coord_request(_req(cap))
    with pytest.raises(ProtocolError) as extra:
        parse_coord_request({**_req(cap), "token": "leak"})
    assert extra.value.code == "malformed"
    with pytest.raises(ProtocolError):
        parse_coord_request("not-json{")
    with pytest.raises(ProtocolError):
        parse_coord_request({"v": 1, "id": "r1"})
    with pytest.raises(ProtocolError):
        parse_coord_request(_req(cap, v=2))


def test_forbidden_method_and_effects_route_refused():
    authorize_coord("GET", "/api/health", None)
    authorize_coord("GET", "/api/tasks/t1", None)
    with pytest.raises(ProtocolError) as post:
        authorize_coord("POST", "/api/tasks", {"goal": "x"})
    assert post.value.code == "effects_refused"
    with pytest.raises(ProtocolError) as stop:
        authorize_coord("POST", "/api/stop", {})
    assert stop.value.code == "effects_refused"
    with pytest.raises(ProtocolError) as patch:
        authorize_coord("PATCH", "/api/tasks/t1", {"status": "x"})
    assert patch.value.code == "effects_refused"
    with pytest.raises(ProtocolError) as unknown:
        authorize_coord("GET", "/api/secret", None)
    assert unknown.value.code == "forbidden_method"
    authorize_sway("get_tree")
    with pytest.raises(ProtocolError) as sway:
        authorize_sway("run_command")
    assert sway.value.code == "forbidden_method"


def test_dispatch_refuses_stale_forbidden_and_effects():
    s, cap = _session()
    coord = MemoryCoordinator()

    def coord_request(method, path, body):
        status, body_out = coord.request(method, path, body, coord.token)
        if status >= 400:
            raise ProtocolError("coordinator_error", str(status))
        return body_out

    ok = dispatch_coord(s, _req(cap), coord_request, uri=URI, top_frame=True)
    assert ok["ok"] is True and ok["result"]["ok"] is True

    s.revoke()
    stale = dispatch_coord(s, _req(cap), coord_request, uri=URI, top_frame=True)
    assert stale["ok"] is False and stale["error"] == "stale_capability"

    cap2 = s.mint(URI)
    forbidden = dispatch_coord(s, _req(cap2, path="/api/nope"), coord_request, uri=URI, top_frame=True)
    assert forbidden["ok"] is False and forbidden["error"] == "forbidden_method"
    effects = dispatch_coord(s, _req(cap2, method="POST", path="/api/stop", body={}), coord_request, uri=URI, top_frame=True)
    assert effects["ok"] is False and effects["error"] == "effects_refused"
    sub = dispatch_coord(s, _req(cap2), coord_request, uri=URI, top_frame=False)
    assert sub["ok"] is False and sub["error"] == "subframe"
    wrong = dispatch_coord(s, _req(cap2), coord_request, uri="file:///other.html", top_frame=True)
    assert wrong["ok"] is False and wrong["error"] == "wrong_document"

    sway_ok = dispatch_sway(s, {"v": 1, "id": "s1", "cap": cap2, "op": "get_version"}, lambda op: {"op": op}, uri=URI, top_frame=True)
    assert sway_ok["ok"] is True
    sway_bad = dispatch_sway(s, {"v": 1, "id": "s2", "cap": cap2, "op": "run_command"}, lambda op: {"op": op}, uri=URI, top_frame=True)
    assert sway_bad["ok"] is False and sway_bad["error"] == "forbidden_method"


def test_missing_or_stale_token_recovered_from_ready_file(tmp_path):
    ready = tmp_path / "coordinator.json"
    ready.write_text(json.dumps({"token": "tok-a", "uds": "/tmp/x.sock"}), encoding="utf-8")
    store = TokenStore(str(ready))
    coord = MemoryCoordinator()
    coord.token = "tok-a"

    def call(token):
        return coord.request("GET", "/api/health", None, token)

    assert call_with_token_refresh(store, call)["ok"] is True
    coord.rotate("tok-b")
    ready.write_text(json.dumps({"token": "tok-b", "uds": "/tmp/x.sock"}), encoding="utf-8")
    assert call_with_token_refresh(store, call)["ok"] is True
    assert store.token == "tok-b"

    store.token = None
    ready.write_text("{}", encoding="utf-8")
    with pytest.raises(ProtocolError) as missing:
        store.load()
    assert missing.value.code == "missing_token"
    ready.write_text(json.dumps({"token": "tok-b"}), encoding="utf-8")
    store.token = None
    assert call_with_token_refresh(store, call)["ok"] is True


def test_coordinator_restart_token_rotation_resync_keeps_task(tmp_path):
    ready = tmp_path / "coordinator.json"
    ready.write_text(json.dumps({"token": "tok-a"}), encoding="utf-8")
    store = TokenStore(str(ready))
    store.load()
    coord = MemoryCoordinator()
    coord.tasks.append({"id": "pre-1", "goal": "keep me"})
    order = []

    def fetch(path):
        order.append(path)
        status, body = coord.request("GET", path, None, store.current())
        if status == 401:
            store.refresh()
            status, body = coord.request("GET", path, None, store.current())
        assert status == 200
        return body

    first = resync(fetch)
    assert list(first["steps"]) == list(RESYNC_STEPS)
    assert order == ["/api/agui/snapshot", "/api/snapshot"]
    assert first["authenticated_task_state"]["tasks"][0]["id"] == "pre-1"
    assert first["agui_snapshot"]["type"] == "STATE_SNAPSHOT"

    coord.alive = False
    with pytest.raises(ProtocolError) as down:
        coord.request("GET", "/api/health", None, store.current())
    assert down.value.code == "disconnect"

    coord.restart("tok-c")
    ready.write_text(json.dumps({"token": "tok-c"}), encoding="utf-8")
    store.refresh()
    order.clear()
    again = resync(fetch)
    assert order == ["/api/agui/snapshot", "/api/snapshot"]
    ids = [t["id"] for t in again["authenticated_task_state"]["tasks"]]
    assert "pre-1" in ids
    assert again["agui_snapshot"]["type"] == "STATE_SNAPSHOT"
    assert again["agui_snapshot"] is not again["authenticated_task_state"]


def test_stagebeat_seq_lives_on_carrier_not_beat():
    ev = make_stagebeat_event(4, {"action": "STAGE_INTRO", "god_id": "loki"})
    assert ev["type"] == STAGEBEAT_EVENT and ev["seq"] == 4
    assert "seq" not in ev["beat"]
    parse_stagebeat_event(ev)
    with pytest.raises(ProtocolError):
        make_stagebeat_event(1, {"action": "STAGE_INTRO", "seq": 1})
    with pytest.raises(ProtocolError):
        parse_stagebeat_event({"type": STAGEBEAT_EVENT, "seq": 1, "beat": {"seq": 1}})


def test_kiosk_source_pins_exact_uri_and_reload_flag():
    src = (LIBEXEC / "hexgenie-kiosk.py").read_text(encoding="utf-8")
    assert "about:blank" not in src
    assert "startswith(URI)" not in src
    assert "navigation_allowed" in src
    assert "hgSway" in src or "SWAY_HANDLER" in src
    cfg = (HERE / "rootfs_overlay" / "etc" / "hexgenie" / "sway" / "config").read_text(encoding="utf-8")
    assert "$mod+z" in cfg and "kiosk-reload.sh" in cfg
    assert "hardware-stop.sh" in cfg
    proto = (LIBEXEC / "kiosk_protocol.py").read_text(encoding="utf-8")
    assert "import gi" not in proto and "WebKit2" not in proto
    assert "call_async_javascript_function" in src
    assert "json.dumps(payload" not in src


def test_zero_collected_guard_is_this_file():
    assert Path(__file__).name == "test_kiosk_bridge.py"
