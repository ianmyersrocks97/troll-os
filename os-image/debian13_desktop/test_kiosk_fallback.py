"""The kiosk never shows a blank screen: Home Room cut off, load-failed or crash loop -> the labelled flat desk,
under the same exact-URI, per-document capability rules. The REAL hexgenie-kiosk.py build() against the fake
WebKit of test_kiosk_lifecycle; the real engine is proven by the KVM rows room_load_fallback / room_crash_fallback.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
LIBEXEC = HERE / "rootfs_overlay" / "usr" / "libexec" / "hexgenie"
sys.path.insert(0, str(LIBEXEC))

import kiosk_gate_ipc  # noqa: E402
import kiosk_lifecycle  # noqa: E402
import payload_packager  # noqa: E402
from kiosk_contract import BRIDGE_HANDLER, COMMITTED_URI, FALLBACK_URI, SCRIPT_WORLD  # noqa: E402
from test_kiosk_lifecycle import (FakeCoord, FakeGLib, FakeGtk, FakeWebKit2, TokenStore, _Enum, _kiosk_module,  # noqa: E402,F401
                                  rig)

ROOM = COMMITTED_URI
FLAT = FALLBACK_URI


class Error:
    def __init__(self, code, message="boom"):
        self.code, self.message = code, message


def decision(uri):
    class Request:
        def get_uri(self):
            return uri

    class Action:
        def get_request(self):
            return Request()

    class Decision:
        ignored = False

        def get_navigation_action(self):
            return Action()

        def ignore(self):
            self.ignored = True
    return Decision()


def allowed(view, uri):
    d = decision(uri)
    for cb in view.signals["decide-policy"]:
        cb(view, d, FakeWebKit2.PolicyDecisionType.NAVIGATION_ACTION)
    return not d.ignored


def load_failed(view, uri, code):
    return [cb(view, None, uri, Error(code)) for cb in view.signals["load-failed"]]


def live_room(rig):
    rig.start()
    rig.view.full_load()
    assert rig.view.uri == ROOM and rig.state()["live"] is True
    return rig.view


def assert_flat_under_the_same_rules(rig, reason):
    v = rig.view
    assert v.loads[-1] == FLAT
    v.full_load()
    st = rig.state()
    assert st["uri"] == FLAT and st["live"] is True and st["fallback_reason"] == reason
    assert rig.notice.visible and "flat desk" in rig.notice.text and st["notice"] == rig.notice.text
    # one adapter, isolated world, top frame, allow-listed to exactly the flat page; a fresh capability for it
    (script,) = v.manager.scripts
    assert script.allow == [FLAT] and script.world == SCRIPT_WORLD
    assert script.frames is FakeWebKit2.UserContentInjectedFrames.TOP_FRAME and "CAP = null" in script.source
    assert v.doc.cap == rig.session.capability and rig.session.document_uri == FLAT
    assert allowed(v, FLAT) and not allowed(v, ROOM) and not allowed(v, FLAT + "?x=1") and not allowed(v, "about:blank")
    rig.coord.calls.clear()
    v.page_message(BRIDGE_HANDLER, rig.session.capability, "ok-flat")
    v.page_message(BRIDGE_HANDLER, rig.session.capability, "bad", "/api/stop")  # read-only, as on the room
    v.flush_js()
    assert rig.coord.calls[0] == ("GET", "/api/health") and len(v.doc.replies) == 2


def test_room_is_the_start_and_the_flat_page_is_not_reachable_from_it(rig):
    v = live_room(rig)
    assert v.loads == [ROOM] and not rig.notice.visible and rig.state()["fallback_reason"] is None
    assert allowed(v, ROOM) and not allowed(v, FLAT)


@pytest.mark.parametrize("content", [b"", b"<!doctype html><title>room", b"<html></html>", b"\0" * 100])
def test_cut_off_room_file_goes_straight_to_the_flat_page(rig, content):
    rig.room.write_bytes(content)
    rig.start()
    assert rig.view.loads == [FLAT]  # the broken page is never loaded
    assert_flat_under_the_same_rules(rig, "truncated")


def test_missing_room_is_left_to_load_failed_then_the_flat_page(rig):
    rig.room.unlink()
    rig.start()
    assert rig.view.loads == [ROOM]
    rig.view.begin()
    assert load_failed(rig.view, ROOM, 303) == [True]  # handled: WebKit must not commit its own error page
    assert_flat_under_the_same_rules(rig, "load_failed")


@pytest.mark.parametrize("code", [102, 302])
def test_cancelled_load_never_leaves_the_room(rig, code):
    live_room(rig)
    load_failed(rig.view, ROOM, code)
    assert FLAT not in rig.view.loads and rig.state()["fallback_reason"] is None
    assert rig.session.capability is None  # still revoked, fail closed


def test_capability_of_the_room_is_dead_on_the_flat_page(rig):
    v = live_room(rig)
    room_cap = rig.session.capability
    load_failed(v, ROOM, 303)
    v.full_load()
    rig.coord.calls.clear()
    v.page_message(BRIDGE_HANDLER, room_cap, "stale")
    assert rig.coord.calls == [] and rig.session.capability != room_cap


def test_crash_reloads_the_room_and_a_crash_loop_falls_back(rig):
    v = live_room(rig)
    for n in range(1, kiosk_lifecycle.CRASH_LIMIT):
        v.emit("web-process-terminated", _Enum("crashed"))
        assert rig.session.capability is None and v.loads[-1] == ROOM and len(v.loads) == n + 1
        v.full_load()
        assert rig.state()["live"] is True and rig.state()["fallback_reason"] is None
    v.emit("web-process-terminated", _Enum("exceeded-memory-limit"))
    assert_flat_under_the_same_rules(rig, "crash_loop")


def test_crash_loop_on_the_flat_page_stops_reloading_and_still_says_so(rig):
    v = live_room(rig)
    load_failed(v, ROOM, 303)
    for _ in range(kiosk_lifecycle.CRASH_LIMIT):
        v.full_load()
        v.emit("web-process-terminated", _Enum("crashed"))
    n = len(v.loads)
    assert rig.state()["phase"] == "failed" and rig.notice.visible and "cannot show" in rig.notice.text
    assert rig.session.capability is None and n == len(v.loads)


def test_flat_page_that_cannot_load_leaves_the_notice_up(rig):
    v = live_room(rig)
    load_failed(v, ROOM, 303)
    n = len(v.loads)
    assert load_failed(v, FLAT, 303) == [True]
    assert len(v.loads) == n and rig.notice.visible and "cannot show" in rig.notice.text


def test_super_z_on_the_flat_page_retries_the_room(rig):
    v = live_room(rig)
    load_failed(v, ROOM, 303)
    v.full_load()
    rig.flag.write_text("1")
    rig.poll()
    assert v.loads[-1] == ROOM
    v.full_load()
    st = rig.state()
    assert st["uri"] == ROOM and st["live"] is True and st["fallback_reason"] is None and not rig.notice.visible
    assert v.manager.scripts[0].allow == [ROOM] and allowed(v, ROOM) and not allowed(v, FLAT)


def test_super_z_retry_of_a_still_cut_off_room_returns_to_the_flat_page(rig):
    rig.room.write_bytes(b"")
    rig.start()
    rig.view.full_load()
    rig.flag.write_text("1")
    rig.poll()
    assert ROOM not in rig.view.loads
    assert_flat_under_the_same_rules(rig, "truncated")


def test_crashes_outside_the_window_do_not_add_up():
    now = [0.0]

    class Ops:
        loads = 0

        def load(self):
            self.loads += 1

        write_state = log = pin = lambda self, _x: None

    ops = Ops()
    life = kiosk_lifecycle.KioskLifecycle(kiosk_lifecycle.DocumentSession(ROOM), ROOM, ops, clock=lambda: now[0],
                                          fallback_uri=FLAT)
    for _ in range(6):
        now[0] += kiosk_lifecycle.CRASH_WINDOW_S
        life.on_process_terminated("crashed")
    assert life.uri == ROOM and ops.loads == 6


def test_the_self_check_judges_the_room_itself_with_no_fallback(rig):
    src = (LIBEXEC / "hexgenie-kiosk.py").read_text("utf-8")
    assert "coord, fallback_uri=None)" in src
    mod = rig.mod
    win, view, _start = mod.build(FakeGtk, FakeWebKit2, FakeGLib(), rig.session, TokenStore("none"), FakeCoord(),
                                  fallback_uri=None)
    view.load_uri(ROOM)
    view.begin()
    assert load_failed(view, ROOM, 303) == [False]  # the self-check's own failure handler still runs
    assert view.loads == [ROOM]


def test_flat_fallback_page_has_the_same_csp_and_is_shipped():
    genesis = HERE.parents[1] / "scaffold/interface/genesis"
    csp = lambda text: text.split('http-equiv="Content-Security-Policy" content="', 1)[1].split('"', 1)[0]  # noqa: E731
    flat = (genesis / "HexGenieOS.html").read_text("utf-8")
    assert csp(flat) == csp((genesis / "shell.html").read_text("utf-8")) and "default-src 'none'" in csp(flat)
    assert flat.lstrip().lower().startswith("<!doctype html") and flat.rstrip().lower().endswith("</html>")
    mod = _kiosk_module()
    assert mod.unusable(str(genesis / "HexGenieOS.html")) is None
    assert FLAT == "file://" + mod.FLAT_HTML
    assert 'put("usr/lib/hexgenie/interface/genesis/HexGenieOS.html"' in Path(payload_packager.__file__).read_text("utf-8")


# ---- the proof-only main-world script can never be reached in a product image --------------------------------

def test_main_world_script_is_only_inside_the_gate_socket_op():
    """on_gate is referenced once, as the gate socket's handler; UserScript.new is only inside its webgl branch."""
    tree = ast.parse((LIBEXEC / "hexgenie-kiosk.py").read_text("utf-8"))
    uses = [n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == "on_gate"]
    socket_calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "start_gate_socket"]
    assert len(uses) == 1 and len(socket_calls) == 1 and uses[0] in socket_calls[0].args
    (on_gate,) = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "on_gate"]
    webgl = [n for n in ast.walk(on_gate) if isinstance(n, ast.If) and ast.unparse(n.test) == "op == 'webgl'"]
    main_world = lambda root: [n for n in ast.walk(root) if isinstance(n, ast.Attribute) and n.attr == "new"  # noqa: E731
                               and ast.unparse(n.value).endswith("UserScript")]
    assert len(webgl) == 1 and len(main_world(tree)) == 1 and main_world(webgl[0]) == main_world(tree)


def test_without_the_test_directory_no_socket_opens_and_nothing_can_call_the_op(monkeypatch, tmp_path):
    monkeypatch.setattr(kiosk_gate_ipc.test_overlay_present, "__defaults__", (str(tmp_path / "absent"),))
    monkeypatch.setattr(kiosk_gate_ipc.socket, "socket", lambda *a, **k: pytest.fail("a socket was opened"))
    called = []
    assert kiosk_gate_ipc.start_gate_socket(None, None, None, called.append) is None and called == []


def test_no_product_path_creates_the_test_directory_or_runs_on_page_events(rig):
    assert not (HERE / "rootfs_overlay/usr/libexec/hexgenie/test").exists()
    rows = payload_packager.entries(vlock=None, test=False)
    assert not [p for p in rows if p.startswith("usr/libexec/hexgenie/test")]
    for path, (blob, _src) in rows.items():
        if path.startswith(("etc/tmpfiles.d/", "etc/systemd/", "etc/sysusers.d/")):
            assert b"libexec/hexgenie/test" not in blob, path
    # every page- and engine-driven path, fallback included: only isolated-world scripts are ever registered
    v = live_room(rig)
    v.page_message(BRIDGE_HANDLER, rig.session.capability, "m", "/api/health")
    rig.flag.write_text("1")
    rig.poll()
    v.full_load()
    load_failed(v, ROOM, 303)
    v.full_load()
    v.emit("web-process-terminated", _Enum("crashed"))
    assert all(s.world == SCRIPT_WORLD for s in v.manager.scripts) and len(v.manager.scripts) == 1
