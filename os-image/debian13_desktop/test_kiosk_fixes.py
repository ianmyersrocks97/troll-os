"""Regression tests for the six H1a review findings. Each test fails without its fix."""
from __future__ import annotations

import importlib.util
import json
import re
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
    # The adapter is only ever an isolated-world script. The single main-world script is the proof image's "no WebGL"
    # one: it lives inside the gate-socket op (test overlay only), carries no capability and is not the adapter.
    assert src.count("UserScript.new(") == 1 and src.index("UserScript.new(") > src.index('if op == "webgl":')
    assert "NO_WEBGL_JS" in src.split("UserScript.new(")[1][:80]
    assert "kiosk bridge refused" in src


def test_i2_routes_are_canonical_literal_get_and_shape_matched():
    authorize_coord("GET", "/api/health", None)
    authorize_coord("GET", "/api/tasks/t1", None)
    authorize_coord("GET", "/api/v4/slots/world", None)
    authorize_coord("GET", "/api/v4/slots/world?pack=p1", None)
    authorize_coord("GET", "/api/f17/teach/courses/c0", None)
    authorize_coord("GET", "/api/memory/search?q=a&project_id=default&limit=10", None)
    authorize_coord("GET", "/api/v4/mesh/lan-policy", None)
    authorize_coord("GET", "/api/v4/mesh/companion-preview?form=watch&battery_pct=80", None)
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
        ("GET", "/api/v4/mesh/companion-preview?evil=1"),
        ("POST", "/api/v4/mesh/offload/advise"),
    ]
    for method, path in refused:
        with pytest.raises(ProtocolError) as err:
            authorize_coord(method, path, None)
        assert err.value.code in ("forbidden_method", "effects_refused", "malformed")


def test_show_it_pages_read_and_nothing_more():
    for path in ("/api/show/scout", "/api/self-tune/status", "/api/show/work-map?project=p-1&changed=t-2"):
        authorize_coord("GET", path, None)
    # What the pages really ask for, read from their own source: every read is open, and only reads are.
    client = (LIBEXEC.parents[5] / "scaffold/interface/genesis/coordinator-client.mjs").read_text("utf-8")
    panels = (LIBEXEC.parents[5] / "scaffold/interface/genesis/show-it-panels.mjs").read_text("utf-8")
    asked = {n for n in re.findall(r"\b(showScout|showStages|showWorkMap|selfTuneStatus)\(", panels)}
    assert asked == {"showScout", "showWorkMap", "selfTuneStatus"} and "'/api/self-tune/status'" in client
    for method, path in (("POST", "/api/self-tune/undo"), ("POST", "/api/self-tune/pause"), ("POST", "/api/self-tune/status"),
                         ("GET", "/api/self-tune/undo"), ("GET", "/api/self-tune"), ("GET", "/api/self-tune/status/x"),
                         ("GET", "/api/self-tune/status?all=1"), ("GET", "/api/show"), ("GET", "/api/show/stages"),
                         ("GET", "/api/show/scout?project=p"), ("GET", "/api/show/scout/x"), ("GET", "/api/show/secret"),
                         ("GET", "/api/show/work-map?project=p&token=x")):
        with pytest.raises(ProtocolError):
            authorize_coord(method, path, None)


def test_catalog_picker_only_accepts_the_four_fixed_read_pages():
    for offset in (0, 200, 400, 600):
        page = f"/api/factory/catalog?offset={offset}&limit=200"
        authorize_coord("GET", page, None)
        for method, path in [
            ("POST", page),
            ("GET", page + "&limit=100"),
            ("GET", page.replace("limit=200", "limit=620")),
            ("GET", page.replace("/catalog?", "/catalog/more?")),
            ("GET", page.replace("offset=", "offset=-")),
            ("GET", page.replace("offset=", "other=")),
            ("GET", page.replace("offset=", "offset=1")),
            ("GET", page.replace("offset=", "offset=%30")),
            ("GET", page + "&q=anything"),
        ]:
            with pytest.raises(ProtocolError):
                authorize_coord(method, path, None)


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


def test_h1a_page_scripts_fit_the_gate_socket_eval_limit_and_use_no_fetch():
    g = _load_gates()
    sources = [g.HELPER, g.LOOP % 210, g.OFFLINE_PROBE, g.PLACE_PROBE, g.ROOM_PROBE,
               "(function(){var g=window.__hgGate;g.sf=null;g.csp=[];var f=document.createElement('iframe');f.id='hg-sf';"
               "f.srcdoc=%s;document.body.appendChild(f);return 'created'})()" % json.dumps(g.SUBFRAME_DOC)]
    for src in sources:
        assert len(src) <= 4096  # kiosk gate socket refuses eval sources over 4096 chars
        assert "fetch(" not in src and "XMLHttpRequest" not in src
    import re
    flat = (HERE.parent.parent / "scaffold/interface/genesis/HexGenieOS.html").read_text("utf-8")
    assert "frame-src 'none'" in flat
    # the kiosk page is the Home Room build: the very same CSP meta (checked on the pinned build when present)
    room = HERE.parent.parent / "scaffold/interface/genesis/Pantheon.local.html"
    if room.exists():
        csp = lambda t: re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)"', t).group(1)  # noqa: E731
        assert csp(room.read_text("utf-8")) == csp(flat)


def test_h1a_native_proof_keyboard_can_type_every_fixed_input():
    g = _load_gates()
    for text in (g.NOTE, g.ROSE, g.PLATE):
        for char in text:
            key = {" ": "space", ".": "period", ":": "colon"}.get(char, char)
            assert key in g.EVDEV and g.chord_plan([key])
    assert len(g.EVDEV) == len(set(g.EVDEV.values()))
    assert g.EVDEV["0"] == 11 and g.EVDEV["8"] == 9


def test_h1a_sculta_plate_needs_a_complete_bin_chunk_with_bounded_finite_vertices():
    import struct

    valid = _load_gates().sculta_plate_valid
    xyz = struct.pack("<ffffff", -.06, -.004, -.04, .06, .004, .04) * 51
    doc = {"buffers": [{"byteLength": len(xyz) + 8}],
           "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
           "accessors": [{"componentType": 5126, "type": "VEC3", "count": 102, "bufferView": 0}],
           "bufferViews": [{"buffer": 0, "byteLength": len(xyz)}]}

    def make(payload=xyz + bytes(8), tag=b"BIN\0", declared=len(xyz) + 8):
        meta = json.dumps(doc).encode()
        meta += b" " * (-len(meta) % 4)
        return (struct.pack("<4sIII4s", b"glTF", 2, 28 + len(meta) + len(payload), len(meta), b"JSON")
                + meta + struct.pack("<I4s", declared, tag) + payload)

    assert valid(make())
    assert not valid(make()[:-1])
    assert not valid(make(payload=xyz))  # The header size tracks the truncation. The BIN length does not.
    assert not valid(make(payload=xyz, declared=len(xyz)))  # The buffer declaration no longer fits.
    assert not valid(make(declared=12))
    assert not valid(make(tag=b"JUNK"))
    assert not valid(make(payload=xyz[:48] + struct.pack("<f", float("nan")) + xyz[52:] + bytes(8)))
    doc["bufferViews"][0]["byteLength"] -= 12
    assert not valid(make())


def test_h1a_gate_set_and_order_match_the_plan_row():
    g = _load_gates()
    assert g.GATES.index("renderer_wedge") < g.GATES.index("stop_latch") < g.GATES.index("escape_home")
    assert set(g.GATES) == set(g.HANDLERS) and len(g.GATES) == 22 and len(g.H1A_ROWS) == 13
    # the 13 H1a rows keep their order; the room gates that read the load-time console run before the subframe
    # gate (its iframes violate the CSP on purpose), the recovery, Home and flat-fallback gates run after the H1a rows
    assert tuple(g.GATES[4:17]) == tuple(g.H1A_ROWS) and g.GATES[17:21] == g.ROOM_AFTER == ("room_recovery", "room_home", "room_load_fallback", "room_crash_fallback")
    assert g.GATES[21:] == ("native_intent",)
    assert g.GATES.index("room_csp") < g.GATES.index("subframe") and g.GATES[:4] == g.ROOM_BEFORE
    assert g.COMMITTED_URI == COMMITTED_URI == "file:///usr/lib/hexgenie/interface/genesis/HomeRoom.html"


def test_h1a_p95_is_nearest_rank_and_needs_200_clean_samples():
    g = _load_gates()
    assert g.percentile(list(range(1, 101)), 0.95) == 95
    assert g.percentile([], 0.95) is None
    ok, m = g.p95_verdict([10.0] * 200, 0)
    assert ok and m["n"] == 200 and m["p95_ms"] == 10.0 and "NOT in the number" in m["excluded"]
    assert g.p95_verdict([10.0] * 199, 0)[0] is False          # too few samples
    assert g.p95_verdict([10.0] * 200, 1)[0] is False          # a failed request
    assert g.p95_verdict([10.0] * 180 + [80.0] * 20, 0)[0] is False   # slow tail: p95 = 80 ms
    assert g.p95_verdict([10.0] * 191 + [80.0] * 9, 0)[0] is True     # 4.5% slow: p95 still fast


def test_h1a_subframe_verdict_blocked_or_unreachable_passes_reachable_fails():
    g = _load_gates()
    assert g.subframe_verdict({"srcdoc_ran": False, "csp_blocked": True})[0] is True
    assert g.subframe_verdict({"srcdoc_ran": False, "csp_blocked": False})[0] is False     # inconclusive is not a pass
    quiet = {"handler_visible": False, "attr": None, "own_reply": None, "top_reply": False}
    assert g.subframe_verdict({"srcdoc_ran": True, "srcdoc": quiet})[0] is True
    for leak in ({"handler_visible": True}, {"attr": "1"}, {"own_reply": "{}"}, {"top_reply": True}):
        assert g.subframe_verdict({"srcdoc_ran": True, "srcdoc": dict(quiet, **leak)})[0] is False


def test_h1a_wrong_document_verdict_needs_pinned_uri_same_generation_and_host_refusal():
    g = _load_gates()
    held = [{"url": "about:blank", "uri_after": URI, "generation_before": 3, "generation_after": 3}]
    live = {"live": True, "uri": URI}
    assert g.wrong_document_verdict(held, live, True, "wrong_document") is True
    assert g.wrong_document_verdict([], live, True, "wrong_document") is False
    assert g.wrong_document_verdict([dict(held[0], uri_after="about:blank")], live, True, "wrong_document") is False
    assert g.wrong_document_verdict([dict(held[0], generation_after=4)], live, True, "wrong_document") is False
    assert g.wrong_document_verdict(held, {"live": False, "uri": URI}, True, "wrong_document") is False
    assert g.wrong_document_verdict(held, live, False, "stale_capability") is False


def test_h1a_wayland_virtual_keyboard_wire_format_and_chords():
    import struct
    g = _load_gates()
    assert g.wl_string("wl_seat") == struct.pack("<I", 8) + b"wl_seat\x00"
    assert len(g.wl_string("abc")) % 4 == 0 and g.wl_string("abc")[:4] == struct.pack("<I", 4)
    msg = g.wl_msg(5, 0, struct.pack("<II", 4, 6))
    events, rest = g.wl_events(msg + msg[:5])
    assert events == [(5, 0, struct.pack("<II", 4, 6))] and rest == msg[:5]
    glob = struct.pack("<I", 7) + g.wl_string("wl_seat") + struct.pack("<I", 7)
    assert g.wl_global(glob) == (7, "wl_seat", 7)
    plan = g.chord_plan(["super", "esc"])
    assert [(c, s) for _t, c, s in plan] == [(125, 1), (1, 1), (1, 0), (125, 0)]
    assert [t for t, _c, _s in plan] == sorted(t for t, _c, _s in plan)
    assert g.chord_plan(["stop"]) == [(0, 128, 1), (68, 128, 0)]
    # every key the sway bindings and the page need exists in the keymap, with the right keysym and Mod4
    km = g.KEYMAP
    for sym in ("Escape", "XF86Stop", "Super_L", " z ", "F2"):
        assert sym in km
    assert "modifier_map Mod4 { <LWIN> }" in km and "<STOP> = 136" in km and "<LWIN> = 133" in km and "<ESC> = 9" in km
    sway = (HERE / "rootfs_overlay/etc/hexgenie/sway/config").read_text("utf-8")
    assert "$mod+Escape exec /usr/libexec/hexgenie/hardware-stop.sh" in sway and "XF86Stop exec" in sway and "$mod+z exec" in sway


def test_renderer_health_always_requests_read_only_status(monkeypatch):
    from types import SimpleNamespace
    import kiosk_host

    seen = []

    class Wire:
        def __init__(self, path):
            assert path == "test.sock"

        def request(self, method, path, *, body, headers):
            assert method == "GET" and body is None
            seen.append((path, headers))

        def getresponse(self):
            return SimpleNamespace(status=200, read=lambda: b'{"ok":true}')

        def close(self):
            pass

    monkeypatch.setattr(kiosk_host, "UnixHTTPConnection", Wire)
    client = kiosk_host.CoordinatorNative(SimpleNamespace(uds="test.sock", current=lambda: "test-token"))
    for path in ("/api/health", "/api/snapshot"):
        assert client.request("GET", path) == {"ok": True}
    assert seen[0][1]["X-HG-Read-Only-Kiosk"] == "1"
    assert all("X-HG-Stop-Status" not in headers for _, headers in seen)
    assert "X-HG-Read-Only-Kiosk" not in seen[1][1]


def test_zero_collected_guard_is_this_file():
    assert Path(__file__).name == "test_kiosk_fixes.py"
